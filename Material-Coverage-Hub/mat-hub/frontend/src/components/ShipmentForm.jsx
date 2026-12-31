import React, { useState } from 'react';
import { api } from '../api.js';
import { useToast } from '../context.jsx';

export const STATUSES = ['planned', 'in_transit', 'at_port', 'customs', 'out_for_delivery', 'delivered', 'delayed', 'exception', 'cancelled'];
export const MODES = ['sea', 'air', 'road', 'rail', 'courier'];

const num = (v) => (v === '' || v == null ? null : Number(v));
const field = 'w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none';
const lab = 'block text-[11px] font-semibold text-slate-400 mb-1';

export default function ShipmentForm({ initial, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = useState(initial || {
    shipmentNo: '', reference: '', direction: 'inbound', mode: 'sea', carrier: '', trackingNo: '', status: 'planned',
    oName: '', oCountry: '', oLat: '', oLng: '', dName: '', dCountry: '', dLat: '', dLng: '',
    etd: '', eta: '', needBy: '', lines: '',
  });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault(); setBusy(true);
    try {
      const lines = f.lines.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
        const [item, qty, uom] = l.split(/[,;\t]/).map((x) => x.trim());
        return { item, qty: Number(qty) || 0, uom: uom || 'EA' };
      });
      await api.post('/shipments', {
        shipmentNo: f.shipmentNo, reference: f.reference, direction: f.direction, mode: f.mode, carrier: f.carrier,
        trackingNo: f.trackingNo, status: f.status, etd: f.etd || null, eta: f.eta || null, needBy: f.needBy || null,
        origin: { name: f.oName, country: f.oCountry, lat: num(f.oLat), lng: num(f.oLng) },
        destination: { name: f.dName, country: f.dCountry, lat: num(f.dLat), lng: num(f.dLng) }, lines,
      });
      toast(`Shipment ${f.shipmentNo.toUpperCase()} saved.`, 'success');
      onSaved(f.shipmentNo.toUpperCase());
    } catch (err) { toast(err.message, 'error'); } finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-40 bg-black/60 flex items-start justify-center overflow-auto p-4">
      <form onSubmit={submit} className="glass-card w-full max-w-3xl p-5 space-y-4 mt-8">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-white flex items-center gap-2"><i className="ph-bold ph-truck text-sky-400"></i> {initial ? 'Edit Shipment' : 'New Shipment'}</h3>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-white"><i className="ph ph-x"></i></button>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div><label className={lab}>Shipment No *</label><input required className={field} value={f.shipmentNo} onChange={set('shipmentNo')} disabled={!!initial} /></div>
          <div><label className={lab}>Reference (PO / SO)</label><input className={field} value={f.reference} onChange={set('reference')} /></div>
          <div><label className={lab}>Direction</label><select className={field} value={f.direction} onChange={set('direction')}><option>inbound</option><option>outbound</option></select></div>
          <div><label className={lab}>Mode</label><select className={field} value={f.mode} onChange={set('mode')}>{MODES.map((m) => <option key={m}>{m}</option>)}</select></div>
          <div><label className={lab}>Carrier</label><input className={field} value={f.carrier} onChange={set('carrier')} /></div>
          <div><label className={lab}>Tracking / Container</label><input className={field} value={f.trackingNo} onChange={set('trackingNo')} /></div>
          <div><label className={lab}>Status</label><select className={field} value={f.status} onChange={set('status')}>{STATUSES.map((s) => <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>)}</select></div>
          <div></div>
          <div><label className={lab}>ETD</label><input type="date" className={field} value={f.etd || ''} onChange={set('etd')} /></div>
          <div><label className={lab}>ETA</label><input type="date" className={field} value={f.eta || ''} onChange={set('eta')} /></div>
          <div><label className={lab}>Need-by date</label><input type="date" className={field} value={f.needBy || ''} onChange={set('needBy')} /></div>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="col-span-2"><label className={lab}>Origin</label><input className={field} value={f.oName} onChange={set('oName')} placeholder="City / port / plant" /></div>
          <div><label className={lab}>Lat</label><input type="number" step="any" className={field} value={f.oLat ?? ''} onChange={set('oLat')} /></div>
          <div><label className={lab}>Lng</label><input type="number" step="any" className={field} value={f.oLng ?? ''} onChange={set('oLng')} /></div>
          <div className="col-span-2"><label className={lab}>Destination</label><input className={field} value={f.dName} onChange={set('dName')} placeholder="City / port / plant" /></div>
          <div><label className={lab}>Lat</label><input type="number" step="any" className={field} value={f.dLat ?? ''} onChange={set('dLat')} /></div>
          <div><label className={lab}>Lng</label><input type="number" step="any" className={field} value={f.dLng ?? ''} onChange={set('dLng')} /></div>
        </div>
        <div>
          <label className={lab}>Items (one per line: ITEM, QTY, UOM)</label>
          <textarea rows={4} className={field} value={f.lines} onChange={set('lines')} placeholder={'10026903-02-001A, 5000, EA'} />
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300">Cancel</button>
          <button disabled={busy} className="px-3.5 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-60 text-white text-xs font-semibold">{busy ? 'Saving…' : 'Save shipment'}</button>
        </div>
      </form>
    </div>
  );
}

export function shipmentToForm(s) {
  return {
    shipmentNo: s.shipmentNo, reference: s.reference || '', direction: s.direction, mode: s.mode, carrier: s.carrier || '',
    trackingNo: s.trackingNo || '', status: s.status, oName: s.origin?.name || '', oCountry: s.origin?.country || '',
    oLat: s.origin?.lat ?? '', oLng: s.origin?.lng ?? '', dName: s.destination?.name || '', dCountry: s.destination?.country || '',
    dLat: s.destination?.lat ?? '', dLng: s.destination?.lng ?? '', etd: (s.etd || '').slice(0, 10), eta: (s.eta || '').slice(0, 10),
    needBy: (s.needBy || '').slice(0, 10), lines: (s.lines || []).map((l) => `${l.item}, ${l.qty}, ${l.uom}`).join('\n'),
  };
}
