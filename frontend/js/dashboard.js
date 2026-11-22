// Vérification immédiate : si pas de token, retour au login
if (!API.getToken()) {
    window.location.href = "/login";
}

function afficherStatut(message, type = "success") {
    const box = document.getElementById("status-alert");
    box.textContent = message;
    box.className = `alert ${type}`;
}

async function lancerScraping() {
    afficherStatut("Envoi de la tâche au worker Celery...", "success");
    try {
        const data = await API.request("/api/lancer-extraction", { method: "POST" });
        afficherStatut(`${data.message} (ID : ${data.task_id})`, "success");
    } catch (err) {
        afficherStatut(err.message, "error");
    }
}

async function chargerOffres() {
    const tbody = document.getElementById("table-offres");
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;">Chargement des offres...</td></tr>`;

    try {
        const offres = await API.request("/api/Afficher-mes-offres");
        document.getElementById("kpi-total").textContent = offres.length;

        const budgetTotal = offres.reduce((acc, o) => acc + (Number(o.estimation_mad) || 0), 0);
        document.getElementById("kpi-budget").textContent = budgetTotal.toLocaleString("fr-FR") + " MAD";

        if (offres.length === 0) {
            tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:#64748b;">Aucune offre en base. Lancez un scraping pour commencer.</td></tr>`;
            return;
        }

        tbody.innerHTML = offres.map(offre => {
            const dateLimite = offre.date_limite
                ? new Date(offre.date_limite).toLocaleDateString("fr-FR")
                : "Non précisée";

            const badges = (offre.sous_categories || [])
                .map(cat => `<span class="badge">${cat}</span>`)
                .join("");

            return `
                <tr>
                    <td><strong>${offre.reference_id}</strong></td>
                    <td>${offre.titre}</td>
                    <td>${offre.lieu_execution || "-"}</td>
                    <td>${offre.estimation_mad ? Number(offre.estimation_mad).toLocaleString("fr-FR") + " MAD" : "-"}</td>
                    <td>${offre.caution_mad ? Number(offre.caution_mad).toLocaleString("fr-FR") + " MAD" : "-"}</td>
                    <td>${dateLimite}</td>
                    <td>${badges || "-"}</td>
                    <td><a class="link-btn" href="${offre.url_source}" target="_blank">Ouvrir ↗</a></td>
                </tr>
            `;
        }).join("");
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:#dc2626;">${err.message}</td></tr>`;
    }
}

window.addEventListener("DOMContentLoaded", chargerOffres);