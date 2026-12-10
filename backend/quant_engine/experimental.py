"""Explainable historical analog forecasts. Decisions here are experimental only."""

from itertools import combinations
import math

import numpy as np
import pandas as pd

from .pairs import _histories, _rolling_fit, gap_directions

LOOKBACK = 120
HOLD = 5
COST = .002
MIN_CORRELATION = .70
MIN_GAP = 2.0
MIN_ANALOGS = 20
MIN_BLOCKS = 10
MIN_EDGE = .002
MODEL = "pair-analog-pool-v2"

FEATURES = {
    "gap": ("Gap (standard deviations)", 1.0),
    "correlation": ("Trailing return correlation", .15),
    "hedge_drift": ("Relative hedge-ratio drift", .35),
    "persistence": ("Residual lag-one correlation", .30),
    "stock_return_5": ("Laggard five-session log return", .05),
    "stock_return_1": ("Laggard one-session log return", .025),
    "market_volatility": ("SPY daily realized volatility", .01),
}


def _number(value):
    return float(value) if np.isfinite(value) else None


def gate(name, passed, detail):
    return {"name": name, "passed": bool(passed), "detail": detail}


def _relation(logs, left, right):
    first, second = logs[left], logs[right]
    beta, alpha, residual, z = _rolling_fit(first, second, LOOKBACK)
    short_beta, _, _, _ = _rolling_fit(first, second, LOOKBACK // 2)
    corr = first.diff().shift(1).rolling(LOOKBACK).corr(second.diff().shift(1))
    drift = (short_beta / beta - 1).abs()
    persistence = residual.shift(1).rolling(60).corr(residual.shift(2))
    return beta, alpha, z, corr, drift, persistence


def _interval(outcomes, weights, labels):
    groups = np.unique(labels)
    if len(groups) < MIN_BLOCKS:
        return None
    group_index = np.searchsorted(groups, labels)
    means = np.bincount(group_index, weights=weights * outcomes)
    masses = np.bincount(group_index, weights=weights)
    sampled = np.random.default_rng(42).integers(0, len(groups), size=(1000, len(groups)))
    draws = means[sampled].sum(axis=1) / masses[sampled].sum(axis=1)
    return np.quantile(draws, [.025, .975]).tolist()


def _analog_estimate(features, market_up, opens, sessions, triggers, *, regime_conditioned=True):
    values = features.to_numpy()
    active = np.flatnonzero(triggers & np.isfinite(values).all(axis=1))
    active = active[active + HOLD + 1 < len(values)]
    active = active[np.isfinite(opens[active + 1]) & np.isfinite(opens[active + HOLD + 1])
                    & (opens[active + 1] > 0) & (opens[active + HOLD + 1] > 0)]
    if regime_conditioned:
        trend = market_up.to_numpy()
        active = active[np.isfinite(trend[active]) & (trend[active] == trend[-1])]
    if not len(active) or not np.isfinite(values[-1]).all():
        return None
    return _weighted_forecast(
        values[active], values[-1], active,
        opens[active + HOLD + 1] / opens[active + 1] - 1 - COST, sessions,
    )


def _weighted_forecast(values, query, positions, outcomes, sessions, symbols=None):
    if not len(values) or not np.isfinite(query).all():
        return None
    distances = np.square(np.clip((values - query) / [info[1] for info in FEATURES.values()], -1000, 1000))
    ranks = np.argsort(distances.mean(axis=1), kind="stable")
    kept = []
    for rank in ranks:
        if all(abs(positions[rank] - positions[existing]) >= HOLD for existing in kept):
            kept.append(rank)
        if len(kept) == 40:
            break
    selected = positions[kept]
    outcomes = outcomes[kept]
    expected = float(outcomes.mean())
    baseline = expected
    log_weights = np.zeros(len(kept))
    contributions = []
    for column, (name, (label, _)) in enumerate(FEATURES.items()):
        log_weights -= distances[kept, column] / 2
        weights = np.exp(np.maximum(-700, log_weights - log_weights.max()))
        weights /= weights.sum()
        updated = float(weights @ outcomes)
        contributions.append({"feature": name, "label": label, "value": _number(query[column]),
                              "net_return_contribution": updated - expected})
        expected = updated
    blocks = selected // 20
    return {
        "expected_net": expected, "baseline_net": baseline,
        "interval_95": _interval(outcomes, weights, blocks), "features": contributions,
        "effective_analogs": float(1 / np.square(weights).sum()),
        "blocks": int(len(np.unique(blocks))), "count": len(kept),
        "profit_frequency": float(weights @ (outcomes > 0).astype(float)),
        "median_distance": float(np.median(np.sqrt(distances[kept].mean(axis=1)))),
        "analog_scope": "other pairs in the laggard's sector" if symbols is not None else "same pair",
        "analogs": [{"signal": sessions[i].date().isoformat(), "entry": sessions[i + 1].date().isoformat(),
                     "exit": sessions[i + HOLD + 1].date().isoformat(), "net_return": float(net),
                     "weight": float(weight), "pair": symbols[source] if symbols is not None else None}
                    for source, i, net, weight in zip(kept, selected, outcomes, weights, strict=True)],
    }


def _feature_frame(logs, laggard, z, corr, drift, persistence, market_volatility):
    return pd.DataFrame({
        "gap": z.abs(), "correlation": corr, "hedge_drift": drift, "persistence": persistence,
        "stock_return_5": logs[laggard].diff(5), "stock_return_1": logs[laggard].diff(),
        "market_volatility": market_volatility,
    })


def build_analog_pool(logs, opens, sessions, sectors, market_up, market_volatility):
    available = sorted(set(sectors) & set(logs.columns))
    returns = logs.diff().shift(1)
    by_sector = {}
    for left, right in combinations(available, 2):
        corr = returns[left].rolling(LOOKBACK).corr(returns[right])
        if not corr.ge(MIN_CORRELATION).any():
            continue
        _, _, z, corr, drift, persistence = _relation(logs, left, right)
        directions = gap_directions(z.to_numpy(), corr.to_numpy() >= MIN_CORRELATION, MIN_GAP)
        for sign, ticker in ((-1, left), (1, right)):
            along = directions == sign
            index = np.flatnonzero(along & ~np.r_[False, along[:-1]])
            index = index[index + HOLD + 1 < len(sessions)]
            if not len(index):
                continue
            features = _feature_frame(logs, ticker, z, corr, drift, persistence, market_volatility).to_numpy()
            op = opens[ticker]
            index = index[(op[index + 1] > 0) & (op[index + HOLD + 1] > 0) & np.isfinite(features[index]).all(axis=1)]
            group = by_sector.setdefault(sectors[ticker], [])
            for i in index:
                group.append((i, float(market_up.iloc[i]), (left, right), features[i],
                              float(op[i + HOLD + 1] / op[i + 1] - 1 - COST)))
    return {sector: (np.array([row[0] for row in rows], dtype=int),
                     np.array([row[1] for row in rows]), [row[2] for row in rows],
                     np.array([row[3] for row in rows]), np.array([row[4] for row in rows]))
            for sector, rows in by_sector.items() if rows}


def pooled_forecast(pool, sector, left, right, query, index, sessions, regime):
    if sector not in pool or not np.isfinite(regime):
        return None
    positions, regimes, pairs, values, net = pool[sector]
    keep = (positions + HOLD + 1 <= index) & (regimes == regime)
    keep &= np.array([pair != (left, right) for pair in pairs], dtype=bool)
    matches = np.flatnonzero(keep)
    return _weighted_forecast(values[keep], query, positions[keep], net[keep], sessions,
                              ["/".join(pairs[i]) for i in matches])


def forecast_gates(forecast):
    interval = forecast["interval_95"] if forecast else None
    return [
        gate("analog_support", forecast and forecast["count"] >= MIN_ANALOGS
             and forecast["effective_analogs"] >= MIN_ANALOGS and forecast["blocks"] >= MIN_BLOCKS,
             (f'{forecast["count"]} analogs, {forecast["effective_analogs"]:.1f} effective, '
              f'{forecast["blocks"]} blocks; need {MIN_ANALOGS} raw and effective, {MIN_BLOCKS} blocks')
             if forecast else "No mature comparable episodes with all required features"),
        gate("analog_distance", forecast and forecast["median_distance"] <= 1.5,
             f'Median distance {forecast["median_distance"]:.2f}; at most 1.50' if forecast
             else "Analog similarity unavailable"),
        gate("individual_recovery", forecast and forecast["profit_frequency"] >= .50,
             f'{forecast["profit_frequency"]:.1%} weighted profitable long-leg outcomes; needs 50%'
             if forecast else "No comparable long-leg outcomes"),
        gate("net_edge", forecast and forecast["expected_net"] > MIN_EDGE,
             f'Expected net return {forecast["expected_net"]:.2%}; must exceed {MIN_EDGE:.2%}'
             if forecast else "Expected net return unavailable"),
        gate("uncertainty", interval and interval[0] > 0,
             f"Block-resampled 95% interval {interval[0]:.2%} to {interval[1]:.2%}; lower bound must exceed zero"
             if interval else "Insufficient historical blocks for a return interval"),
    ]


def evaluate_pair(logs, opens, sessions, market_up, market_volatility, left, right, *, fresh,
                  regime_conditioned=True, pool=None, sectors=None):
    beta, alpha, z, corr, drift, persistence = _relation(logs, left, right)
    gap, relation, stability, reversion = map(lambda series: _number(series.iloc[-1]), [z, corr, drift, persistence])
    laggard = None if gap is None or gap == 0 else left if gap < 0 else right
    directions = gap_directions(z.to_numpy(), corr.to_numpy() >= MIN_CORRELATION, MIN_GAP)
    new = bool(directions[-1] and directions[-1] != directions[-2]) if len(directions) > 1 else False
    gates = [
        gate("fresh_close", fresh, "Complete current-session prices observed before the next open" if fresh
             else "This observation is historical, stale, or outside the pre-open order window"),
        gate("fit", gap is not None, "120-session positive-hedge fit available" if gap is not None
             else "Insufficient history or a nonpositive/degenerate hedge fit"),
        gate("correlation", relation is not None and relation >= MIN_CORRELATION,
             f"Trailing correlation {relation:.3f}; needs at least {MIN_CORRELATION:.2f}" if relation is not None
             else "Trailing correlation unavailable"),
        gate("gap", gap is not None and abs(gap) >= MIN_GAP,
             f"Absolute gap {abs(gap):.2f} SD; needs {MIN_GAP:.1f} SD" if gap is not None else "Gap unavailable"),
        gate("new_episode", new, "First session of a qualifying gap" if new else "No fresh qualifying gap episode"),
        gate("hedge_stability", stability is not None and stability <= .50,
             f"60/120-session hedge drift {stability:.1%}; at most 50%" if stability is not None
             else "Not enough data to compare 60- and 120-session hedges"),
        gate("residual_reversion", reversion is not None and reversion < .90,
             f"Residual lag-one correlation {reversion:.3f}; must be below 0.90" if reversion is not None
             else "Lag-one residual correlation unavailable"),
    ]
    forecast = None
    if laggard is not None and laggard in opens:
        features = _feature_frame(logs, laggard, z, corr, drift, persistence, market_volatility)
        direction = -1 if laggard == left else 1
        same = directions == direction
        trigger = same & ~np.r_[False, same[:-1]]
        if pool is None:
            forecast = _analog_estimate(features, market_up, opens[laggard], sessions, trigger,
                                        regime_conditioned=regime_conditioned)
        else:
            forecast = pooled_forecast(pool, sectors[laggard], left, right, features.iloc[-1].to_numpy(),
                                       len(sessions) - 1, sessions, float(market_up.iloc[-1]))
        observed_features = {key: _number(value) for key, value in features.iloc[-1].items()}
    else:
        observed_features = {key: None for key in FEATURES}
    gates += forecast_gates(forecast)
    expected = forecast["expected_net"] + COST if forecast else None
    predicted = "UNAVAILABLE" if expected is None else "UP" if expected > 0 else "DOWN" if expected < 0 else "FLAT"
    return {
        "left": left, "right": right, "laggard": laggard, "z_score": gap,
        "hedge_ratio": _number(beta.iloc[-1]), "intercept": _number(alpha.iloc[-1]),
        "prediction": predicted, "expected_gross": expected, "forecast": forecast,
        "gates": gates, "observed_features": observed_features,
        "decision": "BUY" if all(item["passed"] for item in gates) else "ABSTAIN", "tier": "experimental",
    }


def experimental_screen(bars, members, as_of, *, fresh=False, requested_pair=None, use_pool=True):
    names = sorted(member["ticker"] for member in members)
    available = [ticker for ticker in names + ["SPY"] if ticker in bars and not bars[ticker].empty
                 and bars[ticker].index.min() <= as_of]
    if ("SPY" not in available or len(available) < 3) and requested_pair is None:
        raise ValueError("Experimental observations need SPY and two covered stocks")
    if not available:
        raise ValueError("No observed prices for these stocks or SPY on this date")
    sessions, closes, opens = _histories(bars, available, as_of)
    logs = np.log(closes)
    if "SPY" not in logs:
        logs["SPY"] = np.nan
    returns = logs.diff()
    past = returns.iloc[-LOOKBACK - 1:-1]
    covered = [ticker for ticker in available if ticker != "SPY" and pd.notna(closes[ticker].iloc[-1])
               and len(past) == LOOKBACK and past[ticker].notna().all()]
    market_trend = logs["SPY"].diff(20)
    market_up = market_trend.ge(0).astype(float).where(market_trend.notna())
    market_volatility = returns["SPY"].rolling(20).std()
    correlation = past[covered].corr(min_periods=LOOKBACK)
    total_pairs = math.comb(len(names), 2)
    eligible_pairs, correlated, large_gaps = math.comb(len(covered), 2), 0, 0
    observations = []
    screened = []
    if requested_pair is not None:
        left, right = sorted(requested_pair)
        if left == right or left not in names or right not in names:
            raise ValueError("Choose two different stocks from the selected universe")
        for ticker in (left, right):
            if ticker not in logs:
                logs[ticker] = np.nan
        pairs = [(left, right)]
    else:
        pairs = combinations(covered, 2)
    for left, right in pairs:
        if requested_pair is None:
            if not correlation.at[left, right] >= MIN_CORRELATION:
                continue
            correlated += 1
            _, _, _, last_z = _rolling_fit(logs[left].iloc[-LOOKBACK - 1:], logs[right].iloc[-LOOKBACK - 1:], LOOKBACK)
            if not abs(last_z.iloc[-1]) >= MIN_GAP:
                continue
        large_gaps += 1
        screened.append((left, right))
    sectors = {member["ticker"]: member["sector"] for member in members}
    pool = build_analog_pool(logs, opens, sessions, sectors, market_up, market_volatility) if screened and use_pool else None
    for left, right in screened:
        observations.append(evaluate_pair(logs, opens, sessions, market_up, market_volatility, left, right,
                                          pool=pool, sectors=sectors,
                                          fresh=fresh and bool(pd.notna(logs[left].iloc[-1]) and pd.notna(logs[right].iloc[-1]))
                                          and bool(pd.notna(market_volatility.iloc[-1]))))
    observations.sort(key=lambda row: (row["decision"] != "BUY", -abs(row["z_score"] or 0), row["left"], row["right"]))
    return {"as_of": sessions[-1].date().isoformat(), "model": MODEL if use_pool else "pair-analogs-v1", "tier": "experimental",
            "fresh": fresh, "stocks": len(names), "covered_stocks": len(covered), "observations": observations,
            "funnel": {"possible_pairs": total_pairs, "covered_pairs": eligible_pairs, "correlation": correlated,
                       "gap": large_gaps, "new_episode": sum(row["gates"][4]["passed"] for row in observations),
                       "buy_pairs": sum(row["decision"] == "BUY" for row in observations),
                       "buy_stocks": len({row["laggard"] for row in observations if row["decision"] == "BUY"})}}
