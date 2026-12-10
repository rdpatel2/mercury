import {useState, type FormEvent} from 'react';
import {ResearchChart} from './research-chart';

export type Trade = {
  signal_date: string; entry_date: string; exit_date: string; left: string; right: string;
  laggard: string; z_score: number; net_return: number; spy_return: number | null;
  spread_narrowed: boolean | null;
};
type Result = {
  from: string; through: string; hold_sessions: number; round_trip_cost: number;
  source: 'yahoo' | 'demo'; signals: number; completed_trades: number; pending: number;
  missing_entry: number; missing_exit: number; stocks_loaded: number; universe_size: number;
  max_simultaneous_completed_trades: number; mean_net_return: number | null;
  median_net_return: number | null; win_rate: number | null; mean_excess_vs_spy: number | null;
  benchmark_trade_count: number; convergence_rate: number | null; comparable_spreads: number;
  mean_holding_path: (number | null)[]; path_counts: number[]; trades: Trade[];
};

const pct = (value: number | null) => value === null ? '—' : (100 * value).toFixed(2) + '%';

export function PairBacktest({api}: {api: string}) {
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);
  async function run(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, key) => {
      if (typeof value === 'string' && value) params.set(key, value);
    });
    setBusy(true);
    setResult(null);
    setShowAll(false);
    setError('');
    try {
      const response = await fetch(api + '/v1/pairs/backtest?' + params);
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the backtest settings.');
      if (!Array.isArray(data.trades)) throw new Error('The API returned an unexpected backtest response.');
      setResult(data);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The backtest could not run.');
    } finally {
      setBusy(false);
    }
  }
  function exportResult() {
    if (!result) return;
    const blob = new Blob([JSON.stringify(result, null, 2)], {type: 'application/json'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `pair-backtest-${result.source}-${result.from}-${result.through}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <>
    <h2>Five-session pair backtest</h2>
    <p>Buy the lagging stock at the next open after a new gap and sell it five exchange sessions later.
      Each pair signal gets its own trade, including overlapping signals.</p>
    <form onSubmit={run}>
      <label>Source<select name="source">
        <option value="yahoo">Yahoo Finance</option><option value="demo">Offline demo</option>
      </select></label>
      <label>Start <input name="start" type="date"/></label>
      <label>End <input name="end" type="date"/></label>
      <label>Fit window (sessions)<input name="lookback" type="number" min="20" max="504" defaultValue="120" required/></label>
      <label>Minimum correlation<input name="min_correlation" type="number" min="0" max="1" step=".01" defaultValue=".70" required/></label>
      <label>Minimum gap (SD)<input name="min_z" type="number" min=".1" step=".1" defaultValue="2" required/></label>
      <label>Round-trip cost (bps)<input name="cost_bps" type="number" min="0" max="9999" step="any" defaultValue="20" required/></label>
      <button disabled={busy}>{busy ? 'Backtesting…' : 'Run backtest'}</button>
    </form>
    <p>Leave the dates blank to replay the last year of available data.</p>
    {busy && <p role="status">Replaying the pilot across historical sessions.</p>}
    {error && <p role="alert">{error}</p>}
    {result && <>
      <p className="warning">{result.source === 'demo' ? 'Synthetic demo with planted divergences.' :
        'Exploratory Yahoo results using current membership. Historical results are survivor-biased.'}
        {' '}Overlapping trades can share stocks and market moves. These are per-trade results.</p>
      <p>{result.from} through {result.through} · {result.stocks_loaded} of {result.universe_size} pilot histories loaded ·
        {' '}{result.completed_trades} of {result.signals} signals completed</p>
      <p>{result.pending} pending at end · {result.missing_entry} missing entry opens · {result.missing_exit} missing exit opens ·
        {' '}{result.max_simultaneous_completed_trades} maximum simultaneous completed-trade positions</p>
      <button type="button" onClick={exportResult}>Export results and settings</button>
      {result.completed_trades > 0 && <>
        <dl className="backtest-metrics">
          <div><dt>Mean net return</dt><dd>{pct(result.mean_net_return)}</dd></div>
          <div><dt>Median net return</dt><dd>{pct(result.median_net_return)}</dd></div>
          <div><dt>Profitable trades</dt><dd>{pct(result.win_rate)}</dd></div>
          <div><dt>Mean excess vs SPY ({result.benchmark_trade_count} trades)</dt><dd>{pct(result.mean_excess_vs_spy)}</dd></div>
          <div><dt>Spread narrowed ({result.comparable_spreads} trades)</dt><dd>{pct(result.convergence_rate)}</dd></div>
        </dl>
        <h3>Average return after entry</h3>
        <ResearchChart label="Average laggard return by holding session" traces={[{
          x: result.mean_holding_path.map((_, index) => index), y: result.mean_holding_path,
          customdata: result.path_counts, name: 'Mean long return', type: 'scatter', mode: 'lines+markers',
          hovertemplate: 'Session %{x} · %{y:.2%}<br>%{customdata} observed prices<extra></extra>',
        }]} layout={{xaxis: {title: 'Exchange sessions after entry open', dtick: 1},
          yaxis: {title: 'Mean trade return', tickformat: '.2%'}}}/>
        <p>Costs are included at the exit point. Missing intermediate opens are excluded from that point in the chart.</p>
        <h3>Trade ledger</h3>
        <p>Showing {showAll ? result.trades.length : Math.min(30, result.trades.length)} most recent completed trades.
          Summary figures include all completed trades.</p>
        {result.trades.length > 30 && <button type="button" onClick={() => setShowAll(!showAll)}>
          {showAll ? 'Show fewer' : `Show latest ${result.trades.length}`}
        </button>}
        <div className="table-wrap"><table><thead><tr>
          <th>Signal date</th><th>Pair</th><th>Bought</th><th>Gap (SD)</th><th>Entry open</th><th>Exit open</th>
          <th>Net return</th><th>SPY return</th><th>Spread narrowed</th>
        </tr></thead><tbody>{result.trades.slice(0, showAll ? undefined : 30).map(trade =>
          <tr key={trade.signal_date + trade.left + ':' + trade.right}>
            <td>{trade.signal_date}</td><td>{trade.left} / {trade.right}</td><td>{trade.laggard}</td>
            <td>{trade.z_score.toFixed(2)}</td><td>{trade.entry_date}</td><td>{trade.exit_date}</td>
            <td>{pct(trade.net_return)}</td><td>{pct(trade.spy_return)}</td>
            <td>{trade.spread_narrowed === null ? '—' : trade.spread_narrowed ? 'Yes' : 'No'}</td>
          </tr>)}</tbody></table></div>
      </>}
      {result.completed_trades === 0 && <p>No trades had complete entry and exit data with these settings.</p>}
    </>}
  </>;
}
