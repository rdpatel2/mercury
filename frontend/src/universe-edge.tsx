import {useEffect, useState} from 'react';
import {formatReturn} from './pair-evidence';

type Filing = {accession?: string; labels: string[]; url?: string};
type Evidence = {fit_dates: number; fit_samples: number; calibration_samples: number; calibration_dates: number; catalyst_samples: number};
type Ranking = {
  source: 'yahoo' | 'demo'; session: string | null; coverage: number; eligible: number; catalyst_status: string | null;
  model_ready: boolean; evidence: Evidence | null;
  ranking: {ticker: string; sector: string; score: number; expected_excess: number | null; downside: number | null;
    events: Filing[] | null; decision: 'candidate' | 'nonpositive_payoff' | 'missing_context' | 'insufficient_training'}[];
};
type Method = {total_return: number | null; reversal_return: number | null; drawdown: number | null; closed: number};
type ReviewRun = {cost: number; interval_95: [number, number] | null; matched_signal_dates: number;
  mean_sector_excess: number | null; paired_daily_edge: number | null; methods: Record<'catalyst' | 'price_only' | 'divergence', Method>};
type Study = {
  plan: {start: string; end: string; observation_end: string; training_cutoff: string} | null;
  ready: boolean; captured: number; required: number; missing: string[];
  review: {status: 'not_validated' | 'passed_paper_review' | 'incomplete'; reasons: string[]; base?: ReviewRun; stress?: ReviewRun} | null;
};

const decisions = {candidate: 'Candidate', nonpositive_payoff: 'Pass · estimated edge is zero or less',
  missing_context: 'Pass · filing or price inputs missing', insufficient_training: 'Pass · more training data needed'};

async function request<T>(url: string, method = 'GET', signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, {method, signal});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The request failed.');
  return data;
}

function ReviewTable({run}: {run: ReviewRun}) {
  return <section>
    <h4>{(run.cost * 10000).toFixed(0)} bps round-trip costs</h4>
    <p>{run.matched_signal_dates} matched signal dates. The catalyst portfolio’s average daily advantage over simple reversal
      was {formatReturn(run.paired_daily_edge)}{run.interval_95 && <> with a 95% interval of {formatReturn(run.interval_95[0])}
        {' '}to {formatReturn(run.interval_95[1])}</>}.</p>
    <div className="table-wrap"><table>
      <thead><tr><th scope="col">Method</th><th scope="col">Net return</th><th scope="col">Matched reversal return</th>
        <th scope="col">Drawdown</th><th scope="col">Closed trades</th></tr></thead>
      <tbody>{([
        ['catalyst', 'Catalyst payoff'], ['price_only', 'Price-only payoff'], ['divergence', 'Original divergence'],
      ] as const).map(([key, title]) => <tr key={key}><th scope="row">{title}</th>
        <td>{formatReturn(run.methods[key].total_return)}</td><td>{formatReturn(run.methods[key].reversal_return)}</td>
        <td>{formatReturn(run.methods[key].drawdown)}</td><td>{run.methods[key].closed}</td></tr>)}</tbody>
    </table></div>
  </section>;
}

export function UniverseEdge({api}: {api: string}) {
  const [source, setSource] = useState<'yahoo' | 'demo'>('yahoo');
  const [ranking, setRanking] = useState<Ranking | null>(null);
  const [study, setStudy] = useState<Study | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const studyUrl = api + '/v1/universe/study';

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    setRanking(null);
    request<Ranking>(api + '/v1/universe/edge?source=' + source, 'GET', controller.signal)
      .then(setRanking).catch(e => {if (!controller.signal.aborted) setError(e.message);})
      .finally(() => {if (!controller.signal.aborted) setLoading(false);});
    return () => controller.abort();
  }, [api, source]);

  useEffect(() => {
    const controller = new AbortController();
    request<Study>(studyUrl, 'GET', controller.signal).then(setStudy)
      .catch(e => {if (!controller.signal.aborted) setError(e.message);});
    return () => controller.abort();
  }, [studyUrl]);

  async function updateStudy(review: boolean) {
    setBusy(true);
    setError('');
    try {
      await request(studyUrl + (review ? '/review' : ''), 'POST');
      setStudy(await request<Study>(studyUrl));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <>
    <h2>Universe Edge Lab</h2>
    <p>Estimate which laggards might beat their sector ETF over the next five trading sessions.</p>
    <label>Evidence source<select value={source} style={{maxWidth: '16rem'}}
      disabled={busy} onChange={e => setSource(e.target.value as typeof source)}>
      <option value="yahoo">Captured Yahoo ledger</option><option value="demo">Simulated example</option>
    </select></label>
    {loading && <p role="status">{source === 'demo' ? 'Scoring the simulated sessions…' : 'Reading captured evidence…'}</p>}
    {error && <p role="alert">{error}</p>}
    {ranking && <section className="result-summary">
      <h3>{ranking.session ? `Laggards on ${ranking.session}` : 'No captured sessions'}</h3>
      {ranking.session && <>
        <p>{ranking.source === 'demo' ? 'Simulated prices and filing events.' :
          `Filing coverage for ${ranking.coverage} of ${ranking.eligible} eligible stocks.`}</p>
        {!ranking.model_ready && <p className="warning">Payoff estimates are withheld until enough trades with filing coverage have closed.</p>}
        {(ranking.catalyst_status === 'unconfigured' || ranking.catalyst_status === 'unrecorded') && <p>Set <code>MERCURY_SEC_USER_AGENT</code> for the API or capture script before the next capture.</p>}
        {ranking.catalyst_status === 'unrecorded' && <p>This session predates filing capture. Later sessions can include EDGAR observations.</p>}
        {ranking.ranking.length ? <div className="table-wrap"><table>
          <thead><tr><th scope="col">Stock</th><th scope="col">Peer score</th><th scope="col">Filings observed</th>
            <th scope="col">Expected net excess</th><th scope="col">Downside estimate</th><th scope="col">Assessment</th></tr></thead>
          <tbody>{ranking.ranking.map(row => <tr key={row.ticker}>
            <th scope="row">{row.ticker}<br/><span className="muted">{row.sector}</span></th><td>{row.score.toFixed(2)}</td>
            <td>{row.events === null ? 'Coverage unknown' : row.events.length ? row.events.map((filing, index) =>
              <div key={filing.accession ?? index}>{filing.url
                ? <a href={filing.url} target="_blank" rel="noreferrer">{filing.labels.join(', ')}</a> : filing.labels.join(', ')}</div>)
              : 'No selected filings observed'}</td>
            <td>{formatReturn(row.expected_excess)}</td><td>{formatReturn(row.downside)}</td><td>{decisions[row.decision]}</td>
          </tr>)}</tbody>
        </table></div> : <p>No stocks met the divergence cutoff on this date.</p>}
        {ranking.evidence && <details className="disclosure"><summary>Estimate and training details</summary>
          <p>{ranking.evidence.fit_samples} fitting observations across {ranking.evidence.fit_dates} sessions.
            {' '}{ranking.evidence.calibration_samples} later observations across {ranking.evidence.calibration_dates} sessions
            were reserved for downside calibration.</p>
          <p>Expected excess subtracts trading costs and the sector ETF return. The downside estimate uses the 20th percentile
            of later prediction errors. Estimates pool data across sectors and use filings available when the signal was captured.</p>
        </details>}
      </>}
    </section>}
    {source === 'yahoo' && study && <section className="result-summary">
      <h3>Prospective paper study</h3>
      {study.plan ? <>
        <p>Signals from {study.plan.start} to {study.plan.end}. Capture through {study.plan.observation_end} for the scheduled exits.
          {' '}{study.captured} / {study.required} observations saved.</p>
        {study.missing.length > 0 && <p className="warning">Missed or invalid captures on {study.missing.join(', ')}.</p>}
      </> : <p>Freeze the model before its first test signal. The review compares 60 future signal sessions against simple reversal,
        the original divergence rule, and the price-only model.</p>}
      {(!study.plan || study.review) && <button type="button" disabled={busy || !ranking?.model_ready}
        onClick={() => void updateStudy(false)}>{study.plan ? 'Freeze next paper study' : 'Freeze paper study'}</button>}
      {study.plan && !study.review && <button type="button" disabled={busy || (!study.ready && !study.missing.length)}
        onClick={() => void updateStudy(true)}>Review frozen study</button>}
      {study.review && <>
        <h4>{study.review.status === 'passed_paper_review' ? 'Passed paper review' :
          study.review.status === 'incomplete' ? 'Incomplete study' : 'Edge threshold unmet'}</h4>
        {!!study.review.reasons.length && <ul>{study.review.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>}
        {study.review.base && <ReviewTable run={study.review.base}/>}
        {study.review.stress && <ReviewTable run={study.review.stress}/>}
      </>}
    </section>}
  </>;
}
