import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api, getTokens, onAuthLost, setTokens, wsUrl } from './api.js';

// ---------------- toasts ----------------
const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

const TOAST_COLORS = {
  success: 'bg-emerald-950/95 border-emerald-500/60 text-emerald-200',
  warn: 'bg-amber-950/95 border-amber-500/60 text-amber-200',
  error: 'bg-rose-950/95 border-rose-500/60 text-rose-200',
  info: 'bg-slate-900/95 border-sky-500/60 text-sky-200',
};

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const seq = useRef(0);
  const show = useCallback((msg, type = 'info') => {
    const id = ++seq.current;
    setItems((a) => [...a, { id, msg, type, fading: false }]);
    setTimeout(() => setItems((a) => a.map((t) => (t.id === id ? { ...t, fading: true } : t))), 4200);
    setTimeout(() => setItems((a) => a.filter((t) => t.id !== id)), 4550);
  }, []);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      <div id="toastContainer" className="fixed bottom-4 right-4 z-50 space-y-2 pointer-events-none">
        {items.map((t) => (
          <div key={t.id}
            className={`pointer-events-auto px-4 py-2.5 rounded-lg border text-xs font-medium shadow-xl max-w-md transition-opacity duration-300 ${TOAST_COLORS[t.type] || TOAST_COLORS.info}`}
            style={{ opacity: t.fading ? 0 : 1 }}>
            {t.msg}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

// ---------------- auth ----------------
const AuthCtx = createContext(null);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);

  const logout = useCallback(async () => {
    const t = getTokens();
    if (t?.refreshToken) { try { await api.post('/auth/logout', { refreshToken: t.refreshToken }); } catch { /* ignore */ } }
    setTokens(null); setUser(null);
  }, []);

  useEffect(() => {
    onAuthLost(() => setUser(null));
    (async () => {
      if (getTokens()?.accessToken) {
        try { setUser(await api.get('/auth/me')); } catch { setTokens(null); }
      }
      setReady(true);
    })();
  }, []);

  const accept = useCallback((pair) => {
    setTokens({ accessToken: pair.accessToken, refreshToken: pair.refreshToken });
    setUser(pair.user);
  }, []);

  const value = useMemo(() => ({
    user, ready, accept, logout,
    can: (perm) => !!user && (user.permissions || []).includes(perm),
  }), [user, ready, accept, logout]);
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

// ---------------- realtime (WebSocket with auto-reconnect) ----------------
const RtCtx = createContext({ connected: false, subscribe: () => () => {} });
export const useRealtime = () => useContext(RtCtx);

export function RealtimeProvider({ children }) {
  const { user } = useAuth();
  const [connected, setConnected] = useState(false);
  const subs = useRef(new Set());

  useEffect(() => {
    if (!user || typeof WebSocket === 'undefined') return undefined;
    let ws; let stopped = false; let retry = 0; let ping; let timer;
    const open = () => {
      ws = new WebSocket(wsUrl());
      ws.onopen = () => { retry = 0; setConnected(true); ping = setInterval(() => ws.readyState === 1 && ws.send('ping'), 25000); };
      ws.onmessage = (e) => {
        let msg; try { msg = JSON.parse(e.data); } catch { return; }
        if (msg.type !== 'pong') subs.current.forEach((fn) => fn(msg));
      };
      ws.onclose = () => {
        setConnected(false); clearInterval(ping);
        if (!stopped) { timer = setTimeout(open, Math.min(30000, 1000 * 2 ** retry++)); }
      };
      ws.onerror = () => ws.close();
    };
    open();
    return () => { stopped = true; clearTimeout(timer); clearInterval(ping); ws && ws.close(); };
  }, [user]);

  const value = useMemo(() => ({
    connected,
    subscribe: (fn) => { subs.current.add(fn); return () => subs.current.delete(fn); },
  }), [connected]);
  return <RtCtx.Provider value={value}>{children}</RtCtx.Provider>;
}
