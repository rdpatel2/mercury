export type PairEvidence = {
  count: number;
  gains: number;
  losses: number;
  flat: number;
  mean_net_return: number | null;
  benchmark_count: number;
  matched_mean_net_return: number | null;
  mean_spy_return: number | null;
};

export function formatReturn(value: number | null) {
  if (value === null) return 'Unavailable';
  const percent = (value * 100).toFixed(2);
  if (Number(percent) === 0) return '0.00%';
  return (value > 0 ? '+' : '') + percent + '%';
}

export function PairEvidenceCard({evidence, from, through, horizon, cost, title = 'What happened in similar cases?'}: {
  evidence: PairEvidence; from: string; through: string; horizon: number; cost: number; title?: string;
}) {
  const matched = evidence.benchmark_count;
  return <section className="evidence-card">
    <h3>{title}</h3>
    <p>{from} to {through} · {horizon} {horizon === 1 ? 'trading day' : 'trading days'} held ·
      {' '}{(cost * 100).toFixed(2)}% estimated round-trip trading cost</p>
    {evidence.count === 0 ? <p>No similar cases had a complete outcome in this period.</p> : <>
      <dl className="backtest-metrics">
        <div><dt>Completed cases</dt><dd>{evidence.count}</dd></div>
        <div><dt>Gained</dt><dd>{evidence.gains}</dd></div>
        <div><dt>Lost</dt><dd>{evidence.losses}</dd></div>
        <div><dt>Finished flat</dt><dd>{evidence.flat}</dd></div>
        <div><dt>Average stock return after costs</dt><dd>{formatReturn(evidence.mean_net_return)}</dd></div>
      </dl>
      {evidence.count < 10 && <p>Only {evidence.count} completed {evidence.count === 1 ? 'case' : 'cases'}. A few outcomes can shift this average substantially.</p>}
      {matched === 0 ? <p>SPY comparison unavailable for these cases.</p> : <p>
        Over the same entry and exit dates in {matched} of {evidence.count} cases, the stock averaged
        {' '}{formatReturn(evidence.matched_mean_net_return)} after costs and SPY averaged
        {' '}{formatReturn(evidence.mean_spy_return)} before costs.
      </p>}
    </>}
  </section>;
}
