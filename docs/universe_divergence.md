# Universe divergence

Open **Research tools → Find divergences → Universe divergence**. **Simulated data** generates 24 stocks with shared moves and planted divergences. **Yahoo Finance pilot** uses the existing frozen holdings and saved price snapshots. Only completed exchange sessions enter the model.

## Model and market comparison

Each row of the training matrix is a trading session, and each column is a stock’s adjusted close-to-close log return. The model fits three principal components on the previous 120 sessions after centering and scaling each stock. On the screen date, it estimates the shared move separately for each stock using all other covered stocks. The divergence score divides the resulting log-return difference by a robust scale estimated from the stock’s preceding rolling prediction errors. The chart displays the first two factor exposures on the horizontal axes and the signed score vertically. The ±2 band is a display threshold.

The **Average fit error** and **Simple peer error** compare the same stock-days over the preceding 60 sessions. The simple baseline uses the equal-weighted return of the other observed stocks. These figures measure how well the model explains the selected stock given the other stocks’ moves on the same day. Variance explained in the training window is shown separately.

The residual approach follows the research direction in [Avellaneda and Lee’s study of PCA and sector ETF signals](https://math.nyu.edu/~avellane/AvellanedaLeeStatArb20090616.pdf). Mercury uses a fixed three-factor model and excludes the scored stock when estimating that day’s shared move. Published trading results refer to the authors’ strategy and sample. [Kenneth French’s daily industry portfolios](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.HTML) provide a reference for evaluating sector benchmarks in a later validation. [Harvey, Liu and Zhu’s work on multiple testing](https://www.nber.org/papers/w20592) motivates freezing settings before evaluating a held-out trading period.

## Historical matches and outcomes

Both comparisons use the selected stock and look back up to 252 sessions. Eligible dates have the same sign and a score within 0.75 of the screen-date score. **Divergence only** ranks by score distance. **Similar market** also compares the universe's daily average return, five-day average, breadth, and dispersion. Each feature is scaled using prior sessions, and the method excludes cases beyond the market-distance cutoff. Near-flat sessions on opposite sides of zero can match. Each cohort shows up to ten cases with nonoverlapping holding periods.

The modeled stock return runs from the next adjusted open to the adjusted open five sessions later, before costs. Only exits on or before the screen date are eligible. Convergence freezes the signal-date fit, then tracks the cumulative log-return difference through the exit close. A zero residual on a later day leaves the existing gap intact. The percentage closed can be negative when the gap widens.

Historical screens use the current frozen pilot membership, and historical quote revisions are unverified. This first release shows historical evidence for a selected stock and the more restrictive comparison group. A universe-wide strategy backtest, net long and short performance, and held-out validation are separate milestones.
