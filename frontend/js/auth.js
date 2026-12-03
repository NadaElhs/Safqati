(() => {
    const $ = id => document.getElementById(id);
    function switchTab(mode) {
        for (const key of ['login','register']) {
            const active = key === mode;
            $(`${key}-form`).hidden = !active;
            $(`tab-${key}`).classList.toggle('active', active);
            $(`tab-${key}`).setAttribute('aria-pressed', String(active));
        }
        notice('auth-alert');
    }
    $('tab-login').onclick = () => switchTab('login');
    $('tab-register').onclick = () => switchTab('register');
    switchTab('login');
    $('login-form').onsubmit = async e => {
        e.preventDefault(); notice('auth-alert');
        await withButton(e.currentTarget.querySelector('button[type=submit]'), async () => {
            try {
                const data = await API.request('/api/auth/login', {method:'POST',body:JSON.stringify({email:$('login-email').value.trim(),mot_de_passe:$('login-password').value})});
                if (!data?.access_token) throw new Error('Réponse de connexion invalide.');
                API.setToken(data.access_token);
                try { await API.request('/api/profile'); window.location.href = '/'; }
                catch (err) { if (err.status === 404) window.location.href = '/profil?onboarding=1'; else throw err; }
            } catch(err) { notice('auth-alert', err.message, true); }
        });
    };
    $('register-form').onsubmit = async e => {
        e.preventDefault(); notice('auth-alert');
        await withButton(e.currentTarget.querySelector('button[type=submit]'), async () => {
            try {
                const payload = {raison_sociale:$('reg-company').value.trim(),ice:$('reg-ice').value.trim(),email:$('reg-email').value.trim(),mot_de_passe:$('reg-password').value};
                await API.request('/api/auth/register', {method:'POST',body:JSON.stringify(payload)});
                $('register-form').reset(); switchTab('login'); $('login-email').value = payload.email;
                notice('auth-alert','Compte créé. Vous pouvez maintenant vous connecter.');
            } catch(err) { notice('auth-alert',err.message,true); }
        });
    };
})();
