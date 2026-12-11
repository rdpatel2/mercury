import {useEffect, useState, type FormEvent} from 'react';

type Power = {
  power_at_planned_sessions: number; target_power: number; minimum_effect: number;
  estimated_sessions: number | null; development_signal_dates: number; development_predictions: number;
  required: {dates: number; predictions: number; clusters: number} | null;
};
type Metrics = {dates: number; mean: number | null; interval_95: [number, number] | null};
type Portfolio = {
  pair_total_return: number | null; early_total_return: number | null; reversal_total_return: number | null;
  diagnostics: Record<string, {
    max_drawdown: number; longest_drawdown_sessions: number; recovery_sessions_after_max_trough: number | null;
    daily_downside_deviation: number | null; relative_to_spy?: {max_drawdown: number};
  }>;
};
type Study = {
  study: {study_id: string; start: string; end: string; observation_end: string; min_dates: number;
    policy: {min_predictions: number; min_clusters: number; power: Power}};
  captured: number; signals_recorded: number; last_capture: string | null;
  review: {buy_validated: boolean; sell_validated: boolean; buy_reasons: string[]; sell_reasons: string[];
    result: {fixed_net: Metrics; fixed_edge: Metrics; fixed_spy: Metrics; early_edge: Metrics;
      portfolio: Portfolio; stressed_portfolio: Portfolio;
      early_exits: {signal_date: string; left: string; right: string; laggard: string; session: string;
        execution_session: string; cause: string; signal_equilibrium: number; fixed_equilibrium: number;
        dynamic_equilibrium: number}[]}} | null;
};
type Live = {
  as_of: string; status: string; sell_validated: boolean; tracked_cash: number;
  buy_signals: {ticker: string; entry_session: string; maximum_notional: number}[];
  sell_signals: {ticker: string; execution_session: string; cause: string; signal_equilibrium: number;
    fixed_equilibrium: number; dynamic_equilibrium: number}[];
  scheduled_exits: {ticker: string; scheduled_session: string}[];
  tracked_positions: {ticker: string; quantity: number; entry_session: string}[];
};

const percent = (value: number | null) => value === null ? '—' : (value * 100).toFixed(2) + '%';
const textReason = (reason: string) => reason.toLowerCase().replace(/_/g, ' ');
const params = (form: HTMLFormElement) => new URLSearchParams(
  Array.from(new FormData(form), ([key, value]) => [key, String(value)]),
);

function RiskTable({title, portfolio}: {title: string; portfolio: Portfolio}) {
  const end: Record<string, number | null> = {
    pair: portfolio.pair_total_return, reversal: portfolio.reversal_total_return, early: portfolio.early_total_return,
  };
  return <><h4>{title}</h4><div className="table-wrap"><table><thead><tr>
    <th>Portfolio</th><th>Net return</th><th>Max drawdown</th><th>Relative to SPY</th>
    <th>Longest drawdown</th><th>Recovery after max trough</th><th>Daily downside deviation</th>
  </tr></thead><tbody>{Object.entries(portfolio.diagnostics).map(([name, risk]) => <tr key={name}>
    <td>{name}</td><td>{percent(end[name])}</td><td>{percent(risk.max_drawdown)}</td>
    <td>{percent(risk.relative_to_spy?.max_drawdown ?? null)}</td><td>{risk.longest_drawdown_sessions} sessions</td>
    <td>{risk.recovery_sessions_after_max_trough ?? '—'}</td><td>{percent(risk.daily_downside_deviation)}</td>
  </tr>)}</tbody></table></div></>;
}

export function PairForward({api}: {api: string}) {
  const [plan, setPlan] = useState<{plan_id: string; power: Power} | null>(null);
  const [study, setStudy] = useState<Study | null>(null);
  const [live, setLive] = useState<Live | null>(null);
  const [studyId, setStudyId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const base = '/v1/pairs/forward';
  const resource = study && `${base}/${study.study.study_id}`;
  async function call<T>(path: string, method: 'GET' | 'POST', receive: (data: T) => void) {
    setBusy(true);
    setError('');
    try {
      const response = await fetch(api + path, {method});
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the submitted values.');
      receive(data);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Request failed.');
    } finally {
      setBusy(false);
    }
  }
  function receiveStudy(data: Study) {
    setStudy(data);
    setStudyId(data.study.study_id);
    setLive(null);
  }
  useEffect(() => {
    const controller = new AbortController();
    void fetch(api + '/v1/pairs/forward/active', {signal: controller.signal})
      .then(async response => {if (response.ok) receiveStudy(await response.json());}).catch(() => {});
    return () => controller.abort();
  }, [api]);

  const review = study?.review;
  return <>
    <h2>Prospective pair study</h2>
    <p>Record new signals as they happen, then review the results after the last simulated trade finishes.</p>
    <form onSubmit={event => {
      event.preventDefault();
      void call(`${base}/power?${params(event.currentTarget)}`, 'POST', setPlan);
    }}>
      <label>Yahoo development run ID<input name="run_id" required/></label>
      <button disabled={busy}>Estimate power</button>
    </form>
    {plan && <section className="result-summary">
      <h3>Power plan</h3>
      <p>Estimated 252-session power {percent(plan.power.power_at_planned_sessions)} · Target {percent(plan.power.target_power)}
        · Minimum detectable edge {percent(plan.power.minimum_effect)} · {plan.power.development_signal_dates} matched development dates.</p>
      <p>{plan.power.estimated_sessions === null ? 'The estimate did not reach the target in the tested range.' :
        `Estimated sessions to reach target: ${plan.power.estimated_sessions}.`}</p>
      {plan.power.required && <p>Sample requirements: {plan.power.required.dates} matched dates,
        {' '}{plan.power.required.predictions} predictions, and {plan.power.required.clusters} event clusters.</p>}
      {plan.power.power_at_planned_sessions < plan.power.target_power &&
        <p className="warning">The frozen 252-session design is underpowered. Experimental collection runs separately.</p>}
      <button disabled={busy || !!study || !plan.power.required || plan.power.power_at_planned_sessions < plan.power.target_power} onClick={() =>
        void call<Study['study']>(`${base}/start?plan_id=${plan.plan_id}`, 'POST',
          data => receiveStudy({study: data, captured: 0, signals_recorded: 0, last_capture: null, review: null}))}>
        Freeze prospective study
      </button>
    </section>}
    <details className="disclosure">
      <summary>Open a saved study</summary>
      <form onSubmit={event => {event.preventDefault(); void call(`${base}/${encodeURIComponent(studyId.trim())}`, 'GET', receiveStudy);}}>
        <label>Saved study ID<input value={studyId} onChange={event => setStudyId(event.target.value)} required/></label>
        <button disabled={busy}>Load study</button>
      </form>
    </details>
    {busy && <p role="status">Working…</p>}
    {error && <p role="alert">{error}</p>}
    {study && resource && <section className="result-summary">
      <h3>Study status</h3>
      <p>Enroll {study.study.start} through {study.study.end}. Last outcome session {study.study.observation_end}.
        {' '}{study.captured} sessions captured; {study.signals_recorded} gap events recorded.</p>
      <div className="controls">
        {!review && <><button disabled={busy} onClick={() => void call(resource + '/capture', 'POST', receiveStudy)}>Capture latest close</button>
          <button disabled={busy} onClick={() => void call(resource + '/review', 'POST', receiveStudy)}>Run final review</button></>}
        {review?.buy_validated && <button disabled={busy}
          onClick={() => void call(resource + '/live', 'POST', setLive)}>Capture validated signals</button>}
      </div>
      <details className="disclosure">
        <summary>Study rules</summary>
        <p>Record each completed session before the next open and review the study once after the last five-session outcome matures.</p>
        <p>{study.study.min_dates} matched dates, {study.study.policy.min_predictions} matured predictions,
          {' '}{study.study.policy.min_clusters} event clusters, and 15% maximum portfolio drawdown.</p>
      </details>
    </section>}
    {review && <section className="result-summary">
      <h3>Frozen promotion result</h3>
      <p>BUY {review.buy_validated ? 'validated' : 'withheld'} · Early SELL {review.sell_validated ? 'validated' : 'withheld'}</p>
      {!!review.buy_reasons.length && <p>BUY: {review.buy_reasons.map(textReason).join(', ')}.</p>}
      {!!review.sell_reasons.length && <p>SELL: {review.sell_reasons.map(textReason).join(', ')}.</p>}
      <div className="table-wrap"><table><thead><tr><th>Test</th><th>Dates</th><th>Mean</th><th>95% interval</th></tr></thead>
        <tbody>{([
          ['Net return', review.result.fixed_net], ['Advantage over reversal', review.result.fixed_edge],
          ['Advantage over SPY', review.result.fixed_spy], ['Early vs scheduled exit', review.result.early_edge],
        ] as const).map(([label, row]) => <tr key={label}>
          <td>{label}</td><td>{row.dates}</td><td>{percent(row.mean)}</td>
          <td>{row.interval_95?.map(percent).join(' to ') ?? '—'}</td>
        </tr>)}</tbody></table></div>
      <details className="disclosure">
        <summary>Portfolio risk</summary>
        <RiskTable title="Base cost risk" portfolio={review.result.portfolio}/>
        <RiskTable title="Double cost risk" portfolio={review.result.stressed_portfolio}/>
      </details>
      {review.result.early_exits.length > 0 && <details>
        <summary>Early exit evidence</summary>
        <div className="table-wrap"><table><thead><tr><th>Stock</th><th>Trigger</th><th>Execution</th><th>Cause</th>
          <th>Signal equilibrium</th><th>Fixed fit today</th><th>Dynamic fit today</th></tr></thead>
          <tbody>{review.result.early_exits.map(row => <tr key={row.signal_date + row.left + row.right}>
            <td>{row.laggard}</td><td>{row.session}</td><td>{row.execution_session}</td><td>{textReason(row.cause)}</td>
            <td>{row.signal_equilibrium.toFixed(2)}</td><td>{row.fixed_equilibrium.toFixed(2)}</td>
            <td>{row.dynamic_equilibrium.toFixed(2)}</td>
          </tr>)}</tbody></table></div>
      </details>}
    </section>}
    {live && resource && <section>
      <h3>Validated signals and tracked holdings</h3>
      <p>{live.as_of} · {textReason(live.status)} · Tracked cash ${live.tracked_cash.toFixed(2)}</p>
      {live.buy_signals.map(signal => <p key={signal.ticker}>BUY {signal.ticker}, {signal.entry_session} open,
        {' '}up to ${signal.maximum_notional.toFixed(2)}.</p>)}
      {live.sell_signals.map(signal => <p key={signal.ticker}>SELL {signal.ticker}, {signal.execution_session} open,
        {' '}{textReason(signal.cause)}.</p>)}
      {live.scheduled_exits.map(signal => <p key={signal.ticker}>Scheduled exit {signal.ticker} on {signal.scheduled_session}.</p>)}
      {live.tracked_positions.map(position => <p key={position.ticker}>{position.ticker}: {position.quantity} shares from {position.entry_session}.</p>)}
      <form onSubmit={(event: FormEvent<HTMLFormElement>) => {
        event.preventDefault(); void call(resource + '/positions/open?' + params(event.currentTarget), 'POST', setLive);
      }}>
        <label>BUY signal date<input name="signal_date" type="date" required/></label>
        <label>Entry fill date<input name="fill_date" type="date" required/></label>
        <label>Stock<input name="ticker" required/></label>
        <label>Shares<input name="quantity" type="number" min=".000001" step="any" required/></label>
        <label>Fill price<input name="price" type="number" min=".000001" step="any" required/></label>
        <button disabled={busy}>Record entry fill</button>
      </form>
      <form onSubmit={event => {
        event.preventDefault(); void call(resource + '/positions/close?' + params(event.currentTarget), 'POST', setLive);
      }}>
        <label>Original BUY signal date<input name="signal_date" type="date" required/></label>
        <label>Stock<input name="ticker" required/></label>
        <label>Shares sold<input name="quantity" type="number" min=".000001" step="any" required/></label>
        <label>Fill price<input name="price" type="number" min=".000001" step="any" required/></label>
        <label>Cash distributions<input name="cash_distributions" type="number" min="0" step="any" defaultValue={0}/></label>
        <button disabled={busy}>Record exit fill</button>
      </form>
    </section>}
  </>;
}
