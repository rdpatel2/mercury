"""Walk-forward event replay for five-session long-only pair trades."""

from array import array
from heapq import heappush, heapreplace
from itertools import combinations

import numpy as np
import pandas as pd

from .pairs import ROUND_TRIP_COST, _histories, _rolling_fit, gap_directions

HOLD_SESSIONS = 5
TRADE_LIMIT = 500


def _keep_recent(heap, key, trade):
    if len(heap) < TRADE_LIMIT:
        heappush(heap, (key, trade))
    elif key > heap[0][0]:
        heapreplace(heap, (key, trade))


def backtest_pairs(bars, members, start, end, *, lookback=120, min_correlation=0.7,
                   min_z=2.0, cost=ROUND_TRIP_COST, evidence_pairs=(), collect_daily=False,
                   collect_signals=False):
    symbols = sorted(member["ticker"] for member in members
                     if member["ticker"] in bars and not bars[member["ticker"]].empty
                     and bars[member["ticker"]].index.min() <= end)
    if len(symbols) < 2:
        raise ValueError("At least two pilot stocks need history in the requested period")
    if start > end:
        raise ValueError("The start date must be on or before the end date")
    if not 0 <= cost < 1 or lookback < 3 or not 0 <= min_correlation <= 1 or min_z <= 0:
        raise ValueError("Invalid backtest settings")

    instruments = symbols + (["SPY"] if "SPY" in bars and not bars["SPY"].empty else [])
    sessions, closes, opens = _histories(bars, instruments, end)
    first = sessions.searchsorted(start)
    if first == len(sessions):
        raise ValueError("No exchange sessions in the requested backtest dates")
    warmup = max(0, first - lookback - 2)
    log_prices = np.log(closes.iloc[warmup:])
    prior_returns = log_prices.diff().shift(1)
    start_index = first - warmup
    benchmark = opens.get("SPY", np.full(len(sessions), np.nan))
    dates = sessions.strftime("%Y-%m-%d").tolist()

    net_returns = array("d")
    narrowed_count = comparable_spreads = 0
    benchmark_count = excess_sum = 0
    totals = dict(signals=0, pending=0, missing_entry=0, missing_exit=0)
    trades, winners = [], []
    profitable_count = 0
    pair_evidence = {key: [0, 0, 0.0] for key in evidence_pairs}
    opens_delta = np.zeros(len(sessions) + 1, dtype=int)
    path_sums = np.zeros(HOLD_SESSIONS + 1)
    path_counts = np.zeros(HOLD_SESSIONS + 1, dtype=int)
    tested_pairs = 0
    stocks_in_trades = set()
    signal_records = {}
    if collect_daily:
        stock_prices = log_prices[symbols]
        complete = prior_returns[symbols].notna().rolling(lookback).sum().eq(lookback)
        reversal_scores = (stock_prices - stock_prices.shift(HOLD_SESSIONS)).where(complete)
        reversal_values = reversal_scores.fillna(np.inf).to_numpy()
        reversal_indices = reversal_values.argmin(axis=1)
        reversal_valid = np.isfinite(reversal_values).any(axis=1)
        daily_count = np.zeros(len(sessions), dtype=int)
        daily_net = np.zeros(len(sessions))

    for left, right in combinations(symbols, 2):
        correlation = prior_returns[left].rolling(lookback).corr(prior_returns[right])
        correlated = correlation.to_numpy() >= min_correlation
        full_window = (prior_returns[left].notna() & prior_returns[right].notna()).rolling(lookback).sum()
        correlated &= full_window.to_numpy() == lookback
        if not correlated[start_index:].any():
            continue
        tested_pairs += 1
        beta, intercept, _, standardized = _rolling_fit(log_prices[left], log_prices[right], lookback)
        z_values = standardized.to_numpy()
        directions = gap_directions(z_values, correlated, min_z)
        active = np.flatnonzero((directions != 0) & (directions != np.r_[0, directions[:-1]]))
        for signal in active[active >= start_index]:
            totals["signals"] += 1
            session = signal + warmup
            entry, exit_ = session + 1, session + 1 + HOLD_SESSIONS
            laggard = left if directions[signal] < 0 else right
            if collect_signals:
                signal_records.setdefault(dates[session], []).append({
                    "left": left, "right": right, "laggard": laggard, "z_score": float(z_values[signal]),
                })
            long = opens[laggard]
            if entry >= len(sessions):
                totals["pending"] += 1
                continue
            if not np.isfinite(long[entry]) or long[entry] <= 0:
                totals["missing_entry"] += 1
                continue
            if exit_ >= len(sessions):
                totals["pending"] += 1
                continue
            if not np.isfinite(long[exit_]) or long[exit_] <= 0:
                totals["missing_exit"] += 1
                continue

            # Each pair signal has its own long trade, even if another trade buys the same stock.
            path = long[entry:exit_ + 1] / long[entry] - 1
            net = float(path[-1] - cost)
            net_returns.append(net)
            if collect_daily:
                daily_count[session] += 1
                daily_net[session] += net
            profitable = net > 0
            profitable_count += int(profitable)
            evidence = pair_evidence.get((left, right, laggard))
            if evidence is not None:
                evidence[0] += 1
                evidence[1] += int(profitable)
                evidence[2] += net
            stocks_in_trades.add(laggard)
            path[-1] = net
            valid = np.isfinite(path)
            path_sums[valid] += path[valid]
            path_counts[valid] += 1
            opens_delta[entry] += 1
            opens_delta[exit_] -= 1

            spread_prices = [opens[left][entry], opens[right][entry], opens[left][exit_], opens[right][exit_]]
            narrowed = None
            if np.all(np.isfinite(spread_prices)) and min(spread_prices) > 0:
                l_entry, r_entry, l_exit, r_exit = np.log(spread_prices)
                hedge, baseline = beta.iloc[signal], intercept.iloc[signal]
                narrowed = bool(abs(l_exit - hedge * r_exit - baseline) < abs(l_entry - hedge * r_entry - baseline))
                comparable_spreads += 1
                narrowed_count += int(narrowed)

            spy_return = None
            if all(np.isfinite(benchmark[pos]) and benchmark[pos] > 0 for pos in (entry, exit_)):
                spy_return = float(benchmark[exit_] / benchmark[entry] - 1)
                excess_sum += net - spy_return
                benchmark_count += 1

            key = (int(session), left, right)
            if (len(trades) < TRADE_LIMIT or key > trades[0][0] or
                    (profitable and (len(winners) < TRADE_LIMIT or key > winners[0][0]))):
                trade = {
                    "signal_date": dates[session], "entry_date": dates[entry], "exit_date": dates[exit_],
                    "left": left, "right": right, "laggard": laggard, "z_score": float(z_values[signal]),
                    "gross_return": float(path[-1] + cost), "net_return": net, "spy_return": spy_return,
                    "spread_narrowed": narrowed,
                }
                _keep_recent(trades, key, trade)
                if profitable:
                    _keep_recent(winners, key, trade)

    values = np.frombuffer(net_returns, dtype=np.float64)
    count = len(values)
    curve = [float(total / n) if n else None for total, n in zip(path_sums, path_counts, strict=True)]
    result = {
        "from": dates[first], "through": dates[-1], "hold_sessions": HOLD_SESSIONS, "round_trip_cost": cost,
        "lookback": lookback, "min_correlation": min_correlation, "min_z": min_z,
        "stocks_loaded": len(symbols), "universe_size": len(members), "correlated_pairs": tested_pairs,
        "completed_trades": count, "stocks_traded": len(stocks_in_trades), **totals,
        "profitable_trade_count": profitable_count,
        "max_simultaneous_completed_trades": int(opens_delta.cumsum().max()),
        "mean_net_return": float(values.mean()) if count else None,
        "median_net_return": float(np.median(values)) if count else None,
        "win_rate": float((values > 0).mean()) if count else None,
        "best_net_return": float(values.max()) if count else None,
        "worst_net_return": float(values.min()) if count else None,
        "mean_excess_vs_spy": float(excess_sum / benchmark_count) if benchmark_count else None,
        "benchmark_trade_count": benchmark_count,
        "convergence_rate": float(narrowed_count / comparable_spreads) if comparable_spreads else None,
        "comparable_spreads": comparable_spreads,
        "mean_holding_path": curve, "path_counts": path_counts.tolist(),
        "trades": [item[1] for item in sorted(trades, reverse=True)],
        "profitable_trades": [item[1] for item in sorted(winners, reverse=True)],
        "pair_evidence": [
            {"left": left, "right": right, "laggard": laggard, "count": total, "wins": wins,
             "mean_net_return": float(net / total) if total else None}
            for (left, right, laggard), (total, wins, net) in pair_evidence.items()
        ],
        "validated": False,
    }
    if collect_daily:
        daily = []
        for session in np.flatnonzero(daily_count):
            local = session - warmup
            entry, exit_ = session + 1, session + 1 + HOLD_SESSIONS

            def matched_return(prices):
                if all(np.isfinite(prices[pos]) and prices[pos] > 0 for pos in (entry, exit_)):
                    return float(prices[exit_] / prices[entry] - 1 - cost)
                return None

            reversal = matched_return(opens[symbols[reversal_indices[local]]]) if reversal_valid[local] else None
            daily.append({"signal_date": dates[session], "trades": int(daily_count[session]),
                          "pair_net": float(daily_net[session] / daily_count[session]),
                          "reversal_net": reversal, "spy_net": matched_return(benchmark)})
        result["daily_comparisons"] = daily
    if collect_signals:
        result["signals_by_date"] = {
            day: sorted(rows, key=lambda row: (-abs(row["z_score"]), row["left"], row["right"]))
            for day, rows in signal_records.items()
        }
    return result
