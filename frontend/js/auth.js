function switchTab(mode) {
    const loginForm = document.getElementById("login-form");
    const registerForm = document.getElementById("register-form");
    const tabLogin = document.getElementById("tab-login");
    const tabRegister = document.getElementById("tab-register");

    afficherAlerte("");

    if (mode === "login") {
        loginForm.classList.remove("hidden");
        registerForm.classList.add("hidden");
        tabLogin.classList.add("active");
        tabRegister.classList.remove("active");
    } else {
        loginForm.classList.add("hidden");
        registerForm.classList.remove("hidden");
        tabLogin.classList.remove("active");
        tabRegister.classList.add("active");
    }
}

function afficherAlerte(message, type = "") {
    const box = document.getElementById("auth-alert");
    box.textContent = message;
    box.className = type ? `alert ${type}` : "alert";
}

document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    afficherAlerte("");

    const email = document.getElementById("login-email").value.trim();
    const mot_de_passe = document.getElementById("login-password").value;

    try {
        const data = await API.request("/api/auth/login", {
            method: "POST",
            body: JSON.stringify({ email, mot_de_passe })
        });
        API.setToken(data.access_token);

        // Vérifier si l'utilisateur a déjà un profil dans la table company
        try {
            await API.request("/api/profile");
            window.location.href = "/";
        } catch {
            // 404 = pas encore de profil -> direction /profil pour le remplir
            window.location.href = "/profil?onboarding=1";
        }
    } catch (err) {
        afficherAlerte(err.message, "error");
    }
});

document.getElementById("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    afficherAlerte("");

    const payload = {
        raison_sociale: document.getElementById("reg-company").value.trim(),
        ice: document.getElementById("reg-ice").value.trim(),
        email: document.getElementById("reg-email").value.trim(),
        mot_de_passe: document.getElementById("reg-password").value
    };

    try {
        await API.request("/api/auth/register", {
            method: "POST",
            body: JSON.stringify(payload)
        });
        afficherAlerte("Compte créé avec succès ! Vous pouvez maintenant vous connecter.", "success");
        switchTab("login");
        document.getElementById("login-email").value = payload.email;
    } catch (err) {
        afficherAlerte(err.message, "error");
    }
});