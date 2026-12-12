# Universe Edge Lab

Open **Research tools → Test ideas → Universe Edge Lab**. The live view reads the latest saved Yahoo session. The simulated example uses planted market moves and filing labels to exercise the ranking with a populated ledger.

## Capture filing context

`MERCURY_SEC_USER_AGENT` is the name and email you use for EDGAR requests. Set it in the process that starts the API or runs the capture script. [SEC EDGAR access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

```bash
MERCURY_SEC_USER_AGENT='Your Name your-email@example.com' \
  PYTHONPATH=backend .venv/bin/python scripts/capture_universe_session.py
```

For each issuer, Mercury records selected 8-K and 8-K/A filings in EDGAR's submissions feed whose acceptance times fall after the previous exchange close and at or before the issuer’s lookup. The snapshot records the lookup time, accession, item codes, and source link. Item 2.02 represents earnings. Other included items cover material agreements, acquisitions, impairments, auditor and leadership changes, and Regulation FD disclosures. Issuer lookup uses the SEC ticker directory at capture time. [EDGAR submissions API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [Form 8-K instructions](https://www.sec.gov/files/form8-k.pdf)

Missing configuration, unavailable issuer data, or incomplete filing metadata produce unknown coverage. A successful lookup can report zero selected filings. The feed covers filings observed by the capture process. It can miss other channels such as press releases, upcoming events, and guidance published outside the selected items. The first daily capture stays intact, including any unknown filing coverage. Existing records remain available in Universe replay.

## Rank by expected payoff

The app collects the signed divergence, five-session return, adjusted overnight return, relative volume, and observed filing indicators. A ridge regression pools eligible laggards across sectors, with sector coefficients shrunk toward the pooled estimate. Training uses up to 252 exchange sessions and only trades whose next-open, five-session outcome and sector ETF reference are already recorded. The target is the stock’s gross return above the sector ETF. The estimate then subtracts modeled round-trip cost.

The last ten eligible training signal dates are reserved for downside calibration. Fitting trades must exit before the first calibration date. Readiness requires 20 fitting dates, 40 fitting observations, five fitting observations with selected filings, and 20 calibration observations. The downside estimate shifts the expected payoff by the 20th percentile of calibration errors. Estimates are withheld when inputs or training evidence are insufficient. Only positive estimated excess is marked as a candidate.

## Freeze and review

The paper study uses captured Yahoo sessions. Freezing persists the ledger identity, both fitted models, the implementation digest, and the test rules before the first test signal. The window is 60 signal sessions plus the six sessions needed for the last five-session open-to-open trade. Original divergence, the price-only payoff model, and the catalyst payoff model each get a matched simple-reversal account under the same replay rules. The two payoff models train on identical filing-covered samples, and price-only fitting omits the filing fields.

The once-only review runs after the observation window is captured. A missed session allows an early review that records the study as incomplete. Normal-cost and double-cost runs use the same payoff selection rule. Passing requires all replay arms to finish, at least 25 catalyst signal dates with closed matched trades, complete ETF references for those trades, a positive lower bound on the daily return advantage over its matched reversal account using a 20-session moving-block bootstrap, and a positive advantage over the sector ETFs. The catalyst account must also beat the two challenger accounts, stay profitable, and meet the existing position limits and 15% drawdown ceiling, alongside its matched reversal account’s drawdown and position-limit checks.

The default costs are modeled, and this is a paper study. The broader universe replay remains accessible during a study. Treat the frozen window as reserved for the preregistered review if you want an independent result.
