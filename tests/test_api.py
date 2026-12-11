from fastapi.testclient import TestClient
import json

import api


def test_demo_api_preserves_provenance_and_refuses_strict_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DATABASE", tmp_path / "prices.sqlite")
    client = TestClient(api.app)
    response = client.get("/v1/explore", params={"source": "demo", "sector": "XLK"})
    assert response.status_code == 200
    result = response.json()
    assert result["decision"] == "INSUFFICIENT DATA"
    assert result["validated"] is False
    assert result["analogs"][0]["sector_excess_return"] is not None
    assert result["analogs"][0]["return_path"][0]["session"] == 0
    assert result["analogs"][0]["return_path"][0]["hindsight"] is False
    assert result["provenance"]["AAPL"]["point_in_time_quality"] == "synthetic"
    again = client.get("/v1/explore", params={"source": "demo", "sector": "XLK"}).json()
    assert result["provenance"] == again["provenance"]
    assert client.get("/v1/explore", params={"source": "demo", "mode": "strict"}).status_code == 409


def test_pilot_endpoint_serves_frozen_snapshot(tmp_path, monkeypatch):
    path = tmp_path / "pilot-universe.json"
    monkeypatch.setattr(api, "PILOT_PATH", path)
    client = TestClient(api.app)
    assert client.get("/v1/universe").status_code == 404
    path.write_text(json.dumps({
        "holdings_date": "2026-12-08", "survivor_biased": True,
        "members": [{"ticker": "AAPL", "sector_benchmark": "XLK"}],
    }))
    assert client.get("/v1/universe").json()["survivor_biased"] is True
    monkeypatch.setattr(api, "YahooProvider", api.DemoProvider)
    monkeypatch.setattr(api, "DATABASE", tmp_path / "prices.sqlite")
    replay = client.get("/v1/explore", params={"source": "yahoo", "ticker": "AAPL"}).json()
    assert replay["sector_benchmark"] == "XLK"
    assert replay["sector_benchmark_source"] == "current_pilot_membership"
    explicit_none = client.get("/v1/explore", params={"source": "yahoo", "sector": "none"}).json()
    assert explicit_none["sector_benchmark"] is None


def test_pair_screen_uses_pilot_and_returns_offline_example(tmp_path, monkeypatch):
    path = tmp_path / "pilot-universe.json"
    path.write_text(json.dumps({
        "holdings_date": "2026-12-08",
        "members": [{"ticker": "AAA", "sector": "Utilities"}, {"ticker": "BBB", "sector": "Energy"}],
    }))
    monkeypatch.setattr(api, "PILOT_PATH", path)
    monkeypatch.setattr(api, "DATABASE", tmp_path / "prices.sqlite")
    response = TestClient(api.app).get("/v1/pairs", params={"source": "demo"})
    assert response.status_code == 200
    result = response.json()
    assert result["eligible_stocks"] == 2
    assert result["pairs"][0]["laggard"] == "BBB"
    assert result["validated"] is False
    assert "evidence" not in result["pairs"][0]

    response = TestClient(api.app).get("/v1/pairs", params={
        "source": "demo", "include_evidence": "true",
    })
    assert response.status_code == 200
    expanded = response.json()
    assert expanded["evidence_from"] < expanded["as_of"]
    assert expanded["provenance"]["SPY"]["point_in_time_quality"] == "synthetic"
    evidence = expanded["pairs"][0]["evidence"]
    history = result["pairs"][0]["history"]
    assert evidence["count"] == history["count"] == evidence["benchmark_count"] > 0
    assert evidence["gains"] + evidence["losses"] + evidence["flat"] == evidence["count"]
    assert evidence["mean_net_return"] == history["mean_net_return"]
    assert evidence["matched_mean_net_return"] == history["mean_net_return"]
    pair = expanded["pairs"][0]
    assert pair["gap_start_date"] == expanded["as_of"]
    assert pair["gap_trade"]["status"] == "pending_entry"
    assert pair["gap_trade"]["entry_date"] > expanded["as_of"]


def test_pair_backtest_endpoint_replays_five_sessions(tmp_path, monkeypatch):
    path = tmp_path / "pilot-universe.json"
    path.write_text(json.dumps({
        "holdings_date": "2026-12-08",
        "members": [{"ticker": "AAA", "sector": "Utilities"}, {"ticker": "BBB", "sector": "Energy"}],
    }))
    monkeypatch.setattr(api, "PILOT_PATH", path)
    monkeypatch.setattr(api, "DATABASE", tmp_path / "prices.sqlite")
    response = TestClient(api.app).get("/v1/pairs/backtest", params={"source": "demo"})
    assert response.status_code == 200
    result = response.json()
    assert result["hold_sessions"] == 5
    assert result["completed_trades"] > 0
    assert len(result["mean_holding_path"]) == 6
    assert result["validated"] is False


def test_dashboard_keeps_unvalidated_candidates_separate_from_buys(tmp_path, monkeypatch):
    path = tmp_path / "pilot-universe.json"
    path.write_text(json.dumps({
        "holdings_date": "2026-12-08",
        "members": [{"ticker": "AAA", "sector": "Utilities"}, {"ticker": "BBB", "sector": "Energy"}],
    }))
    monkeypatch.setattr(api, "PILOT_PATH", path)
    monkeypatch.setattr(api, "DATABASE", tmp_path / "prices.sqlite")
    response = TestClient(api.app).get("/v1/pairs/dashboard", params={"source": "demo"})
    assert response.status_code == 200
    result = response.json()
    assert result["buy_signals"] == []
    assert result["buy_status"] == "validation_pending"
    assert result["candidates"][0]["laggard"] == "BBB"
    assert result["candidates"][0]["new_signal"]
    history = result["history"]
    assert 0 < history["profitable_trade_count"] < history["completed_trades"]
    assert all(trade["net_return"] > 0 and trade["exit_date"] <= result["as_of"]
               for trade in history["profitable_trades"])


def test_validation_reveals_only_the_frozen_test_and_reloads_it(tmp_path, monkeypatch):
    path = tmp_path / "pilot-universe.json"
    path.write_text(json.dumps({
        "holdings_date": "2026-12-08",
        "members": [{"ticker": "AAA", "sector": "Utilities"}, {"ticker": "BBB", "sector": "Energy"}],
    }))
    monkeypatch.setattr(api, "PILOT_PATH", path)
    monkeypatch.setattr(api, "DATABASE", tmp_path / "prices.sqlite")
    monkeypatch.setattr(api, "VALIDATION_RUNS", tmp_path / "runs")
    client = TestClient(api.app)
    response = client.post("/v1/pairs/validation", params={"source": "demo"})
    assert response.status_code == 200
    prepared = response.json()
    assert set(prepared["diagnostics"]) == {"development", "validation"}
    assert prepared["held_out"] is None
    assert prepared["folds"]["validation"]["end"] < prepared["folds"]["test"]["start"]
    assert prepared["eligible_for_buy_validation"] is False
    url = f'/v1/pairs/validation/{prepared["run_id"]}'
    assert client.get(url).json()["held_out"] is None

    def no_refresh(*args, **kwargs):
        raise AssertionError("The test must use the original frozen snapshots")

    monkeypatch.setattr(api, "_load_pair_prices", no_refresh)
    response = client.post(url + "/test")
    assert response.status_code == 200
    result = response.json()
    assert result["held_out"]["start"] == prepared["folds"]["test"]["start"]
    assert result["held_out"]["reversal_comparison"]["matched_dates"] > 0
    assert client.post(url + "/test").json() == client.get(url).json() == result


def test_prospective_api_freezes_one_study_and_rejects_premature_promotion(tmp_path, monkeypatch):
    from uuid import uuid4
    from quant_engine.pair_forward import method_digest, write_once

    members = [{"ticker": "AAA", "sector": "Energy"}, {"ticker": "BBB", "sector": "Utilities"}]
    pilot = tmp_path / "pilot.json"
    pilot.write_text(json.dumps({"holdings_date": "2026-12-08", "members": members}))
    monkeypatch.setattr(api, "PILOT_PATH", pilot)
    monkeypatch.setattr(api, "FORWARD_RUNS", tmp_path)
    plan_id = str(uuid4())
    write_once(tmp_path / "plans" / f"{plan_id}.json", {
        "method_digest": method_digest(), "holdings_date": "2026-12-08", "members": members,
        "power": {"required": None, "power_at_planned_sessions": .065, "target_power": .80},
    })
    client = TestClient(api.app)
    params = {"plan_id": plan_id}
    assert client.post("/v1/pairs/forward/start", params=params).status_code == 422
    assert client.get("/v1/pairs/forward/active").status_code == 404
    plan_id = str(uuid4())
    write_once(tmp_path / "plans" / f"{plan_id}.json", {
        "method_digest": method_digest(), "holdings_date": "2026-12-08", "members": members,
        "power": {"required": {"dates": 60, "predictions": 200, "clusters": 50},
                  "power_at_planned_sessions": .85, "target_power": .80},
    })
    params = {"plan_id": plan_id}
    response = client.post("/v1/pairs/forward/start", params=params)
    assert response.status_code == 200
    study = response.json()
    assert study["duration"] == 252 and study["min_dates"] == 60
    assert study["policy"]["max_promotion_reviews"] == 1
    assert client.post("/v1/pairs/forward/start", params=params).status_code == 409
    base = '/v1/pairs/forward/' + study["study_id"]
    assert client.get(base).json()["captured"] == 0
    assert client.post(base + "/capture").status_code == 409
    assert client.post(base + "/review").status_code == 409
    assert client.post(base + "/live").status_code == 409
    assert client.get("/v1/pairs/forward/active").json()["review"] is None
