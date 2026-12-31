import { useEffect, useRef, useState } from 'react';
import { api } from './api.js';

/**
 * Server-side MRP analysis for the active filter set. Debounced, aborts stale requests,
 * and adopts the server's resolved HPL / group / FG (same fallbacks as the original UI)
 * without issuing a second round-trip.
 */
export default function useAnalysis(filters, enabled, onResolved, refreshKey) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const skipKey = useRef(null);
  const key = JSON.stringify(filters);

  useEffect(() => {
    if (!enabled) return undefined;
    if (skipKey.current === key) { skipKey.current = null; return undefined; }
    const ctrl = new AbortController();
    const t = setTimeout(async () => {
      setLoading(true); setError('');
      try {
        const d = await api.post('/mrp/analysis', filters, { signal: ctrl.signal });
        setData(d);
        const r = d.resolved;
        if (r.hpl !== filters.hpl || r.group !== filters.group || r.fg !== filters.fg) {
          skipKey.current = JSON.stringify({ ...filters, ...r });
          onResolved(r);
        }
      } catch (e) {
        if (e.name !== 'AbortError') setError(e.message);
      } finally { if (!ctrl.signal.aborted) setLoading(false); }
    }, 150);
    return () => { clearTimeout(t); ctrl.abort(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled, refreshKey]);

  return { data, loading, error };
}
