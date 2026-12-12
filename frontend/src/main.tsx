import {useEffect, useMemo, useRef, useState, type FormEvent} from 'react';
import {createRoot} from 'react-dom/client';
import Plotly from 'plotly.js-dist-min';
import {PairScreen} from './pairs';
import {PairBacktest} from './pair-backtest';
import {PairDashboard} from './pair-dashboard';
import {PairValidation} from './pair-validation';
import {PairForward} from './pair-forward';
import {PairExperimental} from './pair-experimental';
import {GuidedExample} from './guided-example';
import {UniverseDivergence} from './universe-divergence';
import {UniverseReplay} from './universe-replay';
import {UniverseEdge} from './universe-edge';
import './style.css';

const horizons = [1, 5, 10, 20];
const sectors = ['XLB', 'XLC', 'XLE', 'XLF', 'XLI', 'XLK', 'XLP', 'XLRE', 'XLU', 'XLV', 'XLY'];
const features = {
  return_5: {title: '5-session stock return', tickformat: '.1%'},
  volume_ratio: {title: 'Relative volume (×)', tickformat: '.2f'},
  volatility: {title: 'Daily stock volatility', tickformat: '.1%'},
  market_return_20: {title: '20-session SPY return', tickformat: '.1%'},
  market_volatility: {title: 'Daily SPY volatility', tickformat: '.1%'},
};
type Feature = keyof typeof features;
const components = ['pc1', 'pc2', 'pc3'] as const;
type Point = {date: string} & Record<Feature | typeof components[number], number>;
type Projection = {
  features: Feature[]; loadings: number[][]; explained_variance_ratio: number[]; fit_observations: number;
};
type Outcome = {
  entry_date: string; exit_date: string; absolute_return: number; benchmark_return: number;
  excess_return: number; sector_excess_return: number | null; maturity_status: string;
};
type Analog = Outcome & {
  date: string; distance: number; stock_distance: number; environment_distance: number;
  features?: Record<Feature, number>;
  standardized_delta?: Record<Feature, number>;
  outcomes: Record<string, Outcome | null>;
  return_path: {
    session: number; date: string; absolute_return: number | null;
    excess_return: number | null; hindsight: boolean;
  }[];
};
type Summary = {
  count: number; effective_sample_size: number; mean_excess_return: number | null;
  net_mean_excess_return: number | null; worst_excess_return: number | null;
  excess_quantiles: {p10: number; median: number; p90: number} | null;
  hit_rate: number | null; downside_frequency: number | null;
};
type Result = {
  ticker: string; as_of: string; horizon: number; percentile: number; warning: string;
  points: Point[]; analogs: Analog[]; raw_analogs: Analog[]; summary: Summary;
  raw_summary: Summary; sector_benchmark: string | null; data_status: string; mode: string;
  observation_count: number;
  query: Record<Feature, number>;
  unconditional_baseline?: {count: number; mean_excess_return: number | null};
  projection?: Projection;
};
type Pilot = {holdings_date: string; members: {ticker: string; sector: string}[]};
const percent = (value: number | null) => value === null ? '—' : (100 * value).toFixed(2) + '%';

function FeatureComparison({analogs, query}: {analogs: Analog[]; query: Result['query']}) {
  const [date, setDate] = useState('');
  const comparison = analogs.find(analog => analog.date === date) ?? analogs[0];
  if (!comparison?.features || !comparison.standardized_delta) return null;
  return <details>
    <summary>Compare query and analog features</summary>
    <label>Analog date<select value={comparison.date} onChange={event => setDate(event.target.value)}>
      {analogs.map(analog => <option key={analog.date}>{analog.date}</option>)}
    </select></label>
    <div className="table-wrap"><table><thead><tr><th>Feature</th><th>Query</th><th>Analog</th><th>Difference (standard deviations)</th></tr></thead>
      <tbody>{(Object.keys(features) as Feature[]).map(feature => {
        const format = (value: number) => feature === 'volume_ratio' ? value.toFixed(2) + '×' : percent(value);
        return <tr key={feature}><td>{features[feature].title}</td>
          <td>{format(query[feature])}</td><td>{format(comparison.features![feature])}</td>
          <td>{comparison.standardized_delta![feature].toFixed(2)}</td></tr>;
      })}</tbody></table>
    </div>
  </details>;
}

function ReturnPaths({analogs, horizon}: {analogs: Analog[]; horizon: number}) {
  const target = useRef<HTMLDivElement>(null);
  const [metric, setMetric] = useState<'absolute_return' | 'excess_return'>('excess_return');
  const [error, setError] = useState(false);
  useEffect(() => {
    const element = target.current;
    if (!element || !analogs.length) return;
    let active = true;
    setError(false);
    const traces = analogs.flatMap(analog => {
      const path = (analog.return_path ?? []).filter(point => point.session <= horizon);
      const known = path.filter(point => !point.hindsight);
      const later = path.filter(point => point.hindsight);
      const last = [...path].reverse().find(point => point[metric] != null);
      const color = last?.[metric] != null && last[metric] < 0 ? '#a64227' : '#136a8a';
      const trace = (points: typeof path, hindsight: boolean) => ({
        type: 'scatter', mode: 'lines+markers', connectgaps: false,
        x: points.map(point => point.session), y: points.map(point => point[metric]),
        text: points.map(point => point.date),
        name: analog.date + (hindsight ? ' (hindsight)' : ''),
        hovertemplate: '%{text}<br>Session %{x} · %{y:.2%}<extra>%{fullData.name}</extra>',
        marker: {size: 4}, line: {color, width: 1.5, dash: hindsight ? 'dot' : 'solid'},
      });
      return later.length ? [trace(known, false), trace([...known.slice(-1), ...later], true)]
        : [trace(known, false)];
    });
    const render = async () => {
      try {
        await Plotly.react(element, traces, {
          margin: {l: 55, r: 18, t: 12, b: 52}, showlegend: false,
          xaxis: {title: 'Exchange sessions since entry open', dtick: horizon > 10 ? 2 : 1},
          yaxis: {title: metric === 'excess_return' ? 'SPY-relative return' : 'Stock return', tickformat: '.1%'},
        }, {responsive: true});
      } catch {
        if (active) setError(true);
      }
    };
    void render();
    return () => { active = false; Plotly.purge(element); };
  }, [analogs, horizon, metric]);
  if (!analogs.some(analog => analog.return_path?.length)) return <p>No analog return paths are available.</p>;
  return <>
    <label>Return path metric<select value={metric} onChange={event =>
      setMetric(event.target.value === 'absolute_return' ? 'absolute_return' : 'excess_return')}>
      <option value="excess_return">Relative to SPY</option>
      <option value="absolute_return">Absolute stock return</option>
    </select></label>
    <div ref={target} className="return-paths" aria-label="Aligned analog return paths"/>
    {error && <p role="status">The return chart could not be drawn. Outcome values are available in the table.</p>}
  </>;
}

function Plot({points, analogs, observationCount, projection}: {
  points: Point[]; analogs: Analog[]; observationCount: number; projection?: Projection;
}) {
  const target = useRef<HTMLDivElement>(null);
  const [axes, setAxes] = useState<[Feature, Feature, Feature]>(['return_5', 'volume_ratio', 'volatility']);
  const [hasWebGL] = useState(() => {
    try {
      const context = document.createElement('canvas').getContext('webgl');
      if (!context) return false;
      context.getExtension('WEBGL_lose_context')?.loseContext();
      return true;
    } catch {
      return false;
    }
  });
  const [twoDimensional, setTwoDimensional] = useState(!hasWebGL);
  const [usePca, setUsePca] = useState(false);
  const [chartError, setChartError] = useState(false);
  useEffect(() => {
    const element = target.current;
    if (!element) return;
    let active = true;
    setChartError(false);
    const coordinates = usePca ? components : axes;
    const axisLabels = usePca && projection
      ? projection.explained_variance_ratio.map((variance, i) => ({title: `PC${i + 1} (${percent(variance)} variance)`}))
      : axes.map(feature => features[feature]);
    const matched = new Set(analogs.map(analog => analog.date));
    function trace(name: string, data: Point[], size: number, color: string, symbol: string) {
      return {type: twoDimensional ? 'scatter' : 'scatter3d', mode: 'markers', name,
        x: data.map(p => p[coordinates[0]]), y: data.map(p => p[coordinates[1]]),
        ...(twoDimensional ? {} : {z: data.map(p => p[coordinates[2]])}),
        text: data.map(p => p.date), marker: {color, size, symbol}};
    }
    const traces = [
      trace('History', points.slice(0, -1), 3, '#387d9b', 'circle'),
      trace('Visible analogs', points.filter(point => matched.has(point.date)), 5, '#6754a0', 'diamond'),
      trace('Query', points.slice(-1), 8, '#b85213', 'cross'),
    ];
    // Plotly normalizes layout objects in place. Keep the labels used by React separate.
    const layoutAxes = {xaxis: {...axisLabels[0]}, yaxis: {...axisLabels[1]}};
    const render = async () => {
      try {
        await Plotly.react(element, traces, twoDimensional
          ? {...layoutAxes, margin: {l: 65, r: 15, t: 10, b: 55}}
          : {scene: {...layoutAxes, zaxis: {...axisLabels[2]}}, margin: {l: 0, r: 0, t: 10, b: 0}},
        {responsive: true});
        if (active && !twoDimensional && !element.querySelector('canvas')) setTwoDimensional(true);
      } catch {
        if (active && !twoDimensional) setTwoDimensional(true);
        else if (active) setChartError(true);
      }
    };
    void render();
    return () => { active = false; Plotly.purge(element); };
  }, [points, analogs, axes, twoDimensional, projection, usePca]);
  return <>
    <div className="controls">
      <label>Feature view<select value={twoDimensional ? '2d' : '3d'}
        onChange={event => setTwoDimensional(event.target.value === '2d')}>
        <option value="3d" disabled={!hasWebGL}>3D</option><option value="2d">2D</option>
      </select></label>
      {projection && <label>Projection<select value={usePca ? 'pca' : 'features'}
        onChange={event => setUsePca(event.target.value === 'pca')}>
        <option value="features">Original features</option><option value="pca">Principal components</option>
      </select></label>}
      {!usePca && (twoDimensional ? axes.slice(0, 2) : axes).map((feature, index) =>
        <label key={index}>{['X', 'Y', 'Z'][index]} axis<select value={feature}
          onChange={event => {
            const value = event.target.value as Feature;
            setAxes(previous => previous.map((axis, i) =>
              i === index ? value : axis === value ? previous[index] : axis) as typeof previous);
          }}>
          {Object.entries(features).map(([key, metadata]) =>
            <option key={key} value={key}>{metadata.title}</option>)}
        </select></label>)}
    </div>
    <p>{points.length} of {observationCount ?? points.length} trading days shown. Each dot represents one day for the selected stock.
      {' '}Principal components combine that stock’s return, volume, and volatility features for display.</p>
    <div ref={target} className="plot" aria-label="Historical feature and analog plot"/>
    {chartError && <p role="status">The feature chart could not be drawn. The analog table remains available.</p>}
    {usePca && projection && <details>
      <summary>Component loadings from {projection.fit_observations} prior observations</summary>
      <table><thead><tr><th>Feature</th><th>PC1</th><th>PC2</th><th>PC3</th></tr></thead>
        <tbody>{projection.features.map((feature, index) => <tr key={feature}>
          <td>{features[feature].title}</td>
          {projection.loadings.map((loadings, component) => <td key={component}>{loadings[index].toFixed(3)}</td>)}
        </tr>)}</tbody></table>
    </details>}
  </>;
}

function Replay({api}: {api: string}) {
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [raw, setRaw] = useState(false);
  const [shownHorizon, setShownHorizon] = useState(5);
  const [pilot, setPilot] = useState<Pilot | null>(null);
  const [showAnalysis, setShowAnalysis] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const date = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const controller = new AbortController();
    void fetch(api + '/v1/universe', {signal: controller.signal})
      .then(async response => {
        if (response.ok) setPilot(await response.json());
      }).catch(() => {});
    return () => controller.abort();
  }, [api]);
  async function load(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, key) => {
      if (typeof value === 'string' && value.trim()) params.set(key, value.trim());
    });
    setBusy(true);
    setError('');
    setResult(null);
    setShowAnalysis(false);
    try {
      const response = await fetch(api + '/v1/explore?' + params);
      const body = await response.json();
      if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Check the exploration inputs.');
      setShownHorizon(body.horizon);
      setResult(body);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not load the exploration.');
    } finally {
      setBusy(false);
    }
  }
  const analogs = useMemo(() => {
    if (!result) return null;
    return [...(raw ? result.raw_analogs : result.analogs)].sort((a, b) => b.date.localeCompare(a.date));
  }, [result, raw]);
  const summary = result && (raw ? result.raw_summary : result.summary);
  function exportEvidence() {
    if (!result) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify({...result, exported_at: new Date().toISOString()}, null, 2)], {type: 'application/json'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = `${result.ticker}-${result.as_of}-${result.mode}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <>
    <h2>Single-stock replay</h2>
    <p>Compare a stock with its own past. Replay finds days with similar stock returns, volume, and volatility under similar SPY conditions.</p>
    <p className="muted">The outcomes show how the stock performed after those days and how it compared with SPY over the same holding periods.</p>
    <form ref={form} onSubmit={load}>
      <label>Source<select name="source" defaultValue="demo"><option value="demo">Offline demo</option><option value="yahoo">Yahoo Finance</option></select></label>
      <label>Ticker<input name="ticker" defaultValue="AAPL" required maxLength={10} list={pilot ? 'pilot-tickers' : undefined}/></label>
      {pilot && <datalist id="pilot-tickers">{pilot.members.map(member =>
        <option key={member.ticker} value={member.ticker} label={member.sector}/>)}</datalist>}
      <label>Screen date (optional)<input ref={date} type="date" name="as_of"/></label>
      <button disabled={busy}>{busy ? 'Loading…' : 'Explore'}</button>
      <details onInvalid={event => {event.currentTarget.open = true;}}>
        <summary>Advanced settings</summary>
        <div className="controls advanced-controls">
          <label>Mode<select name="mode"><option value="exploratory">Exploratory replay</option><option value="strict">Strict replay</option><option value="hindsight">Hindsight review</option></select></label>
          <label>Ranking horizon<select name="horizon" defaultValue="5">{horizons.map(h => <option key={h} value={h}>{h} sessions</option>)}</select></label>
          <label>Sector benchmark<select name="sector"><option value="">From pilot, if available</option>
            <option value="none">None</option>{sectors.map(etf => <option key={etf}>{etf}</option>)}</select></label>
          <label>Maximum neighbors<input name="k" type="number" min="1" max="100" defaultValue="30" required/></label>
          <label>Maximum distance<input name="max_distance" type="number" min="0.01" step="any" placeholder="Optional"/></label>
          <label>Analog lookback (sessions)<input name="lookback_sessions" type="number" min="1" placeholder="All history"/></label>
          <label>Market weight<input name="environment_weight" type="number" min="0.01" max="0.99" step="0.01" defaultValue="0.40" required/></label>
        </div>
      </details>
    </form>
    {pilot && <p className="muted">ITOT pilot dated {pilot.holdings_date} · {pilot.members.length} ticker suggestions.
      Historical analysis using current membership is survivor-biased.</p>}
    {error && <p role="alert">{error}</p>}
    {result && analogs && summary && <>
      <p className="warning">{result.data_status === 'demo' && 'Synthetic demo data. '}{result.data_status === 'stale' && 'Yahoo data may be stale. '}
        {result.mode === 'hindsight' && 'Hindsight mode. Later outcomes are shown for inspection only. '}{result.warning}</p>
      <div className="result-summary">
        <div className="result-heading">
          <h3>{result.ticker} · {result.as_of}</h3>
          <button className="secondary-action" type="button" onClick={exportEvidence}>Export evidence</button>
        </div>
        <p className="muted">{result.horizon}-session historical outcomes</p>
        <dl className="backtest-metrics">
          <div><dt>Similar dates</dt><dd>{summary.count}</dd></div>
          <div><dt>Unusual vs. the stock’s own history (percentile)</dt><dd>{result.percentile.toFixed(1)}</dd></div>
          <div><dt>Weighted difference vs SPY after costs</dt><dd>{percent(summary.net_mean_excess_return)}</dd></div>
        </dl>
      </div>
      <h3>Similar dates <span className="muted">· newest first</span></h3>
      <div className="controls">
        <label className="checkbox"><input type="checkbox" checked={raw} onChange={event => setRaw(event.target.checked)}/> Include overlapping neighbors</label>
        <label>Display outcomes<select value={shownHorizon} onChange={event => setShownHorizon(Number(event.target.value))}>{horizons.map(h => <option key={h} value={h}>{h} sessions</option>)}</select></label>
      </div>
      <div className="table-wrap"><table><thead><tr>
        <th>Date</th><th>Distance</th><th>Stock / market distance</th><th>Entry</th><th>Exit</th>
        <th>Stock return</th><th>SPY return</th><th>Excess</th>
        {result.sector_benchmark && <th>{result.sector_benchmark} excess</th>}
      </tr></thead><tbody>{analogs.map(analog => {
        const outcome = analog.outcomes[shownHorizon];
        return <tr key={analog.date}>
          <td><button className="date-link" type="button" aria-label={`Explore ${analog.date}`} onClick={() => {
            if (!date.current) return;
            date.current.value = analog.date;
            form.current?.requestSubmit();
          }}>{analog.date}</button></td><td>{analog.distance.toFixed(2)}</td>
          <td>{analog.stock_distance.toFixed(2)} / {analog.environment_distance.toFixed(2)}</td>
          {outcome ? <>
            <td>{outcome.entry_date}</td><td>{outcome.exit_date}{outcome.maturity_status === 'hindsight' && ' (hindsight)'}</td>
            <td>{percent(outcome.absolute_return)}</td><td>{percent(outcome.benchmark_return)}</td>
            <td>{percent(outcome.excess_return)}</td>
            {result.sector_benchmark && <td>{percent(outcome.sector_excess_return)}</td>}
          </> : <td colSpan={result.sector_benchmark ? 6 : 5}>Outcome unavailable</td>}
        </tr>;
      })}</tbody></table></div>
      <button className="secondary-action" type="button" aria-expanded={showAnalysis}
        onClick={() => setShowAnalysis(!showAnalysis)}>{showAnalysis ? 'Hide' : 'Show'} charts and match statistics</button>
      {showAnalysis && <div className="result-summary">
        <p>Effective sample size {summary.effective_sample_size.toFixed(1)} · Weighted difference vs SPY before costs
          {' '}{percent(summary.mean_excess_return)} · Worst match {percent(summary.worst_excess_return)}</p>
        {summary.excess_quantiles && <p>
          Weighted outcome percentiles (10th / median / 90th) {percent(summary.excess_quantiles.p10)} /
          {' '}{percent(summary.excess_quantiles.median)} / {percent(summary.excess_quantiles.p90)} ·
          Above SPY {percent(summary.hit_rate)} · Below SPY {percent(summary.downside_frequency)}
        </p>}
        {result.unconditional_baseline && result.unconditional_baseline.count > 0 && <p>
          Unconditional historical mean excess {percent(result.unconditional_baseline.mean_excess_return)}
          {' '}across {result.unconditional_baseline.count} eligible dates, including overlaps.
        </p>}
        <Plot points={result.points} analogs={analogs} observationCount={result.observation_count} projection={result.projection}/>
        <ReturnPaths analogs={analogs} horizon={shownHorizon}/>
        <FeatureComparison analogs={analogs} query={result.query}/>
      </div>}
    </>}
  </>;
}

const researchGroups = [
  {label: 'Find divergences', views: [['universe', 'Universe divergence'], ['pairs', 'Pair screen']]},
  {label: 'Track signals', views: [['dashboard', 'Signals dashboard'], ['experimental', 'Experimental signals']]},
  {label: 'Test ideas', views: [
    ['backtest', 'Pair backtest'], ['universe-replay', 'Universe replay'], ['replay', 'Single-stock replay'],
    ['edge', 'Universe Edge Lab'], ['validation', 'Pair validation'], ['forward', 'Prospective study'],
  ]},
] as const;

function App() {
  const [view, setView] = useState<'guide' | 'paper' | typeof researchGroups[number]['views'][number][0]>('guide');
  const activeResearchView = view === 'paper' ? 'experimental' : view;
  const group = researchGroups.find(item => item.views.some(([key]) => key === activeResearchView));
  const api = import.meta.env.VITE_API_ORIGIN || 'http://127.0.0.1:8000';
  return <main>
    <header className="app-header">
      <h1>Market Anomaly Explorer</h1>
      <nav aria-label="Main views">
        <button type="button" aria-pressed={view === 'guide'} onClick={() => setView('guide')}>Start here</button>
        <button type="button" aria-pressed={view !== 'guide'}
          onClick={() => {if (view === 'guide') setView('universe');}}>Research tools</button>
      </nav>
    </header>
    {view === 'guide' ? <GuidedExample openResearch={() => setView('pairs')} openPaperPortfolio={() => setView('paper')}/> :
      <div className="research-workspace">
        <nav className="research-nav" aria-label="Research tasks">
          {researchGroups.map(item => <button key={item.label} type="button" aria-pressed={group === item}
            onClick={() => {if (group !== item) setView(item.views[0][0]);}}>{item.label}</button>)}
        </nav>
        {group && group.views.length > 1 && <nav className="tool-nav" aria-label={group.label + ' tools'}>
          {group.views.map(([key, label]) => <button key={key} type="button" aria-pressed={activeResearchView === key}
            onClick={() => setView(key)}>{label}</button>)}
        </nav>}
        <div className="research-content">
          {activeResearchView === 'experimental' && <PairExperimental api={api} focusPaper={view === 'paper'}/>}
          {view === 'dashboard' && <PairDashboard api={api}/>}
          {view === 'universe' && <UniverseDivergence api={api}/>}
          {view === 'pairs' && <PairScreen api={api}/>}
          {view === 'backtest' && <PairBacktest api={api}/>}
          {view === 'validation' && <PairValidation api={api}/>}
          {view === 'forward' && <PairForward api={api}/>}
          {view === 'replay' && <Replay api={api}/>}
          {view === 'universe-replay' && <UniverseReplay api={api}/>}
          {view === 'edge' && <UniverseEdge api={api}/>}
        </div>
      </div>}
  </main>;
}

createRoot(document.getElementById('root')!).render(<App/>);
