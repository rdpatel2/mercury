import {useEffect, useMemo, useState, type FormEvent} from 'react';
import {formatReturn} from './pair-evidence';
import {ResearchChart} from './research-chart';

type Session = {session: string; observed_at: string; eligible: number; excluded: number};
type Ledger = {holdings_date: string | null; members: number; sessions: Session[]};
type Metrics = {total_return: number | null; drawdown: number | null; turnover: number; limit_breach_days: number};
type Trade = {
  signal: string; entry: string; exit: string; ticker: string; reversal_ticker: string; sector: string;
  score: number; reversal_return: number; sector_benchmark: string | null; status: 'open' | 'closed';
  divergence_net: number | null; reversal_net: number | null; benchmark_net: number | null;
};
type Replay = {
  source: 'demo' | 'yahoo'; start: string; end: string; replayed_through: string | null;
  rule: {holding_sessions: number; reversal_sessions: number; minimum_laggard_score: number;
    risk_limits: {initial_capital: number; maximum_positions: number; entry_fraction: number;
      maximum_position_fraction: number; maximum_sector_fraction: number}};
  round_trip_cost: number; divergence: Metrics; reversal: Metrics;
  curve: {session: string; divergence: number; reversal: number}[];
  stopped: {session: string; reason: string; tickers?: string[]} | null;
  closed: number; open: number; blocked: number; mean_sector_excess: number | null;
  benchmark_coverage: number; trades: Trade[];
};

async function read<T>(url: string, method = 'GET'): Promise<T> {
  const response = await fetch(url, {method});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The request failed.');
  return data;
}

function ReplayResults({result}: {result: Replay}) {
  const traces = useMemo(() => (['divergence', 'reversal'] as const).map((key, i) => ({
    type: 'scatter', mode: 'lines', name: i === 0 ? 'Universe divergence' : 'Price reversal',
    x: result.curve.map(day => day.session),
    y: result.curve.map(day => day[key] / result.rule.risk_limits.initial_capital - 1),
    line: {color: i === 0 ? '#166a89' : '#9a512e', dash: i === 0 ? 'solid' : 'dash'},
    hovertemplate: '%{x}<br>%{y:+.2%}<extra>%{fullData.name}</extra>',
  })), [result]);
  const layout = useMemo(() => ({xaxis: {type: 'date'}, yaxis: {tickformat: '.1%', title: 'Net return'}}), []);
  return <section>
    <div className="result-summary">
      <h3>{result.source === 'demo' ? 'Simulated replay' : 'Captured replay'}</h3>
      <p>{result.start} to {result.end} · {(result.round_trip_cost * 10_000).toLocaleString()} bps round trip</p>
      {result.stopped && <p className="warning">Replay stopped on {result.stopped.session}. {result.stopped.reason}
        {result.stopped.tickers?.length ? ` for ${result.stopped.tickers.join(', ')}` : ''}.
        {result.replayed_through && ` Results end on ${result.replayed_through}.`}</p>}
      <p>{result.closed} closed, {result.open} open, {result.blocked} blocked by funding, position limits, or missing entry quotes.</p>
      {!result.closed && <p>There are no completed matched trades in this range.</p>}
      <div className="table-wrap"><table><thead><tr>
        <th scope="col">Portfolio</th><th scope="col">Net return</th><th scope="col">Max drawdown</th>
        <th scope="col">Turnover</th><th scope="col">Limit breach days</th>
      </tr></thead><tbody>{(['divergence', 'reversal'] as const).map(key => <tr key={key}>
        <th scope="row">{key === 'divergence' ? 'Universe divergence' : 'Price reversal'}</th>
        <td>{formatReturn(result[key].total_return)}</td><td>{formatReturn(result[key].drawdown)}</td>
        <td>{result[key].turnover.toFixed(2)} ×</td><td>{result[key].limit_breach_days}</td>
      </tr>)}</tbody></table></div>
      {result.benchmark_coverage > 0 && <p>Divergence averaged {formatReturn(result.mean_sector_excess)} above its sector ETF
        {' '}over {result.benchmark_coverage} of {result.closed} closed trades with complete benchmark data.</p>}
    </div>
    {result.curve.length > 1 && <ResearchChart label="Cumulative net portfolio returns, newest date first" traces={traces} layout={layout}/>}
    <details className="disclosure"><summary>Replay rules</summary>
      <p>On a signal day, divergence ranks stocks with a score of {result.rule.minimum_laggard_score} or lower.
        Reversal ranks the same sector’s eligible stocks by their weakest {result.rule.reversal_sessions}-session return.
        Both portfolios enter at the next open and schedule exits {result.rule.holding_sessions} sessions later.
        Each allocation goes ahead only when both portfolios can fund it.</p>
      <p>Both portfolios start at ${result.rule.risk_limits.initial_capital.toLocaleString()}, target
        {' '}{result.rule.risk_limits.entry_fraction * 100}% per entry, and cap exposure at
        {' '}{result.rule.risk_limits.maximum_position_fraction * 100}% per stock and
        {' '}{result.rule.risk_limits.maximum_sector_fraction * 100}% per sector across at most
        {' '}{result.rule.risk_limits.maximum_positions} open positions. Open positions are marked at the last replayed close.</p>
    </details>
    {result.trades.length > 0 && <details className="disclosure"><summary>Matched trade history ({result.trades.length})</summary>
      <div className="table-wrap"><table><thead><tr>
        <th scope="col">Signal</th><th scope="col">Entry</th><th scope="col">Scheduled exit</th>
        <th scope="col">Divergence stock</th><th scope="col">Score</th><th scope="col">Net</th>
        <th scope="col">Reversal stock</th><th scope="col">Net</th><th scope="col">Sector ETF net</th>
      </tr></thead><tbody>{result.trades.map(t => <tr key={t.entry + ':' + t.ticker}>
        <td>{t.signal}</td><td>{t.entry}</td><td>{t.exit}{t.status === 'open' && ' (open)'}</td>
        <td>{t.ticker}</td><td>{t.score.toFixed(2)}</td><td>{formatReturn(t.divergence_net)}</td>
        <td>{t.reversal_ticker}</td><td>{formatReturn(t.reversal_net)}</td>
        <td>{t.sector_benchmark ?? '—'} {t.benchmark_net !== null && formatReturn(t.benchmark_net)}</td>
      </tr>)}</tbody></table></div>
    </details>}
  </section>;
}

export function UniverseReplay({api}: {api: string}) {
  const [ledger, setLedger] = useState<Ledger | null>(null);
  const [source, setSource] = useState<'demo' | 'yahoo'>('yahoo');
  const [result, setResult] = useState<Replay | null>(null);
  const [busy, setBusy] = useState<'capture' | 'replay' | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const url = `${api}/v1/universe/ledger`;
  useEffect(() => {void read<Ledger>(url).then(setLedger).catch(e => setError(e.message));}, [url]);
  const latest = ledger?.sessions[0];
  const earliest = ledger?.sessions[ledger.sessions.length - 1];

  async function capture() {
    setBusy('capture');
    setNotice('');
    setError('');
    try {
      const row = await read<Session>(url, 'POST');
      setLedger(await read<Ledger>(url));
      setNotice(`Saved capture for ${row.session} with ${row.eligible} eligible stocks.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function replay(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy('replay');
    setError('');
    setResult(null);
    const params = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, key) => {if (value) params.set(key, String(value));});
    try {
      setResult(await read<Replay>(`${api}/v1/universe/replay?${params}`));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return <>
    <h2>Universe replay</h2>
    <p>Compare two ways to pick laggards with the same capital limits and trading costs.</p>
    <section className="result-summary">
      <h3>Daily signal ledger</h3>
      {latest ? <p>{ledger?.sessions.length} captured {ledger?.sessions.length === 1 ? 'session' : 'sessions'}.
        {' '}Latest {latest.session} · {latest.eligible} / {ledger?.members} stocks eligible.</p>
        : <p>{ledger ? 'No sessions captured yet.' : 'Loading ledger…'}</p>}
      <button type="button" className="secondary-action" disabled={busy !== null}
        onClick={() => void capture()}>Capture latest session</button>
      <p className="muted">Capture after the close and before the next scheduled open.</p>
      {latest && <details className="disclosure"><summary>Captured sessions</summary>
        <div className="table-wrap"><table><thead><tr>
          <th scope="col">Session</th><th scope="col">Observed at (UTC)</th><th scope="col">Eligible stocks</th>
          <th scope="col">Excluded symbols</th><th scope="col">Record</th>
        </tr></thead><tbody>{ledger?.sessions.map(row => <tr key={row.session}>
          <td>{row.session}</td><td>{row.observed_at.slice(0, 19).replace('T', ' ')}</td>
          <td>{row.eligible}</td><td>{row.excluded}</td>
          <td><a href={`${url}/${row.session}`} target="_blank" rel="noreferrer">View JSON</a></td>
        </tr>)}</tbody></table></div>
      </details>}
    </section>
    <form onSubmit={replay}>
      <label>Replay data<select name="source" value={source} disabled={busy !== null}
        onChange={e => {setSource(e.target.value as typeof source); setResult(null); setError('');}}>
        <option value="yahoo">Captured Yahoo ledger</option><option value="demo">Simulated example</option>
      </select></label>
      <label>From<input name="start" type="date" key={source + '-start'}
        min={source === 'yahoo' ? earliest?.session : undefined} max={source === 'yahoo' ? latest?.session : undefined}/></label>
      <label>Through<input name="end" type="date" key={source + '-end'}
        min={source === 'yahoo' ? earliest?.session : undefined} max={source === 'yahoo' ? latest?.session : undefined}/></label>
      <label>Round-trip cost (bps)<input name="cost_bps" type="number" min="0" max="9999" step="any" defaultValue="20" required/></label>
      <button disabled={busy !== null || (source === 'yahoo' && !latest)}>Run replay</button>
    </form>
    {busy && <p role="status">{busy === 'capture' ? 'Fetching completed prices and scoring the universe…' : 'Replaying matched allocations…'}</p>}
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error}</p>}
    {result && <ReplayResults result={result}/>}
  </>;
}
