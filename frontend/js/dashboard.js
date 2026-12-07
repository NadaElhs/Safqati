(() => {
    if (!API.getToken()) { window.location.replace('/login'); return; }
    const $ = id => document.getElementById(id);
    const tbody = $('table-offres');
    let offers = [];
    let loaded = false;
    let analyses = new Map();
    const number = new Intl.NumberFormat('fr-MA',{maximumFractionDigits:2});
    const formatMoney = value => value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? '—' : `${number.format(Number(value))} MAD`;
    // Les dates limites sans fuseau sont des heures locales du Maroc.
    const moroccoNow = () => {
        const parts = new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Casablanca',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).formatToParts(new Date());
        const v = Object.fromEntries(parts.map(p=>[p.type,p.value]));
        return Date.UTC(+v.year,+v.month-1,+v.day,+v.hour,+v.minute,+v.second);
    };
    function deadline(value) {
        if (!value) return NaN;
        const text = String(value);
        return Date.parse(/(?:Z|[+-]\d\d:\d\d)$/i.test(text) ? text : `${text}Z`);
    }
    function delta(value) {
        const explicit = /(?:Z|[+-]\d\d:\d\d)$/i.test(String(value));
        return (deadline(value) - (explicit ? Date.now() : moroccoNow())) / 86400000;
    }
    function formatDate(value) {
        const ms = deadline(value);
        if (!Number.isFinite(ms)) return 'Non précisée';
        return new Intl.DateTimeFormat('fr-FR',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',timeZone:/(?:Z|[+-]\d\d:\d\d)$/i.test(String(value))?'Africa/Casablanca':'UTC'}).format(new Date(ms));
    }
    const normalize = s => String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
    function message(text) {
        tbody.replaceChildren(); const row = tbody.insertRow(); const cell = row.insertCell(); cell.colSpan=10;cell.className='empty';cell.textContent=text;
    }
    function safeUrl(value) {
        try { const u = new URL(value); return ['http:','https:'].includes(u.protocol) ? u.href : null; } catch { return null; }
    }
        async function chargerAnalyses() {

        analyses.clear();

        for (const offre of offers) {

            const ref = encodeURIComponent(offre.reference_id);

            const resultat = {
                analysis: null,
                gonogo: null,
                erreur: null
            };

            try {

                resultat.analysis = await API.request(
                    `/api/tenders/${ref}/analysis`
                );

                if (
                    resultat.analysis.status === 'TERMINE' &&
                    resultat.analysis.donnees_extraites
                ) {

                    try {
                        resultat.gonogo = await API.request(
                            `/api/tenders/${ref}/go-nogo`
                        );
                    } catch (err) {
                        resultat.erreur = err.message;
                    }

                }

            } catch (err) {

                resultat.erreur = err.status === 404
                    ? 'DCE indisponible'
                    : err.message;

            }

            analyses.set(offre.reference_id, resultat);
        }
    }
        function creerStatut(status) {

        const statuts = {
            A_PARSER: ['À préparer', 'dce-pending'],
            A_ANALYSER: ['À analyser', 'dce-ready'],
            TERMINE: ['Analysé', 'dce-completed'],
            ERREUR: ['Échec', 'dce-error'],
            EN_COURS: ['En cours', 'dce-ready']
        };

        const [label, classe] = statuts[status] ||
            [status || 'Indisponible', 'dce-pending'];

        const badge = document.createElement('span');

        badge.className = `dce-status ${classe}`;
        badge.textContent = label;

        return badge;
    }
    function creerDecision(decision) {

    const decisions = {
        GO: ['GO', 'decision-go'],
        A_ETUDIER: ['À étudier', 'decision-review'],
        NO_GO: ['NO GO', 'decision-no-go']
    };

    const badge = document.createElement('span');

    const [label, classe] = decisions[decision] ||
        ['—', ''];

    badge.className = `decision ${classe}`;
    badge.textContent = label;

    return badge;
    }
    function afficherAnalyse(offre) {

    const resultat = analyses.get(offre.reference_id);

    const contenu = $('analysis-content');

    $('analysis-title').textContent = offre.titre;

    contenu.replaceChildren();

    const dialog = $('analysis-dialog');

    const donnees = resultat?.analysis?.donnees_extraites;

    if (
        resultat?.analysis?.status !== 'TERMINE' ||
        !donnees
    ) {

        const message = document.createElement('p');

        message.textContent =
            resultat?.analysis?.message_erreur ||
            resultat?.erreur ||
            "Ce DCE ne dispose pas encore de résultats d'analyse.";

        contenu.append(message);

        if (!dialog.open) dialog.showModal();

        return;
    }

    // Informations extraites

    const grille = document.createElement('div');

    grille.className = 'analysis-grid';

    function ajouterCarte(label, valeur) {

        const carte = document.createElement('div');

        carte.className = 'analysis-card';

        const titre = document.createElement('span');
        titre.textContent = label;

        const texte = document.createElement('strong');
        texte.textContent = valeur ?? 'Non disponible';

        carte.append(titre, texte);

        grille.append(carte);
    }

    function montant(valeur, devise) {

        if (valeur == null) return 'Non extrait';

        return `${number.format(valeur)} ${devise || ''}`.trim();
    }

    ajouterCarte(
        'Budget estimé',
        montant(donnees.budget_estime, donnees.devise)
    );

    ajouterCarte(
        'Délai d’exécution',
        donnees.delai_valeur != null
            ? `${donnees.delai_valeur} ${donnees.delai_unite || ''}`
            : 'Non extrait'
    );

    ajouterCarte(
        'Caution provisoire',
        montant(donnees.caution_provisoire, donnees.devise)
    );

    ajouterCarte(
        'Caution définitive',
        donnees.caution_definitive_pourcentage != null
            ? `${donnees.caution_definitive_pourcentage} %`
            : montant(
                donnees.caution_definitive_montant,
                donnees.devise
            )
    );

    ajouterCarte(
        'Score de compatibilité',
        resultat.gonogo
            ? `${resultat.gonogo.score}/100`
            : 'Non disponible'
    );

    const labels = {
        GO: 'GO',
        A_ETUDIER: 'À étudier',
        NO_GO: 'NO GO'
    };

    ajouterCarte(
        'Décision',
        labels[resultat.gonogo?.decision] || 'Non disponible'
    );

    contenu.append(grille);

    // Facteurs de décision

    const titreFacteurs = document.createElement('h3');

    titreFacteurs.className = 'analysis-section-title';
    titreFacteurs.textContent = 'Facteurs de décision';

    contenu.append(titreFacteurs);

    const facteurs = resultat.gonogo?.facteurs || [];

    if (!facteurs.length) {

        const p = document.createElement('p');

        p.textContent = resultat.erreur ||
            'Aucun facteur disponible.';

        contenu.append(p);
    }

    for (const facteur of facteurs) {

        const bloc = document.createElement('div');

        bloc.className = 'analysis-factor';

        if (['positif', 'negatif', 'neutre'].includes(facteur.impact)) {
            bloc.classList.add(facteur.impact);
        }

        const titre = document.createElement('strong');

        titre.textContent = facteur.critere;

        const detail = document.createElement('p');

        detail.textContent = facteur.detail;

        bloc.append(titre, detail);

        contenu.append(bloc);
    }

    // Sources des informations extraites

    const titreSources = document.createElement('h3');

    titreSources.className = 'analysis-section-title';
    titreSources.textContent = 'Sources documentaires';

    contenu.append(titreSources);

    const sources = Object.entries(donnees.sources || {});

    if (!sources.length) {

        const p = document.createElement('p');

        p.textContent = 'Aucune source disponible.';

        contenu.append(p);
    }

    for (const [champ, source] of sources) {

        const bloc = document.createElement('div');

        bloc.className = 'analysis-factor';

        const titre = document.createElement('strong');

        titre.textContent = champ.replaceAll('_', ' ');

        const fichier = document.createElement('p');

        fichier.textContent =
            `${source.fichier || 'Fichier non précisé'} — ` +
            `Page ${source.page ?? 'non précisée'}`;

        const extrait = document.createElement('p');

        extrait.textContent = source.extrait || '';

        bloc.append(titre, fichier, extrait);

        contenu.append(bloc);
    }

    if (!dialog.open) dialog.showModal();
     }
    function render() {
        if (!loaded) return;
        const q = normalize($('search').value.trim());
        const filtered = offers.filter(o=>normalize(`${o.titre ?? ''} ${o.lieu_execution ?? ''}`).includes(q));
        const sort = $('sort').value;
        const finite = (n, fallback) => Number.isFinite(n)?n:fallback;
        filtered.sort((a,b)=>sort==='budget' ? finite(Number(b.estimation_mad),-1)-finite(Number(a.estimation_mad),-1) : sort==='deadline' ? finite(deadline(a.date_limite),Number.MAX_SAFE_INTEGER)-finite(deadline(b.date_limite),Number.MAX_SAFE_INTEGER) : finite(Date.parse(b.date_extraction),0)-finite(Date.parse(a.date_extraction),0));
        $('count').textContent = `${filtered.length} offre${filtered.length===1?'':'s'}`;
        $('page-info').textContent = `${filtered.length} / ${offers.length}`;
        if (!filtered.length) { message(offers.length?'Aucune offre ne correspond à votre recherche.':'Aucune offre compatible. Configurez votre profil ou lancez une veille.'); return; }
        const fragment = document.createDocumentFragment();
        for (const o of filtered) {
            const row = document.createElement('tr');
            for (const value of [o.titre || 'Sans intitulé',o.lieu_execution || '—',formatMoney(o.estimation_mad),formatMoney(o.caution_mad)]) row.insertCell().textContent=value;
            const cell = row.insertCell(); const date = document.createElement('span'); date.className='deadline';date.textContent=formatDate(o.date_limite);cell.append(date);
            const d=delta(o.date_limite);
            if (Number.isFinite(d)&&d<=7) {const badge=document.createElement('span');badge.className=`badge ${d<0?'expired':'urgent'}`;badge.textContent=d<0?'Expirée':d<1?'Moins de 24 h':`J−${Math.ceil(d)}`;cell.append(badge);}
            // Résultats du module C

            const resultat = analyses.get(o.reference_id);

            // État du DCE
            const statusCell = row.insertCell();

            statusCell.append(
                creerStatut(resultat?.analysis?.status)
            );

            // Score
            const scoreCell = row.insertCell();

            scoreCell.textContent =
                resultat?.gonogo?.score != null
                    ? `${resultat.gonogo.score}/100`
                    : '—';

            // Décision
            const decisionCell = row.insertCell();

            decisionCell.append(
                creerDecision(resultat?.gonogo?.decision)
            );

            // Bouton de consultation
            const analysisCell = row.insertCell();

            const detailsButton = document.createElement('button');

            detailsButton.className = 'btn secondary analysis-action';
            detailsButton.textContent = 'Détails';

            detailsButton.onclick = () => afficherAnalyse(o);

            analysisCell.append(detailsButton);
            
            const linkCell=row.insertCell();const url=safeUrl(o.url_source);
            if (url) {const a=document.createElement('a');a.className='source';a.href=url;a.target='_blank';a.rel='noopener noreferrer';a.textContent='Consulter ↗';linkCell.append(a);}else linkCell.textContent='—';
            fragment.append(row);
        }
        tbody.replaceChildren(fragment);
    }
    async function load() {
        await withButton($('refresh'),async()=>{
            if (!loaded) message('Chargement des offres…');
            try {
                const result=await API.request('/api/Afficher-mes-offres');
                if (!Array.isArray(result)) throw new Error('Réponse des offres invalide.');
                offers = result;
                loaded = true;

                await chargerAnalyses();
                $('kpi-total').textContent=offers.length;
                $('kpi-budget').textContent=number.format(offers.reduce((s,o)=>s+(Number(o.estimation_mad)||0),0))+' MAD';
                $('kpi-urgent').textContent=offers.filter(o=>{const d=delta(o.date_limite);return d>=0&&d<=7;}).length;
                $('updated').textContent='Actualisé à '+new Date().toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'});
                render();
            } catch(err) { if(!loaded) message('Impossible de charger les offres.'); notice('status-alert',err.message,true); }
        });
    }
    $('refresh').onclick=()=>{notice('status-alert');load();};
    $('search').oninput=render;$('sort').onchange=render;$('logout').onclick=()=>API.logout();
    $('launch').onclick=()=>withButton($('launch'),async()=>{
        notice('status-alert','Envoi de la demande de veille…');
        try { await API.request('/api/lancer-extraction',{method:'POST'});notice('status-alert','Veille demandée. Le traitement est asynchrone : actualisez le tableau pour consulter les nouvelles offres.'); }
        catch(err) { notice('status-alert',err.status===404?'Configurez votre profil avant de lancer une veille.':err.message,true); }
    });
    $('launch-parsing').onclick = () =>
    withButton($('launch-parsing'), async () => {

        notice(
            'status-alert',
            'Envoi de la demande de préparation des DCE…'
        );

        try {

            await API.request('/api/lancer-parsing', {
                method: 'POST'
            });

            notice(
                'status-alert',
                'La préparation de vos DCE a été lancée.'
            );

        } catch (err) {

            notice(
                'status-alert',
                err.message,
                true
            );

        }

    });
    $('launch-analysis').onclick = () =>
    withButton($('launch-analysis'), async () => {

        const confirmation = window.confirm(
            "L'analyse IA peut consommer beaucoup de mémoire. " +
            "Souhaitez-vous continuer ?"
        );

        if (!confirmation) return;

        notice(
            'status-alert',
            'Envoi de la demande d’analyse IA…'
        );

        try {

            await API.request(
                '/api/tenders/analyser-en-attente',
                { method: 'POST' }
            );

            notice(
                'status-alert',
                'La demande d’analyse IA a été transmise.'
            );

        } catch (err) {

            notice(
                'status-alert',
                err.message,
                true
            );

        }
    });
    $('close-analysis').onclick = () => {
    $('analysis-dialog').close();
};
    load();
})();
