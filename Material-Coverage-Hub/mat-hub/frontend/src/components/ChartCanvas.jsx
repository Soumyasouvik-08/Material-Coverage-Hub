import React, { useEffect, useRef } from 'react';
import { Chart, registerables } from 'chart.js';

Chart.register(...registerables);

/** Thin wrapper: (re)builds a Chart.js chart whenever `config` changes. */
export default function ChartCanvas({ config, className = 'relative h-72 w-full' }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!ref.current) return undefined;
    const chart = new Chart(ref.current, config);
    return () => chart.destroy();
  }, [config]);
  return <div className={className}><canvas ref={ref} /></div>;
}
