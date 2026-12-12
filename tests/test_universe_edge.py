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
