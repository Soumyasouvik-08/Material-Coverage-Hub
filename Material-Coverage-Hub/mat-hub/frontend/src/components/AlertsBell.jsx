import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.js';

const SEV = {
  critical: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
  warning: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  info: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
};

/** Bell with the alerts evaluated server-side from the admin's alert rules + a stale-data banner hook. */
export function useAlerts(refreshKey) {
  const [state, setState] = useState({ alerts: [], metrics: {}, stale: null });
  const load = useCallback(async () => {
    try {
      const [a, m] = await Promise.all([api.get('/alerts'), api.get('/data/meta').catch(() => null)]);
      const stale = m && !m.empty && m.staleDays != null && m.staleDays >= m.staleAfter ? { days: m.staleDays, after: m.staleAfter } : null;
      setState({ alerts: a.alerts || [], metrics: a.metrics || {}, stale });
    } catch { /* keep last state */ }
  }, []);
  useEffect(() => { load(); }, [load, refreshKey]);
  useEffect(() => { const t = setInterval(load, 60000); return () => clearInterval(t); }, [load]);
  return state;
}

export default function AlertsBell({ alerts }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    const h = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, []);
  const worst = alerts.some((a) => a.severity === 'critical') ? 'bg-rose-500' : 'bg-amber-500';
  return (
    <div className="relative" ref={ref}>
      <button id="alertsBell" onClick={() => setOpen((o) => !o)} title="Alerts" className="relative flex items-center bg-slate-900 border border-slate-700/80 rounded-lg px-2.5 py-1.5 text-slate-300 hover:text-white">
        <i className="ph ph-bell text-sm"></i>
        {alerts.length > 0 && <span className={`absolute -top-1.5 -right-1.5 min-w-[16px] h-4 px-1 rounded-full text-[10px] font-bold text-white flex items-center justify-center ${worst}`}>{alerts.length}</span>}
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-80 glass-card p-3 z-40 space-y-2 shadow-2xl">
          <div className="text-[11px] font-semibold text-slate-400">Active alerts</div>
          {!alerts.length && <div className="text-xs text-slate-500">No alert rules are firing.</div>}
          {alerts.map((a) => (
            <div key={a.id} className={`border rounded-lg px-2.5 py-1.5 text-xs ${SEV[a.severity] || SEV.info}`}>
              <div className="font-semibold">{a.name}</div>
              <div className="opacity-80">{a.value.toLocaleString()} {a.op} {a.threshold.toLocaleString()}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
