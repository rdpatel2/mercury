import {useState, type FormEvent} from 'react';
import {PairPlot, type Pair} from './pairs';
import type {Trade} from './pair-backtest';

type Candidate = Pair & {
  directional_evidence: {count: number; wins: number; mean_net_return: number | null};
};
type Dashboard = {
  as_of: string; source: 'yahoo' | 'demo'; buy_signals: {ticker: string; entry_session?: string}[];
  buy_status: string;
  sell_signals?: {ticker: string; execution_session: string; cause: string}[];
  scheduled_exits?: {ticker: string; scheduled_session: string}[];
  eligible_stocks: number; qualified_pairs: number; current_status: string | null;
  candidates: Candidate[];
  history: {
    from: string; through: string; universe_size: number; round_trip_cost: number; min_z: number;
    completed_trades: number; profitable_trade_count: number; signals: number;
    mean_net_return: number | null; profitable_trades: Trade[]; trades: Trade[];
  };
};

const pct = (value: number | null) => value === null ? '—' : (100 * value).toFixed(2) + '%';

export function PairDashboard({api}: {api: string}) {
  const [result, setResult] = useState<Dashboard | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [selection, setSelection] = useState('');
  const [profitableOnly, setProfitableOnly] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const pair = result?.candidates.find(candidate => candidate.left + ':' + candidate.right === selection);
  const history = result?.history;
  const trades = history ? (profitableOnly ? history.profitable_trades : history.trades) : [];

  async function load(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, key) => {
      if (typeof value !== 'string' || !value) return;
      if (key === 'cost_percent') query.set('cost_bps', String(Number(value) * 100));
      else query.set(key, value);
    });
    setBusy(true);
    setError('');
    setResult(null);
    setSelection('');
    setShowMore(false);
    try {
      const response = await fetch(api + '/v1/pairs/dashboard?' + query);
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the dashboard settings.');
      if (!Array.isArray(data.candidates)) throw new Error('The API returned an unexpected dashboard response.');
      setResult(data);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The dashboard could not load.');
    } finally {
      setBusy(false);
    }
  }

  return <>
    <h2>Signals dashboard</h2>
    <form onSubmit={load}>
      <label>Source<select name="source">
        <option value="yahoo">Yahoo Finance</option><option value="demo">Offline demo</option>
      </select></label>
      <label>Evidence start (optional)<input type="date" name="start"/></label>
      <button disabled={busy}>{busy ? 'Loading…' : 'Refresh dashboard'}</button>
      <details onInvalid={event => {event.currentTarget.open = true;}}>
        <summary>Advanced settings</summary>
        <div className="controls advanced-controls">
          <label>Fit window (sessions)<input type="number" name="lookback" min="20" max="504" defaultValue="120" required/></label>
          <label>Minimum correlation<input type="number" name="min_correlation" min="0" max="1" step=".01" defaultValue=".70" required/></label>
          <label>Minimum gap (SD)<input type="number" name="min_z" min=".1" step=".1" defaultValue="2" required/></label>
          <label>Estimated trading cost (%)<input type="number" name="cost_percent" min="0" max="99.99" step="any" defaultValue="0.20" required/></label>
        </div>
      </details>
    </form>
    <p>Leave the evidence start blank to use the trailing year.</p>
    {busy && <p role="status">Screening the latest session and replaying earlier divergences.</p>}
    {error && <p role="alert">{error}</p>}
    {result && history && <>
      <p className="warning">{result.source === 'demo' ? 'Simulated data with intentionally planted gaps.' :
        "Historical market data from Yahoo Finance. Past results use today's stock list."}</p>
      <div className="result-summary">
        <h3>Validated signals <span className="muted">· {result.as_of}</span></h3>
        <dl className="backtest-metrics">
          <div><dt>BUY signals</dt><dd>{result.buy_signals.length}</dd></div>
          <div><dt>Early SELL signals</dt><dd>{result.sell_signals?.length ?? 0}</dd></div>
          <div><dt>Scheduled exits</dt><dd>{result.scheduled_exits?.length ?? 0}</dd></div>
        </dl>
        {result.buy_status === 'validation_pending' && <p className="muted">BUY signals require independent validation.</p>}
        {result.buy_signals.map(signal => <p key={signal.ticker}>BUY {signal.ticker} · {signal.entry_session} open</p>)}
        {result.sell_signals?.map(signal => <p key={signal.ticker}>
          Early SELL {signal.ticker} · {signal.execution_session} open · {signal.cause.replace(/_/g, ' ')}
        </p>)}
        {result.scheduled_exits?.map(signal => <p key={signal.ticker}>Scheduled exit for {signal.ticker} on {signal.scheduled_session}.</p>)}
      </div>
      <div className="result-heading">
        <h3>Exploratory candidates</h3>
        <p className="muted">{result.qualified_pairs} qualified pairs · {result.eligible_stocks}/{history.universe_size} stocks eligible</p>
      </div>
      {result.current_status && <p role="status">{result.current_status}</p>}
      {result.candidates.length > 0 ? <>
        {result.qualified_pairs > result.candidates.length && <p>Showing the {result.candidates.length} largest gaps.</p>}
        <div className="table-wrap"><table><thead><tr>
          <th scope="col">Pair</th><th scope="col">Lagging stock</th><th scope="col">Gap</th>
          <th scope="col" className="numeric">Past trades won</th><th scope="col" className="numeric">Avg. net return</th>
        </tr></thead><tbody>{result.candidates.map(candidate => {
          const key = candidate.left + ':' + candidate.right;
          return <tr key={key} className={selection === key ? 'selected-row' : undefined}>
            <td><button className="date-link" type="button"
              aria-expanded={selection === key} onClick={() => setSelection(selection === key ? '' : key)}>
              {candidate.left} / {candidate.right}</button></td>
            <td>{candidate.laggard}</td><td>{candidate.new_signal ? 'New' : 'Ongoing'}</td>
            <td className="numeric">{candidate.directional_evidence.wins} / {candidate.directional_evidence.count}</td>
            <td className="numeric">{pct(candidate.directional_evidence.mean_net_return)}</td>
          </tr>;
        })}</tbody></table></div>
        {pair && <div className="result-summary">
          <p>Gap {pair.z_score.toFixed(2)} SD · Correlation {pair.correlation.toFixed(2)}</p>
          <PairPlot pair={pair} threshold={history.min_z}/>
        </div>}
      </> : !result.current_status && <p>No current pairs cleared both cutoffs.</p>}
      <div className="result-summary">
        <h3>Completed historical trades</h3>
        <p className="muted">{history.from} to {history.through} · Five trading days held · {(history.round_trip_cost * 100).toFixed(2)}% estimated cost</p>
        <dl className="backtest-metrics">
          <div><dt>Completed</dt><dd>{history.completed_trades}</dd></div>
          <div><dt>Profitable</dt><dd>{history.profitable_trade_count}</dd></div>
          <div><dt>Average return after costs</dt><dd>{pct(history.mean_net_return)}</dd></div>
        </dl>
      </div>
      <details className="disclosure"><summary>Trade history</summary>
        <label className="checkbox"><input type="checkbox" checked={profitableOnly}
          onChange={event => {setProfitableOnly(event.target.checked); setShowMore(false);}}/> Show only profitable trades</label>
        {trades.length > 0 ? <>
          <p>Showing the {showMore ? Math.min(trades.length, 100) : Math.min(trades.length, 20)} most recent
            {profitableOnly ? ' profitable trades.' : ' completed trades.'}</p>
          {trades.length > 20 && <button type="button" onClick={() => setShowMore(!showMore)}>
            {showMore ? 'Show fewer' : `Show latest ${Math.min(trades.length, 100)}`}
          </button>}
          <div className="table-wrap"><table><thead><tr>
            <th>Gap date</th><th>Pair</th><th>Bought</th><th>Signed gap (SD)</th><th>Exit</th>
            <th>Net return</th><th>SPY return</th><th>Spread narrowed</th>
          </tr></thead><tbody>{trades.slice(0, showMore ? 100 : 20).map(trade =>
            <tr key={trade.signal_date + trade.left + ':' + trade.right}>
              <td>{trade.signal_date}</td><td>{trade.left} / {trade.right}</td><td>{trade.laggard}</td>
              <td>{trade.z_score.toFixed(2)}</td><td>{trade.exit_date}</td><td>{pct(trade.net_return)}</td>
              <td>{pct(trade.spy_return)}</td>
              <td>{trade.spread_narrowed === null ? '—' : trade.spread_narrowed ? 'Yes' : 'No'}</td>
            </tr>)}</tbody></table></div>
        </> : <p>{profitableOnly ? 'No trades finished above zero after costs in this window.' : 'No completed trades in this window.'}</p>}
      </details>
    </>}
  </>;
}
