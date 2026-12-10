import numpy as np

from quant_engine.pair_evidence import _summarize_outcomes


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
