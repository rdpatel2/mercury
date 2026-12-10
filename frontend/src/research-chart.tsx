import {useEffect, useRef, useState} from 'react';
import Plotly from 'plotly.js-dist-min';

export function ResearchChart({traces, layout, label}: {traces: object[]; layout: object; label: string}) {
  const target = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const element = target.current;
    if (!element) return;
    let active = true;
    setFailed(false);
    const render = async () => {
      try {
        await Plotly.react(element, structuredClone(traces), {
          margin: {l: 66, r: 18, t: 16, b: 48}, legend: {orientation: 'h'},
          ...structuredClone(layout),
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
