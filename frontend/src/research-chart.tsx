import {useEffect, useRef, useState} from 'react';
import Plotly from 'plotly.js-dist-min';

type ChartLayout = Record<string, unknown> & {xaxis?: Record<string, unknown>};
type EventName = 'plotly_click' | 'plotly_hover';
type StockEvent = {points: {customdata?: unknown}[]};
type ChartElement = HTMLDivElement & {
  on?: (event: EventName, listener: (event: StockEvent) => void) => void;
  removeListener?: (event: EventName, listener: (event: StockEvent) => void) => void;
};

export function ResearchChart({traces, layout, label, onPointClick, onPointHover}: {
  traces: object[]; layout: ChartLayout; label: string; onPointClick?: (value: string) => void; onPointHover?: (value: string) => void;
}) {
  const target = useRef<ChartElement>(null);
  const callbacks = useRef({onPointClick, onPointHover});
  const [failed, setFailed] = useState(false);
  useEffect(() => {callbacks.current = {onPointClick, onPointHover};}, [onPointClick, onPointHover]);
  useEffect(() => {
    const element = target.current;
    return () => {if (element) Plotly.purge(element);};
  }, []);
  useEffect(() => {
    const element = target.current;
    if (!element) return;
    let active = true;
    setFailed(false);
    const handleClick = (event: StockEvent) => {
      const value = event.points[0]?.customdata;
      if (typeof value === 'string') callbacks.current.onPointClick?.(value);
    };
    const handleHover = (event: StockEvent) => {
      const value = event.points[0]?.customdata;
      if (typeof value === 'string') callbacks.current.onPointHover?.(value);
    };
    const render = async () => {
      try {
        const options = structuredClone(layout);
        if (options.xaxis?.type === 'date') options.xaxis.autorange = 'reversed';
        await Plotly.react(element, structuredClone(traces), {
          margin: {l: 66, r: 18, t: 16, b: 48}, legend: {orientation: 'h'},
          ...options,
        }, {responsive: true});
        if (active) {
          element.on?.('plotly_click', handleClick);
          element.on?.('plotly_hover', handleHover);
        }
      } catch {
        if (active) setFailed(true);
      }
    };
    void render();
    return () => {
      active = false;
      element.removeListener?.('plotly_click', handleClick);
      element.removeListener?.('plotly_hover', handleHover);
    };
  }, [traces, layout]);
  return <>
    <div ref={target} className="return-paths" aria-label={label}/>
    {failed && <p role="status">Could not draw the chart. Results are still available in the table.</p>}
  </>;
}
