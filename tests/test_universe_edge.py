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
