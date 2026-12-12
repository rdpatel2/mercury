# Market Anomaly Explorer

Explore historical equity anomalies, find similar dates, and inspect their stock and benchmark returns in a local browser.

Start with the [retail investor’s research guide](docs/retail_investor_guide.md) for a walkthrough of the app and a paper trade journal template.

## Run locally

Use Python 3.10+ and Node 18+. From the repository root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
PYTHONPATH=backend .venv/bin/uvicorn api:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173. Select **Try a guided example** to explore simulated prices and record a prediction in the practice journal before revealing the outcome. The example runs without the API, and the journal is saved in the current browser.

Under **Research tools**, open **Find divergences** to explore the universe or screen pairs, **Track signals** to review signals and paper activity, or **Test ideas** to replay and validate results. See [universe divergence methodology](docs/universe_divergence.md) for the 3D view and the same-stock historical comparisons.

In **Test ideas → Single-stock replay**, select **Explore**. The offline demos are synthetic. For real data, select **Yahoo Finance**. Select a historical date to bound the research. Choose a sector ETF under **Advanced settings** for a secondary benchmark. **Display outcomes** changes the horizon shown in the table and return paths while preserving the selected ranking horizon. Open **Show charts and match statistics** to view outcome percentiles and change the chart axes, projection, or dimensions. **Export evidence** downloads parameters, snapshot identifiers, results and reason codes as JSON.

## Replay universe signals

Open **Test ideas → Universe replay** to record completed sessions and compare matched divergence and price-reversal portfolios. Use the simulated example to try a complete window. See [ledger, capture, and replay rules](docs/universe_replay.md). Open **Universe Edge Lab** to review observed filings, payoff estimates, and [prospective paper studies](docs/universe_edge.md).

## Screen for pair divergences

With the frozen pilot available, select **Screen pairs**. The screen compares all unordered pairs across sectors, then filters on trailing daily return correlation and ranks qualifying gaps by absolute z-score. Starting settings are 120 sessions, correlation of 0.70, and a gap of two standard deviations. These settings are controls for exploratory research.

The screen regresses the first ticker's log adjusted close on the second ticker's, in alphabetical order. It fits an intercept and a positive hedge ratio through the prior session and expresses today's residual in units of the fitted residual's standard deviation. A negative gap identifies the first stock as the laggard. A positive gap identifies the second. High return correlation is an eligibility filter, and evidence of a stable equilibrium would require separate validation.

**Gap start date** shows the first day the current gap met both cutoffs with the same stock lagging. Select **Backtest this trade** to see the modeled next-open entry, scheduled exit, return after costs, and SPY return on the same dates. For an ongoing gap, **From screen date** replays a hypothetical entry after the date you screened. Both views use the selected holding period and show when an entry or exit is still pending.

Historical evidence uses earlier threshold crossings in the same direction with nonoverlapping holds. Positions enter at the next open and exit after the selected number of exchange sessions. The screen keeps the signal's fitted relationship fixed during each hold and tests whether the absolute spread shrank between entry and exit. It separately measures the net return from holding only the lagging stock after 20 bps in round-trip costs. Both figures use estimated adjusted opens. Current membership and revised Yahoo data limit these comparisons to exploratory use.

## Experimental signals and paper tracking

The **Experimental signals** tab shows gate results and historical evidence independently of formal BUY/SELL promotion. It reads timestamped experimental captures and paper fills. See [experimental methods, results, and capture instructions](docs/experimental_signals.md).

## Review the signals dashboard

Open **Signals dashboard** and select **Refresh dashboard** to check the latest completed session. The validated BUY section stays empty until an independently validated model is available. The current candidates section identifies the lagging stocks, distinguishes new gaps from ongoing episodes, and summarizes completed trades for the same pair and lagging stock. Select a pair to inspect its price and gap charts.

The completed trades summary includes gains, losses, and flat outcomes. The displayed denominator and mean include every completed trade in the evidence window. Open **Trade history** to review the ledger and filter it to profitable trades if needed. The default evidence window is the trailing year, and historical outcomes based on today's pilot membership remain exploratory.

## Backtest the long leg

Open **Pair backtest** to replay the pilot on Yahoo data or the offline demo. Choose a date range, fit window, correlation and gap cutoffs, and round-trip cost. Blank dates default to a trailing year. Each pair is refitted using data through the session before the signal. A trade starts when the pair first meets the gap and correlation cutoffs in that direction. It buys the lagging stock at the next session's open and exits five exchange sessions after entry.

Each signal is tracked separately, including overlaps and different pairs buying the same stock. The results summarize net return, win rate, SPY-relative return over the same execution dates, and spread convergence under the signal's fixed hedge ratio. There is no capital allocation or portfolio compounding in this trade replay. Trades without a usable entry or exit and signals that have yet to mature at the cutoff are counted separately. The ledger includes the latest 500 completed trades, while aggregate results use all completed trades. Export saves the parameters, source snapshot identifiers, and reported results.

On the **Pair screen**, select **Show charts and pair statistics** to see the selected pair's rebased adjusted closes and rolling signed gap. In the backtest, **Show run details** includes the average five-session long-leg path, with the round-trip cost included at the exit.

## Validate the fixed pair rule

Open **Pair validation** and prepare an experiment. The rule is fixed at 120 sessions, 0.70 correlation, a 2 SD gap, a five-session next-open trade, and 20 bps round-trip cost. Choose chronological development, validation, and test dates, or use the three default one-year windows. The model rolls forward each session using only earlier prices for fitting. Trades whose exits fall outside their fold cannot enter that fold's performance.

Preparing a run evaluates development and validation and saves the rule, fold boundaries, pilot membership, engine digest, and immutable price snapshot IDs locally under `data/validation-runs/`. **Reveal test results** evaluates the fixed holdout with the same snapshots. Save the run ID to reopen it. Re-revealing a completed experiment reads the stored result. An unrevealed experiment requires its original engine code and snapshot data.

The comparison equal-weights signal dates to reduce the influence of bursts of correlated pair trades. For each matched signal date, it compares the mean pair trade with SPY and, separately, the eligible pilot stock with the worst prior five-session return. Both baselines use the same opening execution dates and costs as the pair rule. The report includes matched-date counts, 95% intervals from a seeded 20-session moving-block bootstrap when the sample supports it, and per-trade net-return sensitivity at 10, 20, 50, and 100 bps. These are event-level diagnostics without portfolio capital or compounding.

A sealed window is an experiment control. Yahoo revisions, current membership, prior research using the same dates, and any repeated experiments still limit the conclusions. The harness does not promote a BUY.

Use **Prospective study** to plan and run the separate forward experiment that can unlock validated signals. See the [pair strategy release criteria](docs/pair_release_plan.md) for the frozen gates, early exit challenger, and daily capture command.

## Research conventions

- Single-stock replay matches the selected stock to dates in its own history. Distance blends stock return, volume, and volatility with SPY trend and volatility. The defaults are 60% stock and 40% market. Each dot in the feature chart represents a date for that stock, and its PCA option combines the stock's features. Outcome returns are compared with SPY and, when available, a sector ETF.
- Next-session open is the entry. Exit is the open after the specified number of exchange sessions. Missing execution bars make an outcome unavailable. Returns use estimated adjusted opens, and the 20 bps cost is an exploratory assumption.
- The default cohort selects the nearest eligible same-stock observations with nonoverlapping holding intervals. The raw cohort includes overlaps. Effective sample size describes weight concentration.
- Exploratory replay displays outcomes with complete endpoint bars dated on or before the selected session. Hindsight also displays later endpoints for the same cohort and leaves the estimates unchanged. Strict replay returns an explicit error until a verified source is available.
- Historical availability and revisions are unverified. The engine abstains from directional decisions. Pooled matching, calibrated prediction gates and portfolio validation remain outside the current implementation.

Yahoo snapshots are stored locally in `data/prices.sqlite`. The cache keeps immutable content snapshots and their fetch times, refreshes on demand, and preserves the last usable snapshot when a refresh fails. See [data feasibility](docs/data_feasibility.md) for source limits.

Run the tests with `PYTHONPATH=backend .venv/bin/pytest -q`.

## Freeze the pilot universe

Download the [official ITOT holdings CSV](https://www.ishares.com/us/products/239724/ishares-core-s-p-total-u-s-stock-market-etf/latest-holdings.csv) into `data/itot-holdings.csv`, then run:

```bash
PYTHONPATH=backend .venv/bin/python -m quant_engine.universe data/itot-holdings.csv
```

The importer uses the fund's holdings date and sector labels. It ranks eligible US equity holdings by median `Close × Volume` over the 60 exchange sessions ending on or before that date. Securities must have valid prices and positive volume for the entire window. It selects nine per sector and assigns the hundredth spot to the most liquid remaining eligible name. The manifest records the holdings date, input hash, pricing coverage and exclusions. SPY and the sector ETFs are stored as benchmarks outside the equity list.

The import makes batched Yahoo requests and can take several minutes. It never overwrites an existing snapshot. Use `--output data/<date>-universe.json` for a separate future membership snapshot. The app uses `data/pilot-universe.json` for ticker suggestions and to choose a sector ETF for known Yahoo tickers. Any analysis on past dates using this current membership is survivor-biased.

When pooled matching is added, same-sector searches will apply ticker and date-block caps. Cross-market searches will also apply the sector weight cap.
