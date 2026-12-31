import React, { useMemo, useState } from 'react';
import { fmtNum, filterRadarRows } from '../util.js';
import { PlineBadge, ProcBadge, StatusBadge } from '../components/Badges.jsx';

export default function RadarTab({ data, filters, openWhereUsed, doExport, canExport }) {
  const [q, setQ] = useState('');
  const [cat, setCat] = useState('ALL');
  const [st, setSt] = useState('SHORT');
  const mrp = data.scoped;
  const rows = useMemo(() => filterRadarRows(mrp.rows, q, cat, st), [mrp, q, cat, st]);
  const hLabel = filters.monthScope === 'ALL' ? 'Full Plan' : 'Up to ' + data.buckets[parseInt(filters.monthScope.slice(1), 10)].label;
  const scopeText = `${data.resolved.hpl === 'ALL' ? 'All HPLs' : 'HPL ' + data.resolved.hpl} \u2022 ${data.resolved.group === 'ALL' ? 'All Item Groups' : data.resolved.group} \u2022 Horizon: ${hLabel}`;
  const limit = Math.min(rows.length, 300);
  const sel = 'bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100';

  return (
    <div className="space-y-4">
      <div className="glass-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-white flex items-center gap-2">
            <i className="ph-bold ph-warning-octagon text-rose-400"></i> Multi-Level Scoped Shortage Radar
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">{`${scopeText} \u2014 Showing ${rows.length} of ${mrp.rows.length} multi-level netted components (${mrp.shortCount} shortages, ${mrp.nettedSavedLines} lines netted by intermediate stock).`}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} type="text" placeholder="Search part, desc, supplier..." className={`${sel} placeholder-slate-500 focus:border-sky-500 focus:outline-none`} />
          <select value={cat} onChange={(e) => setCat(e.target.value)} className={sel}>
            <option value="ALL">All Categories</option>
            <option value="RM">Raw Materials (Copper Strip &amp; Resins)</option>
            <option value="INTER">Stamping / Moulding / Plating</option>
            <option value="P">Purchased (P) Only</option>
            <option value="L">Inhouse (L / M) Only</option>
          </select>
          <select value={st} onChange={(e) => setSt(e.target.value)} className={sel}>
            <option value="SHORT">Shortages Only</option>
            <option value="ALL">All Scoped Components</option>
            <option value="SAVED">Saved by Parent Stock</option>
            <option value="PO_COV">PO Covered</option>
          </select>
          <div className="flex">
            <button disabled={!canExport} onClick={() => doExport('radar', 'xlsx', { radarSearch: q, radarCat: cat, radarStatus: st })} className="px-3 py-1.5 rounded-l-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center gap-1.5">
              <i className="ph ph-download-simple"></i> Export Radar
            </button>
            <button disabled={!canExport} onClick={() => doExport('radar', 'pdf', { radarSearch: q, radarCat: cat, radarStatus: st })} title="Export as PDF" className="px-2.5 py-1.5 rounded-r-lg bg-emerald-700 hover:bg-emerald-600 border-l border-emerald-500/40 text-white text-xs"><i className="ph-bold ph-file-pdf"></i></button>
          </div>
        </div>
      </div>

      <div className="glass-card p-4">
        <div className="max-h-[600px] overflow-auto rounded-lg border border-slate-800">
          <table className="w-full text-xs text-left sticky-th">
            <thead className="text-[11px] text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-2.5 py-2.5">Component &amp; Description</th>
                <th className="px-2.5 py-2.5">Process / Role</th>
                <th className="px-2.5 py-2.5">P/L/M</th>
                <th className="px-2.5 py-2.5">Supplier</th>
                {['FGs', 'Unnetted Req', 'Saved by Parent', 'Netted Req', 'On-Hand', 'Open PO (P)', 'Shortage'].map((t) => <th key={t} className="px-2.5 py-2.5 text-right">{t}</th>)}
                <th className="px-2.5 py-2.5">Status</th>
                <th className="px-2.5 py-2.5 text-center">Inspect</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 tabular-nums">
              {limit === 0 && <tr><td colSpan={13} className="px-4 py-8 text-center text-slate-400">No components match the active radar filters.</td></tr>}
              {rows.slice(0, limit).map((r) => (
                <tr key={r.codeUp} className="hover:bg-slate-800/45">
                  <td className="px-2.5 py-2">
                    <div className="font-semibold text-white">{r.code} <span className="text-[10px] text-slate-500">({r.um})</span></div>
                    <div className="text-[11px] text-slate-400 truncate max-w-[250px]">{r.desc}</div>
                  </td>
                  <td className="px-2.5 py-2"><ProcBadge proc={r.proc} isRM={r.isRM} /></td>
                  <td className="px-2.5 py-2"><PlineBadge pm={r.pm} /></td>
                  <td className="px-2.5 py-2 text-slate-300 truncate max-w-[160px]">{r.sup}</td>
                  <td className="px-2.5 py-2 text-right font-semibold text-sky-300">{r.fgCount}</td>
                  <td className="px-2.5 py-2 text-right text-slate-400">{fmtNum(r.cumUnnetReq, 'auto')}</td>
                  <td className={`px-2.5 py-2 text-right ${r.savedByParent > 1e-6 ? 'text-emerald-400 font-semibold' : 'text-slate-600'}`}>{r.savedByParent > 1e-6 ? '-' + fmtNum(r.savedByParent, 'auto') : '0'}</td>
                  <td className="px-2.5 py-2 text-right font-bold text-white">{fmtNum(r.cumNetReq, 'auto')}</td>
                  <td className="px-2.5 py-2 text-right text-sky-300">{fmtNum(r.onHand, 'auto')}</td>
                  <td className={`px-2.5 py-2 text-right ${r.pm === 'P' ? 'text-amber-300' : 'text-slate-600'}`}>{r.pm === 'P' ? fmtNum(r.openPO, 'auto') : '\u2014'}</td>
                  <td className={`px-2.5 py-2 text-right font-bold ${r.shortage > 1e-6 ? 'text-rose-400' : 'text-slate-600'}`}>{r.shortage > 1e-6 ? fmtNum(r.shortage, 'auto') : '0'}</td>
                  <td className="px-2.5 py-2"><StatusBadge status={r.status} severity={r.severity} /></td>
                  <td className="px-2.5 py-2 text-center">
                    <button onClick={() => openWhereUsed(r.code)} className="px-2 py-1 rounded bg-slate-800 hover:bg-sky-600 text-xs text-slate-200 transition">Where-Used</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
