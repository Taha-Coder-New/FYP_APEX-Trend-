let selectedSymbol = "";

async function loadSymbolDetails(symbol) {
    const host = document.getElementById("symbolDetailsBody");
    if (!symbol) {
        host.innerHTML = `<p class="source-note">Select a symbol in your watchlist for price, volume, and key stats.</p>`;
        return;
    }
    host.innerHTML = `<p class="source-note">Loading ${symbol}...</p>`;
    try {
        const info = await fetchJson("/company/" + encodeURIComponent(symbol));
        renderSymbolDetails(info, { showOpenLink: true });
    } catch (error) {
        host.innerHTML = `<p class="auth-message error">${error.message || "Could not load details."}</p>`;
    }
}

function selectWatchSymbol(symbol) {
    selectedSymbol = symbol;
    document.querySelectorAll("#watchlistBody tr").forEach((row) => {
        row.classList.toggle("row-selected", row.dataset.symbol === symbol);
    });
    loadSymbolDetails(symbol);
}

async function loadWatchlist() {
    if (!localStorage.getItem("user_id")) {
        document.getElementById("notLoggedIn").style.display = "block";
        document.getElementById("watchlistContent").style.display = "none";
        return;
    }
    document.getElementById("notLoggedIn").style.display = "none";
    document.getElementById("watchlistContent").style.display = "block";
    try {
        const response = await fetch(
            apiUrl("/watchlist?user_id=" + localStorage.getItem("user_id")),
            { credentials: "include" }
        );
        const watchlist = await response.json();
        if (!Array.isArray(watchlist)) throw new Error(watchlist.message || watchlist.error || "Could not load watchlist");
        const tbody = document.getElementById("watchlistBody");
        tbody.innerHTML = "";
        if (watchlist.length === 0) {
            document.getElementById("watchlistEmpty").style.display = "block";
            document.getElementById("watchlistTable").style.display = "none";
            selectedSymbol = "";
            loadSymbolDetails("");
            return;
        }
        document.getElementById("watchlistEmpty").style.display = "none";
        document.getElementById("watchlistTable").style.display = "table";
        const priceRes = await fetch(apiUrl("/stocks"));
        const payload = await priceRes.json();
        const prices = payload.stocks || [];
        watchlist.forEach((item) => {
            const live = prices.find((p) => p.symbol === item.symbol) || {};
            const cls = typeof changeClass === "function" ? changeClass(live.change_pct) : "";
            tbody.insertAdjacentHTML("beforeend", `
                <tr class="clickable-row" data-symbol="${item.symbol}">
                    <td>${item.company_name}</td>
                    <td>${item.symbol}</td>
                    <td>${live.price != null ? live.price : "--"}</td>
                    <td class="${cls}">${live.change || "--"}</td>
                    <td>${item.added_at ? new Date(item.added_at).toLocaleDateString() : ""}</td>
                    <td>
                        <button class="predict-btn" onclick="viewPrediction('${item.symbol}')">Predict</button>
                        <button class="remove-btn" onclick="removeFromWatchlist('${item.symbol}')">Remove</button>
                    </td>
                </tr>`);
        });
        const keep = watchlist.some((item) => item.symbol === selectedSymbol)
            ? selectedSymbol
            : watchlist[0].symbol;
        selectWatchSymbol(keep);
    } catch (error) {
        document.getElementById("addMessage").textContent = error.message;
        document.getElementById("addMessage").className = "auth-message error";
    }
}

async function addToWatchlist() {
    const select = document.getElementById("addStockSelect");
    const symbol = select.value.trim().toUpperCase();
    const msg = document.getElementById("addMessage");
    if (!symbol) {
        msg.textContent = "Please select a stock!";
        msg.className = "auth-message error";
        return;
    }
        if (!(window.__allStocks || []).some((s) => s.symbol === symbol)) {
        msg.textContent = "Unknown symbol. Pick one from the suggestions.";
        msg.className = "auth-message error";
        return;
    }
    try {
        const response = await fetch(apiUrl("/watchlist/add"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "include",
            body: JSON.stringify({
                user_id: localStorage.getItem("user_id"),
                symbol,
                company_name: symbol
            })
        });
        const data = await response.json();
        msg.textContent = data.message || (data.success ? "Added" : "Could not add");
        msg.className = data.success ? "auth-message success" : "auth-message error";
        if (data.success) { select.value = ""; loadWatchlist(); }
    } catch (error) {
        msg.textContent = "Error adding stock.";
        msg.className = "auth-message error";
    }
}

async function removeFromWatchlist(symbol) {
    await fetch(apiUrl("/watchlist/remove"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
            user_id: localStorage.getItem("user_id"),
            symbol
        })
    });
    loadWatchlist();
}

function viewPrediction(symbol) {
    window.location.href = "prediction.html?stock=" + encodeURIComponent(symbol);
}

document.addEventListener("DOMContentLoaded", () => {
    const body = document.getElementById("watchlistBody");
    if (body) {
        body.addEventListener("click", (event) => {
            if (event.target.closest("button")) return;
            const row = event.target.closest("tr[data-symbol]");
            if (row) selectWatchSymbol(row.dataset.symbol);
        });
    }
    loadWatchlist();
});
