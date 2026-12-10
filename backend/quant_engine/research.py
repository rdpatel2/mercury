"""Date-bounded exploratory analog research over daily US equity bars."""

from functools import lru_cache
from datetime import datetime

import exchange_calendars as xcals
import numpy as np
import pandas as pd

FEATURES = ["return_5", "volume_ratio", "volatility"]
ENVIRONMENT = ["market_return_20", "market_volatility"]
HORIZONS = (1, 5, 10, 20)


@lru_cache(maxsize=1)
def calendar():
    return xcals.get_calendar("XNYS", start="1990-01-01", end="2100-12-31")


def last_completed_session(at: datetime):
    exchange = calendar()
    local_date = pd.Timestamp(at).tz_convert("America/New_York").date()
    session = exchange.date_to_session(pd.Timestamp(local_date), direction="previous")
    return session if exchange.session_close(session) <= at else exchange.previous_session(session)


def _aligned(bars, sessions):
    frame = bars.reindex(sessions)
    fields = ["Open", "Close", "Adj Close"]
    valid = (np.isfinite(frame[fields]) & frame[fields].gt(0)).all(axis=1)
    valid &= np.isfinite(frame["Volume"]) & frame["Volume"].ge(0)
    if {"High", "Low"}.issubset(frame.columns):
        valid &= np.isfinite(frame["High"]) & np.isfinite(frame["Low"])
        valid &= frame["High"].ge(frame[["Open", "Close"]].max(axis=1))
        valid &= frame["Low"].gt(0) & frame["Low"].le(frame[["Open", "Close"]].min(axis=1))
    return frame.where(valid, axis=0)


def _adjusted_open(frame):
    return (frame["Open"] * frame["Adj Close"] / frame["Close"]).to_numpy()


def _squared_distances(prior, query):
    """Whiten with 10% shrinkage toward independent, standardized features."""
    scale = prior.std().replace(0, 1)
    standardized = ((prior - prior.mean()) / scale).to_numpy()
    covariance = np.atleast_2d(np.cov(standardized, rowvar=False))
    precision = np.linalg.inv(0.9 * covariance + 0.1 * np.eye(prior.shape[1]))
    delta = ((prior - query) / scale).to_numpy()
    pair = np.einsum("ij,jk,ik->i", delta, precision, delta)
    reference = np.einsum("ij,jk,ik->i", standardized, precision, standardized)
    centered_query = ((query - prior.mean()) / scale).to_numpy()
    return pair / prior.shape[1], reference, float(centered_query @ precision @ centered_query)


def _visual_projection(prior, displayed):
    mean = prior.mean()
    scale = prior.std().replace(0, 1)
    standardized = ((prior - mean) / scale).to_numpy()
    _, singular_values, components = np.linalg.svd(standardized, full_matrices=False)
    loadings = components[:3].copy()
    # Use a consistent sign for each axis by orienting its largest loading positively.
    anchors = loadings[np.arange(len(loadings)), np.argmax(np.abs(loadings), axis=1)]
    loadings *= np.where(anchors < 0, -1, 1)[:, None]
    projection = ((displayed - mean) / scale).to_numpy() @ loadings.T
    variance = np.square(singular_values)
    explained = variance[:3] / variance.sum() if variance.sum() else np.zeros(3)
    return projection, {
        "features": prior.columns.tolist(),
        "loadings": loadings.tolist(),
        "explained_variance_ratio": explained.tolist(),
        "fit_observations": len(prior),
    }


def _summarize(items):
    if not items:
        return dict(count=0, effective_sample_size=0, mean_excess_return=None,
                    mean_absolute_return=None, net_mean_excess_return=None, worst_excess_return=None,
                    excess_quantiles=None, hit_rate=None, downside_frequency=None)
    log_weights = -0.5 * np.square([item["distance"] for item in items])
    weights = np.exp(log_weights - log_weights.max())
    weights /= weights.sum()
    excess = np.array([item["excess_return"] for item in items])
    order = np.argsort(excess, kind="stable")
    sorted_excess = excess[order]
    cumulative_weight = np.cumsum(weights[order])
    quantiles = {
        name: float(sorted_excess[np.searchsorted(cumulative_weight, probability)])
        for name, probability in (("p10", 0.1), ("median", 0.5), ("p90", 0.9))
    }
    mean = float(weights @ excess)
    return dict(count=len(items), effective_sample_size=float(1 / (weights @ weights)),
                mean_excess_return=mean, net_mean_excess_return=mean - 0.002,
                mean_absolute_return=float(weights @ [item["absolute_return"] for item in items]),
                worst_excess_return=float(excess.min()), excess_quantiles=quantiles,
                hit_rate=float(weights[excess > 0].sum()),
                downside_frequency=float(weights[excess < 0].sum()))


def explore(bars: pd.DataFrame, benchmark: pd.DataFrame, as_of: str | None = None,
            horizon: int = 5, k: int = 30, max_distance: float | None = None,
            *, environment_weight: float = 0.4, hindsight: bool = False,
            sector: pd.DataFrame | None = None, lookback_sessions: int | None = None):
    if horizon not in HORIZONS:
        raise ValueError("Horizon must be 1, 5, 10, or 20 sessions")
    if not 1 <= k <= 100 or (max_distance is not None and
                              (not np.isfinite(max_distance) or max_distance <= 0)):
        raise ValueError("K must be 1–100 and maximum distance must be finite and positive")
    if not 0 < environment_weight < 1:
        raise ValueError("Environment weight must be between 0 and 1, exclusive")
    if lookback_sessions is not None and lookback_sessions < 1:
        raise ValueError("Analog lookback must be positive")

    exchange = calendar()
    first = max(bars.index.min(), benchmark.index.min())
    last = max(bars.index.max(), benchmark.index.max())
    latest_shared = min(bars.index.max(), benchmark.index.max())
    cutoff = min(last, pd.Timestamp(as_of)) if as_of else latest_shared
    if cutoff < first:
        raise ValueError("No shared price history at the requested date")
    sessions = exchange.sessions_in_range(first, last if hindsight else cutoff)
    cutoff_pos = sessions.searchsorted(cutoff, side="right") - 1
    stock_frame, market_frame = _aligned(bars, sessions), _aligned(benchmark, sessions)
    stock_open, market_open = _adjusted_open(stock_frame), _adjusted_open(market_frame)
    sector_open = _adjusted_open(_aligned(sector, sessions)) if sector is not None else None

    close = stock_frame["Adj Close"].iloc[:cutoff_pos + 1]
    volume = stock_frame["Volume"].iloc[:cutoff_pos + 1]
    market_close = market_frame["Adj Close"].iloc[:cutoff_pos + 1]
    points = pd.DataFrame({
        "return_5": close.pct_change(5, fill_method=None),
        "volume_ratio": volume / volume.shift().rolling(20).mean(),
        "volatility": close.pct_change(fill_method=None).rolling(20).std(),
        "market_return_20": market_close.pct_change(20, fill_method=None),
        "market_volatility": market_close.pct_change(fill_method=None).rolling(20).std(),
    }).replace([np.inf, -np.inf], np.nan).dropna()
    if len(points) < 65:
        raise ValueError("At least 65 usable observations are required")
    if points.index[-1] != sessions[cutoff_pos]:
        raise ValueError("Stock or SPY data is incomplete on the requested session")
    query, prior = points.iloc[-1], points.iloc[:-1]
    stock_sq, scores, query_score = _squared_distances(prior[FEATURES], query[FEATURES])
    market_sq, _, _ = _squared_distances(prior[ENVIRONMENT], query[ENVIRONMENT])
    distances = np.sqrt(np.maximum(0, (1 - environment_weight) * stock_sq + environment_weight * market_sq))
    standardized_delta = (prior - query) / prior.std().replace(0, 1)
    positions = sessions.get_indexer(prior.index)
    exits = positions + horizon + 1
    eligible = exits <= cutoff_pos
    if lookback_sessions is not None:
        eligible &= cutoff_pos - positions <= lookback_sessions
    entries, exits = positions[eligible] + 1, exits[eligible]
    endpoint_prices = np.column_stack((stock_open[entries], stock_open[exits],
                                      market_open[entries], market_open[exits]))
    valid = (np.isfinite(endpoint_prices) & (endpoint_prices > 0)).all(axis=1)
    stock_entry, stock_exit, market_entry, market_exit = endpoint_prices[valid].T
    unconditional_excess = stock_exit / stock_entry - market_exit / market_entry
    baseline = {
        "count": len(unconditional_excess),
        "mean_excess_return": float(unconditional_excess.mean()) if len(unconditional_excess) else None,
    }

    def outcome(position, holding, limit):
        entry, exit_ = position + 1, position + holding + 1
        if exit_ > limit:
            return None
        prices = [stock_open[entry], stock_open[exit_], market_open[entry], market_open[exit_]]
        if not all(np.isfinite(v) and v > 0 for v in prices):
            return None
        absolute = float(prices[1] / prices[0] - 1)
        market = float(prices[3] / prices[2] - 1)
        sector_return = None
        if sector_open is not None and all(np.isfinite(sector_open[i]) and sector_open[i] > 0
                                           for i in (entry, exit_)):
            sector_return = float(sector_open[exit_] / sector_open[entry] - 1)
        return dict(entry_date=sessions[entry].date().isoformat(),
                    exit_date=sessions[exit_].date().isoformat(),
                    entry_timestamp=exchange.session_open(sessions[entry]).isoformat(),
                    exit_timestamp=exchange.session_open(sessions[exit_]).isoformat(),
                    outcome_available_at=None, absolute_return=absolute, benchmark_return=market,
                    excess_return=absolute - market, sector_benchmark_return=sector_return,
                    sector_excess_return=None if sector_return is None else absolute - sector_return,
                    maturity_status="hindsight" if exit_ > cutoff_pos else "observed_in_snapshot")

    raw, controlled, accepted_positions = [], [], []
    for i in np.argsort(distances, kind="stable"):
        distance = float(distances[i])
        if max_distance is not None and distance > max_distance:
            break
        position = positions[i]
        if lookback_sessions is not None and cutoff_pos - position > lookback_sessions:
            continue
        primary = outcome(position, horizon, cutoff_pos)
        if primary is None:
            continue
        item = dict(date=prior.index[i].date().isoformat(), distance=distance,
                    stock_distance=float(np.sqrt(max(0, stock_sq[i]))),
                    environment_distance=float(np.sqrt(max(0, market_sq[i]))),
                    features=prior.iloc[i].to_dict(),
                    standardized_delta=standardized_delta.iloc[i].to_dict(), **primary)
        if len(raw) < k:
            raw.append(item)
        if len(controlled) < k and all(abs(position - other) >= horizon for other in accepted_positions):
            controlled.append(item)
            accepted_positions.append(position)
        if len(controlled) == k and len(raw) == k:
            break

    def return_path(position, limit):
        entry = position + 1
        path = []
        for session in range(entry, min(entry + max(HORIZONS), limit) + 1):
            stock, market = stock_open[session], market_open[session]
            absolute = float(stock / stock_open[entry] - 1) if np.isfinite(stock) else None
            benchmark_return = float(market / market_open[entry] - 1) if np.isfinite(market) else None
            path.append(dict(
                session=session - entry, date=sessions[session].date().isoformat(),
                absolute_return=absolute, benchmark_return=benchmark_return,
                excess_return=None if absolute is None or benchmark_return is None
                else absolute - benchmark_return,
                hindsight=bool(session > cutoff_pos),
            ))
        return path

    def add_outcomes(items):
        limit = len(sessions) - 1 if hindsight else cutoff_pos
        enriched = []
        for item in items:
            position = sessions.get_loc(item["date"])
            enriched.append(dict(
                item, outcomes={str(h): outcome(position, h, limit) for h in HORIZONS},
                return_path=return_path(position, limit),
            ))
        return enriched

    summary = _summarize(controlled)
    matched_dates = {pd.Timestamp(item["date"]) for item in raw + controlled}
    displayed = points.loc[points.index.isin(matched_dates) | points.index.isin(points.index[-2000:])]
    projection, projection_metadata = _visual_projection(prior, displayed)
    plotted = displayed.assign(pc1=projection[:, 0], pc2=projection[:, 1], pc3=projection[:, 2])
    reasons = ["UNCALIBRATED_GATES", "UNVERIFIED_HISTORICAL_AVAILABILITY"]
    if summary["effective_sample_size"] < 20:
        reasons.append("LOW_EFFECTIVE_SAMPLE_SIZE")
    return dict(as_of=points.index[-1].date().isoformat(), horizon=horizon,
                model_version="same-stock-shrinkage-v1",
                query=query.to_dict(), percentile=float((scores <= query_score).mean() * 100),
                observation_count=len(points),
                projection=projection_metadata,
                points=[dict(date=date.date().isoformat(), **row.to_dict())
                        for date, row in plotted.iterrows()],
                analogs=add_outcomes(controlled), raw_analogs=add_outcomes(raw),
                summary=summary, raw_summary=_summarize(raw), unconditional_baseline=baseline,
                decision="INSUFFICIENT DATA", reason_codes=reasons,
                mode="hindsight" if hindsight else "exploratory", validated=False,
                warning="Exploratory estimates from adjusted daily bars. Historical availability and revisions are unverified.")
