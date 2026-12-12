"""Freeze the research universe and publish the first eligible observation per session."""

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json

import numpy as np
import pandas as pd

from .convergence import HOLD
from .pair_forward import _bar_for_capture, save_day
from .pair_portfolio import RISK_LIMITS
from .pair_validation import write_once
from .pairs import ROUND_TRIP_COST
from .providers import YahooProvider, load_snapshot
from .research import _adjusted_open, _aligned, calendar, last_completed_session
from .universe_catalysts import capture_catalysts
from .universe_divergence import FLAG_Z, explore_universe


RULE = {"holding_sessions": HOLD, "reversal_sessions": HOLD, "minimum_laggard_score": -FLAG_Z,
        "round_trip_cost": ROUND_TRIP_COST, "risk_limits": RISK_LIMITS}


def capture_session(now):
    session = last_completed_session(now)
    exchange = calendar()
    if now >= exchange.session_open(exchange.next_session(session)):
        raise ValueError("Capture after the close and before the next scheduled open.")
    return session


def _digest():
    return sha256(Path(__file__).with_name("universe_divergence.py").read_bytes()).hexdigest()


def read_manifest(folder):
    path = folder / "ledger.json"
    return json.loads(path.read_text()) if path.is_file() else None


def session_record(bars, members, session, observed_at, provenance):
    sessions = calendar().sessions_window(session, -HOLD)
    symbols = sorted(m["ticker"] for m in members)
    benchmarks = sorted({m["sector_benchmark"] for m in members if m.get("sector_benchmark")})
    quotes, excluded = {}, {}
    for ticker in symbols + benchmarks:
        quote = _bar_for_capture(bars[ticker], session) if ticker in bars else None
        if quote is not None:
            quotes[ticker] = quote
        else:
            excluded[ticker] = "Missing session quote or corporate actions"
    points = explore_universe({t: bars[t] for t in symbols if t in quotes}, members, session, scores_only=True)
    scores = {p["ticker"]: p for p in points}
    rows = []
    for ticker in symbols:
        if ticker not in scores:
            excluded.setdefault(ticker, "Insufficient data for the divergence score")
            continue
        closes = _aligned(bars[ticker], sessions)["Adj Close"]
        if not np.isfinite(closes).all():
            excluded[ticker] = "Incomplete price reversal lookback"
            continue
        recent = _aligned(bars[ticker], calendar().sessions_window(session, -20))
        volume = recent["Volume"].iloc[:-1]
        typical_volume = volume.median() if volume.count() >= 15 else None
        relative_volume = (float(recent["Volume"].iloc[-1] / typical_volume)
                           if typical_volume is not None and typical_volume > 0 else None)
        overnight = _adjusted_open(recent)[-1] / closes.iloc[-2] - 1
        rows.append({**scores[ticker], "reversal_return": float(closes.iloc[-1] / closes.iloc[0] - 1),
                     "relative_volume": relative_volume, "overnight_return": float(overnight)})
    return {"session": session.date().isoformat(), "observed_at": observed_at.isoformat(), "quotes": quotes,
            "signals": rows, "excluded": excluded, "provenance": {t: provenance[t] for t in quotes if t in provenance}}


def capture_latest(folder, pilot, database):
    now = datetime.now(timezone.utc)
    session = capture_session(now)
    path = folder / "sessions" / f"{session.date()}.json"
    if path.is_file():
        return json.loads(path.read_text())
    manifest = read_manifest(folder)
    proposal = {"members": pilot["members"], "holdings_date": pilot["holdings_date"], "rule": RULE,
                "created_at": now.isoformat(), "source": "yahoo", "scoring_digest": _digest()}
    settings = manifest or proposal
    if settings["scoring_digest"] != proposal["scoring_digest"] or settings["rule"] != RULE:
        raise ValueError("The scoring code or replay rule differs from this frozen ledger.")
    members = settings["members"]
    tickers = sorted({m["ticker"] for m in members} | {m["sector_benchmark"] for m in members if m.get("sector_benchmark")})
    close = calendar().session_close(session)
    provider = YahooProvider()
    bars, provenance = {}, {}
    for ticker in tickers:
        try:
            snapshot = load_snapshot(provider, ticker, database, refresh_after=close)
        except (OSError, RuntimeError, ValueError):
            continue
        if not snapshot.fallback and datetime.fromisoformat(snapshot.provenance["checked_at"]) >= close:
            bars[ticker], provenance[ticker] = snapshot.bars.loc[:session], snapshot.provenance
    record = session_record(bars, members, session, datetime.now(timezone.utc), provenance)
    record["catalysts"] = capture_catalysts([row["ticker"] for row in record["signals"]],
                                            calendar().session_close(calendar().previous_session(session)))
    observed = datetime.now(timezone.utc)
    if capture_session(observed) != session:
        raise ValueError("The capture window closed before the session could be recorded.")
    record["observed_at"] = observed.isoformat()
    if manifest is None:
        try:
            write_once(folder / "ledger.json", settings)
        except FileExistsError:
            frozen = read_manifest(folder)
            if any(frozen[k] != settings[k] for k in ("members", "holdings_date", "rule", "scoring_digest")):
                raise ValueError("A concurrent capture froze a different universe.")
    return save_day(folder, record)
