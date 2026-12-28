# Paper-trading rules, version L1

**Frozen on 27 December 2026. First session: 28 December 2026.**

S0000-L1, the database, the Excel report and the walk-forward test were added on 27 December, before the first session. The rules of the other three portfolios did not change.

These are the exact rules the cloud agents follow. They turn the S0616 and S0818 research into something that can run every day: whole shares, a fixed ranking, and a defined answer for missing prices and failed orders.

No real orders are placed. The system has no broker order code.

## 1. What runs

Each portfolio starts with ₹10,00,000 of virtual money and is always tested on the same days at the same prices.

| Portfolio | Role | What it answers |
|---|---|---|
| **S0616-L1** | Default | Does the version with the smallest backtest falls hold up on new dates? |
| **S0818-L1** | Comparison | Is the higher-return version worth its larger falls? |
| **S0000-L1** | Baseline | Do the stops and loss limits help? Same signals, no stops |
| **S0616-V1** | Challenger | Do company checks reduce losses? |

The Nifty 500 price index is the benchmark.

A changed rule always gets a new ID. The code refuses to run a portfolio whose rules differ from the ones it started with.

## 2. Settings

| Setting | S0616-L1 | S0818-L1 | S0616-V1 |
|---|---|---|---|
| Most stocks held | 40 | 40 | 40 |
| Size of a new position | 2.5% × volatility factor | 2.5% | 2.5% × volatility factor |
| Trailing stop | 15%, checked daily | 15%, checked at month end | 15%, checked daily |
| Portfolio loss limit | 20% from the local peak | 15% from the local peak | 20% from the local peak |
| When the limit is hit | Sell all, pause 63 sessions | Sell all, pause 63 sessions | Sell all, pause 63 sessions |
| Sector review | Every 126 trading days of the stock | Same | Same |
| Company checks | Off | Off | On, reject only |

Volatility factor = 0.35 ÷ yearly volatility, kept between 0.5 and 1.5. Volatility uses the last 63 daily returns up to the signal.

**S0000-L1** uses S0818-L1's settings with the trailing stop and the portfolio loss limit off. It sells only on the sector review. It is a yardstick and can never become the default.

## 3. Choosing stocks

A signal is checked on a stock's last trading day of each week. All of these must be true on that day:

1. **Size.** The stock ranks 101 to 500 by median daily traded value over the 126 sessions before the latest 1 January or 1 July.
2. **Sector strength.** The median 126-session return of the sector's top-500 members beats the Nifty 500 over the same sessions. The sector needs at least five mapped stocks.
3. **Near its high.** The close is at least 90% of the highest high of the last 250 trading days.
4. **Volume.** Volume is above the average of the previous 21 trading days.

Signals are ranked by 126-day price return, highest first. Ties go in alphabetical order. The random noise used in the research is gone.

## 4. Each session, in this order

**At the open**

1. If yesterday's close put the portfolio at or below its loss limit, sell everything and stop buying for 63 sessions. After the pause, the local peak resets.
2. Sell stocks whose trailing stop or sector review failed at an earlier close. A stock sold on its stop cannot be bought back at the same open. One sold only for sector weakness can.
3. Buy ranked signals from the week before while there are free slots and cash. A signal expires if the stock does not trade within five sessions.

**At the close**

4. Update each stock's highest close since purchase. If the close is 15% or more below it, sell at the next open. Falls during the day do not count.
5. On every 126th trading day since the signal, sell at the next open if the sector no longer beats the index.
6. Value the portfolio and update its peaks.

Every buy and sale is filled at the official opening price and charged 0.20%. Cash earns nothing. Dividends and taxes are left out, as in the research.

## 5. Rules the research did not need

| Situation | What happens |
|---|---|
| Share count | Whole shares, rounded down. A stock is skipped if one share costs more than the order size |
| Little cash left | Skipped if cash covers less than a quarter of the target size |
| Stock does not trade | A sale waits for the next day it trades |
| Locked at the upper circuit all day | The buy is not filled and is not retried |
| Locked at the lower circuit all day | The sale is not filled and waits for the next open |
| Split or bonus | Shares, cost and stop level are adjusted. Part shares become cash |
| Held stock opens more than 21.5% down or 45% up with no recorded split | An agent finds out why and records it as a demerger or a real move |
| Company changes its symbol | The holding follows the new symbol |
| A run is missed | The next run processes every missed session in order, with that day's official prices |
| Prices are missing or look incomplete | Nothing is traded and an email says so |

## 6. Safety limits

- **Largest order:** 4% of the portfolio.
- **Sector cap:** 40% of the portfolio, checked before each buy.
- **Alarm:** if a portfolio moves more than 12% in one day, buying switches off until a person checks the data.
- **Off switch:** set `halt_buys` or `halt_all` to `true` in `config/control.json`. The first stops new buys. The second freezes everything.
- **Real money:** out of scope. If that ever changes, every order needs the owner's approval.

**Why the sector cap is 40%.** A cap was tested on the original price history before these rules were frozen. A 30% cap made S0616's worst fall larger in 2017 to 2021, about 29% against 22%, and lowered its yearly return in both periods. At 40% the worst fall was about the same or smaller, but S0616's yearly return for 2022 to 2026 was lower, at 16.8% against 18.5% without a cap. The cap limits concentration. It does not improve results. These figures use closing prices for some exits, so compare them with each other and not with the published results.

## 7. Company checks (S0616-V1 only)

The figures come from Groww and are refreshed after 100 days. A stock is rejected if any of these is true:

- It lost money over the last 12 months.
- Its P/E is above 100.
- Its return on equity is below 8%.
- Its debt is more than twice its equity. Financial companies are exempt.

A missing figure does not reject a stock. If Groww is not signed in, the check is tried again on the evening the trade is booked. The checks never add one. These limits are judgement calls and have not been backtested, which is why they run in their own portfolio. Every rejection is logged. Governance problems, such as an auditor resigning or pledged shares, are not checked.

## 8. How the system improves

It learns by testing, not by rewriting its own rules.

1. Once a month an agent studies the paper results and may start **one** new challenger, with a written reason. At most three run at a time.
2. A challenger starts in cash and is judged only on days after it was created.
3. It can be put forward to replace the default only if it has run **126 sessions**, completed **30 trades**, had a **smaller worst fall** than the default, and returned **at least as much** over the same days.
4. The owner decides. No agent may change the default.
5. Failed ideas stay in `research/log.csv`, so the number of attempts is always visible.

Agents may fix bugs if every test passes. A fix that would change past trades has to be reported first.

S0818-L1 is held to the same four checks before it could replace S0616-L1.

## 9. Where the numbers come from

| Data | Source | Used for |
|---|---|---|
| Daily prices for every NSE stock | NSE daily price file | Signals, fills, closing values |
| Live and opening prices | Groww. If it is not signed in, the NSE connector, then Yahoo | Morning email, cross-check of NSE opening prices |
| Company figures | Groww | Company checks |
| Splits and bonuses | NSE corporate-action list, with Yahoo Finance as a second source | Price adjustments |
| Nifty 500 | NSE, or Yahoo until NSE posts it | Sector strength, benchmark |

Groww has no single file with every stock's prices, so it cannot feed the screen of about 2,600 stocks.

## 10. Records

| Record | Where | What it holds |
|---|---|---|
| Ledger | `state/*.csv`, `state/*.json` | Trades, skipped signals, daily values, daily holdings with stop levels, eligible stocks |
| Audit log | `state/audit.csv` | Each ledger run: time, result, fingerprints of the prices and rules used, code version |
| Database | `state/paper.db` (SQLite) | All of the above in one file |
| Excel report | `docs/paper-trading.xlsx` | Performance, holdings, stops, sectors, orders, trades and warnings |

The text files are the ledger, and Git keeps every past version. The database is rebuilt from them each evening, so it cannot drift from them. If the database or the Excel report fails, the ledger is still saved and the email says what failed.

## 11. What was checked before the start

- **Signals:** from 20 May to 24 December 2026, 737 of the 763 signals in the original Dhan backtest also appear here. This system found 32 others. The two data sources rank some stocks differently near the 100 and 500 cut-offs.
- **Ledger:** it gives the same portfolio value as the original simulator in 24 randomised tests, with the live-only limits switched off.
- **Walk-forward:** settings were tested on seven separate years, 2020 to 2026. S0616 had the smallest worst fall of the three strategies (20.3%, against 26.4% for S0818 and 35.7% for S0000) and the lowest yearly return. See [the full result](research/walk-forward.md).
- **Known limits:** the backtest settings were chosen on past prices, some delisted stocks are missing, and sector labels are today's. Paper fills at the opening price ignore the effect of your own order. Six months of paper trading can expose a broken strategy, but it cannot prove a good one.

This is a research tool, not investment advice.
