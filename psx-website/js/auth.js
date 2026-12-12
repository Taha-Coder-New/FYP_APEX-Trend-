function showTab(tab) {
    document.getElementById("loginTab").style.display = "none";
    document.getElementById("registerTab").style.display = "none";
    document.getElementById("forgotTab").style.display = "none";
    document.querySelectorAll(".tab-btn").forEach((btn) => btn.classList.remove("active"));
    if (tab === "login") {
        document.getElementById("loginTab").style.display = "block";
        document.querySelectorAll(".tab-btn")[0].classList.add("active");
    } else if (tab === "register") {
        document.getElementById("registerTab").style.display = "block";
        document.querySelectorAll(".tab-btn")[1].classList.add("active");
    } else {
        document.getElementById("forgotTab").style.display = "block";
    }
}

async function loginUser() {
    const email = document.getElementById("loginEmail").value;
    const password = document.getElementById("loginPassword").value;
    const msg = document.getElementById("loginMessage");
    if (!email || !password) {
        msg.textContent = "Please fill in all fields!";
        msg.className = "auth-message error";
        return;
    }
    try {
        const response = await fetch(apiUrl("/login"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "include",
            body: JSON.stringify({ email, password })
        });
        const data = await response.json();
        if (data.success) {
            localStorage.setItem("user_name", data.name);
            localStorage.setItem("user_id", data.id);
            msg.textContent = "Login successful! Redirecting...";
            msg.className = "auth-message success";
            setTimeout(() => { window.location.href = "index.html"; }, 800);
        } else {
            msg.textContent = data.message;
            msg.className = "auth-message error";
        }
    } catch (error) {
        msg.textContent = "Server error. Start python app.py.";
        msg.className = "auth-message error";
    }
}

async function registerUser() {
    const name = document.getElementById("registerName").value;
    const email = document.getElementById("registerEmail").value;
    const password = document.getElementById("registerPassword").value;
    const msg = document.getElementById("registerMessage");
    if (!name || !email || !password) {
        msg.textContent = "Please fill in all fields!";
        msg.className = "auth-message error";
        return;
    }
    try {
        const response = await fetch(apiUrl("/register"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, email, password })
        });
        const data = await response.json();
        if (data.success) {
            msg.textContent = data.message + " Please login!";
            msg.className = "auth-message success";
            setTimeout(() => showTab("login"), 1200);
        } else {
            msg.textContent = data.message;
            msg.className = "auth-message error";
        }
    } catch (error) {
        msg.textContent = "Server error. Start python app.py.";
        msg.className = "auth-message error";
    }
}

async function forgotPassword() {
    const email = document.getElementById("forgotEmail").value;
    const msg = document.getElementById("forgotMessage");
    if (!email) {
        msg.textContent = "Please enter your email!";
        msg.className = "auth-message error";
        return;
    }
    try {
        const response = await fetch(apiUrl("/forgot-password"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email })
        });
        const data = await response.json();
        msg.textContent = data.message;
        msg.className = data.success ? "auth-message success" : "auth-message error";
    } catch (error) {
        msg.textContent = "Server error. Start python app.py.";
        msg.className = "auth-message error";
    }
}
