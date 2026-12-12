"""Freeze and review a prospective universe payoff study."""
from contextlib import contextmanager
from datetime import datetime
import fcntl
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .pair_validation import block_interval, write_once
from .research import calendar, last_completed_session
from .universe_payoff import fit_payoff, rank_payoff
from .universe_replay import replay_universe


STUDY_SESSIONS = 60
POLICY = {"minimum_matched_signal_dates": 25, "maximum_drawdown": .15,
          "minimum_daily_edge": 0., "maximum_cost_multiple": 2}
FILES = ("universe_study.py", "universe_payoff.py", "universe_replay.py", "universe_ledger.py",
         "universe_catalysts.py", "universe_divergence.py", "pair_portfolio.py", "pair_forward.py",
         "pair_validation.py", "research.py", "convergence.py")


def _digest():
    digest = sha256()
    for name in FILES:
        digest.update(Path(__file__).with_name(name).read_bytes())
    return digest.hexdigest()


def _read(path):
    return json.loads(path.read_text()) if path.is_file() else None


@contextmanager
def _guard(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "study.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _latest(folder):
    paths = sorted(folder.glob("*/plan.json"))
    if not paths:
        return None, None
    plan = _read(paths[-1])
    return plan, _read(paths[-1].with_name("review.json"))


def _verified(days, session, now):
    day = session.date().isoformat()
    if day not in days:
        return False
    try:
        observed = datetime.fromisoformat(days[day]["observed_at"])
        exchange = calendar()
        return exchange.session_close(session) <= observed < exchange.session_open(exchange.next_session(session)) and observed <= now
    except (KeyError, ValueError, TypeError):
        return False


def _prospective_records(days, now):
    return {day: record for day, record in days.items() if _verified(days, pd.Timestamp(day), now)}


def study_status(folder, days, now):
    plan, review = _latest(folder)
    if plan is None:
        return {"plan": None, "review": None, "captured": 0, "required": 0, "missing": [], "ready": False}
    exchange = calendar()
    sessions = exchange.sessions_in_range(plan["start"], plan["observation_end"])
    verified = [_verified(days, session, now) for session in sessions]
    missing = [s.date().isoformat() for s, present in zip(sessions, verified)
               if not present and now >= exchange.session_open(exchange.next_session(s))]
    visible = {k: v for k, v in plan.items() if k not in ("fit", "manifest")}
    visible["evidence"] = plan["fit"]["evidence"]
    return {"plan": visible, "review": review, "captured": sum(verified), "required": len(sessions),
            "missing": missing, "ready": all(verified)}


def freeze_study(folder, manifest, days, now):
    with _guard(folder):
        plan, review = _latest(folder)
        if plan and not review:
            if not study_status(folder, days, now)["missing"]:
                return study_status(folder, days, now)
            raise ValueError("Review the incomplete study before starting another window.")
        available = _prospective_records(days, now)
        cutoff = max(available, default=None)
        if manifest is None or cutoff is None:
            raise ValueError("Capture real sessions before freezing a study.")
        fit = fit_payoff(manifest, available, cutoff)
        if fit["models"] is None:
            raise ValueError("More matured, catalyst-covered observations are needed before a study can be frozen.")
        exchange = calendar()
        start = exchange.next_session(last_completed_session(now))
        if now >= exchange.session_open(start):
            start = exchange.next_session(start)
        if plan and start <= pd.Timestamp(plan["observation_end"]):
            raise ValueError("The next study must start after the previous observation window.")
        end = exchange.session_offset(start, STUDY_SESSIONS - 1)
        tail = exchange.session_offset(end, manifest["rule"]["holding_sessions"] + 1)
        plan = {"start": start.date().isoformat(), "end": end.date().isoformat(),
                "observation_end": tail.date().isoformat(), "training_cutoff": cutoff,
                "frozen_at": now.isoformat(), "method_digest": _digest(), "policy": POLICY,
                "manifest": manifest, "fit": fit}
        write_once(folder / plan["start"] / "plan.json", plan)
        return study_status(folder, days, now)


def _run(plan, days, cost):
    manifest, fit = plan["manifest"], plan["fit"]
    first, last, tail = (plan[key] for key in ("start", "end", "observation_end"))
    signals = {day: record for day, record in days.items() if first <= day <= last}
    reports = {"divergence": replay_universe(manifest, days, first, tail, cost, last_signal=last)}
    for method in ("price_only", "catalyst"):
        rankings = {day: [row for row in rank_payoff(fit, manifest, record, manifest["rule"]["round_trip_cost"], method)
                          if row["decision"] == "candidate"] for day, record in signals.items()}
        reports[method] = replay_universe(manifest, days, first, tail, cost, rankings=rankings, last_signal=last)
    challenger = reports["catalyst"]
    curve = challenger["curve"]
    def daily(name):
        equity = [manifest["rule"]["risk_limits"]["initial_capital"], *(row[name] for row in curve)]
        return np.asarray(equity[1:]) / np.asarray(equity[:-1]) - 1

    excess = daily("divergence") - daily("reversal")
    summary = {method: {"total_return": report["divergence"]["total_return"],
                       "reversal_return": report["reversal"]["total_return"],
                       "drawdown": report["divergence"]["drawdown"],
                       "closed": report["closed"], "open": report["open"], "stopped": report["stopped"]}
               for method, report in reports.items()}
    return {"cost": cost, "methods": summary, "paired_daily_edge": float(excess.mean()) if len(excess) else None,
            "interval_95": block_interval(excess),
            "matched_signal_dates": len({row["signal"] for row in challenger["trades"] if row["status"] == "closed"}),
            "sector_benchmark_coverage": challenger["benchmark_coverage"],
            "mean_sector_excess": challenger["mean_sector_excess"],
            "limit_breach_days": challenger["divergence"]["limit_breach_days"] + challenger["reversal"]["limit_breach_days"],
            "reversal_drawdown": challenger["reversal"]["drawdown"]}


def review_study(folder, manifest, days, now):
    with _guard(folder):
        plan, prior = _latest(folder)
        if prior:
            return prior
        if plan is None:
            raise ValueError("Freeze a study first.")
        progress = study_status(folder, days, now)
        if progress["missing"]:
            result = {"status": "incomplete", "reasons": ["Missed or invalid capture dates"], "missing": progress["missing"]}
        elif not progress["ready"]:
            raise ValueError("The study is still collecting its frozen observation window.")
        else:
            if _digest() != plan["method_digest"] or manifest != plan["manifest"]:
                raise ValueError("The ledger or study implementation differs from the frozen plan.")
            cost = manifest["rule"]["round_trip_cost"]
            base = _run(plan, days, cost)
            stress = _run(plan, days, cost * plan["policy"]["maximum_cost_multiple"])
            reasons = []
            policy = plan["policy"]
            for label, run in (("Base costs", base), ("Stressed costs", stress)):
                candidate = run["methods"]["catalyst"]
                if (any(method["stopped"] or method["open"] for method in run["methods"].values())
                        or run["matched_signal_dates"] < policy["minimum_matched_signal_dates"]
                        or run["sector_benchmark_coverage"] != candidate["closed"]):
                    reasons.append(f"{label}: insufficient complete matched trades or benchmark coverage")
                if run["interval_95"] is None or run["interval_95"][0] <= policy["minimum_daily_edge"]:
                    reasons.append(f"{label}: daily advantage over simple reversal was not established")
                rivals = [run["methods"][method]["total_return"] for method in ("price_only", "divergence")]
                if candidate["total_return"] is None or any(r is None or candidate["total_return"] <= r for r in [0., *rivals]):
                    reasons.append(f"{label}: catalyst portfolio did not beat both challengers")
                if (candidate["drawdown"] is None or candidate["drawdown"] > policy["maximum_drawdown"]
                        or run["reversal_drawdown"] is None or run["reversal_drawdown"] > policy["maximum_drawdown"]
                        or run["limit_breach_days"]):
                    reasons.append(f"{label}: portfolio risk limits were not met")
                if run["mean_sector_excess"] is None or run["mean_sector_excess"] <= 0:
                    reasons.append(f"{label}: sector ETF advantage was not established")
            result = {"status": "not_validated" if reasons else "passed_paper_review", "reasons": reasons,
                      "base": base, "stress": stress}
        result.update(start=plan["start"], end=plan["end"], reviewed_at=now.isoformat())
        write_once(folder / plan["start"] / "review.json", result)
        return result
