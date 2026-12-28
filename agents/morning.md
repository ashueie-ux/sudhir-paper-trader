# Morning run (weekdays just after the open)

**A Groww sign-in that has expired is not a failure.** Use NSE instead, finish the job, and do not send the failure email or wait for anyone.

1. Read `state/plan.json`. If its `for` date is not today, or it has no orders, skip to the last step in `AGENTS.md`. No prices are needed.
2. Get prices for every stock in the plan from the first source that works:
   1. **Groww** `get_ltp` (`segment` CASH, `query_type` Stocks, up to 10 symbols per call). Use only results whose key starts with `NSE-` and whose `symbol` matches exactly. If Groww is missing, asks for sign-in or returns an error, try once more, then go on.
   2. **NSE connector** `mcp__Nseindia_MCP__cm_get_stock_quote`, one call per stock, for everything Groww did not give. Find it with ToolSearch if it is not loaded.
3. Save `out/live.json`. Leave out any stock you could not match, and use `{}` if both sources failed.
   - From Groww: `{"SYMBOL": {"open": 0, "ltp": 0, "prev_close": 0, "source": "Groww"}}`
   - From NSE: `{"SYMBOL": {"open": 0, "ltp": 0, "prev_close": 0, "source": "NSE", "time": "2026-12-28 09:27:00"}}`, using `openPrice`, `lastTradedPrice`, `preClosePrice` and `latestTimestamp`.
4. `python3 -m trader.run live out/live.json`. It ignores NSE prices that are not from today and asks Yahoo for anything still missing.
5. Commit and push. Then send the email if one is ready.

This run books no trades. The evening run does that at the official opening price, whatever happens here.
