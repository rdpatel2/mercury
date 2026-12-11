import {useEffect, useRef, useState} from 'react';
import Plotly from 'plotly.js-dist-min';

type ChartLayout = Record<string, unknown> & {xaxis?: Record<string, unknown>};

export function ResearchChart({traces, layout, label}: {traces: object[]; layout: ChartLayout; label: string}) {
  const target = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const element = target.current;
    if (!element) return;
    let active = true;
    setFailed(false);
    const render = async () => {
      try {
        const options = structuredClone(layout);
        if (options.xaxis?.type === 'date') options.xaxis.autorange = 'reversed';
        await Plotly.react(element, structuredClone(traces), {
          margin: {l: 66, r: 18, t: 16, b: 48}, legend: {orientation: 'h'},
          ...options,
        }, {responsive: true});
      } catch {
        if (active) setFailed(true);
      }
    };
    void render();
    return () => { active = false; Plotly.purge(element); };
  }, [traces, layout]);
  return <>
    <div ref={target} className="return-paths" aria-label={label}/>
    {failed && <p role="status">Could not draw the chart. Results are still available in the table.</p>}
  </>;
}
