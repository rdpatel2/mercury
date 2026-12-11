import numpy as np
import pandas as pd

from quant_engine.pair_evidence import _replay_trade, _summarize_outcomes, add_pair_evidence
from quant_engine.pairs import screen_pairs
from quant_engine.research import calendar


def test_pair_evidence_counts_all_outcomes_and_matches_spy_where_available():
    directions = np.zeros(24)
    directions[[0, 2, 5, 9, 13, 17, 21]] = 1
    directions[18] = -1
    stock = np.full(len(directions), 100.0)
    stock[[4, 9, 13, 17]] = [110.0, 95.0, 100.2, 120.0]
    peer = np.full(len(directions), 100.0)
    peer[17] = np.nan  # Missing peer exit invalidates the case.
    spy = np.full(len(directions), 100.0)
    spy[[4, 9, 13]] = [104.0, np.nan, 102.0]

    evidence = _summarize_outcomes(directions, 1, stock, peer, spy, horizon=3)

    assert (evidence["count"], evidence["gains"], evidence["losses"], evidence["flat"]) == (4, 1, 2, 1)
    assert evidence["benchmark_count"] == 3
    assert np.isclose(evidence["mean_net_return"], (0.098 - 0.052 + 0 - 0.002) / 4)
    assert np.isclose(evidence["matched_mean_net_return"], (0.098 + 0 - 0.002) / 3)
    assert np.isclose(evidence["mean_spy_return"], (0.04 + 0.02 + 0) / 3)


def test_pair_evidence_keeps_missing_benchmark_and_no_cases_distinct():
    prices = np.full(4, 100.0)
    directions = np.array([-1, 0, 0, 0])
    evidence = _summarize_outcomes(directions, -1, prices, prices, None, horizon=1)
    assert evidence["losses"] == 1
    assert evidence["benchmark_count"] == 0
    assert evidence["matched_mean_net_return"] is None
    assert evidence["mean_spy_return"] is None

    empty = _summarize_outcomes(directions, 1, prices, prices, prices, horizon=1)
    assert empty["count"] == 0
    assert empty["mean_net_return"] is None


def test_pair_replay_uses_first_day_of_ongoing_gap_or_screen_date():
    sessions = calendar().sessions_in_range("2026-01-02", "2026-12-09")
    rng = np.random.default_rng(7)
    leader = 100 * np.exp(rng.normal(0, 0.02, len(sessions)).cumsum())
    prices = leader * np.exp(rng.normal(0, 0.002, len(sessions)))
    as_of = pd.Timestamp("2026-12-01")
    signal = pd.Timestamp("2026-11-27")
    prices[sessions.slice_indexer(signal, as_of)] *= 0.90
    bars = {
        ticker: pd.DataFrame({"Open": values, "Close": values, "Adj Close": values, "Volume": 1000},
                             index=sessions)
        for ticker, values in [("CVX", leader), ("XOM", prices), ("SPY", leader)]
    }
    members = [{"ticker": ticker, "sector": "Energy"} for ticker in ("CVX", "XOM")]
    screen = screen_pairs(bars, members, as_of)
    add_pair_evidence(bars, members, screen, sessions[-1])

    pair = screen["pairs"][0]
    assert not pair["new_signal"]
    assert pair["laggard"] == "XOM"
    assert pair["gap_start_date"] == "2026-11-27"
    assert pair["gap_trade"]["entry_date"] == "2026-11-30"
    assert pair["gap_trade"]["exit_date"] == "2026-12-07"
    hypothetical = pair["screen_date_trade"]
    assert hypothetical["status"] == "completed"
    assert hypothetical["entry_date"] == "2026-12-02"
    assert hypothetical["exit_date"] == "2026-12-09"
    assert np.isclose(hypothetical["net_return"], bars["XOM"].loc["2026-12-09", "Open"]
                      / bars["XOM"].loc["2026-12-02", "Open"] - 1.002)
    assert np.isclose(hypothetical["spy_return"], bars["SPY"].loc["2026-12-09", "Open"]
                      / bars["SPY"].loc["2026-12-02", "Open"] - 1)
    assert screen["pairs"][0]["history"] == screen_pairs(bars, members, as_of)["pairs"][0]["history"]


def test_pair_replay_reports_pending_and_missing_open_prices():
    sessions = pd.to_datetime(["2026-12-02", "2026-12-09"])
    stock = pd.DataFrame({"Open": [100, 105], "Close": [100, 105], "Adj Close": [100, 105],
                          "Volume": 1000}, index=sessions)
    signal = pd.Timestamp("2026-12-01")
    assert _replay_trade(stock, None, signal, 5, signal, .002)["status"] == "pending_entry"
    assert _replay_trade(stock, None, signal, 5, pd.Timestamp("2026-12-08"), .002)["status"] == "pending_exit"
    missing = _replay_trade(stock.iloc[:1], None, signal, 5, sessions[-1], .002)
    assert missing["status"] == "missing_exit"
    assert missing["net_return"] is None
    assert _replay_trade(stock.iloc[1:], None, signal, 5, sessions[-1], .002)["status"] == "missing_entry"
