"""Estimate five-session payoff above the sector ETF using matured ledger records."""
import numpy as np
import pandas as pd

from .pair_forward import trade_return
from .research import calendar


FEATURE_NAMES = ("Divergence score", "Five-session return", "Overnight return", "Relative volume",
                 "Earnings filing", "Other selected filing")
MIN_FIT_DATES = 20
CALIBRATION_DATES = 10
TRAINING_SESSIONS = 252
RIDGE = 10


def model_features(row, record, sectors):
    issuer = record.get("catalysts", {}).get("issuers", {}).get(row["ticker"])
    raw = [row["score"], row["reversal_return"], row.get("overnight_return"), row.get("relative_volume")]
    if issuer is None or any(value is None or not np.isfinite(value) for value in raw):
        return None
    codes = {code for event in issuer["events"] for code in event["items"]}
    raw[3] = np.log1p(raw[3])
    return [*raw, float("2.02" in codes), float(bool(codes - {"2.02"})),
            *(float(row["sector"] == sector) for sector in sectors)]


def _samples(manifest, days, cutoff, sectors):
    rule = manifest["rule"]
    exchange = calendar()
    last = pd.Timestamp(cutoff)
    earliest = exchange.session_offset(last, -TRAINING_SESSIONS)
    dates = exchange.sessions_in_range(max(earliest, pd.Timestamp(min(days))), last).strftime("%Y-%m-%d").tolist()
    benchmarks = {row["ticker"]: row.get("sector_benchmark") for row in manifest["members"]}
    hold = rule["holding_sessions"]
    for i, day in enumerate(dates[:-hold - 1]):
        if day not in days:
            continue
        record = days[day]
        window = dates[i + 1:i + hold + 2]
        for row in record["signals"]:
            benchmark = benchmarks[row["ticker"]]
            if not benchmark or row["score"] > rule["minimum_laggard_score"]:
                continue
            features = model_features(row, record, sectors)
            if features is None:
                continue
            stock = trade_return(days, row["ticker"], window, 0.)
            reference = trade_return(days, benchmark, window, 0.)
            if stock is not None and reference is not None:
                yield day, window[-1], features, stock - reference


def _fit(train, calibration, columns):
    x = np.asarray([sample[2] for sample in train])[:, columns]
    y = np.array([sample[3] for sample in train])
    center, scale = x.mean(axis=0), np.maximum(x.std(axis=0), 1e-8)
    design = (x - center) / scale
    # Fit a pooled intercept and shrink feature and sector coefficients toward zero.
    weights = np.linalg.solve(design.T @ design + RIDGE * np.eye(len(columns)), design.T @ (y - y.mean()))
    test = np.asarray([sample[2] for sample in calibration])[:, columns]
    errors = np.array([sample[3] for sample in calibration]) - (y.mean() + ((test - center) / scale) @ weights)
    return {"columns": columns, "center": center.tolist(), "scale": scale.tolist(), "weights": weights.tolist(),
            "intercept": float(y.mean()), "downside_adjustment": float(np.quantile(errors, .20))}


def fit_payoff(manifest, days, cutoff):
    sectors = sorted({member["sector"] for member in manifest["members"]})
    available = [day for day in days if day <= cutoff]
    samples = list(_samples(manifest, days, cutoff, sectors)) if available else []
    sample_dates = sorted({row[0] for row in samples})
    fit, calibration = [], []
    if len(sample_dates) > CALIBRATION_DATES:
        calibration_start = sample_dates[-CALIBRATION_DATES]
        fit = [sample for sample in samples if sample[1] < calibration_start]
        calibration = [sample for sample in samples if sample[0] >= calibration_start]
    dates = len({row[0] for row in fit})
    events = sum(any(row[2][4:6]) for row in fit)
    evidence = {"fit_dates": dates, "fit_samples": len(fit), "calibration_samples": len(calibration),
                "calibration_dates": len({row[0] for row in calibration}), "catalyst_samples": events}
    if dates < MIN_FIT_DATES or len(fit) < 40 or len(calibration) < 20 or events < 5:
        return {"cutoff": cutoff, "sectors": sectors, "evidence": evidence, "models": None}
    columns = list(range(len(FEATURE_NAMES) + len(sectors)))
    return {"cutoff": cutoff, "sectors": sectors, "evidence": evidence,
            "models": {"catalyst": _fit(fit, calibration, columns),
                       "price_only": _fit(fit, calibration, [i for i in columns if i not in (4, 5)])}}


def rank_payoff(fit, manifest, record, cost, mode="catalyst"):
    model = fit["models"][mode] if fit["models"] else None
    issuers = record.get("catalysts", {}).get("issuers", {})
    rows = []
    for row in record["signals"]:
        if row["score"] > manifest["rule"]["minimum_laggard_score"]:
            continue
        symbol = row["ticker"]
        features = model_features(row, record, fit["sectors"])
        eligible = model is not None and features is not None
        net, downside = None, None
        if eligible:
            x = np.asarray(features)[model["columns"]]
            net = float(model["intercept"] + ((x - model["center"]) / model["scale"]) @ model["weights"] - cost)
            downside = net + model["downside_adjustment"]
        rows.append({"ticker": symbol, "score": row["score"], "sector": row["sector"],
                     "expected_excess": net, "downside": downside, "events": issuers.get(symbol, {}).get("events"),
                     "decision": ("candidate" if net > 0 else "nonpositive_payoff") if eligible else
                     ("missing_context" if features is None else "insufficient_training"),
                     "reversal_return": row["reversal_return"]})
    return sorted(rows, key=lambda row: (row["expected_excess"] is None, -(row["expected_excess"] or 0), row["ticker"]))
