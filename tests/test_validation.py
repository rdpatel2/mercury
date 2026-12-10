import numpy as np
import pandas as pd

from quant_engine.pair_validation import RULE, chronological_folds, evaluate_fold
from quant_engine.research import calendar


def test_fold_excludes_trade_whose_five_session_exit_crosses_boundary():
    dates = calendar().sessions_in_range("2023-01-03", "2024-01-03")
    rng = np.random.default_rng(41)
    trend = 4 + np.cumsum(rng.normal(0, .02, len(dates)))
    signal = dates[201]
    members = [{"ticker": symbol} for symbol in ("AAA", "BBB")]
    bars = {}
    for symbol in ("AAA", "BBB", "SPY"):
        close = np.exp(trend + rng.normal(0, .001, len(dates)))
        bars[symbol] = pd.DataFrame({"Open": close, "Close": close, "Adj Close": close, "Volume": 1000},
                                    index=dates)
    bars["BBB"].loc[signal, ["Close", "Adj Close"]] *= 0.9
    splits = chronological_folds(dates[160], dates[200], dates[207], dates[-1])
    clipped = evaluate_fold(bars, members, splits["validation"], {**RULE, "min_z": 5.0})
    assert clipped["signals"] >= 1
    assert clipped["completed_trades"] == 0
    assert clipped["pending"] >= 1
    assert clipped["reversal_comparison"]["matched_dates"] == 0
    assert clipped == evaluate_fold({symbol: frame.loc[:dates[206]] for symbol, frame in bars.items()},
                                    members, splits["validation"], {**RULE, "min_z": 5.0})
