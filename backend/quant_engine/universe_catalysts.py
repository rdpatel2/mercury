"""Collect selected EDGAR disclosures as they are observed during a ledger capture."""
from datetime import datetime, timezone
import os
import re
from time import sleep

import httpx


ITEMS = {
    "1.01": "Material agreement", "1.02": "Agreement terminated",
    "2.01": "Acquisition or disposition", "2.02": "Earnings release",
    "2.05": "Exit or disposal costs", "2.06": "Material impairment",
    "4.01": "Auditor change", "4.02": "Financial statements non-reliance",
    "5.02": "Leadership or director change", "7.01": "Regulation FD disclosure",
}


def filing_events(recent, cik, since, through):
    keys = ("form", "items", "accessionNumber", "acceptanceDateTime")
    columns = [recent[k] for k in keys]
    if not columns[0] or len({len(col) for col in columns}) != 1:
        raise ValueError("Incomplete EDGAR submissions")
    events = []
    oldest = through
    for form, items, accession, timestamp in zip(*columns):
        accepted = datetime.fromisoformat(timestamp)
        if accepted.tzinfo is None:
            raise ValueError("EDGAR timestamp has no timezone")
        oldest = min(oldest, accepted)
        if form not in ("8-K", "8-K/A") or not since < accepted <= through:
            continue
        if not isinstance(items, str) or not items.strip():
            raise ValueError("Missing EDGAR item metadata")
        codes = sorted(set(re.findall(r"\b\d+\.\d+\b", items)) & ITEMS.keys())
        if codes:
            events.append({"accession": accession, "accepted_at": accepted.isoformat(),
                           "items": codes, "labels": [ITEMS[code] for code in codes],
                           "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{accession}-index.html"})
    if oldest > since:
        raise ValueError("Recent EDGAR submissions do not cover the full window")
    return sorted(events, key=lambda event: event["accepted_at"], reverse=True)


def capture_catalysts(symbols, since):
    agent = os.environ.get("MERCURY_SEC_USER_AGENT", "").strip()
    if not agent:
        return {"status": "unconfigured", "issuers": {}}
    found, issuers = {}, {}
    with httpx.Client(headers={"User-Agent": agent}, timeout=5) as client:
        try:
            response = client.get("https://www.sec.gov/files/company_tickers.json")
            response.raise_for_status()
            found = {r["ticker"].replace(".", "-"): int(r["cik_str"]) for r in response.json().values()}
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            return {"status": "unavailable", "issuers": {}}
        for ticker in symbols:
            cik = found.get(ticker)
            if not cik:
                continue
            if cik not in issuers:
                sleep(.2)
                try:
                    response = client.get(f"https://data.sec.gov/submissions/CIK{cik:010}.json")
                    response.raise_for_status()
                    checked = datetime.now(timezone.utc)
                    recent = response.json()["filings"]["recent"]
                    issuers[cik] = {"cik": cik, "checked_at": checked.isoformat(),
                                    "events": filing_events(recent, cik, since, checked)}
                except (httpx.HTTPError, ValueError, TypeError, KeyError):
                    issuers[cik] = None
            if issuers[cik] is not None:
                found[ticker] = issuers[cik]
    coverage = {ticker: found[ticker] for ticker in symbols if isinstance(found.get(ticker), dict)}
    return {"status": "complete" if len(coverage) == len(symbols) else "partial", "issuers": coverage}
