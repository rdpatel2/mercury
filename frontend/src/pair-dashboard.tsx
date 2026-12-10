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
    <h2>Pair opportunities dashboard</h2>
    <form onSubmit={load}>
      <label>Source<select name="source">
        <option value="yahoo">Yahoo Finance</option><option value="demo">Offline demo</option>
      </select></label>
      <label>Evidence start<input type="date" name="start"/></label>
      <label>Fit window (sessions)<input type="number" name="lookback" min="20" max="504" defaultValue="120" required/></label>
      <label>Minimum correlation<input type="number" name="min_correlation" min="0" max="1" step=".01" defaultValue=".70" required/></label>
      <label>Minimum gap (SD)<input type="number" name="min_z" min=".1" step=".1" defaultValue="2" required/></label>
      <label>Estimated trading cost (%)<input type="number" name="cost_percent" min="0" max="99.99" step="any" defaultValue="0.20" required/></label>
      <button disabled={busy}>{busy ? 'Loading…' : 'Refresh dashboard'}</button>
    </form>
    <p>Leave the evidence start blank to use the trailing year.</p>
    {busy && <p role="status">Screening the latest session and replaying earlier divergences.</p>}
    {error && <p role="alert">{error}</p>}
    {result && history && <>
      <p className="warning">{result.source === 'demo' ? 'Simulated data with intentionally planted gaps.' :
        "Historical market data from Yahoo Finance. Past results use today's stock list."}</p>
      <h3>Validated BUY signals</h3>
      {result.buy_signals.length === 0
        ? <p>None as of {result.as_of}. {result.buy_status === 'validation_pending'
          ? 'BUY signals require independent validation.' : 'No validated BUY is available from the current capture.'}</p>
        : <ul>{result.buy_signals.map(signal => <li key={signal.ticker}>{signal.ticker}, {signal.entry_session} open</li>)}</ul>}
      <h3>Validated early SELL signals</h3>
      {result.sell_signals?.length ? <ul>{result.sell_signals.map(signal => <li key={signal.ticker}>
        {signal.ticker}, {signal.execution_session} open · {signal.cause.replace(/_/g, ' ')}
      </li>)}</ul> : <p>No validated early exits for tracked holdings.</p>}
      {result.scheduled_exits?.map(signal => <p key={signal.ticker}>
        Scheduled exit for {signal.ticker} on {signal.scheduled_session}.
      </p>)}
      <h3>Current exploratory candidates</h3>
      <p>{result.eligible_stocks} of {history.universe_size} stocks eligible on {result.as_of}.
        {' '}{result.qualified_pairs} pairs cleared the screen.
        {' '}Historical evidence includes gains and losses in the same pair with the same lagging stock.</p>
      {result.current_status && <p role="status">{result.current_status}</p>}
      {result.candidates.length > 0 ? <>
        {result.qualified_pairs > result.candidates.length && <p>Showing the {result.candidates.length} largest gaps.</p>}
        <div className="table-wrap"><table><thead><tr>
          <th>Lagging stock</th><th>Pair</th><th>Gap</th><th>Signed gap (SD)</th><th>Correlation</th>
          <th>Profitable / completed</th><th>Mean net return</th>
        </tr></thead><tbody>{result.candidates.map(candidate => {
          const key = candidate.left + ':' + candidate.right;
          return <tr key={key}>
            <td>{candidate.laggard}</td><td><button className="date-link" type="button"
              aria-expanded={selection === key} onClick={() => setSelection(selection === key ? '' : key)}>
              {candidate.left} / {candidate.right}</button></td>
            <td>{candidate.new_signal ? 'New' : 'Ongoing'}</td><td>{candidate.z_score.toFixed(2)}</td>
            <td>{candidate.correlation.toFixed(2)}</td>
            <td>{candidate.directional_evidence.wins} / {candidate.directional_evidence.count}</td>
            <td>{pct(candidate.directional_evidence.mean_net_return)}</td>
          </tr>;
        })}</tbody></table></div>
        {pair && <PairPlot pair={pair} threshold={history.min_z}/>}
      </> : !result.current_status && <p>No current pairs cleared both cutoffs.</p>}
      <h3>Completed historical trades</h3>
      <p>{history.profitable_trade_count} of {history.completed_trades} completed trades were profitable
        from {history.from} through {history.through}. Mean across all completed trades was {pct(history.mean_net_return)}.
        {' '}Trades entered at the next open, held five trading days, and included {(history.round_trip_cost * 100).toFixed(2)}% in costs.</p>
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
    </>}
  </>;
}
