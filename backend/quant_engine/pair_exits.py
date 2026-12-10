"""Live close-based decisions for the frozen early-exit challenger."""

import math


def _log_equilibrium(pair, left, right, hedge, intercept):
    if pair["laggard"] == pair["left"]:
        return intercept + hedge * math.log(right)
    return (math.log(left) - intercept) / hedge


def gap_witness(days, pair, signal_day, through):
    key = pair["left"] + ":" + pair["right"]
    origin = days.get(signal_day)
    latest = days.get(through)
    if not origin or not latest or key not in latest["fits"]:
        return None
    pair_symbols = (pair["left"], pair["right"])
    signal_prices, fixed_basis, latest_prices = [], [], []
    observed = [day for day in sorted(days) if signal_day < day <= through]
    for symbol in pair_symbols:
        if symbol not in origin["quotes"] or symbol not in latest["quotes"]:
            return None
        start = origin["quotes"][symbol]
        signal_prices.append(start["adjusted_close"])
        latest_prices.append(latest["quotes"][symbol]["adjusted_close"])
        shares, cash = 1.0, 0.0
        for day in observed:
            quote = days[day]["quotes"].get(symbol)
            if quote is None:
                return None
            shares *= quote["split"] or 1
            cash += shares * quote["dividend"]
        fixed_basis.append((shares * latest["quotes"][symbol]["close"] + cash)
                           * start["adjusted_close"] / start["close"])
    lag = pair_symbols.index(pair["laggard"])
    dynamic = latest["fits"][key]
    original = _log_equilibrium(pair, *signal_prices, pair["hedge_ratio"], pair["intercept"])
    current_fixed = _log_equilibrium(pair, *fixed_basis, pair["hedge_ratio"], pair["intercept"])
    current_dynamic = _log_equilibrium(pair, *latest_prices, dynamic["hedge"], dynamic["intercept"])
    if not all(math.isfinite(value) and -700 < value < 700 for value in (original, current_fixed, current_dynamic)):
        return None
    fixed_gap = math.log(fixed_basis[lag]) - current_fixed
    dynamic_gap = math.log(latest_prices[lag]) - current_dynamic
    return {"session": through, "signal_equilibrium": math.exp(original),
            "fixed_equilibrium": math.exp(current_fixed), "dynamic_equilibrium": math.exp(current_dynamic),
            "fixed_gap": fixed_gap, "dynamic_gap": dynamic_gap,
            "cause": "price_convergence" if fixed_gap >= 0 else "equilibrium_revision"}


def early_exit_plan(days, pair, signal_day, trade_days):
    previous = gap_witness(days, pair, signal_day, signal_day)
    if previous is None:
        return None
    for index, day in enumerate(trade_days[:-2]):
        current = gap_witness(days, pair, signal_day, day)
        if current is None:
            return None
        if previous["dynamic_gap"] < 0 <= current["dynamic_gap"]:
            for executable in range(index + 1, len(trade_days)):
                if pair["laggard"] in days.get(trade_days[executable], {}).get("quotes", {}):
                    return executable, current
            return None
        previous = current
    return len(trade_days) - 1, None
