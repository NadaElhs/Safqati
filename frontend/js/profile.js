if (!API.getToken()) {
    window.location.href = "/login";
}

const params = new URLSearchParams(window.location.search);
const isOnboarding = params.get("onboarding") === "1";

function afficherAlerteProfil(message, type = "success") {
    const box = document.getElementById("profile-alert");
    box.textContent = message;
    box.className = type ? `alert ${type}` : "alert";
}

function texteVersListe(valeur) {
    return valeur
        .split(",")
        .map(item => item.trim())
        .filter(item => item.length > 0);
}

async function chargerProfil() {
    if (isOnboarding) {
        afficherAlerteProfil(
            "Bienvenue ! Renseignez vos préférences de recherche pour accéder au tableau de bord.",
            "success"
        );
        return;
    }

    try {
        const profil = await API.request("/api/profile");
        document.getElementById("zones").value = (profil.zones_intervention || []).join(", ");
        document.getElementById("plafond-estimation").value = profil.plafond_estimation_mad ?? "";
        document.getElementById("plafond-caution").value = profil.plafond_caution_mad ?? "";
        document.getElementById("categories").value = (profil.sous_categories_acceptees || []).join(", ");
    } catch (err) {
        // Si l'utilisateur va manuellement sur /profil avant de l'avoir créé
        afficherAlerteProfil("Renseignez vos préférences pour créer votre profil.", "success");
    }
}

document.getElementById("profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    afficherAlerteProfil("", "");

    const estimationVal = document.getElementById("plafond-estimation").value;
    const cautionVal = document.getElementById("plafond-caution").value;

    const payload = {
        zones_intervention: texteVersListe(document.getElementById("zones").value),
        plafond_estimation_mad: estimationVal !== "" ? Number(estimationVal) : null,
        plafond_caution_mad: cautionVal !== "" ? Number(cautionVal) : null,
        sous_categories_acceptees: texteVersListe(document.getElementById("categories").value),
    };

    try {
        await API.request("/api/profile", {
            method: "PUT",
            body: JSON.stringify(payload),
        });

        afficherAlerteProfil("Profil enregistré ! Redirection vers le tableau de bord...", "success");
        setTimeout(() => {
            window.location.href = "/";
        }, 1000);
    } catch (err) {
        afficherAlerteProfil(err.message, "error");
    }
});

window.addEventListener("DOMContentLoaded", chargerProfil);