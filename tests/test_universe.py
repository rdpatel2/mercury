from collections import Counter

from quant_engine.universe import SECTOR_BENCHMARKS, parse_holdings, rank_candidates


def test_holdings_parser_normalizes_published_sectors_and_excludes_collisions():
    payload = b"""iShares Core S&P Total U.S. Stock Market ETF
Fund Holdings as of,"Dec 08, 2026"
Ticker,Name,Sector,Asset Class,Location,Exchange,Market Currency
BRK B,Berkshire,Financials,Equity,United States,NYSE,USD
META,Meta,Communication,Equity,United States,NASDAQ,USD
SOC,Firm One,Energy,Equity,United States,NYSE,USD
SOC,Firm Two,Information Technology,Equity,United States,NASDAQ,USD
CASH,Cash,Cash and/or Derivatives,Cash,United States,-,USD
"""
    date, candidates, ambiguous = parse_holdings(payload)
    assert date.isoformat() == "2026-12-08"
    assert set(candidates) == {"BRK-B", "META"}
    assert candidates["META"]["sector_benchmark"] == "XLC"
    assert ambiguous == ["SOC"]


def test_freeze_fills_sector_quotas_then_awards_last_slot_by_liquidity():
    candidates, liquidity = {}, {}
    for index, sector in enumerate(SECTOR_BENCHMARKS):
        for rank in range(11):
            ticker = f"T{index}-{rank}"
            candidates[ticker] = {"ticker": ticker, "sector": sector}
            liquidity[ticker] = (11 - rank) * 100 + index
    selected = rank_candidates(candidates, liquidity)
    assert len(selected) == 100
    counts = Counter(member["sector"] for member in selected)
    assert set(counts) == set(SECTOR_BENCHMARKS)
    assert sorted(counts.values()) == [9] * 10 + [10]
    assert "T10-9" in {member["ticker"] for member in selected}
