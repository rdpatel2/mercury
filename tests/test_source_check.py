import pandas as pd

from quant_engine.source_check import compare_daily_closes


def test_close_comparison_ignores_price_basis_and_does_not_bridge_missing_sessions():
    dates = pd.to_datetime(["2024-07-03", "2024-07-05", "2024-07-08", "2024-07-09", "2024-07-10"])
    yahoo = pd.Series([10.0, 11.0, 12.0, 13.0, 14.0], index=dates)
    stooq = (yahoo * 2).drop(dates[2])
    report = compare_daily_closes(yahoo, stooq)
    assert report["expected_sessions"] == 5
    assert report["matched_returns"] == 2
    assert report["missing_stooq_sessions"] == 1
    assert report["median_absolute_difference_bps"] == 0
