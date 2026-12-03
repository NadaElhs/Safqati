(() => {
    if (!API.getToken()) { window.location.replace('/login'); return; }
    const $ = id => document.getElementById(id);
    $('logout').onclick = () => API.logout();
    const list = s => [...new Set(s.split(',').map(v=>v.trim()).filter(Boolean))];
    const amount = id => $(id).value === '' ? null : Number($(id).value);
    const form = $('profile-form');
    const submit = form.querySelector('button[type=submit]');
    submit.disabled = true;
    async function load() {
        try {
            const p = await API.request('/api/profile');
            $('zones').value = (p.zones_intervention || []).join(', ');
            $('plafond-estimation').value = p.plafond_estimation_mad ?? '';
            $('plafond-caution').value = p.plafond_caution_mad ?? '';
            $('categories').value = (p.sous_categories_acceptees || []).join(', ');
            submit.disabled = false;
        } catch(err) {
            if (err.status === 404) { notice('profile-alert','Bienvenue ! Configurez vos critères pour commencer.'); submit.disabled = false; }
            else notice('profile-alert',err.message,true);
        }
    }
    form.onsubmit = async e => {
        e.preventDefault(); notice('profile-alert');
        await withButton(submit, async () => {
            try {
                await API.request('/api/profile',{method:'PUT',body:JSON.stringify({zones_intervention:list($('zones').value),plafond_estimation_mad:amount('plafond-estimation'),plafond_caution_mad:amount('plafond-caution'),sous_categories_acceptees:list($('categories').value)})});
                notice('profile-alert','Profil enregistré. Retour au tableau de bord…');
                window.location.href = '/';
            } catch(err) { notice('profile-alert',err.message,true); }
        });
    };
    load();
})();
