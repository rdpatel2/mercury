from datetime import datetime

import pytest

from quant_engine.universe_catalysts import filing_events


def test_catalysts_include_only_mapped_observed_filings_inside_window():
    times = ["2024-12-20T20:00:00Z", "2024-12-20T23:00:00Z", "2024-12-19T20:00:00Z", "2024-12-20T21:05:00Z"]
    recent = {"form": ["8-K", "8-K", "8-K", "10-Q"], "items": ["2.02, 9.01", "1.01", "7.01", ""],
              "accessionNumber": ["0000001234-24-00000" + str(i) for i in range(4)], "acceptanceDateTime": times}
    since, until = map(datetime.fromisoformat, ("2024-12-19T21:00:00Z", "2024-12-20T22:00:00Z"))
    event, = filing_events(recent, 1234, since, until)
    assert event["labels"] == ["Earnings release"]
    assert event["accession"] == recent["accessionNumber"][0]
    assert event["url"].startswith("https://www.sec.gov/Archives/edgar/data/1234/")
    with pytest.raises(ValueError, match="cover the full window"):
        filing_events(recent, 1234, datetime.fromisoformat("2024-12-18T21:00:00Z"), until)


def edge_fixture():
    from quant_engine.research import calendar
    from quant_engine.universe_ledger import RULE

    dates = calendar().sessions_in_range("2024-01-02", "2024-09-30").strftime("%Y-%m-%d").tolist()
    members = [{"ticker": ticker, "sector": "Energy", "sector_benchmark": "XLE"} for ticker in ("AAA", "BBB", "CCC")]
    manifest = {"rule": RULE, "members": members, "source": "yahoo", "scoring_digest": "test"}
    days = {}
    for i, day in enumerate(dates):
        events = {"AAA": {"events": [{"items": ["2.02"]}]}, "BBB": {"events": []}, "CCC": {"events": []}}
        signals = [{"ticker": ticker, "sector": "Energy", "score": -3. if j == 0 else -2.5,
                    "reversal_return": -.02 * j, "relative_volume": 1.5, "overnight_return": -.01}
                   for j, ticker in enumerate(("AAA", "BBB", "CCC"))]
        prices = {"AAA": 100 + i, "BBB": 100. - .1 * i, "CCC": 100., "XLE": 100.}
        days[day] = {"session": day, "observed_at": day + "T22:00:00+00:00", "signals": signals,
                     "quotes": {t: {"open": v, "close": v, "split": 0., "dividend": 0.} for t, v in prices.items()},
                     "catalysts": {"status": "complete", "issuers": events}}
    return manifest, days, dates


def test_payoff_fit_is_cutoff_safe_and_distinguishes_unknown_from_no_event():
    from quant_engine.universe_payoff import fit_payoff, rank_payoff

    manifest, days, dates = edge_fixture()
    cutoff = dates[64]
    fit = fit_payoff(manifest, days, cutoff)
    assert fit["models"] and fit["evidence"]["calibration_dates"] == 10
    assert fit == fit_payoff(manifest, {d: r for d, r in days.items() if d <= cutoff}, cutoff)
    record = days[cutoff]
    del record["catalysts"]["issuers"]["CCC"]
    ranked = rank_payoff(fit, manifest, record, .002)
    assert ranked[0]["ticker"] == "AAA" and ranked[0]["decision"] == "candidate"
    assert ranked[0]["events"][0]["items"] == ["2.02"]
    assert any(r["events"] == [] for r in ranked)
    assert ranked[-1]["decision"] == "missing_context" and ranked[-1]["expected_excess"] is None
    price = rank_payoff(fit, manifest, record, .002, "price_only")
    assert {r["ticker"] for r in price} == {r["ticker"] for r in ranked}
    poor = fit_payoff(manifest, days, dates[10])
    assert poor["models"] is None
    assert all(r["expected_excess"] is None for r in rank_payoff(poor, manifest, record, .002))


def test_study_freezes_future_dates_and_review_is_once_only(tmp_path):
    from quant_engine.universe_study import freeze_study, review_study, study_status

    manifest, days, dates = edge_fixture()
    now = datetime.fromisoformat(days[dates[65]]["observed_at"])
    records = {day: row for day, row in days.items() if day <= dates[65]}
    status = freeze_study(tmp_path, manifest, records, now)
    plan = status["plan"]
    assert plan["training_cutoff"] == dates[65] and plan["start"] == dates[66]
    assert freeze_study(tmp_path, manifest, records, now)["plan"] == plan
    assert study_status(tmp_path, records, now)["captured"] == 0
    with pytest.raises(ValueError, match="still collecting"):
        review_study(tmp_path, manifest, records, now)
    later = datetime.fromisoformat(days[plan["observation_end"]]["observed_at"])
    result = review_study(tmp_path, manifest, days, later)
    assert result["status"] in ("not_validated", "passed_paper_review")
    assert result["base"]["cost"] == .002 and result["stress"]["cost"] == .004
    assert set(result["base"]["methods"]) == {"divergence", "price_only", "catalyst"}
    assert all(row["open"] == 0 for row in result["base"]["methods"].values())
    assert review_study(tmp_path, None, {}, later) == result


def test_study_marks_a_missed_capture_without_replaying_on_revised_data(tmp_path):
    from quant_engine.universe_study import freeze_study, review_study

    manifest, days, dates = edge_fixture()
    now = datetime.fromisoformat(days[dates[60]]["observed_at"])
    plan = freeze_study(tmp_path, manifest, days, now)["plan"]
    first = plan["start"]
    days[first]["observed_at"] = days[dates[62]]["observed_at"]
    result = review_study(tmp_path, manifest, days, datetime.fromisoformat(days[dates[63]]["observed_at"]))
    assert result["status"] == "incomplete" and result["missing"] == [first]


def test_edge_api_reads_legacy_ledger_and_abstains(monkeypatch, tmp_path):
    import api
    from fastapi.testclient import TestClient
    from quant_engine.pair_forward import save_day
    from quant_engine.pair_validation import write_once

    manifest, days, dates = edge_fixture()
    monkeypatch.setattr(api, "UNIVERSE_LEDGER", tmp_path / "ledger")
    monkeypatch.setattr(api, "UNIVERSE_STUDIES", tmp_path / "studies")
    client = TestClient(api.app)
    assert client.get("/v1/universe/edge").json()["session"] is None
    write_once(api.UNIVERSE_LEDGER / "ledger.json", manifest)
    legacy = days[dates[0]]
    del legacy["catalysts"]
    save_day(api.UNIVERSE_LEDGER, legacy)
    report = client.get("/v1/universe/edge").json()
    assert report["catalyst_status"] == "unrecorded"
    assert not report["model_ready"]
    assert all(row["expected_excess"] is None for row in report["ranking"])
    assert client.post("/v1/universe/study").status_code == 422


def test_capture_deduplicates_issuers_and_reports_request_failures(monkeypatch):
    import httpx
    from quant_engine import universe_catalysts as module

    monkeypatch.setenv("MERCURY_SEC_USER_AGENT", "Test test@example.org")
    monkeypatch.setattr(module, "sleep", lambda _: None)
    requests = []
    original_client = httpx.Client

    def respond(request):
        requests.append(request.url.path)
        assert request.headers["User-Agent"] == "Test test@example.org"
        if request.url.path.endswith("company_tickers.json"):
            return httpx.Response(200, json={str(i): {"ticker": t, "cik_str": cik}
                                             for i, (t, cik) in enumerate([("A", 1), ("B", 1), ("C", 2)])})
        if request.url.path.endswith("CIK0000000002.json"):
            return httpx.Response(503)
        recent = {"form": ["10-Q"], "items": [""], "accessionNumber": ["1-2-3"],
                  "acceptanceDateTime": ["2024-01-01T20:00:00Z"]}
        return httpx.Response(200, json={"filings": {"recent": recent}})

    monkeypatch.setattr(module.httpx, "Client",
                        lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs))
    result = module.capture_catalysts(["A", "B", "C", "D"], datetime.fromisoformat("2024-01-02T20:00:00Z"))
    assert result["status"] == "partial"
    assert result["issuers"]["A"] == result["issuers"]["B"]
    assert result["issuers"]["A"]["events"] == []
    assert requests.count("/submissions/CIK0000000001.json") == 1
    assert set(result["issuers"]) == {"A", "B"}
