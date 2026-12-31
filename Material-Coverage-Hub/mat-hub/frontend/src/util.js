export const EPS = 1e-6;

export function fmtNum(v, dec = 0) {
  if (v === null || v === undefined || isNaN(v)) return '0';
  if (Math.abs(v) < 1e-9) return '0';
  if (dec === 'auto') {
    if (Math.abs(v) < 1) return v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 });
    if (Math.abs(v) < 100) return v.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 2 });
    return Math.round(v).toLocaleString('en-US');
  }
  return v.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

export function fmtUSD(v) {
  if (!v || isNaN(v)) return '$0';
  if (Math.abs(v) >= 1e6) return '$' + (v / 1e6).toFixed(2) + 'M';
  if (Math.abs(v) >= 1e3) return '$' + (v / 1e3).toFixed(1) + 'K';
  return '$' + Math.round(v).toLocaleString('en-US');
}

export const INTER = ['Stamping', 'Moulding', 'Plating'];

// Same quick-filter rules as the server (used for instant client-side filtering).
export function filterExplorerRows(rows, bomFilter, q) {
  const needle = (q || '').trim().toUpperCase();
  return rows.filter((r) => {
    if (bomFilter === 'SHORT' && r.status !== 'SHORTAGE') return false;
    if (bomFilter === 'RM' && !r.isRM) return false;
    if (bomFilter === 'INTER' && !INTER.includes(r.proc)) return false;
    if (bomFilter === 'NETTED' && r.savedByParent <= EPS) return false;
    if (bomFilter === 'P' && r.pm !== 'P') return false;
    if (needle) {
      const hay = `${r.code} ${r.desc} ${r.proc} ${r.sup} ${r.parents.join(' ')}`.toUpperCase();
      if (!hay.includes(needle)) return false;
    }
    return true;
  });
}

export function filterRadarRows(rows, q, cat, st) {
  const needle = (q || '').trim().toUpperCase();
  return rows.filter((r) => {
    if (cat === 'RM' && !r.isRM) return false;
    if (cat === 'INTER' && !INTER.includes(r.proc)) return false;
    if (cat === 'P' && r.pm !== 'P') return false;
    if (cat === 'L' && r.pm === 'P') return false;
    if (st === 'SHORT' && r.status !== 'SHORTAGE') return false;
    if (st === 'SAVED' && r.savedByParent <= EPS) return false;
    if (st === 'PO_COV' && r.status !== 'PO_COVERED') return false;
    if (needle) {
      const hay = `${r.code} ${r.desc} ${r.sup} ${r.proc}`.toUpperCase();
      if (!hay.includes(needle)) return false;
    }
    return true;
  });
}
