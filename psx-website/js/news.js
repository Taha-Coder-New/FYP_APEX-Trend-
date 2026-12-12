function toneClass(tone) {
    if (tone === "positive" || tone === "Uptrend" || tone === "Strong Buy" || tone === "Buy") return "positive";
    if (tone === "cautious" || tone === "Downtrend" || tone === "Strong Sell" || tone === "Sell") return "negative";
    return "";
}

function headlineList(items) {
    if (!items || !items.length) {
        return `<p class="source-note">No recent headlines for this symbol.</p>`;
    }
    return `<ul class="news-headlines">${items.map((item) => `
        <li>
            <a href="${item.url}" target="_blank" rel="noopener">${item.title}</a>
            <span>${item.source}${item.published ? " · " + item.published : ""}</span>
        </li>`).join("")}</ul>`;
}

function newsCard(stock) {
    const pct = stock.change_pct;
    const changeText = pct == null ? "--" : `${pct > 0 ? "+" : ""}${pct}%`;
    const trend = stock.trend || {};
    const analysts = stock.analysts || {};
    const critics = stock.critics || {};
    return `
        <article class="news-stock-card">
            <header class="news-stock-head">
                <div>
                    <a class="news-symbol" href="stock.html?symbol=${encodeURIComponent(stock.symbol)}">${stock.symbol}</a>
                    <p class="quote-name">${stock.name || stock.symbol}</p>
                </div>
                <div class="news-price-box">
                    <p class="price">${formatPrice(stock.price)}</p>
                    <p class="change ${changeClass(pct)}">${changeText}</p>
                </div>
            </header>
            <div class="news-insight-grid">
                <div>
                    <h3>Trend</h3>
                    <p class="news-chip ${toneClass(trend.label)}">${trend.label || "--"}</p>
                    <p>${trend.detail || "Trend unavailable."}</p>
                </div>
                <div>
                    <h3>Analysts think</h3>
                    <p class="news-chip ${toneClass(analysts.label)}">${analysts.label || "--"}</p>
                    <p>${analysts.summary || "No analyst consensus."}</p>
                </div>
                <div>
                    <h3>Critics say</h3>
                    <p class="news-chip ${toneClass(critics.tone)}">${critics.tone === "unavailable" ? "Quiet" : (critics.tone || "mixed")}</p>
                    <p>${critics.summary || "No critic summary."}</p>
                </div>
            </div>
            <h3>Latest news</h3>
            ${headlineList(stock.headlines)}
            <a class="btn news-open-btn" href="stock.html?symbol=${encodeURIComponent(stock.symbol)}">Open ${stock.symbol}</a>
        </article>`;
}

async function loadNewsDesk(symbol) {
    const desk = document.getElementById("newsDesk");
    const market = document.getElementById("marketHeadlines");
    const note = document.getElementById("newsSource");
    const wanted = (symbol || "").trim().toUpperCase();
    if (wanted) {
        desk.insertAdjacentHTML("afterbegin", `<p class="source-note" id="newsLookupStatus">Looking up ${wanted}...</p>`);
    }
    try {
        const path = wanted ? `/news-desk?symbol=${encodeURIComponent(wanted)}` : "/news-desk";
        const payload = await fetchJson(path);
        if (payload.error) throw new Error(payload.error);
        if (note && payload.fetched_at) {
            note.textContent = `${payload.source}. Updated ${new Date(payload.fetched_at).toLocaleString()}`;
        }
        if (market && payload.market) market.innerHTML = headlineList(payload.market);
        const stocks = payload.stocks || [];
        desk.innerHTML = stocks.length
            ? stocks.map(newsCard).join("")
            : `<p class="source-note">No stock news cards yet.</p>`;
        if (wanted) {
            const card = document.querySelector(".news-stock-card");
            if (card) {
                card.classList.add("news-stock-focus");
                card.scrollIntoView({ behavior: "smooth", block: "start" });
            }
        }
    } catch (error) {
        showBanner(error.message || "Could not load the news desk.");
        desk.innerHTML = `<p class="auth-message error">${error.message}</p>`;
    }
}

document.addEventListener("DOMContentLoaded", () => {
    const input = document.getElementById("newsSymbol");
    const button = document.getElementById("newsLookupBtn");
    const params = new URLSearchParams(window.location.search);
    const fromQuery = (params.get("symbol") || "").trim().toUpperCase();
    if (fromQuery && input) input.value = fromQuery;

    async function lookup(symbol, requireSymbol) {
        const wanted = (symbol || "").trim().toUpperCase();
        if (requireSymbol && !wanted) {
            showBanner("Type a PSX symbol first, e.g. HBL or LUCK.");
            input.focus();
            return;
        }
        button.disabled = true;
        button.textContent = wanted ? `Looking up ${wanted}...` : "Loading...";
        try {
            await resolveApiBase();
            await loadNewsDesk(wanted);
        } finally {
            button.disabled = false;
            button.textContent = "Show this stock";
        }
    }

    button.addEventListener("click", (event) => {
        event.preventDefault();
        lookup(input.value, true);
    });
    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
            event.preventDefault();
            lookup(input.value, true);
        }
    });
    lookup(fromQuery, false);
});
