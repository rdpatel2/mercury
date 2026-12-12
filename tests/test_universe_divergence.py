from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd

import api
from quant_engine.convergence import (
    HOLD, MAX_MARKET_DISTANCE, MAX_SCORE_GAP, Context, neighbors, outcomes, stock_context,
)
from quant_engine.universe_divergence import (
    CALIBRATION, _fit, _residuals, explore_universe,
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
    history = report["map_history"]
    assert len(history["dates"]) == 21 and history["dates"][0] == report["as_of"]
    assert history["dates"] == sorted(history["dates"], reverse=True)
    for point in report["points"]:
        symbol = point["ticker"]
        np.testing.assert_allclose(history["stocks"][symbol][0],
                                   [point["factor_1"], point["factor_2"], point["score"], bars[symbol].at[cutoff, "Adj Close"]])
    prior_session = pd.Timestamp(history["dates"][5])
    prior = explore_universe(bars, members, prior_session, "DEMO01")
    prior_point = next(p for p in prior["points"] if p["ticker"] == "DEMO01")
    np.testing.assert_allclose(history["stocks"]["DEMO01"][5][2:],
                               [prior_point["score"], bars["DEMO01"].at[prior_session, "Adj Close"]])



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
            assert isinstance(row["half_closed"], bool)
            assert np.isclose(row["net_trade"], row["stock_return"] - result["validation"]["round_trip_cost"])
    assert result["holding_sessions"] == HOLD


def test_missing_pilot_coverage_is_reported():
    client = TestClient(api.app)
    response = client.get("/v1/universe/divergence", params={"as_of": "2022-01-31"})
    assert response.status_code == 422
    assert "more history" in response.json()["detail"]


def test_market_matching_allows_small_opposite_moves_and_zero_followup_preserves_gap():
    dates = pd.date_range("2024-01-01", periods=80)
    returns = np.zeros((len(dates), 12))
    scores = np.full_like(returns, np.nan)
    scores[[45, 55, 79], 0] = -2.5
    market = np.zeros((len(dates), 8))
    market[[45, 55, 79], 0] = [-0.0001, 0.1, 0.0001]
    context = Context(market[:, :4], market, np.full_like(market, .001), 5)
    cases = neighbors(79, 0, scores, context, np.ones_like(returns, dtype=bool))
    assert len(cases.select("divergence_only", (1, 1, 1))) == 2
    matched = cases.dates[cases.select("market_matched", (1, 1, 1))]
    assert list(matched) == [45]
    hit, closed = outcomes(np.array([-.01]), np.zeros((HOLD + 1, 1)))
    assert hit[0] == 0 and closed[0] == 0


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


def test_half_gap_counts_temporary_recovery_by_fifth_close_only():
    future = np.zeros((HOLD + 1, 4))
    future[1, 0], future[2, 0] = -.6, .6
    future[HOLD - 1, 1] = .5
    future[HOLD, 2] = -.8
    future[3, 3] = np.nan
    hit, final = outcomes(np.array([1., -1., 1., 1.]), future)
    np.testing.assert_equal(hit, [1, 1, 0, np.nan])
    np.testing.assert_allclose(final, [0, .5, .8, np.nan])


def test_sector_rotation_distinguishes_identical_market_averages_without_own_return():
    returns = np.zeros((100, 5))
    returns[[50, 90], 1:] = [.02, .02, -.02, -.02]
    returns[65, 1:] = [-.02, -.02, .02, .02]
    sectors = np.array(["A", "A", "A", "B", "B"])
    scores = np.full_like(returns, -2.5)
    volume = np.ones_like(scores)
    context = stock_context(returns, sectors, 0, scores, volume, 4)
    returns[:, 0] = 1.
    changed = stock_context(returns, sectors, 0, scores, volume, 4)
    np.testing.assert_equal(changed.values, context.values)
    realized = np.zeros_like(scores, dtype=bool)
    realized[[50, 65, 88], 0] = True
    cases = neighbors(90, 0, scores, context, realized)
    assert list(cases.dates) == [50, 65]  # The more recent outcome is still open.
    np.testing.assert_allclose(cases.broad, 0., atol=1e-10)
    assert cases.sector[0] == 0 < cases.sector[1]
    assert list(cases.dates[cases.select("sector_path", (1, 1, 1))]) == [50]


def test_changing_holdout_outcomes_cannot_change_weights_or_calibration():
    from quant_engine.convergence import evaluate
    rng = np.random.default_rng(9)
    size = 450
    features = rng.normal(0, .3, (size, 8))
    context = Context(features[:, :4], features, np.ones_like(features), 5)
    dates = pd.bdate_range("2020-01-01", periods=size)
    scores = np.full((size, 2), 2.5)
    eligible = np.ones_like(scores, dtype=bool)
    labels = rng.integers(0, 2, scores.shape).astype(float)
    def check():
        return evaluate(scores, [context] * 2, labels, eligible, scores * 0, dates, 2)
    weights, bins, validation = check()
    first = dates.get_loc(validation["from"])
    labels[first:] = 0
    later_weights, later_bins, later = check()
    assert weights == later_weights
    for method in bins:
        np.testing.assert_equal(bins[method], later_bins[method])
        assert later["methods"][method]["covered"] == later["eligible"]
    assert later["common"] == validation["common"] == 120
    assert later["hit_rate"] == 0 < validation["hit_rate"]


def test_miniverses_run_the_original_model_on_sector_members_only():
    from quant_engine.miniverses import demo_miniverse
    client = TestClient(api.app)
    for sector in ("Technology", "Energy", "Utilities"):
        bars, members = demo_miniverse(sector)
        day = next(iter(bars.values())).index[-1]
        response = client.get("/v1/universe/divergence", params={"sector": sector, "as_of": str(day.date())})
        assert response.status_code == 200
        report = response.json()
        assert report["sector"] == sector
        assert {p["sector"] for p in report["points"]} == {sector}
        assert {p["ticker"] for p in report["points"]} == set(bars)
        direct = explore_universe(bars, members, day)
        for key in ("points", "matches", "validation", "market", "residual_peers"):
            assert report[key] == direct[key]
        assert any(abs(p["score"]) >= report["flag_threshold"] for p in report["points"])
        assert len(report["movement"]) == 1
        daily = pd.DataFrame({s: f["Adj Close"].pct_change() for s, f in bars.items()}).mean(axis=1)
        assert report["movement_dates"] == [d.date().isoformat() for d in daily.index[-20:][::-1]]
        np.testing.assert_allclose(report["movement"][0]["daily"], daily.tail(20)[::-1])
        assert np.isclose(report["movement"][0]["month"], (1 + daily.tail(20)).prod() - 1)
    assert client.get("/v1/universe/divergence", params={"sector": "Unknown"}).status_code == 422
    assert client.get("/v1/universe/divergence", params={"sector": "Utilities", "ticker": "DEMO01"}).status_code == 422


def test_peer_shell_follows_in_range_covariance_and_skips_flat_clouds():
    from quant_engine.universe_divergence import _peer_shell
    rng = np.random.default_rng(18)
    xyz = rng.uniform(-.5, .5, (30, 3))
    xyz[:, 1] += 2 * xyz[:, 0]
    rows = [dict(factor_1=x, factor_2=y, score=z) for x, y, z in xyz]
    shell = _peer_shell(rows + [dict(factor_1=5, factor_2=8, score=2)])
    np.testing.assert_allclose(shell["center"], xyz.mean(axis=0))
    axes = np.array(shell["axes"])
    cov = np.cov(xyz.T)
    np.testing.assert_allclose((axes.T @ axes) / np.trace(axes.T @ axes), cov / np.trace(cov))
    radii = np.linalg.norm((xyz - shell["center"]) @ np.linalg.inv(axes), axis=1)
    assert np.count_nonzero(radii <= 1 + 1e-12) >= .9 * len(rows)
    assert shell["members"] == 30
    assert _peer_shell([rows[0]] * 6) is None


def test_trail_handles_rotated_factors_changed_members_and_missing_sessions():
    from dataclasses import replace
    from quant_engine.universe_divergence import _map_history
    rng = np.random.default_rng(2)
    fit = _fit(rng.normal(size=(120, 16)), 12)
    rotation, _ = np.linalg.qr(rng.normal(size=(3, 3)))
    earlier = replace(fit, members=fit.members[1:], loadings=fit.loadings[1:] @ rotation)
    scores = rng.normal(size=(3, 16))
    scores[0, 2] = np.nan
    closes = rng.uniform(95, 110, (3, 16))
    dates = pd.bdate_range("2024-01-03", periods=3)
    history = _map_history([earlier, None, fit], scores, closes, list(map(str, range(16))), dates)
    assert history["dates"] == ["2024-01-05", "2024-01-04", "2024-01-03"]
    for col in range(16):
        path = history["stocks"][str(col)]
        np.testing.assert_allclose(path[0], [*fit.loadings[col, :2], scores[-1, col], closes[-1, col]])
        assert path[1] is None
        if col in (0, 2):
            assert path[2] is None
        else:
            np.testing.assert_allclose(path[2], [*fit.loadings[col, :2], scores[0, col], closes[0, col]])
