import {useEffect, useRef, useState, type FormEvent} from 'react';

type Forecast = {
  expected_net: number; expected_hold_return?: number; baseline_net: number;
  interval_95: [number, number] | null; count: number; blocks: number; effective_analogs?: number;
  analog_scope?: string;
  features: {feature: string; label: string; value: number | null; net_return_contribution: number}[];
  analogs: {signal: string; entry: string; exit: string; net_return: number; weight: number; pair?: string | null}[];
};
type Observation = {
  left: string; right: string; laggard?: string | null; ticker?: string;
  decision: string; prediction: string; forecast: Forecast | null;
  expected_gross?: number | null;
  gates: {name: string; passed: boolean; detail: string}[];
  observed_features?: Record<string, number | null>;
};
type DailyRecord = {
  as_of: string; observed_at: string; entry_window_open: boolean; stocks: number; covered_stocks: number;
  funnel: {[name: string]: number}; observations: Observation[]; exits: Observation[]; missing: string[];
  paper: {cash: number; equity: number | null; continuous: boolean;
    pending: {ticker: string; entry_session: string}[];
    positions: {[symbol: string]: {quantity: number; scheduled: string}};
    fills: {ticker: string; action: string; price: number; quantity: number; reason: string}[];
    rejected: {ticker: string; reason: string}[]};
  paper_history?: {session: string; fills: {ticker: string; action: string; price: number; quantity: number; reason: string}[]}[];
  model: string;
};
type Diagnostics = {
  development: {start: string; end: string}; pilot: Cohort; expanded: Cohort;
  dependence: {
    matched_dates: number; predictions: number; multi_prediction_dates: number; event_clusters: number;
    paired_sd: number; paired_variance: number; adjacent_date_correlation: number;
    rough_required_sessions_from_block_width: number | null;
    power: {power_at_planned_sessions: number; estimated_sessions: number | null};
  };
};
type Cohort = {
  stocks: number; sessions_with_mature_outcomes: number;
  funnel: {[key: string]: number}; first_rejection: {[key: string]: number};
  results: {[stage: string]: {
    pair_events: number; signal_dates: number; distinct_stock_dates: number;
    days_per_five_sessions: number; mean_net_return: number | null;
  }};
};

const percent = (value: number | null | undefined) => value == null ? 'Unavailable' : (value * 100).toFixed(2) + '%';
const name = (value: string) => value.replace(/_/g, ' ');
const abstentionReasons: Record<string, string> = {
  fresh_close: 'The latest prices were unavailable or the entry window had passed.',
  fit: 'There was too little usable history to estimate the price relationship.',
  correlation: 'The two stocks did not move together closely enough.',
  gap: 'The price gap was too small for this rule.',
  new_episode: 'The app is waiting for a new gap to open.',
  hedge_stability: 'The estimated relationship changed too much or could not be checked.',
  residual_reversion: 'Past gaps did not close reliably enough or there was too little data to check.',
  analog_support: 'There were too few usable past cases.',
  analog_distance: 'Past cases were too different from this one.',
  individual_recovery: 'Too few of the similar cases made money after costs.',
  net_edge: 'The estimated return after costs did not clear the minimum.',
  uncertainty: 'Past results were too uncertain to support a paper entry.',
};

function Explain({row}: {row: Observation}) {
  const forecast = row.forecast;
  const exit = !!row.ticker;
  const abstains = row.decision === 'ABSTAIN';
  const failed = row.gates.find(gate => !gate.passed);
  return <details className="disclosure">
    <summary>{row.laggard ?? row.ticker ?? 'Unresolved stock'} · {row.left}/{row.right} ·
      {' '}{abstains ? 'No paper trade' : `Experimental ${row.decision}`}
      {abstains && failed && <> · {abstentionReasons[failed.name] ?? failed.detail}</>}</summary>
    <p>Predicted direction {row.prediction.toLowerCase()} · {exit ? 'Expected benefit vs holding' : 'Expected five-session net return'}
      {' '}{percent(forecast?.expected_net)} · 95% historical block interval {forecast?.interval_95?.map(percent).join(' to ') ?? 'Unavailable'}.</p>
    {!exit && row.expected_gross != null && <p>Expected stock return before costs: {percent(row.expected_gross)}.</p>}
    {exit && forecast && <p>Expected return from continuing to hold: {percent(forecast.expected_hold_return)}.</p>}
    <div className="table-wrap"><table><thead><tr><th>Gate</th><th>Result</th><th>Evidence</th></tr></thead>
      <tbody>{row.gates.map(gate => <tr key={gate.name}><td>{name(gate.name)}</td>
        <td>{gate.passed ? 'Pass' : 'Fail'}</td><td>{gate.detail}</td></tr>)}</tbody>
    </table></div>
    {forecast ? <>
      <p>{forecast.count} completed analogs {forecast.analog_scope && `from ${forecast.analog_scope} `}
        across {forecast.blocks} historical blocks. Unweighted analog baseline {percent(forecast.baseline_net)}.</p>
      {forecast.features.length ? <div className="table-wrap"><table><thead><tr><th>Feature</th><th>Observed</th><th>Contribution to expected net return</th></tr></thead>
        <tbody>{forecast.features.map(feature => <tr key={feature.feature}><td>{feature.label}</td>
          <td>{feature.value?.toFixed(4) ?? 'Unavailable'}</td><td>{percent(feature.net_return_contribution)}</td></tr>)}</tbody>
      </table></div> : <p>Exit analogs are equally weighted. The crossing gate defines the comparison set; there are no separate feature weights.</p>}
      <p>Feature contributions show the effect of applying the distance weights in the order shown.</p>
      <div className="table-wrap"><table><thead><tr><th>Analog date</th><th>Pair</th><th>{exit ? 'Early exit' : 'Entry'}</th><th>Scheduled exit</th>
        <th>{exit ? 'Benefit vs holding' : 'Net return'}</th><th>Weight</th></tr></thead>
        <tbody>{forecast.analogs.map(analog => <tr key={analog.signal}><td>{analog.signal}</td><td>{analog.pair ?? `${row.left}/${row.right}`}</td>
          <td>{analog.entry}</td><td>{analog.exit}</td><td>{percent(analog.net_return)}</td><td>{percent(analog.weight)}</td></tr>)}</tbody>
      </table></div>
    </> : <>
      <p>Return estimate, uncertainty, and contributions are unavailable without an eligible analog sample.</p>
      {row.observed_features && <ul>{Object.entries(row.observed_features).map(([feature, value]) =>
        <li key={feature}>{name(feature)}: {value?.toFixed(4) ?? 'Unavailable'}</li>)}</ul>}
    </>}
  </details>;
}

export function PairExperimental({api, focusPaper = false}: {api: string; focusPaper?: boolean}) {
  const [record, setRecord] = useState<DailyRecord | null>(null);
  const paperHeading = useRef<HTMLHeadingElement>(null);
  const hasRecord = record !== null;
  const [diagnostics, setDiagnostics] = useState<Diagnostics | null>(null);
  const [inspected, setInspected] = useState<Observation | null>(null);
  const [error, setError] = useState('');
  const [inspectError, setInspectError] = useState('');
  async function refresh() {
    setError('');
    try {
      const response = await fetch(api + '/v1/pairs/experimental');
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? 'Could not load experimental data');
      setRecord(body);
      const research = await fetch(api + '/v1/pairs/experimental/diagnostics');
      if (research.ok) setDiagnostics(await research.json());
    } catch (failure) {setError(String(failure));}
  }
  useEffect(() => {void refresh();}, [api]);
  useEffect(() => {
    if (focusPaper && hasRecord) paperHeading.current?.focus();
  }, [focusPaper, hasRecord]);
  async function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setInspectError('');
    setInspected(null);
    const params = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, key) => {if (value) params.set(key, String(value));});
    try {
      const response = await fetch(api + '/v1/pairs/experimental/inspect?' + params);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? 'Could not inspect this pair');
      setInspected(body.observations[0]);
    } catch (failure) {setInspectError(String(failure));}
  }
  return <>
    <div className="result-heading">
      <h2>Experimental signals</h2>
      <button type="button" onClick={() => void refresh()}>Refresh experimental snapshot</button>
    </div>
    <p className="warning">These predictions are for paper trades. See the Signals dashboard for validated signals.</p>
    {error && <p role="alert">{error}</p>}
    {record && <>
      <p className="muted">{record.as_of} · {record.entry_window_open ? 'Next-open window active' : 'Archived predictions'}
        {' '}· Captured {new Date(record.observed_at).toLocaleString()}</p>
      <div className="result-summary">
        <h3 ref={paperHeading} tabIndex={-1}>Paper portfolio</h3>
        <dl className="backtest-metrics">
          <div><dt>Cash</dt><dd>${record.paper.cash.toFixed(2)}</dd></div>
          <div><dt>Equity</dt><dd>{record.paper.equity === null ? 'Unavailable' : '$' + record.paper.equity.toFixed(2)}</dd></div>
          <div><dt>Open positions</dt><dd>{Object.keys(record.paper.positions).length}</dd></div>
          <div><dt>Queued entries</dt><dd>{record.paper.pending.length}</dd></div>
        </dl>
        {record.paper.equity === null && <p className="muted">Equity is unavailable after an incomplete capture.</p>}
        {(record.paper.pending.length > 0 || Object.keys(record.paper.positions).length > 0 ||
          record.paper.fills.length > 0 || record.paper.rejected.length > 0) &&
          <ul>{record.paper.pending.map(order => <li key={'queue:' + order.ticker}>Queued BUY {order.ticker} for {order.entry_session} open.</li>)}
            {Object.entries(record.paper.positions).map(([ticker, position]) =>
              <li key={ticker}>{ticker}: {position.quantity.toFixed(3)} shares · Scheduled exit {position.scheduled}.</li>)}
            {record.paper.fills.map((fill, index) => <li key={index}>{fill.action} {fill.ticker} at ${fill.price.toFixed(2)} · {fill.reason}</li>)}
            {record.paper.rejected.map((order, index) => <li key={index}>Paper entry skipped for {order.ticker}: {order.reason}.</li>)}
          </ul>}
        {!!record.paper_history?.length && <details><summary>Recent paper fills</summary>
          <ul>{record.paper_history.flatMap(day => day.fills.map((fill, i) =>
            <li key={day.session + i}>{day.session} · {fill.action} {fill.ticker} at ${fill.price.toFixed(2)} · {fill.reason}</li>))}</ul>
        </details>}
      </div>
      <h3>Gap observations</h3>
      <p className="muted">{record.observations.length} pair observations · {record.funnel.buy_stocks} experimental BUY stocks ·
        {' '}{record.exits.filter(row => row.decision === 'SELL').length} experimental SELL stocks</p>
      {record.observations.map(row => <Explain key={row.left + ':' + row.right} row={row}/>)}
      {record.exits.map(row => <Explain key={'exit:' + row.ticker} row={row}/>)}
      <details className="disclosure"><summary>Inspect a recorded pair</summary>
        <form onSubmit={inspect}>
          <label>First stock<input name="left" required/></label><label>Second stock<input name="right" required/></label>
          <label>Session (optional)<input name="day" type="date"/></label><button>Inspect gates</button>
        </form>
        {inspectError && <p role="alert">{inspectError}</p>}
        {inspected && <><p>Inspection replays frozen data and cannot create a paper order.</p><Explain row={inspected}/></>}
      </details>
      <details className="disclosure"><summary>Coverage and model</summary>
        <p>{record.covered_stocks} of {record.stocks} stocks covered · Model {record.model}</p>
        {!!record.missing.length && <p>Missing current quotes: {record.missing.join(', ')}.</p>}
        <p>{record.funnel.possible_pairs} possible pairs → {record.funnel.covered_pairs} covered → {record.funnel.correlation} correlated
          → {record.funnel.gap} gaps → {record.funnel.new_episode} new episodes.</p>
      </details>
    </>}
    {diagnostics && <details className="disclosure">
      <summary>Development diagnostics</summary>
      <p>{diagnostics.development.start} to {diagnostics.development.end}. Historical results use current membership and revised data.</p>
      <p>{diagnostics.dependence.predictions} capital-matched predictions on {diagnostics.dependence.matched_dates} dates,
        including {diagnostics.dependence.multi_prediction_dates} dates with overlapping candidates and {diagnostics.dependence.event_clusters}
        {' '}five-session clusters. Paired return SD {percent(diagnostics.dependence.paired_sd)} · Variance {diagnostics.dependence.paired_variance.toFixed(5)}.</p>
      <p>252-session power {percent(diagnostics.dependence.power.power_at_planned_sessions)}.
        {' '}{diagnostics.dependence.power.estimated_sessions === null ? '80% was not reached in the tested range.' :
          `Estimated sessions to target ${diagnostics.dependence.power.estimated_sessions}.`}</p>
      {diagnostics.dependence.rough_required_sessions_from_block_width !== null && <p>Simple scale-up from the
        {' '}observed block interval suggests about {diagnostics.dependence.rough_required_sessions_from_block_width.toLocaleString()}
        {' '}sessions. This extrapolation is uncertain and does not set a study length.</p>}
      {([diagnostics.pilot, diagnostics.expanded]).map(cohort => <section key={cohort.stocks}>
        <h4>{cohort.stocks} stocks</h4>
        <div className="table-wrap"><table><thead><tr><th>Rule</th><th>Events</th><th>Distinct stock dates</th><th>Signal days per week</th><th>Mean net</th></tr></thead>
          <tbody>{Object.entries(cohort.results).map(([stage, outcome]) => <tr key={stage}>
            <td>{name(stage)}</td><td>{outcome.pair_events}</td><td>{outcome.distinct_stock_dates}</td>
            <td>{outcome.days_per_five_sessions.toFixed(2)}</td><td>{percent(outcome.mean_net_return)}</td>
          </tr>)}</tbody>
        </table></div>
        <details><summary>Rejection funnel</summary><ul>
          {Object.entries({...cohort.funnel, ...cohort.first_rejection}).map(([stage, count]) =>
            <li key={stage}>{name(stage)}: {count.toLocaleString()}</li>)}
        </ul></details>
      </section>)}
    </details>}
  </>;
}
