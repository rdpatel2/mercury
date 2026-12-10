import {useEffect, useRef, useState} from 'react';
import {guidedExample as example} from './guided-example-data';
import {formatReturn, PairEvidenceCard} from './pair-evidence';
import {PracticeJournal} from './practice-journal';
import {ResearchChart} from './research-chart';

const gains = example.cases.filter(row => row.net_return > 0);
const losses = example.cases.filter(row => row.net_return < 0);
const meanStock = example.cases.reduce((total, row) => total + row.net_return, 0) / example.cases.length;
const meanSpy = example.cases.reduce((total, row) => total + row.spy_return, 0) / example.cases.length;
const evidence = {
  count: example.cases.length, gains: gains.length, losses: losses.length,
  flat: example.cases.length - gains.length - losses.length, mean_net_return: meanStock,
  benchmark_count: example.cases.length, matched_mean_net_return: meanStock, mean_spy_return: meanSpy,
};
const examples = [gains[gains.length - 1], losses[0]];
const traces = [
  {x: example.days, y: example.stock_levels, name: example.stock, type: 'scatter', mode: 'lines'},
  {x: example.days, y: example.peer_levels, name: example.peer, type: 'scatter', mode: 'lines',
    line: {dash: 'dash'}},
];
const layout = {xaxis: {type: 'date'}, yaxis: {title: 'Starting value = 100'}, showlegend: true};

export function GuidedExample({openResearch, openPaperPortfolio}: {
  openResearch: () => void; openPaperPortfolio: () => void;
}) {
  const [started, setStarted] = useState(false);
  const exampleHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (started) exampleHeading.current?.focus();
  }, [started]);
  return <div className="guided-example">
    <h2>Learn to investigate an unusual stock move</h2>
    <p>Follow two simulated stocks that usually move together. See what happened when one fell behind.</p>
    {!started ? <button type="button" onClick={() => setStarted(true)}>Try a guided example</button> : <>
      <p className="warning">Simulated example. The stocks, prices, and SPY comparison use synthetic data.</p>
      <section aria-label="What happened">
        <h3 ref={exampleHeading} tabIndex={-1}>{example.stock} fell behind {example.peer}</h3>
        <p>Both lines start at 100 so you can compare their moves. On {example.featured.signal}, {example.stock} fell
          {' '}{(-100 * example.stock_move).toFixed(2)}% while {example.peer} rose
          {' '}{(100 * example.peer_move).toFixed(2)}%.</p>
        <ResearchChart traces={traces} layout={layout} label="Simulated stock prices starting at 100"/>
      </section>
      <PairEvidenceCard evidence={evidence} from={example.cases[0].signal} through={example.featured.signal}
        horizon={example.horizon} cost={example.round_trip_cost}/>
      <section>
        <h3>Two outcomes from that history</h3>
        <div className="table-wrap"><table>
          <thead><tr><th>Gap date</th><th>{example.stock} after costs</th><th>{example.peer} before costs</th><th>Gap narrowed</th></tr></thead>
          <tbody>{examples.map(row => <tr key={row.signal}><td>{row.signal}</td><td>{formatReturn(row.net_return)}</td>
            <td>{formatReturn(row.peer_return)}</td><td>{row.spread_narrowed ? 'Yes' : 'No'}</td></tr>)}</tbody>
        </table></div>
        <p>In the losing case, both stocks fell over the holding period and the measured gap narrowed. A narrower gap can still leave you with a loss.</p>
      </section>
      <PracticeJournal openPaperPortfolio={openPaperPortfolio}/>
      <button type="button" onClick={openResearch}>Open pair screen</button>
    </>}
  </div>;
}
