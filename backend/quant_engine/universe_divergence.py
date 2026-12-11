"""Date-bounded, leave-one-out PCA research across a frozen stock universe."""

from dataclasses import dataclass
from math import ceil

import numpy as np
import pandas as pd

from .research import _adjusted_open, _aligned, calendar


LOOKBACK = 120
CALIBRATION = 60
MIN_CALIBRATION = 40
MATCH_SESSIONS = 252
FACTORS = 3
MIN_STOCKS = 12
COVERAGE = 0.70
FLAG_Z = 2.0
HOLD = 5
MAX_SCORE_GAP = 0.75
MAX_MARKET_DISTANCE = 1.5
MATCH_LIMIT = 10


@dataclass
class FactorFit:
    members: np.ndarray
    center: np.ndarray
    scale: np.ndarray
    loadings: np.ndarray
    explained: float


def _fit(window, minimum):
    eligible = np.isfinite(window).all(axis=0)
    members = np.flatnonzero(eligible)
    history = window[:, members]
    center = history.mean(axis=0)
    scale = history.std(axis=0, ddof=1)
    moving = scale > 1e-8
    members, center, scale = members[moving], center[moving], scale[moving]
    if len(members) < minimum:
        return None
    standardized = (window[:, members] - center) / scale
    values, vectors = np.linalg.eigh(standardized.T @ standardized / (len(window) - 1))
    if values[-FACTORS] < 1e-8:
        return None
    loadings = vectors[:, -FACTORS:][:, ::-1].copy()
    anchors = loadings[np.argmax(np.abs(loadings), axis=0), np.arange(FACTORS)]
    loadings *= np.where(anchors < 0, -1, 1)
    return FactorFit(members, center, scale, loadings, float(values[-FACTORS:].sum() / values.sum()))


def _residuals(fit, day, minimum):
    errors = np.full(len(day), np.nan)
    observed = np.isfinite(day[fit.members])
    if observed.sum() < minimum:
        return errors
    loadings = fit.loadings[observed]
    if np.linalg.matrix_rank(loadings) < FACTORS:
        return errors
    standardized = (day[fit.members[observed]] - fit.center[observed]) / fit.scale[observed]
    basis, _ = np.linalg.qr(loadings, mode="reduced")
    # The deleted residual e/(1-h) equals refitting today's factors without the target.
    leverage = np.square(basis).sum(axis=1)
    usable = leverage < 1 - 1e-8
    residual = standardized - basis @ (basis.T @ standardized)
    errors[fit.members[observed][usable]] = (
        residual[usable] / (1 - leverage[usable]) * fit.scale[observed][usable]
    )
    return errors


def _market_context(returns, minimum):
    daily = np.full((len(returns), 3), np.nan)
    for i, day in enumerate(returns):
        stock_returns = np.expm1(day[np.isfinite(day)])
        if len(stock_returns) >= minimum:
            daily[i] = np.mean(stock_returns), np.mean(stock_returns > 0), np.std(stock_returns)
    trend = pd.Series(daily[:, 0]).rolling(5).mean().to_numpy()
    return np.column_stack((daily, trend))


def _prior_scores(residuals):
    history = pd.DataFrame(residuals)
    # Each score uses only earlier, one-session-ahead errors from the rolling model.
    window = history.shift().rolling(CALIBRATION, min_periods=MIN_CALIBRATION)
    mad = window.apply(lambda values: np.nanmedian(np.abs(values - np.nanmedian(values))), raw=True)
    return residuals / np.maximum(1.4826 * mad.to_numpy(), 0.0005)


def _matches(scores, market, current, ticker, opens, sessions, residuals, fits, returns, minimum):
    first = max(0, current - MATCH_SESSIONS)
    prior = market[first:current]
    complete = prior[np.isfinite(prior).all(axis=1)]
    if len(complete) < MIN_CALIBRATION:
        return {"market_matched": [], "divergence_only": []}
    scale = complete.std(axis=0, ddof=1)
    scale = np.maximum(scale, [0.001, 0.05, 0.001, 0.001])
    score = scores[current, ticker]
    candidates = []
    for i in range(first, current - HOLD):
        entry, exit_ = i + 1, i + 1 + HOLD
        past_score = scores[i, ticker]
        if not np.isfinite(past_score) or score * past_score <= 0:
            continue
        score_gap = abs(score - past_score)
        if score_gap > MAX_SCORE_GAP or not np.isfinite(opens[[entry, exit_], ticker]).all():
            continue
        delta = (market[i] - market[current]) / scale
        market_gap = float(np.linalg.norm(delta) / np.sqrt(len(delta))) if np.isfinite(delta).all() else None
        candidates.append((i, score_gap, market_gap))

    def cohort(ranked):
        selected = []
        for row in ranked:
            if any(abs(row[0] - other[0]) < HOLD for other in selected):
                continue
            selected.append(row)
            if len(selected) == MATCH_LIMIT:
                break
        result = []
        for i, score_gap, market_gap in sorted(selected, reverse=True):
            entry, exit_ = i + 1, i + 1 + HOLD
            future = [_residuals(fits[i], day, minimum)[ticker] for day in returns[entry:exit_ + 1]]
            initial = residuals[i, ticker]
            closed = (1 - abs(initial + sum(future)) / abs(initial)) if np.isfinite(future).all() else None
            result.append({
                "date": sessions[i].date().isoformat(),
                "score": float(scores[i, ticker]),
                "score_gap": float(score_gap),
                "market_distance": market_gap,
                "universe_return": float(market[i, 0]) if np.isfinite(market[i, 0]) else None,
                "breadth": float(market[i, 1]) if np.isfinite(market[i, 1]) else None,
                "entry_date": sessions[entry].date().isoformat(),
                "exit_date": sessions[exit_].date().isoformat(),
                "stock_return": float(opens[exit_, ticker] / opens[entry, ticker] - 1),
                "gap_closed": float(closed) if closed is not None else None,
            })
        return result

    matched = [row for row in candidates if row[2] is not None and row[2] <= MAX_MARKET_DISTANCE]
    matched.sort(key=lambda row: (np.hypot(row[1] / MAX_SCORE_GAP, row[2]), -row[0]))
    baseline = sorted(candidates, key=lambda row: (row[1], -row[0]))
    return {"market_matched": cohort(matched), "divergence_only": cohort(baseline)}


def explore_universe(bars, members, as_of, ticker=None):
    symbols = sorted(member["ticker"] for member in members)
    if ticker is not None and ticker not in symbols:
        raise ValueError("Choose a stock in the selected universe.")
    minimum = max(MIN_STOCKS, ceil(COVERAGE * len(symbols)))
    usable_bars = {symbol: bars[symbol] for symbol in symbols if symbol in bars and not bars[symbol].empty
                   and bars[symbol].index.min() <= as_of}
    if len(usable_bars) < minimum:
        raise ValueError(f"At least {minimum} stocks need price history for this universe.")
    sessions = calendar().sessions_in_range(min(frame.index.min() for frame in usable_bars.values()), as_of)
    sessions = sessions[-(LOOKBACK + CALIBRATION + MATCH_SESSIONS + 2):]
    if len(sessions) < LOOKBACK + MIN_CALIBRATION + 2:
        raise ValueError("The universe needs more history before this date.")
    closes = np.full((len(sessions), len(symbols)), np.nan)
    opens = closes.copy()
    for column, symbol in enumerate(symbols):
        if symbol in usable_bars:
            aligned = _aligned(usable_bars[symbol], sessions)
            closes[:, column] = aligned["Adj Close"]
            opens[:, column] = _adjusted_open(aligned)
    returns = np.full_like(closes, np.nan)
    returns[1:] = np.diff(np.log(closes), axis=0)
    market = _market_context(returns, minimum)
    errors, baseline = np.full_like(returns, np.nan), np.full_like(returns, np.nan)
    fits = [None] * len(sessions)
    for i in range(LOOKBACK + 1, len(sessions)):
        fit = _fit(returns[i - LOOKBACK:i], minimum)
        if fit is None:
            continue
        fits[i] = fit
        errors[i] = _residuals(fit, returns[i], minimum)
        covered = np.isfinite(returns[i])
        day = returns[i, covered]
        if len(day) >= minimum:
            baseline[i, covered] = day - (day.sum() - day) / (len(day) - 1)

    scores = _prior_scores(errors)
    current = len(sessions) - 1
    fit = fits[current]
    if fit is None or not np.isfinite(scores[current]).any() or not np.isfinite(market[current]).all():
        raise ValueError(f"Insufficient model coverage on this date. At least {minimum} stocks with recent complete histories are needed.")
    sectors = {row["ticker"]: row["sector"] for row in members}
    points = []
    for row, col in enumerate(fit.members):
        score = scores[current, col]
        if np.isfinite(score):
            actual = np.expm1(returns[current, col])
            expected = np.expm1(returns[current, col] - errors[current, col])
            points.append({
                "ticker": symbols[col], "sector": sectors[symbols[col]], "score": float(score),
                "actual_return": float(actual), "expected_return": float(expected),
                "difference": float(actual - expected),
                "factor_1": float(fit.loadings[row, 0]), "factor_2": float(fit.loadings[row, 1]),
            })
    points.sort(key=lambda row: (-abs(row["score"]), row["ticker"]))
    primary = ticker or points[0]["ticker"]
    selected = symbols.index(primary)
    if not np.isfinite(scores[current, selected]):
        raise ValueError(f"{primary} has insufficient price or model coverage on this date.")
    past, peer = errors[max(0, current - CALIBRATION):current], baseline[max(0, current - CALIBRATION):current]
    comparable = np.isfinite(past) & np.isfinite(peer)
    return {
        "as_of": sessions[current].date().isoformat(),
        "universe_size": len(symbols), "covered": len(points),
        "flag_threshold": FLAG_Z, "holding_sessions": HOLD,
        "factor_count": FACTORS, "lookback": LOOKBACK,
        "training_variance_explained": fit.explained, "fit_observations": int(comparable.sum()),
        "model_error": float(np.abs(past[comparable]).mean()),
        "peer_error": float(np.abs(peer[comparable]).mean()),
        "market": {
            "return": float(market[current, 0]), "breadth": float(market[current, 1]),
            "dispersion": float(market[current, 2]), "five_day_average": float(market[current, 3]),
        },
        "points": points, "selected_ticker": primary,
        "matches": _matches(scores, market, current, selected, opens, sessions, errors, fits, returns, minimum),
    }


def synthetic_universe():
    sessions = calendar().sessions_in_range("2022-01-03", "2024-12-31")
    rng = np.random.default_rng(812)
    factors = rng.normal(size=(len(sessions), FACTORS)) * [0.009, 0.005, 0.003]
    exposures = rng.normal(size=(FACTORS, 24))
    exposures[0] = rng.uniform(0.8, 1.2, size=24)
    returns = factors @ exposures + rng.normal(0, 0.003, (len(sessions), 24))
    # Add repeatable shocks and subsequent partial reversals, plus two visible outliers on the last date.
    repeats = np.arange(len(sessions) - 20, 180, -19)
    returns[repeats, :2] += [-0.012, 0.012]
    returns[repeats + 1, :2] += [0.007, -0.007]
    returns[-1, :2] = factors[-1] @ exposures[:, :2] + [-0.012, 0.012]
    closing = 100 * np.exp(returns.cumsum(axis=0))
    opening = closing * np.exp(rng.normal(0, 0.0004, closing.shape))
    members, bars = [], {}
    for col in range(24):
        ticker = f"DEMO{col + 1:02d}"
        members.append({"ticker": ticker, "sector": ["Technology", "Energy", "Industrials"][col % 3]})
        bars[ticker] = pd.DataFrame({"Open": opening[:, col], "Close": closing[:, col],
                                     "Adj Close": closing[:, col], "Volume": 1_000_000}, index=sessions)
    return bars, members
