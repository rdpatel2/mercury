from datetime import datetime, timezone
import json

import numpy as np
import pandas as pd
import pytest

from quant_engine.pair_exits import early_exit_plan
from quant_engine.pair_forward import (
    freeze_study, method_digest, promotion_status, save_day, session_for_capture, trade_return,
)
from quant_engine.pair_live import current_decisions
from quant_engine.pair_portfolio import RISK_LIMITS, drawdown_diagnostics, match_portfolios
from quant_engine.pair_power import power_plan
from quant_engine.research import calendar


def quote(price, *, split=0, dividend=0):
    return {"open": price, "close": price, "adjusted_close": price, "split": split, "dividend": dividend}


def timestamp(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def test_freeze_and_capture_cannot_use_sessions_after_the_next_open(tmp_path):
    frozen = timestamp("2024-07-02T22:00:00+00:00")
    study = freeze_study([], "2024-07-02", frozen, 252, 60, {})
    assert study["start"] == "2024-07-03"
    assert len(calendar().sessions_in_range(study["start"], study["end"])) == 252
    assert session_for_capture(study, timestamp("2024-07-03T18:00:00+00:00")).date().isoformat() == "2024-07-03"
    with pytest.raises(ValueError, match="before the next"):
        session_for_capture(study, timestamp("2024-07-05T14:00:00+00:00"))

    first = {"session": "2024-07-03", "observed_at": frozen.isoformat(), "candidates": []}
    save_day(tmp_path, first)
    assert save_day(tmp_path, {**first, "observed_at": "changed"}) == first
    assert json.loads((tmp_path / "sessions" / "2024-07-03.json").read_text()) == first


def test_early_exit_waits_for_next_open_and_identifies_equilibrium_revision():
    pair = {"left": "AAA", "right": "BBB", "laggard": "AAA", "hedge_ratio": 1.0, "intercept": 0.0}
    dates = pd.bdate_range("2024-04-01", periods=7).strftime("%Y-%m-%d").tolist()
    days = {}
    for index, day in enumerate(dates):
        alpha = -0.2 if index >= 2 else 0.0
        days[day] = {"quotes": {"AAA": quote(90), "BBB": quote(100)},
                     "fits": {"AAA:BBB": {"hedge": 1, "intercept": alpha}}}
    index, witness = early_exit_plan(days, pair, dates[0], dates[1:])
    assert dates[1:][index] == dates[3]
    assert witness["session"] == dates[2]
    assert witness["fixed_gap"] < 0 < witness["dynamic_gap"]
    assert witness["cause"] == "equilibrium_revision"
    assert witness["signal_equilibrium"] == pytest.approx(100)


def test_open_to_open_accounting_includes_splits_and_dividends():
    days = {"one": {"quotes": {"AAA": quote(100, dividend=10)}},
            "two": {"quotes": {"AAA": quote(50, split=2, dividend=1)}},
            "three": {"quotes": {"AAA": quote(53)}}}
    assert trade_return(days, "AAA", ["one", "two", "three"], .002) == pytest.approx(.078)
    assert trade_return(days, "AAA", ["one", "absent", "three"], .002) is None


def test_matched_allocations_and_drawdown_keep_unrealized_losses():
    members = [{"ticker": symbol, "sector": "Energy"} for symbol in ("AAA", "BBB")]
    sample = {"members": members, "policy": {"risk_limits": RISK_LIMITS}}
    dates = pd.bdate_range("2024-01-17", periods=7).strftime("%Y-%m-%d").tolist()
    days = {}
    for index, day in enumerate(dates):
        prices = {"AAA": quote(40 if index == 2 else 100), "BBB": quote(100), "SPY": quote(100)}
        days[day] = {"quotes": prices, "candidates": [{"left": "AAA", "right": "BBB", "laggard": "AAA"}]
                     if not index else [], "reversal_rank": ["BBB"]}
    funded, outcomes = match_portfolios(sample, days, dates, .002)
    assert len(funded[dates[0]]) == 1
    assert outcomes["pair_total_return"] == pytest.approx(-.0001)
    assert outcomes["pair_drawdown"] > .03
    assert outcomes["all_closed"]
    assert drawdown_diagnostics([90, 92, 100], 100)["recovery_sessions_after_max_trough"] == 2


def test_promotion_requires_full_coverage_power_and_independent_exit_edge():
    study = {"method_digest": method_digest(), "min_dates": 60, "policy": {
        "min_predictions": 200, "min_clusters": 50, "power": {"power_at_planned_sessions": .85, "target_power": .8},
        "minimum_net_lower_bound": 0, "minimum_edge_lower_bound": 0, "minimum_spy_edge_lower_bound": 0,
        "minimum_exit_edge_lower_bound": 0, "maximum_drawdown": .15,
    }}
    good = {"dates": 60, "interval_95": [.001, .02]}
    portfolio = {"all_closed": True, "limit_breach_days": 0, "pair_drawdown": .04, "reversal_drawdown": .05,
                 "pair_total_return": .03, "early_drawdown": .02, "early_limit_breach_days": 0,
                 "early_total_return": .04}
    result = {
        "matured": True, "captured": 258, "expected": 258, "missing_sessions": [], "incomplete_sessions": [],
        "counts": {"matched": 200, "signals": 200, "complete": 200, "early_complete": 200,
                   "early_trigger_dates": 60}, "fixed_net": good, "fixed_edge": good,
        "fixed_spy": good, "early_edge": {**good, "interval_95": [-.01, .02]},
        "event_clusters": 50, "portfolio": portfolio, "stressed_portfolio": portfolio,
    }
    result_status = promotion_status(study, result)
    assert result_status["buy_validated"] and not result_status["sell_validated"]
    assert promotion_status(study, {**result, "early_edge": good})["sell_validated"]
    assert not promotion_status(study, {**result, "missing_sessions": ["one"]})["buy_validated"]
    assert not promotion_status(study, {**result, "portfolio": {**portfolio, "pair_drawdown": .1501}})["buy_validated"]


def test_power_plan_resampling_is_reproducible_and_flags_noisy_design():
    values = np.random.default_rng(8).normal(0, .12, 250)
    trials = np.ones(len(values), dtype=int)
    plan = power_plan(values, trials)
    assert plan == power_plan(values, trials)
    assert plan["planned_sessions"] == 252
    assert plan["power_at_planned_sessions"] < plan["target_power"]


def test_buy_emits_only_with_positive_review_and_current_capture():
    sample = {"members": [{"ticker": "AAA", "sector": "Energy"}], "rule": {"cost": .002}}
    candidate = {"laggard": "AAA"}
    now = timestamp("2024-07-03T20:00:00+00:00")
    days = {"2024-07-03": {"ineligible": {}, "quotes": {"AAA": quote(100)}, "candidates": [candidate]}}
    review = {"buy_validated": True, "sell_validated": False}
    assert current_decisions(sample, None, days, {}, 100_000, now)["buy_signals"] == []
    decision = current_decisions(sample, review, days, {}, 100_000, now)
    assert decision["buy_signals"][0]["entry_session"] == "2024-07-05"
    assert not current_decisions(sample, review, days, {}, 100_000,
                                 timestamp("2024-07-05T14:00:00+00:00"))["buy_signals"]


def test_forward_review_uses_prospective_closes_for_paired_outcomes():
    from quant_engine.pair_forward import evaluate_prospective

    start = "2024-07-01"
    pair = {"left": "AAA", "right": "BBB", "laggard": "AAA", "hedge_ratio": 1.0, "intercept": 0.0}
    members = [{"ticker": symbol, "sector": "Energy"} for symbol in ("AAA", "BBB")]
    dates = calendar().sessions_in_range(start, "2024-07-10").strftime("%Y-%m-%d").tolist()
    assert len(dates) == 7
    records = {}
    for index, day in enumerate(dates):
        lhs = [90, 90, 101, 104, 104, 104, 102][index]
        records[day] = {"quotes": {"AAA": quote(lhs), "BBB": quote(100), "SPY": quote(100)},
                        "candidates": [pair] if not index else [], "reversal_rank": ["BBB"],
                        "fits": {"AAA:BBB": {"hedge": 1, "intercept": 0}}, "ineligible": {}}
    study = {"start": start, "end": start, "observation_end": dates[-1],
             "members": members, "rule": {"cost": .002}, "policy": {"risk_limits": RISK_LIMITS}}
    report = evaluate_prospective(study, records, timestamp("2024-07-10T22:00:00+00:00"))
    assert report["counts"]["matched"] == 1
    assert report["counts"]["early_triggered"] == 1
    assert report["fixed_edge"]["mean"] == pytest.approx(102 / 90 - 1)
    assert report["early_edge"]["mean"] == pytest.approx((104 - 102) / 90)
    assert report["early_exits"][0]["cause"] == "price_convergence"
    assert report["portfolio"]["early_total_return"] > report["portfolio"]["pair_total_return"]
