# Data feasibility notes

This is an initial audit, not approval for all proposed uses. The local prototype fetched AAPL and SPY daily data through yfinance. A successful fetch does not establish long-term availability, completeness, historical point-in-time correctness, or permission for redistribution.

- [yfinance's own disclaimer](https://github.com/Symbyos/yfinance/blob/main/README.md) describes the library as unofficial and states that Yahoo Finance data is intended for personal use. Verify current provider terms for the intended use before broader deployment.
- Yahoo responses in the prototype do not contain historical publication timestamps or a complete revision history. The adjusted-close factor is applied to the open as an estimate; corporate-action and distribution treatment remains unverified. Consequently all results are exploratory, and strict replay and validated performance reporting are unavailable.
- Stooq is planned only as a secondary validation source. Its current automated access, licensing, adjustment methodology and comparable coverage have not been verified; it is not enabled.
- Historical delisted-security coverage and point-in-time GICS membership remain unverified. A fixed present-day universe is survivor-biased and cannot support market-wide performance claims.
- Next: audit source access and terms directly, record immutable snapshots and availability, validate split/dividend fixtures, and document the universe-selection and membership-snapshot process.

The revised importer records provider, ticker, snapshot digest and ingestion time in a local SQLite database. The session date is the observation date. Provider availability and revision identifiers remain unknown. The digest identifies the fetched content and cannot establish when a provider revision first became available.

A direct request for Stooq's AAPL daily CSV returned a browser verification page in this environment. Automated validation remains disabled. The source check did not establish comparable adjustment conventions or verify redistribution terms.

ITOT's official holdings CSV supplies the candidate list and the published sector labels. The importer maps the fund's `Communication` label to `Communication Services`. It excludes non-equity holdings, rows outside the supported US exchange labels, ambiguous tickers, and securities without a complete 60-session Yahoo pricing window. The manifest records the excluded ticker aliases and pricing gaps. This is a broad fund holdings proxy, with historical survivorship limitations and no independent verification of the published sector classifications.

To compare a Stooq daily CSV downloaded manually, run `PYTHONPATH=backend .venv/bin/python -m quant_engine.source_check AAPL path/to/aapl.us.csv`. The check compares consecutive close-to-close returns on shared exchange sessions and reports gaps and the largest differences. It does not infer that the two providers use equivalent adjustment conventions or verify adjusted-open execution.
