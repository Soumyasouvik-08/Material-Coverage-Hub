import React, { useEffect, useRef } from 'react';
import L from 'leaflet';

const TILE = import.meta.env.VITE_MAP_TILE_URL || 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png';
const ATTR = import.meta.env.VITE_MAP_ATTRIBUTION || '&copy; OpenStreetMap contributors &copy; CARTO';

export const RISK_COLOR = { high: '#f43f5e', medium: '#f59e0b', low: '#10b981' };

export function positionOf(s) {
  const p = s.lastPosition;
  if (p && p.lat != null) return [p.lat, p.lng];
  if (s.status === 'delivered' && s.destination?.lat != null) return [s.destination.lat, s.destination.lng];
  if (s.origin?.lat != null) return [s.origin.lat, s.origin.lng];
  return null;
}

/** Live shipment map. Uses circle markers only (no bundled image assets). */
export default function ShipmentMap({ items, selectedId, onSelect, className = 'h-80 w-full rounded-lg overflow-hidden border border-slate-800' }) {
  const el = useRef(null);
  const state = useRef({ map: null, layer: null, route: null, fitted: false });

  useEffect(() => {
    const map = L.map(el.current, { worldCopyJump: true, zoomControl: true, attributionControl: true }).setView([20, 20], 2);
    L.tileLayer(TILE, { attribution: ATTR, subdomains: 'abcd', maxZoom: 18 }).addTo(map);
    state.current.map = map;
    state.current.layer = L.layerGroup().addTo(map);
    state.current.route = L.layerGroup().addTo(map);
    return () => { map.remove(); state.current = { map: null, layer: null, route: null, fitted: false }; };
  }, []);

  useEffect(() => {
    const { map, layer } = state.current;
    if (!map) return;
    layer.clearLayers();
    const pts = [];
    items.forEach((s) => {
      const pos = positionOf(s);
      if (!pos) return;
      pts.push(pos);
      const sel = s.id === selectedId;
      const m = L.circleMarker(pos, {
        radius: sel ? 9 : 6, color: sel ? '#f8fafc' : '#0f172a', weight: sel ? 2 : 1,
        fillColor: RISK_COLOR[s.risk] || '#38bdf8', fillOpacity: s.active ? 0.95 : 0.45,
      }).addTo(layer);
      m.bindTooltip(`${s.shipmentNo} \u2022 ${s.status.replace(/_/g, ' ')}`, { direction: 'top' });
      m.on('click', () => onSelect && onSelect(s.id));
    });
    if (!state.current.fitted && pts.length) {
      map.fitBounds(L.latLngBounds(pts).pad(0.3), { maxZoom: 5 });
      state.current.fitted = true;
    }
  }, [items, selectedId, onSelect]);

  useEffect(() => {
    const { map, route } = state.current;
    if (!map) return;
    route.clearLayers();
    const s = items.find((x) => x.id === selectedId);
    if (!s) return;
    const o = s.origin?.lat != null ? [s.origin.lat, s.origin.lng] : null;
    const d = s.destination?.lat != null ? [s.destination.lat, s.destination.lng] : null;
    const cur = s.lastPosition?.lat != null ? [s.lastPosition.lat, s.lastPosition.lng] : null;
    const path = [o, cur, d].filter(Boolean);
    if (path.length > 1) L.polyline(path, { color: '#38bdf8', weight: 2, dashArray: '6 6', opacity: 0.9 }).addTo(route);
    if (o) L.circleMarker(o, { radius: 4, color: '#38bdf8', fillColor: '#0f172a', fillOpacity: 1, weight: 2 }).bindTooltip(`Origin: ${s.origin.name || ''}`).addTo(route);
    if (d) L.circleMarker(d, { radius: 4, color: '#a78bfa', fillColor: '#0f172a', fillOpacity: 1, weight: 2 }).bindTooltip(`Destination: ${s.destination.name || ''}`).addTo(route);
    if (path.length) map.fitBounds(L.latLngBounds(path).pad(0.4), { maxZoom: 6, animate: true });
  }, [items, selectedId]);

  return <div ref={el} className={className} />;
}
