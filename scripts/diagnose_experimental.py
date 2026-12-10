"""Run survivor-biased development-only candidate and sample-size diagnostics locally."""

import csv

import numpy as np
import pandas as pd

from api import DATABASE, EXPERIMENTAL_RUNS, PILOT_PATH, _completed_bars, _frozen_price_frames
from quant_engine.experimental_diagnostics import dependence_summary, replay_diagnostics
from quant_engine.pair_power import development_sample, power_plan
from quant_engine.pair_validation import write_once
from quant_engine.providers import YahooProvider, load_snapshot
from quant_engine.universe import parse_holdings
import json


def main():
    data = PILOT_PATH.parent
    report = json.loads((data / "validation-runs" / "26bee07e-9e73-4e38-8e30-cccf4f79ccaa" / "prepared.json").read_text())
    members = report["members"]
    dev = report["folds"]["development"]
    start, end = pd.Timestamp(dev["start"]), pd.Timestamp(dev["end"])
    prices = _frozen_price_frames(report["provenance"])
    daily, count = development_sample(prices, members, start, end)
    dependence = dependence_summary(daily, count, power_plan(daily, count))
    pilot = replay_diagnostics(prices, members, start, end)
    print("Pilot", pilot, flush=True)
    holdings = (data / "itot-holdings.csv").read_bytes()
    holdings_date, equity, _ = parse_holdings(holdings)
    lines = holdings.decode("utf-8-sig").splitlines()
    header = next(index for index, line in enumerate(lines) if line.startswith("Ticker,"))
    weights = {}
    for row in csv.DictReader(lines[header:]):
        symbol = (row["Ticker"] or "").strip().upper().replace(".", "-").replace(" ", "-")
        if symbol in equity:
            weights[symbol] = float(row["Market Value"].replace(",", ""))
    existing = {member["ticker"] for member in members}
    extra = []
    for ticker in sorted(weights, key=lambda symbol: (-weights[symbol], symbol)):
        if ticker in existing:
            continue
        try:
            bars = _completed_bars(load_snapshot(YahooProvider(), ticker, DATABASE))
        except (RuntimeError, OSError, ValueError):
            continue
        liquidity = bars.loc[:pd.Timestamp(holdings_date)].tail(60)
        volume = (liquidity["Close"] * liquidity["Volume"]).median()
        if len(liquidity) < 60 or not np.isfinite(volume) or volume < 10_000_000:
            continue
        extra.append({**equity[ticker], "median_daily_dollar_volume": float(volume)})
        prices[ticker] = bars
        if len(extra) == 50:
            break
    expanded = replay_diagnostics(prices, members + extra, start, end)
    print("Expanded", expanded, flush=True)
    result = {"development": dev, "survivor_biased": True, "pilot": pilot, "expanded": expanded,
              "additional_members": extra, "dependence": dependence}
    write_once(EXPERIMENTAL_RUNS / "research" / "development-v2.json", result)


if __name__ == "__main__":
    main()
