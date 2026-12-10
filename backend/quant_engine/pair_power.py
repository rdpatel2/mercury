"""Pre-study power estimates from capital-matched development-only data."""

import numpy as np
import pandas as pd

from .pair_backtest import HOLD_SESSIONS, backtest_pairs
from .pair_portfolio import RISK_LIMITS, match_portfolios
from .pair_validation import BLOCK_SESSIONS, BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, RULE
from .pairs import _histories

MINIMUM_EFFECT = 0.005
TARGET_POWER = 0.80
DURATION = 252
FLOORS = {"dates": 60, "predictions": 200, "clusters": 50}


def development_sample(bars, members, start, end):
    available = {symbol: frame.loc[:end] for symbol, frame in bars.items() if not frame.loc[:end].empty}
    symbols = sorted(member["ticker"] for member in members if member["ticker"] in available)
    result = backtest_pairs(available, members, start, end, collect_signals=True, **RULE)
    sessions, closes, opens = _histories(available, symbols, end)
    begin = sessions.searchsorted(start)
    study_sessions = sessions[begin:]
    names = study_sessions.strftime("%Y-%m-%d").tolist()
    trailing = closes.pct_change(HOLD_SESSIONS, fill_method=None)
    eligible = closes.pct_change(fill_method=None).shift(1).notna().rolling(RULE["lookback"]).sum().eq(RULE["lookback"])
    days = {}
    for index, day in enumerate(names, begin):
        session = sessions[index]
        quotes = {symbol: {"open": float(opens[symbol][index]), "close": float(closes.at[session, symbol]),
                           "split": 0.0, "dividend": 0.0}
                  for symbol in symbols if np.isfinite(opens[symbol][index]) and pd.notna(closes.at[session, symbol])}
        days[day] = {"quotes": quotes, "candidates": result["signals_by_date"].get(day, []),
                     "reversal_rank": trailing.loc[session].where(eligible.loc[session]).dropna()
                     .sort_values(kind="stable").index.tolist()}
    filled, _ = match_portfolios({"members": members, "policy": {"risk_limits": RISK_LIMITS}},
                                  days, names, RULE["cost"], strict=False)
    daily = np.full(len(names), np.nan)
    counts = np.zeros(len(names), dtype=int)
    for index, day in enumerate(names):
        trades = filled.get(day, [])
        if not trades:
            continue
        entry, exit_ = begin + index + 1, begin + index + 1 + HOLD_SESSIONS
        edges = [opens[pair["laggard"]][exit_] / opens[pair["laggard"]][entry]
                 - opens[alternative][exit_] / opens[alternative][entry]
                 for pair, alternative in trades]
        if np.isfinite(edges).all():
            daily[index], counts[index] = np.mean(edges), len(edges)
    return daily, counts


def power_plan(daily, trades):
    observed = np.isfinite(daily)
    if observed.sum() < BLOCK_SESSIONS or len(daily) < 2 * BLOCK_SESSIONS:
        raise ValueError("The development period has too few matched dates for block-bootstrap power planning")
    centered = daily - np.nanmean(daily)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    rows = rng.integers(0, len(daily) - BLOCK_SESSIONS + 1, size=(BOOTSTRAP_DRAWS, 126))
    indexes = (rows[:, :, None] + np.arange(BLOCK_SESSIONS)).reshape(BOOTSTRAP_DRAWS, -1)
    simulated = centered[indexes]
    powers = []
    required = None
    for duration in [DURATION] + list(range(260, simulated.shape[1] + 1, 20)):
        sample = simulated[:, :duration]
        counts = np.isfinite(sample).sum(axis=1)
        valid = counts > 0
        means = np.nansum(sample[valid], axis=1) / counts[valid]
        boundary = np.quantile(means, 0.975)
        power = float(np.mean(means + MINIMUM_EFFECT > boundary))
        powers.append({"sessions": duration, "power": power})
        if power >= TARGET_POWER:
            # Convert the required duration into predeclared minimum observed sample counts.
            match = np.isfinite(sample)
            cluster_mask = match[:, :duration - duration % HOLD_SESSIONS].reshape(
                len(match), -1, HOLD_SESSIONS).any(axis=2).sum(axis=1)
            required = {"dates": max(FLOORS["dates"], int(np.ceil(np.mean(counts)))),
                        "predictions": max(FLOORS["predictions"],
                                           int(np.ceil(np.mean(trades[indexes[:, :duration]].sum(axis=1))))),
                        "clusters": max(FLOORS["clusters"], int(np.ceil(np.mean(cluster_mask))))}
            break
    return {
        "minimum_effect": MINIMUM_EFFECT, "target_power": TARGET_POWER, "block_sessions": BLOCK_SESSIONS,
        "draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED, "planned_sessions": DURATION,
        "power_at_planned_sessions": powers[0]["power"], "required": required,
        "estimated_sessions": powers[-1]["sessions"] if required else None,
        "development_signal_dates": int(observed.sum()),
        "development_predictions": int(trades.sum()),
        "development_paired_std": float(np.std(daily[observed], ddof=1)),
    }
