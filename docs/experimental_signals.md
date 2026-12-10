# Experimental pair signals

Open **Experimental signals** for timestamped predictions and the paper account. **Signals dashboard** remains the place for formally validated signals. The experimental path never consults a promotion result. The formal study endpoint rejects a design below the frozen 80% power target.

The strategy predicts the five-session return on holding the lagging stock. A BUY requires a new gap of at least 2 standard deviations, return correlation of at least 0.70, complete current prices, at most 50% change between the 60- and 120-session fitted hedge ratios, and lag-one residual correlation below 0.90. These relationship checks are exploratory screens. They do not prove a stable equilibrium. The analog gates also require 20 observations, 20 effective observations, 10 calendar blocks, sufficient similarity, at least 50% weighted profitable long-leg outcomes, expected return above 20 bps net of the modeled 20 bps costs, and a positive lower historical interval bound.

The pilot initially used same-pair analogs. The pooled model uses earlier episodes from other pairs in the lagging stock's sector with the same SPY trend direction. It compares gap size, return correlation, hedge drift, residual persistence, lagging-stock returns and market volatility. It admits only completed five-session outcomes, takes at most one analog per overlapping holding window, and gives more weight to close analogs. Reported feature contributions decompose the weighted mean relative to the unweighted mean by applying the feature weights in the displayed order. That decomposition is descriptive and order-dependent. The historical interval resamples 20-session blocks and is not a calibrated forecast interval for live trading.

Each passing BUY can queue a simulated entry at the next exchange-session open if paper risk limits permit. A position can get an experimental early SELL after an observed equilibrium crossing and sufficient historical evidence that exiting is better than holding. Otherwise the scheduled five-session exit remains. The paper account uses $100,000 of initial cash, 5% entry allocations, at most 20 positions, 10% individual and 25% sector caps, and no leverage. Missing sessions or quotes can leave marks incomplete. Missed entries are not filled retrospectively.

## Development replay

Window: December 11, 2023 through December 6, 2024. There were 244 exchange sessions with enough forward time for a five-session exit. These are historical development diagnostics using current ITOT membership and revised Yahoo prices. The expanded cohort adds 50 eligible names, prioritized by ITOT holding value and screened for at least $10 million median daily dollar volume over the latest 60-session selection window. The live collector remains on the original 100-stock pilot.

| Stage | 100 stocks | 150 stocks |
|---|---:|---:|
| Pair-sessions with sufficient history | 1,140,914 | 2,625,714 |
| Pair-sessions meeting correlation | 5,546 | 12,323 |
| Pair-sessions meeting correlation and gap | 792 | 1,942 |
| New gap events | 204 | 486 |
| After hedge stability | 156 | 346 |
| After stability and residual persistence | 79 | 177 |
| Same-pair analog gates, with or without regime conditioning | 0 | 0 |
| All experimental gates with same-sector pooled analogs | 9 | 6 |

Raw gaps occurred on 2.44 days per five sessions in the pilot and 3.67 in the expanded cohort. After stability and persistence checks, those rates were 1.29 and 2.21. Pooling cleared all remaining gates on only 0.18 and 0.12 days per five sessions, respectively, below the two-to-three-day target. The selected returns averaged -1.41% and +0.03% net, respectively. The small samples do not establish an advantage. Each screen kept the original 0.70 correlation and 2 SD gap thresholds.

For the capital-matched pair and reversal comparison, 151 predictions fell on 107 dates and 46 occupied five-session clusters. Thirty dates contained multiple predictions, and the 45 observed adjacent-date pairs had return-difference correlation of 0.02. Paired variance was 0.00680 in squared decimal returns, for an 8.24 percentage-point standard deviation. The original 252-session design had 6.5% estimated power for a 0.50 percentage-point edge. The block simulation did not reach 80% at any tested duration through 2,520 sessions. Scaling the observed block interval gives a rough indication of about 7,000 sessions, with substantial uncertainty. This extrapolation does not set a study length.

## Collection

The local user timer runs the collector after regular US closes and retries in the evening and the following morning. The collector refuses to record a prediction after its next open and writes immutable session records under `data/experimental/sessions/`. Each record includes the capture timestamp, original daily quote evidence and archived source snapshot identifiers. The computer and user timer must be available during a capture window; Yahoo data can still be late or incomplete.

Manual retry:

```bash
PYTHONPATH=backend .venv/bin/python scripts/capture_experimental.py
```

Experimental collection does not enroll a formal study. To rerun the development diagnostic, remove neither past results nor session records. The diagnostic script writes a frozen report and will not overwrite one with the same version.
