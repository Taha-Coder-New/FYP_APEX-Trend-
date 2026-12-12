function formatPrice(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
    return Number(value).toLocaleString("en-PK", { maximumFractionDigits: 2 });
}

function formatChartDate(dateStr) {
    if (!dateStr || dateStr === "Next day") return dateStr || "";
    const hasTime = String(dateStr).includes("T");
    const parsed = new Date(dateStr);
    if (Number.isNaN(parsed.getTime())) return dateStr;
    const day = parsed.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
    if (!hasTime) return day;
    const time = parsed.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    return `${day} ${time}`;
}

function formatCompact(value) {
    const number = Number(String(value == null ? "" : value).replace(/,/g, ""));
    if (!Number.isFinite(number)) return value == null || value === "" ? "--" : String(value);
    const abs = Math.abs(number);
    if (abs >= 1e12) return `${(number / 1e12).toFixed(2)}T`;
    if (abs >= 1e9) return `${(number / 1e9).toFixed(2)}B`;
    if (abs >= 1e6) return `${(number / 1e6).toFixed(2)}M`;
    if (abs >= 1e3) return `${(number / 1e3).toFixed(2)}K`;
    return number.toLocaleString("en-PK", { maximumFractionDigits: 2 });
}

function axisDateFormatter(dates, maxLabels = 8) {
    const keep = new Set();
    if (dates && dates.length) {
        const last = dates.length - 1;
        const count = Math.min(Math.max(maxLabels, 2), dates.length);
        if (dates.length <= count) {
            dates.forEach((date) => keep.add(date));
        } else {
            const step = last / (count - 1);
            for (let i = 0; i < count; i += 1) {
                keep.add(dates[Math.round(i * step)]);
            }
            keep.add(dates[0]);
            keep.add(dates[last]);
        }
    }
    return (value) => (keep.has(value) ? formatChartDate(value) : "");
}

function changeClass(pct) {
    const n = Number(String(pct).replace("%", ""));
    if (Number.isNaN(n) || n === 0) return "";
    return n > 0 ? "positive" : "negative";
}

function earningsLine(days) {
    if (days == null || days === "") return "Not reported";
    const n = Number(days);
    if (!Number.isFinite(n)) return "Not reported";
    if (n < 0) return "Already reported";
    if (n === 0) return "Today";
    return `In ${n} day${n === 1 ? "" : "s"}`;
}

function marketCapLine(info) {
    if (info.market_cap) return info.market_cap;
    if (info.market_cap_basic != null) return `PKR ${formatCompact(info.market_cap_basic)}`;
    return "--";
}

function renderSymbolDetails(info, options) {
    const host = document.getElementById("symbolDetailsBody");
    if (!host) return;
    const opts = options || {};
    const price = Number(info.price != null ? info.price : info.last_price);
    const prev = Number(String(info.previous_close == null ? "" : info.previous_close).replace(/,/g, ""));
    const abs = Number.isFinite(price) && Number.isFinite(prev) ? price - prev : null;
    const pct = info.change_pct;
    const cls = changeClass(pct);
    const volume = info.volume;
    const avg = info.volume_avg_30d;
    const volNum = Number(String(volume == null ? "" : volume).replace(/,/g, ""));
    const avgNum = Number(String(avg == null ? "" : avg).replace(/,/g, ""));
    const ratio = Number.isFinite(volNum) && Number.isFinite(avgNum) && avgNum > 0
        ? Math.max(4, Math.min(100, (volNum / avgNum) * 100))
        : 0;
    const absText = abs == null ? "" : `${abs > 0 ? "+" : ""}${abs.toFixed(2)}`;
    const pctText = pct == null || pct === "" ? "--" : `${Number(pct) > 0 ? "+" : ""}${pct}%`;
    const openLink = opts.showOpenLink
        ? `<a class="btn details-open" href="stock.html?symbol=${encodeURIComponent(info.symbol || "")}">Open chart</a>`
        : "";
    host.innerHTML = `
        <p class="details-symbol">${info.symbol || ""}</p>
        <p class="details-name">${info.name || ""}</p>
        <p class="details-sector">${info.sector || "Pakistan Stock Exchange"}</p>
        <p class="details-price">${Number.isFinite(price) ? formatPrice(price) : "--"} <span>PKR</span></p>
        <p class="details-change ${cls}">${absText} ${pctText}</p>
        <p class="details-updated">Last update ${info.fetched_at || "latest PSX quote"}</p>
        <div class="details-volume">
            <div><span>Volume</span><strong>${formatCompact(volume)}</strong></div>
            <div><span>Avg. volume (30D)</span><strong>${formatCompact(avg)}</strong></div>
        </div>
        <div class="volume-track"><span style="width:${ratio}%"></span></div>
        <h3>Key stats</h3>
        <div class="details-stat"><span>Next earnings report</span><strong>${earningsLine(info.earnings_in_days)}</strong></div>
        <div class="details-stat"><span>Market capitalization</span><strong>${marketCapLine(info)}</strong></div>
        ${openLink}`;
}

function showBanner(text) {
    const el = document.getElementById("statusBanner");
    if (!el) return;
    el.style.display = "block";
    el.textContent = text;
}

async function fetchJson(path) {
    let lastError;
    for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
            const response = await fetch(apiUrl(path), { credentials: "include", cache: "no-store" });
            const payload = await response.json().catch(() => ({}));
            if (!response.ok) {
                throw new Error(payload.error || `Server error ${response.status}`);
            }
            return payload;
        } catch (error) {
            lastError = error;
            if (error instanceof TypeError) {
                lastError = new Error("Cannot reach Flask. Keep python app.py running and open http://127.0.0.1:5000/");
            }
        }
    }
    throw lastError;
}

async function loadIndices() {
    try {
        const indices = await fetchJson("/indices");
        if (!Array.isArray(indices)) throw new Error(indices.error || "No index data");
        const cards = document.querySelectorAll(".card");
        indices.forEach((index, i) => {
            if (!cards[i]) return;
            cards[i].querySelector("h3").textContent = index.name;
            cards[i].querySelector(".price").textContent = formatPrice(index.current);
            const changeEl = cards[i].querySelector(".change");
            const pct = index.change_pct;
            const sign = Number(index.change) >= 0 ? "+" : "";
            changeEl.textContent = `${sign}${formatPrice(index.change)} (${pct}%)`;
            changeEl.className = `change ${changeClass(pct)}`;
        });
    } catch (error) {
        showBanner(error.message || "Could not load PSX indices.");
        console.error(error);
    }
}

function renderStockRows(stocks, includeExtras) {
    const tbody = document.querySelector("#stocksTable tbody");
    if (!tbody) return;
    tbody.innerHTML = "";
    stocks.forEach((stock) => {
        const pct = stock.change_pct;
        const cls = changeClass(pct);
        const highLow = `<td>${formatPrice(stock.high)}</td><td>${formatPrice(stock.low)}</td>`;
        const extra = includeExtras
            ? `${highLow}<td>${stock.market_cap || "--"}</td>`
            : highLow;
        tbody.insertAdjacentHTML("beforeend", `
            <tr class="clickable-row" onclick="window.location.href='stock.html?symbol=${encodeURIComponent(stock.symbol)}'">
                <td>${stock.symbol}</td>
                <td>${formatPrice(stock.price)}</td>
                <td class="${cls}">${stock.change || "--"}</td>
                ${extra}
            </tr>`);
    });
}

async function loadLiveStocks() {
    const tbody = document.querySelector("#stocksTable tbody");
    if (!tbody) return;
    try {
        const payload = await fetchJson("/stocks");
        const stocks = payload.stocks || payload;
        if (!Array.isArray(stocks)) throw new Error(payload.error || "No stock data");
        const note = document.getElementById("sourceNote");
        if (note && payload.fetched_at) {
            note.textContent = `${payload.count} listings from ${payload.source}. Updated ${new Date(payload.fetched_at).toLocaleString()}`;
        }
        window.__allStocks = stocks;
        const isStocksPage = window.location.href.includes("stocks.html");
        const kse100 = stocks.filter((s) => String(s.sector || "").toUpperCase().includes("KSE100"));
        const liquid = (kse100.length ? kse100 : stocks).filter((s) => Number(s.price) >= 1);
        const homeRows = [...liquid]
            .sort((a, b) => Number(b.price) - Number(a.price))
            .slice(0, 12);
        renderStockRows(isStocksPage ? stocks : homeRows, isStocksPage);
        const shown = isStocksPage ? stocks : homeRows;
        if (payload.ohlc_pending > 0 || shown.some((s) => s.high == null)) {
            window.__ohlcTries = (window.__ohlcTries || 0) + 1;
            if (window.__ohlcTries < 10) {
                setTimeout(() => loadLiveStocks(), 4000);
            }
        }
        const select = document.getElementById("stockSelect") || document.getElementById("addStockSelect");
        if (select && select.tagName === "SELECT") {
            const current = select.value;
            select.innerHTML = '<option value="">Select a stock...</option>';
            stocks.forEach((stock) => {
                const opt = document.createElement("option");
                opt.value = stock.symbol;
                opt.textContent = stock.symbol;
                opt.setAttribute("data-name", stock.symbol);
                select.appendChild(opt);
            });
            if (current) select.value = current;
        }
        const list = document.getElementById("stockList");
        if (list) {
            list.innerHTML = stocks.map((s) => `<option value="${s.symbol}"></option>`).join("");
        }
    } catch (error) {
        if (tbody) {
            tbody.innerHTML = `<tr><td colspan="6">${error.message || "Could not load listings."}</td></tr>`;
        }
        showBanner(error.message || "Live data failed. Open http://127.0.0.1:5000/ with python app.py running.");
        console.error(error);
    }
}

function searchStocks() {
    const input = (document.getElementById("searchInput") || {}).value || "";
    const q = input.toLowerCase();
    const all = window.__allStocks || [];
    const isStocksPage = window.location.href.includes("stocks.html");
    const filtered = all.filter((s) => s.symbol.toLowerCase().includes(q) || String(s.market_cap || "").toLowerCase().includes(q));
    renderStockRows(isStocksPage ? filtered : filtered.slice(0, 12), isStocksPage);
}

document.addEventListener("DOMContentLoaded", async () => {
    const box = document.getElementById("searchInput");
    if (box) box.addEventListener("input", searchStocks);
    await resolveApiBase();
    if (document.querySelector(".card")) loadIndices();
    if (document.querySelector("#stocksTable") || document.getElementById("stockSelect") || document.getElementById("addStockSelect") || document.getElementById("stockList")) {
        loadLiveStocks();
    }
});

