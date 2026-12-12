"""Replay matched long-only allocations from saved universe observations."""

from functools import lru_cache

import numpy as np
import pandas as pd

from .pair_forward import trade_return
from .pair_portfolio import Account
from .research import calendar
from .universe_divergence import synthetic_universe
from .universe_ledger import RULE, session_record


@lru_cache(maxsize=2)
def demo_ledger(*, edge=False):
    bars, members = synthetic_universe()
    bars = {symbol: frame.assign(Dividends=0., **{"Stock Splits": 0.}) for symbol, frame in bars.items()}
    if edge:
        # Show the full workflow on planted cases without modifying the original replay demo.
        rng = np.random.default_rng(730)
        names = list(bars)
        end = len(bars[names[0]])
        for day in range(end - 72, end):
            for symbol in rng.choice(names, 4, replace=False):
                columns = ["Open", "Close", "Adj Close"]
                bars[symbol].loc[bars[symbol].index[day], columns] *= rng.uniform(.92, .96)
        for member in members:
            member["sector_benchmark"] = "DEMO-" + member["sector"]
        for benchmark in sorted({member["sector_benchmark"] for member in members}):
            prices = pd.DataFrame({m["ticker"]: bars[m["ticker"]]["Adj Close"]
                                   for m in members if m["sector_benchmark"] == benchmark})
            close = np.exp(np.log(prices).mean(axis=1))
            bars[benchmark] = pd.DataFrame({"Open": close, "Close": close, "Adj Close": close,
                                            "Dividends": 0., "Stock Splits": 0., "Volume": 1_000_000})
    sessions = next(iter(bars.values())).index[-(72 if edge else 32):]
    days = {}
    for i, session in enumerate(sessions):
        row = session_record(bars, members, session, calendar().session_close(session), {})
        if edge:
            row["catalysts"] = {"status": "synthetic", "issuers": {
                member["ticker"]: {"events": [{"items": ["2.02"], "labels": ["Simulated earnings release"]}]
                                   if (i + j) % 4 == 0 else []}
                for j, member in enumerate(members)
            }}
        days[row["session"]] = row
    return {"members": members, "rule": RULE, "source": "demo"}, days


def replay_universe(manifest, days, start, end, cost, *, rankings=None, last_signal=None):
    dates = calendar().sessions_in_range(start, end).strftime("%Y-%m-%d").tolist()
    rule = manifest["rule"]
    limits, hold = rule["risk_limits"], rule["holding_sessions"]
    capital = limits["initial_capital"]
    members = {m["ticker"]: m for m in manifest["members"]}
    sectors = {ticker: m["sector"] for ticker, m in members.items()}
    divergence, reversal = Account(capital, capital), Account(capital, capital)
    accounts = (divergence, reversal)
    curve, trades, pending = [], [], []
    turnover = [0., 0.]
    blocked = 0
    stopped = None
    for index, day in enumerate(dates):
        if day not in days:
            stopped = {"session": day, "reason": "Session was not captured"}
            break
        quotes = days[day]["quotes"]
        missing = sorted((divergence.positions.keys() | reversal.positions.keys()) - quotes.keys())
        if missing:
            stopped = {"session": day, "reason": "Missing quotes for open positions", "tickers": missing}
            break
        for arm, account in enumerate(accounts):
            for ticker, position in account.positions.items():
                if position["exit_index"] == index:
                    q = quotes[ticker]
                    turnover[arm] += position["shares"] * (q["split"] or 1) * q["open"]
            account.advance(quotes, index, cost)
        for pair in pending:
            if pair["exit_index"] == index:
                window = dates[pair["entry_index"]:index + 1]
                net = trade_return(days, pair["ticker"], window, cost)
                baseline = trade_return(days, pair["reversal_ticker"], window, cost)
                benchmark = pair["sector_benchmark"]
                benchmark_net = trade_return(days, benchmark, window, cost) if benchmark else None
                pair.update(status="closed", divergence_net=net, reversal_net=baseline, benchmark_net=benchmark_net)
        pending = [trade for trade in pending if trade["status"] == "open"]

        if index and (last_signal is None or dates[index - 1] <= last_signal):
            signal_day = dates[index - 1]
            signals = days[signal_day]["signals"]
            laggards = sorted((row for row in signals if row["score"] <= rule["minimum_laggard_score"]),
                              key=lambda row: (row["score"], row["ticker"]))
            if rankings is not None:
                laggards = rankings.get(signal_day, [])
            alternatives = sorted(signals, key=lambda row: (row["reversal_return"], row["ticker"]))
            for row in laggards:
                ticker = row["ticker"]
                values = [account.mark(quotes, "open") for account in accounts]
                stakes = [nav * limits["entry_fraction"] for nav in values]
                if ticker not in quotes or not divergence.can_open(ticker, stakes[0], values[0], quotes, sectors, limits, cost):
                    blocked += 1
                    continue
                alternative = next((p for p in alternatives if p["ticker"] in quotes
                                    and sectors[p["ticker"]] == sectors[ticker]
                                    and reversal.can_open(p["ticker"], stakes[1], values[1], quotes, sectors, limits, cost)), None)
                if alternative is None:
                    blocked += 1
                    continue
                for arm, (account, symbol) in enumerate(zip(accounts, (ticker, alternative["ticker"]))):
                    account.enter(symbol, stakes[arm], quotes[symbol]["open"], index + hold, cost)
                    turnover[arm] += stakes[arm]
                trade = {"signal": signal_day, "entry": day,
                         "exit": calendar().session_offset(day, hold).date().isoformat(),
                         "entry_index": index, "exit_index": index + hold, "ticker": ticker,
                         "reversal_ticker": alternative["ticker"], "score": row["score"],
                         "reversal_return": alternative["reversal_return"],
                         "sector": sectors[ticker], "sector_benchmark": members[ticker].get("sector_benchmark"),
                         "status": "open", "divergence_net": None, "reversal_net": None, "benchmark_net": None}
                pending.append(trade)
                trades.append(trade)

        curve.append({"session": day, "divergence": divergence.close_day(quotes, sectors, limits),
                      "reversal": reversal.close_day(quotes, sectors, limits)})

    def metrics(account, arm, name):
        return {"total_return": curve[-1][name] / capital - 1 if curve else None,
                "drawdown": account.drawdown if curve else None,
                "turnover": turnover[arm] / capital, "limit_breach_days": account.limit_breaches}

    closed = [t for t in trades if t["status"] == "closed"]
    benchmarked = [t for t in closed if t["benchmark_net"] is not None]
    return {"source": manifest["source"], "start": start, "end": end, "replayed_through": curve[-1]["session"] if curve else None,
            "rule": rule, "round_trip_cost": cost, "curve": curve, "stopped": stopped, "blocked": blocked,
            "divergence": metrics(divergence, 0, "divergence"), "reversal": metrics(reversal, 1, "reversal"),
            "closed": len(closed), "open": len(pending), "benchmark_coverage": len(benchmarked),
            "mean_sector_excess": (sum(t["divergence_net"] - t["benchmark_net"] for t in benchmarked) / len(benchmarked)
                                   if benchmarked else None),
            "trades": [{k: v for k, v in t.items() if k not in ("entry_index", "exit_index")} for t in reversed(trades)]}
