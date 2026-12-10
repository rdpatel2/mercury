"""Prospective pair evidence from immutable records captured before the next open."""

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .pair_backtest import HOLD_SESSIONS
from .pair_exits import early_exit_plan
from .pair_portfolio import match_portfolios
from .pair_validation import RULE, block_interval, code_digest, write_once
from .pairs import _histories, _rolling_fit, screen_pairs
from .research import calendar, last_completed_session


def method_digest():
    digest = sha256(code_digest().encode())
    for name in ("pair_forward.py", "pair_exits.py", "pair_portfolio.py", "pair_power.py", "pair_live.py"):
        digest.update(Path(__file__).with_name(name).read_bytes())
    return digest.hexdigest()


def freeze_study(members, holdings_date, now, duration, min_dates, policy):
    exchange = calendar()
    first = exchange.next_session(last_completed_session(now))
    if exchange.session_open(first) <= now:
        first = exchange.next_session(first)
    last = exchange.session_offset(first, duration - 1)
    observation_end = exchange.session_offset(last, HOLD_SESSIONS + 1)
    return {
        "created_at": now.isoformat(), "start": first.date().isoformat(), "end": last.date().isoformat(),
        "observation_end": observation_end.date().isoformat(), "duration": duration, "min_dates": min_dates,
        "policy": policy, "rule": RULE, "method_digest": method_digest(),
        "members": members, "holdings_date": holdings_date,
    }


def session_for_capture(study, now):
    exchange = calendar()
    session = last_completed_session(now)
    if not pd.Timestamp(study["start"]) <= session <= pd.Timestamp(study["observation_end"]):
        raise ValueError("The latest completed session is outside the frozen capture window")
    if now >= exchange.session_open(exchange.next_session(session)):
        raise ValueError("Capture the session after its close and before the next scheduled open")
    return session


def _bar_for_capture(frame, session):
    fields = ["Open", "Close", "Adj Close", "Dividends", "Stock Splits"]
    if session not in frame.index or not set(fields).issubset(frame.columns):
        return None
    row = frame.loc[session, fields]
    if not np.isfinite(row).all() or (row[fields[:3]] <= 0).any() or (row[fields[3:]] < 0).any():
        return None
    if "Capital Gains" in frame:
        distribution = frame.at[session, "Capital Gains"]
        if not np.isfinite(distribution) or distribution < 0:
            return None
    else:
        distribution = 0.0
    return {"open": float(row["Open"]), "close": float(row["Close"]),
            "adjusted_close": float(row["Adj Close"]),
            "dividend": float(row["Dividends"] + distribution), "split": float(row["Stock Splits"])}


def capture_day(study, bars, provenance, now, prior_days):
    session = session_for_capture(study, now)
    exchange = calendar()
    close = exchange.session_close(session)
    quotes, reasons = {}, {}
    names = [member["ticker"] for member in study["members"]] + ["SPY"]
    for ticker in names:
        snapshot = provenance.get(ticker)
        quote = _bar_for_capture(bars[ticker], session) if ticker in bars else None
        if (not snapshot or snapshot["source"] != "Yahoo Finance via yfinance"
                or not close <= datetime.fromisoformat(snapshot["checked_at"]) <= now or quote is None):
            reasons[ticker] = "Missing complete same-session price or action data"
            continue
        quotes[ticker] = quote

    candidates, reversal_rank, fits = [], [], {}
    symbols = sorted(name for name in names if name != "SPY")
    current_pairs = set()
    lookback = study["rule"]["lookback"]
    if not reasons:
        _, closes, _ = _histories(bars, symbols, session)
        since = exchange.session_offset(session, -(HOLD_SESSIONS + 1)).date().isoformat()
        current_pairs.update((row["left"], row["right"]) for day, record in prior_days.items()
                             if day >= since for row in record["candidates"])
    if session <= pd.Timestamp(study["end"]) and not reasons:
        settings = {key: study["rule"][key] for key in ("lookback", "min_correlation", "min_z")}
        screen = screen_pairs(bars, study["members"], session, limit=None, include_history=False, **settings)
        if screen["excluded_tickers"]:
            reasons.update({ticker: "Insufficient signal lookback" for ticker in screen["excluded_tickers"]})
        else:
            candidates = [row for row in screen["pairs"] if row["new_signal"]]
            current_pairs.update((pair["left"], pair["right"]) for pair in candidates)
            if candidates:
                reversal = closes.iloc[-1] / closes.iloc[-HOLD_SESSIONS - 1] - 1
                reversal_rank = list(reversal.sort_values(kind="stable").index)
    for left, right in sorted(current_pairs):
        prices = np.log(closes[[left, right]].iloc[-lookback - 1:])
        beta, alpha, residual, _ = _rolling_fit(prices[left], prices[right], lookback)
        if all(np.isfinite(series.iloc[-1]) for series in (beta, alpha, residual)):
            fits[left + ":" + right] = {"hedge": float(beta.iloc[-1]), "intercept": float(alpha.iloc[-1]),
                                       "residual": float(residual.iloc[-1])}

    return {
        "session": session.date().isoformat(), "observed_at": now.isoformat(),
        "quotes": quotes, "ineligible": reasons, "candidates": candidates, "reversal_rank": reversal_rank,
        "fits": fits,
        "provenance": {ticker: provenance[ticker] for ticker in quotes},
    }


def load_days(folder):
    return {path.stem: json.loads(path.read_text()) for path in sorted((folder / "sessions").glob("*.json"))}


def save_day(folder, record):
    destination = folder / "sessions" / (record["session"] + ".json")
    try:
        write_once(destination, record)
    except FileExistsError:
        return json.loads(destination.read_text())
    return record


def trade_return(days, ticker, sessions, cost):
    """Use each original open, then account for subsequent splits and cash distributions."""
    prices = [days.get(day, {}).get("quotes", {}).get(ticker) for day in sessions]
    if any(quote is None for quote in prices):
        return None
    entry = prices[0]["open"]
    shares, cash = 1.0, 0.0
    for quote in prices[1:]:
        shares *= quote["split"] or 1.0
        cash += shares * quote["dividend"]
    return (shares * prices[-1]["open"] + cash) / entry - 1 - cost


def evaluate_prospective(study, days, now):
    exchange = calendar()
    sessions = exchange.sessions_in_range(study["start"], study["observation_end"])
    names = sessions.strftime("%Y-%m-%d").tolist()
    enrollment = [day for day in names if day <= study["end"]]
    matured = last_completed_session(now) >= sessions[-1]
    due = [day for day in names if exchange.session_open(exchange.next_session(pd.Timestamp(day))) <= now]
    missing_sessions = [day for day in due if day not in days]
    incomplete_sessions = [day for day, row in days.items() if row["ineligible"]]
    cost = study["rule"]["cost"]
    early_plans, exit_evidence = {}, {}
    for index, day in enumerate(enrollment):
        trade_days = names[index + 1:index + HOLD_SESSIONS + 2]
        for pair in days.get(day, {}).get("candidates", []):
            plan = early_exit_plan(days, pair, day, trade_days)
            if plan is not None:
                key = (day, pair["left"], pair["right"])
                early_plans[key] = plan[0]
                exit_evidence[key] = plan[1]
    funded, portfolio = match_portfolios(study, days, names, cost, early_plans=early_plans)
    _, stressed_portfolio = match_portfolios(study, days, names, 2 * cost, early_plans=early_plans)
    fixed_net = np.full(len(enrollment), np.nan)
    fixed_edge = fixed_net.copy()
    fixed_spy = fixed_net.copy()
    early_edge = fixed_net.copy()
    early_net = fixed_net.copy()
    recorded_exits = []
    counts = dict(signals=0, complete=0, matched=0, early_complete=0, early_triggered=0, early_trigger_dates=0)
    for index, day in enumerate(enrollment):
        record = days.get(day)
        if not record or not record["candidates"]:
            continue
        trade_days = names[index + 1:index + HOLD_SESSIONS + 2]
        nets, reversal_edges, spy_edges, early_diffs, early_nets = [], [], [], [], []
        spy = trade_return(days, "SPY", trade_days, cost)
        triggered_today = False
        for pair, alternative in funded.get(day, []):
            counts["signals"] += 1
            net = trade_return(days, pair["laggard"], trade_days, cost)
            reversal = trade_return(days, alternative, trade_days, cost)
            if net is None:
                continue
            nets.append(net)
            counts["complete"] += 1
            if reversal is not None and spy is not None:
                counts["matched"] += 1
                reversal_edges.append(net - reversal)
                spy_edges.append(net - spy)
            key = (day, pair["left"], pair["right"])
            if key in early_plans:
                close_index = early_plans[key]
                early = trade_return(days, pair["laggard"], trade_days[:close_index + 1], cost)
                triggered = close_index < HOLD_SESSIONS
                if early is not None:
                    counts["early_complete"] += 1
                    counts["early_triggered"] += int(triggered)
                    triggered_today |= triggered
                    early_diffs.append(early - net)
                    early_nets.append(early)
                    if triggered:
                        recorded_exits.append({
                            "signal_date": day, "left": pair["left"], "right": pair["right"],
                            "laggard": pair["laggard"], "execution_session": trade_days[close_index],
                            "scheduled_session": trade_days[-1], **exit_evidence[key],
                        })
        if nets:
            fixed_net[index] = np.mean(nets)
            if reversal_edges:
                fixed_edge[index] = np.mean(reversal_edges)
                fixed_spy[index] = np.mean(spy_edges)
        if early_nets:
            early_net[index] = np.mean(early_nets)
            early_edge[index] = np.mean(early_diffs)
        counts["early_trigger_dates"] += int(triggered_today)

    def stats(values):
        values = np.asarray(values)
        observed = values[np.isfinite(values)]
        return {"dates": len(observed), "mean": float(observed.mean()) if len(observed) else None,
                "interval_95": block_interval(values)}

    return {
        "matured": matured, "last_capture": max(days, default=None), "captured": len(days),
        "expected": len(names), "counts": counts, "missing_sessions": missing_sessions,
        "incomplete_sessions": incomplete_sessions,
        "fixed_net": stats(fixed_net), "fixed_edge": stats(fixed_edge), "fixed_spy": stats(fixed_spy),
        "early_net": stats(early_net), "early_edge": stats(early_edge),
        "event_clusters": len(set(np.flatnonzero(np.isfinite(fixed_edge)) // HOLD_SESSIONS)),
        "portfolio": portfolio, "stressed_portfolio": stressed_portfolio,
        "early_exits": recorded_exits,
    }


def promotion_status(study, result):
    entry, exit_ = [], []
    if study["method_digest"] != method_digest():
        entry.append("STUDY_METHOD_CHANGED")
    if not result["matured"] or result["captured"] != result["expected"]:
        entry.append("STUDY_INCOMPLETE")
    if result["missing_sessions"] or result["incomplete_sessions"]:
        entry.append("DATA_COVERAGE_FAILED")

    counts = result["counts"]
    if counts["matched"] != counts["signals"]:
        entry.append("EXECUTION_OR_BASELINE_MISSING")
    if result["fixed_edge"]["dates"] < study["min_dates"]:
        entry.append("INSUFFICIENT_MATCHED_SIGNAL_DATES")
    if counts["matched"] < study["policy"]["min_predictions"] or result["event_clusters"] < study["policy"]["min_clusters"]:
        entry.append("INSUFFICIENT_PREDICTIONS_OR_EVENT_CLUSTERS")
    if study["policy"]["power"]["power_at_planned_sessions"] < study["policy"]["power"]["target_power"]:
        entry.append("PLANNED_POWER_BELOW_TARGET")

    def positive(metric, lower):
        interval = result[metric]["interval_95"]
        return interval is not None and interval[0] > lower

    if not positive("fixed_net", study["policy"]["minimum_net_lower_bound"]):
        entry.append("NET_RETURN_NOT_ESTABLISHED")
    if not positive("fixed_edge", study["policy"]["minimum_edge_lower_bound"]):
        entry.append("REVERSAL_ADVANTAGE_NOT_ESTABLISHED")
    if not positive("fixed_spy", study["policy"]["minimum_spy_edge_lower_bound"]):
        entry.append("BENCHMARK_ADVANTAGE_NOT_ESTABLISHED")
    for label, portfolio in (("BASE", result["portfolio"]), ("DOUBLE_COST", result["stressed_portfolio"])):
        if (not portfolio["all_closed"] or portfolio["limit_breach_days"]
                or max(portfolio["pair_drawdown"], portfolio["reversal_drawdown"]) >
                study["policy"]["maximum_drawdown"]):
            entry.append(label + "_PORTFOLIO_RISK_FAILED")
        if not (portfolio["pair_total_return"] is not None and portfolio["pair_total_return"] > 0):
            entry.append(label + "_PORTFOLIO_RETURN_NOT_POSITIVE")

    if entry:
        exit_.append("ENTRY_RULE_NOT_VALIDATED")
    if counts["complete"] != counts["early_complete"]:
        exit_.append("EXIT_EVIDENCE_MISSING")
    if counts["early_trigger_dates"] < study["min_dates"]:
        exit_.append("INSUFFICIENT_EARLY_EXIT_DATES")
    if not positive("early_edge", study["policy"]["minimum_exit_edge_lower_bound"]):
        exit_.append("EARLY_EXIT_ADVANTAGE_NOT_ESTABLISHED")
    for portfolio in (result["portfolio"], result["stressed_portfolio"]):
        if portfolio["early_limit_breach_days"] or portfolio["early_drawdown"] > study["policy"]["maximum_drawdown"]:
            exit_.append("EARLY_EXIT_PORTFOLIO_RISK_FAILED")
            break
        if portfolio["early_total_return"] is None or portfolio["early_total_return"] <= 0:
            exit_.append("EARLY_EXIT_PORTFOLIO_RETURN_NOT_POSITIVE")
            break
    return {"buy_validated": not entry, "sell_validated": not exit_,
            "buy_reasons": entry, "sell_reasons": exit_}
