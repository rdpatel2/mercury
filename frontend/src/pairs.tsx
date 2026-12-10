import {useState, type FormEvent} from 'react';
import {ResearchChart} from './research-chart';
import {PairEvidenceCard, type PairEvidence} from './pair-evidence';

export type Pair = {
  left: string; right: string; left_sector: string; right_sector: string; laggard: string;
  z_score: number; hedge_ratio: number; correlation: number;
  history: {count: number; convergence_rate: number | null; net_profit_rate: number | null; mean_net_return: number | null};
  evidence?: PairEvidence;
  chart?: {date: string; left: number | null; right: number | null; z: number | null}[];
  new_signal: boolean;
};
type Screen = {
  as_of: string; source: 'demo' | 'yahoo'; pairs: Pair[]; horizon: number;
  universe_size: number; eligible_stocks: number; correlated_pairs: number; qualified_pairs: number;
  excluded_tickers: string[]; unavailable_tickers: string[]; holdings_date: string;
  min_z: number;
  evidence_from?: string;
  round_trip_cost: number;
};
const percent = (value: number | null) => value === null ? '—' : (100 * value).toFixed(1) + '%';

export function PairPlot({pair, threshold}: {pair: Pair; threshold: number}) {
  const points = pair.chart ?? [];
  if (!points.length) return null;
  const x = points.map(point => point.date);
  const y = points.map(point => point.z);
  return <section aria-label="Selected pair charts">
    <h3>{pair.left} / {pair.right}</h3>
    <ResearchChart label="Pair adjusted closes rebased to 100" traces={[
      {x, y: points.map(point => point.left), type: 'scatter', mode: 'lines', name: pair.left},
      {x, y: points.map(point => point.right), type: 'scatter', mode: 'lines', name: pair.right},
    ]} layout={{yaxis: {title: 'Adjusted closes (rebased to 100)'}, xaxis: {type: 'date'}}}/>
    <ResearchChart label="Rolling standardized pair gap" traces={[
      {x, y, type: 'scatter', mode: 'lines', name: 'Signed regression gap'},
      {x: x.slice(-1), y: y.slice(-1), type: 'scatter', mode: 'markers', name: 'Selected session',
        marker: {size: 9, color: '#a64227'}},
    ]} layout={{yaxis: {title: 'Gap (standard deviations)', zeroline: true}, xaxis: {type: 'date'},
      shapes: [-threshold, threshold].map(level => ({
        type: 'line', xref: 'paper', x0: 0, x1: 1, y0: level, y1: level,
        line: {color: '#a64227', width: 1, dash: 'dash'},
      }))}}/>
    <p>The gap is measured against the relationship fitted through the prior session. Dashed lines show the screen thresholds.</p>
  </section>;
}

export function PairScreen({api}: {api: string}) {
  const [result, setResult] = useState<Screen | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [selectedPair, setSelectedPair] = useState('');
  const selected = result?.pairs.find(pair => pair.left + ':' + pair.right === selectedPair) ?? result?.pairs[0];
  async function scan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const parameters = new URLSearchParams({include_evidence: 'true'});
    new FormData(event.currentTarget).forEach((value, name) => {
      if (typeof value === 'string' && value) parameters.set(name, value);
    });
    setBusy(true);
    setResult(null);
    setSelectedPair('');
    setError('');
    try {
      const response = await fetch(api + '/v1/pairs?' + parameters);
      const payload = await response.json();
      if (!response.ok) throw new Error(typeof payload.detail === 'string' ? payload.detail : 'Check the screen inputs.');
      if (!Array.isArray(payload.pairs)) throw new Error('The API returned an unexpected screen response.');
      setResult(payload);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The pair screen could not run.');
    } finally {
      setBusy(false);
    }
  }
  return <>
    <h2>Pilot pair screen</h2>
    <p>Find correlated stocks with unusual gaps and see what happened when past gaps of the same direction appeared.</p>
    <form onSubmit={scan}>
      <label>Source<select name="source">
        <option value="yahoo">Yahoo Finance</option><option value="demo">Simulated data</option>
      </select></label>
      <label>Screen date (optional)<input type="date" name="as_of"/></label>
      <label>Trading days held<select name="horizon" defaultValue="5">
        {[1, 5, 10, 20].map(h => <option key={h} value={h}>{h}</option>)}
      </select></label>
      <details onInvalid={event => {event.currentTarget.open = true;}}>
        <summary>Advanced</summary>
        <div className="controls advanced-controls">
          <label>Fit window (sessions)<input name="lookback" type="number" min="20" max="504" defaultValue="120" required/></label>
          <label>Minimum correlation<input name="min_correlation" type="number" min="0" max="1" step=".01" defaultValue=".70" required/></label>
          <label>Minimum gap (standard deviations)<input name="min_z" type="number" min=".1" step=".1" defaultValue="2" required/></label>
        </div>
      </details>
      <button disabled={busy}>{busy ? 'Screening…' : 'Screen pairs'}</button>
    </form>
    {busy && <p role="status">Loading pilot histories and ranking pairs. The first Yahoo scan can take a minute or more.</p>}
    {error && <p role="alert">{error}</p>}
    {result && <>
      <p className="warning">{result.source === 'demo' ? 'Simulated data with an intentionally planted gap.' :
        "Historical market data from Yahoo Finance. Past results use today's stock list."}
        {' '}The screen identifies research candidates. Historical outcomes use estimated adjusted opens.</p>
      <p>{result.as_of} · {result.eligible_stocks} of {result.universe_size} pilot stocks eligible ·
        {' '}{result.correlated_pairs} pairs met the correlation cutoff · {result.qualified_pairs} met the gap cutoff.</p>
      {result.excluded_tickers.length > 0 && <details><summary>Excluded stocks ({result.excluded_tickers.length})</summary>
        <p>{result.excluded_tickers.join(', ')}</p>
        {result.unavailable_tickers.length > 0 && <p>Histories unavailable from source: {result.unavailable_tickers.join(', ')}</p>}
      </details>}
      {result.pairs.length === 0 ? <p>No pairs met both thresholds for this session.</p> : <>
        <p>Ranked by gap size. Select a pair to see what happened after similar gaps.</p>
        <div className="table-wrap"><table><thead><tr>
          <th>Pair and sectors</th><th>Lagging stock</th><th>Signed gap (SD)</th><th>Return correlation</th><th>Hedge ratio</th>
          <th>Past events</th><th>Spread narrowed</th><th>Long leg profitable</th><th>Mean net long return</th>
        </tr></thead><tbody>{result.pairs.map(pair =>
          <tr key={pair.left + ':' + pair.right}>
            <td><button className="date-link" type="button"
              aria-pressed={pair === selected} onClick={() => setSelectedPair(pair.left + ':' + pair.right)}>
              {pair.left} / {pair.right}</button><br/><small>{pair.left_sector} / {pair.right_sector}</small></td>
            <td>{pair.laggard}</td><td>{pair.z_score.toFixed(2)}</td><td>{pair.correlation.toFixed(2)}</td>
            <td>{pair.hedge_ratio.toFixed(2)}</td><td>{pair.history.count}</td>
            <td>{percent(pair.history.convergence_rate)}</td><td>{percent(pair.history.net_profit_rate)}</td>
            <td>{percent(pair.history.mean_net_return)}</td>
          </tr>)}</tbody></table></div>
        {selected && <section aria-label={`Evidence for ${selected.left} and ${selected.right}`}>
          {selected.evidence && result.evidence_from && <>
            <h3>{selected.laggard} · compared with {selected.laggard === selected.left ? selected.right : selected.left}</h3>
            <p>Earlier gaps for this pair with the same stock falling behind.</p>
            <PairEvidenceCard evidence={selected.evidence} from={result.evidence_from} through={result.as_of}
              horizon={result.horizon} cost={result.round_trip_cost}/>
          </>}
          <PairPlot pair={selected} threshold={result.min_z}/>
        </section>}
      </>}
    </>}
  </>;
}
