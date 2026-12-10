import numpy as np
import pandas as pd

from quant_engine.pairs import _historical_outcomes, screen_pairs
from quant_engine.research import calendar


def price_bars(log_prices, dates):
    prices = np.exp(log_prices)
    return pd.DataFrame({"Open": prices, "Close": prices, "Adj Close": prices, "Volume": 1_000},
                        index=dates)


def test_cross_sector_screen_finds_planted_laggard_without_future_data():
    dates = calendar().sessions_in_range("2023-01-03", "2024-01-03")
    rng = np.random.default_rng(7)
    trend = 4 + rng.normal(0, 0.02, len(dates)).cumsum()
    left = trend + rng.normal(0, 0.002, len(dates))
    left[-2] -= 0.06
    right = trend + rng.normal(0, 0.002, len(dates))
    bars = {"AAA": price_bars(left, dates), "BBB": price_bars(right, dates)}
    members = [{"ticker": "AAA", "sector": "Energy"}, {"ticker": "BBB", "sector": "Industrials"}]
    result = screen_pairs(bars, members, dates[-2], lookback=60)
    assert result == screen_pairs({key: frame.iloc[:-1] for key, frame in bars.items()},
                                  members, dates[-2], lookback=60)
    assert result["correlated_pairs"] == result["qualified_pairs"] == 1
    pair = result["pairs"][0]
    assert pair["laggard"] == "AAA"
    assert pair["z_score"] < -2
    assert 0.85 < pair["hedge_ratio"] < 1.15


def test_convergence_from_leader_falling_does_not_make_long_leg_profitable():
    result = _historical_outcomes(
        pd.Series([-3.0, 0, 0]), pd.Series([0.0, 0, 0]), pd.Series([1.0, 1, 1]),
        np.array([90.0, 90.0, 90.0]), np.array([100.0, 100.0, 90.0]),
        pd.Series([0.9, 0.9, 0.9]), 1, -3.0, 2.0, 0.7,
    )
    assert result == {"count": 1, "convergence_rate": 1.0, "net_profit_rate": 0.0,
                      "mean_net_return": -0.002}


def test_backtest_trades_overlapping_signals_at_next_open_and_matures_at_exit():
    from quant_engine.pair_backtest import backtest_pairs

    dates = calendar().sessions_in_range("2023-01-03", "2024-01-03")
    rng = np.random.default_rng(42)
    trend = 4 + rng.normal(0, 0.02, len(dates)).cumsum()
    symbols = ("AAA", "BBB", "CCC")
    members = [{"ticker": symbol, "sector": "Utilities"} for symbol in symbols]
    bars = {symbol: price_bars(trend + rng.normal(0, 0.001, len(dates)), dates) for symbol in symbols}
    signal, entry, exit_ = dates[130], dates[131], dates[136]
    bars["CCC"].loc[signal, ["Close", "Adj Close"]] *= 0.9
    bars["CCC"].loc[entry, "Open"] = 100
    bars["CCC"].loc[exit_, "Open"] = 110
    bars["SPY"] = price_bars(np.full(len(dates), np.log(100)), dates)
    settings = dict(lookback=60, min_z=4.0)

    pending = backtest_pairs(bars, members, signal, dates[135], **settings)
    assert pending["completed_trades"] == 0
    assert pending["pending"] >= 2

    settings["evidence_pairs"] = [("AAA", "CCC", "CCC"), ("AAA", "CCC", "AAA")]
    done = backtest_pairs(bars, members, signal, exit_, **settings)
    assert done == backtest_pairs({key: frame.loc[:exit_] for key, frame in bars.items()},
                                  members, signal, exit_, **settings)
    assert done["completed_trades"] == done["max_simultaneous_completed_trades"] == 2
    assert done["stocks_traded"] == 1
    assert done["profitable_trade_count"] == len(done["profitable_trades"]) == 2
    assert [row["count"] for row in done["pair_evidence"]] == [1, 0]
    assert [row["wins"] for row in done["pair_evidence"]] == [1, 0]
    assert done["benchmark_trade_count"] == 2
    assert np.isclose(done["mean_net_return"], 0.098)
    assert np.isclose(done["mean_holding_path"][-1], 0.098)
    for trade in done["trades"]:
        assert trade["laggard"] == "CCC"
        assert trade["signal_date"] == signal.date().isoformat()
        assert trade["entry_date"] == entry.date().isoformat()
        assert trade["exit_date"] == exit_.date().isoformat()
