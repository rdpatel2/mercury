"""Capture a prospective or validated session without a running browser/API server."""

from contextlib import closing
from datetime import datetime, timezone
import fcntl
import json
from uuid import UUID

from fastapi import HTTPException

from api import FORWARD_RUNS, method_digest, record_pair_forward, record_pair_live
from quant_engine.research import calendar, last_completed_session


def main():
    if not FORWARD_RUNS.is_dir():
        return
    with closing((FORWARD_RUNS / "capture.lock").open("a")) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        active = FORWARD_RUNS / f"active-{method_digest()}.json"
        if not active.is_file():
            return
        study_id = UUID(json.loads(active.read_text())["study_id"])
        folder = FORWARD_RUNS / str(study_id)
        study = json.loads((folder / "study.json").read_text())
        now = datetime.now(timezone.utc)
        session = last_completed_session(now)
        exchange = calendar()
        day = session.date().isoformat()
        if now >= exchange.session_open(exchange.next_session(session)):
            return
        review_path = folder / "review.json"
        if review_path.is_file():
            review = json.loads(review_path.read_text())
            if review["buy_validated"]:
                if not (folder / "live" / "sessions" / f"{day}.json").is_file():
                    record_pair_live(study_id)
        elif study["start"] <= day <= study["observation_end"] and not (
                folder / "sessions" / f"{day}.json").is_file():
            record_pair_forward(study_id)


if __name__ == "__main__":
    try:
        main()
    except HTTPException as exc:
        raise SystemExit(str(exc.detail)) from exc
