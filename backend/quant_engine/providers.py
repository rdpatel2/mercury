"""Daily price providers and a local, immutable snapshot cache."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import StringIO
from pathlib import Path
import sqlite3
from typing import Protocol

import numpy as np
import pandas as pd

BAR_FIELDS = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]


class PriceProvider(Protocol):
    source: str

    def history(self, ticker: str) -> pd.DataFrame: ...


class YahooProvider:
    source = "Yahoo Finance via yfinance"

    def history(self, ticker: str) -> pd.DataFrame:
        import yfinance as yf

        frame = yf.download(ticker, period="10y", auto_adjust=False, actions=True,
                            progress=False, threads=False, timeout=10)
        if isinstance(frame.columns, pd.MultiIndex):
            frame.columns = frame.columns.get_level_values(0)
        if frame.empty:
            raise ValueError(f"No Yahoo history returned for {ticker}")
        return frame


class DemoProvider:
    source = "Synthetic demo"

    def history(self, ticker: str) -> pd.DataFrame:
        dates = pd.bdate_range("2021-01-01", "2024-12-31")
        market = np.random.default_rng(42).normal(0.0003, 0.01, len(dates))
        rng = np.random.default_rng(int.from_bytes(sha256(ticker.encode()).digest()[:8]))
        noise = 0 if ticker == "SPY" else rng.normal(0, 0.012, len(dates))
        close = 100 * np.exp(np.cumsum(market + noise))
        opening = close * np.exp(rng.normal(0, 0.004, len(dates)))
        return pd.DataFrame(dict(zip(BAR_FIELDS, (
            opening, np.maximum(opening, close), np.minimum(opening, close),
            close, close, rng.integers(100_000, 2_000_000, len(dates)),
        ))), index=dates)


@dataclass(frozen=True)
class Snapshot:
    bars: pd.DataFrame
    provenance: dict
    fallback: bool = False


def read_frozen_bars(database: Path, provenance: dict) -> pd.DataFrame:
    with closing(sqlite3.connect(database, timeout=10)) as connection:
        row = connection.execute("""SELECT payload FROM snapshots
            WHERE source=? AND ticker=? AND digest=?""",
            (provenance["source"], provenance["instrument_id"], provenance["snapshot_digest"]),
        ).fetchone()
    if row is None or sha256(row[0].encode()).hexdigest() != provenance["snapshot_digest"]:
        raise ValueError(f'Frozen price snapshot is missing or corrupt for {provenance["instrument_id"]}')
    return pd.read_csv(StringIO(row[0]), index_col=0, parse_dates=True, float_precision="round_trip")


def load_snapshot(provider: PriceProvider, ticker: str, database: Path,
                  *, refresh_after: datetime | None = None) -> Snapshot:
    database.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    with closing(sqlite3.connect(database, timeout=10)) as connection, connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS snapshots (
            source TEXT, ticker TEXT, digest TEXT, ingested_at TEXT, payload TEXT,
            PRIMARY KEY (source, ticker, digest))""")
        connection.execute("""CREATE TABLE IF NOT EXISTS refreshes (
            source TEXT, ticker TEXT, digest TEXT, checked_at TEXT,
            PRIMARY KEY (source, ticker))""")
        cached = connection.execute("""
            SELECT s.digest, s.ingested_at, s.payload, r.checked_at
            FROM refreshes r JOIN snapshots s USING (source, ticker, digest)
            WHERE r.source = ? AND r.ticker = ?
        """, (provider.source, ticker)).fetchone()

    def from_cache(row, fallback=False):
        digest, ingested, payload, checked = row
        bars = pd.read_csv(StringIO(payload), index_col=0, parse_dates=True,
                           float_precision="round_trip")
        return Snapshot(bars, {
            "instrument_id": ticker, "source": provider.source,
            "snapshot_digest": digest, "ingested_at": ingested, "checked_at": checked,
            "available_at": None, "revision_id": None,
            "point_in_time_quality": "synthetic" if isinstance(provider, DemoProvider) else "unverified",
        }, fallback)

    if cached:
        checked = datetime.fromisoformat(cached[3])
        if now - checked < timedelta(hours=1) and (refresh_after is None or checked >= refresh_after):
            return from_cache(cached)
    try:
        bars = provider.history(ticker)
        if bars.empty or not set(BAR_FIELDS).issubset(bars.columns) or bars.index.has_duplicates:
            raise ValueError(f"Invalid daily bars for {ticker}")
        payload = bars.to_csv(index_label="session")
    except (OSError, ValueError, RuntimeError):
        if cached:
            return from_cache(cached, fallback=True)
        raise

    digest = sha256(payload.encode()).hexdigest()
    timestamp = now.isoformat()
    with closing(sqlite3.connect(database, timeout=10)) as connection, connection:
        connection.execute("INSERT OR IGNORE INTO snapshots VALUES (?, ?, ?, ?, ?)",
                           (provider.source, ticker, digest, timestamp, payload))
        connection.execute("""INSERT INTO refreshes VALUES (?, ?, ?, ?)
            ON CONFLICT(source, ticker) DO UPDATE SET digest=excluded.digest,
            checked_at=excluded.checked_at WHERE excluded.checked_at >= refreshes.checked_at""",
                           (provider.source, ticker, digest, timestamp))
        ingested = connection.execute(
            "SELECT ingested_at FROM snapshots WHERE source=? AND ticker=? AND digest=?",
            (provider.source, ticker, digest)).fetchone()[0]
    return from_cache((digest, ingested, payload, timestamp))
