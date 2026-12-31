import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api.js';
import { useAuth, useRealtime, useToast } from '../context.jsx';
import { fmtNum } from '../util.js';
import ChartCanvas from '../components/ChartCanvas.jsx';
import ShipmentMap, { RISK_COLOR } from '../components/ShipmentMap.jsx';
import ShipmentForm, { MODES, STATUSES, shipmentToForm } from '../components/ShipmentForm.jsx';

const STATUS_STYLE = {
  planned: 'bg-slate-700/50 text-slate-300 border-slate-600', in_transit: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
  at_port: 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40', customs: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  out_for_delivery: 'bg-violet-500/20 text-violet-300 border-violet-500/40', delivered: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
  delayed: 'bg-orange-500/20 text-orange-300 border-orange-500/40', exception: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
  cancelled: 'bg-slate-800 text-slate-500 border-slate-700',
};
const STATUS_HEX = { planned: '#64748b', in_transit: '#38bdf8', at_port: '#22d3ee', customs: '#f59e0b', out_for_delivery: '#a78bfa', delivered: '#10b981', delayed: '#fb923c', exception: '#f43f5e', cancelled: '#334155' };
const MODE_ICON = { sea: 'ph-boat', air: 'ph-airplane-tilt', road: 'ph-truck', rail: 'ph-train', courier: 'ph-package' };
const label = (s) => s.replace(/_/g, ' ');

export const StatusPill = ({ status }) => (
  <span className={`px-2 py-0.5 rounded-full border text-[10px] font-bold capitalize ${STATUS_STYLE[status] || STATUS_STYLE.planned}`}>{label(status)}</span>
);
const RiskDot = ({ risk }) => (
  <span className="inline-flex items-center gap-1 text-[10px] font-semibold capitalize" style={{ color: RISK_COLOR[risk] }}>
    <span className="w-1.5 h-1.5 rounded-full" style={{ background: RISK_COLOR[risk] }}></span>{risk}
  </span>
);

function etaText(s) {
  if (!s.eta) return '\u2014';
  if (!s.active) return s.eta.slice(0, 10);
  if (s.daysToEta == null) return s.eta.slice(0, 10);
  const d = s.daysToEta;
  return `${s.eta.slice(0, 10)} (${d === 0 ? 'today' : d > 0 ? `in ${d}d` : `${-d}d late`})`;
}

export default function ShipmentsTab() {
  const { can } = useAuth();
  const toast = useToast();
  const { connected, subscribe } = useRealtime();
  const canWrite = can('shipments:write');

  const [items, setItems] = useState([]);
  const [kpis, setKpis] = useState(null);
  const [loading, setLoading] = useState(true);
  const [flt, setFlt] = useState({ q: '', status: '', mode: '', direction: '', risk: '' });
  const [selId, setSelId] = useState('');
  const [detail, setDetail] = useState(null);
  const [form, setForm] = useState(null);       // null | {} | initial
  const fileRef = useRef(null);

  const qs = useMemo(() => new URLSearchParams(Object.entries(flt).filter(([, v]) => v)).toString(), [flt]);

  const load = useCallback(async () => {
    try {
      const r = await api.get(`/shipments${qs ? '?' + qs : ''}`);
      setItems(r.items); setKpis(r.kpis);
    } catch (e) { toast(e.message, 'error'); } finally { setLoading(false); }
  }, [qs, toast]);

  const loadDetail = useCallback(async (id) => {
    if (!id) { setDetail(null); return; }
    try { setDetail(await api.get(`/shipments/${encodeURIComponent(id)}`)); } catch { setDetail(null); }
  }, []);

  useEffect(() => { const t = setTimeout(load, flt.q ? 250 : 0); return () => clearTimeout(t); }, [load, flt.q]);
  useEffect(() => { loadDetail(selId); }, [selId, loadDetail]);

  // live updates: refresh list + open detail whenever a shipment changes anywhere
  const timer = useRef(null);
  useEffect(() => subscribe((m) => {
    if (!m.type?.startsWith('shipment.') && m.type !== 'dataset.updated') return;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => { load(); if (selId) loadDetail(selId); }, 300);
  }), [subscribe, load, loadDetail, selId]);
  useEffect(() => () => clearTimeout(timer.current), []);

  const importFile = async (file) => {
    if (!file) return;
    try {
      const r = await api.upload('/shipments/import', file);
      toast(`Imported shipments: ${r.created} new, ${r.updated} updated${r.errorCount ? `, ${r.errorCount} row(s) rejected (${r.errors[0].error})` : ''}.`, r.errorCount ? 'warn' : 'success');
      load();
    } catch (e) { toast(e.message, 'error'); }
  };
  const exportAs = async (format) => {
    try { await api.download(`/shipments/export?format=${format}${qs ? '&' + qs : ''}`, { fallbackName: `Shipments.${format}` }); } catch (e) { toast(e.message, 'error'); }
  };
  const remove = async (id) => {
    if (!window.confirm(`Delete shipment ${id} and its event history?`)) return;
    try { await api.del(`/shipments/${encodeURIComponent(id)}`); setSelId(''); load(); toast(`Shipment ${id} deleted.`, 'info'); } catch (e) { toast(e.message, 'error'); }
  };

  const statusChart = useMemo(() => {
    const entries = Object.entries(kpis?.byStatus || {});
    return { type: 'doughnut', data: { labels: entries.map(([k]) => label(k)), datasets: [{ data: entries.map(([, v]) => v), backgroundColor: entries.map(([k]) => STATUS_HEX[k]), borderColor: '#0f172a', borderWidth: 2 }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'right', labels: { color: '#cbd5e1', font: { size: 11 } } } } } };
  }, [kpis]);
  const weekChart = useMemo(() => {
    const entries = Object.entries(kpis?.etaByWeek || {});
    return { type: 'bar', data: { labels: entries.map(([k]) => k.slice(5)), datasets: [{ label: 'Active shipments arriving (week of)', data: entries.map(([, v]) => v), backgroundColor: 'rgba(56,189,248,0.72)', borderRadius: 5 }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { labels: { color: '#cbd5e1', font: { size: 11 } } } }, scales: { x: { ticks: { color: '#94a3b8' }, grid: { display: false } }, y: { ticks: { color: '#94a3b8', precision: 0 }, grid: { color: 'rgba(51,65,85,0.3)' } } } } };
  }, [kpis]);
  const modeChart = useMemo(() => {
    const entries = Object.entries(kpis?.byMode || {});
    return { type: 'doughnut', data: { labels: entries.map(([k]) => k), datasets: [{ data: entries.map(([, v]) => v), backgroundColor: ['#38bdf8', '#a78bfa', '#f59e0b', '#10b981', '#f43f5e'], borderColor: '#0f172a', borderWidth: 2 }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'right', labels: { color: '#cbd5e1', font: { size: 11 } } } } } };
  }, [kpis]);

  const sel = 'bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100';
  const k = kpis || {};
  const sh = detail?.shipment;

  return (
    <div className="space-y-4">
      <div className="glass-card p-4 flex flex-wrap items-center justify-between gap-3 border-l-4 border-l-sky-500">
        <div>
          <h2 className="text-sm font-bold text-white flex items-center gap-2"><i className="ph-bold ph-truck text-sky-400"></i> Real-Time Shipment Tracking
            <span className={`inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full border ${connected ? 'text-emerald-300 border-emerald-500/40 bg-emerald-500/10' : 'text-amber-300 border-amber-500/40 bg-amber-500/10'}`}>
              <span className={`w-1.5 h-1.5 rounded-full ${connected ? 'bg-emerald-400' : 'bg-amber-400 animate-pulse'}`}></span>{connected ? 'LIVE' : 'RECONNECTING'}
            </span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">Inbound &amp; outbound shipments across modes, linked to the MRP shortage radar. Updates stream in from carrier/TMS webhooks and user entries.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canWrite && <button onClick={() => setForm({})} className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold flex items-center gap-1.5"><i className="ph-bold ph-plus"></i> New Shipment</button>}
          {canWrite && (
            <label className="px-3 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 text-white text-xs font-semibold cursor-pointer flex items-center gap-1.5">
              <i className="ph-bold ph-upload-simple"></i> Import Excel/CSV
              <input ref={fileRef} type="file" accept=".xlsx,.xlsm,.csv" className="hidden" onChange={(e) => { const f = e.target.files[0]; e.target.value = ''; importFile(f); }} />
            </label>
          )}
          <button onClick={() => api.download('/shipments/template.xlsx', { fallbackName: 'Template_SHIPMENTS.xlsx' }).catch((e) => toast(e.message, 'error'))} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 font-medium">Template</button>
          <div className="flex">
            <button onClick={() => exportAs('xlsx')} disabled={!can('export')} className="px-3 py-1.5 rounded-l-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center gap-1.5"><i className="ph ph-download-simple"></i> Export</button>
            <button onClick={() => exportAs('pdf')} disabled={!can('export')} title="Export as PDF" className="px-2.5 py-1.5 rounded-r-lg bg-emerald-700 hover:bg-emerald-600 border-l border-emerald-500/40 text-white text-xs"><i className="ph-bold ph-file-pdf"></i></button>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <Kpi title="Active Shipments" value={fmtNum(k.active)} sub={`${fmtNum(k.total)} total`} />
        <Kpi title="In Transit" value={fmtNum(k.inTransit)} cls="text-sky-400" sub="on the move" />
        <Kpi title="Delayed / Exception" value={fmtNum(k.delayed)} cls="text-rose-400" sub="late, held or flagged" border="border-rose-500/30" />
        <Kpi title="Arriving \u2264 7 days" value={fmtNum(k.arriving7d)} cls="text-violet-300" sub="by ETA" />
        <Kpi title="Covering Shortages" value={fmtNum(k.shortageLinked)} cls="text-amber-300" sub="carry items now in shortage" border="border-amber-500/30" />
        <Kpi title="On-Time Delivery" value={k.onTimeRate == null ? '\u2014' : `${k.onTimeRate}%`} cls="text-emerald-400" sub={`${fmtNum(k.delivered)} delivered`} border="border-emerald-500/30" />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-5 gap-4">
        <div className="xl:col-span-3 glass-card p-4 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <input value={flt.q} onChange={(e) => setFlt({ ...flt, q: e.target.value })} type="text" placeholder="Search shipment, PO, carrier, item..." className={`${sel} placeholder-slate-500 focus:border-sky-500 focus:outline-none min-w-[220px]`} />
            <select value={flt.status} onChange={(e) => setFlt({ ...flt, status: e.target.value })} className={sel}><option value="">All statuses</option>{STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</select>
            <select value={flt.mode} onChange={(e) => setFlt({ ...flt, mode: e.target.value })} className={sel}><option value="">All modes</option>{MODES.map((m) => <option key={m}>{m}</option>)}</select>
            <select value={flt.direction} onChange={(e) => setFlt({ ...flt, direction: e.target.value })} className={sel}><option value="">In &amp; outbound</option><option value="inbound">Inbound</option><option value="outbound">Outbound</option></select>
            <select value={flt.risk} onChange={(e) => setFlt({ ...flt, risk: e.target.value })} className={sel}><option value="">Any risk</option><option value="high">High risk</option><option value="medium">Medium risk</option><option value="low">Low risk</option></select>
          </div>
          <div className="max-h-[520px] overflow-auto rounded-lg border border-slate-800">
            <table className="w-full text-xs text-left sticky-th">
              <thead className="text-[11px] text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="px-2.5 py-2.5">Shipment</th><th className="px-2.5 py-2.5">Route</th><th className="px-2.5 py-2.5">ETA</th>
                  <th className="px-2.5 py-2.5">Status</th><th className="px-2.5 py-2.5">Risk</th><th className="px-2.5 py-2.5 text-right">Items</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 tabular-nums">
                {!loading && items.length === 0 && (
                  <tr><td colSpan={6} className="px-4 py-10 text-center text-slate-400">
                    {Object.values(flt).some(Boolean) ? 'No shipments match the filters.' : 'No shipments yet. Add one, import an Excel/CSV, or connect a carrier webhook.'}
                  </td></tr>
                )}
                {items.map((s) => (
                  <tr key={s.id} onClick={() => setSelId(s.id)} className={`cursor-pointer hover:bg-slate-800/45 ${s.id === selId ? 'bg-sky-950/30' : ''}`}>
                    <td className="px-2.5 py-2">
                      <div className="font-semibold text-white flex items-center gap-1.5"><i className={`ph ${MODE_ICON[s.mode] || 'ph-truck'} text-sky-400`}></i>{s.shipmentNo}
                        <span className="text-[10px] font-medium text-slate-500 uppercase">{s.direction === 'inbound' ? 'in' : 'out'}</span></div>
                      <div className="text-[11px] text-slate-400 truncate max-w-[180px]">{s.reference || '\u2014'} {s.carrier ? `\u2022 ${s.carrier}` : ''}</div>
                    </td>
                    <td className="px-2.5 py-2 text-slate-300"><div className="truncate max-w-[200px]">{s.origin.name || '?'} {'\u2192'} {s.destination.name || '?'}</div>
                      <div className="mt-1 h-1 rounded bg-slate-800 w-28"><div className="h-1 rounded bg-sky-500" style={{ width: `${Math.round(s.progress * 100)}%` }}></div></div></td>
                    <td className={`px-2.5 py-2 ${s.overdue ? 'text-rose-300 font-semibold' : 'text-slate-300'}`}>{etaText(s)}</td>
                    <td className="px-2.5 py-2"><StatusPill status={s.status} /></td>
                    <td className="px-2.5 py-2"><RiskDot risk={s.risk} /></td>
                    <td className="px-2.5 py-2 text-right">{s.lines.length}{s.shortageLinked && <span title={`Carries shortage items: ${s.shortageItems.join(', ')}`} className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 text-[10px] font-bold">SHORT</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="xl:col-span-2 space-y-4">
          <div className="glass-card p-3"><ShipmentMap items={items} selectedId={selId} onSelect={setSelId} /></div>
          {sh ? (
            <Detail sh={sh} events={detail.events} canWrite={canWrite} onEdit={() => setForm(shipmentToForm(sh))} onDelete={() => remove(sh.id)} onChanged={() => { loadDetail(sh.id); load(); }} />
          ) : (
            <div className="glass-card p-5 text-xs text-slate-400">Select a shipment (table or map) to see its route, items and event timeline.</div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="glass-card p-4"><h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-3">Shipments by Status</h3><ChartCanvas config={statusChart} className="relative h-56 w-full" /></div>
        <div className="glass-card p-4"><h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-3">Arrivals by Week (Active)</h3><ChartCanvas config={weekChart} className="relative h-56 w-full" /></div>
        <div className="glass-card p-4"><h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-3">Transport Mode Mix</h3><ChartCanvas config={modeChart} className="relative h-56 w-full" /></div>
      </div>

      {form && <ShipmentForm initial={form.shipmentNo ? form : null} onClose={() => setForm(null)} onSaved={(id) => { setForm(null); setSelId(id); load(); loadDetail(id); }} />}
    </div>
  );
}

function Kpi({ title, value, sub, cls = 'text-white', border = '' }) {
  return (
    <div className={`glass-card p-3.5 ${border}`}>
      <div className="text-[11px] text-slate-400 font-medium">{title}</div>
      <div className={`text-xl font-bold tabular-nums mt-1 ${cls}`}>{value}</div>
      <div className="text-[11px] text-slate-500 mt-0.5">{sub}</div>
    </div>
  );
}

function Detail({ sh, events, canWrite, onEdit, onDelete, onChanged }) {
  const toast = useToast();
  const [ev, setEv] = useState({ status: '', location: '', lat: '', lng: '', note: '', eta: '' });
  const [busy, setBusy] = useState(false);
  const field = 'w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none';

  const submit = async (e) => {
    e.preventDefault(); setBusy(true);
    try {
      await api.post(`/shipments/${encodeURIComponent(sh.id)}/events`, {
        status: ev.status || null, location: ev.location, note: ev.note, eta: ev.eta || null,
        lat: ev.lat === '' ? null : Number(ev.lat), lng: ev.lng === '' ? null : Number(ev.lng),
      });
      setEv({ status: '', location: '', lat: '', lng: '', note: '', eta: '' });
      toast('Event recorded.', 'success'); onChanged();
    } catch (err) { toast(err.message, 'error'); } finally { setBusy(false); }
  };

  return (
    <div className="glass-card p-4 space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2 flex-wrap"><h3 className="text-sm font-bold text-white">{sh.shipmentNo}</h3><StatusPill status={sh.status} /><RiskDot risk={sh.risk} /></div>
          <p className="text-[11px] text-slate-400 mt-0.5">{sh.reference || 'No reference'} {'\u2022'} {sh.carrier || 'No carrier'} {sh.trackingNo ? `\u2022 ${sh.trackingNo}` : ''}</p>
        </div>
        {canWrite && <div className="flex gap-1.5"><button onClick={onEdit} className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-200">Edit</button><button onClick={onDelete} className="px-2 py-1 rounded bg-rose-900/60 hover:bg-rose-800 text-[11px] text-rose-200">Delete</button></div>}
      </div>
      <div className="text-xs text-slate-300">{sh.origin.name || '?'} {'\u2192'} {sh.destination.name || '?'}</div>
      <div className="h-1.5 rounded bg-slate-800"><div className="h-1.5 rounded bg-gradient-to-r from-sky-500 to-emerald-500" style={{ width: `${Math.round(sh.progress * 100)}%` }}></div></div>
      <div className="grid grid-cols-4 gap-2 text-[11px]">
        {[['ETD', sh.etd], ['ETA', sh.eta], ['ATA', sh.ata], ['Need by', sh.needBy]].map(([t, v]) => (
          <div key={t}><div className="text-slate-500">{t}</div><div className={`font-semibold ${t === 'ETA' && (sh.overdue || sh.lateVsNeedBy) ? 'text-rose-300' : 'text-slate-200'}`}>{v ? v.slice(0, 10) : '\u2014'}</div></div>
        ))}
      </div>
      {sh.lateVsNeedBy && <div className="text-[11px] rounded border border-rose-500/40 bg-rose-950/40 text-rose-200 px-2 py-1.5">ETA is later than the need-by date.</div>}

      <div>
        <div className="text-[11px] font-semibold text-slate-400 mb-1">Items</div>
        <div className="space-y-1 max-h-28 overflow-auto">
          {sh.lines.length === 0 && <div className="text-[11px] text-slate-500">No items listed.</div>}
          {sh.lines.map((l, i) => (
            <div key={i} className="flex items-center justify-between text-xs bg-slate-900/60 rounded px-2 py-1">
              <span className="font-mono text-slate-200">{l.item}</span>
              <span className="tabular-nums text-slate-300">{fmtNum(l.qty, 'auto')} {l.uom}
                {sh.shortageItems.includes(l.item) && <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 text-[10px] font-bold">IN SHORTAGE</span>}</span>
            </div>
          ))}
        </div>
      </div>

      {canWrite && (
        <form onSubmit={submit} className="space-y-2 border-t border-slate-800 pt-3">
          <div className="text-[11px] font-semibold text-slate-400">Add tracking event</div>
          <div className="grid grid-cols-2 gap-2">
            <select value={ev.status} onChange={(e) => setEv({ ...ev, status: e.target.value })} className={field}><option value="">(keep status)</option>{STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</select>
            <input value={ev.location} onChange={(e) => setEv({ ...ev, location: e.target.value })} placeholder="Location" className={field} />
            <input type="number" step="any" value={ev.lat} onChange={(e) => setEv({ ...ev, lat: e.target.value })} placeholder="Lat" className={field} />
            <input type="number" step="any" value={ev.lng} onChange={(e) => setEv({ ...ev, lng: e.target.value })} placeholder="Lng" className={field} />
            <input type="date" value={ev.eta} onChange={(e) => setEv({ ...ev, eta: e.target.value })} title="Revised ETA" className={field} />
            <input value={ev.note} onChange={(e) => setEv({ ...ev, note: e.target.value })} placeholder="Note" className={field} />
          </div>
          <button disabled={busy || (!ev.status && !ev.location && !ev.note && ev.lat === '' && !ev.eta)} className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white text-xs font-semibold">{busy ? 'Saving…' : 'Record event'}</button>
        </form>
      )}

      <div>
        <div className="text-[11px] font-semibold text-slate-400 mb-1">Timeline</div>
        <ol className="space-y-2 max-h-52 overflow-auto border-l border-slate-700 ml-1.5 pl-3">
          {events.length === 0 && <li className="text-[11px] text-slate-500">No events yet.</li>}
          {events.map((e) => (
            <li key={e.id} className="relative text-xs">
              <span className="absolute -left-[17px] top-1 w-2 h-2 rounded-full" style={{ background: STATUS_HEX[e.status] || '#64748b' }}></span>
              <div className="text-slate-200 font-medium">{e.status ? label(e.status) : 'Update'}{e.location ? ` \u2022 ${e.location}` : ''}</div>
              <div className="text-[10px] text-slate-500">{new Date(e.ts).toLocaleString()} {'\u2022'} {e.source}</div>
              {e.note && <div className="text-[11px] text-slate-400">{e.note}</div>}
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
