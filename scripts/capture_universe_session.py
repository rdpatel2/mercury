"""Capture the latest completed session for Universe replay."""
import json

from fastapi import HTTPException

from api import record_universe_session


if __name__ == "__main__":
    try:
        record = record_universe_session()
    except HTTPException as exc:
        raise SystemExit(str(exc.detail)) from exc
    print(json.dumps({key: record[key] for key in ("session", "observed_at", "eligible")}))
