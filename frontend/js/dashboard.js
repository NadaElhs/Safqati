/* ==========================================================================
   dashboard.js — Tableau de bord des offres
   Schéma attendu (TenderResponse) :
     titre, url_source, lieu_execution, estimation_mad, caution_mad,
     date_limite, date_extraction
   Dépend de l'objet global API (getToken, request), défini ailleurs.
   ========================================================================== */

if (!API.getToken()) {
    window.location.href = "/login";
}

(() => {
    "use strict";

    // ---------- Configuration ----------------------------------------------

    const ENDPOINT_OFFRES = "/api/Afficher-mes-offres";
    const ENDPOINT_SCRAPING = "/api/lancer-extraction";

    const COLUMNS = [
        { key: "titre",           label: "Offre",       type: "text" },
        { key: "lieu_execution",  label: "Lieu",        type: "text" },
        { key: "estimation_mad",  label: "Estimation",  type: "number", right: true },
        { key: "caution_mad",     label: "Caution",     type: "number", right: true },
        { key: "date_limite",     label: "Date limite", type: "date" },
        { key: "date_extraction", label: "Extraite le", type: "date" },
        { key: "url_source",      label: "Source",      sortable: false },
    ];

    const state = {
        offres: [],
        query: "",
        sortKey: "date_extraction",
        sortDir: "desc",
    };

    // ---------- Formatage ---------------------------------------------------

    const nombreFR = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
    const dateFR = new Intl.DateTimeFormat("fr-FR", { day: "2-digit", month: "short", year: "numeric" });

    const escapeHTML = (valeur) =>
        String(valeur ?? "").replace(/[&<>"']/g, (c) => (
            { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
        ));

    // Évite les liens javascript: ou data: venant de la base
    const urlSure = (url) => {
        const propre = String(url ?? "").trim();
        return /^https?:\/\//i.test(propre) ? propre : "#";
    };

    // Pydantic sérialise Decimal en chaîne ("12000.00") : on convertit proprement
    const versNombre = (valeur) => {
        if (valeur === null || valeur === undefined || valeur === "") return null;
        const n = Number(valeur);
        return Number.isFinite(n) ? n : null;
    };

    const versDate = (valeur) => {
        if (!valeur) return null;
        const d = new Date(valeur);
        return Number.isNaN(d.getTime()) ? null : d;
    };

    const montant = (valeur) => {
        const n = versNombre(valeur);
        return n === null ? "—" : `${nombreFR.format(n)} MAD`;
    };

    const dateLisible = (valeur) => {
        const d = versDate(valeur);
        return d ? dateFR.format(d) : "—";
    };

    // Urgence de la date limite : l'information que l'utilisateur cherche en premier
    function etatEcheance(valeur) {
        const d = versDate(valeur);
        if (!d) return { classe: "dx-pill--muted", texte: "Non précisée" };

        const jours = Math.ceil((d.getTime() - Date.now()) / 86_400_000);
        if (d.getTime() < Date.now())   return { classe: "dx-pill--muted", texte: "Expirée" };
        if (d.toDateString() === new Date().toDateString()) return { classe: "dx-pill--red",   texte: "Aujourd’hui" };
        if (jours <= 3)  return { classe: "dx-pill--red",   texte: `Dans ${jours} j` };
        if (jours <= 7)  return { classe: "dx-pill--amber", texte: `Dans ${jours} j` };
        return { classe: "dx-pill--green", texte: `Dans ${jours} j` };
    }

    const estUrgente = (offre) => {
        const d = versDate(offre.date_limite);
        if (!d) return false;
        const jours = Math.ceil((d.getTime() - Date.now()) / 86_400_000);
        return d.getTime() >= Date.now() && jours <= 7;
    };

    // ---------- Styles (injectés une seule fois) ----------------------------

    // ---------- Rendu -------------------------------------------------------

    let tbody, table, compteur;

    const messageLigne = (html, classe = "") =>
        `<tr><td colspan="${COLUMNS.length}" class="dx-message ${classe}">${html}</td></tr>`;

    function squelette(lignes = 5) {
        const ligne = `<tr>${COLUMNS.map(() => `<td><span class="dx-skel"></span></td>`).join("")}</tr>`;
        return ligne.repeat(lignes);
    }

    function definirTexte(id, valeur) {
        const el = document.getElementById(id);
        if (el) el.textContent = valeur;
    }

    function rendreEntete() {
        const thead = table.tHead || table.createTHead();
        thead.innerHTML = `<tr>${COLUMNS.map((col) => {
            const triable = col.sortable !== false;
            const actif = state.sortKey === col.key;
            const fleche = actif ? (state.sortDir === "asc" ? "▲" : "▼") : "";
            const aria = actif ? (state.sortDir === "asc" ? "ascending" : "descending") : "none";
            return `<th class="${triable ? "dx-sortable" : ""} ${col.right ? "dx-right" : ""}"
                        ${triable ? `data-key="${col.key}" tabindex="0" aria-sort="${aria}"` : ""}>
                        ${col.label}<span class="dx-arrow" aria-hidden="true">${fleche}</span>
                    </th>`;
        }).join("")}</tr>`;
    }

    function rendreKpis() {
        const total = state.offres.reduce((acc, o) => acc + (versNombre(o.estimation_mad) || 0), 0);
        definirTexte("kpi-total", state.offres.length);
        definirTexte("kpi-budget", `${nombreFR.format(total)} MAD`);
        definirTexte("kpi-urgent", state.offres.filter(estUrgente).length); // facultatif
    }

    function valeurTri(offre, col) {
        const brut = offre[col.key];
        if (col.type === "number") return versNombre(brut);
        if (col.type === "date") {
            const d = versDate(brut);
            return d ? d.getTime() : null;
        }
        return brut ? String(brut).toLowerCase() : null;
    }

    function offresVisibles() {
        const q = state.query.trim().toLowerCase();
        const liste = q
            ? state.offres.filter((o) =>
                [o.titre, o.lieu_execution].some((v) => String(v ?? "").toLowerCase().includes(q)))
            : [...state.offres];

        const col = COLUMNS.find((c) => c.key === state.sortKey) || COLUMNS[0];
        const sens = state.sortDir === "asc" ? 1 : -1;

        return liste.sort((a, b) => {
            const va = valeurTri(a, col);
            const vb = valeurTri(b, col);
            if (va === null && vb === null) return 0;
            if (va === null) return 1;   // les valeurs vides restent toujours en bas
            if (vb === null) return -1;
            const cmp = typeof va === "string" ? va.localeCompare(vb, "fr") : va - vb;
            return cmp * sens;
        });
    }

    function ligneOffre(offre) {
        const echeance = etatEcheance(offre.date_limite);

        return `
            <tr>
                <td class="dx-title"><strong>${escapeHTML(offre.titre)}</strong></td>
                <td>${escapeHTML(offre.lieu_execution || "—")}</td>
                <td class="dx-right">${montant(offre.estimation_mad)}</td>
                <td class="dx-right">${montant(offre.caution_mad)}</td>
                <td>
                    <div>${dateLisible(offre.date_limite)}</div>
                    <span class="dx-pill ${echeance.classe}">${echeance.texte}</span>
                </td>
                <td>${dateLisible(offre.date_extraction)}</td>
                <td>
                    <a class="link-btn" href="${escapeHTML(urlSure(offre.url_source))}"
                       target="_blank" rel="noopener noreferrer">Ouvrir la source</a>
                </td>
            </tr>`;
    }

    function rendreTableau() {
        const liste = offresVisibles();
        compteur.textContent = `${liste.length} sur ${state.offres.length} offres`;

        if (state.offres.length === 0) {
            tbody.innerHTML = messageLigne(
                "Aucune offre ne correspond à votre profil pour le moment. " +
                "Lancez une extraction ou élargissez vos critères dans votre profil."
            );
        } else if (liste.length === 0) {
            tbody.innerHTML = messageLigne(`Aucun résultat pour « ${escapeHTML(state.query)} ».`);
        } else {
            tbody.innerHTML = liste.map(ligneOffre).join("");
        }
    }

    // ---------- Actions -----------------------------------------------------

    function afficherStatut(message, type = "success") {
        const box = document.getElementById("status-alert");
        if (!box) return;
        box.textContent = message;
        box.className = `alert ${type}`;
    }

    async function chargerOffres() {
        tbody.innerHTML = squelette();
        compteur.textContent = "Chargement…";

        try {
            const donnees = await API.request(ENDPOINT_OFFRES);
            state.offres = Array.isArray(donnees) ? donnees : [];
            rendreKpis();
            rendreEntete();
            rendreTableau();
        } catch (err) {
            compteur.textContent = "";
            tbody.innerHTML = messageLigne(
                `${escapeHTML(err.message)}<br><br><button type="button" class="dx-btn" data-retry>Réessayer</button>`,
                "dx-error"
            );
        }
    }

    async function lancerScraping() {
        afficherStatut("Envoi de la tâche au worker Celery…", "success");
        try {
            const data = await API.request(ENDPOINT_SCRAPING, { method: "POST" });
            afficherStatut(`${data.message} (ID : ${data.task_id}). Cliquez sur Actualiser dans quelques instants.`, "success");
        } catch (err) {
            afficherStatut(err.message, "error");
        }
    }

    // ---------- Initialisation ----------------------------------------------

    function creerBarreOutils() {
        const barre = document.createElement("div");
        barre.className = "dx-toolbar";
        barre.innerHTML = `
            <input id="dx-search" class="dx-search" type="search" autocomplete="off"
                   placeholder="Rechercher par titre ou lieu" aria-label="Rechercher une offre">
            <span class="dx-count" aria-live="polite"></span>
            <button type="button" class="dx-btn" id="dx-refresh">Actualiser</button>`;
        table.parentElement.insertBefore(barre, table);

        compteur = barre.querySelector(".dx-count");

        let minuteur;
        barre.querySelector("#dx-search").addEventListener("input", (e) => {
            clearTimeout(minuteur);
            minuteur = setTimeout(() => {
                state.query = e.target.value;
                rendreTableau();
            }, 150);
        });
        barre.querySelector("#dx-refresh").addEventListener("click", chargerOffres);
    }

    function changerTri(cle) {
        if (state.sortKey === cle) {
            state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        } else {
            state.sortKey = cle;
            state.sortDir = "asc";
        }
        rendreEntete();
        rendreTableau();
    }

    function init() {
        tbody = document.getElementById("table-offres");
        if (!tbody) {
            console.warn("dashboard.js : élément #table-offres introuvable.");
            return;
        }
        table = tbody.closest("table");

        creerBarreOutils();
        rendreEntete();

        const thead = table.tHead;
        thead.addEventListener("click", (e) => {
            const th = e.target.closest("th[data-key]");
            if (th) changerTri(th.dataset.key);
        });
        thead.addEventListener("keydown", (e) => {
            const th = e.target.closest("th[data-key]");
            if (th && (e.key === "Enter" || e.key === " ")) {
                e.preventDefault();
                changerTri(th.dataset.key);
            }
        });

        tbody.addEventListener("click", (e) => {
            if (e.target.closest("[data-retry]")) chargerOffres();
        });

        chargerOffres();
    }

    // Fonctions appelées depuis le HTML (onclick="lancerScraping()")
    window.lancerScraping = lancerScraping;
    window.chargerOffres = chargerOffres;

    window.addEventListener("DOMContentLoaded", init);
})();