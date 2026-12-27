"""The Excel performance report, docs/paper-trading.xlsx. Values only, so it also reads correctly in phone previews."""
import csv

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import data as D

STATE = D.ROOT / "state"
RUPEE, PCT, PRICE = "#,##0", "0.0%", "#,##0.00"
HEAD, FILL = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3B57")


def rows_of(name):
    f = STATE / f"{name}.csv"
    if not f.exists():
        return []
    with open(f, newline="") as h:
        return list(csv.DictReader(h))


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v if v not in ("", None) else None


def sheet(wb, title, cols, rows, empty="Nothing yet."):
    """cols: [(heading, number format or None)]"""
    ws = wb.create_sheet(title)
    ws.append([c for c, _ in cols])
    for c in ws[1]:
        c.font, c.fill, c.alignment = HEAD, FILL, Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append(r)
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str) and cell.data_type == "f":  # text from a data file is never a formula
                cell.data_type = "s"
    if not rows:
        ws.append([empty])
    for i, (h, fmt) in enumerate(cols, 1):
        letter = get_column_letter(i)
        if fmt:
            for cell in ws[letter][1:]:
                cell.number_format = fmt
        longest = max([len(h) * 0.7] + [len(str(r[i - 1])) if isinstance(r[i - 1], str) else 9 for r in rows])
        ws.column_dimensions[letter].width = min(60, longest + 3)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    return ws


def build(d, path=None):
    """d is report.gather()."""
    path = path or D.ROOT / "docs" / "paper-trading.xlsx"
    live = [p for p in d["portfolios"] if not p["retired"]]
    wb = Workbook()
    wb.remove(wb.active)
    sheet(wb, "Summary", [("Portfolio", None), ("Role", None), ("Value", RUPEE), ("Available cash", RUPEE), ("Return", PCT), ("Nifty 500, same period", PCT),
                          ("Fall from peak now", PCT), ("Worst fall", PCT), ("Stocks", "0"), ("Completed trades", "0"), ("Win rate", PCT), ("Pause, sessions left", "0"), ("Sessions", "0")],
          [[p["label"], p["role"], p["equity"], p["cash"], p["return"], p["nifty"], p["fall_now"], p["max_fall"], len(p["holdings"]), p["sales"], p["win_rate"],
            p["paused"], p["sessions"]] for p in live])
    ws = wb["Summary"]
    ws.append([])
    ws.append([f"Prices to {d['as_of']}. Virtual money only. No real orders are placed. Not investment advice."])

    names = [p["label"] for p in live]
    curve = [[day, *[p["curve"][i] for p in live], (d.get("benchmark") or [None] * len(d["dates"]))[i]] for i, day in enumerate(d["dates"])]
    ws = sheet(wb, "Growth of 100", [("Date", None), *[(n, "0.0") for n in names], ("Nifty 500", "0.0")], curve, "Starts after the first session.")
    if len(curve) > 1:
        ch = LineChart()
        ch.title, ch.height, ch.width = "Growth of ₹100", 9, 22
        ch.add_data(Reference(ws, min_col=2, max_col=len(names) + 2, min_row=1, max_row=len(curve) + 1), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=len(curve) + 1))
        vals = [v for r in curve for v in r[1:] if v is not None]
        ch.y_axis.scaling.min, ch.y_axis.scaling.max = int(min(vals)) - 1, int(max(vals)) + 2
        ch.x_axis.delete = ch.y_axis.delete = False
        ch.x_axis.tickLblSkip = max(1, len(curve) // 8)
        for s in ch.series:
            s.smooth = False
        ws.add_chart(ch, f"{get_column_letter(len(names) + 4)}2")

    sheet(wb, "Holdings and stops", [("Portfolio", None), ("Stock", None), ("Sector", None), ("Bought", None), ("Shares", RUPEE), ("Price paid", PRICE), ("Last close", PRICE),
                                     ("Value", RUPEE), ("Gain", PCT), ("Stop level", PRICE), ("Above stop", PCT), ("Next open", None)],
          [[p["id"], h["symbol"], h["sector"], h["entry_date"], h["qty"], h["entry"], h["last"], h["value"], h["gain"], h["stop_level"], h["stop_gap"],
            "Sell" if h["sell_next"] else "Hold"] for p in live for h in p["holdings"]], "Nothing held yet.")
    sheet(wb, "Sectors", [("Portfolio", None), ("Sector", None), ("Value", RUPEE), ("Share of portfolio", PCT)],
          [[p["id"], x["sector"], x["value"], x["share"]] for p in live for x in p["sectors"]], "Nothing held yet.")
    plan = d["plan"].get("portfolios", {})
    sheet(wb, "Next orders", [("For", None), ("Portfolio", None), ("Order", None), ("Stock", None), ("Shares", RUPEE), ("Last close", PRICE), ("Why", None)],
          [[d["plan"]["for"], k, side, o["symbol"], o["qty"], o["close"], o.get("reason") or f"Strong sector: {o['sector']}"]
           for k, v in plan.items() for side, group in (("SELL", v["sell"]), ("BUY", v["buy"])) for o in group], "No orders planned.")
    sheet(wb, "Eligible stocks", [("Signal check", None), ("For session", None), ("Stock", None), ("Sector", None), ("126-day return", PCT), ("Yearly volatility", PCT), ("Close vs 250-day high", PCT), ("Close", PRICE)],
          [[r["as_of"], r["for"], r["symbol"], r["sector"], *(number(r[k]) for k in ("score", "volatility", "high_ratio", "close"))] for r in reversed(rows_of("signals"))])
    sheet(wb, "Trades", [("Date", None), ("Portfolio", None), ("Side", None), ("Stock", None), ("Shares", RUPEE), ("Price", PRICE), ("Value after costs", RUPEE), ("Profit", RUPEE), ("Result", PCT), ("Why", None)],
          [[r["date"], r["portfolio"], r["side"], r["symbol"], *(number(r[k]) for k in ("qty", "price", "value", "pnl", "pnl_pct")), r["reason"]] for r in reversed(rows_of("trades"))], "No trades yet.")
    sheet(wb, "Signals not taken", [("Date", None), ("Portfolio", None), ("Stock", None), ("Why", None)],
          [[r["date"], r["portfolio"], r["symbol"], r["reason"]] for r in reversed(rows_of("skips"))])
    sheet(wb, "Risk warnings", [("Warning", None)], [[a] for a in [*d["alerts"]["alerts"], *d["warnings"]]], "No warnings.")
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    wb.save(tmp)
    tmp.replace(path)
    return path
