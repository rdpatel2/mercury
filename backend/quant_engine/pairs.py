"""Exploratory screening for relative dislocations between pilot stocks."""

from itertools import combinations

import numpy as np
import pandas as pd

from .providers import BAR_FIELDS, DemoProvider
from .research import HORIZONS, _adjusted_open, _aligned, calendar

ROUND_TRIP_COST = 0.002


class PairDemoProvider(DemoProvider):
    """Use one planted dislocation so the default offline screen demonstrates the workflow."""

    def __init__(self, members):
        self.leader, self.laggard = sorted(member["ticker"] for member in members)[:2]
        self.source = f"Synthetic pair demo v1 ({self.leader}, {self.laggard})"

    def history(self, ticker):
        if ticker != self.laggard:
            return super().history(ticker)
        bars = super().history(self.leader)
        residual = np.random.default_rng(23).normal(0, 0.002, len(bars))
        residual[150:-1:150] -= 0.05
        residual[-1] -= 0.06
        price_columns = [field for field in BAR_FIELDS if field != "Volume"]
        bars[price_columns] = bars[price_columns].mul(np.exp(residual), axis=0)
        return bars


def _histories(bars, symbols, as_of):
    sessions = calendar().sessions_in_range(min(bars[s].index.min() for s in symbols), as_of)
    if sessions.empty:
        raise ValueError("No sessions are available at the requested date")
    closes, opens = {}, {}
    for symbol in symbols:
        aligned = _aligned(bars[symbol], sessions)
        closes[symbol] = aligned["Adj Close"]
        opens[symbol] = _adjusted_open(aligned)
    return sessions, pd.DataFrame(closes), opens


def _historical_outcomes(z, baseline, hedge_ratio, open_left, open_right, correlation, horizon,
                         current_z, min_z, min_correlation):
    """Replay earlier dislocations in the same direction with nonoverlapping holds."""
    z = z.to_numpy()
    correlation = correlation.to_numpy()
    baseline = baseline.to_numpy()
    hedge_ratio = hedge_ratio.to_numpy()
    triggered = (z * np.sign(current_z) >= min_z) & (correlation >= min_correlation)
    signals = np.flatnonzero(triggered & ~np.r_[False, triggered[:-1]])
    net_returns, converged = [], []
    previous_exit = -1
    for signal in signals:
        entry, exit_ = signal + 1, signal + 1 + horizon
        if entry < previous_exit or exit_ >= len(z):
            continue
        prices = np.array([open_left[entry], open_right[entry], open_left[exit_], open_right[exit_]])
        if not (np.isfinite(prices) & (prices > 0)).all():
            continue
        left_entry, right_entry, left_exit, right_exit = prices
        entry_gap = np.log(left_entry) - hedge_ratio[signal] * np.log(right_entry) - baseline[signal]
        exit_gap = np.log(left_exit) - hedge_ratio[signal] * np.log(right_exit) - baseline[signal]
        converged.append(abs(exit_gap) < abs(entry_gap))
        long_return = left_exit / left_entry - 1 if current_z < 0 else right_exit / right_entry - 1
        net_returns.append(long_return - ROUND_TRIP_COST)
        previous_exit = exit_
    return {
        "count": len(net_returns),
        "convergence_rate": float(np.mean(converged)) if net_returns else None,
        "net_profit_rate": float(np.mean(np.array(net_returns) > 0)) if net_returns else None,
        "mean_net_return": float(np.mean(net_returns)) if net_returns else None,
    }


def _rolling_fit(left, right, lookback):
    prior_left, prior_right = left.shift(1).rolling(lookback), right.shift(1).rolling(lookback)
    covariance = prior_left.cov(right.shift(1))
    right_variance = prior_right.var()
    hedge_ratio = covariance / right_variance.where(right_variance > 1e-12)
    hedge_ratio = hedge_ratio.where(hedge_ratio > 0)
    baseline = prior_left.mean() - hedge_ratio * prior_right.mean()
    residual_variance = (prior_left.var() - hedge_ratio * covariance) * (lookback - 1) / (lookback - 2)
    residual_scale = np.sqrt(residual_variance.where(residual_variance > 1e-12))
    residual = left - baseline - hedge_ratio * right
    return hedge_ratio, baseline, residual, residual / residual_scale


def _chart_history(closes, z, left, right):
    display = closes[[left, right]].iloc[-252:]
    common = display.dropna()
    if common.empty:
        return []
    rebased = display / common.iloc[0] * 100
    chart = rebased.rename(columns={left: "left", right: "right"}).assign(z=z.reindex(display.index))
    return [
        {"date": date.date().isoformat(), **{key: float(value) if np.isfinite(value) else None
                                           for key, value in row.items()}}
        for date, row in chart.iterrows()
    ]


def gap_directions(z, correlated, threshold):
    return np.where(correlated & (z <= -threshold), -1,
                    np.where(correlated & (z >= threshold), 1, 0))


def screen_pairs(bars, members, as_of, *, lookback=120, min_correlation=0.7, min_z=2.0,
                 horizon=5, limit=30, include_history=True):
    if horizon not in HORIZONS:
        raise ValueError("Horizon must be 1, 5, 10, or 20 sessions")
    if lookback < 3 or not 0 <= min_correlation <= 1 or not np.isfinite(min_z) or min_z <= 0:
        raise ValueError("Invalid pair screening thresholds")
    sectors = {member["ticker"]: member["sector"] for member in members}
    symbols = sorted(symbol for symbol in sectors if symbol in bars and not bars[symbol].empty
                     and bars[symbol].index.min() <= as_of)
    if len(symbols) < 2:
        raise ValueError("At least two pilot stocks need history at the requested date")
    sessions, closes, opens = _histories(bars, symbols, as_of)
    if len(sessions) < lookback + 2:
        raise ValueError(f"At least {lookback + 2} sessions are needed for the selected lookback")

    log_prices = np.log(closes)
    log_returns = log_prices.diff()
    prior_returns = log_returns.iloc[-lookback - 1:-1]
    eligible = [symbol for symbol in symbols if pd.notna(closes[symbol].iloc[-1])
                and prior_returns[symbol].notna().all()]
    if len(eligible) < 2:
        raise ValueError("Fewer than two pilot stocks have complete prices through the requested session")
    correlations = prior_returns[eligible].corr(min_periods=lookback)
    candidates = []
    correlated_pairs = 0
    for left, right in combinations(eligible, 2):
        correlation = correlations.at[left, right]
        if not np.isfinite(correlation) or correlation < min_correlation:
            continue
        correlated_pairs += 1
        # Rank on the current window first. Full rolling replays are needed only for displayed pairs.
        beta, baseline, residual, z = _rolling_fit(
            log_prices[left].iloc[-lookback - 1:], log_prices[right].iloc[-lookback - 1:], lookback,
        )
        current_z = z.iloc[-1]
        if np.isfinite(current_z) and abs(current_z) >= min_z:
            candidates.append(dict(
                left=left, right=right, left_sector=sectors[left], right_sector=sectors[right],
                laggard=left if current_z < 0 else right, z_score=float(current_z),
                residual=float(residual.iloc[-1]), hedge_ratio=float(beta.iloc[-1]),
                intercept=float(baseline.iloc[-1]),
                correlation=float(correlation),
            ))
    candidates.sort(key=lambda item: (-abs(item["z_score"]), item["left"], item["right"]))
    displayed = candidates[:limit]
    for candidate in displayed:
        left, right = candidate["left"], candidate["right"]
        beta, baseline, _, z = _rolling_fit(log_prices[left], log_prices[right], lookback)
        prior_correlation = log_returns[left].shift(1).rolling(lookback).corr(log_returns[right].shift(1))
        directions = gap_directions(z.to_numpy(), prior_correlation.to_numpy() >= min_correlation, min_z)
        candidate["new_signal"] = bool(directions[-1] and directions[-1] != directions[-2])
        if not include_history:
            continue
        candidate["history"] = _historical_outcomes(
            z, baseline, beta, opens[left], opens[right], prior_correlation, horizon,
            candidate["z_score"], min_z, min_correlation,
        )
        candidate["chart"] = _chart_history(closes, z, left, right)
    return {
        "as_of": sessions[-1].date().isoformat(), "pairs": displayed,
        "universe_size": len(sectors), "eligible_stocks": len(eligible),
        "excluded_tickers": sorted(set(sectors) - set(eligible)), "correlated_pairs": correlated_pairs,
        "qualified_pairs": len(candidates), "lookback": lookback, "min_correlation": min_correlation,
        "min_z": min_z, "horizon": horizon, "round_trip_cost": ROUND_TRIP_COST,
        "validated": False, "model_version": "rolling-log-price-ols-v1",
    }
