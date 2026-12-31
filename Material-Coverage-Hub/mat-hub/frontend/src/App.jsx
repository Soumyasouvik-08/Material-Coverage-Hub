import React, { useCallback, useEffect, useState } from 'react';
import { api } from './api.js';
import { AuthProvider, RealtimeProvider, ToastProvider, useAuth, useRealtime, useToast } from './context.jsx';
import Login from './components/Login.jsx';
import useAnalysis from './useAnalysis.js';
import ExplorerTab from './tabs/ExplorerTab.jsx';
import RadarTab from './tabs/RadarTab.jsx';
import WhereUsedTab from './tabs/WhereUsedTab.jsx';
import IngestTab from './tabs/IngestTab.jsx';
import AnalyticsTab from './tabs/AnalyticsTab.jsx';
import ShipmentsTab from './tabs/ShipmentsTab.jsx';
import AdminTab from './tabs/AdminTab.jsx';
import AlertsBell, { useAlerts } from './components/AlertsBell.jsx';

const DEFAULT_FILTERS = {
  anchor: null, dateBasis: 'promised', site: 'ALL', netFgStock: false,
  hpl: 'ALL', group: 'ALL', monthScope: 'ALL', fg: '', fgSearch: '',
};

// `any` = the user needs at least one of these permissions to see the tab
const TABS = [
  { id: 'explorer', any: ['mrp:view'], icon: 'ph-tree-structure', label: 'FG & Multi-Level BOM Explorer' },
  { id: 'radar', any: ['mrp:view'], icon: 'ph-warning-octagon', label: 'Scoped Shortage Radar', badge: true },
  { id: 'whereused', any: ['mrp:view'], icon: 'ph-git-branch', label: 'Where-Used & Process Routing' },
  { id: 'upload', any: ['ingest:bom', 'ingest:plan', 'ingest:inventory', 'ingest:po'], icon: 'ph-upload-simple', label: 'Live Auto-Ingest Hub (4 Excel Files)' },
  { id: 'analytics', any: ['mrp:view'], icon: 'ph-chart-bar', label: 'Demand & Netting Analytics' },
  { id: 'shipments', any: ['shipments:view'], icon: 'ph-truck', label: 'Shipment Tracking' },
  { id: 'admin', any: ['console:users', 'console:settings', 'console:audit'], icon: 'ph-gear-six', label: 'Admin Console' },
];

function Hub() {
  const { user, logout, can } = useAuth();
  const toast = useToast();
  const { connected, subscribe } = useRealtime();

  const visibleTabs = TABS.filter((t) => t.any.some((p) => can(p)));
  const canMrp = can('mrp:view');
  const [tab, setTab] = useState(() => visibleTabs[0]?.id || 'explorer');
  const [f, setF] = useState(DEFAULT_FILTERS);
  const [mode, setMode] = useState('single');
  const [bomFilter, setBomFilter] = useState('ALL');
  const [bomSearch, setBomSearch] = useState('');
  const [wuComponent, setWuComponent] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  const patch = useCallback((p) => setF((cur) => ({ ...cur, ...p })), []);
  const { data, loading, error } = useAnalysis(f, !!user && canMrp, patch, refreshKey);
  const { alerts, stale } = useAlerts(refreshKey);

  useEffect(() => subscribe((m) => {
    if (m.type === 'settings.updated') {
      setRefreshKey((k) => k + 1);
      toast(`Rules & thresholds were changed by ${m.by || 'an administrator'}. Recalculating…`, 'info');
    }
    if (m.type === 'dataset.updated') {
      setRefreshKey((k) => k + 1);
      toast(`Dataset updated by ${m.by || 'another user'} (${m.kind}). Recalculating…`, 'info');
    }
  }), [subscribe, toast]);

  const reload = useCallback(() => setRefreshKey((k) => k + 1), []);

  const onHplChange = (hpl) => { patch({ hpl, group: 'ALL' }); if (hpl !== 'ALL') setMode('scope'); };
  const onGroupChange = (group) => { patch({ group }); if (group !== 'ALL') setMode('scope'); };
  const onFgSelect = (fg) => { patch({ fg }); setMode('single'); };
  const resetAll = () => {
    setF((c) => ({ ...c, hpl: 'ALL', group: 'ALL', monthScope: 'ALL', fgSearch: '', site: 'ALL', netFgStock: false }));
    setMode('single'); setBomFilter('ALL'); setBomSearch('');
    toast('All filters reset to full scope.', 'info');
  };
  const openWhereUsed = (code) => { setWuComponent(code); setTab('whereused'); };
  const jumpToFg = (code) => { patch({ fg: code, fgSearch: '' }); setMode('single'); setTab('explorer'); };

  const exportBody = (report, extra = {}) => ({ ...f, report, mode, bomFilter, bomSearch, ...extra });
  const doExport = async (report, format, extra) => {
    try {
      const name = await api.download('/export/mrp', { method: 'POST', body: { ...exportBody(report, extra), format }, fallbackName: `${report}.${format}` });
      toast(`Exported ${name}`, 'success');
    } catch (e) { toast('Export failed: ' + e.message, 'error'); }
  };

  const meta = data?.meta;
  const buckets = data?.buckets || [];
  const horizonLabel = buckets.length ? `${buckets[0].label} \u2192 ${buckets[5].label}` : '';
  const metaLine = !data ? 'Loading live MRP dataset...'
    : data.empty ? 'No data loaded yet \u2014 upload your QAD exports in the Live Auto-Ingest Hub.'
      : `Live Data: ${meta.planRows.toLocaleString()} Plan Lines (${data.totals.fgs} FGs, ${data.totals.bomMatched} BOM-Matched) \u2022 ${meta.bomTopParents} Master BOM Trees (${meta.bomEdges.toLocaleString()} edges) \u2022 Query Date: ${meta.planQueryDate}`;

  const sel = 'bg-transparent text-xs font-semibold text-slate-100 focus:outline-none cursor-pointer';
  const filterSel = 'w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none';
  const sites = data?.sites || [];

  return (
    <>
      {/* TOP COMMAND BAR */}
      <header className="sticky top-0 z-30 bg-slate-950/95 backdrop-blur border-b border-slate-800 px-4 lg:px-6 py-3">
        <div className="max-w-[1680px] mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-sky-500 to-emerald-500 flex items-center justify-center shadow-lg shadow-sky-500/20">
              <i className="ph-bold ph-layers text-white text-xl"></i>
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h1 className="text-base lg:text-lg font-bold tracking-tight text-white">Material Coverage &amp; Demand Automation Hub</h1>
                <span className="px-2 py-0.5 text-[11px] font-semibold rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">Multi-Level Netting ON</span>
              </div>
              <p className="text-xs text-slate-400" id="headerMetaLine">{metaLine}</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 bg-slate-900 border border-slate-700/80 rounded-lg px-2.5 py-1.5">
              <i className="ph ph-calendar-check text-sky-400 text-sm"></i>
              <span className="text-[11px] text-slate-400 font-medium">Anchor Month:</span>
              <select value={data?.anchor || ''} onChange={(e) => patch({ anchor: e.target.value })} className="bg-transparent text-xs font-semibold text-sky-300 focus:outline-none cursor-pointer">
                {(data?.anchorOptions || []).map((o) => <option key={o.value} value={o.value} className="bg-slate-900">{o.label}</option>)}
              </select>
            </div>
            <div className="flex items-center gap-1.5 bg-slate-900 border border-slate-700/80 rounded-lg px-2.5 py-1.5">
              <i className="ph ph-clock-clockwise text-amber-400 text-sm"></i>
              <span className="text-[11px] text-slate-400 font-medium">Date Basis:</span>
              <select value={f.dateBasis} onChange={(e) => patch({ dateBasis: e.target.value })} className={sel}>
                <option value="promised" className="bg-slate-900">Promised Due Date</option>
                <option value="required" className="bg-slate-900">Customer Required Date</option>
              </select>
            </div>
            <div className="flex items-center gap-1.5 bg-slate-900 border border-slate-700/80 rounded-lg px-2.5 py-1.5">
              <i className="ph ph-factory text-emerald-400 text-sm"></i>
              <span className="text-[11px] text-slate-400 font-medium">Site:</span>
              <select value={f.site} onChange={(e) => patch({ site: e.target.value })} className={sel}>
                <option value="ALL" className="bg-slate-900">{sites.length ? `All Sites (${sites.join(' + ')})` : 'All Sites'}</option>
                {sites.map((s) => <option key={s} value={s} className="bg-slate-900">Site {s}</option>)}
              </select>
            </div>
            <label className="flex items-center gap-2 bg-slate-900 border border-slate-700/80 rounded-lg px-2.5 py-1.5 cursor-pointer select-none" title="When enabled, FG On-Hand stock also nets FG Open Demand before exploding to Level 1">
              <input type="checkbox" checked={f.netFgStock} onChange={(e) => patch({ netFgStock: e.target.checked })} className="accent-emerald-500 rounded cursor-pointer" />
              <span className="text-xs font-medium text-slate-200">Net FG Stock</span>
            </label>
            <div className="flex">
              <button onClick={() => doExport('master', 'xlsx')} disabled={!can('export')} className="flex items-center gap-1.5 px-3 py-1.5 rounded-l-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold transition shadow-sm">
                <i className="ph-bold ph-microsoft-excel-logo text-sm"></i> Export Scoped Excel
              </button>
              <button onClick={() => doExport('master', 'pdf')} disabled={!can('export')} title="Export scoped MRP as PDF" className="px-2.5 py-1.5 rounded-r-lg bg-emerald-700 hover:bg-emerald-600 border-l border-emerald-500/40 text-white text-xs font-semibold">
                <i className="ph-bold ph-file-pdf text-sm"></i>
              </button>
            </div>
            <AlertsBell alerts={alerts} />
            <div className="flex items-center gap-2 bg-slate-900 border border-slate-700/80 rounded-lg px-2.5 py-1.5" title={connected ? 'Live updates connected' : 'Live updates reconnecting…'}>
              <span className={`w-2 h-2 rounded-full ${connected ? 'bg-emerald-400' : 'bg-amber-400 animate-pulse'}`}></span>
              <span className="text-[11px] text-slate-300 max-w-[140px] truncate">{user.name || user.email}</span>
              <span className="text-[10px] uppercase px-1.5 py-0.5 rounded bg-slate-800 text-sky-300">{user.role}</span>
              {(user.scope?.sites?.length || user.scope?.hpls?.length) ? <span title="Your data scope is restricted" className="text-[10px] text-amber-300"><i className="ph-bold ph-funnel"></i></span> : null}
              <button onClick={logout} title="Sign out" className="text-slate-400 hover:text-white"><i className="ph ph-sign-out text-sm"></i></button>
            </div>
          </div>
        </div>

        {/* NAVIGATION TABS */}
        <div className="max-w-[1680px] mx-auto mt-3 flex flex-wrap items-center justify-between gap-2">
          <nav className="flex flex-wrap gap-1.5">
            {visibleTabs.map((t) => (
              <button key={t.id} onClick={() => setTab(t.id)} className={`tab-btn ${tab === t.id ? 'active' : ''} px-3.5 py-1.5 rounded-lg border border-slate-800 text-xs font-semibold text-slate-300 flex items-center gap-1.5`}>
                <i className={`ph-bold ${t.icon}`}></i> {t.label}
                {t.badge && <span className="ml-1 px-1.5 py-0.2 rounded-full bg-rose-500/20 text-rose-300 text-[10px]">{data?.scoped.shortCount ?? 0}</span>}
              </button>
            ))}
          </nav>
          <div className="flex items-center gap-2 text-xs">
            <span className="text-slate-400">Horizon Window:</span>
            <span className="px-2.5 py-1 rounded-md bg-sky-500/15 border border-sky-500/30 text-sky-300 font-semibold tabular-nums">{horizonLabel}</span>
          </div>
        </div>
      </header>

      {stale && (
        <div id="staleBanner" className="bg-amber-950/60 border-b border-amber-700/50 px-4 lg:px-6 py-1.5 text-xs text-amber-200">
          <i className="ph-bold ph-hourglass-medium mr-1"></i> Data feeds are stale: the oldest upload is {stale.days} days old (threshold {stale.after} days). Refresh them in the Live Auto-Ingest Hub.
        </div>
      )}

      {/* GLOBAL HPL / ITEM GROUP / HORIZON FILTER BAR */}
      {canMrp && tab !== 'shipments' && tab !== 'upload' && tab !== 'admin' && (
        <section className="bg-slate-925 border-b border-slate-800/80 px-4 lg:px-6 py-2.5">
          <div className="max-w-[1680px] mx-auto grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2.5 items-end">
            <div className="lg:col-span-2">
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">HPL Filter</label>
              <select value={f.hpl} onChange={(e) => onHplChange(e.target.value)} className={filterSel}>
                <option value="ALL">All HPLs ({data?.hpls.length || 0})</option>
                {(data?.hpls || []).map((h) => <option key={h} value={h}>HPL {h}</option>)}
              </select>
            </div>
            <div className="lg:col-span-2">
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">Item Group Filter</label>
              <select value={f.group} onChange={(e) => onGroupChange(e.target.value)} className={filterSel}>
                <option value="ALL">All Item Groups ({data?.groups.length || 0})</option>
                {(data?.groups || []).map((g) => <option key={g} value={g}>{g}</option>)}
              </select>
            </div>
            <div className="lg:col-span-2">
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">Month Horizon Scope</label>
              <select value={f.monthScope} onChange={(e) => patch({ monthScope: e.target.value })} className={filterSel}>
                <option value="ALL">All Horizons (Full Open Plan)</option>
                {buckets.map((b) => <option key={b.key} value={b.key}>Up to {b.label}</option>)}
              </select>
            </div>
            <div className="lg:col-span-3">
              <label className="block text-[11px] font-semibold text-slate-400 mb-1">Search / Select Finished Good (FG)</label>
              <div className="flex gap-1.5">
                <input value={f.fgSearch} onChange={(e) => patch({ fgSearch: e.target.value })} type="text" placeholder="Filter FG code or desc..." className="w-1/2 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none" />
                <select value={data?.resolved.fg || ''} onChange={(e) => onFgSelect(e.target.value)} className="w-1/2 bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-xs text-sky-300 font-semibold focus:border-sky-500 focus:outline-none">
                  {!data?.fgOptions.length && <option value="">No matching FGs</option>}
                  {(data?.fgOptions || []).map((o) => <option key={o.code} value={o.code}>{o.code} ({Math.round(o.open).toLocaleString('en-US')}){o.hasBom ? '' : ' [No BOM]'}</option>)}
                </select>
              </div>
            </div>
            <div className="lg:col-span-3 flex items-center justify-end gap-2">
              <div className="inline-flex rounded-lg bg-slate-900 border border-slate-700 p-0.5">
                <button onClick={() => setMode('single')} className={`px-2.5 py-1 rounded-md text-xs font-semibold transition ${mode === 'single' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-white'}`}>Single FG BOM</button>
                <button onClick={() => setMode('scope')} className={`px-2.5 py-1 rounded-md text-xs font-semibold transition ${mode === 'scope' ? 'bg-emerald-600 text-white' : 'text-slate-400 hover:text-white'}`}>HPL / Group Aggregate BOM</button>
              </div>
              <button onClick={resetAll} className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-300 font-medium" title="Reset all filters">
                <i className="ph ph-arrow-counter-clockwise"></i>
              </button>
            </div>
          </div>
        </section>
      )}

      <main className="flex-1 max-w-[1680px] w-full mx-auto px-4 lg:px-6 py-4 space-y-4">
        {error && <div className="glass-card px-4 py-3 text-xs text-rose-300 border-l-4 border-l-rose-500">Could not load analysis: {error}</div>}
        {loading && !data && <div className="glass-card px-4 py-3 text-xs text-slate-400">Calculating multi-level netting…</div>}

        {data && tab === 'explorer' && (
          <ExplorerTab data={data} filters={f} mode={mode} bomFilter={bomFilter} setBomFilter={setBomFilter}
            bomSearch={bomSearch} setBomSearch={setBomSearch} openWhereUsed={openWhereUsed}
            onExport={(fmt) => doExport('explorer', fmt)} canExport={can('export')} goIngest={() => setTab('upload')} />
        )}
        {data && tab === 'radar' && (
          <RadarTab data={data} filters={f} openWhereUsed={openWhereUsed} doExport={doExport} canExport={can('export')} />
        )}
        {data && tab === 'whereused' && (
          <WhereUsedTab data={data} filters={f} component={wuComponent} setComponent={setWuComponent}
            jumpToFg={jumpToFg} doExport={doExport} canExport={can('export')} refreshKey={refreshKey} />
        )}
        {tab === 'upload' && <IngestTab meta={data?.meta} buckets={buckets} totals={data?.totals} onUploaded={reload} />}
        {data && tab === 'analytics' && <AnalyticsTab data={data} />}
        {tab === 'shipments' && <ShipmentsTab />}
        {tab === 'admin' && <AdminTab onSettingsSaved={reload} />}
        {!visibleTabs.length && <div className="glass-card px-4 py-3 text-xs text-amber-300">Your account has no feature permissions yet. Ask an administrator to assign a role.</div>}
      </main>
    </>
  );
}

function Gate() {
  const { user, ready } = useAuth();
  if (!ready) return <div className="flex-1 flex items-center justify-center text-xs text-slate-400">Loading…</div>;
  if (!user) return <Login />;
  return <RealtimeProvider><Hub /></RealtimeProvider>;
}

export default function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <Gate />
      </AuthProvider>
    </ToastProvider>
  );
}
