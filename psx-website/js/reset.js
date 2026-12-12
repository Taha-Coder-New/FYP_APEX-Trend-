async function resetPassword() {
    const params = new URLSearchParams(window.location.search);
    const token = params.get("token");
    const password = document.getElementById("newPassword").value;
    const msg = document.getElementById("resetMessage");
    if (!token || !password) {
        msg.textContent = "Missing token or password.";
        msg.className = "auth-message error";
        return;
    }
    const response = await fetch(apiUrl("/reset-password"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, password })
    });
    const data = await response.json();
    msg.textContent = data.message;
    msg.className = data.success ? "auth-message success" : "auth-message error";
}
