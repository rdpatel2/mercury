"""Frozen chronological experiments for the pilot pair rule."""

from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from .pair_backtest import backtest_pairs
from .research import calendar

RULE = {"lookback": 120, "min_correlation": 0.70, "min_z": 2.0, "cost": 0.002}
COST_SCENARIOS_BPS = (10, 20, 50, 100)
BLOCK_SESSIONS = 20
BOOTSTRAP_DRAWS = 1_000
BOOTSTRAP_SEED = 42


def code_digest():
    digest = sha256()
    folder = Path(__file__).resolve().parent
    for name in ("pair_validation.py", "pair_backtest.py", "pairs.py", "research.py", "providers.py"):
        digest.update(folder.joinpath(name).read_bytes())
    return digest.hexdigest()


def chronological_folds(start, validation_start, test_start, end):
    if not start < validation_start < test_start <= end:
        raise ValueError("Dates must be ordered: development start, validation start, test start, then test end")
    exchange = calendar()
    sessions = exchange.sessions_in_range(start, end)
    ranges = {}
    for name, lower, upper in (
        ("development", start, validation_start),
        ("validation", validation_start, test_start),
        ("test", test_start, end + pd.Timedelta(days=1)),
    ):
        fold = sessions[(sessions >= lower) & (sessions < upper)]
        if len(fold) < 7:
            raise ValueError(f"The {name} window needs at least seven exchange sessions for a five-session trade")
        ranges[name] = {"start": fold[0].date().isoformat(), "end": fold[-1].date().isoformat()}
    return ranges


def _matched_statistics(daily, sessions, comparison):
    matched = [row for row in daily if row[comparison] is not None]
    count = len(matched)
    if not count:
        return {"matched_dates": 0, "pair_mean": None, "baseline_mean": None,
                "mean_difference": None, "block_interval_95": None}
    pair = np.array([row["pair_net"] for row in matched])
    baseline = np.array([row[comparison] for row in matched])
    differences = pair - baseline
    day_values = np.full(len(sessions), np.nan)
    dates = sessions.get_indexer(pd.to_datetime([row["signal_date"] for row in matched]))
    day_values[dates] = differences
    return {"matched_dates": count, "pair_mean": float(pair.mean()), "baseline_mean": float(baseline.mean()),
            "mean_difference": float(differences.mean()), "block_interval_95": block_interval(day_values)}


def block_interval(day_values):
    if len(day_values) >= 2 * BLOCK_SESSIONS and np.isfinite(day_values).sum() >= BLOCK_SESSIONS:
        rng = np.random.default_rng(BOOTSTRAP_SEED)
        blocks = (len(day_values) + BLOCK_SESSIONS - 1) // BLOCK_SESSIONS
        offsets = rng.integers(0, len(day_values) - BLOCK_SESSIONS + 1, size=(BOOTSTRAP_DRAWS, blocks))
        indices = (offsets[:, :, None] + np.arange(BLOCK_SESSIONS)).reshape(BOOTSTRAP_DRAWS, -1)
        samples = day_values[indices[:, :len(day_values)]]
        counts = np.isfinite(samples).sum(axis=1)
        means = np.nansum(samples[counts > 0], axis=1) / counts[counts > 0]
        if len(means):
            return np.quantile(means, [0.025, 0.975]).tolist()
    return None


def evaluate_fold(bars, members, fold, rule):
    start, end = pd.Timestamp(fold["start"]), pd.Timestamp(fold["end"])
    # Physically clip input frames to the fold end, including benchmark and warm-up history.
    available = {symbol: frame.loc[:end] for symbol, frame in bars.items()}
    result = backtest_pairs(available, members, start, end, collect_daily=True, **rule)
    daily = result["daily_comparisons"]
    sessions = calendar().sessions_in_range(start, end)
    mean_net = result["mean_net_return"]
    stress = {
        str(bps): None if mean_net is None else mean_net + rule["cost"] - bps / 10_000
        for bps in COST_SCENARIOS_BPS
    }
    keys = ("signals", "completed_trades", "pending", "missing_entry", "missing_exit",
            "mean_net_return", "win_rate", "stocks_loaded", "universe_size")
    summary = {key: result[key] for key in keys}
    monthly = {}
    for row in daily:
        month = row["signal_date"][:7]
        totals = monthly.setdefault(month, [0, 0, 0.0])
        totals[0] += 1
        totals[1] += row["trades"]
        totals[2] += row["pair_net"]
    months = [{"month": month, "signal_dates": dates, "completed_trades": trades,
               "mean_date_net_return": total / dates}
              for month, (dates, trades, total) in monthly.items()]
    return {**fold, **summary, "signal_dates": len(daily),
            "daily_comparisons": daily, "monthly": months,
            "reversal_comparison": _matched_statistics(daily, sessions, "reversal_net"),
            "spy_comparison": _matched_statistics(daily, sessions, "spy_net"), "cost_stress": stress}


def write_once(path, payload):
    """Publish a complete local JSON record without replacing an existing run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent) as temporary:
        json.dump(payload, temporary, allow_nan=False)
        temporary.flush()
        os.link(temporary.name, path)
