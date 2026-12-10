import json

import numpy as np
import pandas as pd
import pytest

from quant_engine.experimental import FEATURES, LOOKBACK, evaluate_pair, pooled_forecast
from quant_engine.experimental_paper import advance_account
from quant_engine.research import calendar


def test_pooled_estimate_respects_as_of_and_excludes_same_pair():
    dates = calendar().sessions_in_range("2022-01-01", "2025-01-01")
    index = 550
    positions = np.r_[np.arange(20, 540, 20), index - 1, 50]
    query = np.zeros(len(FEATURES))
    peers = [("CCC", "DDD")] * (len(positions) - 1) + [("AAA", "BBB")]
    returns = np.r_[np.full(len(positions) - 2, .012), 100, 200]
    pool = {"Energy": (positions, np.ones(len(positions)), peers, np.zeros((len(positions), len(query))), returns)}
    forecast = pooled_forecast(pool, "Energy", "AAA", "BBB", query, index, dates, 1)
    assert forecast["expected_net"] == pytest.approx(.012)
    assert forecast["count"] == len(positions) - 2
    assert all(row["exit"] <= dates[index].date().isoformat() for row in forecast["analogs"])


def test_experimental_buy_needs_prediction_gates_but_not_promotion():
    dates = calendar().sessions_in_range("2021-01-01", "2025-12-31")
    rng = np.random.default_rng(11)
    shared = 4 + rng.normal(0, .018, len(dates)).cumsum()
    first = shared + rng.normal(0, .004, len(dates))
    first[-1] -= .045
    close = pd.DataFrame({"AAA": first, "BBB": shared}, index=dates)
    opens = {symbol: np.exp(close[symbol]).to_numpy() for symbol in close}
    vol, trend = pd.Series(.015, index=dates), pd.Series(1., index=dates)
    sectors = {"AAA": "Energy", "BBB": "Energy"}
    reference = evaluate_pair(close, opens, dates, trend, vol, "AAA", "BBB", fresh=True)
    assert reference["decision"] == "ABSTAIN"
    positions = np.arange(LOOKBACK + 20, LOOKBACK + 20 + 26 * 20, 20)
    values = np.array([reference["observed_features"][key] for key in FEATURES])
    pool = {"Energy": (positions, np.ones(len(positions)), [("CCC", "DDD")] * len(positions),
                       np.tile(values, (len(positions), 1)), np.full(len(positions), .013))}
    decision = evaluate_pair(close, opens, dates, trend, vol, "AAA", "BBB", fresh=True, pool=pool, sectors=sectors)
    assert decision["prediction"] == "UP"
    assert decision["decision"] == "BUY" and decision["tier"] == "experimental"
    assert all(item["passed"] for item in decision["gates"])
    forecast = decision["forecast"]
    assert forecast["expected_net"] == pytest.approx(
        forecast["baseline_net"] + sum(item["net_return_contribution"] for item in forecast["features"]))
    replay = evaluate_pair(close, opens, dates, trend, vol, "AAA", "BBB", fresh=False, pool=pool, sectors=sectors)
    assert replay["decision"] == "ABSTAIN"
    assert [row["name"] for row in replay["gates"] if not row["passed"]] == ["fresh_close"]
    json.dumps(decision, allow_nan=False)


def test_paper_orders_use_logged_next_open_and_reject_missed_fills():
    old = "2024-07-03"
    account = {"cash": 100000, "positions": {}, "pending": [
        {"ticker": "AAA", "sector": "Energy", "signal_session": old, "entry_session": "2024-07-05",
         "pair": {"left": "AAA", "right": "BBB"}}]}
    previous = {old: {"paper": account}}
    quote = {"AAA": {"open": 100, "close": 102, "split": 0, "dividend": 0}}
    entered = advance_account(previous, quote, pd.Timestamp("2024-07-05"))
    assert entered["positions"]["AAA"]["quantity"] == pytest.approx(50)
    assert entered["equity"] == pytest.approx(100095)
    missed = advance_account(previous, quote, pd.Timestamp("2024-07-08"))
    assert not missed["positions"] and len(missed["rejected"]) == 1


def test_experimental_exit_can_sell_a_paper_holding_without_promotion(monkeypatch):
    from quant_engine import experimental_paper

    dates = calendar().sessions_in_range("2020-01-02", "2024-01-31")
    day = dates[-1]
    sides = np.tile(np.r_[np.full(9, -0.05), np.full(3, 0.05)], len(dates) // 12 + 1)[:len(dates)]
    closes = pd.DataFrame({"AAA": np.exp(4 + sides), "BBB": np.exp(4)}, index=dates)
    opens = {"AAA": np.exp(5 - np.arange(len(dates)) * .002)}
    ones, zeros = pd.Series(1.0, index=dates), pd.Series(0.0, index=dates)
    monkeypatch.setattr(experimental_paper, "_histories", lambda *args: (dates, closes, opens))
    monkeypatch.setattr(experimental_paper, "_relation", lambda *args: (ones, zeros, ones, ones, zeros, zeros))
    prior = dates[-2].date().isoformat()
    monkeypatch.setattr(experimental_paper, "gap_witness", lambda *args: {
        "dynamic_gap": -0.1 if args[-1] == prior else 0.1, "cause": "price_convergence",
    })
    account = {"positions": {"AAA": {"pair": {"left": "AAA", "right": "BBB", "laggard": "AAA"},
                                    "signal_session": dates[-3].date().isoformat(),
                                    "scheduled": calendar().session_offset(day, 4).date().isoformat()}}}
    record = {"quotes": {"AAA": {}, "BBB": {}}, "fits": {}}
    [result] = experimental_paper._sell_assessments(account, {"AAA": None, "BBB": None}, {}, record, day)
    assert result["decision"] == "SELL" and result["tier"] == "experimental"
    assert account["positions"]["AAA"]["sell_next"]
    assert result["forecast"]["interval_95"][0] > 0
