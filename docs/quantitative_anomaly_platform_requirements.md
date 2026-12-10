# Quantitative Market Anomaly Explorer
## Software Requirements Specification (SRS)

**Version:** 0.1 | **Status:** Proposed baseline | **Date:** 2026-12-09

## 1. Purpose and product vision

Build a zero-paid-data-cost research platform that identifies unusual equity-market behavior, visualizes the historical distribution of market states in an interactive three-dimensional space, retrieves comparable historical environments, and explains evidence supporting a BUY, SELL/AVOID, HOLD or INSUFFICIENT DATA signal. The system is inspired by statistical arbitrage and regime-conditioned pattern recognition, not a reconstruction of Renaissance Technologies' proprietary strategies.

The core research question is: **When a stock behaves unusually relative to its normal behavior and prevailing market environment, what happened after historically similar observations, and is that relationship robust enough to justify a directional signal?**

An anomaly is not necessarily a trading opportunity. The system must distinguish statistical unusualness, predicted direction, uncertainty and portfolio suitability.

### 1.1 Objectives

- Provide an inspectable, interactive 3D representation of historical and current stock-market states.
- Identify anomalies relative to both a stock's own history and its market context.
- Retrieve historical analogs using only information available at the observation date.
- Quantify subsequent outcomes over 1, 5, 10 and 20 trading sessions.
- Explain every directional signal with signed feature contributions, comparable historical cases and risk estimates.
- Support reproducible experiments, out-of-sample evaluation and comparison with simple baselines.
- Operate on a personal computer using free/open-source software and publicly accessible data, subject to provider terms.

### 1.2 Scope and assumptions

| Included in MVP | Deferred / excluded |
|---|---|
| US liquid common equities; pilot universe of 100–500 securities | Options, crypto, international securities |
| Daily end-of-day observations | Intraday and high-frequency strategies |
| Interactive browser-based research dashboard | Native mobile application |
| Long-only research signals and paper portfolio evaluation | Automated live execution, leverage and short selling |
| Historical price, volume, sector and macro features | Paid feeds, proprietary alternative data |
| Three visual axes plus a selectable fourth encoding | Mandatory four-dimensional geometric rendering |
| Local single-user deployment | Public multi-tenant hosting and data redistribution |

A SELL signal means reduce/exit an existing long position or avoid opening one; it does not authorize a short. All thresholds, windows and model choices below are proposed defaults, not established sources of alpha. Free data is not necessarily licensed for commercial redistribution. No return or accuracy is guaranteed.

## 2. Users and workflows

| User | Primary goal |
|---|---|
| Quantitative researcher | Test whether anomalies predict future excess returns. |
| Investor / analyst | Inspect ranked signals, historical analogs and supporting evidence. |
| Developer / administrator | Maintain data pipelines, version models and reproduce experiments. |

### 2.1 Primary user journey

1. Open the market overview and select a ticker, date, universe and prediction horizon.
2. Inspect the current observation within a cloud of historical observations; rotate, zoom, filter and recolor the scene.
3. Select an anomalous point and inspect its original feature values, percentile, anomaly score and market regime.
4. Retrieve the closest eligible historical analogs; compare their feature profiles and price paths, including losing cases.
5. Inspect the predicted return, uncertainty, historical outcome distribution, positive and negative model contributions and decision gates.
6. Change the similarity metric, regime filter or visual axes; see explicitly whether the trading model is unchanged or a new experiment is required.
7. Export the observation, analogs and model explanation, or run a historical replay/backtest.

## 3. Product interface

### 3.1 Screen layout (conceptual, desktop)

```text
┌────────────────────────────────────────────────────────────────────────┐
│ Ticker / universe | As-of date | Horizon | Model version | Data status │
├───────────────────────────────────────┬────────────────────────────────┤
│ Interactive 3D state space            │ Signal & evidence              │
│                                       │ BUY / SELL / HOLD / ABSTAIN    │
│    Z: peer-relative deviation         │ Expected excess return         │
│    │      o   * current anomaly       │ Prediction interval / costs    │
│    │   o o o /                        │ + / - feature contributions    │
│    └────────── X: price deviation     │ Data quality / gating reasons  │
│       Y: volume deviation            │                                │
│ Color: regime | Size: anomaly score   │                                │
├───────────────────────────────────────┴────────────────────────────────┤
│ Historical analogs: date | ticker | similarity | regime | forward P&L │
│ Aligned forward return paths | Outcome distribution | Feature compare │
├────────────────────────────────────────────────────────────────────────┤
│ Price timeline | feature history | methodology | export / replay       │
└────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Views

| View | Required content |
|---|---|
| Market scanner | Ranked ticker list, anomaly percentiles, direction, expected net excess return, uncertainty, data age, filters. |
| 3D explorer | Historical cloud, highlighted query point, nearest-neighbor links, selectable axes and fourth encoding, legend, tooltips and linked detail panels. |
| Signal explanation | Signed contributions, raw feature values, baseline expectation, model/analog estimates, costs, thresholds and reason codes. |
| Historical analog lab | Ranked analog table, side-by-side environment comparison, event-aligned return paths, weighted outcome distribution, negative cases and match quality. |
| Historical replay | As-of-date controls, historical point selection, outcome reveal toggle, point-in-time constraints. |
| Backtest lab | Experiment configuration, benchmark comparisons, equity/drawdown curves, turnover, trade ledger and model diagnostics. |
| Data health / model registry | Source freshness, missingness, coverage, failures, revisions, model versions, experiment lineage. |

## 4. Data and feature model

### 4.1 Candidate data sources

Source access, rate limits, historical depth, coverage, licensing and redistribution terms must be checked before implementation. The following are candidates rather than verified service-level commitments.

| Source | Data | Use |
|---|---|---|
| Yahoo Finance via yfinance (https://github.com/ranaroussi/yfinance) | Historical OHLCV, corporate actions | Prototype prices; unofficial access, fragile availability and usage restrictions |
| Alpaca (https://docs.alpaca.markets/) | Equity bars and paper trading | Alternative provider; free-tier feed coverage and limits may vary |
| FRED / ALFRED (https://fred.stlouisfed.org/; https://alfred.stlouisfed.org/) | Rates, volatility series, yield curve, macro vintages | Regime and point-in-time macro data |
| SEC EDGAR (https://www.sec.gov/edgar/sec-api-documentation) | Filings, company facts, timestamps | Optional fundamental features; filing-time availability |
| Kenneth French Data Library (https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) | Historical factor returns | Research controls and attribution; respect release availability |
| Exchange/provider corporate-action and symbol records, when available | Splits, dividends, listings, delistings | Security identity and universe reconstruction |

### 4.2 Four feature families

The model may use many features within each family; the three-dimensional visualization is a projection or a selection of interpretable axes, not a restriction on statistical dimensionality.

| Family | Candidate features | Initial visual representation |
|---|---|---|
| Price behavior | 1/5/20-day returns, residual-return z-score, realized volatility, distance from moving average, drawdown | X: stock-specific residual-return deviation |
| Trading activity | Relative volume, log-volume z-score, dollar volume, volume trend | Y: abnormal volume |
| Cross-asset relationships | Sector-relative return, peer dispersion, rolling beta, correlation break, market residual | Z: sector-relative deviation |
| Market environment | Market realized volatility, VIX when available, market trend, yield-curve slope, rate change, cross-sectional dispersion | Color: continuous regime score or discrete regime |

Each feature must have a documented definition, source, units, lookback, timestamp, missing-value treatment and version. Initial lookbacks: 20, 60, 120 and 252 sessions. Feature scaling is fitted solely on eligible prior observations. A price residual may be calculated from a rolling regression against market and sector returns, with coefficients estimated before the query observation.

### 4.3 Data requirements

| ID | Priority | Requirement / acceptance criterion |
|---|---|---|
| DATA-01 | Must | Ingest daily OHLCV and corporate actions idempotently; rerunning identical input does not duplicate records. |
| DATA-02 | Must | Store security ID, ticker history, exchange calendar, event time, available-at time, source, ingestion time and revision identifiers where supported. |
| DATA-03 | Must | Preserve raw inputs separately from derived features; every observation traces to source records and transformation versions. |
| DATA-04 | Must | Account for splits and dividends consistently; document price-return versus total-return series. Tests cover a split and a dividend. |
| DATA-05 | Must | Reject or flag missing bars, duplicates, negative volume, inconsistent OHLC and stale inputs; never silently fabricate a price. |
| DATA-06 | Must | Enforce as-of joins using release/filing timestamps and macro vintages; later revisions cannot enter historical snapshots. |
| DATA-07 | Must | Record universe membership by date when reliable data exists; explicitly label survivor-only experiments and block claims of unbiased broad-market performance when coverage is incomplete. |
| DATA-08 | Must | Support incremental refresh, caching, rate-limit backoff, retries and provider adapters; retain usable cached history during outages. |
| DATA-09 | Should | Support 10+ years of daily history where available, with a pilot of at least 100 equities; expose per-security coverage and missingness. |
| DATA-10 | Must | Maintain source policy metadata; prohibit unauthorized redistribution and report any source requiring a paid plan before enabling it. |

## 5. Statistical anomaly engine

### 5.1 Model definition

At decision time t, construct feature vector x(i,t) for stock i and environment vector e(t). Fit a conditional reference distribution using eligible historical observations. An initial anomaly metric is regularized Mahalanobis distance:

`D² = (x - μ)' Σ_reg⁻¹ (x - μ)`

Here μ and Σ_reg are estimated from historical observations only; use shrinkage or a diagonal fallback to handle collinearity and singular covariance. Context conditioning may use regime buckets, continuous environment weights or market-factor residuals. The baseline should use empirical historical score percentiles rather than assume normally distributed financial features.

### 5.2 Requirements

| ID | Priority | Requirement / acceptance criterion |
|---|---|---|
| ANOM-01 | Must | Calculate anomaly score and empirical percentile for every eligible observation using a versioned reference population. |
| ANOM-02 | Must | Offer stock-specific and pooled/sector-relative reference modes; display the active population and sample size. |
| ANOM-03 | Must | Default candidate anomaly threshold: 95th percentile, configurable; mark threshold crossings without implying return direction. |
| ANOM-04 | Must | Store covariance estimator, reference window, fitted parameters and feature availability; reproduce scores from identical snapshots. |
| ANOM-05 | Must | Expose signed standardized deviations and correlated feature-group diagnostics; do not treat covariance-based attribution as proof of causality. |
| ANOM-06 | Should | Compare Mahalanobis scoring with robust covariance and isolation forest baselines using held-out data. |
| ANOM-07 | Must | Flag insufficient history, covariance instability or out-of-distribution states and abstain when applicable. |

## 6. Interactive 3D exploration

| ID | Priority | Requirement / acceptance criterion |
|---|---|---|
| VIS-01 | Must | Render a rotatable, zoomable, pannable 3D scatterplot with one point per eligible stock-date observation. |
| VIS-02 | Must | Highlight the current/query observation using a distinct marker and outline; show its percentile and reference distribution. |
| VIS-03 | Must | Let users choose three original features as axes, or select a fitted 3-component PCA projection; display axis names, units, scaling and explained variance for PCA. |
| VIS-04 | Must | Allow a fourth dimension via color, size or animation: market regime, time, anomaly score or realized historical outcome. Supply explicit legends; never rely on color alone. |
| VIS-05 | Must | Hover shows ticker/date, feature values, score and regime; click updates the historical analog, explanation and timeline panels. |
| VIS-06 | Must | Provide date, sector, ticker, regime, anomaly percentile and liquidity filters; identify displayed versus underlying sample counts. |
| VIS-07 | Must | Show nearest analogs using labeled markers and optional connectors. Changing visual axes alone must not silently change model similarity or signal. |
| VIS-08 | Should | Display an optional covariance ellipsoid or density surface, clearly labeled as a projection/approximation; do not imply a normal distribution by default. |
| VIS-09 | Must | Provide linked 2D feature plots, table view and keyboard-accessible selection as alternatives to 3D interactions. |
| VIS-10 | Must | Support historical outcome coloring only in explicitly labeled hindsight/research mode; default replay must hide unavailable forward outcomes. |
| VIS-11 | Should | Use deterministic sampling/aggregation for large clouds while retaining selected points, analogs and extreme observations; expose sampling method. |
| VIS-12 | Must | Show a warning when points appear close in 3D but are distant in full feature space; report full-space similarity and projection quality. |

### 6.1 Projection rules

PCA is a visualization option, not the default distance metric. Fit the scaler and projection on the prior reference population, then transform the query and reference observations using the same parameters. PCA component loadings must be inspectable. Optional nonlinear embeddings may be added later, but must not be used as quantitative similarity distances without validation. Use stable axis definitions across historical replay where possible; clearly label refitted coordinate systems.

## 7. Historical analog retrieval (core capability)

### 7.1 Similarity algorithm

Compare both stock-level behavior and the broader environment. A proposed distance is:

`d²(q,j) = w × D_stock²(q,j) + (1-w) × D_env²(q,j)`

Each component uses a common, prior-fitted scaling and regularized covariance metric. Normalize group distances for dimensionality and scale (e.g., divide squared whitened distance by group dimension, then calibrate on historical pairs). Proposed initial w = 0.6; tune only within training/validation folds. Environment features include volatility, trend, interest-rate conditions, market dispersion and sector behavior. Avoid counting duplicated or heavily correlated features twice across groups. A display similarity score may be `100 × exp(-d²/2)`; label it a heuristic, not a probability.

For query time t and horizon h, an analog must precede t and its full executable outcome must already be observable at t. For same-stock analogs, avoid overlapping event windows; for pooled analogs, cluster or cap observations by date and sector to reduce dependence. Rank by feature/environment similarity, never by realized return. Use a configurable distance threshold so that the system can return fewer than K matches rather than force weak analogs.

### 7.2 Requirements

| ID | Priority | Requirement / acceptance criterion |
|---|---|---|
| SIM-01 | Must | Retrieve nearest historical observations in full model feature space, not merely the 3D projection. |
| SIM-02 | Must | Compare query and analog stock features AND contemporaneous market environment; expose component distances and total distance. |
| SIM-03 | Must | Offer same-ticker, same-sector and cross-market analog modes with distinct labels. |
| SIM-04 | Must | Allow K (default 30), lookback, environment weight and match-quality threshold configuration; log settings. |
| SIM-05 | Must | Exclude future and not-yet-matured outcomes at the query date; unit tests include boundary dates and trading holidays. |
| SIM-06 | Must | Show each match's date, ticker, regime, similarity, raw/normalized feature comparison and 1/5/10/20-session outcomes where available. |
| SIM-07 | Must | Plot aligned price/total-return and benchmark-relative paths from executable entry; show query trajectory only up to its as-of date. |
| SIM-08 | Must | Show weighted mean, median, quantiles, hit rate, downside frequency, worst case, sample size and effective sample size. |
| SIM-09 | Must | Show losing and winning analogs without cherry-picking; include the worst matched outcome and distinguish dissimilar cases. |
| SIM-10 | Must | Penalize dependence using event de-duplication, date/sector concentration caps or clustered weighting; disclose the method. |
| SIM-11 | Must | Flag weak matches and abstain if effective sample size or match quality fails configured gates. Initial effective sample-size floor: 15, subject to calibration. |
| SIM-12 | Should | Allow inspection of pre-event context and source-linked public events where data is available; do not assert that events caused the outcome. |
| SIM-13 | Should | Compare the chosen analog cohort with an unconditional or regime-only baseline to assess incremental information. |

### 7.3 Historical outcome estimation

For an analog j with distance d, assign a kernel weight `a_j = exp(-d_j² / (2τ²))`; normalize weights across eligible analogs. Estimate the forward excess return as the weighted average of realized stock total returns minus matched benchmark returns. Effective sample size is `(Σa)² / Σa²`. Report this alongside the number of distinct dates, securities and regimes; effective sample size alone does not establish independence. Use date-block or clustered bootstrap for uncertainty when feasible. Show empirical return quantiles separately from confidence intervals on estimated mean returns. Use the same execution convention for analog outcomes and backtests.

## 8. Return prediction and signal decision engine

### 8.1 Model design

Build a transparent baseline using analog-weighted expected excess return and regularized linear regression. Compare them independently; an optional ensemble may be trained on prior data. Gradient-boosted trees are a later challenger, not a required dependency. A predictive target is the stock's forward total return minus the benchmark return at horizon h, starting at the next executable session after signal generation. For end-of-day signals, use next-session open as default entry and a documented exit convention. Benchmark returns must use matching timestamps.

| ID | Priority | Requirement / acceptance criterion |
|---|---|---|
| SIG-01 | Must | Estimate expected gross and net excess return, expected absolute return where available, predicted downside and uncertainty by horizon. |
| SIG-02 | Must | Emit BUY, SELL/AVOID, HOLD or INSUFFICIENT DATA with reason codes; anomaly status and directional signal must be independently visible. |
| SIG-03 | Must | Apply versioned, validation-calibrated gates for expected return, estimated transaction costs, risk, uncertainty, match quality, data freshness and model support. |
| SIG-04 | Must | Return INSUFFICIENT DATA for missing critical inputs, stale data, unsupported feature states or inadequate analog evidence. |
| SIG-05 | Must | Rank eligible candidates by a documented risk-adjusted expected net excess-return score; disclose units and inputs. |
| SIG-06 | Must | Separate model estimate, analog estimate, ensemble estimate and realized historical outcomes; surface disagreement instead of hiding it. |
| SIG-07 | Must | Record every signal with timestamp, horizon, inputs, model version, thresholds, analog IDs, cost assumptions and decision. |
| SIG-08 | Should | Support uncertainty-calibrated directional probabilities with reliability diagrams and Brier scores; do not display uncalibrated similarity scores as probabilities. |

### 8.2 Proposed decision policy

Let m be expected gross excess return, c estimated round-trip cost, b a validated margin and [L,U] an uncertainty interval for the expected excess return (not the range of individual outcomes).

| Decision | Illustrative gate |
|---|---|
| BUY | All data and risk gates pass, m > c+b and L > 0; analog/model agreement policy passes. |
| SELL / AVOID | All data gates pass, m < -(c+b) and U < 0; evaluate exit costs/holding context separately for owned positions. |
| HOLD | Inputs are adequate but the evidence does not pass either directional gate, or risk constraints block entry. |
| INSUFFICIENT DATA | Critical data, support, match quality or uncertainty estimation fails. |

This is a conservative research policy; thresholds must be validated and may produce few signals. Positive excess return does not imply positive absolute return. A long-only implementation must explicitly define its cash/benchmark exposure and holding rules.

## 9. Explainability and user trust

| ID | Priority | Requirement / acceptance criterion |
|---|---|---|
| EXP-01 | Must | Display signed contributions to predicted return with raw feature values, expected values, units and lookbacks. |
| EXP-02 | Must | For a linear model, show baseline/intercept plus coefficient × feature contributions; for supported nonlinear models, use documented local attribution (e.g., SHAP) with background data from the training period. |
| EXP-03 | Must | Reconcile displayed prediction contributions to the model output within numerical tolerance; show analog weighting and ensemble weights separately. |
| EXP-04 | Must | Distinguish anomaly drivers, similarity drivers, return prediction drivers and risk/decision gates. |
| EXP-05 | Must | Explain why the decision was made and why alternatives were rejected, including costs and uncertainty. |
| EXP-06 | Should | Provide a what-if feature perturbation view within plausible historical support; label it sensitivity analysis, not a causal intervention or live signal. |
| EXP-07 | Must | Export a timestamped evidence snapshot with inputs, score, model output, analogs, data limitations and explanation. |

### 9.1 Illustrative explanation (synthetic data only)

Query: XYZ on a selected historical date; horizon: five sessions. The point is at the 98th anomaly percentile, with residual price deviation -2.1 standard deviations, relative volume +1.8 standard deviations and sector-relative deviation -1.4 standard deviations. The market is in an elevated-volatility regime.

| Evidence | Illustrative value |
|---|---:|
| Eligible analogs / effective sample size | 30 / 19 |
| Analog weighted mean excess return | +0.80% |
| Analog weighted median | +0.55% |
| Analog empirical 10th–90th percentiles | -2.70% to +3.10% |
| Linear-model estimate | +1.00% |
| Equal-weight ensemble estimate | +0.90% |
| Round-trip estimated cost | 0.20% |
| Estimated net excess return | +0.70% |
| Estimated mean uncertainty interval | -0.30% to +2.10% |
| Decision | HOLD: lower uncertainty bound is negative |

Example model contribution breakdown: intercept +0.10 percentage points; residual reversal +0.75; abnormal volume +0.25; sector divergence +0.20; volatility regime -0.30; total +1.00 percentage points. The analog distribution and contribution values are invented solely to demonstrate the interface. No empirical model has been trained.

## 10. Backtesting, model validation and research integrity

| ID | Priority | Requirement / acceptance criterion |
|---|---|---|
| TEST-01 | Must | Use chronological walk-forward training, validation and test folds; reserve a final untouched test period. No random stock-date split. |
| TEST-02 | Must | Purge overlapping forward labels at fold boundaries; use embargo where relevant to the experiment. Fit scalers, feature selection, PCA and models inside each fold. |
| TEST-03 | Must | Simulate next executable entry, corporate actions, trading holidays, missing opens, delisting treatment, transaction costs and slippage. No same-close fills for signals generated after close. |
| TEST-04 | Must | Compare against buy-and-hold total-return benchmark, equal-weight eligible universe, simple momentum/reversal and regime-only/analog-only baselines. |
| TEST-05 | Must | Report net CAGR, volatility, Sharpe (risk-free convention documented), maximum drawdown, turnover, excess return, rank IC, coverage and signal calibration when applicable. |
| TEST-06 | Must | Report performance by horizon, sector, regime and calendar period, including worst periods and losing trades. |
| TEST-07 | Must | Perform ablation: remove each feature family, remove regime conditioning, remove anomaly score, compare analog-only and model-only. |
| TEST-08 | Must | Evaluate sensitivity to transaction costs, similarity thresholds, windows and hyperparameters; track all experiments and account for multiple testing. |
| TEST-09 | Must | Use dependence-aware uncertainty estimates for key performance metrics; disclose sample size and limitations. |
| TEST-10 | Must | Block promotion of models with leakage, unsupported data coverage or failed validation checks; distinguish exploratory from confirmed results. |
| TEST-11 | Should | Paper-trade using immutable, timestamped signals and compare forward results against historical expectations before considering deployment. |
| TEST-12 | Must | Reproduce an experiment from recorded source snapshots, code commit, parameters, model artifacts, random seed and universe version. |

Proposed research gates (not guaranteed performance): positive net excess return on untouched data; evidence of incremental predictive value versus simpler baselines; acceptable drawdown under predeclared limits; robustness to higher cost assumptions; adequate coverage across market regimes. Set numerical go/no-go criteria before viewing final test results. A failed strategy is a valid research outcome.

## 11. Architecture and technical design constraints

### 11.1 Proposed architecture

```text
 Public sources → Provider adapters → Raw immutable Parquet snapshots
                                        ↓
                         Point-in-time feature pipeline (Polars)
                                        ↓
                           DuckDB analytical store / metadata
                                        ↓
                 ┌──────────────────────┼─────────────────────┐
                 ↓                      ↓                     ↓
          Anomaly engine         Analog search         Return model
                 └──────────────────────┼─────────────────────┘
                                        ↓
                            Decision & explanation service
                                        ↓
                          FastAPI → Interactive browser UI
                                        ↑
                  Backtest runner / experiment registry / replay
```

Recommended stack (replaceable implementation choices): Python, NumPy, Polars, DuckDB/Parquet, SciPy, scikit-learn, statsmodels, FastAPI, React/TypeScript with Plotly.js WebGL (or Dash for a faster Python-only MVP), pytest, Git and a local scheduler. No mandatory GPU or paid cloud service. Initial nearest-neighbor search can use vectorized exact distances after whitening; introduce approximate indexing only after measuring retrieval error and performance.

### 11.2 Logical records

| Record | Required key fields |
|---|---|
| Security / universe membership | security_id, ticker, valid_from/to, sector, membership source |
| Market bar | security_id, session, OHLCV, corporate-action references, available_at, source snapshot |
| Feature snapshot | security_id, as_of, feature_version, values, availability flags, provenance |
| Model artifact | model_id, fitted_at, training cutoff, configuration, scaler/covariance/projection, metrics |
| Observation | observation_id, feature snapshot ID, model ID, anomaly score, percentile, regime |
| Analog match | query ID, analog ID, distance components, rank, weight, horizon, outcome availability |
| Signal | signal_id, observation ID, model ID, expected returns, uncertainty, costs, decision, reason codes |
| Experiment / trade | experiment ID, data/model versions, fold, configuration, execution timestamps, returns, costs |

### 11.3 Proposed API contracts

| Endpoint | Purpose |
|---|---|
| GET /v1/securities | Search securities and available coverage |
| GET /v1/scanner?as_of=&horizon= | Ranked signal overview |
| GET /v1/observations/{id} | Observation features and anomaly metadata |
| GET /v1/observations/{id}/projection | Plot coordinates, axis metadata and sampled reference points |
| GET /v1/observations/{id}/analogs | Eligible analogs, distances, outcomes and summary statistics |
| GET /v1/observations/{id}/explanation | Prediction attribution and decision evidence |
| POST /v1/experiments | Submit versioned research configuration |
| GET /v1/experiments/{id} | Status, metrics, trades and reproducibility metadata |
| GET /v1/health/data | Data freshness, provider failures and coverage |

All historical endpoints must enforce the requested as-of boundary on the server. Return explicit model IDs, source timestamps, units, warnings and error codes. Export CSV/JSON and a human-readable evidence report. Read-only exploration must not alter stored model artifacts.

## 12. Nonfunctional requirements

| ID | Category | Proposed acceptance target |
|---|---|---|
| NFR-01 | Cost | Core workflow uses no paid data subscriptions or mandatory paid infrastructure; document quotas and potential deployment costs. |
| NFR-02 | Performance | On a reference 4-core, 16 GB RAM laptop, cached single-stock exploration and analog retrieval each target p95 ≤ 2 s; initial plot ≤ 3 s for 10,000 displayed points. Benchmark with a defined fixture. |
| NFR-03 | Scale | Support a pilot of 500 stocks × approximately 2,500 daily sessions; use columnar storage and bounded in-memory operations. |
| NFR-04 | Reliability | Failed refreshes retain the last valid snapshot and show a stale-data warning; repeated jobs are idempotent. |
| NFR-05 | Reproducibility | Same data snapshot, code, seed and configuration reproduce results within documented floating-point tolerance. |
| NFR-06 | Accessibility | Provide keyboard-accessible filters, textual data alternatives, readable contrast, non-color anomaly markers and table-based exploration. |
| NFR-07 | Security | Bind local service to localhost by default; protect API keys with environment variables; validate inputs; no secrets in exports/logs. Public deployment requires separate authentication and threat model. |
| NFR-08 | Maintainability | Separate data adapters, features, scoring, search, decisions, backtests and UI; typed schemas and automated CI tests. |
| NFR-09 | Transparency | Every displayed signal identifies its as-of time, model version, horizon, uncertainty, data limitations and source provenance. |
| NFR-10 | Data freshness | Schedule refresh after provider end-of-day availability; display last complete session and disable fresh signals when critical inputs exceed a configured staleness limit. |

## 13. Acceptance tests and traceability

| Test | Scenario and expected result | Requirements |
|---|---|---|
| AT-01 | A known synthetic outlier is scored above central observations and selected marker is visible in 3D. | ANOM-01, VIS-01–02 |
| AT-02 | Select an historical point; all linked panels update to the same observation ID. | VIS-05, SIM-06, EXP-07 |
| AT-03 | Change visual axes; full-space analog ranks and stored signal remain unchanged. | VIS-03, VIS-07, SIM-01 |
| AT-04 | Two observations look close in projection but differ materially in regime; full-space matching distinguishes them. | VIS-12, SIM-02 |
| AT-05 | A future observation is injected as a perfect match; it is excluded. An earlier but unmatured outcome is also excluded. | DATA-06, SIM-05, TEST-02 |
| AT-06 | Closest historical matches include losses; all cases and downside quantiles are displayed. | SIM-08–09 |
| AT-07 | All nearest candidates are distant or concentrated in one event; quality gate returns INSUFFICIENT DATA. | SIM-10–11, SIG-04 |
| AT-08 | Signed linear contributions sum to predicted return; cost and risk gates explain final action. | EXP-01–05, SIG-03 |
| AT-09 | Positive expected return but lower bound below threshold produces HOLD under the default policy. | SIG-02–03 |
| AT-10 | Historical macro revision published after the query date is not visible to historical features. | DATA-06, TEST-01 |
| AT-11 | Split/dividend fixture and missing next open produce documented execution and total returns. | DATA-04, TEST-03 |
| AT-12 | Identical experiment replay reproduces scores, analog IDs and simulated trades. | TEST-12, NFR-05 |
| AT-13 | Data provider fails; cached view remains usable and new stale-data signals are suppressed. | DATA-08, SIG-04, NFR-04 |
| AT-14 | Survivor-only universe fixture clearly warns on research metrics and exports. | DATA-07, TEST-10 |
| AT-15 | Outcome coloring is unavailable in normal replay until outcome eligibility; hindsight mode is explicitly marked. | VIS-10, SIM-05 |
| AT-16 | Cost-free local deployment and target-size performance benchmark are demonstrated. | NFR-01–03 |

## 14. Development roadmap

| Milestone | Deliverable | Exit criterion |
|---|---|---|
| M0: Data feasibility | Provider policy/coverage audit, small historical dataset, point-in-time conventions | Document viable sources, gaps and fallback; no paid dependency |
| M1: Visual explorer | Data adapters, feature pipeline, interpretable 3D scatter, linked point detail | AT-01–03 pass with synthetic and real data |
| M2: Historical analog lab | Regime features, full-space distances, ranked analogs, outcome distributions | AT-04–07 and AT-15 pass |
| M3: Explainable signals | Baseline return models, gates, contributions, scanner | AT-08–09 pass; evidence exports reproducible |
| M4: Research validation | Walk-forward backtest, leakage tests, cost modeling, ablation | AT-10–14 pass; report negative as well as positive results |
| M5: Operational pilot | Refresh jobs, data health, paper portfolio, performance testing | AT-16 pass; documented limitations and prospective evaluation plan |

The first usable product should be the visual explorer plus analog lab, even before a reliable return prediction model exists. This makes the research tool useful without prematurely presenting unvalidated trading recommendations.

## 15. Risks, open decisions and limitations

| Issue | Mitigation / decision needed |
|---|---|
| Free historical data may exclude delisted securities | Audit coverage; limit claims to observed universe; consider a prospective universe recorded from launch. |
| Macro releases and corporate filings may be revised | Use vintages and actual availability timestamps; exclude features with unknown historical timing. |
| Similar-looking states may have different latent causes | Match context, show disagreement, uncertainty and weak-match abstention; do not claim causality. |
| Historical analogs may be highly dependent | Cluster by event/date/sector, report concentration and use dependence-aware inference. |
| 3D projection can distort distance | Use full-space matching, expose projection quality and provide raw feature comparisons. |
| Repeated tuning may overfit | Experiment log, predeclared tests, untouched evaluation and prospective paper trading. |
| Public data rights differ by provider | Verify terms before deployment; personal research is not a blanket redistribution permission. |
| Trading strategy may have no predictive edge | Treat failure as a legitimate finding; retain exploration and diagnostic functionality. |
| Benchmark and holding policy | Proposed SPY/market total return and sector controls; decide benchmark, cash policy and whether SELL applies only to owned positions. |
| Model parameters | Proposed K=30, 95th percentile threshold, 60/40 stock/environment weighting; validate rather than assume optimality. |
| Hosting and audience | Local single-user MVP assumed; multi-user access, authentication and licensing require separate requirements. |

## 16. Definition of done

The MVP is complete when a user can select a stock and historical/current date, locate its observation within a navigable 3D reference cloud, inspect why it is unusual, retrieve eligible historical observations in similar market environments, compare their subsequent returns (including adverse outcomes), inspect a reproducible and uncertainty-aware directional decision or abstention, and export the evidence. The system must pass the point-in-time and leakage tests and disclose material source gaps. A profitable trading strategy is not a prerequisite for software completion; it is a separate empirical research milestone.

