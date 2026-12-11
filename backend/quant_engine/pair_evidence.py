"""Matched benchmark summaries for the exploratory pair screen."""

import numpy as np
import pandas as pd

from .pairs import ROUND_TRIP_COST, _histories, _rolling_fit, gap_directions
from .research import _adjusted_open, _aligned, calendar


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


def _replay_trade(stock, spy, signal, horizon, through, cost):
    exchange = calendar()
    entry = exchange.session_offset(signal, 1)
    exit_ = exchange.session_offset(entry, horizon)
    sessions = pd.DatetimeIndex([entry, exit_])
    opens = _adjusted_open(_aligned(stock.loc[:through], sessions))
    entry_price, exit_price = [float(price) if np.isfinite(price) else None for price in opens]
    result = {
        "signal_date": signal.date().isoformat(), "entry_date": entry.date().isoformat(),
        "exit_date": exit_.date().isoformat(), "entry_price": entry_price, "exit_price": exit_price,
        "net_return": None, "spy_return": None,
    }
    if entry > through:
        return dict(result, status="pending_entry")
    if entry_price is None:
        return dict(result, status="missing_entry")
    if exit_ > through:
        return dict(result, status="pending_exit")
    if exit_price is None:
        return dict(result, status="missing_exit")

    if spy is not None and not spy.empty:
        benchmark = _adjusted_open(_aligned(spy.loc[:through], sessions))
        if np.isfinite(benchmark).all():
            result["spy_return"] = float(benchmark[1] / benchmark[0] - 1)
    return dict(result, status="completed", net_return=exit_price / entry_price - 1 - cost)


def add_pair_evidence(bars, members, screen, latest):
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
    horizon, cost = screen["horizon"], screen["round_trip_cost"]
    for pair in screen["pairs"]:
        left, right, stock = pair["left"], pair["right"], pair["laggard"]
        peer = right if stock == left else left
        _, _, _, z = _rolling_fit(logs[left], logs[right], lookback)
        correlated = prior_returns[left].rolling(lookback).corr(prior_returns[right]) >= screen["min_correlation"]
        directions = gap_directions(z.to_numpy(), correlated.to_numpy(), screen["min_z"])
        direction = -1 if stock == left else 1
        pair["evidence"] = _summarize_outcomes(
            directions, direction, opens[stock], opens[peer], spy, horizon,
        )
        if directions[-1] == direction:
            prior = np.flatnonzero(directions != direction)
            gap_start = sessions[prior[-1] + 1] if prior.size else sessions[0]
            pair["gap_start_date"] = gap_start.date().isoformat()
            pair["gap_trade"] = _replay_trade(bars[stock], spy_frame, gap_start, horizon, latest, cost)
            if gap_start != as_of:
                pair["screen_date_trade"] = _replay_trade(bars[stock], spy_frame, as_of, horizon, latest, cost)
    screen["evidence_from"] = sessions[lookback + 1].date().isoformat()
