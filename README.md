# Sudhir paper trader

A cloud paper-trading test of two momentum strategies on Indian stocks. **No real orders are placed.**

- **[Dashboard](https://ashueie-ux.github.io/sudhir-paper-trader/)**
- [Trading rules](RULES.md)
- [Improvement log](research/log.csv)

| When (IST) | Job |
|---|---|
| Weekdays, just after the open | [Morning](agents/morning.md): opening prices from Groww for the day's paper orders |
| Weekdays, after the close | [Evening](agents/evening.md): books paper trades, checks stops, plans the next orders |
| Saturday | [Weekly report](agents/weekly.md) |
| Monthly | [Improvement review](agents/improver.md) |

To stop new buys, set `halt_buys` to `true` in [config/control.json](config/control.json).

Run the tests with `python3 -m pytest -q`. This is a research tool, not investment advice.
