# Evening run (weekdays after the close)

1. `python3 -m trader.run fetch` (about 2 minutes in a fresh container, so allow 10)
   - If the newest price date is not today and today was a trading day, NSE is late. Carry on; tomorrow's run catches up.
   - `From NSE:` lines are corrections that have been made. Nothing to do.
   - `CHECK:` lines are differences that were left alone. One about a stock already booked in a portfolio also goes into the email.
2. For each `DECIDE:` line, find out why the held stock jumped. Look for an exchange filing or two news reports.
   - Demerger or similar: `python3 -m trader.run mark-gap SYMBOL DATE demerger`
   - Real price move, or you cannot tell: `python3 -m trader.run mark-gap SYMBOL DATE real`
3. If `COMPANY CHECKS NEEDED` appears, call Groww `fetch_stocks_fundamental_data` with the company names, `view` = `stats_only`, at most 10 per call.
   - Make sure each result is the right company. Groww often returns similar names too.
   - Save `out/checks.json` as `{"SYMBOL": {"eps": 0, "pe": 0, "roe": 0, "debt_to_equity": 0}}` using `epsTtm`, `peRatio`, `roe` (as a percent number) and `debtToEquity`. Use `null` for anything missing.
   - `python3 -m trader.run record-checks out/checks.json`
   - If Groww is missing or asks for sign-in, skip this step and carry on. It is not a failure. `close` puts a reminder in the email, and the next evening run asks for the same checks again before it books the trades.
4. `python3 -m trader.run close`
5. Commit and push. Then send the email if one is ready.
