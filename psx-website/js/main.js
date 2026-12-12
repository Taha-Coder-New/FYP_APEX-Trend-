function searchStocks() {
    const input = document.getElementById("searchInput");
    if (!input) return;
    const q = input.value.toLowerCase();
    const all = window.__allStocks || [];
    const filtered = all.filter((s) =>
        s.symbol.toLowerCase().includes(q) || String(s.sector || "").toLowerCase().includes(q)
    );
    if (typeof renderStockRows === "function") {
        renderStockRows(filtered, true);
    }
}
