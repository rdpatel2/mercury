from datetime import date, datetime, timezone
import json
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd

from quant_engine.miniverses import DEMO_SECTORS, demo_miniverse, sector_members
from quant_engine.experimental import experimental_screen
from quant_engine.experimental_paper import capture as capture_experiment
from quant_engine.pair_backtest import backtest_pairs
from quant_engine.pair_evidence import add_pair_evidence
from quant_engine.pair_forward import (
    capture_day, evaluate_prospective, freeze_study, load_days, method_digest,
    promotion_status, save_day, session_for_capture,
)
from quant_engine.pair_live import current_decisions
from quant_engine.pair_portfolio import RISK_LIMITS
from quant_engine.pair_power import DURATION, FLOORS, development_sample, power_plan
from quant_engine.pair_validation import (
    BLOCK_SESSIONS, BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, COST_SCENARIOS_BPS, RULE,
    chronological_folds, code_digest, evaluate_fold, write_once,
)
from quant_engine.pairs import ROUND_TRIP_COST, PairDemoProvider, screen_pairs
from quant_engine.providers import DemoProvider, YahooProvider, load_snapshot, read_frozen_bars
from quant_engine.research import HORIZONS, calendar, explore, last_completed_session
from quant_engine.universe import PILOT_PATH, SECTOR_BENCHMARKS
from quant_engine.universe_ledger import capture_latest, read_manifest
from quant_engine.universe_payoff import fit_payoff, rank_payoff
from quant_engine.universe_study import freeze_study as freeze_universe_study, review_study as review_universe_study, study_status
from quant_engine.universe_replay import demo_ledger, replay_universe
from quant_engine.universe_divergence import explore_universe, synthetic_universe

app = FastAPI(title="Market Anomaly Explorer")
app.add_middleware(
    CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"], allow_headers=["*"],
)
DATABASE = Path(__file__).resolve().parents[1] / "data" / "prices.sqlite"
VALIDATION_RUNS = DATABASE.parent / "validation-runs"
FORWARD_RUNS = DATABASE.parent / "pair-forward"
UNIVERSE_LEDGER = DATABASE.parent / "universe-ledger"
UNIVERSE_STUDIES = DATABASE.parent / "universe-studies"
EXPERIMENTAL_RUNS = DATABASE.parent / "experimental"
SECTOR_ETFS = tuple(SECTOR_BENCHMARKS.values())


def _completed_bars(snapshot):
    checked_at = datetime.fromisoformat(snapshot.provenance["checked_at"])
    return snapshot.bars.loc[:last_completed_session(checked_at)]


@app.get("/v1/universe")
def get_pilot_universe():
    try:
        return json.loads(PILOT_PATH.read_text())
    except FileNotFoundError as exc:
        raise HTTPException(404, "The pilot universe has not been frozen yet.") from exc


def pilot_sector(ticker):
    try:
        manifest = json.loads(PILOT_PATH.read_text())
    except FileNotFoundError:
        return None
    return next((member["sector_benchmark"] for member in manifest["members"]
                 if member["ticker"] == ticker), None)


def _load_pair_prices(source, members, as_of, *, include_benchmark=False):
    if len(members) < 2:
        raise HTTPException(422, "The pilot universe needs at least two stocks")
    provider = YahooProvider() if source == "yahoo" else PairDemoProvider(members)
    latest = last_completed_session(datetime.now(timezone.utc))
    refresh_after = calendar().session_close(latest) if source == "yahoo" else None
    bars, provenance, unavailable = {}, {}, []
    symbols = [member["ticker"] for member in members]
    for symbol in symbols + (["SPY"] if include_benchmark else []):
        try:
            snapshot = load_snapshot(provider, symbol, DATABASE, refresh_after=refresh_after)
        except (OSError, RuntimeError, ValueError):
            unavailable.append(symbol)
            continue
        bars[symbol] = _completed_bars(snapshot)
        provenance[symbol] = snapshot.provenance
    pilot_frames = [bars[symbol] for symbol in symbols if symbol in bars and not bars[symbol].empty]
    if not pilot_frames:
        raise HTTPException(503, "No pilot price histories are available")
    if source == "demo":
        latest = max(frame.index.max() for frame in pilot_frames)
    cutoff = min(pd.Timestamp(as_of), latest) if as_of else latest
    return bars, provenance, unavailable, cutoff


def _experimental_record(day=None):
    folder = EXPERIMENTAL_RUNS / "sessions"
    path = folder / (day.isoformat() + ".json") if day else max(folder.glob("*.json"), default=None)
    if path is None or not path.is_file():
        raise HTTPException(404, "No experimental snapshot has been captured for this session")
    return json.loads(path.read_text())


@app.get("/v1/pairs/experimental")
def get_experimental_research():
    result = _experimental_record()
    now = datetime.now(timezone.utc)
    session = pd.Timestamp(result["session"])
    result["entry_window_open"] = (
        session == last_completed_session(now) and now < calendar().session_open(calendar().next_session(session))
    )
    history = []
    for path in sorted((EXPERIMENTAL_RUNS / "sessions").glob("*.json"), reverse=True)[:60]:
        if path.stem == result["session"]:
            continue
        day = json.loads(path.read_text())
        if day["paper"]["fills"]:
            history.append({"session": day["session"], "fills": day["paper"]["fills"]})
    result["paper_history"] = history
    return result


@app.get("/v1/pairs/experimental/inspect")
def inspect_experimental_pair(left: str, right: str, day: date | None = None):
    record = _experimental_record(day)
    symbols = {left.upper(), right.upper()}
    members = [member for member in record["universe"] if member["ticker"] in symbols]
    if len(members) != 2:
        raise HTTPException(422, "Select two different stocks from the recorded universe")
    use_pool = record["model"] == "pair-analog-pool-v2"
    bars = _frozen_price_frames({
        ticker: row for ticker, row in record["provenance"].items() if use_pool or ticker in symbols | {"SPY"}
    })
    session = pd.Timestamp(record["session"])
    try:
        return experimental_screen(bars, record["universe"] if use_pool else members, session,
                                   fresh=False, requested_pair=tuple(symbols), use_pool=use_pool)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/v1/pairs/experimental/diagnostics")
def get_experimental_diagnostics():
    root = EXPERIMENTAL_RUNS / "research"
    path = max(root.glob("development-v*.json"), default=root / "development-v2.json")
    if not path.is_file():
        raise HTTPException(404, "No completed development diagnostics")
    return json.loads(path.read_text())


@app.get("/v1/pairs")
def get_pair_screen(
    as_of: date | None = None,
    source: Literal["yahoo", "demo"] = "yahoo",
    lookback: int = Query(120, ge=20, le=504),
    min_correlation: float = Query(0.7, ge=0, le=1, allow_inf_nan=False),
    min_z: float = Query(2.0, gt=0, allow_inf_nan=False),
    horizon: int = 5,
    limit: int = Query(30, ge=1, le=100),
    include_evidence: bool = False,
):
    if horizon not in HORIZONS:
        raise HTTPException(422, "Horizon must be 1, 5, 10, or 20 sessions")
    manifest = get_pilot_universe()
    bars, provenance, unavailable, latest = _load_pair_prices(
        source, manifest["members"], None, include_benchmark=include_evidence,
    )
    cutoff = min(pd.Timestamp(as_of), latest) if as_of else latest
    try:
        result = screen_pairs(
            bars, manifest["members"], cutoff, lookback=lookback, min_correlation=min_correlation,
            min_z=min_z, horizon=horizon, limit=limit,
        )
        if include_evidence:
            add_pair_evidence(bars, manifest["members"], result, latest)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    used = {candidate[key] for candidate in result["pairs"] for key in ("left", "right")}
    if include_evidence and result["pairs"] and "SPY" in provenance:
        used.add("SPY")
    return dict(result, source=source, holdings_date=manifest["holdings_date"],
                survivor_biased=source == "yahoo", unavailable_tickers=unavailable,
                provenance={symbol: provenance[symbol] for symbol in sorted(used)})


@app.get("/v1/universe/divergence")
def get_universe_divergence(
    as_of: date | None = None,
    source: Literal["yahoo", "demo"] = "demo",
    ticker: str | None = Query(None, pattern=r"^[A-Za-z0-9.\-]{1,10}$"),
    sector: str | None = Query(None, min_length=1, max_length=64),
):
    try:
        if source == "demo":
            choices = DEMO_SECTORS
            bars, members = demo_miniverse(sector) if sector else synthetic_universe()
            latest = max(frame.index.max() for frame in bars.values())
            cutoff = min(pd.Timestamp(as_of), latest) if as_of else latest
            holdings_date, provenance = None, {}
        else:
            manifest = get_pilot_universe()
            members, holdings_date = manifest["members"], manifest["holdings_date"]
            choices = sorted({m["sector"] for m in members})
            if sector:
                members = sector_members(manifest, sector, PILOT_PATH.with_name("itot-holdings.csv"))
            bars, provenance, _, cutoff = _load_pair_prices(source, members, as_of)
        report = explore_universe(bars, members, cutoff, ticker.upper() if ticker else None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return dict(report, source=source, holdings_date=holdings_date, provenance=provenance,
                sector=sector, sector_choices=choices)


@app.post("/v1/universe/ledger")
def record_universe_session():
    try:
        manifest = read_manifest(UNIVERSE_LEDGER)
        record = capture_latest(UNIVERSE_LEDGER, manifest or get_pilot_universe(), DATABASE)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"session": record["session"], "observed_at": record["observed_at"],
            "eligible": len(record["signals"]), "excluded": record["excluded"]}


@app.get("/v1/universe/ledger")
def get_universe_ledger():
    manifest = read_manifest(UNIVERSE_LEDGER)
    days = load_days(UNIVERSE_LEDGER)
    return {"holdings_date": manifest["holdings_date"] if manifest else None,
            "members": len(manifest["members"]) if manifest else 0,
            "sessions": [{"session": row["session"], "observed_at": row["observed_at"],
                          "eligible": len(row["signals"]), "excluded": len(row["excluded"])}
                         for row in reversed(list(days.values()))]}


@app.get("/v1/universe/ledger/{session}")
def get_universe_capture(session: date):
    path = UNIVERSE_LEDGER / "sessions" / f"{session.isoformat()}.json"
    if not path.is_file():
        raise HTTPException(404, "No capture exists for this session.")
    return json.loads(path.read_text())


@app.get("/v1/universe/replay")
def get_universe_replay(
    source: Literal["yahoo", "demo"] = "yahoo",
    start: date | None = None,
    end: date | None = None,
    cost_bps: float = Query(ROUND_TRIP_COST * 10_000, ge=0, lt=10_000, allow_inf_nan=False),
):
    if source == "demo":
        manifest, days = demo_ledger()
    else:
        manifest, days = read_manifest(UNIVERSE_LEDGER), load_days(UNIVERSE_LEDGER)
    if not manifest or not days:
        raise HTTPException(404, "Capture a completed session before replaying the local ledger.")
    first, last = min(days), max(days)
    start_day = start.isoformat() if start else first
    end_day = end.isoformat() if end else last
    if start_day < first or end_day > last or start_day > end_day:
        raise HTTPException(422, f"Choose a replay range within {first} through {last}.")
    if len(calendar().sessions_in_range(start_day, end_day)) == 0:
        raise HTTPException(422, "Choose a range with at least one exchange session.")
    return replay_universe(manifest, days, start_day, end_day, cost_bps / 10_000)


@app.get("/v1/universe/edge")
def get_universe_edge(source: Literal["demo", "yahoo"] = "yahoo"):
    manifest, days = demo_ledger(edge=True) if source == "demo" else (read_manifest(UNIVERSE_LEDGER), load_days(UNIVERSE_LEDGER))
    session = max(days, default=None)
    if not manifest or not session:
        return {"source": source, "session": None, "coverage": 0, "eligible": 0,
                "catalyst_status": None, "evidence": None, "model_ready": False, "ranking": []}
    record = days[session]
    model = fit_payoff(manifest, days, session)
    catalysts = record.get("catalysts", {})
    return {"source": source, "session": session, "coverage": len(catalysts.get("issuers", {})),
            "eligible": len(record["signals"]), "catalyst_status": catalysts.get("status", "unrecorded"),
            "evidence": model["evidence"], "model_ready": model["models"] is not None,
            "ranking": rank_payoff(model, manifest, record, manifest["rule"]["round_trip_cost"])}


@app.get("/v1/universe/study")
def get_universe_study():
    return study_status(UNIVERSE_STUDIES, load_days(UNIVERSE_LEDGER), datetime.now(timezone.utc))


@app.post("/v1/universe/study")
def start_universe_study():
    try:
        return freeze_universe_study(UNIVERSE_STUDIES, read_manifest(UNIVERSE_LEDGER),
                                     load_days(UNIVERSE_LEDGER), datetime.now(timezone.utc))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/universe/study/review")
def finish_universe_study():
    try:
        return review_universe_study(UNIVERSE_STUDIES, read_manifest(UNIVERSE_LEDGER),
                                     load_days(UNIVERSE_LEDGER), datetime.now(timezone.utc))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/v1/pairs/backtest")
def get_pair_backtest(
    start: date | None = None,
    end: date | None = None,
    source: Literal["yahoo", "demo"] = "yahoo",
    lookback: int = Query(120, ge=20, le=504),
    min_correlation: float = Query(0.7, ge=0, le=1, allow_inf_nan=False),
    min_z: float = Query(2.0, gt=0, allow_inf_nan=False),
    cost_bps: float = Query(ROUND_TRIP_COST * 10_000, ge=0, lt=10_000, allow_inf_nan=False),
):
    if start is not None and end is not None and start > end:
        raise HTTPException(422, "The start date must be on or before the end date")
    manifest = get_pilot_universe()
    bars, provenance, unavailable, cutoff = _load_pair_prices(
        source, manifest["members"], end, include_benchmark=True,
    )
    first = pd.Timestamp(start) if start else cutoff - pd.DateOffset(years=1)
    try:
        result = backtest_pairs(
            bars, manifest["members"], first, cutoff, lookback=lookback,
            min_correlation=min_correlation, min_z=min_z, cost=cost_bps / 10_000,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return dict(result, source=source, holdings_date=manifest["holdings_date"],
                survivor_biased=source == "yahoo", unavailable_tickers=unavailable,
                provenance=provenance)


@app.get("/v1/pairs/dashboard")
def get_pair_dashboard(
    source: Literal["yahoo", "demo"] = "yahoo",
    start: date | None = None,
    lookback: int = Query(120, ge=20, le=504),
    min_correlation: float = Query(0.7, ge=0, le=1, allow_inf_nan=False),
    min_z: float = Query(2.0, gt=0, allow_inf_nan=False),
    cost_bps: float = Query(ROUND_TRIP_COST * 10_000, ge=0, lt=10_000, allow_inf_nan=False),
):
    manifest = get_pilot_universe()
    members = manifest["members"]
    bars, provenance, unavailable, cutoff = _load_pair_prices(source, members, None, include_benchmark=True)
    settings = dict(lookback=lookback, min_correlation=min_correlation, min_z=min_z)
    try:
        current = screen_pairs(bars, members, cutoff, horizon=5, **settings)
        current_status = None
    except ValueError as exc:
        current = None
        current_status = str(exc)
    candidates = current["pairs"] if current is not None else []
    evidence_keys = [(pair["left"], pair["right"], pair["laggard"]) for pair in candidates]
    first = pd.Timestamp(start) if start else cutoff - pd.DateOffset(years=1)
    try:
        history = backtest_pairs(bars, members, first, cutoff, cost=cost_bps / 10_000,
                                 evidence_pairs=evidence_keys, **settings)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    evidence = {(row["left"], row["right"], row["laggard"]): row for row in history.pop("pair_evidence")}
    for pair, key in zip(candidates, evidence_keys, strict=True):
        pair["directional_evidence"] = evidence[key]
    live = {"validated": False, "status": "validation_pending", "buy_signals": [], "sell_signals": [],
            "scheduled_exits": []}
    active = FORWARD_RUNS / f"active-{method_digest()}.json"
    if source == "yahoo" and active.is_file():
        index = json.loads(active.read_text())
        try:
            candidate_live = pair_live_status(UUID(index["study_id"]))
        except HTTPException:
            pass  # Exploratory screen remains available when no strategy has passed promotion.
        else:
            if settings == {key: RULE[key] for key in settings} and cost_bps / 10_000 == RULE["cost"]:
                live = candidate_live
    return {
        "as_of": history["through"], "source": source, "holdings_date": manifest["holdings_date"],
        "survivor_biased": source == "yahoo", "validated": live["validated"],
        "buy_signals": live["buy_signals"], "buy_status": live["status"],
        "sell_signals": live["sell_signals"], "scheduled_exits": live["scheduled_exits"],
        "candidates": candidates, "current_status": current_status,
        "eligible_stocks": current["eligible_stocks"] if current is not None else 0,
        "qualified_pairs": current["qualified_pairs"] if current is not None else 0,
        "unavailable_tickers": unavailable, "provenance": provenance, "history": history,
    }


def _validation_records(run_id):
    folder = VALIDATION_RUNS / str(run_id)
    try:
        report = json.loads((folder / "prepared.json").read_text())
    except FileNotFoundError as exc:
        raise HTTPException(404, "No experiment with this run ID") from exc
    test_path = folder / "test.json"
    if test_path.is_file():
        report["held_out"] = json.loads(test_path.read_text())
    return report, test_path


@app.post("/v1/pairs/validation")
def prepare_pair_validation(
    source: Literal["yahoo", "demo"] = "yahoo",
    start: date | None = None,
    validation_start: date | None = None,
    test_start: date | None = None,
    end: date | None = None,
):
    manifest = get_pilot_universe()
    members = manifest["members"]
    bars, provenance, unavailable, cutoff = _load_pair_prices(source, members, end, include_benchmark=True)
    try:
        folds = chronological_folds(
            pd.Timestamp(start) if start else cutoff - pd.DateOffset(years=3),
            pd.Timestamp(validation_start) if validation_start else cutoff - pd.DateOffset(years=2),
            pd.Timestamp(test_start) if test_start else cutoff - pd.DateOffset(years=1),
            cutoff,
        )
        diagnostics = {key: evaluate_fold(bars, members, folds[key], RULE)
                       for key in ("development", "validation")}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    run_id = str(uuid4())
    report = {
        "run_id": run_id, "frozen_at": datetime.now(timezone.utc).isoformat(), "source": source,
        "survivor_biased": source == "yahoo", "eligible_for_buy_validation": False,
        "rule": RULE, "folds": folds, "diagnostics": diagnostics, "held_out": None,
        "hold_sessions": 5, "cost_scenarios_bps": COST_SCENARIOS_BPS,
        "bootstrap": {"block_sessions": BLOCK_SESSIONS, "draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED},
        "code_digest": code_digest(), "holdings_date": manifest["holdings_date"], "members": members,
        "unavailable_tickers": unavailable, "provenance": provenance,
    }
    write_once(VALIDATION_RUNS / run_id / "prepared.json", report)
    return report


@app.get("/v1/pairs/validation/{run_id}")
def get_pair_validation(run_id: UUID):
    report, _ = _validation_records(run_id)
    return report


@app.post("/v1/pairs/validation/{run_id}/test")
def reveal_pair_validation(run_id: UUID):
    report, path = _validation_records(run_id)
    if report["held_out"] is not None:
        return report
    if report["code_digest"] != code_digest():
        raise HTTPException(409, "The validation code changed since this run was frozen. Prepare a new run.")
    try:
        bars = {
            ticker: read_frozen_bars(DATABASE, snapshot).loc[
                :last_completed_session(datetime.fromisoformat(snapshot["checked_at"]))
            ]
            for ticker, snapshot in report["provenance"].items()
        }
        results = evaluate_fold(bars, report["members"], report["folds"]["test"], report["rule"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    held_out = {**results, "revealed_at": datetime.now(timezone.utc).isoformat()}
    try:
        write_once(path, held_out)
    except FileExistsError:
        held_out = json.loads(path.read_text())
    return {**report, "held_out": held_out}


def _frozen_price_frames(provenance):
    return {ticker: read_frozen_bars(DATABASE, snapshot).loc[
                :last_completed_session(datetime.fromisoformat(snapshot["checked_at"]))]
            for ticker, snapshot in provenance.items()}


def _read_forward(path, message):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError as exc:
        raise HTTPException(404, message) from exc


def _forward_study(study_id):
    folder = FORWARD_RUNS / str(study_id)
    return folder, _read_forward(folder / "study.json", "Prospective study not found")


@app.post("/v1/pairs/forward/power")
def plan_pair_forward(run_id: UUID):
    run, _ = _validation_records(run_id)
    if run["source"] != "yahoo":
        raise HTTPException(422, "Select a frozen Yahoo development run for power planning")
    members = get_pilot_universe()["members"]
    if run["members"] != members:
        raise HTTPException(409, "The power sample must use the same frozen pilot universe")
    fold = run["folds"]["development"]
    try:
        bars = _frozen_price_frames(run["provenance"])
        values, counts = development_sample(bars, members, pd.Timestamp(fold["start"]), pd.Timestamp(fold["end"]))
        power = power_plan(values, counts)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    plan_id = str(uuid4())
    report = {
        "plan_id": plan_id, "run_id": str(run_id), "development": fold,
        "method_digest": method_digest(), "holdings_date": run["holdings_date"],
        "members": members, "power": power,
    }
    write_once(FORWARD_RUNS / "plans" / f"{plan_id}.json", report)
    return report


@app.post("/v1/pairs/forward/start")
def start_pair_forward(plan_id: UUID):
    plan = _read_forward(FORWARD_RUNS / "plans" / f"{plan_id}.json", "Power plan not found")
    active = FORWARD_RUNS / f"active-{method_digest()}.json"
    if active.is_file():
        existing = json.loads(active.read_text())
        raise HTTPException(409, "This method already has a frozen prospective study: " + existing["study_id"])
    if plan["method_digest"] != method_digest() or plan["members"] != get_pilot_universe()["members"]:
        raise HTTPException(409, "The method or pilot changed. Prepare a new power plan.")
    power = plan["power"]
    if power["required"] is None or power["power_at_planned_sessions"] < power["target_power"]:
        raise HTTPException(422, "Formal studies require a power plan that meets the frozen 80% target")
    sample = power["required"] or FLOORS
    policy = {
        "power": power, "min_predictions": sample["predictions"], "min_clusters": sample["clusters"],
        "minimum_net_lower_bound": 0, "minimum_edge_lower_bound": 0,
        "minimum_exit_edge_lower_bound": 0, "minimum_spy_edge_lower_bound": 0,
        "maximum_drawdown": 0.15, "risk_limits": RISK_LIMITS,
        "entry": "next_open", "early_exit": "negative_to_nonnegative_dynamic_gap",
        "scheduled_exit": "five_sessions_after_entry_open",
        "baseline": "worst_five_session_return_in_same_pilot_subject_to_same_capital_constraints",
        "event_cluster_sessions": HORIZONS[1], "bootstrap": {"block_sessions": BLOCK_SESSIONS, "draws": BOOTSTRAP_DRAWS,
                                                                "seed": BOOTSTRAP_SEED},
        "max_promotion_reviews": 1,
    }
    now = datetime.now(timezone.utc)
    study_id = str(uuid4())
    study = freeze_study(plan["members"], plan["holdings_date"], now, DURATION, sample["dates"], policy)
    study.update(study_id=study_id, plan_id=str(plan_id), source="yahoo")
    folder = FORWARD_RUNS / study_id
    write_once(folder / "study.json", study)
    try:
        write_once(active, {"study_id": study_id})
    except FileExistsError as exc:
        raise HTTPException(409, "Another study was frozen for this method") from exc
    return study


@app.get("/v1/pairs/forward/active")
def active_pair_forward():
    index = _read_forward(FORWARD_RUNS / f"active-{method_digest()}.json", "No active prospective study")
    return pair_forward_status(UUID(index["study_id"]))


@app.get("/v1/pairs/forward/{study_id}")
def pair_forward_status(study_id: UUID):
    folder, study = _forward_study(study_id)
    days = load_days(folder)
    review = json.loads((folder / "review.json").read_text()) if (folder / "review.json").is_file() else None
    return {"study": study, "captured": len(days), "last_capture": max(days, default=None),
            "signals_recorded": sum(len(day["candidates"]) for day in days.values()), "review": review}


@app.post("/v1/pairs/forward/{study_id}/capture")
def record_pair_forward(study_id: UUID):
    folder, study = _forward_study(study_id)
    if study["method_digest"] != method_digest():
        raise HTTPException(409, "The implementation changed after this study was frozen")
    try:
        session = session_for_capture(study, datetime.now(timezone.utc))
        days = load_days(folder)
        key = session.date().isoformat()
        if key in days:
            return pair_forward_status(study_id)
        bars, provenance, _, _ = _load_pair_prices("yahoo", study["members"], None, include_benchmark=True)
        record = capture_day(study, bars, provenance, datetime.now(timezone.utc), days)
        if record["ineligible"]:
            raise ValueError("Complete daily evidence is not available yet for: " + ", ".join(record["ineligible"]))
        save_day(folder, record)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return pair_forward_status(study_id)


@app.post("/v1/pairs/forward/{study_id}/review")
def review_pair_forward(study_id: UUID):
    folder, study = _forward_study(study_id)
    path = folder / "review.json"
    if path.is_file():
        return pair_forward_status(study_id)
    if study["method_digest"] != method_digest():
        raise HTTPException(409, "The implementation changed after this study was frozen")
    now = datetime.now(timezone.utc)
    last = pd.Timestamp(study["observation_end"])
    days = load_days(folder)
    if now < calendar().session_close(last) or (
            study["observation_end"] not in days and now < calendar().session_open(calendar().next_session(last))):
        raise HTTPException(409, "The one-time review opens after the observation period and last exit mature")
    result = evaluate_prospective(study, days, now)
    review = {"reviewed_at": now.isoformat(), "result": result, **promotion_status(study, result)}
    try:
        write_once(path, review)
    except FileExistsError:
        pass
    return pair_forward_status(study_id)


def _live_state(folder, study):
    cash = study["policy"]["risk_limits"]["initial_capital"]
    positions = {}
    half_cost = study["rule"]["cost"] / 2
    for path in sorted((folder / "positions").glob("*.json")):
        position = json.loads(path.read_text())
        principal = position["quantity"] * position["entry_price"]
        cash -= principal * (1 + half_cost)
        close = folder / "closed-positions" / path.name
        if close.is_file():
            fill = json.loads(close.read_text())
            cash += fill["quantity"] * fill["price"] - principal * half_cost + fill["cash_distributions"]
        else:
            positions[position["ticker"]] = {**position, "position_id": path.stem}
    return positions, cash


def _live_context(study_id):
    folder, study = _forward_study(study_id)
    if study["method_digest"] != method_digest() or not (folder / "review.json").exists():
        raise HTTPException(409, "Live signals require current-method prospective validation")
    review = json.loads((folder / "review.json").read_text())
    if not review["buy_validated"]:
        raise HTTPException(409, "BUY failed prospective promotion")
    return folder, study, review


@app.get("/v1/pairs/forward/{study_id}/live")
def pair_live_status(study_id: UUID):
    folder, study, review = _live_context(study_id)
    days = load_days(folder / "live")
    positions, cash = _live_state(folder, study)
    return {**current_decisions(study, review, days, positions, cash, datetime.now(timezone.utc)),
            "tracked_positions": list(positions.values()), "tracked_cash": cash}


@app.post("/v1/pairs/forward/{study_id}/live")
def record_pair_live(study_id: UUID):
    folder, study, review = _live_context(study_id)
    now = datetime.now(timezone.utc)
    day = last_completed_session(now).date().isoformat()
    live = folder / "live"
    prior = load_days(live)
    if day not in prior:
        capture_settings = {**study, "start": day, "end": day, "observation_end": day}
        try:
            session_for_capture(capture_settings, now)
            bars, provenance, _, _ = _load_pair_prices("yahoo", study["members"], None, include_benchmark=True)
            now = datetime.now(timezone.utc)
            record = capture_day(capture_settings, bars, provenance, now, prior)
            if record["ineligible"]:
                raise ValueError("Complete daily evidence is not available yet")
            positions, cash = _live_state(folder, study)
            record["decisions"] = current_decisions(study, review, {**prior, day: record}, positions, cash, now)
            save_day(live, record)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
    return pair_live_status(study_id)


@app.post("/v1/pairs/forward/{study_id}/positions/open")
def confirm_pair_position(
    study_id: UUID, signal_date: date, fill_date: date, ticker: str,
    quantity: float = Query(gt=0, allow_inf_nan=False), price: float = Query(gt=0, allow_inf_nan=False),
):
    folder, study, _ = _live_context(study_id)
    day = signal_date.isoformat()
    record = _read_forward(folder / "live" / "sessions" / f"{day}.json", "No frozen BUY exists on this date")
    signal = next((row for row in record["decisions"]["buy_signals"] if row["ticker"] == ticker.upper()), None)
    if signal is None:
        raise HTTPException(422, "The stock has no validated BUY for that session")
    paid = quantity * price
    if (fill_date.isoformat() != signal["entry_session"]
            or datetime.now(timezone.utc) < calendar().session_open(signal["entry_session"])
            or paid > signal["maximum_notional"]):
        raise HTTPException(422, "The confirmed fill must occur on the scheduled entry and fit its authorized size")
    existing, cash = _live_state(folder, study)
    if signal["ticker"] in existing or len(existing) >= RISK_LIMITS["maximum_positions"] or paid * (
            1 + study["rule"]["cost"] / 2) > cash:
        raise HTTPException(409, "This stock or its allocation is already represented in tracked positions")
    position = {**signal, "quantity": quantity, "entry_price": price,
                "recorded_at": datetime.now(timezone.utc).isoformat()}
    try:
        write_once(folder / "positions" / f"{day}-{signal['ticker']}.json", position)
    except FileExistsError as exc:
        raise HTTPException(409, "A fill was already recorded for this signal") from exc
    return pair_live_status(study_id)


@app.post("/v1/pairs/forward/{study_id}/positions/close")
def close_pair_position(
    study_id: UUID, signal_date: date, ticker: str = Query(pattern=r"^[A-Za-z.\-]{1,10}$"),
    quantity: float = Query(gt=0, allow_inf_nan=False),
    price: float = Query(gt=0, allow_inf_nan=False),
    cash_distributions: float = Query(0, ge=0, allow_inf_nan=False),
):
    folder, _, _ = _live_context(study_id)
    filename = f"{signal_date.isoformat()}-{ticker.upper()}.json"
    position = _read_forward(folder / "positions" / filename, "No tracked fill for this stock and date")
    days = load_days(folder / "live")
    shares = position["quantity"]
    for day, record in days.items():
        if day > position["entry_session"]:
            shares *= record["quotes"][position["ticker"]]["split"] or 1
    if abs(shares - quantity) > max(1e-6, shares * 1e-8):
        raise HTTPException(422, "Record the full tracked position, adjusted for captured splits")
    try:
        write_once(folder / "closed-positions" / filename, {
            "quantity": quantity, "price": price, "cash_distributions": cash_distributions,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        })
    except FileExistsError as exc:
        raise HTTPException(409, "The tracked position is already closed") from exc
    return pair_live_status(study_id)


@app.get("/v1/explore")
def get_exploration(
    ticker: str = Query("AAPL", pattern=r"^[A-Za-z.\-]{1,10}$"),
    as_of: date | None = None,
    horizon: int = 5,
    k: int = Query(30, ge=1, le=100),
    max_distance: float | None = Query(None, gt=0, allow_inf_nan=False),
    lookback_sessions: int | None = Query(None, ge=1),
    environment_weight: float = Query(0.4, gt=0, lt=1),
    mode: Literal["exploratory", "strict", "hindsight"] = "exploratory",
    source: Literal["yahoo", "demo"] = "yahoo",
    sector: str | None = None,
):
    if mode == "strict":
        raise HTTPException(409, "Strict replay requires verified historical availability and revisions. No eligible source is configured.")
    if sector is not None and sector not in (*SECTOR_ETFS, "none"):
        raise HTTPException(422, "Select one of the supported sector ETFs")
    ticker = ticker.upper()
    automatic_sector = pilot_sector(ticker) if sector is None and source == "yahoo" else None
    if sector is None:
        sector = automatic_sector
    elif sector == "none":
        sector = None
    provider = YahooProvider() if source == "yahoo" else DemoProvider()
    exchange = calendar()

    latest = last_completed_session(datetime.now(timezone.utc))
    refresh_after = exchange.session_close(latest) if source == "yahoo" else None
    try:
        snapshots = {
            symbol: load_snapshot(provider, symbol, DATABASE, refresh_after=refresh_after)
            for symbol in dict.fromkeys([ticker, "SPY"] + ([sector] if sector else []))
        }
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(503, str(exc)) from exc

    # A cached response fetched before the close may contain a partial daily bar.
    bars = {
        symbol: _completed_bars(snapshot)
        for symbol, snapshot in snapshots.items()
    }
    if any(frame.empty for frame in bars.values()):
        raise HTTPException(503, "No completed daily session is available")
    try:
        result = explore(
            bars[ticker], bars["SPY"], as_of.isoformat() if as_of else None,
            horizon, k, max_distance, environment_weight=environment_weight,
            hindsight=mode == "hindsight", sector=bars.get(sector),
            lookback_sessions=lookback_sessions,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    stale = source == "yahoo" and (any(s.fallback for s in snapshots.values()) or
                                  any(bars[s].index.max() < latest for s in (ticker, "SPY")))
    return dict(ticker=ticker, benchmark="SPY", sector_benchmark=sector,
                sector_benchmark_source="current_pilot_membership" if automatic_sector else
                "user_selected" if sector else None,
                data_status="stale" if stale else source,
                provenance={key: snapshot.provenance for key, snapshot in snapshots.items()},
                parameters=dict(k=k, max_distance=max_distance, environment_weight=environment_weight,
                                lookback_sessions=lookback_sessions),
                **result)
