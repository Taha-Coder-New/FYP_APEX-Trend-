let API_BASE = window.location.port === "5000" ? "" : "http://127.0.0.1:5000";

function apiUrl(path) {
    if (!path.startsWith("/")) path = "/" + path;
    return API_BASE + path;
}

async function resolveApiBase() {
    const candidates = [];
    if (window.location.port === "5000") {
        candidates.push("");
    }
    candidates.push("http://127.0.0.1:5000", "http://localhost:5000");
    for (const base of candidates) {
        try {
            const response = await fetch(base + "/health", { cache: "no-store" });
            if (response.ok) {
                API_BASE = base;
                return API_BASE;
            }
        } catch (error) {
            /* try next */
        }
    }
    API_BASE = "http://127.0.0.1:5000";
    return API_BASE;
}
