import React, { useMemo, useState } from 'react';
import { fmtNum, fmtUSD, filterExplorerRows } from '../util.js';
import { PlineBadge, ProcBadge, StatusBadge } from '../components/Badges.jsx';

const FILTERS = [
  ['ALL', 'All', 'text-slate-300'], ['SHORT', 'Shortages', 'text-rose-300'], ['RM', 'Raw Mat (Strip/Resin)', 'text-amber-300'],
  ['INTER', 'Stamping/Moulding/Plating', 'text-violet-300'], ['NETTED', 'Saved by Parent Stock', 'text-emerald-300'], ['P', 'Purchased (P)', 'text-sky-300'],
];

export default function ExplorerTab({ data, filters, mode, bomFilter, setBomFilter, bomSearch, setBomSearch, openWhereUsed, onExport, canExport, goIngest }) {
  const [soOpen, setSoOpen] = useState(false);
  const isScope = mode === 'scope';
  const mrp = isScope ? data.scoped : data.single;
  const sum = isScope ? data.explorer.scope : data.explorer.single;
  const fg = data.activeFg;
  const buckets = data.buckets;
  const h = data.horizonIdx;
  const rows = useMemo(() => filterExplorerRows(mrp.rows, bomFilter, bomSearch), [mrp, bomFilter, bomSearch]);
  const scopeDesc = `${data.resolved.hpl === 'ALL' ? 'All HPLs' : 'HPL ' + data.resolved.hpl} / ${data.resolved.group === 'ALL' ? 'All Groups' : data.resolved.group}`;
  const empty = sum || { ordSum: 0, invSum: 0, openSum: 0, usdSum: 0, fgStock: 0, fgCount: 0, bOrd: [0, 0, 0, 0, 0, 0], bInv: [0, 0, 0, 0, 0, 0], bOpen: [0, 0, 0, 0, 0, 0], bUsd: [0, 0, 0, 0, 0, 0], soCount: 0, soLines: [] };

  let tag, tagCls, title, sub, border = 'border-l-sky-500';
  if (isScope) {
    tag = 'HPL / Group Aggregate BOM'; tagCls = 'bg-emerald-500/20 text-emerald-300';
    title = `${scopeDesc} \u2014 ${data.scopedFgCount} Finished Goods`;
    sub = `Aggregated multi-level netted BOM & raw material requirements strictly matching ${data.scopedBomFgCount} BOM-enabled FGs in this scope.`;
  } else if (fg) {
    tag = 'Single FG BOM'; tagCls = 'bg-sky-500/20 text-sky-300';
    title = `${fg.code} \u2014 ${fg.desc}`;
    sub = `HPL: ${fg.hpl} \u2022 Item Group: ${fg.group} \u2022 Sites: ${fg.sites.join(', ')} \u2022 BOM Status: ${fg.hasBom ? 'Matched (' + fg.bomEdges + ' edges)' : 'No BOM in Master BOM.xlsx'}`;
  } else {
    tag = 'Single FG'; tagCls = 'bg-sky-500/20 text-sky-300';
    title = 'No Matching Finished Goods';
    sub = 'Adjust your HPL, Item Group, or Site filters.';
  }

  const mkRow = (label, arr, tot, cls, usd) => (
    <tr className={cls} key={label}>
      <td className="px-3 py-2 text-left font-semibold">{label}</td>
      {arr.map((v, i) => <td key={i} className={`px-3 py-2 ${i <= h ? '' : 'opacity-40'}`}>{usd ? fmtUSD(v) : fmtNum(v)}</td>)}
      <td className="px-3 py-2 font-bold bg-slate-900/60">{usd ? fmtUSD(tot) : fmtNum(tot)}</td>
    </tr>
  );

  const limit = Math.min(rows.length, 300);
  const top = mrp.rows.slice(0, 40);

  return (
    <div className="space-y-4">
      {data.empty && (
        <div className="glass-card px-4 py-4 border-l-4 border-l-amber-500 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-white">No data loaded yet</h2>
            <p className="text-xs text-slate-400 mt-0.5">Upload the Master BOM, Plan, Inventory and Purchase exports from QAD to start the multi-level netting.</p>
          </div>
          <button onClick={goIngest} className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold">Open Live Auto-Ingest Hub</button>
        </div>
      )}

      {/* Scope Context Banner */}
      <div className={`glass-card px-4 py-3 flex flex-wrap items-center justify-between gap-3 border-l-4 ${border}`}>
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <span className={`px-2 py-0.5 rounded text-[11px] font-bold uppercase tracking-wider ${tagCls}`}>{tag}</span>
            <h2 className="text-sm lg:text-base font-bold text-white">{title}</h2>
          </div>
          <p className="text-xs text-slate-400 mt-0.5">{sub}</p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => setSoOpen((v) => !v)} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 flex items-center gap-1.5">
            <i className="ph ph-list-numbers text-sky-400"></i> View Sales Order Lines ({empty.soCount.toLocaleString()})
          </button>
          <div className="flex">
            <button disabled={!canExport} onClick={() => onExport('xlsx')} className="px-3 py-1.5 rounded-l-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold flex items-center gap-1.5">
              <i className="ph ph-download-simple"></i> Export BOM Sheet
            </button>
            <button disabled={!canExport} onClick={() => onExport('pdf')} title="Export as PDF" className="px-2.5 py-1.5 rounded-r-lg bg-sky-700 hover:bg-sky-600 border-l border-sky-400/40 text-white text-xs"><i className="ph-bold ph-file-pdf"></i></button>
          </div>
        </div>
      </div>

      {/* KPI STRIP */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <div className="glass-card p-3.5">
          <div className="text-[11px] text-slate-400 font-medium">Scoped Open Demand</div>
          <div className="text-xl font-bold text-white tabular-nums mt-1">{fmtNum(empty.openSum)}</div>
          <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">Ordered: {fmtNum(empty.ordSum)} | Inv: {fmtNum(empty.invSum)}</div>
        </div>
        <div className="glass-card p-3.5">
          <div className="text-[11px] text-slate-400 font-medium">Open Value (USD Eq.)</div>
          <div className="text-xl font-bold text-emerald-400 tabular-nums mt-1">{fmtUSD(empty.usdSum)}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{empty.fgCount} active FG{empty.fgCount === 1 ? '' : 's'}</div>
        </div>
        <div className="glass-card p-3.5">
          <div className="text-[11px] text-slate-400 font-medium">FG On-Hand Stock</div>
          <div className="text-xl font-bold text-sky-400 tabular-nums mt-1">{fmtNum(empty.fgStock)}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{filters.netFgStock ? 'FG Netting: ON' : 'FG Netting: OFF'}</div>
        </div>
        <div className="glass-card p-3.5">
          <div className="text-[11px] text-slate-400 font-medium">Active BOM Components</div>
          <div className="text-xl font-bold text-white tabular-nums mt-1">{mrp.rows.length.toLocaleString()}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">{mrp.rmCount} Raw Materials (Strip/Resin/Chem)</div>
        </div>
        <div className="glass-card p-3.5 border-rose-500/30">
          <div className="text-[11px] text-rose-300 font-medium">Components in Shortage</div>
          <div className="text-xl font-bold text-rose-400 tabular-nums mt-1">{mrp.shortCount.toLocaleString()}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">After Intermediate Netting</div>
        </div>
        <div className="glass-card p-3.5 border-emerald-500/30">
          <div className="text-[11px] text-emerald-300 font-medium">RM / Child Lines Netted</div>
          <div className="text-xl font-bold text-emerald-400 tabular-nums mt-1">{mrp.nettedSavedLines.toLocaleString()}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">Covered by Stamping/Moulding/Plating</div>
        </div>
      </div>

      {/* MONTH-WISE DEMAND SCHEDULE */}
      <div className="glass-card p-4">
        <div className="flex items-center justify-between mb-2.5">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
            <i className="ph-bold ph-calendar-dots text-sky-400"></i> Dynamic Rolling Month-Wise Demand Schedule
          </h3>
          <span className="text-[11px] text-slate-400">Open Qty validated as <code className="text-sky-300">max(0, Qty Ordered - Qty Invoiced)</code></span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-right tabular-nums">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="px-3 py-2 text-left">Metric</th>
                {buckets.map((b, i) => <th key={b.key} className={`px-3 py-2 ${i <= h ? 'text-sky-300' : 'text-slate-500'}`}>{b.label}</th>)}
                <th className="px-3 py-2 text-white bg-slate-900/60">Scoped Total</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {mkRow('Qty Ordered', empty.bOrd, empty.ordSum, 'text-slate-300')}
              {mkRow('Qty Invoiced', empty.bInv, empty.invSum, 'text-slate-400')}
              {mkRow('Validated Open Qty', empty.bOpen, empty.openSum, 'text-sky-300 font-semibold')}
              {mkRow('Open Value (USD Eq.)', empty.bUsd, empty.usdSum, 'text-emerald-400', true)}
            </tbody>
          </table>
        </div>

        {soOpen && (
          <div className="mt-4 pt-3 border-t border-slate-800">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold text-sky-300">Underlying Sales Order Lines (Top 150 matching active scope)</span>
              <button onClick={() => setSoOpen(false)} className="text-xs text-slate-400 hover:text-white">Close</button>
            </div>
            <div className="max-h-64 overflow-auto rounded-lg border border-slate-800">
              <table className="w-full text-xs text-left sticky-th">
                <thead className="text-[11px] text-slate-400 border-b border-slate-800">
                  <tr>
                    {['Order', 'FG Part', 'HPL / Group', 'Customer', 'Req Date', 'Promised Date'].map((t) => <th key={t} className="px-2.5 py-2">{t}</th>)}
                    {['Ordered', 'Invoiced', 'Open Qty'].map((t) => <th key={t} className="px-2.5 py-2 text-right">{t}</th>)}
                    <th className="px-2.5 py-2">Bucket</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 tabular-nums">
                  {empty.soLines.map((ln, i) => (
                    <tr key={i} className="hover:bg-slate-800/40">
                      <td className="px-2.5 py-1.5 font-mono text-slate-300">{ln[0]}</td>
                      <td className="px-2.5 py-1.5 font-semibold text-sky-300">{ln[1]}</td>
                      <td className="px-2.5 py-1.5 text-slate-400">{ln[2]} / {ln[3]}</td>
                      <td className="px-2.5 py-1.5 text-slate-300 truncate max-w-[160px]">{ln[4]}</td>
                      <td className="px-2.5 py-1.5 text-slate-400">{ln[5]}</td>
                      <td className="px-2.5 py-1.5 text-slate-300">{ln[6]}</td>
                      <td className="px-2.5 py-1.5 text-right">{fmtNum(ln[7])}</td>
                      <td className="px-2.5 py-1.5 text-right text-slate-400">{fmtNum(ln[8])}</td>
                      <td className="px-2.5 py-1.5 text-right font-semibold text-white">{fmtNum(ln[9])}</td>
                      <td className="px-2.5 py-1.5"><span className="px-1.5 py-0.5 rounded bg-slate-800 text-sky-300 text-[10px]">{buckets[ln[10]].label}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* MULTI-LEVEL EXPLODED BOM & NETTING TABLE */}
      <div className="glass-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
              <i className="ph-bold ph-git-merge text-emerald-400"></i> Multi-Level BOM &amp; Raw Material Netting Breakdown
            </h3>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Intermediate stock (Stamping, Moulding, Plating) nets first &mdash; covered quantities do <strong>not</strong> generate Copper Strip or Resin demand.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <input value={bomSearch} onChange={(e) => setBomSearch(e.target.value)} type="text" placeholder="Filter component / process..." className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none" />
            <div className="flex flex-wrap gap-1">
              {FILTERS.map(([k, label, cls]) => (
                <button key={k} onClick={() => setBomFilter(k)} className={`pill-btn ${bomFilter === k ? 'active' : ''} px-2.5 py-1 rounded-md border border-slate-700 text-[11px] font-semibold ${cls}`}>{label}</button>
              ))}
            </div>
          </div>
        </div>

        <div className="max-h-[500px] overflow-auto rounded-lg border border-slate-800">
          <table className="w-full text-xs text-left sticky-th">
            <thead className="text-[11px] text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-2.5 py-2.5">Lvl</th>
                <th className="px-2.5 py-2.5">Component &amp; Description</th>
                <th className="px-2.5 py-2.5">Process / Category</th>
                <th className="px-2.5 py-2.5">P/L/M</th>
                <th className="px-2.5 py-2.5">UOM</th>
                {['Unnetted Gross', 'Saved by Parent', 'Netted Req', 'On-Hand', 'Open PO (P)', 'Shortage'].map((t) => <th key={t} className="px-2.5 py-2.5 text-right">{t}</th>)}
                <th className="px-2.5 py-2.5">Status</th>
                <th className="px-2.5 py-2.5 text-center">Where Used</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 tabular-nums">
              {rows.length === 0 && <tr><td colSpan={13} className="px-4 py-8 text-center text-slate-400">No BOM components match the current filter.</td></tr>}
              {rows.slice(0, limit).map((r) => {
                const indent = r.lvl > 1 ? `pl-${Math.min(8, r.lvl * 2)}` : '';
                return (
                  <tr key={r.codeUp} className={`hover:bg-slate-800/45 ${r.status === 'PARENT_NETTED' ? 'bg-emerald-950/15' : ''}`}>
                    <td className="px-2.5 py-2 font-mono text-slate-400">L{r.lvl}</td>
                    <td className={`px-2.5 py-2 ${indent}`}>
                      <div className="font-semibold text-slate-100">{r.code}</div>
                      <div className="text-[11px] text-slate-400 truncate max-w-[260px]" title={r.desc}>{r.desc}</div>
                      {r.lvl > 1 && <div className="text-[10px] text-slate-500 truncate max-w-[240px]">Parent: {r.parents.slice(0, 2).join(', ')}{r.parents.length > 2 ? ' +' + (r.parents.length - 2) : ''}</div>}
                    </td>
                    <td className="px-2.5 py-2"><ProcBadge proc={r.proc} isRM={r.isRM} /></td>
                    <td className="px-2.5 py-2"><PlineBadge pm={r.pm} /></td>
                    <td className="px-2.5 py-2 text-slate-400">{r.um}</td>
                    <td className="px-2.5 py-2 text-right text-slate-400">{fmtNum(r.cumUnnetReq, 'auto')}</td>
                    <td className={`px-2.5 py-2 text-right ${r.savedByParent > 1e-6 ? 'text-emerald-400 font-semibold' : 'text-slate-600'}`}>{r.savedByParent > 1e-6 ? '-' + fmtNum(r.savedByParent, 'auto') : '0'}</td>
                    <td className="px-2.5 py-2 text-right font-bold text-white">{fmtNum(r.cumNetReq, 'auto')}</td>
                    <td className="px-2.5 py-2 text-right text-sky-300">{fmtNum(r.onHand, 'auto')}</td>
                    <td className={`px-2.5 py-2 text-right ${r.pm === 'P' ? 'text-amber-300' : 'text-slate-600'}`}>{r.pm === 'P' ? fmtNum(r.openPO, 'auto') : '\u2014'}</td>
                    <td className={`px-2.5 py-2 text-right font-bold ${r.shortage > 1e-6 ? 'text-rose-400' : 'text-slate-600'}`}>{r.shortage > 1e-6 ? fmtNum(r.shortage, 'auto') : '0'}</td>
                    <td className="px-2.5 py-2"><StatusBadge status={r.status} severity={r.severity} /></td>
                    <td className="px-2.5 py-2 text-center">
                      <button onClick={() => openWhereUsed(r.code)} className="px-2 py-1 rounded bg-slate-800 hover:bg-sky-600 text-slate-300 hover:text-white text-[10px] font-semibold transition">
                        {r.fgCount} FG{r.fgCount === 1 ? '' : 's'}
                      </button>
                    </td>
                  </tr>
                );
              })}
              {rows.length > limit && <tr><td colSpan={13} className="px-4 py-2 text-center text-xs text-slate-400 bg-slate-900/60">Showing top {limit} of {rows.length} components. Use search or export Excel for full list.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>

      {/* MONTH-WISE COVERAGE RUNWAY */}
      <div className="glass-card p-4">
        <div className="flex items-center justify-between mb-2.5">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
            <i className="ph-bold ph-chart-line-up text-amber-400"></i> Month-Wise Netted Material Runway (Top 40 Priority Components)
          </h3>
          <span className="text-[11px] text-slate-400">Cells show Netted Monthly Requirement (after intermediate stock netting)</span>
        </div>
        <div className="max-h-80 overflow-auto rounded-lg border border-slate-800">
          <table className="w-full text-xs text-right sticky-th tabular-nums">
            <thead className="text-[11px] text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-2.5 py-2 text-left">Component</th>
                <th className="px-2.5 py-2 text-left">Process</th>
                <th className="px-2.5 py-2">On-Hand + PO</th>
                {buckets.map((b) => <th key={b.key} className="px-2.5 py-2">{b.label}</th>)}
                <th className="px-2.5 py-2 text-rose-300">Net Shortage</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {top.length === 0 && <tr><td colSpan={10} className="px-4 py-6 text-center text-slate-400">No components to display.</td></tr>}
              {top.map((r) => {
                let cum = 0;
                return (
                  <tr key={r.codeUp} className="hover:bg-slate-800/40">
                    <td className="px-2.5 py-1.5 text-left"><span className="font-semibold text-white">{r.code}</span> <span className="text-[10px] text-slate-500">{r.um}</span></td>
                    <td className="px-2.5 py-1.5 text-left"><ProcBadge proc={r.proc} isRM={r.isRM} /></td>
                    <td className="px-2.5 py-1.5 text-sky-300 font-semibold">{fmtNum(r.totalSupply, 'auto')}</td>
                    {r.bucketNet.map((q, i) => {
                      cum += q;
                      const over = cum > r.totalSupply + 1e-6 && q > 1e-6;
                      return <td key={i} className={`px-2.5 py-1.5 ${over ? 'bg-rose-950/40 text-rose-300 font-semibold' : 'text-slate-300'}`}>{fmtNum(q, 'auto')}</td>;
                    })}
                    <td className={`px-2.5 py-1.5 font-bold ${r.shortage > 1e-6 ? 'text-rose-400' : 'text-emerald-400'}`}>{r.shortage > 1e-6 ? fmtNum(r.shortage, 'auto') : 'OK'}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
