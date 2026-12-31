import React, { useState } from 'react';
import { api } from '../api.js';
import { useAuth, useToast } from '../context.jsx';

const CARDS = [
  { kind: 'bom', tpl: 'bom', badge: '1. Single-Sheet Master BOM', badgeCls: 'bg-violet-500/20 text-violet-300', title: 'Master BOM.xlsx (All Items in One Sheet)', icon: 'ph-tree-structure', iconCls: 'text-violet-400', btn: 'bg-violet-600 hover:bg-violet-500', label: 'Upload Master BOM Excel',
    desc: <>Reads <code>Data</code> (or first sheet): Top Parent Bom Code, Lvl(C), Parent Item, Component, PS Quantity Per, PS Scrap Percent, PM(C), COMP UOM, Commodity, Site. Automatically excludes Alternate BOMs &amp; negative scrap credits.</> },
  { kind: 'plan', tpl: 'plan', badge: '2. Sales Plan (Auto-Rolls Current Month)', badgeCls: 'bg-sky-500/20 text-sky-300', title: 'Plan details.xlsx', icon: 'ph-calendar-plus', iconCls: 'text-sky-400', btn: 'bg-sky-600 hover:bg-sky-500', label: 'Upload Plan Excel',
    desc: <>Reads <code>Data</code> + <code>Info</code> sheet. Validates <code>max(0, Qty Ordered - Quantity Invoiced)</code> and automatically shifts the rolling month horizon to the current month.</> },
  { kind: 'inventory', tpl: 'inv', badge: '3. On-Hand Inventory', badgeCls: 'bg-emerald-500/20 text-emerald-300', title: 'inventory deatils.xlsx', icon: 'ph-warehouse', iconCls: 'text-emerald-400', btn: 'bg-emerald-600 hover:bg-emerald-500', label: 'Upload Inventory Excel',
    desc: <>Aggregates <code>Qty On Hand - Inv Detail</code> by <code>Item Number</code> across all sites. Immediately re-nets Stamping, Moulding, Plating &amp; Raw Materials.</> },
  { kind: 'po', tpl: 'po', badge: '4. Open Purchase Orders (P Parts Only)', badgeCls: 'bg-amber-500/20 text-amber-300', title: 'Purchase details.xlsx', icon: 'ph-shopping-cart', iconCls: 'text-amber-400', btn: 'bg-amber-600 hover:bg-amber-500', label: 'Upload Purchase Excel',
    desc: <>Aggregates <code>Quantity Open</code> by <code>Item Number</code> and applies Open PO supply strictly to Purchased (<code>P</code>) parts (never <code>L</code> or <code>M</code>).</> },
];

function statusText(kind, m, buckets, totals) {
  if (!m) return 'Loading…';
  const n = (v) => (v || 0).toLocaleString();
  if (kind === 'bom') return m.bomTopParents ? `Loaded: ${m.bomTopParents} Top Parents \u2022 ${n(m.bomEdges)} primary edges (${n(m.bomSkippedAlt)} alternate & ${n(m.bomSkippedNeg)} scrap-credit rows excluded) \u2022 ${m.bomQueryDate}` : 'Not loaded yet \u2014 upload the Master BOM export.';
  if (kind === 'plan') return m.planRows ? `Loaded: ${n(m.planRows)} Plan Lines \u2022 Active Anchor: ${buckets[0]?.label} \u2192 ${buckets[5]?.label} \u2022 ${m.planQueryDate}` : 'Not loaded yet \u2014 upload the Plan export.';
  if (kind === 'inventory') return m.invRows ? `Loaded: ${n(m.invRows)} Inventory Rows \u2022 ${n(totals?.invPoItems)} items with Stock/PO \u2022 ${m.invQueryDate}` : 'Not loaded yet \u2014 upload the Inventory export.';
  return m.poRows ? `Loaded: ${n(m.poRows)} Open PO Lines (applied strictly to P parts) \u2022 ${m.poQueryDate}` : 'Not loaded yet \u2014 upload the Purchase export.';
}

export default function IngestTab({ meta, buckets, totals, onUploaded }) {
  const { can } = useAuth();
  const toast = useToast();
  const [busy, setBusy] = useState('');
  const allowedFor = (kind) => can(`ingest:${kind}`);
  const anyAllowed = CARDS.some((c) => allowedFor(c.kind));

  const upload = async (kind, file, force = false) => {
    if (!file) return;
    setBusy(kind);
    try {
      const r = await api.upload(`/ingest/${kind}${force ? '?force=true' : ''}`, file);
      const m = r.meta;
      const msgs = {
        bom: `Master BOM updated: ${m.bomTopParents} Top Parents, ${m.bomEdges.toLocaleString()} primary edges rebuilt with Multi-Level Netting.`,
        plan: `Plan uploaded (${m.planRows.toLocaleString()} lines). Horizon auto-adjusted to the current month!`,
        inventory: `Inventory updated (${r.rows.toLocaleString()} rows). Multi-level netting recalculated!`,
        po: `Purchase Orders updated (${r.rows.toLocaleString()} lines, applied to P parts only).`,
      };
      toast(msgs[kind], 'success');
      onUploaded();
    } catch (e) {
      if (e.status === 409 && !force) {
        // row-count guard: let an authorised user consciously override it
        if (window.confirm(`${e.message}\n\nUpload anyway and replace the current ${kind.toUpperCase()} data?`)) { setBusy(''); return upload(kind, file, true); }
        toast('Upload cancelled by the row-count guard.', 'warn');
      } else toast(`Error processing ${kind.toUpperCase()} file: ${e.message}`, 'error');
    } finally { setBusy(''); }
  };

  const tpl = async (kind) => {
    try { await api.download(`/ingest/templates/${kind}.xlsx`, { fallbackName: `Template_${kind.toUpperCase()}.xlsx` }); toast(`Downloaded ${kind.toUpperCase()} reference template.`, 'info'); }
    catch (e) { toast(e.message, 'error'); }
  };

  return (
    <div className="space-y-4">
      <div className="glass-card p-4 border-l-4 border-l-emerald-500">
        <h2 className="text-sm font-bold text-white flex items-center gap-2"><i className="ph-bold ph-lightning text-emerald-400"></i> Live Excel / CSV Auto-Ingest Hub</h2>
        <p className="text-xs text-slate-400 mt-1">
          Upload QAD Excel or CSV exports anytime. Uploading a new <strong>Plan Excel</strong> automatically detects the current month and rolls the entire horizon (e.g., <span className="text-sky-300 font-semibold">Past + Dec-26 &rarr; Jan-27 &rarr; Feb-27...</span>). Uploading a new single-sheet <strong>Master BOM Excel</strong> rebuilds all multi-level Stamping/Moulding/Plating &rarr; Raw Material netting trees instantaneously. Data is stored centrally, so every connected user sees the update live.
        </p>
        {!anyAllowed && <p className="text-xs text-amber-300 mt-2">Your role can view data but not upload. Ask an administrator or planner to refresh the feeds.</p>}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {CARDS.map((c) => (
          <div key={c.kind} className="glass-card p-5 space-y-3">
            <div className="flex items-start justify-between">
              <div>
                <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${c.badgeCls}`}>{c.badge}</span>
                <h3 className="text-sm font-bold text-white mt-1">{c.title}</h3>
                <p className="text-xs text-slate-400 mt-0.5">{c.desc}</p>
              </div>
              <i className={`ph-duotone ${c.icon} text-3xl ${c.iconCls}`}></i>
            </div>
            <div className="text-xs bg-slate-900/80 border border-slate-800 rounded-lg px-3 py-2 text-emerald-300">{statusText(c.kind, meta, buckets, totals)}</div>
            <div className="flex flex-wrap items-center gap-2">
              <label className={`px-3.5 py-2 rounded-lg ${c.btn} text-white text-xs font-semibold inline-flex items-center gap-1.5 ${allowedFor(c.kind) && !busy ? 'cursor-pointer' : 'opacity-50 cursor-not-allowed'}`}>
                <i className="ph-bold ph-upload-simple"></i> {busy === c.kind ? 'Processing…' : c.label}
                <input type="file" accept=".xlsx,.xlsm,.csv" disabled={!allowedFor(c.kind) || !!busy} className="hidden"
                  onChange={(e) => { const f = e.target.files[0]; e.target.value = ''; upload(c.kind, f); }} />
              </label>
              <button onClick={() => tpl(c.tpl)} className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 font-medium">Download Template</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
