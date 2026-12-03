const API = {
    getToken() { return localStorage.getItem('access_token'); },
    setToken(token) { localStorage.setItem('access_token', token); },
    logout() { localStorage.removeItem('access_token'); window.location.replace('/login'); },
    async request(endpoint, options = {}) {
        const headers = {'Content-Type':'application/json', ...options.headers};
        if (this.getToken()) headers.Authorization = `Bearer ${this.getToken()}`;
        const response = await fetch(endpoint, {...options, headers});
        const data = await response.json().catch(() => null);
        if (!response.ok) {
            if ([401,403].includes(response.status) && !endpoint.startsWith('/api/auth/')) this.logout();
            const detail = data?.detail;
            const message = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(x => x.msg).join(' ; ') : `Erreur serveur (${response.status}).`;
            throw Object.assign(new Error(message), {status:response.status});
        }
        return data;
    }
};
function notice(id, message = '', error = false) {
    const el = document.getElementById(id);
    el.textContent = message;
    el.classList.toggle('error', error);
    el.hidden = !message;
}
async function withButton(button, action) {
    button.disabled = true;
    try { return await action(); } finally { button.disabled = false; }
}
