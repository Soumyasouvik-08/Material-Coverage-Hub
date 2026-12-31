const BASE = import.meta.env.VITE_API_BASE || '/api';
const KEY = 'mch.tokens';

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

let tokens = null;
try { tokens = JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch { tokens = null; }
let authLostHandler = () => {};
let refreshing = null;

export const onAuthLost = (fn) => { authLostHandler = fn; };
export const getTokens = () => tokens;
export function setTokens(t) {
  tokens = t;
  try { t ? sessionStorage.setItem(KEY, JSON.stringify(t)) : sessionStorage.removeItem(KEY); } catch { /* storage blocked */ }
}

async function errorOf(res) {
  let msg = res.statusText || 'Request failed';
  try {
    const j = await res.json();
    if (typeof j.detail === 'string') msg = j.detail;
    else if (Array.isArray(j.detail)) msg = j.detail.map((d) => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ');
  } catch { /* not json */ }
  return new ApiError(res.status, msg);
}

async function refresh() {
  if (!tokens?.refreshToken) throw new ApiError(401, 'Session expired');
  if (!refreshing) {
    refreshing = fetch(`${BASE}/auth/refresh`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refreshToken: tokens.refreshToken }),
    }).then(async (r) => {
      if (!r.ok) throw await errorOf(r);
      const p = await r.json();
      setTokens({ accessToken: p.accessToken, refreshToken: p.refreshToken });
    }).finally(() => { refreshing = null; });
  }
  return refreshing;
}

async function request(path, { method = 'GET', body, form, signal, retry = true } = {}) {
  const headers = {};
  if (tokens?.accessToken) headers.Authorization = `Bearer ${tokens.accessToken}`;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  const res = await fetch(`${BASE}${path}`, { method, headers, body: payload, signal });
  if (res.status === 401 && retry && tokens?.refreshToken && !path.startsWith('/auth/')) {
    try { await refresh(); } catch { setTokens(null); authLostHandler(); throw new ApiError(401, 'Session expired'); }
    return request(path, { method, body, form, signal, retry: false });
  }
  if (!res.ok) throw await errorOf(res);
  return res;
}

export const api = {
  get: async (path, opts) => (await request(path, opts)).json(),
  post: async (path, body, opts) => (await request(path, { ...opts, method: 'POST', body })).json(),
  put: async (path, body) => (await request(path, { method: 'PUT', body })).json(),
  patch: async (path, body) => (await request(path, { method: 'PATCH', body })).json(),
  del: async (path) => (await request(path, { method: 'DELETE' })).json(),
  upload: async (path, file) => {
    const form = new FormData();
    form.append('file', file);
    return (await request(path, { method: 'POST', form })).json();
  },
  /** Fetch a file with the bearer token and hand it to the browser as a download. */
  download: async (path, { method = 'GET', body, fallbackName = 'download' } = {}) => {
    const res = await request(path, { method, body });
    const cd = res.headers.get('Content-Disposition') || '';
    const m = /filename="?([^";]+)"?/i.exec(cd);
    const name = m ? m[1] : fallbackName;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    return name;
  },
};

export function wsUrl() {
  const base = BASE.startsWith('http') ? BASE.replace(/^http/, 'ws') : `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${BASE}`;
  return `${base}/ws?token=${encodeURIComponent(tokens?.accessToken || '')}`;
}
