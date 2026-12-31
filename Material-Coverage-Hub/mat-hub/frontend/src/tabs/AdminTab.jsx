import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../api.js';
import { useAuth, useToast } from '../context.jsx';

const inp = 'bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none';
const btn = 'px-3 py-1.5 rounded-lg text-xs font-semibold text-white';
const SUBS = [
  { id: 'users', perm: 'console:users', icon: 'ph-users', label: 'Users' },
  { id: 'roles', perm: 'console:users', icon: 'ph-shield-check', label: 'Roles & Feature Permissions' },
  { id: 'rules', perm: 'console:settings', icon: 'ph-sliders-horizontal', label: 'Rules & Thresholds' },
  { id: 'audit', perm: 'console:audit', icon: 'ph-clipboard-text', label: 'Audit Log' },
];
const csv = (s) => s.split(',').map((x) => x.trim()).filter(Boolean);

function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="block text-[11px] font-semibold text-slate-400 mb-1">{label}</span>
      {children}
      {hint && <span className="block text-[10px] text-slate-500 mt-0.5">{hint}</span>}
    </label>
  );
}

// ------------------------------------------------------------------ Users
function UserEditor({ meta, user, onClose, onSaved }) {
  const toast = useToast();
  const isNew = !user;
  const [f, setF] = useState(() => ({
    email: user?.email || '', name: user?.name || '', role: user?.role || 'viewer', active: user?.active ?? true, password: '',
    sites: (user?.scope?.sites || []).join(', '), hpls: (user?.scope?.hpls || []).join(', '),
    grant: user?.grant || [], deny: user?.deny || [],
  }));
  const [busy, setBusy] = useState(false);
  const set = (p) => setF((c) => ({ ...c, ...p }));
  const role = meta.roles.find((r) => r.id === f.role);
  const mode = (k) => (f.grant.includes(k) ? 'allow' : f.deny.includes(k) ? 'deny' : 'inherit');
  const setMode = (k, m) => set({
    grant: [...f.grant.filter((x) => x !== k), ...(m === 'allow' ? [k] : [])],
    deny: [...f.deny.filter((x) => x !== k), ...(m === 'deny' ? [k] : [])],
  });
  const groups = useMemo(() => {
    const g = {}; meta.features.forEach((x) => { (g[x.group] ||= []).push(x); }); return g;
  }, [meta]);

  const save = async () => {
    setBusy(true);
    const body = { role: f.role, name: f.name, scope: { sites: csv(f.sites), hpls: csv(f.hpls) }, grant: f.grant, deny: f.deny };
    try {
      if (isNew) await api.post('/admin/users', { ...body, email: f.email, password: f.password });
      else await api.patch(`/admin/users/${user.id}`, { ...body, active: f.active, ...(f.password ? { password: f.password } : {}) });
      toast(isNew ? `User ${f.email} created.` : 'User updated.', 'success');
      onSaved();
    } catch (e) { toast(e.message, 'error'); } finally { setBusy(false); }
  };

  return (
    <div className="glass-card p-4 space-y-3 border-l-4 border-l-sky-500">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-bold text-white">{isNew ? 'New user' : `Edit ${user.email}`}</h3>
        <button onClick={onClose} className="text-slate-400 hover:text-white"><i className="ph ph-x"></i></button>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
        <Field label="Email"><input className={`${inp} w-full`} value={f.email} disabled={!isNew} onChange={(e) => set({ email: e.target.value })} /></Field>
        <Field label="Name"><input className={`${inp} w-full`} value={f.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label="Role">
          <select className={`${inp} w-full`} value={f.role} onChange={(e) => set({ role: e.target.value })}>
            {meta.roles.map((r) => <option key={r.id} value={r.id}>{r.label || r.id}</option>)}
          </select>
        </Field>
        <Field label={isNew ? 'Password (min 8)' : 'Reset password (optional)'}>
          <input type="password" autoComplete="new-password" className={`${inp} w-full`} value={f.password} onChange={(e) => set({ password: e.target.value })} />
        </Field>
        <Field label="Data scope: sites" hint="Comma separated. Empty = all sites.">
          <input className={`${inp} w-full`} value={f.sites} onChange={(e) => set({ sites: e.target.value })} placeholder={meta.sites.join(', ')} />
        </Field>
        <Field label="Data scope: HPLs" hint="Comma separated. Empty = all HPLs.">
          <input className={`${inp} w-full`} value={f.hpls} onChange={(e) => set({ hpls: e.target.value })} placeholder={meta.hpls.slice(0, 4).join(', ')} />
        </Field>
        {!isNew && (
          <Field label="Status">
            <label className="flex items-center gap-2 text-xs text-slate-200 mt-1.5"><input type="checkbox" className="accent-emerald-500" checked={f.active} onChange={(e) => set({ active: e.target.checked })} /> Account active</label>
          </Field>
        )}
      </div>
      <div>
        <div className="text-[11px] font-semibold text-slate-400 mb-1">Feature permissions &mdash; role <span className="text-sky-300">{role?.label || f.role}</span> plus per-user overrides</div>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-x-6 gap-y-2">
          {Object.entries(groups).map(([g, items]) => (
            <div key={g}>
              <div className="text-[10px] uppercase tracking-wide text-slate-500 mb-1">{g}</div>
              {items.map((x) => {
                const inherited = !!role?.permissions.includes(x.key);
                const m = mode(x.key);
                const eff = f.role === 'admin' ? true : m === 'allow' ? true : m === 'deny' ? false : inherited;
                return (
                  <div key={x.key} className="flex items-center justify-between gap-2 py-0.5">
                    <span className={`text-xs ${eff ? 'text-slate-200' : 'text-slate-500'}`}>
                      <i className={`ph-bold ${eff ? 'ph-check text-emerald-400' : 'ph-x text-slate-600'} mr-1`}></i>{x.label}
                    </span>
                    <select disabled={f.role === 'admin'} data-perm={x.key} value={m} onChange={(e) => setMode(x.key, e.target.value)} className={`${inp} py-0.5`}>
                      <option value="inherit">Inherit ({inherited ? 'on' : 'off'})</option>
                      <option value="allow">Allow</option>
                      <option value="deny">Deny</option>
                    </select>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
        {f.role === 'admin' && <p className="text-[10px] text-slate-500 mt-1">Administrators always hold every permission.</p>}
      </div>
      <div className="flex gap-2">
        <button disabled={busy} onClick={save} className={`${btn} bg-sky-600 hover:bg-sky-500`}>{busy ? 'Saving…' : isNew ? 'Create user' : 'Save changes'}</button>
        <button onClick={onClose} className={`${btn} bg-slate-800 hover:bg-slate-700 text-slate-300`}>Cancel</button>
      </div>
    </div>
  );
}

function UsersPanel({ meta }) {
  const { user: me } = useAuth();
  const toast = useToast();
  const [rows, setRows] = useState(null);
  const [edit, setEdit] = useState(undefined); // undefined = closed, null = new, object = editing
  const load = useCallback(async () => { try { setRows(await api.get('/admin/users')); } catch (e) { toast(e.message, 'error'); } }, [toast]);
  useEffect(() => { load(); }, [load]);
  const label = (id) => meta.roles.find((r) => r.id === id)?.label || id;
  const fmt = (t) => (t ? new Date(t).toLocaleString() : '\u2014');
  const toggle = async (u) => {
    try { await api.patch(`/admin/users/${u.id}`, { active: !u.active }); load(); } catch (e) { toast(e.message, 'error'); }
  };
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-xs text-slate-400">Role sets the base feature access; per-user allow/deny overrides and a site/HPL data scope narrow or extend it.</p>
        <button onClick={() => setEdit(null)} className={`${btn} bg-emerald-600 hover:bg-emerald-500`}><i className="ph-bold ph-user-plus"></i> New user</button>
      </div>
      {edit !== undefined && <UserEditor key={edit?.id || 'new'} meta={meta} user={edit} onClose={() => setEdit(undefined)} onSaved={() => { setEdit(undefined); load(); }} />}
      <div className="glass-card overflow-x-auto">
        <table className="w-full text-xs">
          <thead><tr className="text-left text-slate-400 border-b border-slate-800">
            {['User', 'Role', 'Data scope', 'Overrides', 'Status', 'Last login', ''].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}
          </tr></thead>
          <tbody>
            {(rows || []).map((u) => (
              <tr key={u.id} className="border-b border-slate-800/60 hover:bg-slate-800/30" data-user={u.email}>
                <td className="px-3 py-2"><div className="text-slate-100 font-medium">{u.name || u.email}</div><div className="text-slate-500">{u.email}{u.provider && u.provider !== 'local' ? ` \u2022 ${u.provider.toUpperCase()}` : ''}</div></td>
                <td className="px-3 py-2"><span className="px-1.5 py-0.5 rounded bg-slate-800 text-sky-300 text-[10px] uppercase">{label(u.role)}</span></td>
                <td className="px-3 py-2 text-slate-300">
                  {(u.scope?.sites?.length || u.scope?.hpls?.length)
                    ? <>{u.scope.sites?.length ? `Sites ${u.scope.sites.join(', ')}` : 'All sites'}<br />{u.scope.hpls?.length ? `HPL ${u.scope.hpls.join(', ')}` : 'All HPLs'}</>
                    : <span className="text-slate-500">Everything</span>}
                </td>
                <td className="px-3 py-2 text-slate-400">{u.grant?.length ? <span className="text-emerald-300">+{u.grant.length} </span> : null}{u.deny?.length ? <span className="text-rose-300">&minus;{u.deny.length}</span> : null}{!u.grant?.length && !u.deny?.length && '\u2014'}</td>
                <td className="px-3 py-2">{u.active ? <span className="text-emerald-400">Active</span> : <span className="text-rose-400">Disabled</span>}</td>
                <td className="px-3 py-2 text-slate-400">{fmt(u.lastLogin)}</td>
                <td className="px-3 py-2 text-right whitespace-nowrap">
                  <button onClick={() => setEdit(u)} className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 mr-1">Edit</button>
                  <button disabled={u.id === me.id} onClick={() => toggle(u)} className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 disabled:opacity-40">{u.active ? 'Disable' : 'Enable'}</button>
                </td>
              </tr>
            ))}
            {rows && !rows.length && <tr><td colSpan="7" className="px-3 py-4 text-slate-500">No users.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Roles
function RolesPanel({ meta, reload }) {
  const toast = useToast();
  const [draft, setDraft] = useState(() => Object.fromEntries(meta.roles.map((r) => [r.id, [...r.permissions]])));
  const [newName, setNewName] = useState('');
  const [newLabel, setNewLabel] = useState('');
  useEffect(() => { setDraft(Object.fromEntries(meta.roles.map((r) => [r.id, [...r.permissions]]))); }, [meta]);
  const dirty = (r) => JSON.stringify([...draft[r.id] || []].sort()) !== JSON.stringify([...r.permissions].sort());
  const flip = (id, k) => setDraft((d) => ({ ...d, [id]: d[id].includes(k) ? d[id].filter((x) => x !== k) : [...d[id], k] }));
  const save = async (r) => {
    try { await api.put(`/admin/roles/${r.id}`, { label: r.label, permissions: draft[r.id] }); toast(`Role "${r.label || r.id}" saved.`, 'success'); reload(); } catch (e) { toast(e.message, 'error'); }
  };
  const del = async (r) => {
    if (!window.confirm(`Delete role "${r.label || r.id}"?`)) return;
    try { await api.del(`/admin/roles/${r.id}`); toast('Role deleted.', 'success'); reload(); } catch (e) { toast(e.message, 'error'); }
  };
  const create = async () => {
    const id = newName.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-');
    if (!id) return;
    try { await api.put(`/admin/roles/${id}`, { label: newLabel.trim() || id, permissions: ['mrp:view'] }); setNewName(''); setNewLabel(''); toast('Role created. Tick its permissions and save.', 'success'); reload(); } catch (e) { toast(e.message, 'error'); }
  };
  const groups = {}; meta.features.forEach((x) => { (groups[x.group] ||= []).push(x); });
  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-400">Each column is a role; tick the features it grants. Administrator is locked to every feature so the console can never be locked out. Built-in roles can be edited but not deleted.</p>
      <div className="glass-card overflow-x-auto">
        <table className="w-full text-xs">
          <thead><tr className="border-b border-slate-800 text-left">
            <th className="px-3 py-2 text-slate-400 font-semibold">Feature</th>
            {meta.roles.map((r) => (
              <th key={r.id} className="px-3 py-2 text-center text-sky-300 font-semibold">{r.label || r.id}{r.builtin ? '' : <span className="block text-[9px] text-slate-500 font-normal">custom</span>}</th>
            ))}
          </tr></thead>
          <tbody>
            {Object.entries(groups).map(([g, items]) => (
              <React.Fragment key={g}>
                <tr><td colSpan={meta.roles.length + 1} className="px-3 pt-3 pb-1 text-[10px] uppercase tracking-wide text-slate-500">{g}</td></tr>
                {items.map((x) => (
                  <tr key={x.key} className="border-b border-slate-800/40">
                    <td className="px-3 py-1.5 text-slate-300">{x.label}</td>
                    {meta.roles.map((r) => (
                      <td key={r.id} className="px-3 py-1.5 text-center">
                        <input type="checkbox" data-role={r.id} data-perm={x.key} disabled={r.locked} className="accent-sky-500 cursor-pointer disabled:cursor-not-allowed"
                          checked={r.locked ? true : (draft[r.id] || []).includes(x.key)} onChange={() => flip(r.id, x.key)} />
                      </td>
                    ))}
                  </tr>
                ))}
              </React.Fragment>
            ))}
            <tr>
              <td className="px-3 py-2"></td>
              {meta.roles.map((r) => (
                <td key={r.id} className="px-3 py-2 text-center whitespace-nowrap">
                  {!r.locked && <button disabled={!dirty(r)} data-save-role={r.id} onClick={() => save(r)} className="px-2 py-1 rounded bg-sky-600 hover:bg-sky-500 text-white disabled:opacity-30">Save</button>}
                  {!r.builtin && <button onClick={() => del(r)} className="ml-1 px-2 py-1 rounded bg-rose-900/60 hover:bg-rose-800 text-rose-200">Delete</button>}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <div className="glass-card p-4 flex flex-wrap items-end gap-3">
        <Field label="New role id"><input className={inp} value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="buyer" /></Field>
        <Field label="Display name"><input className={inp} value={newLabel} onChange={(e) => setNewLabel(e.target.value)} placeholder="Buyer" /></Field>
        <button onClick={create} className={`${btn} bg-emerald-600 hover:bg-emerald-500`}>Create role</button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Rules & thresholds
const SECTIONS = [
  { sec: 'mrp', title: 'MRP netting rules', icon: 'ph-tree-structure', fields: [
    ['safety_buffer_pct', 'Safety buffer %', 'Net requirement is inflated by this % before comparing with supply.'],
    ['shortage_tolerance_pct', 'Shortage tolerance %', 'Shortages up to this % of the net requirement count as covered.'],
    ['shortage_min_qty', 'Minimum shortage qty', 'Shortages at or below this quantity count as covered.'],
    ['critical_shortage_pct', 'CRITICAL when shortage \u2265 %', 'Share of the requirement that is missing.'] ] },
  { sec: 'shipments', title: 'Shipment rules', icon: 'ph-truck', fields: [
    ['arriving_soon_days', 'Arriving-soon window (days)', 'Drives the "Arriving" KPI.'],
    ['late_grace_days', 'Late grace (days)', 'A shipment is overdue only after ETA + this many days.'],
    ['medium_risk_days', 'Medium-risk window (days)', 'Shipment carrying shortage parts turns medium risk inside this window.'] ] },
  { sec: 'ingest', title: 'Data-feed guards', icon: 'ph-upload-simple', fields: [
    ['max_row_drop_pct', 'Block upload if rows drop by %', '0 turns the guard off; an admin override is offered on upload.'],
    ['max_upload_mb', 'Max upload size (MB)', ''],
    ['stale_after_days', 'Flag data stale after (days)', 'Shows a banner and feeds the stale-data alert metric.'] ] },
];

function RulesPanel({ meta, onSaved }) {
  const toast = useToast();
  const [cfg, setCfg] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get('/admin/settings').then(setCfg).catch((e) => toast(e.message, 'error')); }, [toast]);
  if (!cfg) return <div className="text-xs text-slate-400">Loading…</div>;
  const setVal = (sec, k, v) => setCfg((c) => ({ ...c, [sec]: { ...c[sec], [k]: v } }));
  const setRule = (i, p) => setCfg((c) => ({ ...c, alert_rules: c.alert_rules.map((r, j) => (j === i ? { ...r, ...p } : r)) }));
  const addRule = () => setCfg((c) => ({ ...c, alert_rules: [...c.alert_rules, { metric: meta.metrics[0].key, op: '>', value: 0, severity: 'warning', enabled: true, name: '' }] }));
  const save = async () => {
    setBusy(true);
    const body = { alert_rules: cfg.alert_rules };
    SECTIONS.forEach(({ sec, fields }) => { body[sec] = Object.fromEntries(fields.map(([k]) => [k, Number(cfg[sec][k])])); });
    try { setCfg(await api.put('/admin/settings', body)); toast('Rules & thresholds saved. All users recalculate with the new rules.', 'success'); onSaved && onSaved(); } catch (e) { toast(e.message, 'error'); } finally { setBusy(false); }
  };
  const lim = (sec, k) => meta.limits?.[sec]?.[k] || [0, 1e9];
  return (
    <div className="space-y-4">
      <p className="text-xs text-slate-400">Defaults (0 buffer, 0 tolerance) reproduce the original netting exactly. Changes apply to every user immediately and are recorded in the audit log.</p>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {SECTIONS.map((s) => (
          <div key={s.sec} className="glass-card p-4 space-y-3">
            <h3 className="text-sm font-bold text-white flex items-center gap-2"><i className={`ph-bold ${s.icon} text-sky-400`}></i>{s.title}</h3>
            {s.fields.map(([k, label, hint]) => (
              <Field key={k} label={label} hint={hint}>
                <input type="number" step="any" data-setting={`${s.sec}.${k}`} min={lim(s.sec, k)[0]} max={lim(s.sec, k)[1]} className={`${inp} w-full`} value={cfg[s.sec][k]} onChange={(e) => setVal(s.sec, k, e.target.value)} />
              </Field>
            ))}
          </div>
        ))}
      </div>
      <div className="glass-card p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-white flex items-center gap-2"><i className="ph-bold ph-bell-ringing text-amber-400"></i>Alert rules</h3>
          <button onClick={addRule} className={`${btn} bg-slate-700 hover:bg-slate-600`}><i className="ph-bold ph-plus"></i> Add rule</button>
        </div>
        {!cfg.alert_rules.length && <p className="text-xs text-slate-500">No alert rules. Add one, e.g. &ldquo;Components in shortage &gt; 100&rdquo; to light up the bell for every user.</p>}
        {cfg.alert_rules.map((r, i) => (
          <div key={r.id || i} data-rule={i} className="grid grid-cols-2 md:grid-cols-12 gap-2 items-end">
            <div className="md:col-span-3"><Field label="Name"><input className={`${inp} w-full`} value={r.name} onChange={(e) => setRule(i, { name: e.target.value })} placeholder="optional" /></Field></div>
            <div className="md:col-span-3"><Field label="Metric"><select className={`${inp} w-full`} value={r.metric} onChange={(e) => setRule(i, { metric: e.target.value })}>{meta.metrics.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}</select></Field></div>
            <div className="md:col-span-1"><Field label="When"><select className={`${inp} w-full`} value={r.op} onChange={(e) => setRule(i, { op: e.target.value })}>{['>', '>=', '<', '<='].map((o) => <option key={o}>{o}</option>)}</select></Field></div>
            <div className="md:col-span-1"><Field label="Value"><input type="number" step="any" className={`${inp} w-full`} value={r.value} onChange={(e) => setRule(i, { value: e.target.value })} /></Field></div>
            <div className="md:col-span-2"><Field label="Severity"><select className={`${inp} w-full`} value={r.severity} onChange={(e) => setRule(i, { severity: e.target.value })}>{['info', 'warning', 'critical'].map((o) => <option key={o}>{o}</option>)}</select></Field></div>
            <div className="md:col-span-2 flex items-center gap-2 pb-1.5">
              <label className="flex items-center gap-1 text-xs text-slate-300"><input type="checkbox" className="accent-emerald-500" checked={r.enabled !== false} onChange={(e) => setRule(i, { enabled: e.target.checked })} /> On</label>
              <button onClick={() => setCfg((c) => ({ ...c, alert_rules: c.alert_rules.filter((_, j) => j !== i) }))} className="text-rose-400 hover:text-rose-300" title="Remove"><i className="ph ph-trash"></i></button>
            </div>
          </div>
        ))}
      </div>
      <button disabled={busy} onClick={save} data-save-settings className={`${btn} bg-sky-600 hover:bg-sky-500`}>{busy ? 'Saving…' : 'Save rules & thresholds'}</button>
    </div>
  );
}

// ------------------------------------------------------------------ Audit
function AuditPanel() {
  const toast = useToast();
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState('');
  const load = useCallback(() => api.get('/admin/audit?limit=300').then(setRows).catch((e) => toast(e.message, 'error')), [toast]);
  useEffect(() => { load(); }, [load]);
  const shown = (rows || []).filter((r) => !q || JSON.stringify(r).toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        <input className={`${inp} w-64`} placeholder="Filter by user, action, detail…" value={q} onChange={(e) => setQ(e.target.value)} />
        <button onClick={load} className={`${btn} bg-slate-700 hover:bg-slate-600`}><i className="ph ph-arrows-clockwise"></i> Refresh</button>
      </div>
      <div className="glass-card overflow-x-auto">
        <table className="w-full text-xs">
          <thead><tr className="text-left text-slate-400 border-b border-slate-800">{['When', 'User', 'Action', 'Detail'].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr></thead>
          <tbody>
            {shown.map((r, i) => (
              <tr key={i} className="border-b border-slate-800/50 align-top">
                <td className="px-3 py-1.5 text-slate-400 whitespace-nowrap">{new Date(r.ts).toLocaleString()}</td>
                <td className="px-3 py-1.5 text-slate-300">{r.user}</td>
                <td className="px-3 py-1.5 text-sky-300">{r.action}</td>
                <td className="px-3 py-1.5 text-slate-400 break-all font-mono text-[10px]">{JSON.stringify(r.detail)}</td>
              </tr>
            ))}
            {rows && !shown.length && <tr><td colSpan="4" className="px-3 py-4 text-slate-500">No entries.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ shell
export default function AdminTab({ onSettingsSaved }) {
  const { can } = useAuth();
  const toast = useToast();
  const subs = SUBS.filter((s) => can(s.perm));
  const [sub, setSub] = useState(subs[0]?.id);
  const [meta, setMeta] = useState(null);
  const reload = useCallback(() => api.get('/admin/meta').then(setMeta).catch((e) => toast(e.message, 'error')), [toast]);
  useEffect(() => { reload(); }, [reload]);
  if (!subs.length) return <div className="glass-card p-4 text-xs text-amber-300">Your account has no Admin Console permissions.</div>;
  return (
    <div className="space-y-4">
      <div className="glass-card p-4 border-l-4 border-l-violet-500">
        <h2 className="text-sm font-bold text-white flex items-center gap-2"><i className="ph-bold ph-gear-six text-violet-400"></i> Admin Console</h2>
        <p className="text-xs text-slate-400 mt-1">Manage who can see and do what, which sites/HPLs each user can see, and the rules and thresholds that drive shortages, shipment risk and alerts.</p>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {subs.map((s) => (
          <button key={s.id} data-sub={s.id} onClick={() => setSub(s.id)} className={`tab-btn ${sub === s.id ? 'active' : ''} px-3 py-1.5 rounded-lg border border-slate-800 text-xs font-semibold text-slate-300 flex items-center gap-1.5`}>
            <i className={`ph-bold ${s.icon}`}></i> {s.label}
          </button>
        ))}
      </div>
      {!meta ? <div className="text-xs text-slate-400">Loading…</div> : (
        <>
          {sub === 'users' && <UsersPanel meta={meta} />}
          {sub === 'roles' && <RolesPanel meta={meta} reload={reload} />}
          {sub === 'rules' && <RulesPanel meta={meta} onSaved={onSettingsSaved} />}
          {sub === 'audit' && <AuditPanel />}
        </>
      )}
    </div>
  );
}
