"""Date-bounded, leave-one-out PCA research across a frozen stock universe."""

from dataclasses import dataclass
from math import ceil

import numpy as np
import pandas as pd

from .convergence import BLOCK, HOLD, MATCH_SESSIONS, convergence_report, market_context, outcomes, stock_context
from .research import _adjusted_open, _aligned, calendar


LOOKBACK = 120
CALIBRATION = 60
MIN_CALIBRATION = 40
FACTORS = 3
MIN_STOCKS = 12
COVERAGE = 0.70
FLAG_Z = 2.0
TRAIL_SESSIONS = 20
BASKET_SIZE = 3
MIN_RESIDUAL_CORRELATION = 0.20


@dataclass
class FactorFit:
    members: np.ndarray
    center: np.ndarray
    scale: np.ndarray
    loadings: np.ndarray
    explained: float
    peers: np.ndarray | None = None
    weights: np.ndarray | None = None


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
    projection = loadings @ loadings.T
    residual = standardized - (standardized @ loadings) @ loadings.T
    covariance = residual.T @ residual / (len(window) - 1)
    std = np.sqrt(np.maximum(covariance.diagonal(), 1e-12))
    association = np.abs(covariance / np.outer(std, std))
    np.fill_diagonal(association, -1)
    peers = np.argsort(-association, axis=1, kind="stable")[:, :BASKET_SIZE]
    active = np.take_along_axis(association, peers, axis=1) >= MIN_RESIDUAL_CORRELATION
    # Remove the target from the factor estimate for *both* sides of this regression.
    deleted = residual / np.maximum(1 - projection.diagonal(), 1e-8)
    cross = np.take_along_axis(projection, peers, axis=1)
    x = (residual[:, peers] + deleted[:, :, None] * cross) * active
    gram = np.einsum("tnk,tnj->nkj", x, x)
    rhs = np.einsum("tnk,tn->nk", x, deleted)
    # Ridge penalty of one training variance per feature shrinks short-window estimates.
    penalty = np.maximum(np.diagonal(gram, axis1=1, axis2=2), 1e-8)
    gram += np.eye(BASKET_SIZE) * penalty[:, None, :]
    weights = np.linalg.solve(gram, rhs[..., None])[..., 0]
    return FactorFit(members, center, scale, loadings, float(values[-FACTORS:].sum() / values.sum()), peers, weights)


def _model_errors(fit, day, minimum):
    factor = np.full(len(day), np.nan)
    observed = np.isfinite(day[fit.members])
    loadings = fit.loadings[observed]
    if observed.sum() < minimum or np.linalg.matrix_rank(loadings) < FACTORS:
        return factor, factor.copy()
    standardized = (day[fit.members[observed]] - fit.center[observed]) / fit.scale[observed]
    basis, _ = np.linalg.qr(loadings, mode="reduced")
    leverage = np.square(basis).sum(axis=1)
    usable = leverage < 1 - 1e-8
    residual = standardized - basis @ (basis.T @ standardized)
    deleted = residual / np.where(usable, 1 - leverage, np.nan)
    targets = fit.members[observed]
    factor[targets] = deleted * fit.scale[observed]
    enhanced = factor.copy()
    if fit.peers is not None:
        peers, weights = fit.peers[observed], fit.weights[observed]
        # Index the observed QR rows. Missing active peers fall back to the factor fit.
        local = np.cumsum(observed) - 1
        basket = local[peers]
        cross = np.einsum("ij,ikj->ik", basis, basis[basket])
        correction = ((residual[basket] + deleted[:, None] * cross) * weights).sum(axis=1)
        available = (observed[peers] | (weights == 0)).all(axis=1)
        enhanced[targets[available]] -= correction[available] * fit.scale[observed][available]
    return factor, enhanced


def _residuals(fit, day, minimum):
    return _model_errors(fit, day, minimum)[1]


def _prior_scores(residuals):
    history = pd.DataFrame(residuals)
    # Each score uses only earlier, one-session-ahead errors from the rolling model.
    window = history.shift().rolling(CALIBRATION, min_periods=MIN_CALIBRATION)
    mad = window.apply(lambda values: np.nanmedian(np.abs(values - np.nanmedian(values))), raw=True)
    return residuals / np.maximum(1.4826 * mad.to_numpy(), 0.0005)


def _recent_movement(returns, sectors, minimum):
    """Compounded daily equal-weight moves. Incomplete windows stay unavailable."""
    groups = [(None, returns, minimum)]
    if len(np.unique(sectors)) > 1:
        for sector in sorted(set(sectors)):
            group = returns[:, sectors == sector]
            groups.append((sector, group, ceil(COVERAGE * group.shape[1])))
    rows = []
    for sector, group, required in groups:
        daily = market_context(group[-20:], required)[:, 0]
        def compounded(n):
            window = daily[-n:]
            return float(np.prod(1 + window) - 1) if np.isfinite(window).all() else None
        rows.append({"sector": sector, "members": group.shape[1], "day": compounded(1),
                     "week": compounded(5), "month": compounded(20),
                     "daily": [float(r) if np.isfinite(r) else None for r in daily[::-1]]})
    return rows


def _peer_shell(points):
    """Empirical 90th-percentile covariance ellipsoid of the in-range cloud."""
    cloud = np.array([[p["factor_1"], p["factor_2"], p["score"]]
                      for p in points if abs(p["score"]) < FLAG_Z])
    if len(cloud) < 4:
        return None
    center = cloud.mean(axis=0)
    offsets = cloud - center
    _, spread, axes = np.linalg.svd(offsets, full_matrices=False)
    if spread[-1] <= spread[0] * 1e-10:
        return None
    distances = np.linalg.norm((offsets @ axes.T) / spread, axis=1)
    radius = np.quantile(distances, .90, method="higher")
    return {"center": center.tolist(), "axes": (axes * (spread * radius)[:, None]).tolist(),
            "members": len(cloud)}


def _aligned_exposures(past, reference):
    """Rotate each earlier three-factor basis into the screen-date frame."""
    _, left, right = np.intersect1d(past.members, reference.members, return_indices=True)
    overlap = past.loadings[left].T @ reference.loadings[right]
    u, values, vt = np.linalg.svd(overlap)
    if values[-1] < 1e-8:
        return None
    return past.loadings @ (u @ vt)


def _map_history(fits, scores, closes, symbols, sessions):
    # Newest first. Include the starting close for a full twenty-session change.
    count = len(fits)
    tickers = {col: [None] * count for col in np.flatnonzero(np.isfinite(scores[-1]))}
    for offset, fit in enumerate(reversed(fits)):
        if fit is None:
            continue
        exposures = fit.loadings if offset == 0 else _aligned_exposures(fit, fits[-1])
        if exposures is None:
            continue
        for row, col in enumerate(fit.members):
            score = scores[-1 - offset, col]
            if col in tickers and np.isfinite(score):
                tickers[col][offset] = [*exposures[row, :2].tolist(), float(score), float(closes[-1 - offset, col])]
    return {"dates": [day.date().isoformat() for day in sessions[-count:][::-1]],
            "stocks": {symbols[col]: trail for col, trail in tickers.items()}}


def explore_universe(bars, members, as_of, ticker=None, *, scores_only=False):
    symbols = sorted(member["ticker"] for member in members)
    if ticker is not None and ticker not in symbols:
        raise ValueError("Choose a stock in the selected universe.")
    minimum = max(MIN_STOCKS, ceil(COVERAGE * len(symbols)))
    usable_bars = {symbol: bars[symbol] for symbol in symbols if symbol in bars and not bars[symbol].empty
                   and bars[symbol].index.min() <= as_of}
    if len(usable_bars) < minimum:
        raise ValueError(f"At least {minimum} stocks need price history for this universe.")
    sessions = calendar().sessions_in_range(min(frame.index.min() for frame in usable_bars.values()), as_of)
    history = LOOKBACK + CALIBRATION + 2
    if not scores_only:
        history += MATCH_SESSIONS + 3 * (BLOCK + HOLD + 1)
    sessions = sessions[-history:]
    if len(sessions) < LOOKBACK + MIN_CALIBRATION + 2:
        raise ValueError("The universe needs more history before this date.")
    closes = np.full((len(sessions), len(symbols)), np.nan)
    opens = closes.copy()
    volumes = closes.copy()
    for column, symbol in enumerate(symbols):
        if symbol in usable_bars:
            aligned = _aligned(usable_bars[symbol], sessions)
            closes[:, column] = aligned["Adj Close"]
            volumes[:, column] = aligned["Volume"]
            opens[:, column] = _adjusted_open(aligned)
    returns = np.full_like(closes, np.nan)
    returns[1:] = np.diff(np.log(closes), axis=0)
    market = market_context(returns, minimum)
    errors, baseline = np.full_like(returns, np.nan), np.full_like(returns, np.nan)
    factor_errors = np.full_like(returns, np.nan)
    labels = np.full_like(returns, np.nan)
    closure = np.full_like(returns, np.nan)
    recent_fits = []
    for i in range(LOOKBACK + 1, len(sessions)):
        fit = _fit(returns[i - LOOKBACK:i], minimum)
        if i >= len(sessions) - TRAIL_SESSIONS - 1:
            recent_fits.append(fit)
        if fit is None:
            continue
        factor_errors[i], errors[i] = _model_errors(fit, returns[i], minimum)
        if not scores_only and i + HOLD + 1 < len(sessions):
            future = [_residuals(fit, day, minimum) for day in returns[i + 1:i + HOLD + 2]]
            labels[i], closure[i] = outcomes(errors[i], future)
        covered = np.isfinite(returns[i])
        day = returns[i, covered]
        if len(day) >= minimum:
            baseline[i, covered] = day - (day.sum() - day) / (len(day) - 1)

    scores = _prior_scores(errors)
    current = len(sessions) - 1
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
    if scores_only:
        return points
    primary = ticker or points[0]["ticker"]
    selected = symbols.index(primary)
    if not np.isfinite(scores[current, selected]):
        raise ValueError(f"{primary} has insufficient price or model coverage on this date.")
    past, peer = errors[max(0, current - CALIBRATION):current], baseline[max(0, current - CALIBRATION):current]
    comparable = np.isfinite(past) & np.isfinite(peer)
    sector_names = np.array([sectors[symbol] for symbol in symbols])
    contexts = [stock_context(returns, sector_names, col, scores, volumes, minimum) for col in range(len(symbols))]
    local = np.searchsorted(fit.members, selected)
    basket = fit.members[fit.peers[local, fit.weights[local] != 0]]
    active_peers = [symbols[col] for col in basket] if np.isfinite(returns[current, basket]).all() else []
    evidence = convergence_report(scores, contexts, labels, closure, opens, sessions, selected, FLAG_Z)
    return {
        "as_of": sessions[current].date().isoformat(),
        "universe_size": len(symbols), "covered": len(points),
        "flag_threshold": FLAG_Z, "holding_sessions": HOLD,
        "factor_count": FACTORS, "lookback": LOOKBACK,
        "training_variance_explained": fit.explained, "fit_observations": int(comparable.sum()),
        "factor_error": float(np.abs(factor_errors[current - len(past):current][comparable]).mean()),
        "model_error": float(np.abs(past[comparable]).mean()),
        "peer_error": float(np.abs(peer[comparable]).mean()),
        "market": {
            "return": float(market[current, 0]), "breadth": float(market[current, 1]),
            "dispersion": float(market[current, 2]), "five_day_average": float(market[current, 3]),
        },
        "movement_dates": [day.date().isoformat() for day in sessions[-20:][::-1]],
        "movement": _recent_movement(returns, sector_names, minimum),
        "peer_shell": _peer_shell(points),
        "map_history": _map_history(recent_fits, scores, closes, symbols, sessions),
        "points": points, "selected_ticker": primary,
        "residual_peers": active_peers,
        **evidence,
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
