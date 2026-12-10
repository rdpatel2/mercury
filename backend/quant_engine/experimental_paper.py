"""Timestamped experiment records and a separate paper account."""

from datetime import datetime, timezone
import json

import numpy as np
import pandas as pd

from .experimental import COST, HOLD, MIN_ANALOGS, MIN_BLOCKS, _interval, _relation, experimental_screen, gate
from .pair_exits import gap_witness
from .pair_forward import _bar_for_capture, load_days, save_day
from .pair_portfolio import RISK_LIMITS
from .pairs import _histories
from .research import calendar, last_completed_session


def _previous_account(previous):
    if not previous:
        return {"cash": RISK_LIMITS["initial_capital"], "positions": {},
                "pending": [], "equity": RISK_LIMITS["initial_capital"]}
    account = previous[max(previous)]["paper"]
    return json.loads(json.dumps(account))


def advance_account(previous, quotes, session):
    account = _previous_account(previous)
    day = session.date().isoformat()
    fills, rejected = [], []
    held = account["positions"]
    last = max(previous, default=None)
    gap = last is not None and calendar().next_session(pd.Timestamp(last)) != session
    previous_complete = not previous or previous[last]["paper"].get("continuous", True)
    continuous = previous_complete and not (gap and held)
    for ticker, position in list(held.items()):
        if ticker not in quotes:
            continue
        price = quotes[ticker]
        position["quantity"] *= price["split"] or 1
        account["cash"] += position["quantity"] * price["dividend"]
        if day >= position["scheduled"] or position.get("sell_next"):
            proceeds = position["quantity"] * price["open"] - position["principal"] * COST / 2
            account["cash"] += proceeds
            fills.append({"ticker": ticker, "action": "SELL", "price": price["open"], "quantity": position["quantity"],
                          "reason": "experimental early exit" if position.get("sell_next") else "five-session scheduled exit"})
            del held[ticker]

    # Only orders logged before this open can enter. Missed sessions are never filled retroactively.
    for order in account["pending"]:
        ticker = order["ticker"]
        if order["entry_session"] != day or ticker not in quotes or ticker in held:
            rejected.append({"ticker": ticker, "reason": "Missed intended open, missing quote, or already held"})
            continue
        if not continuous:
            rejected.append({"ticker": ticker, "reason": "Paper balance is unverified after a gap in captured holdings"})
            continue
        if any(symbol not in quotes for symbol in held):
            rejected.append({"ticker": ticker, "reason": "Cannot mark all existing positions at the open"})
            continue
        exposure = {symbol: position["quantity"] * quotes[symbol]["open"] for symbol, position in held.items()}
        nav = account["cash"] + sum(exposure.values())
        size = nav * RISK_LIMITS["entry_fraction"]
        sector_value = sum(value for symbol, value in exposure.items() if held[symbol]["sector"] == order["sector"])
        if (len(held) >= RISK_LIMITS["maximum_positions"] or size <= 0 or size * (1 + COST / 2) > account["cash"]
                or sector_value + size > nav * RISK_LIMITS["maximum_sector_fraction"]
                or any(value > nav * RISK_LIMITS["maximum_position_fraction"] for value in exposure.values())):
            rejected.append({"ticker": ticker, "reason": "Cash, position, or sector limit at the open"})
            continue
        quantity = size / quotes[ticker]["open"]
        account["cash"] -= size * (1 + COST / 2)
        held[ticker] = {**order, "quantity": quantity, "principal": size,
                        "scheduled": calendar().session_offset(session, HOLD).date().isoformat()}
        fills.append({"ticker": ticker, "action": "BUY", "price": quotes[ticker]["open"], "quantity": quantity,
                      "reason": "Prior experimental decision"})
    account["pending"] = []
    account["fills"], account["rejected"] = fills, rejected
    account["equity"] = (account["cash"] + sum(position["quantity"] * quotes[ticker]["close"]
                                              for ticker, position in held.items())
                         if all(ticker in quotes for ticker in held) else None)
    account["continuous"] = continuous and account["equity"] is not None
    if not account["continuous"]:
        account["equity"] = None
    return account


def _sell_assessments(account, bars, previous, record, session):
    exits = []
    day = session.date().isoformat()
    for ticker, position in account["positions"].items():
        pair = position["pair"]
        left, right = pair["left"], pair["right"]
        key = left + ":" + right
        forecast, witness = None, None
        crossed = False
        if all(symbol in bars and symbol in record["quotes"] for symbol in (left, right)):
            sessions, closes, opens = _histories(bars, [left, right], session)
            logs = np.log(closes)
            beta, alpha, z, corr, _, _ = _relation(logs, left, right)
            if all(np.isfinite(series.iloc[-1]) for series in (beta, alpha, z)):
                residual = logs[left] - alpha - beta * logs[right]
                record["fits"][key] = {"hedge": float(beta.iloc[-1]), "intercept": float(alpha.iloc[-1]),
                                       "residual": float(residual.iloc[-1])}
                days = {**previous, day: record}
                witness = gap_witness(days, pair, position["signal_session"], day)
                prior_day = calendar().previous_session(session).date().isoformat()
                prior = gap_witness(days, pair, position["signal_session"], prior_day)
                crossed = bool(witness and prior and prior["dynamic_gap"] < 0 <= witness["dynamic_gap"])
                remaining = calendar().sessions_distance(session, pd.Timestamp(position["scheduled"])) - 2
                if crossed and remaining > 0:
                    # Match earlier equilibrium crossings in the held stock's direction.
                    # Net edge compares selling next open with continuing to the original exit.
                    aligned = residual.to_numpy() * (1 if ticker == left else -1)
                    good = np.isfinite(aligned[1:]) & np.isfinite(aligned[:-1])
                    analog = np.flatnonzero(good & (aligned[:-1] < 0) & (aligned[1:] >= 0)
                                           & (corr.to_numpy()[1:] >= .70)) + 1
                    analog = analog[analog + 1 + remaining < len(sessions)]
                    x = opens[ticker]
                    analog = analog[(x[analog + 1] > 0) & (x[analog + 1 + remaining] > 0)]
                    selected = []
                    for index in reversed(analog):
                        if not selected or selected[-1] - index >= HOLD:
                            selected.append(index)
                        if len(selected) == 40:
                            break
                    if selected:
                        selected = np.array(selected)
                        hold_returns = x[selected + 1 + remaining] / x[selected + 1] - 1
                        edge = -hold_returns
                        weight = np.full(len(selected), 1 / len(selected))
                        forecast = {"expected_net": float(edge.mean()), "expected_hold_return": float(hold_returns.mean()),
                                    "interval_95": _interval(edge, weight, selected // 20),
                                    "count": len(selected), "blocks": len(set(selected // 20)),
                                    "baseline_net": float(edge.mean()), "features": [],
                                    "analogs": [{"signal": sessions[i].date().isoformat(),
                                                 "entry": sessions[i + 1].date().isoformat(),
                                                 "exit": sessions[i + 1 + remaining].date().isoformat(),
                                                 "net_return": float(value), "weight": float(w)}
                                                for i, value, w in zip(selected, edge, weight, strict=True)]}
        interval = forecast["interval_95"] if forecast else None
        gates = [
            gate("fresh_position_data", bool(witness), "Observed fitted gap for the held stock" if witness else "Missing quotes or fitted equilibrium for the holding"),
            gate("equilibrium_crossing", crossed, "Held-stock gap crossed from negative to nonnegative" if crossed else "No observed negative-to-nonnegative transition"),
            gate("analog_support", forecast and forecast["count"] >= MIN_ANALOGS and forecast["blocks"] >= MIN_BLOCKS,
                 f'{forecast["count"]} analogs in {forecast["blocks"]} blocks' if forecast else "No mature comparable exit crossings"),
            gate("uncertainty", interval and interval[0] > 0,
                 f"Estimated benefit interval {interval[0]:.2%} to {interval[1]:.2%}" if interval else "No supported exit advantage interval"),
        ]
        decision = "SELL" if all(item["passed"] for item in gates) else "HOLD"
        if decision == "SELL":
            position["sell_next"] = True
        prediction = "UNAVAILABLE" if forecast is None else (
            "UP" if forecast["expected_hold_return"] > 0 else "DOWN" if forecast["expected_hold_return"] < 0 else "FLAT")
        exits.append({"ticker": ticker, "left": left, "right": right, "decision": decision,
                      "prediction": prediction, "tier": "experimental", "gates": gates,
                      "witness": witness, "forecast": forecast})
    return exits


def capture(folder, bars, members, provenance, session, *, clock=lambda: datetime.now(timezone.utc)):
    exchange = calendar()
    observed_at = clock()
    day = session.date().isoformat()
    previous = load_days(folder)
    if day in previous:
        return previous[day]
    close = exchange.session_close(session)
    next_session = exchange.next_session(session)
    if last_completed_session(observed_at) != session or not close <= observed_at < exchange.session_open(next_session):
        raise ValueError("Experimental capture must occur after the close and before the next open")
    quotes = {}
    for ticker in bars:
        source = provenance.get(ticker)
        if not source or source["source"] != "Yahoo Finance via yfinance":
            continue
        fetched = datetime.fromisoformat(source["checked_at"])
        quote = _bar_for_capture(bars[ticker], session)
        if close <= fetched <= observed_at and quote is not None:
            quotes[ticker] = quote
    usable = {ticker: bars[ticker].loc[:session] for ticker in quotes}
    if "SPY" not in usable or len(usable) < 3:
        raise ValueError("Awaiting complete same-session Yahoo prices for SPY and at least two stocks")
    result = experimental_screen(usable, members, session, fresh=True)
    account = advance_account(previous, quotes, session)
    record = {**result, "session": day, "observed_at": observed_at.isoformat(), "quotes": quotes,
              "universe": members,
              "provenance": {ticker: provenance[ticker] for ticker in quotes},
              "missing": sorted({member["ticker"] for member in members} - quotes.keys()),
              "paper": account, "fits": {}}
    sectors = {member["ticker"]: member["sector"] for member in members}
    queued = set()
    for candidate in result["observations"]:
        if candidate["decision"] != "BUY" or candidate["laggard"] in queued:
            continue
        ticker = candidate["laggard"]
        queued.add(ticker)
        account["pending"].append({"ticker": ticker, "sector": sectors[ticker], "signal_session": day,
                                   "entry_session": next_session.date().isoformat(), "pair": {
                                       key: candidate[key] for key in ("left", "right", "laggard", "hedge_ratio", "intercept")
                                   }})
        key = candidate["left"] + ":" + candidate["right"]
        record["fits"][key] = {"hedge": candidate["hedge_ratio"], "intercept": candidate["intercept"]}
    record["exits"] = _sell_assessments(account, usable, previous, record, session)
    # Recheck after computation so a slow scan cannot publish a prediction after entry opened.
    record["observed_at"] = clock().isoformat()
    if datetime.fromisoformat(record["observed_at"]) >= exchange.session_open(next_session):
        raise ValueError("The next open arrived before the experimental record could be sealed")
    return save_day(folder, record)
