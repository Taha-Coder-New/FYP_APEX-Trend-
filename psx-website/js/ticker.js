const TICKER_KEY = "ticker_symbols";
const TICKER_DEFAULTS = ["HBL", "OGDC", "PPL", "LUCK", "ENGRO", "MCB", "UBL", "PSO", "FFC", "SYS"];

function getTickerSymbols() {
    try {
        const saved = JSON.parse(localStorage.getItem(TICKER_KEY) || "[]");
        if (Array.isArray(saved) && saved.length) {
            return [...new Set(saved.map((s) => String(s).toUpperCase()))].slice(0, 20);
        }
    } catch (error) {
        /* use defaults */
    }
    return TICKER_DEFAULTS.slice();
}

function saveTickerSymbols(symbols) {
    const clean = [...new Set(symbols.map((s) => String(s).toUpperCase()).filter(Boolean))].slice(0, 20);
    localStorage.setItem(TICKER_KEY, JSON.stringify(clean));
    return clean;
}

function tickerItemHtml(stock) {
    const pct = stock.change_pct;
    const cls = changeClass(pct);
    const href = `stock.html?symbol=${encodeURIComponent(stock.symbol)}`;
    return `<a class="ticker-item ${cls}" href="${href}">
        <strong>${stock.symbol}</strong>
        <span>${formatPrice(stock.price)}</span>
        <span>${pct == null ? "--" : `${pct > 0 ? "+" : ""}${pct}%`}</span>
    </a>`;
}

function renderTickerChips(symbols) {
    const chips = document.getElementById("tickerChips");
    if (!chips) return;
    chips.innerHTML = symbols.map((symbol) =>
        `<button type="button" class="ticker-chip" data-symbol="${symbol}">${symbol} ×</button>`
    ).join("");
}

async function renderTicker() {
    const track = document.getElementById("tickerTrack");
    if (!track) return;
    const symbols = getTickerSymbols();
    renderTickerChips(symbols);
    try {
        const payload = await fetchJson("/stocks");
        const all = payload.stocks || [];
        window.__allStocks = window.__allStocks || all;
        const list = document.getElementById("stockList");
        if (list && !list.children.length) {
            list.innerHTML = all.map((s) => `<option value="${s.symbol}"></option>`).join("");
        }
        const rows = symbols.map((symbol) =>
            all.find((s) => String(s.symbol).split(" ")[0].toUpperCase() === symbol) ||
            { symbol, price: null, change_pct: null }
        );
        const tape = rows.map(tickerItemHtml).join("");
        track.innerHTML = tape + tape;
    } catch (error) {
        track.innerHTML = `<span class="ticker-loading">${error.message || "Ticker unavailable"}</span>`;
    }
}

function setupTickerControls() {
    const panel = document.getElementById("tickerPanel");
    const edit = document.getElementById("tickerEditBtn");
    if (!panel || !edit) return;
    edit.addEventListener("click", () => {
        panel.hidden = !panel.hidden;
        renderTickerChips(getTickerSymbols());
    });
    document.getElementById("tickerAddBtn").addEventListener("click", () => {
        const input = document.getElementById("tickerAddInput");
        const symbol = (input.value || "").trim().toUpperCase();
        if (!symbol) return;
        const next = saveTickerSymbols(getTickerSymbols().concat(symbol));
        input.value = "";
        renderTickerChips(next);
        renderTicker();
    });
    document.getElementById("tickerResetBtn").addEventListener("click", () => {
        localStorage.removeItem(TICKER_KEY);
        renderTicker();
    });
    document.getElementById("tickerWatchBtn").addEventListener("click", async () => {
        const userId = localStorage.getItem("user_id");
        if (!userId) {
            window.location.href = "auth.html";
            return;
        }
        const watchlist = await fetchJson("/watchlist?user_id=" + userId);
        const symbols = (watchlist || []).map((item) => item.symbol);
        if (symbols.length) saveTickerSymbols(symbols);
        renderTicker();
    });
    document.getElementById("tickerChips").addEventListener("click", (event) => {
        const btn = event.target.closest("[data-symbol]");
        if (!btn) return;
        const next = getTickerSymbols().filter((s) => s !== btn.dataset.symbol);
        saveTickerSymbols(next.length ? next : TICKER_DEFAULTS);
        renderTicker();
    });
}

document.addEventListener("DOMContentLoaded", async () => {
    if (typeof resolveApiBase === "function") await resolveApiBase();
    setupTickerControls();
    renderTicker();
});
