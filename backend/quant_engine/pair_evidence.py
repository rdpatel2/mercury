"""Matched benchmark summaries for the exploratory pair screen."""

import numpy as np
import pandas as pd

from .pairs import ROUND_TRIP_COST, _histories, _rolling_fit, gap_directions
from .research import _adjusted_open, _aligned


def _summarize_outcomes(directions, direction, stock, peer, spy, horizon):
    same_direction = directions == direction
    signals = np.flatnonzero(same_direction & ~np.r_[False, same_direction[:-1]])
    returns, matched_stock, matched_spy = [], [], []
    previous_exit = -1
    for signal in signals:
        entry, exit_ = signal + 1, signal + 1 + horizon
        if entry < previous_exit or exit_ >= len(directions):
            continue
        prices = np.array([stock[entry], stock[exit_], peer[entry], peer[exit_]])
        if not (np.isfinite(prices) & (prices > 0)).all():
            continue
        net = stock[exit_] / stock[entry] - 1 - ROUND_TRIP_COST
        returns.append(net)
        previous_exit = exit_
        if spy is not None:
            benchmark = spy[[entry, exit_]]
            if (np.isfinite(benchmark) & (benchmark > 0)).all():
                matched_stock.append(net)
                matched_spy.append(benchmark[1] / benchmark[0] - 1)

    # Treat floating-point remainder from subtracting exactly the modeled cost as flat.
    values = np.array(returns)
    flat = np.isclose(values, 0, atol=1e-12, rtol=0)
    return {
        "count": len(returns),
        "gains": int(((values > 0) & ~flat).sum()),
        "losses": int(((values < 0) & ~flat).sum()),
        "flat": int(flat.sum()),
        "mean_net_return": float(values.mean()) if returns else None,
        "benchmark_count": len(matched_spy),
        "matched_mean_net_return": float(np.mean(matched_stock)) if matched_stock else None,
        "mean_spy_return": float(np.mean(matched_spy)) if matched_spy else None,
    }


def add_pair_evidence(bars, members, screen):
    if not screen["pairs"]:
        return
    as_of = pd.Timestamp(screen["as_of"])
    symbols = [member["ticker"] for member in members if member["ticker"] in bars
               and not bars[member["ticker"]].empty and bars[member["ticker"]].index.min() <= as_of]
    sessions, closes, opens = _histories(bars, symbols, as_of)
    spy_frame = bars.get("SPY")
    spy = _adjusted_open(_aligned(spy_frame, sessions)) if spy_frame is not None and not spy_frame.empty else None
    logs = np.log(closes)
    prior_returns = logs.diff().shift(1)
    lookback = screen["lookback"]
    for pair in screen["pairs"]:
        left, right, stock = pair["left"], pair["right"], pair["laggard"]
        peer = right if stock == left else left
        _, _, _, z = _rolling_fit(logs[left], logs[right], lookback)
        correlated = prior_returns[left].rolling(lookback).corr(prior_returns[right]) >= screen["min_correlation"]
        directions = gap_directions(z.to_numpy(), correlated.to_numpy(), screen["min_z"])
        pair["evidence"] = _summarize_outcomes(
            directions, -1 if stock == left else 1, opens[stock], opens[peer], spy, screen["horizon"],
        )
    screen["evidence_from"] = sessions[lookback + 1].date().isoformat()
