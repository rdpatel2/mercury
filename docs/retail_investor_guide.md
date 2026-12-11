# A retail investor’s guide to researching stocks with Mercury

Use Mercury to find an unusual move, investigate what caused it, and see whether a paper trade would have worked. The app studies a specific question: **Would buying the stock that fell behind its peer have made money over the next five trading sessions?** That question is separate from whether the company is a good long-term investment.

## 1. Find a move to investigate

If you're new to the app, open **Start here** and select **Try a guided example**. Look at the price chart, compare gains and losses from similar simulated cases, and record your own prediction before revealing the result.

Open **Track signals → Experimental signals** and select **Refresh experimental snapshot** after the market close. Check the capture date before treating an observation as current. If no recent capture is available, open **Find divergences → Pair screen** and select **Screen pairs** to explore Yahoo Finance data, or choose **Simulated data** to learn the controls. See the [local setup instructions](../README.md#run-locally).

Open a candidate and read the stock, its comparison peer, and the failed gates. A gap of **2 SD** means the fitted price relationship is unusually far from its recent norm. It does not tell you how likely the stock is to rebound. A candidate marked **Experimental BUY** passed its research rules. A candidate marked **No paper trade** shows the first reason the rule skipped the paper entry. An empty list is a valid result.

## 2. Work out why the stock fell behind

In **Pair screen**, select the pair and open **Show charts and pair statistics**. The price chart puts the stocks on the same starting scale. The gap chart shows when their fitted relationship moved apart. Ask whether your candidate actually fell or whether its peer simply rallied.

Then check company news from around the gap date and look for scheduled events during the next week. Start with the company’s investor relations page and SEC filings. An **8-K** can explain a recent material event, a **10-Q** gives the latest quarterly picture, and a **10-K** describes the business and its risks. Check both stocks. An earnings warning or a change in guidance could explain why the old price relationship is less useful. [SEC guide to researching investments in EDGAR](https://www.investor.gov/introduction-investing/getting-started/researching-investments/using-edgar-research-investments)

Write down one reason the lagging stock might rise and one fact that would invalidate that idea. If you can explain the gap only by saying “these stocks usually move together,” you still need a reason to expect the stock you would buy to recover.

## 3. Read the evidence for the stock you would buy

In the candidate’s details, look at **Expected five-session net return**, the **historical block interval**, and the analog table. The return is an estimate after the app’s modeled costs. The interval describes uncertainty in the historical estimate and does not bound your potential loss. Look at losing examples and check whether the estimate depends heavily on a few cases. Feature contributions show how the model’s matching weights changed the estimate. They don’t explain what caused the stock to move.

Keep **spread convergence** and **stock return** separate. For example, suppose two stocks diverge and the laggard trades at $90. If the peer falls and closes the gap while the laggard stays at $90, buying the laggard earns zero before costs. The evidence card in **Pair screen** compares the selected stock’s net return with SPY where both have opening prices for the same entry and exit dates. Use **Test ideas → Pair backtest** to compare results across the pilot. On **Signals dashboard**, open **Trade history** to review gains, losses, and flat outcomes.

## 4. Keep a paper record before risking money

Use the **Paper portfolio** on **Experimental signals** to track queued entries, positions, and simulated fills. The default test enters at the next session’s open after a qualifying signal and holds for five exchange sessions. Early experimental SELLs apply to paper holdings and are a separate rule. The simulated opening price may differ from a price your broker could actually fill. Record missed entries, spreads, and slippage when judging whether the idea could work after costs. [SEC bulletin on market and limit orders](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins-14)

If you want to pick only one stock, write down how you’ll choose it **before the next open** and apply that selection rule consistently. Keep a simple journal:

    Date | Stock and peer | What caused the gap? | Why might the stock recover?
    What would change my mind? | Gates passed/failed | Paper entry and planned exit
    Actual paper outcome after costs | SPY over the same dates | What did I learn?

Review all paper outcomes, including skipped decisions and losing trades. Compare your picks with both **SPY** and the simpler **price-reversal baseline** in **Pair validation**. The baseline checks whether the pair adds information beyond buying a stock after a drop. Give more weight to timestamped predictions you recorded before outcomes were known. Historical replays use today’s stock list and revised prices, which can make past results look different from what you could have seen at the time.

Keep the app’s experimental signals in paper trading while the **Validated BUY signals** and **Validated early SELL signals** sections are empty. [Experimental methods and results](experimental_signals.md)
