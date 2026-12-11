"""Same-stock historical comparisons and date-separated convergence validation."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .pairs import ROUND_TRIP_COST


HOLD = 5
MATCH_SESSIONS = 252
MAX_SCORE_GAP = 0.75
MAX_MARKET_DISTANCE = 1.5
MATCH_LIMIT = 10
MIN_MATCHES = 3
MIN_CALIBRATION_CASES = 30
BLOCK = 60
METHODS = ("divergence_only", "market_matched", "sector_path")
# Relative weights for broad market, sector rotation and gap path. Ties favor equal weights.
WEIGHT_CHOICES = ((1, 1, 1), (1, 2, 1), (1, 1, 2))


def market_context(returns, minimum):
    """Daily equal-weight return, breadth, dispersion, and five-session trend."""
    frame = pd.DataFrame(np.expm1(returns))
    counts = frame.count(axis=1)
    covered = counts >= minimum
    mean = frame.mean(axis=1).where(covered)
    breadth = frame.gt(0).sum(axis=1) / counts.where(covered)
    return np.column_stack((mean, breadth, frame.std(axis=1, ddof=0).where(covered), mean.rolling(5).mean()))


@dataclass
class Context:
    broad: np.ndarray
    values: np.ndarray
    scale: np.ndarray
    sector_end: int


def stock_context(returns, sectors, stock, scores, volumes, minimum):
    other = np.arange(len(sectors)) != stock
    broad = market_context(returns[:, other], minimum - 1)
    sector_moves = []
    for sector in np.unique(sectors[other]):
        group = pd.DataFrame(np.expm1(returns[:, other & (sectors == sector)]))
        move = group.mean(axis=1).where(group.count(axis=1) >= np.ceil(.7 * group.shape[1]))
        sector_moves.append(move.to_numpy() - broad[:, 0])
    # Prior cumulative residual scores distinguish a shock from a persistent move.
    # Signed drawdown from the recent peak distinguishes a retracement.
    series = pd.Series(scores[:, stock])
    previous = series.shift().rolling(3)
    peak = np.where(series >= 0, previous.max(), previous.min())
    volume = pd.Series(volumes[:, stock]).replace(0, np.nan)
    volume_change = np.log(volume / volume.shift().rolling(20, min_periods=15).median())
    values = np.column_stack((broad, *sector_moves, previous.sum(), series - peak, volume_change))
    floor = [.001, .05, .001, .001] + [.001] * len(sector_moves) + [.5, .5, .1]
    scale = pd.DataFrame(values).shift().rolling(MATCH_SESSIONS, min_periods=40).std()
    return Context(broad, values, np.maximum(scale.to_numpy(), floor), 4 + len(sector_moves))


def outcomes(initial, future):
    """Close-to-close convergence under the frozen signal fit, per stock."""
    remaining = np.abs(initial + np.cumsum(future, axis=0))
    valid = np.isfinite(initial) & (initial != 0)
    ratio = remaining / np.where(valid, np.abs(initial), np.nan)
    first_five = ratio[:HOLD]
    # Missing observations cannot establish the complete five-session path.
    hit = np.where(np.isfinite(first_five).all(axis=0), (first_five <= .5).any(axis=0), np.nan)
    return hit, 1 - ratio[-1]


@dataclass
class Neighbors:
    dates: np.ndarray
    gap: np.ndarray
    broad: np.ndarray
    sector: np.ndarray
    path: np.ndarray

    def select(self, method, weights):
        rank = self.gap / MAX_SCORE_GAP
        if method != "divergence_only":
            distance = self.broad
            if method == "sector_path":
                distance = np.sqrt(np.average([self.broad**2, self.sector**2, self.path**2], axis=0, weights=weights))
            rank = np.where(distance <= MAX_MARKET_DISTANCE, np.hypot(rank, distance), np.inf)
        order = np.lexsort((-self.dates, rank))
        selected = []
        for k in order:
            if not np.isfinite(rank[k]):
                break
            if all(abs(self.dates[k] - self.dates[j]) >= HOLD for j in selected):
                selected.append(k)
                if len(selected) == MATCH_LIMIT:
                    break
        return np.asarray(selected, dtype=int)


def neighbors(day, stock, scores, context, realized):
    dates = np.arange(max(0, day - MATCH_SESSIONS), day - HOLD)
    score = scores[day, stock]
    previous = scores[dates, stock]
    gap = np.abs(previous - score)
    eligible = (score * previous > 0) & (gap <= MAX_SCORE_GAP) & realized[dates, stock]
    dates, gap = dates[eligible], gap[eligible]
    delta = (context.values[dates] - context.values[day]) / context.scale[day]
    split = context.sector_end
    def rms(group):
        return np.sqrt((group ** 2).mean(axis=1))
    return Neighbors(dates, gap, rms(delta[:, :4]), rms(delta[:, 4:split]), rms(delta[:, split:]))


def raw_chance(hits):
    if len(hits) >= MIN_MATCHES:
        return (hits.sum() + 1) / (len(hits) + 2)
    return None


def calibrate(chance, bins):
    if chance is None or bins[:, 0].sum() < MIN_CALIBRATION_CASES:
        return None
    count, hits = bins[min(int(chance * len(bins)), len(bins) - 1)]
    return (hits + 10 * chance) / (count + 10)


def evaluate(scores, contexts, labels, realized, net, sessions, threshold):
    """Tune on block one, calibrate on block two, evaluate frozen settings on block three."""
    current = len(scores) - 1
    # Each block's last exit must be known before the next block starts.
    end = current - HOLD
    calibration_start = end - 2 * BLOCK - HOLD
    test_start = end - BLOCK
    tune_start = calibration_start - BLOCK - HOLD
    weights = WEIGHT_CHOICES[0]
    bins = {method: np.zeros((4, 2)) for method in METHODS}
    tuning_losses = []
    eligible = common = 0
    covered = dict.fromkeys(METHODS, 0)
    losses = dict.fromkeys(METHODS, 0.)
    prediction_sum = dict.fromkeys(METHODS, 0.)
    hits = 0
    net_returns = []
    def historical_queries(start, stop):
        for day in range(max(0, start), max(0, stop)):
            stocks = np.flatnonzero((np.abs(scores[day]) >= threshold) & realized[day])
            for stock in stocks:
                candidates = neighbors(day, stock, scores, contexts[stock], realized)
                yield day, stock, candidates

    def chance(candidates, stock, method, choice):
        idx = candidates.select(method, choice)
        return raw_chance(labels[candidates.dates[idx], stock])

    for day, stock, candidates in historical_queries(tune_start, calibration_start - HOLD):
        estimates = [chance(candidates, stock, "sector_path", choice) for choice in WEIGHT_CHOICES]
        if None not in estimates:
            tuning_losses.append((np.asarray(estimates) - labels[day, stock]) ** 2)
    if len(tuning_losses) >= MIN_CALIBRATION_CASES:
        weights = WEIGHT_CHOICES[np.argmin(np.mean(tuning_losses, axis=0))]

    calibration_count = calibration_hits = 0
    for day, stock, candidates in historical_queries(calibration_start, test_start - HOLD):
        outcome = labels[day, stock]
        calibration_count += 1
        calibration_hits += outcome
        for method in METHODS:
            estimate = chance(candidates, stock, method, weights)
            if estimate is not None:
                bins[method][int(estimate * 4)] += [1, outcome]

    base_rate = (calibration_hits + 1) / (calibration_count + 2)
    base_loss = 0.
    for day, stock, candidates in historical_queries(test_start, end):
        eligible += 1
        estimates = {}
        for method in METHODS:
            estimate = chance(candidates, stock, method, weights)
            estimates[method] = calibrate(estimate, bins[method])
            covered[method] += int(estimates[method] is not None)
        if None in estimates.values():
            continue
        outcome = labels[day, stock]
        common += 1
        hits += int(outcome)
        base_loss += (base_rate - outcome) ** 2
        net_returns.append(net[day, stock])
        for method, probability in estimates.items():
            losses[method] += (probability - outcome) ** 2
            prediction_sum[method] += probability
    validation = {
        "from": sessions[max(0, test_start)].date().isoformat(), "through": sessions[end - 1].date().isoformat(),
        "base_probability": base_rate if calibration_count else None, "base_brier": base_loss / common if common else None,
        "eligible": eligible, "common": common, "hit_rate": hits / common if common else None,
        "mean_net_trade": float(np.mean(net_returns)) if common else None,
        "round_trip_cost": ROUND_TRIP_COST, "weights": list(weights), "tuning_cases": len(tuning_losses),
        "methods": {method: {
            "covered": covered[method], "brier": losses[method] / common if common else None,
            "mean_probability": prediction_sum[method] / common if common else None,
            "calibration_cases": int(bins[method][:, 0].sum()),
        } for method in METHODS},
    }
    return weights, bins, validation


def convergence_report(scores, contexts, labels, closure, opens, sessions, stock, threshold):
    day = len(sessions) - 1
    stock_return = np.full_like(scores, np.nan)
    stock_return[:-HOLD - 1] = opens[HOLD + 1:] / opens[1:-HOLD] - 1
    realized = np.isfinite(labels) & np.isfinite(stock_return)
    net = -np.sign(scores) * stock_return - ROUND_TRIP_COST
    weights, bins, validation = evaluate(scores, contexts, labels, realized, net, sessions, threshold)
    context = contexts[stock]
    candidates = neighbors(day, stock, scores, context, realized)
    matches, probabilities = {}, {}
    for method in METHODS:
        selected = candidates.select(method, weights)
        dates = candidates.dates[selected]
        chance = raw_chance(labels[dates, stock])
        probabilities[method] = (calibrate(chance, bins[method]) if abs(scores[day, stock]) >= threshold
                                 else None)
        rows = []
        for k in sorted(selected, key=lambda k: -candidates.dates[k]):
            i = candidates.dates[k]
            rows.append({
                "date": sessions[i].date().isoformat(), "score": float(scores[i, stock]),
                "score_gap": float(candidates.gap[k]),
                "market_distance": float(candidates.broad[k]) if np.isfinite(candidates.broad[k]) else None,
                "universe_return": float(context.broad[i, 0]), "breadth": float(context.broad[i, 1]),
                "entry_date": sessions[i + 1].date().isoformat(), "exit_date": sessions[i + 1 + HOLD].date().isoformat(),
                "stock_return": float(stock_return[i, stock]), "net_trade": float(net[i, stock]),
                "half_closed": bool(labels[i, stock]),
                "gap_closed": float(closure[i, stock]) if np.isfinite(closure[i, stock]) else None,
            })
        matches[method] = rows
    return {"matches": matches, "probabilities": probabilities, "validation": validation}
