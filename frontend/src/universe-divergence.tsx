import {useCallback, useEffect, useMemo, useState, type FormEvent} from 'react';
import {formatReturn} from './pair-evidence';
import {ResearchChart} from './research-chart';

type Stock = {
  ticker: string; sector: string; score: number; factor_1: number; factor_2: number;
  actual_return: number; expected_return: number; difference: number;
};
type Match = {
  date: string; score: number; universe_return: number | null; breadth: number | null;
  market_distance: number | null; entry_date: string; exit_date: string;
  stock_return: number; gap_closed: number | null;
};
type Cohort = 'market_matched' | 'divergence_only';
type Report = {
  source: 'demo' | 'yahoo'; as_of: string; universe_size: number; covered: number;
  flag_threshold: number; holding_sessions: number; lookback: number; factor_count: number;
  training_variance_explained: number; fit_observations: number; model_error: number; peer_error: number;
  market: {return: number; breadth: number; dispersion: number; five_day_average: number};
  points: Stock[]; selected_ticker: string; matches: Record<Cohort, Match[]>;
};
type Scan = {source: string; as_of: string; ticker?: string};

const percent = (n: number | null) => n === null ? '—' : (100 * n).toFixed(1) + '%';
const band = (score: number, edge: number) => score <= -edge ? 'Lagging' : score >= edge ? 'Ahead' : 'Within range';
const chartLayout = {
  margin: {l: 0, r: 0, b: 0, t: 0}, legend: {orientation: 'h', x: 0, y: 1},
  scene: {
    xaxis: {title: 'Factor 1 exposure'}, yaxis: {title: 'Factor 2 exposure'},
    zaxis: {title: 'Divergence score'}, aspectmode: 'cube',
  },
};

function UniverseBubble({points, threshold, onSelect}: {
  points: Stock[]; threshold: number; onSelect: (ticker: string) => void;
}) {
  const traces = useMemo(() => {
    const radius = Math.max(...points.map(point => Math.hypot(point.factor_1, point.factor_2))) * 1.06;
    const angles = Array.from({length: 41}, (_, i) => i * Math.PI / 20);
    const x = angles.map(angle => radius * Math.cos(angle));
    const y = angles.map(angle => radius * Math.sin(angle));
    const groups = [
      {label: 'Within range', color: '#547287', symbol: 'circle', size: 5},
      {label: 'Lagging', color: '#e32245', symbol: 'diamond', size: 8},
      {label: 'Ahead', color: '#008b51', symbol: 'cross', size: 8},
    ];
    return [
      {type: 'surface', x: [x, x], y: [y, y],
        z: [angles.map(() => -threshold), angles.map(() => threshold)],
        colorscale: [[0, '#81a8ba'], [1, '#81a8ba']], opacity: 0.16,
        showscale: false, hoverinfo: 'skip'},
      ...[-threshold, threshold].map(score => ({
        type: 'scatter3d', mode: 'lines', x, y, z: angles.map(() => score),
        showlegend: false, hoverinfo: 'skip', line: {color: '#81a8ba', width: 2},
      })),
      ...groups.map(group => {
        const data = points.filter(point => band(point.score, threshold) === group.label);
        return {
          type: 'scatter3d', mode: 'markers', name: group.label, customdata: data.map(point => point.ticker),
          x: data.map(point => point.factor_1), y: data.map(point => point.factor_2), z: data.map(point => point.score),
          marker: {color: group.color, symbol: group.symbol, size: group.size},
          hovertemplate: '%{customdata}<br>Divergence %{z:.2f}<extra>%{fullData.name}</extra>',
        };
      }),
    ];
  }, [points, threshold]);
  return <div className="universe-bubble">
    <ResearchChart traces={traces} layout={chartLayout} label="3D universe divergence bubble" onPointClick={onSelect}/>
  </div>;
}

function MatchEvidence({matches, hold}: {matches: Report['matches']; hold: number}) {
  const [cohort, setCohort] = useState<Cohort>('market_matched');
  const rows = matches[cohort];
  return <section>
    <h3>Similar cases</h3>
    <p className="muted">Same stock and a similar signed score. Stock returns run from the next open to the open
      {' '}{hold} trading days later, before costs. Gap closure is measured separately through the exit close.</p>
    <div className="table-wrap"><table><thead><tr>
      <th scope="col">Match criteria</th><th scope="col">Cases</th><th scope="col">Average stock return</th><th scope="col">Gap moved closer</th>
    </tr></thead><tbody>{(['market_matched', 'divergence_only'] as const).map(key => {
      const sample = matches[key];
      const comparable = sample.filter(row => row.gap_closed !== null);
      return <tr key={key}>
        <td>{key === 'market_matched' ? 'Similar market' : 'Divergence only'}</td>
        <td>{sample.length}</td>
        <td>{formatReturn(sample.length ? sample.reduce((sum, row) => sum + row.stock_return, 0) / sample.length : null)}</td>
        <td>{comparable.length ? `${comparable.filter(row => (row.gap_closed ?? 0) > 0).length} / ${comparable.length}` : '—'}</td>
      </tr>;
    })}</tbody></table></div>
    <div className="controls" role="group" aria-label="Historical comparison">
      {(['market_matched', 'divergence_only'] as const).map(key => (
        <button type="button" key={key} className={cohort === key ? undefined : 'secondary-action'}
          aria-pressed={cohort === key} onClick={() => setCohort(key)}>
          {key === 'market_matched' ? 'Similar market' : 'Divergence only'} ({matches[key].length})
        </button>
      ))}
    </div>
    {rows.length ? <>
      {rows.length < 5 && <p className="muted">Small sample. A few outcomes can shift the average substantially.</p>}
      <div className="table-wrap"><table><thead><tr>
        <th scope="col">Signal date</th><th scope="col">Score</th><th scope="col">Universe move</th>
        <th scope="col">Stocks up</th><th scope="col">Market distance</th>
        <th scope="col">Stock return</th><th scope="col">Gap closed</th>
      </tr></thead><tbody>{rows.map(row => <tr key={row.date}>
        <td>{row.date}</td><td>{row.score.toFixed(2)}</td><td>{formatReturn(row.universe_return)}</td>
        <td>{percent(row.breadth)}</td><td>{row.market_distance?.toFixed(2) ?? '—'}</td>
        <td title={`${row.entry_date} open to ${row.exit_date} open`}>{formatReturn(row.stock_return)}</td>
        <td>{percent(row.gap_closed)}</td>
      </tr>)}</tbody></table></div>
    </> : <p>No cases cleared the similarity filters with completed outcomes by this screen date.</p>}
  </section>;
}

export function UniverseDivergence({api}: {api: string}) {
  const [scan, setScan] = useState<Scan | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!scan) return;
    const controller = new AbortController();
    const parameters = new URLSearchParams({source: scan.source});
    if (scan.as_of) parameters.set('as_of', scan.as_of);
    if (scan.ticker) parameters.set('ticker', scan.ticker);
    void (async () => {
      try {
        const response = await fetch(`${api}/v1/universe/divergence?${parameters}`, {signal: controller.signal});
        const data = await response.json();
        if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the selected date.');
        if (!controller.signal.aborted) setReport(data);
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
    setScan({source: String(inputs.get('source')), as_of: String(inputs.get('as_of'))});
  }

  const selectStock = useCallback((ticker: string) => {
    if (!report || ticker === report.selected_ticker || busy) return;
    setError('');
    setBusy(true);
    setScan({source: report.source, as_of: report.as_of, ticker});
  }, [busy, report]);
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
    {busy && <p role="status">{scan?.ticker ? `Finding matches for ${scan.ticker}…` : 'Fitting the universe and scoring stocks…'}</p>}
    {error && <p role="alert">{error}</p>}
    {report && selected && <>
      <p className="warning">{report.source === 'demo' ? 'Simulated prices with planted divergences.' :
        'Historical Yahoo data uses the current pilot membership and may have been revised.'}
        {' '}Colors show relative moves for research.</p>
      <div className="result-summary">
        <h3>Universe on {report.as_of}</h3>
        <dl className="backtest-metrics">
          <div><dt>Stocks scored</dt><dd>{report.covered} / {report.universe_size}</dd></div>
          <div><dt>Average move</dt><dd>{formatReturn(report.market.return)}</dd></div>
          <div><dt>Stocks up</dt><dd>{percent(report.market.breadth)}</dd></div>
          <div><dt>Average fit error</dt><dd>{percent(report.model_error)}</dd></div>
          <div><dt>Simple peer error</dt><dd>{percent(report.peer_error)}</dd></div>
        </dl>
        {report.model_error >= report.peer_error && <p>The factor model did not improve on the simple peer estimate over the recent comparison window.</p>}
      </div>
      <div className="universe-layout">
        <UniverseBubble points={report.points} threshold={report.flag_threshold} onSelect={selectStock}/>
        <div className="result-summary">
          <h3>Largest moves</h3>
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
        {' '}Height shows the signed divergence score. The shaded range spans ±{report.flag_threshold}.</p>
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
      <MatchEvidence key={selected.ticker} matches={report.matches} hold={report.holding_sessions}/>
      <details className="disclosure"><summary>How the score and matches work</summary>
        <p>{report.factor_count} factors fitted over the prior {report.lookback} sessions explained
          {' '}{percent(report.training_variance_explained)} of the variance in the fitting window. The fit error above compares
          {' '}{report.fit_observations.toLocaleString()} past stock-days with an equal-weight peer baseline using log returns.</p>
        <p>The expected move excludes the selected stock from the day’s factor estimate. The score scales the difference by
          that stock’s typical prior model error. Market matching compares the universe’s average daily move, five-day trend,
          share of stocks rising, and spread of returns. Opposite market directions can match when overall moves are close.</p>
      </details>
    </>}
  </>;
}
