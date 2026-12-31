import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api.js';
import { fmtNum } from '../util.js';
import { PlineBadge, ProcBadge } from '../components/Badges.jsx';

export default function WhereUsedTab({ data, filters, component, setComponent, jumpToFg, doExport, canExport, refreshKey }) {
  const [search, setSearch] = useState('');
  const [payload, setPayload] = useState(null);
  const q = search.trim().toUpperCase();
  const options = useMemo(
    () => data.scoped.rows.filter((r) => !q || r.code.toUpperCase().includes(q) || r.desc.toUpperCase().includes(q) || r.proc.toUpperCase().includes(q)).slice(0, 400),
    [data, q],
  );
  const selected = options.some((o) => o.code.toUpperCase() === (component || '').toUpperCase())
    ? options.find((o) => o.code.toUpperCase() === component.toUpperCase()).code
    : options[0]?.code || '';

  const key = JSON.stringify(filters);
  useEffect(() => {
    if (!selected) { setPayload(null); return undefined; }
    const ctrl = new AbortController();
    api.post('/mrp/where-used', { ...filters, component: selected }, { signal: ctrl.signal })
      .then(setPayload).catch((e) => { if (e.name !== 'AbortError') setPayload(null); });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, key, refreshKey]);

  const c = payload?.component;
  const row = payload?.row;
  const matches = payload?.matches || [];
  const sel = 'bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs focus:border-sky-500 focus:outline-none';

  return (
    <div className="space-y-4">
      <div className="glass-card p-4 flex flex-wrap items-end justify-between gap-3">
        <div className="flex-1 min-w-[260px]">
          <label className="block text-xs font-bold text-slate-300 mb-1">Select Component / Raw Material / Sub-Assembly</label>
          <div className="flex gap-2">
            <input value={search} onChange={(e) => setSearch(e.target.value)} type="text" placeholder="Type part number or resin/copper desc..." className={`w-1/2 ${sel} text-slate-100 placeholder-slate-500`} />
            <select value={selected} onChange={(e) => setComponent(e.target.value)} className={`w-1/2 ${sel} text-sky-300 font-semibold`}>
              {options.length === 0 && <option value="">No matching components</option>}
              {options.map((r) => <option key={r.codeUp} value={r.code}>{r.code} {'\u2014'} {r.desc.slice(0, 40)} [{r.proc}]</option>)}
            </select>
          </div>
        </div>
        <div className="flex">
          <button disabled={!selected || !canExport} onClick={() => doExport('whereused', 'xlsx', { component: selected })} className="px-3 py-1.5 rounded-l-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold flex items-center gap-1.5">
            <i className="ph ph-download-simple"></i> Export Where-Used
          </button>
          <button disabled={!selected || !canExport} onClick={() => doExport('whereused', 'pdf', { component: selected })} title="Export as PDF" className="px-2.5 py-1.5 rounded-r-lg bg-sky-700 hover:bg-sky-600 border-l border-sky-400/40 text-white text-xs"><i className="ph-bold ph-file-pdf"></i></button>
        </div>
      </div>

      {c && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div className="glass-card p-3"><div className="text-[11px] text-slate-400">Component</div><div className="text-sm font-bold text-white mt-0.5">{c.code}</div><div className="text-[11px] text-slate-400 truncate">{c.desc}</div></div>
          <div className="glass-card p-3"><div className="text-[11px] text-slate-400">Process / P-L-M</div><div className="mt-1 flex items-center gap-1.5"><ProcBadge proc={c.proc} isRM={c.isRM} /> <PlineBadge pm={c.pm} /></div></div>
          <div className="glass-card p-3"><div className="text-[11px] text-slate-400">On-Hand / Open PO (P)</div><div className="text-base font-bold text-sky-300 tabular-nums mt-0.5">{fmtNum(c.onHand, 'auto')} <span className="text-xs text-amber-300">+ {c.pm === 'P' ? fmtNum(c.openPO, 'auto') : '0'}</span></div></div>
          <div className="glass-card p-3"><div className="text-[11px] text-slate-400">Scoped Netted Req</div><div className="text-base font-bold text-white tabular-nums mt-0.5">{row ? fmtNum(row.cumNetReq, 'auto') : '0'} {c.um}</div><div className="text-[11px] text-emerald-400">Saved by parent: {row ? fmtNum(row.savedByParent, 'auto') : '0'}</div></div>
          <div className="glass-card p-3"><div className="text-[11px] text-slate-400">Scoped Net Shortage</div><div className={`text-base font-bold ${row && row.shortage > 1e-6 ? 'text-rose-400' : 'text-emerald-400'} tabular-nums mt-0.5`}>{row && row.shortage > 1e-6 ? fmtNum(row.shortage, 'auto') : 'Covered'}</div></div>
        </div>
      )}

      <div className="glass-card p-4">
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-2.5">Parent Finished Goods &amp; Multi-Level Routing Paths</h3>
        <div className="max-h-[520px] overflow-auto rounded-lg border border-slate-800">
          <table className="w-full text-xs text-left sticky-th">
            <thead className="text-[11px] text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-2.5 py-2.5">FG Part Number</th>
                <th className="px-2.5 py-2.5">HPL / Group</th>
                <th className="px-2.5 py-2.5">Direct Parent &amp; Process Path</th>
                <th className="px-2.5 py-2.5 text-center">BOM Lvl</th>
                {['Edge Factor', 'FG Open Qty', 'Unnetted Req', 'Parent Stock QOH'].map((t) => <th key={t} className="px-2.5 py-2.5 text-right">{t}</th>)}
                <th className="px-2.5 py-2.5 text-center">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 tabular-nums">
              {!selected && <tr><td colSpan={9} className="px-4 py-8 text-center text-slate-400">Select a component to inspect its Where-Used &amp; Process Routing.</td></tr>}
              {selected && matches.length === 0 && <tr><td colSpan={9} className="px-4 py-6 text-center text-slate-400">No matching FGs in active HPL / Group scope.</td></tr>}
              {matches.map((m, i) => (
                <tr key={i} className="hover:bg-slate-800/45">
                  <td className="px-2.5 py-2 font-semibold text-sky-300">{m.fgCode}</td>
                  <td className="px-2.5 py-2 text-slate-400">HPL {m.hpl} / {m.grp}</td>
                  <td className="px-2.5 py-2"><span className="font-medium text-slate-200">{m.parent}</span><span className="ml-1.5"><ProcBadge proc={m.pProc} isRM={false} /></span></td>
                  <td className="px-2.5 py-2 text-center font-mono text-slate-400">L{m.lvl}</td>
                  <td className="px-2.5 py-2 text-right text-slate-300">{fmtNum(m.factor, 'auto')}</td>
                  <td className="px-2.5 py-2 text-right font-semibold text-white">{fmtNum(m.fgOpen)}</td>
                  <td className="px-2.5 py-2 text-right text-slate-300">{fmtNum(m.fgOpen * m.factor, 'auto')}</td>
                  <td className={`px-2.5 py-2 text-right ${m.pQoh > 0 && m.lvl > 1 ? 'text-emerald-400 font-semibold' : 'text-slate-500'}`}>{m.lvl > 1 ? fmtNum(m.pQoh, 'auto') : '\u2014'}</td>
                  <td className="px-2.5 py-2 text-center"><button onClick={() => jumpToFg(m.fgCode)} className="px-2.5 py-1 rounded bg-sky-600/80 hover:bg-sky-500 text-white text-[11px] font-semibold">Open FG</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
