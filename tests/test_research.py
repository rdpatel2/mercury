import numpy as np
import pandas as pd
from quant_engine.research import explore


def fixture():
    dates = pd.bdate_range('2020-01-01', periods=160)
    prices = 100 + np.arange(160) * .1 + np.sin(np.arange(160))
    return pd.DataFrame({'Open': prices, 'Close': prices, 'Adj Close': prices, 'Volume': 1000 + np.arange(160)}, index=dates)


def test_future_bars_do_not_change_historical_replay():
    bars = fixture()
    cutoff = bars.index[130].strftime('%Y-%m-%d')
    result = explore(bars, bars, cutoff, 5)
    assert result == explore(bars.iloc[:131], bars.iloc[:131], cutoff, 5)
    assert all(pd.Timestamp(a['exit_date']) <= bars.index[130] for a in result['raw_analogs'])
    assert all(a['excess_return'] == 0 for a in result['analogs'])


def test_controlled_outcomes_do_not_overlap_and_threshold_is_respected():
    bars = fixture()
    result = explore(bars, bars, horizon=5, max_distance=2)
    for i, a in enumerate(result['analogs']):
        assert a['distance'] <= 2
        for b in result['analogs'][i + 1:]:
            assert a['exit_date'] <= b['entry_date'] or b['exit_date'] <= a['entry_date']
    assert result['summary']['effective_sample_size'] <= result['summary']['count'] + 1e-10


def test_missing_benchmark_exit_excludes_outcome():
    bars = fixture()
    benchmark = bars.drop(bars.index[100])
    result = explore(bars, benchmark, horizon=5, k=100)
    assert all(a['entry_date'] != bars.index[100].strftime('%Y-%m-%d') and a['exit_date'] != bars.index[100].strftime('%Y-%m-%d') for a in result['raw_analogs'])


def test_missing_stock_session_does_not_move_execution():
    from quant_engine.research import calendar

    bars = fixture()
    sessions = calendar().sessions_in_range(bars.index.min(), bars.index.max())
    missing = sessions[100]
    complete = explore(bars, bars, horizon=5, k=100)
    assert any(a["exit_date"] == str(missing.date()) for a in complete["raw_analogs"])
    missing_bar = explore(bars.drop(missing), bars, horizon=5, k=100)
    for analog in missing_bar["raw_analogs"]:
        position = sessions.get_loc(analog["date"])
        assert analog["entry_date"] == str(sessions[position + 1].date())
        assert analog["exit_date"] == str(sessions[position + 6].date())
        assert str(missing.date()) not in (analog["entry_date"], analog["exit_date"])


def test_hindsight_changes_outcome_display_only():
    bars = fixture()
    cutoff = bars.index[130].date().isoformat()
    replay = explore(bars, bars, cutoff, horizon=1, k=100)
    hindsight = explore(bars, bars, cutoff, horizon=1, k=100, hindsight=True)
    assert replay["summary"] == hindsight["summary"]
    revealed = 0
    for before, after in zip(replay["raw_analogs"], hindsight["raw_analogs"], strict=True):
        assert {k: v for k, v in before.items() if k not in {"outcomes", "return_path"}} == {
            k: v for k, v in after.items() if k not in {"outcomes", "return_path"}
        }
        for horizon, outcome in after["outcomes"].items():
            if outcome and outcome["maturity_status"] == "hindsight":
                assert before["outcomes"][horizon] is None
                revealed += 1
    assert revealed


def test_analog_paths_match_execution_returns_and_respect_cutoff():
    bars = fixture()
    cutoff = bars.index[130].date().isoformat()
    replay = explore(bars, bars, cutoff, horizon=1, k=100)
    hindsight = explore(bars, bars, cutoff, horizon=1, k=100, hindsight=True)
    for normal, later in zip(replay["raw_analogs"], hindsight["raw_analogs"], strict=True):
        path = normal["return_path"]
        assert path == [point for point in later["return_path"] if not point["hindsight"]]
        assert path[0]["session"] == 0
        assert path[0]["date"] == normal["entry_date"]
        assert path[0]["absolute_return"] == 0
        assert path[1]["absolute_return"] == normal["absolute_return"]
        assert path[1]["date"] == normal["exit_date"]
        assert all(point["date"] <= cutoff for point in path)
    assert replay["raw_summary"]["excess_quantiles"] == {"p10": 0, "median": 0, "p90": 0}
    assert replay["raw_summary"]["hit_rate"] == replay["raw_summary"]["downside_frequency"] == 0


def test_analog_lookback_limits_candidates_without_changing_anomaly_score():
    from quant_engine.research import calendar

    bars = fixture()
    unrestricted = explore(bars, bars, horizon=5)
    recent = explore(bars, bars, horizon=5, lookback_sessions=10)
    sessions = calendar().sessions_in_range(bars.index.min(), bars.index.max())
    assert recent["raw_analogs"]
    assert all(pd.Timestamp(item["date"]) >= sessions[-11] for item in recent["raw_analogs"])
    assert recent["percentile"] == unrestricted["percentile"]
