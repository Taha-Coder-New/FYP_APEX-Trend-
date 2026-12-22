"""Near-real-time market data from the official PSX Data Portal plus TradingView/Yahoo fallbacks."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

PSX_BASE = "https://dps.psx.com.pk"
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
TV_SCANNER = "https://scanner.tradingview.com/symbol"
TV_PAKISTAN_SCAN = "https://scanner.tradingview.com/pakistan/scan"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://dps.psx.com.pk/",
}


def _build_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    retry = Retry(
        total=2,
        connect=2,
        read=2,
        backoff_factor=0.3,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
    )
    adapter = HTTPAdapter(pool_connections=8, pool_maxsize=8, max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


SESSION = _build_session()


def _http_get(url: str, params=None, timeout: int = 15) -> requests.Response:
    """Fetch URL with automatic fresh-socket retry when upstream closes keep-alive."""
    last_exc = None
    for attempt in range(2):
        try:
            if attempt == 0:
                response = SESSION.get(url, params=params, timeout=timeout)
            else:
                fresh_headers = {**HEADERS, "Connection": "close"}
                response = requests.get(url, params=params, headers=fresh_headers, timeout=timeout)
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.3)
    raise last_exc


_CACHE: dict = {}
_LAST_GOOD: dict = {}
SNAPSHOT_TTL = 20
INDICES_TTL = 20
HISTORY_TTL = 120

PKT = timezone(timedelta(hours=5))

RANGE_SPECS = {
    "1d": [("1d", "5m"), ("1d", "15m"), ("5d", "15m")],
    "5d": [("5d", "15m"), ("5d", "1d")],
    "1m": [("1mo", "1d")],
    "3m": [("3mo", "1d")],
    "6m": [("6mo", "1d")],
    "ytd": [("ytd", "1d")],
    "1y": [("1y", "1d")],
    "2y": [("2y", "1d")],
    "5y": [("5y", "1d")],
    "all": [("max", "1d")],
}

INDEX_TARGETS = ["KSE100", "KSE30", "KMI30"]
OHLC_TTL = 900
_OHLC_PATH = os.path.join(tempfile.gettempdir(), "apextrends_ohlc_cache.json")
_DISK_CACHE_DIR = tempfile.gettempdir()
_OHLC = {}
_OHLC_LOCK = threading.Lock()
_OHLC_DISK_TS = 0
_PSX_BACKOFF_UNTIL = 0.0


def _core_symbol(symbol: str) -> str:
    return str(symbol or "").split()[0].upper()


def _is_tradable(symbol: str, price, market_cap, volume, change_pct) -> bool:
    raw = str(symbol or "").upper().strip()
    if not raw or price is None or price <= 0:
        return False
    tokens = [part for part in re.split(r"[\s\-]+", raw) if part]
    if "NC" in tokens:
        return False
    if re.search(r"(TFC|SUKUK|\bGIS\b|PPTFC|\bBOND\b|WARR)", raw):
        return False
    core = _core_symbol(raw)
    if not re.fullmatch(r"[A-Z0-9]{2,15}", core):
        return False
    if re.match(r"^P\d{2}", core):
        return False
    cap = str(market_cap or "").replace(",", "").strip().upper()
    vol = str(volume or "").replace(",", "").strip()
    if cap in {"", "-", "0", "0.0", "0.00"}:
        return False
    if vol in {"", "0", "0.0", "0.00"}:
        return False
    return True


def _format_compact_cap(value) -> str:
    if value is None:
        return "--"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if num <= 0:
        return "--"
    if num >= 1e12:
        return f"{num / 1e12:.2f}T"
    if num >= 1e9:
        return f"{num / 1e9:.2f}B"
    if num >= 1e6:
        return f"{num / 1e6:.2f}M"
    if num >= 1e3:
        return f"{num / 1e3:.2f}K"
    return f"{num:.2f}"


def _quote_stats_text(soup) -> str:
    stats = soup.select_one(".quote__stats")
    return stats.get_text(" ", strip=True) if stats else ""


def _parse_ohlc_from_soup(soup):
    text = _quote_stats_text(soup)
    if not text:
        return None, None
    day = re.search(r"DAY RANGE\s+([\d,.]+)\s+[—–\-]+\s+([\d,.]+)", text)
    if day:
        low, high = _parse_number(day.group(1)), _parse_number(day.group(2))
        if low is not None and high is not None and high > 0:
            return high, low
    match = re.search(r"High\s+([\d,.]+)\s+Low\s+([\d,.]+)", text)
    if match:
        high, low = _parse_number(match.group(1)), _parse_number(match.group(2))
        if high and low and high > 0:
            return high, low
    ldcp_match = re.search(r"LDCP\s+([\d,.]+)", text)
    if ldcp_match:
        last = _parse_number(ldcp_match.group(1))
        if last and last > 0:
            return last, last
    return None, None


def _load_ohlc_disk():
    global _OHLC
    if not os.path.exists(_OHLC_PATH):
        return
    try:
        with open(_OHLC_PATH, encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            return
        now = time.time()
        cleaned = {
            symbol: item
            for symbol, item in data.items()
            if isinstance(item, dict) and item.get("high") and item.get("low") and now - float(item.get("ts") or 0) < OHLC_TTL
        }
        with _OHLC_LOCK:
            _OHLC.update(cleaned)
    except Exception:
        return


def _save_ohlc_disk():
    global _OHLC_DISK_TS
    now = time.time()
    if now - _OHLC_DISK_TS < 20:
        return
    _OHLC_DISK_TS = now
    try:
        with _OHLC_LOCK:
            payload = dict(_OHLC)
        with open(_OHLC_PATH, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
    except Exception:
        return


def _store_ohlc(symbol: str):
    if time.time() < _PSX_BACKOFF_UNTIL:
        return
    core = _core_symbol(symbol)
    if _ohlc_for(core)[0]:
        return
    try:
        time.sleep(0.15)
        response = _http_get(f"{PSX_BASE}/company/{core}", timeout=8)
        soup = BeautifulSoup(response.text, "html.parser")
        high, low = _parse_ohlc_from_soup(soup)
        if high and low:
            with _OHLC_LOCK:
                _OHLC[core] = {"high": high, "low": low, "ts": time.time()}
    except Exception:
        return


def _fill_ohlc_now(symbols, workers=2):
    if time.time() < _PSX_BACKOFF_UNTIL:
        return
    need = []
    seen = set()
    for symbol in symbols:
        core = _core_symbol(symbol)
        if core and core not in seen and not _ohlc_for(core)[0]:
            seen.add(core)
            need.append(core)
    if not need:
        return
    with ThreadPoolExecutor(max_workers=min(workers, len(need))) as pool:
        list(pool.map(_store_ohlc, need))
    _save_ohlc_disk()


def _home_priority_symbols(stocks):
    kse = [
        row
        for row in stocks
        if "KSE100" in str(row.get("listed_in") or "").upper() and (row.get("price") or 0) >= 1
    ]
    kse.sort(key=lambda row: float(row.get("price") or 0), reverse=True)
    return [row["symbol"] for row in kse[:12]]


def _ohlc_for(symbol: str):
    core = _core_symbol(symbol)
    with _OHLC_LOCK:
        item = _OHLC.get(core)
    if item and time.time() - float(item.get("ts") or 0) < OHLC_TTL:
        return item.get("high"), item.get("low")
    return None, None


def _save_disk_backup(key: str, value):
    try:
        path = os.path.join(_DISK_CACHE_DIR, f"apextrends_{key}.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(value, handle)
    except Exception:
        pass


def _load_disk_backup(key: str):
    if key in _LAST_GOOD:
        return _LAST_GOOD[key]
    try:
        path = os.path.join(_DISK_CACHE_DIR, f"apextrends_{key}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            _LAST_GOOD[key] = data
            return data
    except Exception:
        pass
    return None


def _cache_get(key: str, ttl: int):
    item = _CACHE.get(key)
    if not item:
        return None
    if time.time() - item["ts"] > ttl:
        return None
    return item["value"]


def _cache_set(key: str, value, persist: bool = False):
    _CACHE[key] = {"ts": time.time(), "value": value}
    _LAST_GOOD[key] = value
    if persist:
        _save_disk_backup(key, value)
    return value


def yahoo_ticker(symbol: str) -> str:
    core = symbol.split()[0].replace("-", "").upper()
    return f"{core}.KA"


def _parse_number(text: str):
    if text is None:
        return None
    cleaned = (
        str(text)
        .replace(",", "")
        .replace("%", "")
        .replace("Rs.", "")
        .replace("PKR", "")
        .strip()
    )
    if cleaned in {"", "-", "N/A", "null"}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _apply_ohlc(stocks):
    for row in stocks:
        high, low = _ohlc_for(row["symbol"])
        if high and low:
            row["high"] = high
            row["low"] = low
    return stocks


def _fetch_snapshot_tv_fallback() -> dict:
    """Fallback PSX stock list from TradingView Pakistan scanner when dps.psx.com.pk blocks cloud IPs."""
    body = {
        "columns": [
            "name",
            "description",
            "sector",
            "market_cap_basic",
            "close",
            "high",
            "low",
            "change",
            "volume",
        ],
        "range": [0, 500],
    }
    response = SESSION.post(
        TV_PAKISTAN_SCAN,
        json=body,
        headers={"User-Agent": HEADERS["User-Agent"], "Accept": "application/json"},
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("data") or []
    stocks = []
    fetched_at = datetime.now(timezone.utc).isoformat()
    for item in rows:
        cols = item.get("d") or []
        if len(cols) < 9:
            continue
        raw_sym = cols[0] or str(item.get("s") or "").replace("PSX:", "")
        core = _core_symbol(raw_sym)
        price = _parse_number(cols[4])
        if not core or price is None or price <= 0:
            continue
        if re.search(r"(TFC|SUKUK|\bGIS\b|PPTFC|\bBOND\b|WARR)", core):
            continue
        high = _parse_number(cols[5])
        low = _parse_number(cols[6])
        change_pct = round(float(cols[7]), 2) if cols[7] is not None else 0.0
        vol = int(cols[8]) if cols[8] is not None else 0
        stocks.append(
            {
                "symbol": core,
                "name": cols[1] or core,
                "sector": cols[2] or "PSX",
                "listed_in": "ALLSHR",
                "market_cap": _format_compact_cap(cols[3]),
                "price": round(float(price), 2),
                "high": round(float(high), 2) if high else None,
                "low": round(float(low), 2) if low else None,
                "change": None,
                "change_pct": change_pct,
                "volume_avg_30d": f"{vol:,}" if vol else "--",
            }
        )
    if not stocks:
        raise RuntimeError("No PSX stocks returned from fallback feed")
    stocks.sort(key=lambda r: r["symbol"])
    return {
        "source": "PSX Market Feed (TradingView PSX)",
        "source_url": TV_PAKISTAN_SCAN,
        "fetched_at": fetched_at,
        "count": len(stocks),
        "cache_seconds": SNAPSHOT_TTL,
        "stocks": stocks,
    }


def fetch_snapshot():
    global _PSX_BACKOFF_UNTIL
    _load_ohlc_disk()
    cached = _cache_get("snapshot", SNAPSHOT_TTL)
    if cached is not None:
        _apply_ohlc(cached["stocks"])
        cached["count"] = len(cached["stocks"])
        return cached

    if time.time() >= _PSX_BACKOFF_UNTIL:
        try:
            response = _http_get(f"{PSX_BASE}/screener", timeout=25)
            soup = BeautifulSoup(response.text, "html.parser")
            table = soup.select_one("table")
            if not table:
                raise RuntimeError("PSX screener table not found")

            stocks = []
            fetched_at = datetime.now(timezone.utc).isoformat()
            for row in table.select("tbody tr"):
                cols = [td.get_text(" ", strip=True) for td in row.select("td")]
                if len(cols) < 6:
                    continue
                symbol = cols[0]
                price = _parse_number(cols[4])
                change_pct = _parse_number(cols[5])
                market_cap = cols[3]
                volume = cols[10] if len(cols) > 10 else ""
                if not _is_tradable(symbol, price, market_cap, volume, change_pct):
                    continue
                high, low = _ohlc_for(symbol)
                stocks.append(
                    {
                        "symbol": _core_symbol(symbol),
                        "name": _core_symbol(symbol),
                        "sector": cols[1],
                        "listed_in": cols[2],
                        "market_cap": market_cap,
                        "price": price,
                        "high": high,
                        "low": low,
                        "change": None,
                        "change_pct": change_pct,
                        "volume_avg_30d": volume,
                    }
                )

            listed = {row["symbol"] for row in stocks}

            def _is_right_or_warrant(symbol: str) -> bool:
                match = re.fullmatch(r"([A-Z0-9]+?)(?:R\d*|[W])", symbol)
                parent = match.group(1) if match else ""
                return bool(parent and parent != symbol and parent in listed)

            stocks = [row for row in stocks if not _is_right_or_warrant(row["symbol"])]
            home_first = _home_priority_symbols(stocks)
            _fill_ohlc_now(home_first, workers=2)
            _apply_ohlc(stocks)
            payload = {
                "source": "PSX Data Portal screener",
                "source_url": f"{PSX_BASE}/screener",
                "fetched_at": fetched_at,
                "count": len(stocks),
                "cache_seconds": SNAPSHOT_TTL,
                "stocks": stocks,
            }
            return _cache_set("snapshot", payload, persist=True)
        except Exception:
            _PSX_BACKOFF_UNTIL = time.time() + 120

    try:
        fallback_payload = _fetch_snapshot_tv_fallback()
        return _cache_set("snapshot", fallback_payload, persist=True)
    except Exception:
        backup = _load_disk_backup("snapshot")
        if backup:
            return backup
        raise


def _fetch_indices_tv_fallback() -> dict:
    """Fallback PSX indices from TradingView when dps.psx.com.pk drops cloud IP connections."""
    indices = []
    fetched_at = datetime.now(timezone.utc).isoformat()
    for name in INDEX_TARGETS:
        try:
            response = SESSION.get(
                TV_SCANNER,
                params={"symbol": f"PSX:{name}", "fields": "close,change,change_abs"},
                headers={"User-Agent": HEADERS["User-Agent"], "Accept": "application/json"},
                timeout=12,
            )
            response.raise_for_status()
            data = response.json() if response.content else {}
            current = _parse_number(data.get("close"))
            change = _parse_number(data.get("change_abs"))
            change_pct = _parse_number(data.get("change"))
            if current is not None:
                indices.append(
                    {
                        "name": name,
                        "current": round(float(current), 2),
                        "change": round(float(change), 2) if change is not None else 0.0,
                        "change_pct": round(float(change_pct), 2) if change_pct is not None else 0.0,
                    }
                )
        except Exception:
            continue

    if not indices:
        response = SESSION.get(
            YAHOO_CHART.format(ticker="%5EKSE"),
            params={"interval": "1d", "range": "5d"},
            headers={"User-Agent": HEADERS["User-Agent"], "Accept": "application/json"},
            timeout=15,
        )
        response.raise_for_status()
        result = ((response.json().get("chart") or {}).get("result") or [None])[0]
        if result:
            meta = result.get("meta") or {}
            curr = _parse_number(meta.get("regularMarketPrice"))
            prev = _parse_number(meta.get("chartPreviousClose") or meta.get("previousClose"))
            if curr is not None:
                diff = round(curr - prev, 2) if prev else 0.0
                pct = round((diff / prev) * 100, 2) if prev else 0.0
                indices.append({"name": "KSE100", "current": round(curr, 2), "change": diff, "change_pct": pct})

    if not indices:
        raise RuntimeError("Could not load PSX indices from primary or fallback feeds")

    return {
        "source": "PSX Indices Feed",
        "fetched_at": fetched_at,
        "indices": indices,
    }


def fetch_indices():
    global _PSX_BACKOFF_UNTIL
    cached = _cache_get("indices", INDICES_TTL)
    if cached is not None:
        return cached

    if time.time() >= _PSX_BACKOFF_UNTIL:
        try:
            response = _http_get(f"{PSX_BASE}/indices", timeout=20)
            soup = BeautifulSoup(response.text, "html.parser")
            indices = []
            fetched_at = datetime.now(timezone.utc).isoformat()
            for row in soup.select("table tr"):
                cols = [td.get_text(" ", strip=True) for td in row.select("td")]
                if len(cols) < 6:
                    continue
                name = cols[0].replace("-", "").replace(" ", "").upper()
                if name not in INDEX_TARGETS:
                    continue
                current = _parse_number(cols[3])
                change = _parse_number(cols[4])
                change_pct = _parse_number(cols[5])
                indices.append(
                    {
                        "name": name,
                        "current": current,
                        "change": change,
                        "change_pct": change_pct,
                    }
                )
            if not indices:
                raise RuntimeError("PSX indices table empty")
            payload = {
                "source": "PSX Data Portal indices",
                "fetched_at": fetched_at,
                "indices": indices,
            }
            return _cache_set("indices", payload, persist=True)
        except Exception:
            _PSX_BACKOFF_UNTIL = time.time() + 120

    try:
        fallback_payload = _fetch_indices_tv_fallback()
        return _cache_set("indices", fallback_payload, persist=True)
    except Exception:
        backup = _load_disk_backup("indices")
        if backup:
            return backup
        raise


def _days_until(value):
    if value in (None, "", 0):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 10_000_000_000:
        moment = datetime.fromtimestamp(number / 1000, tz=timezone.utc)
    elif number > 1_000_000_000:
        moment = datetime.fromtimestamp(number, tz=timezone.utc)
    elif number > 19000101:
        moment = datetime.strptime(str(int(number))[:8], "%Y%m%d").replace(tzinfo=timezone.utc)
    else:
        return None
    return (moment.date() - datetime.now(timezone.utc).date()).days


def _tv_extras(core: str):
    key = f"tvextra:{core}"
    cached = _cache_get(key, 180)
    if cached is not None:
        return cached
    fields = "earnings_release_next_date,market_cap_basic,average_volume,description,sector"
    data = {}
    try:
        response = _http_get(
            TV_SCANNER,
            params={"symbol": f"PSX:{core}", "fields": fields},
            timeout=12,
        )
        parsed = response.json() if response.content else {}
        if isinstance(parsed, dict):
            data = parsed
    except Exception:
        data = {}
    payload = {
        "earnings_in_days": _days_until(data.get("earnings_release_next_date")),
        "market_cap_basic": data.get("market_cap_basic"),
        "average_volume": data.get("average_volume"),
        "tv_name": data.get("description"),
        "tv_sector": data.get("sector"),
    }
    return _cache_set(key, payload)


def _yahoo_series(ticker: str, yahoo_range: str, interval: str):
    response = _http_get(
        YAHOO_CHART.format(ticker=ticker),
        params={"interval": interval, "range": yahoo_range},
        timeout=25,
    )
    body = response.json()
    result = (body.get("chart") or {}).get("result") or []
    if not result:
        error = (body.get("chart") or {}).get("error") or {}
        raise RuntimeError(error.get("description") or f"No Yahoo history for {ticker}")
    node = result[0]
    meta = node.get("meta") or {}
    timestamps = node.get("timestamp") or []
    closes = ((node.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    dates = []
    prices = []
    for ts, close in zip(timestamps, closes):
        if close is None:
            continue
        moment = datetime.fromtimestamp(ts, tz=PKT)
        if interval == "1d":
            dates.append(moment.strftime("%Y-%m-%d"))
        else:
            dates.append(moment.strftime("%Y-%m-%dT%H:%M"))
        prices.append(float(close))
    if not prices:
        raise RuntimeError(f"Empty price history for {ticker}")
    return dates, prices, meta, interval


def fetch_history(symbol: str, period: str = "1y"):
    key = f"hist:{symbol}:{period}"
    cached = _cache_get(key, HISTORY_TTL)
    if cached is not None:
        return cached

    ticker = yahoo_ticker(symbol)
    specs = RANGE_SPECS.get(period, RANGE_SPECS["1y"])
    dates = prices = meta = None
    interval = "1d"
    yahoo_range = specs[0][0]
    last_error = None
    for yahoo_range, interval in specs:
        try:
            dates, prices, meta, interval = _yahoo_series(ticker, yahoo_range, interval)
            break
        except Exception as exc:
            last_error = exc
            dates = None
    if not dates:
        raise RuntimeError(str(last_error) or f"No history for {ticker}")

    if period == "1d" and interval != "1d":
        last_day = dates[-1][:10]
        paired = [(d, p) for d, p in zip(dates, prices) if d.startswith(last_day)]
        if len(paired) >= 2:
            dates, prices = map(list, zip(*paired))

    last_price = meta.get("regularMarketPrice") or prices[-1]
    payload = {
        "symbol": symbol.upper(),
        "ticker": ticker,
        "name": meta.get("shortName") or meta.get("longName") or symbol.upper(),
        "currency": meta.get("currency") or "PKR",
        "exchange": meta.get("fullExchangeName") or meta.get("exchangeName") or "Karachi",
        "last_price": float(last_price),
        "previous_close": meta.get("chartPreviousClose") or meta.get("previousClose"),
        "day_high": meta.get("regularMarketDayHigh"),
        "day_low": meta.get("regularMarketDayLow"),
        "week52_high": meta.get("fiftyTwoWeekHigh"),
        "week52_low": meta.get("fiftyTwoWeekLow"),
        "volume": meta.get("regularMarketVolume"),
        "dates": dates,
        "prices": prices,
        "period": period,
        "interval": interval,
        "source": "Yahoo Finance KAR JSON API (PSX-listed .KA symbols)",
    }
    return _cache_set(key, payload)


def fetch_company(symbol: str):
    key = f"company:{symbol.upper()}"
    cached = _cache_get(key, 180)
    if cached is not None:
        return cached

    core = symbol.split()[0].upper()
    info = {
        "symbol": core,
        "name": core,
        "exchange": "Pakistan Stock Exchange",
        "source": "PSX Data Portal + Yahoo KAR",
        "profile": "",
        "website": f"{PSX_BASE}/company/{core}",
    }

    try:
        snapshot = fetch_snapshot()
        for row in snapshot.get("stocks") or []:
            if str(row.get("symbol", "")).split()[0].upper() == core:
                info.update(
                    {
                        "sector": row.get("sector"),
                        "market_cap": row.get("market_cap"),
                        "price": row.get("price"),
                        "high": row.get("high"),
                        "low": row.get("low"),
                        "change_pct": row.get("change_pct"),
                        "volume_avg_30d": row.get("volume_avg_30d"),
                    }
                )
                break
    except Exception:
        pass

    def _usable_name(value):
        text = (value or "").strip()
        if not text or ".KA" in text or text.count(",") >= 2:
            return None
        if text.lower() in {"company profile", "profile", "overview"}:
            return None
        return text

    try:
        history = fetch_history(core, "3m")
        yahoo_name = _usable_name(history.get("name"))
        if yahoo_name:
            info["name"] = yahoo_name
        info["currency"] = history.get("currency")
        info["yahoo_ticker"] = history.get("ticker")
        info["last_price"] = history.get("last_price")
        info["previous_close"] = history.get("previous_close")
        info["week52_high"] = history.get("week52_high")
        info["week52_low"] = history.get("week52_low")
        info["volume"] = history.get("volume")
    except Exception:
        pass

    if time.time() >= _PSX_BACKOFF_UNTIL:
        try:
            response = _http_get(f"{PSX_BASE}/company/{core}", timeout=15)
            soup = BeautifulSoup(response.text, "html.parser")
            quote_name = soup.select_one(".quote__name")
            cleaned = _usable_name(quote_name.get_text(" ", strip=True) if quote_name else "")
            if cleaned:
                info["name"] = cleaned.replace(" XD", "").strip()
            high, low = _parse_ohlc_from_soup(soup)
            if high and low:
                info["high"] = high
                info["low"] = low
                info["day_high"] = high
                info["day_low"] = low
                with _OHLC_LOCK:
                    _OHLC[core] = {"high": high, "low": low, "ts": time.time()}
                _save_ohlc_disk()
            stats_text = _quote_stats_text(soup)
            ldcp = re.search(r"LDCP\s+([\d,.]+)", stats_text)
            if ldcp:
                prev = _parse_number(ldcp.group(1))
                if prev:
                    info["previous_close"] = prev
            vol = re.search(r"Volume\s+([\d,]+)", stats_text)
            if vol:
                info["volume"] = vol.group(1)
            week = re.search(r"52-WEEK RANGE[^\d]*([\d,.]+)\s+[—–\-]+\s+([\d,.]+)", stats_text)
            if week:
                week_low, week_high = _parse_number(week.group(1)), _parse_number(week.group(2))
                if week_high:
                    info["week52_high"] = week_high
                    info["week52_low"] = week_low
            bits = []
            for sel in [".company__profile", ".profile", "article p"]:
                for node in soup.select(sel)[:4]:
                    text = node.get_text(" ", strip=True)
                    if text and text not in bits and text.lower() not in {"company profile"}:
                        bits.append(text)
            if bits:
                info["profile"] = " ".join(bits)[:800]
            match = re.search(
                r"DESCRIPTION\s+([A-Z][A-Za-z0-9&.'\- ]{2,80}?)\s+is ",
                info.get("profile") or "",
            )
            if match:
                info["name"] = match.group(1).strip()
        except Exception:
            pass

    extras = _tv_extras(core)
    if extras.get("tv_name") and (not info.get("name") or info.get("name") == core):
        info["name"] = extras["tv_name"]
    if extras.get("tv_sector") and not info.get("sector"):
        info["sector"] = extras["tv_sector"]
    if extras.get("average_volume") and not info.get("volume_avg_30d"):
        info["volume_avg_30d"] = extras["average_volume"]
    info["earnings_in_days"] = extras.get("earnings_in_days")
    info["market_cap_basic"] = extras.get("market_cap_basic")
    info["fetched_at"] = datetime.now(PKT).strftime("%H:%M PKT")

    return _cache_set(key, info)


def _technical_label(score):
    if score is None:
        return None
    if score >= 0.5:
        return "Strong Buy"
    if score >= 0.1:
        return "Buy"
    if score > -0.1:
        return "Neutral"
    if score > -0.5:
        return "Sell"
    return "Strong Sell"


def _analyst_label(mark):
    if mark is None:
        return None
    if mark <= 1.5:
        return "Strong Buy"
    if mark <= 2.5:
        return "Buy"
    if mark <= 3.5:
        return "Neutral"
    if mark <= 4.5:
        return "Sell"
    return "Strong Sell"


def fetch_tv_ratings(symbol: str):
    core = _core_symbol(symbol)
    key = f"tvrating:{core}"
    cached = _cache_get(key, 180)
    if cached is not None:
        return cached

    ticker = f"PSX:{core}"
    fields = ",".join(
        [
            "Recommend.All",
            "Recommend.MA",
            "Recommend.Other",
            "recommendation_mark",
            "recommendation_buy",
            "recommendation_sell",
            "recommendation_hold",
            "recommendation_over",
            "recommendation_under",
            "recommendation_total",
        ]
    )
    response = _http_get(
        TV_SCANNER,
        params={"symbol": ticker, "fields": fields},
        timeout=15,
    )
    data = response.json() if response.content else {}
    if not isinstance(data, dict):
        data = {}

    technical_score = data.get("Recommend.All")
    ma_score = data.get("Recommend.MA")
    osc_score = data.get("Recommend.Other")
    mark = data.get("recommendation_mark")
    total = data.get("recommendation_total") or 0
    buy = (data.get("recommendation_buy") or 0) + (data.get("recommendation_over") or 0)
    hold = data.get("recommendation_hold") or 0
    sell = (data.get("recommendation_sell") or 0) + (data.get("recommendation_under") or 0)

    payload = {
        "symbol": core,
        "ticker": ticker,
        "source": "TradingView",
        "source_url": f"https://www.tradingview.com/symbols/PSX-{core}/",
        "technical": {
            "score": technical_score,
            "position": None if technical_score is None else max(0, min(1, (float(technical_score) + 1) / 2)),
            "label": _technical_label(technical_score),
            "moving_averages": {
                "score": ma_score,
                "label": _technical_label(ma_score),
            },
            "oscillators": {
                "score": osc_score,
                "label": _technical_label(osc_score),
            },
        },
        "analyst": {
            "mark": mark,
            "position": None if mark is None else max(0, min(1, (5 - float(mark)) / 4)),
            "label": _analyst_label(mark) if total else None,
            "buy": buy,
            "hold": hold,
            "sell": sell,
            "total": total,
        },
    }
    return _cache_set(key, payload)