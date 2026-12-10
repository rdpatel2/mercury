"""Capture a Yahoo market session and experimental paper decisions without opening a study."""

from datetime import datetime, timezone
import fcntl

from api import EXPERIMENTAL_RUNS, _load_pair_prices, get_pilot_universe
from quant_engine.experimental_paper import capture
from quant_engine.research import calendar, last_completed_session


def main():
    now = datetime.now(timezone.utc)
    session = last_completed_session(now)
    if now >= calendar().session_open(calendar().next_session(session)):
        return
    day = session.date().isoformat()
    EXPERIMENTAL_RUNS.mkdir(parents=True, exist_ok=True)
    with (EXPERIMENTAL_RUNS / "capture.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if (EXPERIMENTAL_RUNS / "sessions" / f"{day}.json").is_file():
            return
        members = get_pilot_universe()["members"]
        bars, provenance, _, _ = _load_pair_prices("yahoo", members, None, include_benchmark=True)
        record = capture(EXPERIMENTAL_RUNS, bars, members, provenance, session)
        print(f'{day}: {record["covered_stocks"]}/{record["stocks"]} stocks; '
              f'{record["funnel"]["buy_stocks"]} experimental BUY stocks', flush=True)


if __name__ == "__main__":
    main()
