"""Development-only frequency and rejection diagnostics, with no promotion effects."""

from collections import defaultdict
from itertools import combinations

import numpy as np
import pandas as pd

from .experimental import (
    COST, HOLD, LOOKBACK, MIN_CORRELATION, MIN_GAP, _analog_estimate, _relation, forecast_gates,
    build_analog_pool, pooled_forecast,
)
from .pairs import _histories, gap_directions
from .pair_validation import block_interval


def _summarize(events, sessions):
    dates = defaultdict(set)
    returns = []
    for session, ticker, net in events:
        dates[session].add(ticker)
        returns.append(net)
    trades = len(returns)
    return {"pair_events": trades, "signal_dates": len(dates),
            "distinct_stock_dates": sum(map(len, dates.values())),
            "days_per_five_sessions": 5 * len(dates) / sessions,
            "mean_net_return": float(np.mean(returns)) if trades else None}


def replay_diagnostics(bars, members, start, end):
    symbols = sorted(member["ticker"] for member in members if member["ticker"] in bars and not bars[member["ticker"]].empty)
    dates, closes, openings = _histories(bars, symbols + ["SPY"], end)
    eligible_dates = (dates >= start) & (np.arange(len(dates)) + HOLD + 1 < len(dates))
    check_count = int(eligible_dates.sum())
    if not check_count:
        raise ValueError("No complete five-session outcomes in the development window")
    logs = np.log(closes)
    returns = logs.diff()
    complete = returns.shift(1).notna().rolling(LOOKBACK).sum().eq(LOOKBACK) & logs.notna()
    trend = logs["SPY"].diff(20)
    market_up = trend.ge(0).astype(float).where(trend.notna())
    vol = returns["SPY"].rolling(20).std()
    sectors = {member["ticker"]: member["sector"] for member in members}
    pool = build_analog_pool(logs, openings, dates, sectors, market_up, vol)
    counts = dict(covered_pair_sessions=0, correlation_pair_sessions=0, gap_pair_sessions=0,
                  fresh_gap_events=0, missing_outcome_events=0)
    ladder = defaultdict(list)
    rejected = defaultdict(int)
    for left, right in combinations(symbols, 2):
        coverage = (complete[left] & complete[right]).to_numpy()
        counts["covered_pair_sessions"] += int((eligible_dates & coverage).sum())
        pair_corr = returns[left].shift(1).rolling(LOOKBACK).corr(returns[right].shift(1)).to_numpy()
        correlated = coverage & (pair_corr >= MIN_CORRELATION)
        if not (correlated & eligible_dates).any():
            continue
        counts["correlation_pair_sessions"] += int((correlated & eligible_dates).sum())
        _, _, z, corr, drift, persistence = _relation(logs, left, right)
        directions = gap_directions(z.to_numpy(), correlated, MIN_GAP)
        counts["gap_pair_sessions"] += int((eligible_dates & (directions != 0)).sum())
        for direction, ticker in ((-1, left), (1, right)):
            along = directions == direction
            triggers = along & ~np.r_[False, along[:-1]]
            events = np.flatnonzero(eligible_dates & triggers)
            if not len(events):
                continue
            days = pd.DataFrame({"gap": z.abs(), "correlation": corr, "hedge_drift": drift,
                                 "persistence": persistence, "stock_return_5": logs[ticker].diff(5),
                                 "stock_return_1": logs[ticker].diff(), "market_volatility": vol})
            opens = openings[ticker]
            for i in events:
                counts["fresh_gap_events"] += 1
                entry, exit_ = opens[i + 1], opens[i + HOLD + 1]
                if not np.isfinite(entry) or not np.isfinite(exit_) or min(entry, exit_) <= 0:
                    counts["missing_outcome_events"] += 1
                    continue
                event = (i, ticker, exit_ / entry - 1 - COST)
                ladder["base"].append(event)
                if not np.isfinite(drift.iloc[i]) or drift.iloc[i] > .50:
                    rejected["hedge_stability"] += 1
                    continue
                ladder["stable"].append(event)
                if not np.isfinite(persistence.iloc[i]) or persistence.iloc[i] >= .90:
                    rejected["residual_reversion"] += 1
                    continue
                ladder["stable_and_reverting"].append(event)
                for conditioned in (False, True):
                    forecast = _analog_estimate(days.iloc[:i + 1], market_up.iloc[:i + 1], opens[:i + 1],
                                                dates[:i + 1], triggers[:i + 1], regime_conditioned=conditioned)
                    gates = forecast_gates(forecast)
                    for definition in gates:
                        if not definition["passed"]:
                            if conditioned:
                                rejected[definition["name"]] += 1
                            break
                    else:
                        ladder["experimental_regime" if conditioned else "experimental_unconditioned"].append(event)
                    if conditioned and all(definition["passed"] for definition in gates[:3]):
                        ladder["historical_recovery"].append(event)
                estimate = pooled_forecast(pool, sectors[ticker], left, right, days.iloc[i].to_numpy(),
                                           i, dates, float(market_up.iloc[i]))
                for definition in forecast_gates(estimate):
                    if not definition["passed"]:
                        rejected["pool_" + definition["name"]] += 1
                        break
                else:
                    ladder["experimental_sector_pool"].append(event)
    stages = ("base", "stable", "stable_and_reverting", "historical_recovery",
              "experimental_unconditioned", "experimental_regime", "experimental_sector_pool")
    return {"stocks": len(symbols), "sessions_with_mature_outcomes": check_count, "funnel": counts,
            "first_rejection": dict(rejected),
            "results": {stage: _summarize(ladder[stage], check_count) for stage in stages}}


def dependence_summary(daily, counts, plan):
    observed = np.isfinite(daily)
    paired = daily[observed]
    previous = daily[:-1]
    current = daily[1:]
    matched_lag = np.isfinite(previous) & np.isfinite(current)
    interval = block_interval(daily)
    implied = None
    if interval is not None:
        standard_error = (interval[1] - interval[0]) / (2 * 1.95996398454)
        # Scaling diagnostic only; the simulated power plan remains the actual design gate.
        implied = int(np.ceil(len(daily) * (2.80158 * standard_error / plan["minimum_effect"]) ** 2))
    return {
        "matched_dates": int(observed.sum()), "predictions": int(counts.sum()),
        "multi_prediction_dates": int((counts > 1).sum()),
        "predictions_per_matched_date": float(counts.sum() / observed.sum()),
        "event_clusters": len(set(np.flatnonzero(observed) // HOLD)),
        "paired_variance": float(np.var(paired, ddof=1)),
        "adjacent_date_pairs": int(matched_lag.sum()),
        "adjacent_date_correlation": float(np.corrcoef(previous[matched_lag], current[matched_lag])[0, 1]),
        "paired_sd": float(np.std(paired, ddof=1)),
        "rough_required_sessions_from_block_width": implied,
        "power": plan,
    }
