# Pair strategy release criteria

The production strategy is a long-only pair rule. Historical pair screens and replay are research tools. BUY requires the entry rule to pass prospective promotion. Early SELL requires a separate prospective improvement test and an explicitly tracked holding. A scheduled exit remains the control, and the drawdown gate does not liquidate positions.

| Milestone | State |
|---|---|
| Freeze pilot membership, preserve Yahoo snapshots, render pair gaps and run fixed five-session replay | Available locally. Historical membership and revisions remain unverified. |
| Freeze chronological historical runs, compare against price reversal and SPY, and seal the test | Available. Historical and previously viewed dates supply research and power-planning evidence only. |
| Estimate prospective power and freeze the study configuration and evidence dates | Available. The 252-session pilot must meet the frozen power target and sample requirements to qualify for promotion. |
| Capture point-in-time forecasts and first observed daily market data | Available after study setup. The application rejects retrospective capture after the next open and retains each day's snapshot digest. Sanctioned forward evidence consists of recorded forecasts and observed daily outcomes, subject to coverage and Yahoo data quality. |
| Compare the fixed exit with early equilibrium crossing | Available in the prospectively recorded study. Early exit uses the next available open capped at the original horizon. The report distinguishes a crossing supported by price movement under the fixed fit from a crossing that requires the newly fitted equilibrium. |
| Emit stock signals through the validated live path | Implemented with promotion, freshness, position and allocation gates. The path remains locked while prospective evidence is insufficient. Automatic trade execution is outside scope. |

## Frozen design

The planned observation period is 252 exchange sessions, with six more sessions for remaining five-session outcomes. There is one formal review and no performance-based extension. The minimums are 60 matched signal dates, 200 matured funded predictions, and 50 nonempty blocks of five consecutive exchange sessions, anchored to the enrollment start. A pre-study moving-block bootstrap based on development data can increase those minimums. It targets power of 80% for a 0.50 percentage-point paired improvement and does not set the observed return hurdle. An estimated power below target at 252 sessions blocks promotion.

The promotion test equal-weights signal dates and resamples 20-session contiguous blocks of the daily series, preserving the grouped outcomes within each date. Positive lower 95% bounds are required for net trade returns, the matched SPY difference, and the paired improvement over price reversal. One review avoids multiple looks. All required data must be captured and all matched executions must be observable. The code and policy are hashed or recorded before enrollment. A material change requires another study.

Pair and reversal submissions use the same stock universe, cash, costs, next-open entry and fixed exit schedule and the same 20-position, 5% entry, 10% individual, and 25% sector limits. Paired allocations are attempted in descending gap size and only if both accounts can fund the match. Reversal chooses the lowest trailing five-session return still eligible under its portfolio limits. SPY is matched over the same trade timestamps and has a separate capital-matched diagnostic equity curve. The early arm uses identical entries and stakes to the fixed arm, with unused proceeds held in cash. No capital is reallocated because an exit happened early.

Net portfolio performance must be positive at 20 and 40 bps. Drawdown above 15% and other portfolio limit breaches block promotion, even after recovery. Daily equity includes open positions, cash, first observed opens and closes, post-entry splits and dividends, and actual modeled entry and exit cost charges. Missing observations block validation instead of substituting retrospective prices. Early SELL also requires a positive lower 95% bound versus scheduled exits, sufficient triggered dates, and independent portfolio and cost checks.

## Operation

Use **Prospective study** to estimate power from a saved Yahoo development run, inspect the answer, and explicitly freeze a study. The view exposes operational counts before the one-time review. Start/end dates and evidence remain local under `data/pair-forward/`. After a study starts, capture daily with the UI or run this after the market closes and before the next scheduled open:

```bash
PYTHONPATH=backend .venv/bin/python scripts/capture_pair_session.py
```

The command is safe to retry and works without a browser. For an unattended study, run it from a local scheduler after closing prices are published, with retries before the next open. Keep the machine and market-data connection available. Any session that was missed entirely remains a hole in the frozen study. A passing result would unlock the live page for manual fill tracking and signal review. This is a local research application with no connection to a brokerage account.
