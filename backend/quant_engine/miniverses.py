"""Sector membership and descriptive movement for universe screens."""
from hashlib import sha256

import numpy as np
import pandas as pd

from .universe import parse_holdings
from .universe_divergence import MIN_STOCKS, synthetic_universe


SECTOR_SIZE = 16
DEMO_SECTORS = ("Technology", "Energy", "Industrials", "Utilities")


def sector_members(manifest, sector, holdings_path):
    core = [m for m in manifest["members"] if m["sector"] == sector]
    if not core:
        raise ValueError("Choose a sector from the selected universe.")
    if len(core) >= SECTOR_SIZE:
        return core
    if not holdings_path.is_file():
        if len(core) >= MIN_STOCKS:
            return core
        raise ValueError("This sector needs additional stocks from the pilot’s original ITOT holdings CSV.")
    raw = holdings_path.read_bytes()
    if sha256(raw).hexdigest() != manifest["holdings_sha256"]:
        raise ValueError("The ITOT holdings CSV must match the frozen pilot to expand this sector.")
    _, candidates, _ = parse_holdings(raw)
    used = {m["ticker"] for m in core}
    extras = [m for ticker, m in candidates.items() if m["sector"] == sector and ticker not in used]
    return core + extras[:SECTOR_SIZE - len(core)]


def demo_miniverse(sector):
    if sector not in DEMO_SECTORS:
        raise ValueError("Choose a sector from the simulated universe.")
    bars, members = synthetic_universe()
    core = [m for m in members if m["sector"] == sector]
    local = {m["ticker"]: bars[m["ticker"]] for m in core}
    closes = pd.DataFrame({t: f["Adj Close"] for t, f in (local or bars).items()})
    rng = np.random.default_rng(981 + DEMO_SECTORS.index(sector))
    common = np.log(closes).diff().fillna(0).mean(axis=1).to_numpy()
    rotation = rng.normal(0, .005, len(common))
    for i in range(SECTOR_SIZE - len(core)):
        ticker = f"{sector[:3].upper()}{i + 1:02}"
        move = common + rng.uniform(.6, 1.2) * rotation + rng.normal(0, .004, len(common))
        if i < 2:
            move[-1] += (-.035, .035)[i]
        close = 100 * np.exp(move.cumsum())
        local[ticker] = pd.DataFrame({"Open": close * np.exp(rng.normal(0, .001, len(close))),
                                      "Close": close, "Adj Close": close, "Volume": 1_000_000}, index=closes.index)
        core.append({"ticker": ticker, "sector": sector})
    return local, core
