(() => {
    if (!API.getToken()) { window.location.replace('/login'); return; }
    const $ = id => document.getElementById(id);
    const tbody = $('table-offres');
    let offers = [];
    let loaded = false;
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
        tbody.replaceChildren(); const row = tbody.insertRow(); const cell = row.insertCell(); cell.colSpan=6;cell.className='empty';cell.textContent=text;
    }
    function safeUrl(value) {
        try { const u = new URL(value); return ['http:','https:'].includes(u.protocol) ? u.href : null; } catch { return null; }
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
                offers=result; loaded=true;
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
    load();
})();
