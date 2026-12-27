# Morning run (weekdays just after the open)

1. Ask Groww `resolve_market_time_and_calendar` whether today is a trading day. If not, skip to the last step in `AGENTS.md`. Nothing to commit or send.
2. Read `state/plan.json`. If its `for` date is not today, or it has no orders, skip to the last step in `AGENTS.md`.
3. Get live prices for every stock in the plan with Groww `get_ltp` (`segment` CASH, `query_type` Stocks, up to 10 symbols per call). Use only results whose key starts with `NSE-` and whose `symbol` matches exactly.
4. Save `out/live.json` as `{"SYMBOL": {"open": 0, "ltp": 0, "prev_close": 0}}`. Leave out any stock you could not match.
5. `python3 -m trader.run live out/live.json`
6. Commit and push. Then send the email if one is ready.

This run books no trades. The evening run does that at the official opening price.
