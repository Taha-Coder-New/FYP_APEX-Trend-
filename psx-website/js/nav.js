function currentPage() {
    const file = (window.location.pathname.split("/").pop() || "index.html").toLowerCase();
    return file === "" ? "index.html" : file;
}

function renderNav() {
    const loggedIn = Boolean(localStorage.getItem("user_name"));
    const page = currentPage();
    const watch = loggedIn
        ? `<li id="watchlistNav"><a href="watchlist.html" class="${page === "watchlist.html" ? "active" : ""}">Watchlist</a></li>`
        : "";
    const authBits = loggedIn
        ? `<li id="userLink"><a href="#" id="userName"></a></li>
           <li id="logoutLink"><a href="#" id="logoutBtn">Logout</a></li>`
        : `<li id="authLink"><a href="auth.html" class="${page === "auth.html" ? "active" : ""}">Login</a></li>`;

    document.body.insertAdjacentHTML("afterbegin", `
<nav class="navbar">
    <div class="logo"><a href="index.html"><img src="name-logo.png" alt="Home" style="height:1.56em;max-height:none;width:auto;vertical-align:-0.45em;margin-right:6px;"></a>Apex <span>Trend$</span></div>
    <button class="nav-toggle" type="button" id="navToggle">Menu</button>
    <ul class="nav-links" id="navLinks">
        <li><a href="index.html" class="${page === "index.html" ? "active" : ""}">Home</a></li>
        <li><a href="stocks.html" class="${page === "stocks.html" ? "active" : ""}">Stocks</a></li>
        <li><a href="news.html" class="${page === "news.html" ? "active" : ""}">News</a></li>
        <li><a href="prediction.html" class="${page === "prediction.html" ? "active" : ""}">Prediction</a></li>
        ${watch}
        ${authBits}
    </ul>
</nav>
<div class="ticker-wrap">
    <div class="ticker-label">LIVE</div>
    <div class="ticker-track" id="tickerTrack"><span class="ticker-loading">Loading market tape...</span></div>
    <button type="button" class="ticker-edit" id="tickerEditBtn">Customize</button>
</div>
<div class="ticker-panel" id="tickerPanel" hidden>
    <p>Choose symbols for your personal ticker (saved in this browser).</p>
    <div class="ticker-panel-row">
        <input list="stockList" id="tickerAddInput" placeholder="Add symbol, e.g. HBL">
        <button type="button" class="btn" id="tickerAddBtn">Add</button>
        <button type="button" class="btn ticker-ghost" id="tickerWatchBtn">Use watchlist</button>
        <button type="button" class="btn ticker-ghost" id="tickerResetBtn">Reset defaults</button>
    </div>
    <div class="ticker-chips" id="tickerChips"></div>
</div>`);

    document.body.insertAdjacentHTML("beforeend", `
<footer class="site-footer">
    Market snapshot from the Pakistan Stock Exchange Data Portal. Predictions are a trained Linear Regression model, not financial advice.
</footer>`);

    const nameEl = document.getElementById("userName");
    if (nameEl) nameEl.textContent = localStorage.getItem("user_name");

    const toggle = document.getElementById("navToggle");
    const links = document.getElementById("navLinks");
    if (toggle && links) {
        toggle.addEventListener("click", () => links.classList.toggle("open"));
    }

    const logoutBtn = document.getElementById("logoutBtn");
    if (logoutBtn) {
        logoutBtn.addEventListener("click", async (event) => {
            event.preventDefault();
            await fetch(apiUrl("/logout"), { method: "POST", credentials: "include" });
            localStorage.removeItem("user_name");
            localStorage.removeItem("user_id");
            window.location.href = "auth.html";
        });
    }
}

document.addEventListener("DOMContentLoaded", renderNav);

document.addEventListener("DOMContentLoaded", async () => {
    if (!localStorage.getItem("user_name")) return;
    try {
        const res = await fetch(apiUrl("/me"), { credentials: "include" });
        const me = await res.json();
        if (!me.logged_in) {
            localStorage.removeItem("user_name");
            localStorage.removeItem("user_id");
            window.location.reload();
        }
    } catch (e) { /* server unreachable: leave things as they are */ }
});
