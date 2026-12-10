"""Run matched long-only allocations from prospectively logged daily observations."""

from dataclasses import dataclass, field
import math


from .pair_backtest import HOLD_SESSIONS

RISK_LIMITS = {
    "initial_capital": 100_000.0, "maximum_positions": 20, "entry_fraction": 0.05,
    "maximum_position_fraction": 0.10, "maximum_sector_fraction": 0.25,
}


@dataclass
class Account:
    cash: float
    peak: float
    positions: dict = field(default_factory=dict)
    drawdown: float = 0.0
    limit_breaches: int = 0

    def mark(self, quotes, side):
        return self.cash + sum(item["shares"] * quotes[symbol][side]
                               for symbol, item in self.positions.items())

    def sector_value(self, sector, sectors, quotes, side):
        return sum(item["shares"] * quotes[symbol][side] for symbol, item in self.positions.items()
                   if sectors[symbol] == sector)

    def can_open(self, ticker, size, nav, quotes, sectors, limits, cost):
        return (
            ticker not in self.positions and len(self.positions) < limits["maximum_positions"]
            and size > 0 and size * (1 + cost / 2) <= self.cash
            and size <= nav * limits["maximum_position_fraction"]
            and self.sector_value(sectors[ticker], sectors, quotes, "open") + size
            <= nav * limits["maximum_sector_fraction"] + 0.000001
        )

    def enter(self, ticker, size, price, exit_index, cost):
        self.cash -= size * (1 + cost / 2)
        self.positions[ticker] = {"shares": size / price, "exit_index": exit_index, "principal": size}

    def advance(self, quotes, index, cost):
        for ticker, item in list(self.positions.items()):
            quote = quotes[ticker]
            item["shares"] *= quote["split"] or 1
            self.cash += item["shares"] * quote["dividend"]
            if index == item["exit_index"]:
                self.cash += item["shares"] * quote["open"] - item["principal"] * cost / 2
                del self.positions[ticker]

    def close_day(self, quotes, sectors, limits, side="close"):
        equity = self.mark(quotes, side)
        self.peak = max(self.peak, equity)
        self.drawdown = max(self.drawdown, 1 - equity / self.peak)
        violation = self.cash < -0.000001 or len(self.positions) > limits["maximum_positions"]
        for ticker, item in self.positions.items():
            violation |= item["shares"] * quotes[ticker][side] > equity * limits["maximum_position_fraction"] + 0.000001
        violation |= any(self.sector_value(sector, sectors, quotes, side)
                         > equity * limits["maximum_sector_fraction"] + 0.000001 for sector in set(sectors.values()))
        self.limit_breaches += int(violation)
        return equity


def drawdown_diagnostics(values, capital):
    peak = capital
    depth = duration = age = 0
    trough = recovery = None
    negative_squared = 0.0
    previous = capital
    for index, value in enumerate(values):
        negative_squared += min(0, value / previous - 1) ** 2 if previous > 0 else 0
        previous = value
        if value >= peak:
            if trough is not None and recovery is None:
                recovery = index - trough
            peak, age = value, 0
        else:
            age += 1
            duration = max(age, duration)
            drawdown = 1 - value / peak
            if drawdown > depth:
                depth, trough, recovery = drawdown, index, None
    return {"max_drawdown": depth, "longest_drawdown_sessions": duration,
            "recovery_sessions_after_max_trough": recovery,
            "daily_downside_deviation": math.sqrt(negative_squared / len(values)) if values else None}


def match_portfolios(study, days, sessions, cost, *, strict=True, early_plans=None):
    """Submit paired allocations only when both accounts satisfy the same constraints."""
    limits = study["policy"]["risk_limits"]
    capital = limits["initial_capital"]
    pair, reversal = Account(capital, capital), Account(capital, capital)
    early = Account(capital, capital)
    sectors = {member["ticker"]: member["sector"] for member in study["members"]}
    funded, curve = {}, []
    blocked = 0
    market_cash, market_positions = capital, []
    for index, day in enumerate(sessions):
        required = set(sectors) if strict else set(pair.positions) | set(reversal.positions)
        if day not in days or not required.issubset(days[day]["quotes"]):
            break  # No later simulated decisions may rely on a missing daily equity state.
        quotes = days[day]["quotes"]
        pair.advance(quotes, index, cost)
        reversal.advance(quotes, index, cost)
        if early_plans is not None:
            early.advance(quotes, index, cost)
        if strict and "SPY" not in quotes:
            break
        retained = []
        for shares, expiry, principal in market_positions:
            market = quotes["SPY"]
            shares *= market["split"] or 1
            market_cash += shares * market["dividend"]
            if index == expiry:
                market_cash += shares * market["open"] - principal * cost / 2
            else:
                retained.append((shares, expiry, principal))
        market_positions = retained
        if index and index + HOLD_SESSIONS < len(sessions):
            signal_day = sessions[index - 1]
            signal = days[signal_day]
            for candidate in signal["candidates"]:
                laggard = candidate["laggard"]
                pair_nav, reversal_nav = pair.mark(quotes, "open"), reversal.mark(quotes, "open")
                pair_size = pair_nav * limits["entry_fraction"]
                reversal_size = reversal_nav * limits["entry_fraction"]
                if laggard not in quotes or not pair.can_open(laggard, pair_size, pair_nav, quotes, sectors, limits, cost):
                    blocked += 1
                    continue
                alternative = next((symbol for symbol in signal["reversal_rank"]
                                    if symbol in quotes and reversal.can_open(symbol, reversal_size, reversal_nav, quotes,
                                                         sectors, limits, cost)), None)
                if alternative is None:
                    blocked += 1
                    continue
                exit_index = index + HOLD_SESSIONS
                pair.enter(laggard, pair_size, quotes[laggard]["open"], exit_index, cost)
                reversal.enter(alternative, reversal_size, quotes[alternative]["open"], exit_index, cost)
                if early_plans is not None:
                    plan = early_plans.get((signal_day, candidate["left"], candidate["right"]))
                    # The early arm uses the same entries and initial stake. Proceeds do not create new entries.
                    early.enter(laggard, pair_size, quotes[laggard]["open"], index + plan if plan is not None
                                else exit_index, cost)
                if strict:
                    market_open_equity = market_cash + sum(shares * quotes["SPY"]["open"]
                                                           for shares, _, _ in market_positions)
                    market_size = min(market_open_equity * (pair_size / pair_nav),
                                      max(0.0, market_cash / (1 + cost / 2)))
                    market_cash -= market_size * (1 + cost / 2)
                    market_positions.append((market_size / quotes["SPY"]["open"], exit_index, market_size))
                funded.setdefault(signal_day, []).append((candidate, alternative))
        row = {
            "session": day, "pair_equity": pair.close_day(quotes, sectors, limits),
            "reversal_equity": reversal.close_day(quotes, sectors, limits),
        }
        if early_plans is not None:
            row["early_equity"] = early.close_day(quotes, sectors, limits)
        if strict:
            row["spy_equity"] = market_cash + sum(shares * quotes["SPY"]["close"] for shares, _, _ in market_positions)
        curve.append(row)
    diagnostics = {}
    for arm in ("pair", "reversal", "early"):
        key = arm + "_equity"
        if curve and key in curve[-1]:
            diagnostics[arm] = drawdown_diagnostics([row[key] for row in curve], capital)
            if strict:
                diagnostics[arm]["relative_to_spy"] = drawdown_diagnostics(
                    [capital * row[key] / row["spy_equity"] for row in curve], capital)
    return funded, {
        "capital_constrained": True, "curve": curve, "blocked_signals": blocked,
        "pair_drawdown": pair.drawdown, "reversal_drawdown": reversal.drawdown,
        "limit_breach_days": pair.limit_breaches + reversal.limit_breaches,
        "pair_total_return": curve[-1]["pair_equity"] / capital - 1 if curve else None,
        "reversal_total_return": curve[-1]["reversal_equity"] / capital - 1 if curve else None,
        "all_closed": not pair.positions and not reversal.positions,
        "early_drawdown": early.drawdown if early_plans is not None else None,
        "early_limit_breach_days": early.limit_breaches if early_plans is not None else None,
        "early_total_return": curve[-1]["early_equity"] / capital - 1 if curve and early_plans is not None else None,
        "diagnostics": diagnostics,
    }
