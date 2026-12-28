# Sudhir paper trader

A cloud paper-trading test of three momentum strategies on Indian stocks. **No real orders are placed.**

- **[Dashboard](https://ashueie-ux.github.io/sudhir-paper-trader/)**
- [Excel report](https://ashueie-ux.github.io/sudhir-paper-trader/paper-trading.xlsx)
- [Trading rules](RULES.md)
- [Walk-forward test](research/walk-forward.md)
- [Improvement log](research/log.csv)

| When (IST) | Job |
|---|---|
| Weekdays, just after the open | [Morning](agents/morning.md): opening prices from Groww, or NSE if Groww is not signed in, for the day's paper orders |
| Weekdays, after the close | [Evening](agents/evening.md): books paper trades, checks stops, plans the next orders |
| Saturday | [Weekly report](agents/weekly.md) |
| Monthly | [Improvement review](agents/improver.md) |

| Code | Role |
|---|---|
| `trader/data.py` | Market data |
| `trader/signals.py` | Sector strength and stock screening |
| `trader/engine.py` | Portfolio and risk rules |
| `trader/checks.py` | Company checks |
| `trader/review.py` | Testing new versions |
| `trader/records.py`, `trader/excel.py`, `trader/report.py` | Database, audit log, Excel, dashboard and emails |
| `trader/run.py` | Runs the steps in order |

To stop new buys, set `halt_buys` to `true` in [config/control.json](config/control.json).

Run the tests with `python3 -m pytest -q`. This is a research tool, not investment advice.
