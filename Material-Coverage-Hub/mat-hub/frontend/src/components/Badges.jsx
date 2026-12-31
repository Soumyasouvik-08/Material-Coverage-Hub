import React from 'react';

export function PlineBadge({ pm }) {
  if (pm === 'P') return <span className="px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-300 border border-sky-500/30 text-[10px] font-bold">P</span>;
  if (pm === 'L') return <span className="px-1.5 py-0.5 rounded bg-violet-500/20 text-violet-300 border border-violet-500/30 text-[10px] font-bold">L</span>;
  return <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30 text-[10px] font-bold">{pm}</span>;
}

export function ProcBadge({ proc, isRM }) {
  if (isRM) return <span className="px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 text-[10px] font-semibold">{proc}</span>;
  if (['Stamping', 'Moulding', 'Plating'].includes(proc)) {
    return <span className="px-2 py-0.5 rounded-full bg-violet-500/20 text-violet-200 border border-violet-500/35 text-[10px] font-semibold">{proc}</span>;
  }
  return <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 text-[10px]">{proc}</span>;
}

export function StatusBadge({ status, severity }) {
  if (status === 'SHORTAGE' && severity === 'CRITICAL') return <span className="px-2 py-0.5 rounded-full bg-rose-600/30 text-rose-200 border border-rose-400/70 text-[10px] font-bold">CRITICAL SHORTAGE</span>;
  if (status === 'SHORTAGE') return <span className="px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/40 text-[10px] font-bold">SHORTAGE</span>;
  if (status === 'PARENT_NETTED') return <span className="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 text-[10px] font-bold">Covered by Parent Stock</span>;
  if (status === 'PO_COVERED') return <span className="px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-300 border border-sky-500/40 text-[10px] font-bold">PO Covered</span>;
  return <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 text-[10px] font-semibold">Stock Covered</span>;
}
