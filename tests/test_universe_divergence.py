from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd

import api
from quant_engine.universe_divergence import (
    CALIBRATION, HOLD, MAX_MARKET_DISTANCE, MAX_SCORE_GAP, FactorFit, _fit, _matches, _residuals, explore_universe,
    synthetic_universe,
)


def test_expected_move_is_independent_of_the_targets_current_return():
    rng = np.random.default_rng(10)
    historical = rng.normal(size=(120, 3)) @ rng.normal(size=(3, 16))
    historical += rng.normal(scale=.1, size=historical.shape)
    fit = _fit(historical, 12)
    today = historical[-1].copy()
    residual = _residuals(fit, today, 12)[0]
    today[0] += 10
    assert np.isclose(_residuals(fit, today, 12)[0] - residual, 10)
    assert np.isnan(_residuals(fit, np.full(16, np.nan), 12)).all()


def test_rolling_scores_and_analogs_use_only_the_selected_date_and_earlier():
    bars, members = synthetic_universe()
    cutoff = bars["DEMO01"].index[-12]
    report = explore_universe(bars, members, cutoff, "DEMO01")
    assert report == explore_universe({ticker: frame.loc[:cutoff] for ticker, frame in bars.items()},
                                       members, cutoff, "DEMO01")
    assert report["fit_observations"] == len(members) * CALIBRATION
    assert report["model_error"] < report["peer_error"]


def test_demo_api_has_both_directions_and_same_stock_mature_matches():
    with patch.object(api, "get_pilot_universe", side_effect=AssertionError("Demo should be offline")):
        response = TestClient(api.app).get("/v1/universe/divergence", params={"ticker": "DEMO01"})
    assert response.status_code == 200
    result = response.json()
    points = {point["ticker"]: point for point in result["points"]}
    assert points["DEMO01"]["score"] < -result["flag_threshold"]
    assert points["DEMO02"]["score"] > result["flag_threshold"]
    assert result["selected_ticker"] == "DEMO01"
    for name, rows in result["matches"].items():
        assert rows
        dates = [row["date"] for row in rows]
        assert dates == sorted(dates, reverse=True)
        for row in rows:
            assert row["date"] < row["entry_date"] < row["exit_date"] <= result["as_of"]
            assert row["score"] < 0 and row["score_gap"] <= MAX_SCORE_GAP
            if name == "market_matched":
                assert row["market_distance"] <= MAX_MARKET_DISTANCE
            assert row["gap_closed"] is not None
    assert result["holding_sessions"] == HOLD


def test_missing_pilot_coverage_is_reported():
    client = TestClient(api.app)
    response = client.get("/v1/universe/divergence", params={"as_of": "2022-01-31"})
    assert response.status_code == 422
    assert "more history" in response.json()["detail"]


def test_market_matching_allows_small_opposite_moves_and_zero_followup_preserves_gap():
    dates = pd.date_range("2024-01-01", periods=80)
    returns = np.zeros((len(dates), 12))
    errors = returns.copy()
    scores = np.full_like(returns, np.nan)
    scores[[45, 55, 79], 0] = -2.5
    errors[[45, 55, 79], 0] = -0.01
    market = np.zeros((len(dates), 4))
    market[[45, 55, 79], 0] = [-0.0001, 0.1, 0.0001]
    rng = np.random.default_rng(42)
    loadings, _ = np.linalg.qr(rng.normal(size=(12, 3)))
    fit = FactorFit(np.arange(12), np.zeros(12), np.ones(12), loadings, 1)
    matches = _matches(scores, market, 79, 0, np.full_like(returns, 100), dates,
                       errors, [fit] * len(dates), returns, 12)
    assert len(matches["divergence_only"]) == 2
    assert len(matches["market_matched"]) == 1
    match = matches["market_matched"][0]
    assert match["universe_return"] < 0 < market[-1, 0]
    assert match["gap_closed"] == 0


def test_sparse_peer_correction_finds_planted_link_without_target_leakage():
    from quant_engine.universe_divergence import _model_errors

    rng = np.random.default_rng(31)
    data = rng.normal(size=(350, 3)) @ rng.normal(size=(3, 40))
    noise = rng.normal(scale=.35, size=data.shape)
    noise[:, 1] = noise[:, 0] * .95 + .05 * rng.normal(size=len(data))
    data += noise
    fit = _fit(data[:120], 12)
    assert 1 in fit.peers[0, fit.weights[0] != 0]
    errors = np.array([np.array(_model_errors(fit, day, 12))[:, 0] for day in data[120:]])
    assert abs(errors[:, 1]).mean() < abs(errors[:, 0]).mean()
    day = data[-1].copy()
    day[3] = np.nan
    original = _residuals(fit, day, 12)[0]
    day[0] += 5
    assert np.isclose(_residuals(fit, day, 12)[0] - original, 5)
    day[1] = np.nan
    factor, sparse = _model_errors(fit, day, 12)
    assert sparse[0] == factor[0]
