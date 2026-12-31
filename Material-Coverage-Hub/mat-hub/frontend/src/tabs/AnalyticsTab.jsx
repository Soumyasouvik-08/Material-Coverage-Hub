import React, { useMemo } from 'react';
import ChartCanvas from '../components/ChartCanvas.jsx';

const legend = { labels: { color: '#cbd5e1', font: { size: 11 } } };
const grid = { color: 'rgba(51,65,85,0.3)' };

const Card = ({ title, children }) => (
  <div className="glass-card p-4">
    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-3">{title}</h3>
    {children}
  </div>
);

export default function AnalyticsTab({ data }) {
  const a = data.analytics;
  const monthly = useMemo(() => ({
    type: 'bar',
    data: { labels: data.buckets.map((b) => b.label), datasets: [{ label: 'Validated Open Demand (Qty)', data: a.bOpen, backgroundColor: 'rgba(56, 189, 248, 0.72)', borderColor: '#38bdf8', borderWidth: 1, borderRadius: 6 }] },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend }, scales: { x: { ticks: { color: '#94a3b8' }, grid }, y: { ticks: { color: '#94a3b8' }, grid } } },
  }), [data]);
  const hpl = useMemo(() => ({
    type: 'bar',
    data: { labels: a.topHpl.map((x) => `HPL ${x.hpl}`), datasets: [{ label: 'Open Value (USD Eq.)', data: a.topHpl.map((x) => x.value), backgroundColor: 'rgba(16, 185, 129, 0.72)', borderColor: '#10b981', borderWidth: 1, borderRadius: 5 }] },
    options: { indexAxis: 'y', responsive: true, maintainAspectRatio: false, plugins: { legend }, scales: { x: { ticks: { color: '#94a3b8' }, grid }, y: { ticks: { color: '#cbd5e1' }, grid: { display: false } } } },
  }), [data]);
  const netting = useMemo(() => ({
    type: 'bar',
    data: {
      labels: a.topRm.map((r) => r.code),
      datasets: [
        { label: 'Unnetted Gross Req', data: a.topRm.map((r) => r.unnet), backgroundColor: 'rgba(148, 163, 184, 0.5)', borderRadius: 4 },
        { label: 'Netted Req (After Interm. Stock)', data: a.topRm.map((r) => r.net), backgroundColor: 'rgba(245, 158, 11, 0.85)', borderRadius: 4 },
      ],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend }, scales: { x: { ticks: { color: '#94a3b8', maxRotation: 35 }, grid: { display: false } }, y: { ticks: { color: '#94a3b8' }, grid } } },
  }), [data]);
  const health = useMemo(() => ({
    type: 'doughnut',
    data: {
      labels: ['Stock Covered', 'Covered by Parent Stock (Netted)', 'PO Covered (P)', 'Shortage'],
      datasets: [{ data: [a.health.COVERED, a.health.PARENT_NETTED, a.health.PO_COVERED, a.health.SHORTAGE], backgroundColor: ['#10b981', '#06b6d4', '#38bdf8', '#f43f5e'], borderColor: '#0f172a', borderWidth: 2 }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'right', labels: { color: '#cbd5e1', font: { size: 11 }, padding: 14 } } } },
  }), [data]);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card title="Rolling Month-Wise Scoped Demand (Qty)"><ChartCanvas config={monthly} /></Card>
        <Card title="Top HPLs by Open Value (USD Eq.)"><ChartCanvas config={hpl} /></Card>
        <Card title="Multi-Level Netting Impact: Top 10 Raw Materials (Unnetted vs Netted Req)"><ChartCanvas config={netting} /></Card>
        <Card title="Scoped Component Supply Health Breakdown"><ChartCanvas config={health} /></Card>
      </div>
    </div>
  );
}
