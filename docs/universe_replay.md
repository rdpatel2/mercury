# Universe ledger and replay

Open **Research tools → Test ideas → Universe replay**. **Capture latest session** records the last completed exchange session after its close and before the next scheduled open. The command-line entry point uses the same capture code.

```bash
PYTHONPATH=backend .venv/bin/python scripts/capture_universe_session.py
```

## Captured evidence

The first successful capture freezes the full Yahoo pilot membership, holdings date, scoring digest, and replay rules in `data/universe-ledger/ledger.json`. Daily files in `data/universe-ledger/sessions/` record divergence and five-session reversal inputs, eligible stocks and exclusion reasons, quotes and corporate actions, and provider snapshot references. Each session keeps its first successful file. Retrying returns that file. Scoring works from snapshots checked after the session close. All market inputs are sliced through the capture session.

The ledger records observations prospectively. Earlier dates can be replayed only when those records exist. The Yahoo provider’s historical publication times, revisions, delisting coverage, and corporate-action conventions remain unverified. A captured session with incomplete data may have fewer eligible stocks. Once saved, that record remains the evidence for that session. A capture with insufficient coverage for the model fails and can be retried while the window is open.

## Portfolio replay

- The divergence arm ranks eligible stocks with a score at or below −2. The reversal arm chooses the weakest trailing five-session return among eligible stocks in the same sector. A stock can qualify again on a later date when a new position can be funded.
- Both accounts start the chosen date range with $100,000 in cash. Each entry targets 5% of its account equity, with the existing 20-position, 10% per-ticker, and 25% per-sector limits. A matched entry is placed only if both accounts can fund it and both opening quotes are present. Each account may choose the same stock.
- Positions enter at the next session’s saved open and exit at the open five exchange sessions later. The replay uses the originally captured prices and applies subsequent split ratios and cash distributions to held positions. Costs default to 20 basis points of entry principal per completed trade, charged half on each side. Change the cost input to test sensitivity. The cost assumes an opening fill and approximates trading frictions.
- The equity curve marks remaining positions at saved closing prices. The report shows drawdown, limit breaches, and turnover as total entered and exited notional divided by starting capital. A missing session or missing mark for a held position stops both books at their last usable close. An unfinished position appears as open.
- The sector ETF comparison uses matched trade dates and all intervening daily captures for that ETF. The report includes coverage and the average difference across comparable closed trades. The ETF result is a per-trade reference.

**Simulated example** exercises the same replay on 32 synthetic sessions. It creates no Yahoo ledger records. Captured Yahoo results are an exploratory portfolio comparison. The work to establish an edge requires more forward observations and a sealed review.
