import {useEffect, useRef, useState, type FormEvent} from 'react';
import {ResearchChart} from './research-chart';
import {formatReturn, PairEvidenceCard, type PairEvidence} from './pair-evidence';

type TradeReplay = {
  signal_date: string; entry_date: string; exit_date: string;
  entry_price: number | null; exit_price: number | null;
  net_return: number | null; spy_return: number | null;
  status: 'completed' | 'pending_entry' | 'pending_exit' | 'missing_entry' | 'missing_exit';
};

export type Pair = {
  left: string; right: string; left_sector: string; right_sector: string; laggard: string;
  z_score: number; hedge_ratio: number; correlation: number;
  history: {count: number; convergence_rate: number | null; net_profit_rate: number | null; mean_net_return: number | null};
  evidence?: PairEvidence;
  gap_start_date?: string;
  gap_trade?: TradeReplay;
  screen_date_trade?: TradeReplay;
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
const replayStatus = {
  pending_entry: 'The scheduled entry session has yet to finish.',
  pending_exit: 'The scheduled exit session has yet to finish.',
  missing_entry: 'The opening price for the scheduled entry is unavailable.',
  missing_exit: 'The opening price for the scheduled exit is unavailable.',
};
const price = (value: number | null) => value === null ? '' : ' at $' + value.toFixed(2);

function PairTradeReplay({pair, gapTrade, horizon, cost}: {
  pair: Pair; gapTrade: TradeReplay; horizon: number; cost: number;
}) {
  const [fromScreenDate, setFromScreenDate] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {heading.current?.focus();}, []);
  const trade = (fromScreenDate && pair.screen_date_trade) || gapTrade;
  return <section className="evidence-card">
    <h3 ref={heading} tabIndex={-1}>Trade replay · {pair.left} / {pair.right}</h3>
    {pair.screen_date_trade && <div className="controls" role="group" aria-label="Replay start">
      <button type="button" aria-pressed={!fromScreenDate} onClick={() => setFromScreenDate(false)}>From gap start</button>
      <button type="button" aria-pressed={fromScreenDate} onClick={() => setFromScreenDate(true)}>From screen date</button>
    </div>}
    <p className="muted">{fromScreenDate ? 'Hypothetical signal' : 'Gap start'} {trade.signal_date} · Buy {pair.laggard} ·
      {' '}{horizon} {horizon === 1 ? 'trading day' : 'trading days'} held</p>
    <dl className="backtest-metrics">
      <div><dt>Entry open</dt><dd>{trade.entry_date}{price(trade.entry_price)}</dd></div>
      <div><dt>Exit open</dt><dd>{trade.exit_date}{price(trade.exit_price)}</dd></div>
      {trade.status === 'completed' && <>
        <div><dt>{pair.laggard} after costs</dt><dd>{formatReturn(trade.net_return)}</dd></div>
        <div><dt>SPY before costs</dt><dd>{formatReturn(trade.spy_return)}</dd></div>
      </>}
    </dl>
    {trade.status !== 'completed' && <p role="status">{replayStatus[trade.status]}</p>}
    <p className="muted">Estimated opening prices · {(cost * 100).toFixed(2)}% estimated cost · May include sessions after the screen date</p>
  </section>;
}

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
    <p>Dates run newest to oldest. Both stocks are scaled to 100 on the oldest shared date. The gap uses the relationship
      fitted through the prior session, and dashed lines show the screen thresholds.</p>
  </section>;
}

export function PairScreen({api}: {api: string}) {
  const [result, setResult] = useState<Screen | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [selectedPair, setSelectedPair] = useState('');
  const [showReplay, setShowReplay] = useState(false);
  const [showCharts, setShowCharts] = useState(false);
  const selected = result?.pairs.find(pair => pair.left + ':' + pair.right === selectedPair) ?? result?.pairs[0];
  function selectPair(pair: Pair, replay: boolean) {
    if (pair !== selected) setShowCharts(false);
    setSelectedPair(pair.left + ':' + pair.right);
    setShowReplay(replay);
  }
  async function scan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const parameters = new URLSearchParams({include_evidence: 'true'});
    new FormData(event.currentTarget).forEach((value, name) => {
      if (typeof value === 'string' && value) parameters.set(name, value);
    });
    setBusy(true);
    setResult(null);
    setSelectedPair('');
    setShowReplay(false);
    setShowCharts(false);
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
    <h2>Pair screen</h2>
    <p>Find stocks that have fallen behind a peer and see what happened after similar gaps.</p>
    <form onSubmit={scan}>
      <label>Source<select name="source">
        <option value="yahoo">Yahoo Finance</option><option value="demo">Simulated data</option>
      </select></label>
      <label>Screen date (optional)<input type="date" name="as_of"/></label>
      <label>Trading days held<select name="horizon" defaultValue="5">
        {[1, 5, 10, 20].map(h => <option key={h} value={h}>{h}</option>)}
      </select></label>
      <button disabled={busy}>{busy ? 'Screening…' : 'Screen pairs'}</button>
      <details onInvalid={event => {event.currentTarget.open = true;}}>
        <summary>Advanced settings</summary>
        <div className="controls advanced-controls">
          <label>Fit window (sessions)<input name="lookback" type="number" min="20" max="504" defaultValue="120" required/></label>
          <label>Minimum correlation<input name="min_correlation" type="number" min="0" max="1" step=".01" defaultValue=".70" required/></label>
          <label>Minimum gap (standard deviations)<input name="min_z" type="number" min=".1" step=".1" defaultValue="2" required/></label>
        </div>
      </details>
    </form>
    {busy && <p role="status">Loading pilot histories and ranking pairs. The first Yahoo scan can take a minute or more.</p>}
    {error && <p role="alert">{error}</p>}
    {result && <>
      <p className="warning">{result.source === 'demo' ? 'Simulated data with an intentionally planted gap.' :
        "Historical market data from Yahoo Finance. Past results use today's stock list."}
        {' '}The screen identifies research candidates. Historical outcomes use estimated adjusted opens.</p>
      <div className="result-heading">
        <h3>Screened pairs <span className="muted">· {result.as_of}</span></h3>
        <p className="muted">{result.pairs.length} shown · {result.qualified_pairs} qualified</p>
      </div>
      {result.pairs.length === 0 ? <p>No pairs met both thresholds for this session.</p> : <>
        <div className="table-wrap"><table aria-label="Screened pairs ranked by gap size"><thead><tr>
          <th scope="col">Pair</th><th scope="col">Lagging stock</th><th scope="col">Gap start date</th>
          <th scope="col" className="numeric">Past outcomes</th>
        </tr></thead><tbody>{result.pairs.map(pair =>
          <tr key={pair.left + ':' + pair.right} className={pair === selected ? 'selected-row' : undefined}>
            <td><button className="date-link" type="button"
              aria-pressed={pair === selected} onClick={() => selectPair(pair, false)}>
              {pair.left} / {pair.right}</button></td>
            <td>{pair.laggard}</td><td>{pair.gap_start_date ?? '—'}{pair.gap_trade && <><br/>
              <button className="date-link" type="button" aria-label={`Backtest this trade for ${pair.left} / ${pair.right}`}
                onClick={() => selectPair(pair, true)}>Backtest this trade</button>
            </>}</td>
            <td className="numeric">{pair.history.count} cases<br/>
              <small>{pair.history.mean_net_return === null ? 'Avg. unavailable' :
                `${formatReturn(pair.history.mean_net_return)} avg.`}</small></td>
          </tr>)}</tbody></table></div>
        {selected && <section aria-label={`Evidence for ${selected.left} and ${selected.right}`}>
          {showReplay && selected.gap_trade && <PairTradeReplay key={selected.left + ':' + selected.right}
            pair={selected} gapTrade={selected.gap_trade} horizon={result.horizon} cost={result.round_trip_cost}/>}
          {selected.evidence && result.evidence_from &&
            <PairEvidenceCard title={`Similar cases · ${selected.left} / ${selected.right}`}
              evidence={selected.evidence} from={result.evidence_from} through={result.as_of}
              horizon={result.horizon} cost={result.round_trip_cost}/>}
          <button className="secondary-action" type="button" aria-expanded={showCharts}
            onClick={() => setShowCharts(!showCharts)}>{showCharts ? 'Hide' : 'Show'} charts and pair statistics</button>
          {showCharts && <div className="result-summary">
            <p>{selected.left_sector} / {selected.right_sector} · Gap {selected.z_score.toFixed(2)} SD ·
              {' '}Correlation {selected.correlation.toFixed(2)} · Hedge ratio {selected.hedge_ratio.toFixed(2)}</p>
            <p>Spread narrowed in {percent(selected.history.convergence_rate)} of past cases ·
              {' '}Lagging stock profitable in {percent(selected.history.net_profit_rate)}</p>
            <PairPlot pair={selected} threshold={result.min_z}/>
          </div>}
        </section>}
      </>}
      <details className="disclosure"><summary>Screen coverage</summary>
        <p>{result.eligible_stocks} of {result.universe_size} stocks eligible ·
          {' '}{result.correlated_pairs} pairs met the correlation cutoff.</p>
        {result.excluded_tickers.length > 0 && <p>Excluded stocks: {result.excluded_tickers.join(', ')}.</p>}
        {result.unavailable_tickers.length > 0 && <p>Price histories unavailable: {result.unavailable_tickers.join(', ')}.</p>}
      </details>
    </>}
  </>;
}
