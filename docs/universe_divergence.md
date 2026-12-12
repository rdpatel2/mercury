# Universe divergence

Open **Research tools → Find divergences → Universe divergence**. Screen a date and select a stock in the chart, ranking, or stock picker. Simulated data has 24 stocks with planted gaps. The Yahoo Finance pilot uses a frozen holdings list and saved daily price snapshots.

## What move did peers imply?

Each row of the training matrix is a trading session and each column is a stock’s adjusted close-to-close log return. Mercury fits three principal components on the previous 120 sessions after centering and scaling each stock. On the signal date it estimates the common move from the other observed stocks. A stock’s own move cannot change its expected return.

For each stock, Mercury selects up to three peers whose training residuals have an absolute correlation of at least 0.20 with its residual. It fits a ridge regression on their residual moves, calculating both sides with the target excluded from the common-factor estimate. The ridge penalty equals the training sum of squares for each active peer. If an active peer is missing on the signal date, Mercury uses the common factors alone. The stock detail identifies the additional peers actually used.

The divergence score divides the unexplained return by a robust scale from the stock’s previous 60 daily model errors. The horizontal chart axes show two factor exposures. Height shows signed divergence. A score at or below −2 flags a laggard and a score at or above +2 flags a leader. The fit-error figures compare the basket, factors alone, and an equal-weight average of other stocks across identical stock-days in the preceding 60 sessions. They measure same-day fit given observed peer returns.

Research on sparse covariance after removing common factors motivated the peer basket. The implementation uses per-stock ridge regressions. PCA residuals, sector moves, and volume also appear in empirical research on U.S. equity convergence. [Fan, Liao and Mincheva](https://arxiv.org/abs/1201.0175) · [Avellaneda and Lee](https://math.nyu.edu/~avellane/AvellanedaLeeStatArb20090616.pdf)

## Reading shape and movement on the map

The blue wireframe describes the selected date’s in-range stock cloud in three displayed dimensions. It is centered at their average position. Its principal axes follow their sample covariance, and its radius is the empirical 90th percentile of their Mahalanobis distances, rounded up to an observed distance. This makes the shell tilt and stretch with the actual peer distribution. The red and green flags still depend solely on the signed divergence score. A stock can sit outside the wireframe and have an in-range score. Fewer than four independent positions or a flat cloud leaves the shell hidden.

Hover over a stock or choose **Inspect stock** to see its gold trail. **Trail length** accepts one to twenty trading sessions, with five selected initially. The open ring marks the earliest close and the labeled stock is the endpoint on the screen date. The readout shows the actual change in peer score and the adjusted price return between those dates.

Each earlier position uses its own day’s rolling fit and score. For display, an orthogonal Procrustes rotation aligns the three historical factor axes to the screen-date frame using stocks shared by both fits. The map displays the first two aligned exposures and the original signed score as height. A gap in observations or an unalignable fit ends the trail at the last consecutive position. The trail shows historical movement within the selected universe.

## Which past gaps resembled this one?

All three comparisons start with the same stock, direction, and a score within 0.75 of today’s. They look back up to 252 sessions and require completed outcomes. Each selects up to ten cases with nonoverlapping open-to-open holding periods.

| Comparison | What determines similarity |
| --- | --- |
| Divergence only | Distance between signed divergence scores |
| Broad market | Score distance plus the universe’s return, breadth, dispersion, and five-session average return |
| Market, sectors & gap path | Score distance plus broad market movement, sector returns relative to the peer market, and the stock’s path into the gap |

The market and sector calculations exclude the selected stock. The path uses the previous three scores’ sum, today’s change from their directional extreme, and log volume relative to the prior 20-session median. Each feature is scaled using earlier dates. Distances are continuous, so dates with opposite market signs can match. Each context-aware method applies a maximum standardized context distance of 1.5. Missing required context makes a date ineligible for that method.

## What counts as convergence?

Freeze the signal-date peer model and accumulate its daily log-return errors. A **half closure** occurs if the absolute remaining gap is at most half the original gap at any of the next five closes. A temporary recovery counts even if the gap subsequently reopens. A later day with zero error preserves the outstanding gap.

The case table also shows the fraction closed at the **exit close** and the separate **trade return**. A trade buys a laggard or shorts a leader at the next adjusted open, exits five sessions later at the adjusted open, and deducts the project’s 0.20% round-trip cost assumption. The exit close falls one session after the half-closure window. Trades use single-stock exposure without a peer hedge or separate borrow fees. The average per trade can include overlapping signals and does not represent a compounded portfolio return.

## How are probability estimates tested?

Three chronological 60-session blocks pool flagged stock signals across the universe. The interval between blocks allows the previous block’s outcomes to mature. Every historical forecast can use only matches whose exits were known by that forecast date.

1. **Choose distance weights.** Compare equal weights for market, sector and path with doubling either sector or path weight. Minimize probability error across training signals covered by all three choices. Fewer than 30 comparable cases keeps equal weights.
2. **Calibrate separately.** For each method, the starting estimate is the fraction of matched cases that closed by half, with one success and one failure added. Four equal-width probability bins use earlier closure frequencies to adjust this estimate, with ten observations’ weight retained on the starting estimate. Publishing a probability requires a flagged move, three completed matches and 30 calibration forecasts for that method.
3. **Test on later dates.** Freeze the chosen weights and calibration bins. Show prediction coverage for every method, then calculate mean probability, observed closure rate and Brier score (mean squared probability error) on the identical signals all three methods could score. The constant benchmark uses the overall closure rate from the calibration block with the same one-success, one-failure smoothing. The net trade result uses the same held-out signals.

The screen’s test window is relative to the chosen date. Overlapping screens reuse history. The pilot uses current frozen membership and historical quotes may have been revised. These comparisons measure retrospective performance on that universe. [Probability calibration](https://scikit-learn.org/stable/modules/calibration.html) · [Harvey, Liu and Zhu on multiple testing](https://www.nber.org/papers/w20592)

### Pilot check on December 10, 2026

Using the locally saved Yahoo pilot, 99 of 100 stocks received scores. Over the prior 60 sessions the basket’s mean absolute log-return error was 0.01175, versus 0.01375 for factors alone and 0.01830 for equal-weight peers.

The later test block covered September 9 through December 2, with 507 completed flagged signals. The sector-and-path method issued 296 estimates, broad-market matching issued 325, and divergence alone issued 412. All three covered 280 signals. On those same signals, the respective Brier scores were 0.2535, 0.2580, and 0.2575. The earlier overall closure rate scored 0.2546. The sector-and-path estimate averaged 41.5%, while 47.1% of gaps closed by half. The small probability-error improvement in this one window leaves its persistence across other universes and periods open.

## Sector miniverses

After screening a date, select **Peer universe** to run the same model using a single sector. The map, ranking, selected stock, historical matches and validation all use that sector’s members. Each fit has its own factor axes. Compare signed scores and counts across screens. Horizontal positions are meaningful within an individual fit.

The full-universe movement table compares its existing members by sector. A Yahoo sector screen keeps the sector’s pilot members and fills up to 16 places with additional same-sector stocks in the original ITOT CSV order. The CSV must match the pilot’s recorded digest when used. The original coverage rule requires at least 12 usable stocks and at least 70% coverage. The simulated sector screens have 16 members each and retain the original demo histories for shared tickers.

**Compare inspected miniverses** shows the expanded groups opened on the same screen date, with counts of local laggards and leaders. Daily returns give equal weight to available stocks. Five- and twenty-session returns compound those daily moves. Missing coverage leaves the affected return blank. Bars run newest first and use the same vertical scale across displayed rows.
