import {useState, type FormEvent} from 'react';

type Comparison = {
  matched_dates: number; pair_mean: number | null; baseline_mean: number | null;
  mean_difference: number | null; block_interval_95: [number, number] | null;
};
type Fold = {
  start: string; end: string; signals: number; completed_trades: number; pending: number;
  missing_entry: number; missing_exit: number; signal_dates: number; mean_net_return: number | null;
  win_rate: number | null; reversal_comparison: Comparison; spy_comparison: Comparison;
  cost_stress: Record<string, number | null>;
  monthly?: {month: string; signal_dates: number; completed_trades: number; mean_date_net_return: number}[];
};
type Run = {
  run_id: string; source: 'yahoo' | 'demo'; rule: {lookback: number; min_correlation: number; min_z: number; cost: number};
  folds: Record<'development' | 'validation' | 'test', {start: string; end: string}>;
  diagnostics: {development: Fold; validation: Fold}; held_out: (Fold & {revealed_at: string}) | null;
  unavailable_tickers: string[];
};
const pct = (value: number | null) => value === null ? '—' : (100 * value).toFixed(2) + '%';

function StudyFold({name, fold}: {name: string; fold: Fold}) {
  return <section className="result-summary">
    <h3>{name}</h3>
    <p>{fold.start} through {fold.end} · {fold.completed_trades} completed trades across {fold.signal_dates} dates
      · {fold.pending} not mature by cutoff · {fold.missing_entry + fold.missing_exit} missing execution prices</p>
    <p>Mean net per trade {pct(fold.mean_net_return)} · Profitable trades {pct(fold.win_rate)}</p>
    <div className="table-wrap"><table>
      <thead><tr><th>Comparison</th><th>Matched dates</th><th>Pair mean</th><th>Baseline mean</th>
        <th>Pair minus baseline</th><th>95% block interval</th></tr></thead>
      <tbody>{([
        ['Five-session price-drop reversal', fold.reversal_comparison],
        ['SPY', fold.spy_comparison],
      ] as const).map(([label, stats]) => <tr key={label}>
        <td>{label}</td><td>{stats.matched_dates}</td><td>{pct(stats.pair_mean)}</td><td>{pct(stats.baseline_mean)}</td>
        <td>{pct(stats.mean_difference)}</td><td>{stats.block_interval_95
          ? stats.block_interval_95.map(pct).join(' to ') : 'Insufficient dates'}</td>
      </tr>)}</tbody>
    </table></div>
    <details className="disclosure">
      <summary>Costs and monthly results</summary>
      <p>Mean per trade under cost stress: {Object.entries(fold.cost_stress)
        .map(([cost, value]) => `${cost} bps ${pct(value)}`).join(' · ')}</p>
      {fold.monthly && fold.monthly.length > 0 && <div className="table-wrap">
        <table><thead><tr><th>Signal month</th><th>Signal dates</th><th>Completed trades</th><th>Mean by signal date</th></tr></thead>
          <tbody>{fold.monthly.map(row => <tr key={row.month}>
            <td>{row.month}</td><td>{row.signal_dates}</td><td>{row.completed_trades}</td><td>{pct(row.mean_date_net_return)}</td>
          </tr>)}</tbody></table>
      </div>}
    </details>
  </section>;
}

export function PairValidation({api}: {api: string}) {
  const [run, setRun] = useState<Run | null>(null);
  const [savedId, setSavedId] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  async function request(path: string, method: 'GET' | 'POST', activity: string) {
    setBusy(activity);
    setError('');
    try {
      const response = await fetch(api + path, {method});
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the validation inputs.');
      if (!data.run_id || !data.folds) throw new Error('The API returned an unexpected validation response.');
      setRun(data);
      setSavedId(data.run_id);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The validation request failed.');
    } finally {
      setBusy('');
    }
  }
  function prepare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params = new URLSearchParams();
    new FormData(event.currentTarget).forEach((value, name) => {
      if (typeof value === 'string' && value) params.set(name, value);
    });
    void request('/v1/pairs/validation?' + params, 'POST', 'Running development and validation folds…');
  }
  function exportReport() {
    if (!run) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(run, null, 2)], {type: 'application/json'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = `pair-validation-${run.run_id}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <>
    <h2>Pair validation</h2>
    <p>Test the fixed pair rule on a separate period that stays sealed until you reveal the results.</p>
    <form onSubmit={prepare}>
      <label>Source<select name="source"><option value="yahoo">Yahoo Finance</option><option value="demo">Offline demo</option></select></label>
      <button disabled={!!busy}>Prepare validation</button>
      <details>
        <summary>Custom test dates and fixed rule</summary>
        <p className="muted">Blank dates use three consecutive one-year windows ending at the latest eligible session.</p>
        <div className="controls">
          <label>Development start<input type="date" name="start"/></label>
          <label>Validation start<input type="date" name="validation_start"/></label>
          <label>Held-out test start<input type="date" name="test_start"/></label>
          <label>Held-out test end<input type="date" name="end"/></label>
        </div>
        <p>120-session fit · 0.70 minimum correlation · 2 SD gap · next-open entry · five-session hold · 0.20% round-trip cost.</p>
      </details>
    </form>
    <details className="disclosure">
      <summary>Open a saved run</summary>
      <form onSubmit={event => {
        event.preventDefault();
        void request('/v1/pairs/validation/' + encodeURIComponent(savedId.trim()), 'GET', 'Loading saved run…');
      }}>
        <label>Saved run ID<input value={savedId} onChange={event => setSavedId(event.target.value)} required/></label>
        <button disabled={!!busy}>Load run</button>
      </form>
    </details>
    {busy && <p role="status">{busy}</p>}
    {error && <p role="alert">{error}</p>}
    {run && <>
      <p className="warning">{run.source === 'demo' ? 'Synthetic data. ' :
        'Exploratory Yahoo replay with current pilot membership and unverified historical revisions. '}
        The test is sealed within this run. Dates already examined outside this run are not unseen evidence.
        These results cannot enable BUY signals.</p>
      {!!run.unavailable_tickers.length && <p>Unavailable histories: {run.unavailable_tickers.join(', ')}</p>}
      {run.held_out ? <StudyFold name="Held-out test" fold={run.held_out}/> : <section className="result-summary">
        <h3>Held-out test</h3>
        <p>Sealed for {run.folds.test.start} through {run.folds.test.end}. Settings and price snapshots are frozen.</p>
        <button disabled={!!busy} onClick={() => void request(
          '/v1/pairs/validation/' + run.run_id + '/test', 'POST', 'Evaluating the frozen test…',
        )}>Reveal test results</button>
      </section>}
      <details className="disclosure">
        <summary>Development and validation results</summary>
        <StudyFold name="Development" fold={run.diagnostics.development}/>
        <StudyFold name="Validation" fold={run.diagnostics.validation}/>
      </details>
      <details className="disclosure">
        <summary>How the comparisons work</summary>
        <p>Baseline means use matched execution dates and equal weight per signal date. The block interval resamples
          20-session blocks to account for overlap between neighboring dates.</p>
      </details>
      <p><button className="secondary-action" type="button" onClick={exportReport}>Export report</button></p>
    </>}
  </>;
}
