from datetime import datetime, timezone

import pandas as pd
import pytest

from quant_engine.providers import Snapshot
from quant_engine.research import calendar
from quant_engine.universe_divergence import explore_universe, synthetic_universe
from quant_engine.universe_ledger import capture_latest, capture_session, read_manifest


def test_capture_keeps_its_first_snapshot_and_scores_match_research(monkeypatch, tmp_path):
    bars, members = synthetic_universe()
    session = pd.Timestamp("2024-12-20")
    captured_at = datetime.fromisoformat("2024-12-20T22:00:00+00:00")

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return captured_at

    def snapshot(provider, ticker, database, *, refresh_after):
        assert refresh_after == calendar().session_close(session)
        bar = bars[ticker].assign(Dividends=0., **{"Stock Splits": 0.})
        checked = "2024-12-19T22:00:00+00:00" if ticker == "DEMO24" else captured_at.isoformat()
        return Snapshot(bar, {"checked_at": checked, "snapshot_digest": ticker})

    monkeypatch.setattr("quant_engine.universe_ledger.datetime", Clock)
    monkeypatch.setattr("quant_engine.universe_ledger.load_snapshot", snapshot)
    pilot = {"members": members, "holdings_date": "2024-12-18"}
    ledger = tmp_path / "ledger"
    recorded = capture_latest(ledger, pilot, tmp_path / "prices.sqlite")
    assert read_manifest(ledger)["members"] == members
    assert "DEMO24" in recorded["excluded"] and "DEMO24" not in recorded["quotes"]
    direct = explore_universe({t: b for t, b in bars.items() if t != "DEMO24"}, members, session)
    expected = {row["ticker"]: row["score"] for row in direct["points"]}
    assert {row["ticker"]: row["score"] for row in recorded["signals"]} == expected
    assert recorded["provenance"]["DEMO01"]["snapshot_digest"] == "DEMO01"
    monkeypatch.setattr("quant_engine.universe_ledger.load_snapshot", lambda *args, **kwargs: pytest.fail("Unexpected refresh"))
    assert capture_latest(ledger, {}, tmp_path / "prices.sqlite") == recorded


def test_capture_observes_exchange_open_and_holidays():
    assert capture_session(datetime(2024, 7, 4, 17, tzinfo=timezone.utc)).date().isoformat() == "2024-07-03"
    with pytest.raises(ValueError, match="before the next"):
        capture_session(datetime(2024, 7, 5, 15, tzinfo=timezone.utc))


def replay_fixture():
    from quant_engine.universe_ledger import RULE

    dates = calendar().sessions_in_range("2024-07-01", "2024-07-11").strftime("%Y-%m-%d").tolist()
    members = [{"ticker": ticker, "sector": "Energy", "sector_benchmark": "XLE"} for ticker in ("AAA", "BBB")]
    members.append({"ticker": "CCC", "sector": "Technology"})
    signals = [{"ticker": "AAA", "score": -3., "reversal_return": -.04},
               {"ticker": "BBB", "score": -.5, "reversal_return": -.05},
               {"ticker": "CCC", "score": -.2, "reversal_return": -.10}]
    manifest = {"source": "yahoo", "rule": RULE, "members": members, "holdings_date": dates[0]}
    days = {}
    for index, day in enumerate(dates):
        quotes = {t: {"open": 100., "close": 100., "split": 0., "dividend": 0.}
                  for t in ("AAA", "BBB", "CCC", "XLE")}
        if index >= 3:
            quotes["AAA"].update(open=55., close=55., split=2. if index == 3 else 0., dividend=1. if index == 3 else 0.)
        days[day] = {"session": day, "observed_at": day + "T22:00:00+00:00", "quotes": quotes,
                     "signals": signals if index in (0, 2) else [], "excluded": {}}
    return manifest, days, dates


def test_replay_matches_timing_sector_wallets_and_corporate_actions():
    from quant_engine.universe_replay import replay_universe

    manifest, days, dates = replay_fixture()
    report = replay_universe(manifest, days, dates[0], dates[-1], .002)
    trade, = report["trades"]
    assert (trade["ticker"], trade["reversal_ticker"], trade["sector_benchmark"]) == ("AAA", "BBB", "XLE")
    assert (trade["entry"], trade["exit"]) == (dates[1], dates[6])
    assert trade["divergence_net"] == pytest.approx(.118)
    assert trade["reversal_net"] == pytest.approx(-.002)
    assert report["mean_sector_excess"] == pytest.approx(.12)
    assert report["divergence"]["total_return"] == pytest.approx(.118 * .05)
    assert report["divergence"]["turnover"] == pytest.approx(.105)
    assert report["blocked"] == 1


def test_replay_marks_open_positions_and_stops_at_first_missing_evidence():
    from quant_engine.universe_replay import replay_universe

    manifest, days, dates = replay_fixture()
    partial = replay_universe(manifest, days, dates[0], dates[2], .002)
    assert partial["open"] == 1 and partial["closed"] == 0
    assert partial["trades"][0]["status"] == "open"
    del days[dates[3]]
    stopped = replay_universe(manifest, days, dates[0], dates[-1], .002)
    assert stopped["stopped"]["session"] == dates[3]
    assert stopped["curve"] == partial["curve"]
    del days[dates[2]]["quotes"]["AAA"]
    stopped = replay_universe(manifest, days, dates[0], dates[-1], .002)
    assert stopped["stopped"]["tickers"] == ["AAA"]
    assert stopped["replayed_through"] == dates[1]


def test_replay_and_listing_read_only_saved_records(monkeypatch, tmp_path):
    import api
    from fastapi.testclient import TestClient
    from quant_engine.pair_forward import save_day
    from quant_engine.pair_validation import write_once

    manifest, days, dates = replay_fixture()
    monkeypatch.setattr(api, "UNIVERSE_LEDGER", tmp_path)
    client = TestClient(api.app)
    assert client.get("/v1/universe/replay").status_code == 404
    write_once(tmp_path / "ledger.json", manifest)
    for row in days.values():
        save_day(tmp_path, row)
    listings = client.get("/v1/universe/ledger").json()
    assert [row["session"] for row in listings["sessions"]] == dates[::-1]
    assert client.get("/v1/universe/replay", params={"start": "2000-01-01"}).status_code == 422
    result = client.get("/v1/universe/replay", params={"cost_bps": 40}).json()
    assert result["round_trip_cost"] == .004 and result["closed"] == 1
    assert result["trades"][0]["divergence_net"] == pytest.approx(.116)
