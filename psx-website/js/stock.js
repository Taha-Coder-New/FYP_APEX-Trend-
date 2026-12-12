let priceChart = null;
let predictChart = null;
let priceRange = "1y";

const PRICE_RANGES = [
    ["1d", "1D"],
    ["5d", "5D"],
    ["1m", "1M"],
    ["3m", "3M"],
    ["6m", "6M"],
    ["ytd", "YTD"],
    ["1y", "1Y"],
    ["5y", "5Y"],
    ["all", "All"]
];

function stockSymbol() {
    const params = new URLSearchParams(window.location.search);
    return (params.get("symbol") || "HBL").split(" ")[0].toUpperCase();
}

function destroyChart(chart) {
    if (chart) chart.destroy();
}

function chartXAxis(dates) {
    return {
        categories: dates,
        tickPlacement: "on",
        labels: {
            rotate: 0,
            hideOverlappingLabels: true,
            trim: false,
            style: { fontSize: "11px" },
            formatter: axisDateFormatter(dates, 8)
        }
    };
}

function priceOptions(dates, prices, name) {
    return {
        chart: { type: "area", height: 360, toolbar: { show: true }, zoom: { enabled: true } },
        series: [{ name: name || "Close", data: prices }],
        xaxis: chartXAxis(dates),
        stroke: { curve: "smooth", width: 2 },
        colors: ["#0b7a3e"],
        fill: { type: "gradient", gradient: { shadeIntensity: 1, opacityFrom: 0.35, opacityTo: 0.05 } },
        dataLabels: { enabled: false },
        yaxis: { labels: { formatter: (v) => Number(v).toFixed(2) } },
        tooltip: {
            x: { formatter: (_val, opts) => dates[opts.dataPointIndex] || "" },
            y: { formatter: (v) => `PKR ${Number(v).toFixed(2)}` }
        }
    };
}

function predictOptions(result) {
    const futureDates = result.dates.concat(["Next day"]);
    const futurePrices = result.prices.concat([null]);
    const fitted = (result.regression_line || []).concat([result.predicted_next_close]);
    return {
        chart: { type: "line", height: 360, toolbar: { show: true } },
        series: [
            { name: "Actual close", data: futurePrices },
            { name: `MA (${result.ma_period})`, data: (result.moving_average || []).concat([null]) },
            { name: "Trained regression", data: fitted }
        ],
        xaxis: chartXAxis(futureDates),
        stroke: { width: [2, 2, 2], curve: "smooth", dashArray: [0, 6, 0] },
        colors: ["#0b7a3e", "#12324d", "#c0392b"],
        dataLabels: { enabled: false },
        yaxis: { labels: { formatter: (v) => (v == null ? "" : Number(v).toFixed(2)) } },
        legend: { position: "top" },
        tooltip: {
            x: { formatter: (_val, opts) => futureDates[opts.dataPointIndex] || "" }
        }
    };
}

function gaugeSvg(position) {
    const cx = 140;
    const cy = 118;
    const radius = 88;
    const needle = position == null ? 0.5 : Math.max(0, Math.min(1, Number(position)));
    const angle = Math.PI * (1 - needle);
    const nx = cx + Math.cos(angle) * (radius - 8);
    const ny = cy - Math.sin(angle) * (radius - 8);
    const colors = ["#f23645", "#f77c3c", "#c0c5ce", "#4caf7a", "#0b7a3e"];
    const segments = colors.map((color, i) => {
        const start = Math.PI * (1 - i / 5);
        const end = Math.PI * (1 - (i + 1) / 5);
        const x1 = cx + Math.cos(start) * radius;
        const y1 = cy - Math.sin(start) * radius;
        const x2 = cx + Math.cos(end) * radius;
        const y2 = cy - Math.sin(end) * radius;
        return `<path d="M ${x1} ${y1} A ${radius} ${radius} 0 0 1 ${x2} ${y2}" fill="none" stroke="${color}" stroke-width="16" stroke-linecap="butt"/>`;
    }).join("");
    return `
        <svg class="rating-gauge" viewBox="0 0 280 150" role="img">
            ${segments}
            <line x1="${cx}" y1="${cy}" x2="${nx}" y2="${ny}" stroke="#12324d" stroke-width="3.5" stroke-linecap="round"/>
            <circle cx="${cx}" cy="${cy}" r="6" fill="#12324d"/>
        </svg>
        <div class="rating-scale">
            <span>Strong Sell</span><span>Sell</span><span>Neutral</span><span>Buy</span><span>Strong Buy</span>
        </div>`;
}

function renderRatingPanel(hostId, title, rating, extraHtml, href) {
    const host = document.getElementById(hostId);
    if (!host) return;
    if (!rating || rating.label == null) {
        host.innerHTML = `
            <h3>${title}</h3>
            ${gaugeSvg(0.5)}
            <p class="rating-label muted">No rating available</p>
            ${extraHtml || ""}`;
        return;
    }
    host.innerHTML = `
        <h3>${title}</h3>
        ${gaugeSvg(rating.position)}
        <p class="rating-label">${rating.label}</p>
        ${extraHtml || ""}
        ${href ? `<a class="rating-source" href="${href}" target="_blank" rel="noopener">Open on TradingView</a>` : ""}`;
}

async function loadRatings() {
    const symbol = stockSymbol();
    try {
        const data = await fetchJson("/ratings/" + encodeURIComponent(symbol));
        const tech = data.technical || {};
        const analyst = data.analyst || {};
        const techExtra = `
            <p class="rating-breakdown">
                Moving averages: <strong>${(tech.moving_averages && tech.moving_averages.label) || "--"}</strong>
                · Oscillators: <strong>${(tech.oscillators && tech.oscillators.label) || "--"}</strong>
            </p>`;
        const analystExtra = analyst.total
            ? `<p class="rating-breakdown">
                    <span class="${analyst.buy ? "positive" : ""}">${analyst.buy} Buy</span> ·
                    ${analyst.hold} Hold ·
                    <span class="${analyst.sell ? "negative" : ""}">${analyst.sell} Sell</span>
                    (${analyst.total} analyst${analyst.total === 1 ? "" : "s"})
               </p>`
            : `<p class="rating-breakdown">No analyst coverage on TradingView yet.</p>`;
        renderRatingPanel(
            "technicalRating",
            "Technical",
            tech,
            techExtra,
            `https://www.tradingview.com/symbols/PSX-${symbol}/technicals/`
        );
        renderRatingPanel(
            "analystRating",
            "Analyst Rating",
            analyst.total ? analyst : null,
            analystExtra,
            `https://www.tradingview.com/symbols/PSX-${symbol}/forecast/`
        );
    } catch (error) {
        ["technicalRating", "analystRating"].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.innerHTML = `<p class="auth-message error">${error.message || "Could not load TradingView ratings."}</p>`;
        });
    }
}

function renderNews(symbol) {
    const host = document.getElementById("tvNews");
    host.innerHTML = "";
    const wrap = document.createElement("div");
    wrap.className = "tradingview-widget-container";
    wrap.innerHTML = '<div class="tradingview-widget-container__widget"></div>';
    const script = document.createElement("script");
    script.src = "https://s3.tradingview.com/external-embedding/embed-widget-timeline.js";
    script.async = true;
    script.text = JSON.stringify({
        feedMode: "symbol",
        symbol: "PSX:" + symbol,
        isTransparent: false,
        displayMode: "regular",
        width: "100%",
        height: 480,
        colorTheme: "light",
        locale: "en"
    });
    wrap.appendChild(script);
    host.appendChild(wrap);
}

function fillStats(info) {
    const money = (value) => {
        if (value == null || value === "") return "--";
        const number = Number(value);
        return Number.isNaN(number) ? value : formatPrice(number);
    };
    const rows = [
        ["Name", info.name || "--"],
        ["Exchange", info.exchange || "Pakistan Stock Exchange"],
        ["Market cap", info.market_cap || "--"],
        ["Today's high", money(info.high ?? info.day_high)],
        ["Today's low", money(info.low ?? info.day_low)],
        ["Prev. close", money(info.previous_close)],
        ["52w high", money(info.week52_high)],
        ["52w low", money(info.week52_low)],
        ["Volume", info.volume == null || info.volume === "" ? "--" : Number(String(info.volume).replace(/,/g, "")).toLocaleString("en-PK")]
    ];
    document.getElementById("companyStats").innerHTML = rows
        .map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`)
        .join("");
    document.getElementById("companyProfile").textContent = info.profile || "Company profile is loaded from PSX when available.";
    const link = document.getElementById("companyLink");
    link.href = info.website || `https://dps.psx.com.pk/company/${info.symbol}`;
}

async function loadQuoteAndInfo() {
    const symbol = stockSymbol();
    document.title = `Apex Trend$ | ${symbol}`;
    document.getElementById("quoteSymbol").textContent = symbol;
    try {
        const info = await fetchJson("/company/" + encodeURIComponent(symbol));
        document.getElementById("quoteName").textContent = info.name || symbol;
        document.getElementById("quotePrice").textContent = formatPrice(info.price || info.last_price);
        const pct = info.change_pct;
        const changeEl = document.getElementById("quoteChange");
        changeEl.textContent = pct == null ? "--" : `${pct > 0 ? "+" : ""}${pct}%`;
        changeEl.className = `change ${changeClass(pct)}`;
        fillStats(info);
        renderSymbolDetails(info);
    } catch (error) {
        showBanner(error.message || "Could not load company info.");
    }
}

function mountRangeBar() {
    const bar = document.getElementById("priceRange");
    bar.innerHTML = PRICE_RANGES.map(([id, label]) =>
        `<button type="button" data-range="${id}" class="${id === priceRange ? "active" : ""}" role="tab">${label}</button>`
    ).join("");
    bar.addEventListener("click", (event) => {
        const button = event.target.closest("button[data-range]");
        if (!button || button.dataset.range === priceRange) return;
        priceRange = button.dataset.range;
        bar.querySelectorAll("button").forEach((el) => el.classList.toggle("active", el === button));
        loadPriceChart().catch((error) => showBanner(error.message || "Price chart failed."));
    });
}

async function loadPriceChart() {
    const symbol = stockSymbol();
    const history = await fetchJson(`/stock/${encodeURIComponent(symbol)}?period=${priceRange}`);
    destroyChart(priceChart);
    priceChart = new ApexCharts(document.getElementById("priceChart"), priceOptions(history.dates, history.prices, history.name));
    priceChart.render();
}

async function loadPrediction() {
    const symbol = stockSymbol();
    const period = document.getElementById("predictPeriod").value;
    const button = document.getElementById("predictBtn");
    button.disabled = true;
    button.textContent = "Training...";
    try {
        const result = await fetchJson(`/predict/${encodeURIComponent(symbol)}?period=${period}`);
        document.getElementById("predictMetrics").innerHTML = `
            <div><span>Next close</span><strong>PKR ${result.predicted_next_close}</strong></div>
            <div><span>Trend</span><strong class="${result.trend === "Upward" ? "positive" : "negative"}">${result.trend}</strong></div>
            <div><span>Train R²</span><strong>${result.train_r2}</strong></div>
            <div><span>Test R²</span><strong>${result.test_r2}</strong></div>
            <div><span>MAE</span><strong>${result.test_mae}</strong></div>
        `;
        destroyChart(predictChart);
        predictChart = new ApexCharts(document.getElementById("predictChart"), predictOptions(result));
        predictChart.render();
    } catch (error) {
        document.getElementById("predictMetrics").innerHTML = `<p class="auth-message error">${error.message}</p>`;
    } finally {
        button.disabled = false;
        button.textContent = "Train & predict";
    }
}

document.addEventListener("DOMContentLoaded", async () => {
    await resolveApiBase();
    const symbol = stockSymbol();
    renderNews(symbol);
    loadRatings();
    await loadQuoteAndInfo();
    try {
        await loadPriceChart();
    } catch (error) {
        showBanner(error.message || "Price chart failed.");
    }
    mountRangeBar();
    document.getElementById("predictPeriod").addEventListener("change", loadPrediction);
    document.getElementById("predictBtn").addEventListener("click", loadPrediction);
    loadPrediction();
});
