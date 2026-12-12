"""PSX news desk: Google News headlines plus TradingView analyst/technical views."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import quote_plus

from psx_client import SESSION, _cache_get, _cache_set, _core_symbol, fetch_snapshot, fetch_tv_ratings

NEWS_TTL = 300
FEATURED = ["HBL", "OGDC", "PPL", "LUCK", "ENGRO", "MCB", "UBL", "PSO", "FFC", "SYS", "HUBC", "EFERT"]
COMPANY_NAMES = {
    "HBL": "Habib Bank",
    "OGDC": "Oil and Gas Development",
    "PPL": "Pakistan Petroleum",
    "LUCK": "Lucky Cement",
    "ENGRO": "Engro",
    "MCB": "MCB Bank",
    "UBL": "United Bank",
    "PSO": "Pakistan State Oil",
    "FFC": "Fauji Fertilizer",
    "SYS": "Systems Limited",
    "HUBC": "Hub Power",
    "EFERT": "Engro Fertilizers",
    "MARI": "Mari Energies",
    "BAHL": "Bank AL Habib",
    "MEBL": "Meezan Bank",
    "NESTLE": "Nestle Pakistan",
    "ATLH": "Atlas Honda",
    "INDU": "Indus Motor",
    "ABOT": "Abbott",
    "COLG": "Colgate",
}

POSITIVE = re.compile(
    r"\b(surge|rally|record|profit|growth|upgrade|beat|gain|bullish|dividend|boom|jump|rise|high)\b",
    re.I,
)
NEGATIVE = re.compile(
    r"\b(plunge|crash|loss|decline|downgrade|miss|bearish|fall|drop|slump|tension|selloff|dive|weak)\b",
    re.I,
)
NOISE = re.compile(
    r"how to buy|beginner|what is psx|company profile|stock screener|price and chart|revenue breakdown",
    re.I,
)


def _company_name(symbol: str) -> str:
    return COMPANY_NAMES.get(symbol.upper(), symbol.upper())


def _parse_rss(xml_text: str, limit: int = 6):
    items = []
    seen = set()
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items
    for node in root.findall(".//item"):
        title = unescape((node.findtext("title") or "").strip())
        if not title or NOISE.search(title) or title.lower() in seen:
            continue
        seen.add(title.lower())
        published = node.findtext("pubDate") or ""
        try:
            published = parsedate_to_datetime(published).astimezone(timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            published = published[:16]
        items.append(
            {
                "title": title,
                "url": (node.findtext("link") or "").strip(),
                "source": (node.findtext("source") or "Google News").strip() or "Google News",
                "published": published,
            }
        )
    items.sort(key=lambda item: item.get("published") or "", reverse=True)
    return items[:limit]


def fetch_google_news(query: str, limit: int = 6):
    key = f"gnews:{query}:{limit}"
    cached = _cache_get(key, NEWS_TTL)
    if cached is not None:
        return cached
    url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + "&hl=en-PK&gl=PK&ceid=PK:en"
    )
    try:
        response = SESSION.get(url, timeout=18)
        response.raise_for_status()
        items = _parse_rss(response.text, limit=limit)
    except Exception:
        items = []
    return _cache_set(key, items)


def _headline_relevant(title: str, symbol: str, name: str) -> bool:
    text = title.lower()
    if symbol.lower() in text:
        return True
    bits = [part for part in re.split(r"\s+", name.lower()) if len(part) > 3]
    return any(bit in text for bit in bits)


def fetch_symbol_headlines(symbol: str, limit: int = 4):
    core = _core_symbol(symbol)
    name = _company_name(core)
    query = f'"{core}" OR "{name}" PSX Pakistan stock'
    items = fetch_google_news(query, limit=10)
    relevant = [item for item in items if _headline_relevant(item["title"], core, name)]
    return (relevant or items)[:limit]


def _critics(headlines, oscillators_label):
    if not headlines:
        return {
            "tone": "unavailable",
            "summary": "No recent press coverage was found. Check PSX announcements on the company page.",
        }
    pos = sum(1 for item in headlines if POSITIVE.search(item["title"]))
    neg = sum(1 for item in headlines if NEGATIVE.search(item["title"]))
    if pos > neg + 1:
        tone = "positive"
        summary = "Recent press leans constructive, with more mentions of gains, profits, or upgrades."
    elif neg > pos + 1:
        tone = "cautious"
        summary = "Recent press is cautious, with more mentions of declines, losses, or market pressure."
    else:
        tone = "mixed"
        summary = "Commentary is mixed: headlines cut both ways rather than showing a single consensus."
    if oscillators_label:
        summary += f" TradingView oscillators currently read {oscillators_label}."
    return {"tone": tone, "summary": summary, "positive": pos, "negative": neg}


def _trend(change_pct, technical_label):
    try:
        pct = float(change_pct)
    except (TypeError, ValueError):
        pct = None
    if pct is None:
        label = "Unclear"
        detail = "Not enough live tape to call a short-term trend."
    elif pct >= 1:
        label = "Uptrend"
        detail = f"Price is up {pct:.2f}% today."
    elif pct <= -1:
        label = "Downtrend"
        detail = f"Price is down {abs(pct):.2f}% today."
    else:
        label = "Sideways"
        detail = f"Today’s move is modest at {pct:+.2f}%."
    if technical_label:
        detail += f" Technical rating: {technical_label}."
    return {"label": label, "detail": detail, "change_pct": pct}


def _analysts(ratings):
    analyst = (ratings or {}).get("analyst") or {}
    total = analyst.get("total") or 0
    if not total or not analyst.get("label"):
        return {
            "label": "No coverage",
            "summary": "TradingView has no analyst consensus for this listing yet.",
            "buy": 0,
            "hold": 0,
            "sell": 0,
            "total": 0,
        }
    return {
        "label": analyst["label"],
        "summary": (
            f"{total} analyst{'s' if total != 1 else ''} on TradingView: "
            f"{analyst.get('buy') or 0} Buy, {analyst.get('hold') or 0} Hold, {analyst.get('sell') or 0} Sell."
        ),
        "buy": analyst.get("buy") or 0,
        "hold": analyst.get("hold") or 0,
        "sell": analyst.get("sell") or 0,
        "total": total,
    }


def _quote_map():
    quotes = {}
    try:
        snapshot = fetch_snapshot()
        for row in snapshot.get("stocks") or []:
            quotes[_core_symbol(row.get("symbol"))] = row
    except Exception:
        pass
    return quotes


def _build_card(symbol: str, quotes: dict):
    core = _core_symbol(symbol)
    row = quotes.get(core) or {}
    try:
        ratings = fetch_tv_ratings(core)
    except Exception:
        ratings = {}
    technical = (ratings or {}).get("technical") or {}
    headlines = fetch_symbol_headlines(core)
    return {
        "symbol": core,
        "name": _company_name(core),
        "price": row.get("price"),
        "change_pct": row.get("change_pct"),
        "high": row.get("high"),
        "low": row.get("low"),
        "trend": _trend(row.get("change_pct"), technical.get("label")),
        "analysts": _analysts(ratings),
        "critics": _critics(headlines, (technical.get("oscillators") or {}).get("label")),
        "headlines": headlines,
        "stock_url": f"stock.html?symbol={core}",
    }


def _safe_card(symbol: str, quotes: dict):
    try:
        return _build_card(symbol, quotes)
    except Exception as exc:
        return {
            "symbol": symbol,
            "name": _company_name(symbol),
            "error": str(exc),
            "headlines": [],
            "trend": _trend(None, None),
            "analysts": _analysts({}),
            "critics": _critics([], None),
        }


def _build_featured():
    quotes = _quote_map()
    market = fetch_google_news("KSE-100 Pakistan stock exchange", limit=8)
    with ThreadPoolExecutor(max_workers=6) as pool:
        stocks = list(pool.map(lambda symbol: _safe_card(symbol, quotes), FEATURED))
    return _cache_set(
        "newsdesk:featured",
        {
            "source": "Google News + TradingView + PSX Data Portal",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "market": market,
            "stocks": stocks,
        },
    )


def fetch_news_desk(extra_symbol: str | None = None):
    extra = _core_symbol(extra_symbol) if extra_symbol else ""
    featured = _cache_get("newsdesk:featured", NEWS_TTL) or _build_featured()
    if not extra:
        return featured

    quotes = _quote_map()
    card = _safe_card(extra, quotes)
    others = [row for row in (featured.get("stocks") or []) if row.get("symbol") != extra]
    return {
        "source": featured.get("source"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "lookup": extra,
        "market": featured.get("market") or [],
        "stocks": [card] + others,
    }
