import React, { useEffect, useState } from 'react';
import { api } from '../api.js';
import { useAuth } from '../context.jsx';

export default function Login() {
  const { accept } = useAuth();
  const [cfg, setCfg] = useState(null);
  const [form, setForm] = useState({ email: '', name: '', password: '' });
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const qs = new URLSearchParams(location.search);
    const code = qs.get('sso_code');
    const ssoErr = qs.get('sso_error');
    if (code || ssoErr) history.replaceState({}, '', location.pathname);
    if (ssoErr) setErr(ssoErr);
    (async () => {
      try {
        setCfg(await api.get('/auth/config'));
        if (code) accept(await api.post('/auth/sso/exchange', { code }));
      } catch (e) { setErr(e.message); setCfg((c) => c || { localLogin: true }); }
    })();
  }, [accept]);

  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr('');
    try {
      const body = cfg?.needsBootstrap
        ? { email: form.email, name: form.name, password: form.password }
        : { email: form.email, password: form.password };
      accept(await api.post(cfg?.needsBootstrap ? '/auth/bootstrap' : '/auth/login', body));
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  };

  const input = 'w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none';
  return (
    <div className="flex-1 flex items-center justify-center px-4 py-10">
      <div className="glass-card w-full max-w-md p-6 space-y-5">
        <div className="flex items-center gap-3">
          <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-sky-500 to-emerald-500 flex items-center justify-center shadow-lg shadow-sky-500/20">
            <i className="ph-bold ph-layers text-white text-xl"></i>
          </div>
          <div>
            <h1 className="text-base font-bold text-white leading-tight">Material Coverage &amp; Demand Automation Hub</h1>
            <p className="text-xs text-slate-400">{cfg?.needsBootstrap ? 'First-time setup — create the administrator account' : 'Sign in to continue'}</p>
          </div>
        </div>

        {err && <div className="text-xs rounded-lg border border-rose-500/40 bg-rose-950/60 text-rose-200 px-3 py-2">{err}</div>}

        {cfg && (cfg.oidc || cfg.saml) && !cfg.needsBootstrap && (
          <div className="space-y-2">
            {cfg.oidc && <a href="/api/auth/oidc/login" className="flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold"><i className="ph-bold ph-key"></i> Sign in with SSO (OIDC)</a>}
            {cfg.saml && <a href="/api/auth/saml/login" className="flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-violet-600 hover:bg-violet-500 text-white text-xs font-semibold"><i className="ph-bold ph-shield-check"></i> Sign in with SSO (SAML)</a>}
          </div>
        )}

        {cfg && (cfg.localLogin || cfg.needsBootstrap) && (
          <form onSubmit={submit} className="space-y-3">
            {cfg.needsBootstrap && (
              <div>
                <label className="block text-[11px] font-semibold text-slate-400 mb-1">Full name</label>
                <input className={input} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </div>
            )}
            <div>
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">Email</label>
              <input className={input} type="email" autoComplete="username" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">Password{cfg.needsBootstrap ? ' (min. 10 characters)' : ''}</label>
              <input className={input} type="password" autoComplete={cfg.needsBootstrap ? 'new-password' : 'current-password'} required minLength={cfg.needsBootstrap ? 10 : 1}
                value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
            </div>
            <button disabled={busy} className="w-full px-3 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white text-xs font-semibold">
              {busy ? 'Please wait…' : cfg.needsBootstrap ? 'Create administrator' : 'Sign in'}
            </button>
          </form>
        )}
        {!cfg && <p className="text-xs text-slate-400">Loading…</p>}
      </div>
    </div>
  );
}
