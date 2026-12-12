import {useCallback, useEffect, useMemo, useState, type FormEvent} from 'react';
import {formatReturn} from './pair-evidence';
import {ResearchChart} from './research-chart';

type Vector = [number, number, number];
type Position = [number, number, number, number]; // Two aligned exposures, divergence score, adjusted close.
type Shell = {center: Vector; axes: [Vector, Vector, Vector]; members: number};
type Stock = {
  ticker: string; sector: string; score: number; factor_1: number; factor_2: number;
  actual_return: number; expected_return: number; difference: number;
};
type Match = {
  date: string; score: number; universe_return: number | null; breadth: number | null;
  market_distance: number | null; entry_date: string; exit_date: string;
  stock_return: number; net_trade: number; half_closed: boolean; gap_closed: number | null;
};
const cohorts = ['sector_path', 'market_matched', 'divergence_only'] as const;
type Cohort = typeof cohorts[number];
const cohortName = {sector_path: 'Market, sectors & gap path', market_matched: 'Broad market', divergence_only: 'Divergence only'};
type Validation = {
  from: string; through: string; eligible: number; common: number; hit_rate: number | null;
  mean_net_trade: number | null; round_trip_cost: number; base_probability: number | null; base_brier: number | null;
  methods: Record<Cohort, {covered: number; brier: number | null; mean_probability: number | null; calibration_cases: number}>;
};
type Movement = {ahead?: number; lagging?: number; sector: string | null; members: number; day: number | null; week: number | null;
  month: number | null; daily: (number | null)[]};
type SectorResult = Movement & {sector: string; ahead: number; lagging: number};

type Report = {
  source: 'demo' | 'yahoo'; as_of: string; universe_size: number; covered: number;
  flag_threshold: number; holding_sessions: number; lookback: number; factor_count: number;
  training_variance_explained: number; fit_observations: number; model_error: number; factor_error: number; peer_error: number;
  market: {return: number; breadth: number; dispersion: number; five_day_average: number};
  probabilities: Record<Cohort, number | null>; validation: Validation; residual_peers: string[];
  sector: string | null; sector_choices: string[];
  peer_shell: Shell | null; map_history: {dates: string[]; stocks: Record<string, (Position | null)[]>};
  movement: Movement[]; movement_dates: string[];
  points: Stock[]; selected_ticker: string; matches: Record<Cohort, Match[]>;
};
type Scan = {source: string; as_of: string; sector?: string | null; ticker?: string};

const percent = (n: number | null) => n === null ? '—' : (100 * n).toFixed(1) + '%';
const band = (score: number, edge: number) => score <= -edge ? 'Lagging' : score >= edge ? 'Ahead' : 'Within range';
const gridAxis = {
  color: '#bdd2e3', gridcolor: '#31485e', zerolinecolor: '#577188',
  showbackground: false, showspikes: false, tickfont: {size: 12}, nticks: 4,
};
const chartLayout = {
  margin: {l: 3, r: 3, b: 8, t: 5}, showlegend: false, paper_bgcolor: 'rgba(0,0,0,0)',
  font: {family: 'system-ui, sans-serif', color: '#e8f4ff'},
  modebar: {bgcolor: '#14283b', color: '#c0d9e9', activecolor: '#64e3fa'},
  hoverlabel: {bgcolor: '#14283b', bordercolor: '#6f92ac', font: {color: '#f3f9ff'}},
  scene: {
    bgcolor: 'rgba(0,0,0,0)', aspectmode: 'cube',
    camera: {eye: {x: 1.31, y: 1.40, z: .85}},
    xaxis: {...gridAxis, title: 'Factor 1'}, yaxis: {...gridAxis, title: 'Factor 2'},
    zaxis: {...gridAxis, title: 'Divergence', nticks: 6},
  },
};
const pointStyles = [
  {label: 'Lagging', mark: '◆', color: '#ff7186', symbol: 'diamond', size: 7},
  {label: 'Within range', mark: '●', color: '#9db8ce', symbol: 'circle', size: 4},
  {label: 'Ahead', mark: '✚', color: '#54f2a6', symbol: 'cross', size: 8},
];

function shellWireframe(shell: Shell) {
  const vertices: (Vector | null)[] = [];
  function vertex(latitude: number, longitude: number): Vector {
    const unit = [Math.cos(latitude) * Math.cos(longitude), Math.cos(latitude) * Math.sin(longitude), Math.sin(latitude)];
    const project = (axis: number) => shell.center[axis] + unit.reduce((sum, v, i) => sum + v * shell.axes[i][axis], 0);
    return [project(0), project(1), project(2)];
  }
  for (let lat = -2; lat <= 2; lat++) {
    for (let i = 0; i <= 64; i++) vertices.push(vertex(lat * Math.PI / 6, i * Math.PI / 32));
    vertices.push(null);
  }
  for (let lon = 0; lon < 8; lon++) {
    for (let i = 0; i <= 32; i++) vertices.push(vertex((i / 32 - .5) * Math.PI, lon * Math.PI / 4));
    vertices.push(null);
  }
  return {type: 'scatter3d', mode: 'lines', name: 'Peer shell', hoverinfo: 'skip',
    x: vertices.map(p => p?.[0] ?? null), y: vertices.map(p => p?.[1] ?? null), z: vertices.map(p => p?.[2] ?? null),
    line: {color: '#67c6dc', width: 2}, opacity: .48};
}

function UniverseBubble({report, onSelect}: {report: Report; onSelect: (ticker: string) => void}) {
  const {points, peer_shell: shell, map_history: history, flag_threshold: threshold, selected_ticker: selected} = report;
  const [lookback, setLookback] = useState(5);
  const [hovered, setHovered] = useState<string | null>(null);
  useEffect(() => {setHovered(null);}, [report]);
  const focus = hovered && history.stocks[hovered] ? hovered : selected;
  const path = useMemo(() => {
    const recent: Position[] = [];
    for (const position of history.stocks[focus].slice(0, lookback + 1)) {
      if (!position) break;
      recent.push(position);
    }
    return recent.reverse();
  }, [history, focus, lookback]);
  const start = path[0], end = path[path.length - 1];
  const wire = useMemo(() => shell && shellWireframe(shell), [shell]);
  const layout = useMemo(() => {
    // Keep the map still while hovering, including when a past position exceeds today's range.
    const coords = Object.values(history.stocks).flatMap(trail => trail.slice(0, lookback + 1))
      .filter((p): p is Position => p !== null);
    function range(axis: number) {
      const values = coords.map(p => p[axis]);
      if (shell) {
        const extent = Math.hypot(...shell.axes.map(v => v[axis]));
        values.push(shell.center[axis] - extent, shell.center[axis] + extent);
      }
      const low = Math.min(...values), high = Math.max(...values);
      const pad = (high - low) * .08 || .01;
      return [low - pad, high + pad];
    }
    return {...chartLayout, uirevision: [report.source, report.as_of, report.sector].join('/'),
      scene: {...chartLayout.scene, xaxis: {...chartLayout.scene.xaxis, range: range(0)},
        yaxis: {...chartLayout.scene.yaxis, range: range(1)}, zaxis: {...chartLayout.scene.zaxis, range: range(2)}}};
  }, [report.source, report.as_of, report.sector, history, lookback, shell]);
  const traces = useMemo(() => {
    return [
      ...(wire ? [wire] : []),
      {type: 'scatter3d', name: 'Stock trail', mode: 'lines+markers', customdata: path.map(() => focus),
        text: path.map((_, i) => history.dates[path.length - 1 - i]),
        hovertemplate: '<b>%{customdata}</b> · %{text}<br>Peer score %{z:.2f}<extra></extra>',
        x: path.map(p => p[0]), y: path.map(p => p[1]), z: path.map(p => p[2]),
        line: {color: '#ffce74', width: 4},
        marker: {color: '#ffce74', size: path.map((_, i) => i === 0 ? 5 : 2),
          symbol: path.map((_, i) => i === 0 ? 'circle-open' : 'circle')}},
      ...pointStyles.map(group => {
        const data = points.filter(point => band(point.score, threshold) === group.label);
        return {
          type: 'scatter3d', mode: 'markers+text', name: group.label, customdata: data.map(p => p.ticker),
          x: data.map(p => p.factor_1), y: data.map(p => p.factor_2), z: data.map(p => p.score),
          text: data.map(p => p.ticker === focus ? p.ticker : ''), textposition: 'top center',
          textfont: {color: '#ffffff', size: 13}, marker: {symbol: group.symbol, size: group.size, color: group.color},
          hovertemplate: '<b>%{customdata}</b><br>%{fullData.name} · %{z:.2f}<extra></extra>',
        };
      }),
    ];
  }, [points, threshold, focus, path, wire, history.dates]);
  return <figure className="universe-bubble" onPointerLeave={() => setHovered(null)}>
    <figcaption><strong>{report.sector ?? 'Full universe'}</strong><time>{report.as_of}</time></figcaption>
    <ResearchChart traces={traces} layout={layout} label="3D universe divergence bubble" onPointClick={onSelect}
      onPointHover={setHovered}/>
    <div className="bubble-motion">
      <label>Trail length
        <select value={lookback} onChange={e => setLookback(Number(e.target.value))}>
          {Array.from({length: 20}, (_, i) => i + 1).map(n => <option key={n} value={n}>
            {n} {n === 1 ? 'session' : 'sessions'}</option>)}
        </select>
      </label>
      <div><strong>{focus}</strong>{path.length > 1 ? <>
        <span>{history.dates[path.length - 1]} → {report.as_of}</span>
        <span>Peer score {start[2].toFixed(2)} → {end[2].toFixed(2)} · Price {formatReturn(end[3] / start[3] - 1)}</span>
        {path.length <= lookback && <span>Only {path.length - 1} consecutive sessions of movement available.</span>}
      </> : <span>No consecutive earlier position on this date.</span>}</div>
    </div>
    <ul className="bubble-key" aria-label="Divergence counts">{pointStyles.map(style => <li key={style.label}>
      <span aria-hidden="true" style={{color: style.color}}>{style.mark}</span>
      {points.filter(p => band(p.score, threshold) === style.label).length} {style.label.toLowerCase()}
    </li>)}</ul>
  </figure>;
}

function MovementTable({report, visited, onSector, busy}: {
  report: Report; visited: SectorResult[]; onSector: (sector: string) => void; busy: boolean;
}) {
  const rows = report.sector ? visited : report.movement;
  const scale = Math.max(.0001, ...rows.flatMap(r => r.daily.map(value => Math.abs(value ?? 0))));
  return <details className="disclosure" open={report.sector ? true : undefined} key={report.sector ?? 'all'}>
    <summary>{report.sector ? 'Compare inspected miniverses' : 'Compare sector movement'}</summary>
    <p className="muted">Equal-weight returns through {report.as_of}. Daily bars share a scale, newest first.
      {report.sector ? ' Counts show stocks outside each sector’s own range.'
        : ' Rows use members of the full universe. Open a sector to fit its expanded peer group.'}</p>
    <div className="table-wrap"><table><thead><tr>
      <th scope="col">Universe</th><th scope="col">Members</th><th scope="col">Last 20 sessions</th>
      <th scope="col">1 session</th><th scope="col">5 sessions</th><th scope="col">20 sessions</th>
      {report.sector && <><th scope="col">Lagging</th><th scope="col">Ahead</th></>}
    </tr></thead><tbody>{rows.map(row => <tr key={row.sector ?? 'all'}>
      <td>{row.sector && row.sector !== report.sector
        ? <button type="button" className="date-link" disabled={busy} onClick={() => onSector(row.sector!)}>{row.sector}</button>
        : row.sector ?? 'Full universe'}</td>
      <td>{row.members}</td>
      <td><div className="movement-strip" role="img" aria-label={row.daily.map((v,i) =>
        report.movement_dates[i] + ' ' + formatReturn(v)).join(', ')}>
        {row.daily.map((v,i) => <span key={i} title={report.movement_dates[i] + ' · ' + formatReturn(v)}>
          {v !== null && <i className={v < 0 ? 'down' : 'up'} style={{height: Math.max(1, Math.abs(v) / scale * 17)}}/>}
        </span>)}</div></td>
      {[row.day, row.week, row.month].map((move, i) => <td className="movement-value" key={i}>{formatReturn(move)}</td>)}
      {report.sector && <><td>{row.lagging}</td><td>{row.ahead}</td></>}
    </tr>)}</tbody></table></div>
  </details>;
}

function ValidationEvidence({result}: {result: Validation}) {
  return <details className="disclosure"><summary>How accurate were the estimates?</summary>
    <p>The model was tested on {result.eligible} completed stock signals from {result.from} through {result.through}.
      {' '}Coverage counts the signals each method could score. All methods produced estimates on {result.common} of them.</p>
    {result.common > 0 && <p>On those shared signals, {percent(result.hit_rate)} of gaps closed by half.
      {' '}The Brier score measures probability error on those same signals. Lower is better.</p>}
    <div className="table-wrap"><table><thead><tr>
      <th scope="col">Method</th><th scope="col">Coverage</th><th scope="col">Average estimate</th><th scope="col">Brier score</th>
    </tr></thead><tbody>{cohorts.map(key => <tr key={key}>
      <td>{cohortName[key]}</td><td>{result.methods[key].covered} / {result.eligible}</td>
      <td>{percent(result.methods[key].mean_probability)}</td><td>{result.methods[key].brier?.toFixed(4) ?? '—'}</td>
    </tr>)}
      <tr><td>Earlier overall closure rate</td><td>—</td><td>{percent(result.base_probability)}</td>
        <td>{result.base_brier?.toFixed(4) ?? '—'}</td></tr>
    </tbody></table></div>
    <p className="muted">The earlier overall rate gives every stock the same estimate.
      {' '}Buying laggards and shorting leaders on the shared signals averaged {formatReturn(result.mean_net_trade)} per trade
      after {percent(result.round_trip_cost)} in costs. Positions can overlap.</p>
  </details>;
}

function MatchEvidence({report, selected}: {report: Report; selected: Stock}) {
  const [cohort, setCohort] = useState<Cohort>('sector_path');
  const rows = report.matches[cohort];
  const chance = report.probabilities[cohort];
  return <section>
    <h3>Did similar gaps close?</h3>
    <p>Compare earlier {selected.ticker} moves with a similar divergence in the same direction.</p>
    <div className="controls" role="group" aria-label="Historical comparison">
      {cohorts.map(key => (
        <button type="button" key={key} className={cohort === key ? undefined : 'secondary-action'}
          aria-pressed={cohort === key} onClick={() => setCohort(key)}>
          {cohortName[key]} ({report.matches[key].length})
        </button>
      ))}
    </div>
    <div className="result-summary">
      <dl className="backtest-metrics">
        <div><dt>Chance the gap closes by half within {report.holding_sessions} sessions</dt><dd>{percent(chance)}</dd></div>
        <div><dt>Similar cases that closed by half</dt><dd>{rows.length ? `${rows.filter(r => r.half_closed).length} / ${rows.length}` : '—'}</dd></div>
        <div><dt>Average net {selected.score < 0 ? 'long' : 'short'} return</dt>
          <dd>{formatReturn(rows.length ? rows.reduce((sum, row) => sum + row.net_trade, 0) / rows.length : null)}</dd></div>
      </dl>
      {chance === null && <p className="muted">{Math.abs(selected.score) < report.flag_threshold
        ? `Estimates cover flagged moves with an absolute score of at least ${report.flag_threshold}.`
        : 'An estimate needs at least three completed matches and 30 earlier calibration cases for this method.'}</p>}
      {rows.length > 0 && rows.length < 5 && <p className="muted">Small sample. One outcome can shift the average substantially.</p>}
    </div>
    {rows.length ? <details className="disclosure"><summary>Inspect {rows.length} historical {rows.length === 1 ? 'case' : 'cases'}</summary>
      <p>Gap closure tracks how much of the original difference remains at each close, using the original peer model.
        The trade enters at the next adjusted open and exits {report.holding_sessions} sessions later.
        Net returns buy laggards or short leaders and deduct {percent(report.validation.round_trip_cost)} round trip.</p>
      <div className="table-wrap"><table><thead><tr>
        <th scope="col">Signal date</th><th scope="col">Score</th><th scope="col">Peer market move</th><th scope="col">Half closed within {report.holding_sessions} sessions?</th>
        <th scope="col">Gap closed at exit close</th><th scope="col">Stock return</th><th scope="col">Net trade</th>
      </tr></thead><tbody>{rows.map(row => <tr key={row.date}>
        <td>{row.date}</td><td>{row.score.toFixed(2)}</td><td>{formatReturn(row.universe_return)}</td>
        <td>{row.half_closed ? 'Yes' : 'No'}</td><td>{percent(row.gap_closed)}</td>
        <td title={`${row.entry_date} open to ${row.exit_date} open`}>{formatReturn(row.stock_return)}</td>
        <td>{formatReturn(row.net_trade)}</td>
      </tr>)}</tbody></table></div>
    </details> : <p>No cases met these criteria with a completed outcome by the screen date.</p>}
    <ValidationEvidence result={report.validation}/>
  </section>;
}

export function UniverseDivergence({api}: {api: string}) {
  const [scan, setScan] = useState<Scan | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [visited, setVisited] = useState<SectorResult[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!scan) return;
    const controller = new AbortController();
    const parameters = new URLSearchParams({source: scan.source});
    if (scan.as_of) parameters.set('as_of', scan.as_of);
    if (scan.sector) parameters.set('sector', scan.sector);
    if (scan.ticker) parameters.set('ticker', scan.ticker);
    void (async () => {
      try {
        const response = await fetch(`${api}/v1/universe/divergence?${parameters}`, {signal: controller.signal});
        const data = await response.json();
        if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the selected date.');
        if (!data.map_history || !data.sector_choices) throw new Error('Restart the local API to load the updated divergence model.');
        if (controller.signal.aborted) return;
        const next: Report = data;
        setReport(next);
        if (next.sector) {
          const local = {...next.movement[0], sector: next.sector,
            ahead: next.points.filter(p => p.score >= next.flag_threshold).length,
            lagging: next.points.filter(p => p.score <= -next.flag_threshold).length};
          setVisited(previous => [...previous.filter(row => row.sector !== local.sector), local]
            .sort((a,b) => a.sector.localeCompare(b.sector)));
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Could not load universe divergence.');
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    })();
    return () => controller.abort();
  }, [api, scan]);

  function screen(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const inputs = new FormData(event.currentTarget);
    setError('');
    setBusy(true);
    setReport(null);
    const source = String(inputs.get('source'));
    setVisited([]);
    setScan({source, as_of: String(inputs.get('as_of')), sector: source === report?.source ? report.sector : null});
  }

  const selectStock = useCallback((ticker: string) => {
    if (!report || ticker === report.selected_ticker || busy) return;
    setError('');
    setBusy(true);
    setScan({source: report.source, as_of: report.as_of, sector: report.sector, ticker});
  }, [busy, report]);
  function selectSector(sector: string) {
    if (!report || busy) return;
    setError('');
    setBusy(true);
    setScan({source: report.source, as_of: report.as_of, sector: sector || null});
  }

  const selected = report?.points.find(point => point.ticker === report.selected_ticker);

  return <>
    <h2>Universe divergence</h2>
    <p>See which stocks moved furthest from what the rest of the universe implied.</p>
    <form onSubmit={screen}>
      <label>Source<select name="source">
        <option value="demo">Simulated data</option><option value="yahoo">Yahoo Finance pilot</option>
      </select></label>
      <label>Screen date (optional)<input type="date" name="as_of"/></label>
      <button disabled={busy}>Screen universe</button>
    </form>
    {busy && <p role="status">{scan?.ticker ? `Finding matches for ${scan.ticker}…` : `Fitting ${scan?.sector ?? 'the universe'} and scoring stocks…`}</p>}
    {error && <p role="alert">{error}</p>}
    {report && selected && <>
      <p className="warning">{report.source === 'demo' ? 'Simulated prices with planted divergences.' :
        'Historical Yahoo data uses the current pilot membership and may have been revised.'}
        {' '}Colors show relative moves for research.</p>
      <div className="result-summary">
        <div className="result-heading scope-heading">
          <h3>{report.sector ? 'Sector miniverse' : 'Universe overview'}</h3>
          <label>Peer universe<select disabled={busy} value={report.sector ?? ''}
            onChange={event => selectSector(event.target.value)}>
            <option value="">Full universe</option>{report.sector_choices.map(name =>
              <option key={name} value={name}>{name}</option>)}
          </select></label>
        </div>
        <dl className="backtest-metrics">
          <div><dt>Stocks scored</dt><dd>{report.covered} / {report.universe_size}</dd></div>
          <div><dt>Average move</dt><dd>{formatReturn(report.market.return)}</dd></div>
          <div><dt>Stocks up</dt><dd>{percent(report.market.breadth)}</dd></div>
        </dl>
      </div>
      <div className="universe-layout">
        <UniverseBubble report={report} onSelect={selectStock}/>
        <div className="result-summary">
          <h3>{report.sector ? 'Largest sector divergences' : 'Largest divergences'}</h3>
          <ul className="universe-ranked">{report.points.slice(0, 6).map(point => (
            <li key={point.ticker}>
              <button type="button" className="date-link" disabled={busy} aria-pressed={selected.ticker === point.ticker}
                onClick={() => selectStock(point.ticker)}>{point.ticker}</button>
              <span>{band(point.score, report.flag_threshold)} · {point.score.toFixed(2)}</span>
            </li>
          ))}</ul>
        </div>
      </div>
      <p className="muted">Each dot is one stock. The horizontal axes show how it moves with two shared factors.
        {' '}Height shows divergence from {report.sector ? 'sector' : 'universe'} peers.
        {' '}{report.peer_shell ? 'The shell follows the spread of in-range stocks.' : 'Too few independent in-range positions to draw a shell.'}
        {' '}Scores at or beyond ±{report.flag_threshold} flag divergences. Hover to trace a stock from the gold ring
        to its latest point, or choose it under Inspect stock.</p>
      <MovementTable report={report} visited={visited} onSector={selectSector} busy={busy}/>
      <div className="result-heading">
        <h3>{selected.ticker} · {band(selected.score, report.flag_threshold)}</h3>
        <label>Inspect stock<select disabled={busy} value={selected.ticker} onChange={event => selectStock(event.target.value)}>
          {[...report.points].sort((a, b) => a.ticker.localeCompare(b.ticker))
            .map(point => <option key={point.ticker}>{point.ticker}</option>)}
        </select></label>
      </div>
      <div className="result-summary">
        <p className="muted">{selected.sector}</p>
        <dl className="backtest-metrics">
          <div><dt>Actual move</dt><dd>{formatReturn(selected.actual_return)}</dd></div>
          <div><dt>Expected from peers</dt><dd>{formatReturn(selected.expected_return)}</dd></div>
          <div><dt>Difference</dt><dd>{(selected.difference * 100).toFixed(2)} pp</dd></div>
          <div><dt>Divergence score</dt><dd>{selected.score.toFixed(2)}</dd></div>
        </dl>
      </div>
      <MatchEvidence key={selected.ticker} report={report} selected={selected}/>
      <details className="disclosure"><summary>How the score and matches work</summary>
        <dl className="backtest-metrics">
          <div><dt>Peer-basket error</dt><dd>{percent(report.model_error)}</dd></div>
          <div><dt>Factors alone</dt><dd>{percent(report.factor_error)}</dd></div>
          <div><dt>Simple peer error</dt><dd>{percent(report.peer_error)}</dd></div>
        </dl>
        {report.model_error >= report.peer_error && <p>The peer-basket model did not improve on the simple peer estimate over the recent comparison window.</p>}
        <p>{report.factor_count} factors fitted over the prior {report.lookback} sessions explained
          {' '}{percent(report.training_variance_explained)} of the variance in the fitting window. The fit error above compares
          {' '}{report.fit_observations.toLocaleString()} past stock-days with an equal-weight peer baseline using log returns.</p>
        <p>{report.residual_peers.length
          ? `Additional peers used for ${selected.ticker} on this date include ${report.residual_peers.join(', ')}.`
          : `${selected.ticker} used the shared factors alone on this date.`}</p>
        <p>The expected move excludes the selected stock from the day’s factor estimate. The score scales the difference by
          that stock’s typical prior model error. Market matching compares the universe’s average daily move, five-day trend,
          share of stocks rising, and spread of returns, all measured without the selected stock.
          {' '}{report.sector ? 'In a single sector, the sector-relative market move is zero. Matching also uses the stock’s recent divergence and volume.'
            : 'Sector and gap-path matching also compares sector-relative moves, recent divergence scores, and unusual volume.'}
          Opposite market directions can match when overall moves are close.</p>
      </details>
    </>}
  </>;
}
