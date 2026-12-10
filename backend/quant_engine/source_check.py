"""Compare Yahoo and a locally downloaded Stooq daily CSV."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .providers import YahooProvider
from .research import calendar


def compare_daily_closes(yahoo: pd.Series, stooq: pd.Series):
    """Compare returns on identical consecutive sessions, allowing different price bases."""
    if yahoo.empty or stooq.empty or yahoo.index.has_duplicates or stooq.index.has_duplicates:
        raise ValueError("Each source needs nonempty daily prices with unique session dates")
    start = max(yahoo.index.min(), stooq.index.min())
    end = min(yahoo.index.max(), stooq.index.max())
    if start >= end:
        raise ValueError("The sources have no overlapping return window")
    sessions = calendar().sessions_in_range(start, end)
    prices = pd.DataFrame({"yahoo": yahoo.reindex(sessions), "stooq": stooq.reindex(sessions)})
    prices = prices.where(np.isfinite(prices) & prices.gt(0))
    returns = prices.pct_change(fill_method=None).dropna()
    if returns.empty:
        raise ValueError("No matching consecutive returns in the overlap window")
    differences = 10_000 * (returns["yahoo"] - returns["stooq"])
    return {
        "first_session": sessions[0].date().isoformat(),
        "last_session": sessions[-1].date().isoformat(),
        "expected_sessions": len(sessions),
        "matched_returns": len(returns),
        "missing_yahoo_sessions": int(prices["yahoo"].isna().sum()),
        "missing_stooq_sessions": int(prices["stooq"].isna().sum()),
        "median_absolute_difference_bps": float(differences.abs().median()),
        "largest_differences": [
            {"session": date.date().isoformat(), "yahoo_minus_stooq_bps": float(differences[date])}
            for date in differences.abs().nlargest(10).index
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker", help="Yahoo symbol for the same instrument as the Stooq CSV")
    parser.add_argument("stooq_csv", type=Path)
    args = parser.parse_args()
    try:
        payload = args.stooq_csv.read_bytes()
        stooq = pd.read_csv(BytesIO(payload), usecols=["Date", "Close"], index_col="Date", parse_dates=["Date"])
        stooq_close = pd.to_numeric(stooq["Close"], errors="coerce")
        stooq_close.index = pd.to_datetime(stooq_close.index, errors="raise").normalize()
        yahoo = YahooProvider().history(args.ticker.upper())
        report = compare_daily_closes(yahoo["Adj Close"], stooq_close)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({
        "ticker": args.ticker.upper(),
        "stooq_csv_sha256": sha256(payload).hexdigest(),
        "comparison": "Yahoo adjusted close versus Stooq published close",
        **report,
    }, indent=2))


if __name__ == "__main__":
    main()
