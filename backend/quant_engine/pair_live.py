"""Decision view over frozen, validated records and manually confirmed positions."""

from .pair_backtest import HOLD_SESSIONS
from .pair_exits import gap_witness
from .pair_portfolio import RISK_LIMITS
from .research import calendar, last_completed_session


def current_decisions(study, review, days, positions, cash, now):
    exchange = calendar()
    session = last_completed_session(now)
    as_of = session.date().isoformat()
    next_session = exchange.next_session(session)
    date = next_session.date().isoformat()
    result = {"as_of": as_of, "validated": bool(review and review["buy_validated"]),
              "sell_validated": bool(review and review["sell_validated"]),
              "buy_signals": [], "sell_signals": [], "scheduled_exits": [],
              "status": "validation_pending"}
    if not result["validated"]:
        return result
    if as_of not in days or now >= exchange.session_open(next_session):
        return {**result, "status": "fresh_capture_required"}
    current = days[as_of]
    if current["ineligible"]:
        return {**result, "status": "incomplete_market_data"}
    quotes = current["quotes"]
    sectors = {member["ticker"]: member["sector"] for member in study["members"]}
    exposure = {}
    for symbol, position in positions.items():
        quantity = position["quantity"]
        for day in exchange.sessions_in_range(position["entry_session"], as_of).strftime("%Y-%m-%d")[1:]:
            if symbol not in days.get(day, {}).get("quotes", {}):
                return {**result, "status": "position_history_incomplete"}
            quantity *= days[day]["quotes"][symbol]["split"] or 1
        exposure[symbol] = quantity * quotes[symbol]["close"]
    nav = cash + sum(exposure.values())
    limits = RISK_LIMITS
    eligible = len(positions) < limits["maximum_positions"] and nav > 0
    eligible &= all(amount <= nav * limits["maximum_position_fraction"] for amount in exposure.values())
    size = nav * limits["entry_fraction"]
    eligible &= size * (1 + study["rule"]["cost"] / 2) <= cash
    if eligible:
        for pair in current["candidates"]:
            ticker = pair["laggard"]
            sector_exposure = sum(amount for symbol, amount in exposure.items() if sectors[symbol] == sectors[ticker])
            if len(exposure) >= limits["maximum_positions"] or size * (1 + study["rule"]["cost"] / 2) > cash:
                break
            if ticker in exposure or sector_exposure + size > nav * limits["maximum_sector_fraction"]:
                continue
            result["buy_signals"].append({
                "ticker": ticker, "signal_date": as_of, "entry_session": date,
                "maximum_notional": size, "pair": pair,
            })
            exposure[ticker] = size
            cash -= size * (1 + study["rule"]["cost"] / 2)
    for ticker, position in positions.items():
        scheduled = exchange.session_offset(position["entry_session"], HOLD_SESSIONS).date().isoformat()
        if date >= scheduled:
            result["scheduled_exits"].append({"ticker": ticker, "scheduled_session": scheduled})
            continue
        if not result["sell_validated"] or as_of < position["entry_session"]:
            continue
        signal_day, pair = position["signal_date"], position["pair"]
        previous = gap_witness(days, pair, signal_day, signal_day)
        held_sessions = exchange.sessions_in_range(position["entry_session"], as_of)
        for evaluated in held_sessions.strftime("%Y-%m-%d"):
            witness = gap_witness(days, pair, signal_day, evaluated)
            if not previous or not witness:
                break
            if previous["dynamic_gap"] < 0 <= witness["dynamic_gap"]:
                result["sell_signals"].append({
                    "ticker": ticker, "execution_session": date, "scheduled_session": scheduled, **witness,
                })
                break
            previous = witness
    return {**result, "status": "validated"}
