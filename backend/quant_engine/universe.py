"""Build an immutable pilot from an iShares ITOT holdings CSV."""

import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from .research import calendar

SECTOR_BENCHMARKS = {
    "Communication Services": "XLC",
    "Consumer Discretionary": "XLY",
    "Consumer Staples": "XLP",
    "Energy": "XLE",
    "Financials": "XLF",
    "Health Care": "XLV",
    "Industrials": "XLI",
    "Information Technology": "XLK",
    "Materials": "XLB",
    "Real Estate": "XLRE",
    "Utilities": "XLU",
}
SOURCE = "https://www.ishares.com/us/products/239724/ishares-core-s-p-total-u-s-stock-market-etf"
PILOT_PATH = Path(__file__).resolve().parents[2] / "data" / "pilot-universe.json"


def parse_holdings(payload):
    rows = list(csv.reader(StringIO(payload.decode("utf-8-sig"))))
    holdings_date = next((row[1].strip() for row in rows if len(row) > 1 and
                          row[0].strip() == "Fund Holdings as of"), None)
    if not holdings_date:
        raise ValueError("The ITOT CSV must include 'Fund Holdings as of'")
    header = next((i for i, row in enumerate(rows) if row and row[0] == "Ticker"), None)
    required = {"Ticker", "Name", "Sector", "Asset Class", "Location", "Exchange", "Market Currency"}
    if header is None or not required.issubset(rows[header]):
        raise ValueError("The ITOT holdings CSV is missing required columns")
    candidates = {}
    ambiguous = set()
    for values in rows[header + 1:]:
        if len(values) != len(rows[header]):
            continue
        row = dict(zip(rows[header], values))
        ticker = re.sub(r"[. ]+", "-", row["Ticker"].strip().upper())
        sector = row["Sector"].strip()
        if sector == "Communication":
            sector = "Communication Services"
        exchange = row["Exchange"].strip()
        if (row["Asset Class"].strip() != "Equity" or row["Location"].strip() != "United States"
                or row["Market Currency"].strip() != "USD" or sector not in SECTOR_BENCHMARKS
                or not any(name in exchange.casefold()
                           for name in ("nasdaq", "new york stock exchange", "nyse", "cboe"))
                or ticker in ("SPY", *SECTOR_BENCHMARKS.values())
                or not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", ticker)):
            continue
        member = dict(ticker=ticker, name=row["Name"].strip(), sector=sector, exchange=exchange,
                      sector_benchmark=SECTOR_BENCHMARKS[sector])
        if ticker in candidates and candidates[ticker] != member:
            ambiguous.add(ticker)
        candidates[ticker] = member
    for ticker in ambiguous:
        candidates.pop(ticker)
    if not candidates:
        raise ValueError("No eligible US-listed equities found in the holdings CSV")
    return pd.Timestamp(holdings_date).date(), candidates, sorted(ambiguous)


def rank_candidates(candidates, liquidity):
    ranked = sorted(
        (dict(member, median_daily_dollar_volume=liquidity[ticker])
         for ticker, member in candidates.items() if ticker in liquidity),
        key=lambda member: (-member["median_daily_dollar_volume"], member["ticker"]),
    )
    counts = dict.fromkeys(SECTOR_BENCHMARKS, 0)
    selected, reserve = [], []
    for member in ranked:
        sector = member["sector"]
        if counts[sector] < 9:
            selected.append(member)
            counts[sector] += 1
        else:
            reserve.append(member)
    missing = [sector for sector, count in counts.items() if count < 9]
    if missing or not reserve:
        raise ValueError(f"Insufficient liquidity coverage to freeze 100 equities. Sectors below quota: {missing}")
    extra = reserve[:1]
    return sorted(selected + extra, key=lambda member: (-member["median_daily_dollar_volume"], member["ticker"]))


def yahoo_liquidity(tickers, sessions):
    import yfinance as yf

    start = sessions[0].date().isoformat()
    end = (sessions[-1] + pd.Timedelta(days=1)).date().isoformat()
    scores = {}
    tickers = sorted(tickers)
    for offset in range(0, len(tickers), 20):
        batch = tickers[offset:offset + 20]
        bars = yf.download(batch, start=start, end=end, auto_adjust=False,
                           group_by="ticker", threads=2, progress=False, timeout=10)
        if bars.empty:
            raise RuntimeError(f"Yahoo returned no prices for the batch starting with {batch[0]}")
        for ticker in batch:
            if ticker not in bars.columns.get_level_values(0):
                continue
            prices = bars[ticker].reindex(sessions)
            close, volume = prices["Close"], prices["Volume"]
            if (np.isfinite(close) & (close > 0) & np.isfinite(volume) & (volume > 0)).all():
                scores[ticker] = float((close * volume).median())
    return scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("holdings_csv", type=Path, help="Downloaded ITOT holdings CSV")
    parser.add_argument("--output", type=Path, default=PILOT_PATH)
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Frozen snapshot already exists: {args.output}")
    raw = args.holdings_csv.read_bytes()
    try:
        holdings_date, candidates, ambiguous = parse_holdings(raw)
        exchange = calendar()
        end = exchange.date_to_session(pd.Timestamp(holdings_date), direction="previous")
        if exchange.session_close(end) > pd.Timestamp.now(tz="UTC"):
            raise ValueError("The holdings date refers to a session that has not closed")
        sessions = exchange.sessions_window(end, -60)
        counts = {sector: sum(member["sector"] == sector for member in candidates.values())
                  for sector in SECTOR_BENCHMARKS}
        if min(counts.values()) < 9 or len(candidates) < 100:
            raise ValueError(f"Holdings CSV has insufficient candidates by sector: {counts}")
        liquidity = yahoo_liquidity(candidates, sessions)
        selected = rank_candidates(candidates, liquidity)
    except (RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    manifest = {
        "selected_at": datetime.now(timezone.utc).isoformat(),
        "holdings_date": holdings_date.isoformat(),
        "holdings_source": SOURCE,
        "holdings_sha256": sha256(raw).hexdigest(),
        "liquidity_source": "Yahoo Finance via yfinance",
        "liquidity_window": [sessions[0].date().isoformat(), sessions[-1].date().isoformat()],
        "liquidity_sessions": len(sessions),
        "candidate_count": len(candidates),
        "priced_candidate_count": len(liquidity),
        "missing_liquidity": sorted(candidates.keys() - liquidity.keys()),
        "ambiguous_tickers": ambiguous,
        "benchmarks": {"market": "SPY", "sectors": SECTOR_BENCHMARKS},
        "survivor_biased": True,
        "members": selected,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=args.output.parent) as temporary:
        json.dump(manifest, temporary, indent=2)
        temporary.flush()
        os.link(temporary.name, args.output)
    print(f"Froze {len(selected)} stocks using {len(liquidity)} of {len(candidates)} candidates: {args.output}")


if __name__ == "__main__":
    main()
