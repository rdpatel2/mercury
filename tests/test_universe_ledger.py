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
