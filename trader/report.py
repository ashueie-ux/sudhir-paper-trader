"""Dashboard page and the emails. All text from data files is escaped before it reaches HTML."""
import json
from html import escape

import pandas as pd

from . import data as D, records, review

ROOT = D.ROOT
STATE, OUT, DOCS = ROOT / "state", ROOT / "out", ROOT / "docs"
URL = "https://ashueie-ux.github.io/sudhir-paper-trader/"


def _json(name, default):
    p = STATE / name
    return json.loads(p.read_text()) if p.exists() else default


def _csv(name, cols):
    p = STATE / name
    return pd.read_csv(p) if p.exists() else pd.DataFrame(columns=cols)


def _cfg():
    return json.loads((ROOT / "config" / "portfolios.json").read_text())


def rupees(x):
    """Indian digit grouping: 12,34,567."""
    n = f"{abs(round(x))}"
    head, tail = n[:-3], n[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    return ("-" if x < 0 else "") + "₹" + (head + "," if head else "") + tail


def pct(x, sign=True):
    return "" if x is None or pd.isna(x) else f"{x:+.1%}" if sign else f"{x:.1%}"


def stop_gap(s, x):
    """How far the last close is above the level that triggers the trailing stop. None for rules without one."""
    level = records.stop_level(s, x)
    return None if level is None else x["last"] / level - 1


def sectors(s):
    out = {}
    for x in s["positions"].values():
        out[x["sector"]] = out.get(x["sector"], 0) + x["qty"] * x["last"]
    return [{"sector": k, "value": round(v), "share": v / s["equity"]} for k, v in sorted(out.items(), key=lambda i: -i[1])]


def warnings(s, label, sector_cap):
    """Limits that are close but have not been hit."""
    out, trigger = [], s["params"]["trigger"]
    if s["pause_left"]:
        return [f"{label}: buying is paused for {s['pause_left']} more sessions."]
    fall = 1 - s["equity"] / s["local_peak"]
    if trigger and fall >= 0.75 * trigger:
        out.append(f"{label}: down {fall:.1%} from its peak. It sells everything at {trigger:.0%}.")
    out += [f"{label}: {x['sector']} is {x['share']:.0%} of the portfolio. New buys stop at {sector_cap:.0%}." for x in sectors(s) if x["share"] >= 0.9 * sector_cap]
    near = sorted(k for k, x in s["positions"].items() if s["params"]["trail"] and not x["stop"] and not x["sector_due"] and stop_gap(s, x) < 0.02)
    if near:
        out.append(f"{label}: at or within 2% of a trailing stop: {', '.join(near)}.")
    return out


def gather():
    cfg = _cfg()
    res = {r["id"]: r for r in review.results()}
    eq = _csv("equity.csv", ["date", "portfolio", "equity", "nifty500"])
    tr = _csv("trades.csv", ["date", "portfolio", "side", "symbol", "qty", "price", "value", "reason", "pnl", "pnl_pct"])
    sk = _csv("skips.csv", ["date", "portfolio", "symbol", "reason"])
    out = {"plan": _json("plan.json", {}), "alerts": _json("alerts.json", {"alerts": []}), "portfolios": [], "warnings": []}
    out["as_of"] = out["plan"].get("as_of")
    dates = sorted(eq.date.unique())
    out["dates"] = dates
    bench = eq.drop_duplicates("date").set_index("date").nifty500 if len(eq) else pd.Series(dtype=float)
    for p in cfg["portfolios"]:
        s = _json(f"{p['id']}.json", None)
        if s is None:
            continue
        mine = eq[eq.portfolio == p["id"]].set_index("date").equity
        hold = [{"symbol": k, "sector": x["sector"], "qty": x["qty"], "entry_date": x["entry_date"], "entry": round(x["entry"], 2), "last": round(x["last"], 2),
                 "value": round(x["qty"] * x["last"]), "gain": x["qty"] * x["last"] / x["paid"] - 1, "stop_gap": stop_gap(s, x),
                 "stop_level": None if records.stop_level(s, x) is None else round(records.stop_level(s, x), 2), "sell_next": x["stop"] or x["sector_due"]}
                for k, x in s["positions"].items()]
        r = res.get(p["id"], {})
        first = mine.index[0] if len(mine) else None
        if not p.get("retired"):
            out["warnings"] += warnings(s, p["label"], cfg["limits"]["sector_cap"])
        out["portfolios"].append({
            "id": p["id"], "label": p["label"], "role": p["role"], "why": p["why"], "retired": p.get("retired"), "start": s["start"], "capital": s["capital"],
            "equity": s["equity"], "cash": s["cash"], "return": s["equity"] / s["capital"] - 1, "max_fall": s["max_drawdown"],
            "fall_now": 1 - s["equity"] / s["peak"], "sectors": sectors(s),
            "nifty": float(bench.iloc[-1] / s["start_index"] - 1) if len(mine) and "start_index" in s else 0.0,
            "sales": r.get("sales", 0), "win_rate": r.get("win_rate"), "checks": r.get("checks"), "ready": r.get("ready_to_propose", False),
            "sessions": len(mine), "paused": s["pause_left"], "holdings": sorted(hold, key=lambda h: -h["value"]),
            "curve": [None if d not in mine.index else round(float(mine[d]) / s["capital"] * 100, 3) for d in dates]})
        if p["id"] == cfg["default"] and first:
            out["benchmark"] = [round(float(bench[d]) / s["start_index"] * 100, 3) for d in dates]
            out["start"] = s["start"]
    clean = lambda d: json.loads(d.to_json(orient="records"))
    out["trades"] = clean(tr.iloc[::-1].head(200))
    out["skips"] = clean(sk.iloc[::-1].head(100))
    log = ROOT / "research" / "log.csv"
    out["research"] = clean(pd.read_csv(log).iloc[::-1]) if log.exists() else []
    out["control"] = json.loads((ROOT / "config" / "control.json").read_text())
    return out


def excel_report():
    from . import excel  # openpyxl is only needed here, so a missing package cannot stop the ledger
    return excel.build(gather())


def dashboard():
    d = gather()
    blob = json.dumps(d, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    html = (ROOT / "trader" / "dashboard.html").read_text().replace("/*DATA*/null", blob)
    DOCS.mkdir(exist_ok=True)
    (DOCS / "index.html").write_text(html)
    (DOCS / ".nojekyll").write_text("")


# ---------------------------------------------------------------- email

TD = 'style="padding:6px 10px 6px 0;border-bottom:1px solid #e5e5e5;text-align:left"'


def table(head, rows):
    h = "".join(f'<th {TD}>{escape(x)}</th>' for x in head)
    b = "".join("<tr>" + "".join(f"<td {TD}>{escape(str(x))}</td>" for x in r) + "</tr>" for r in rows)
    return f'<table style="border-collapse:collapse;font-size:14px">{"<tr>" + h + "</tr>"}{b}</table>'


def save_email(subject, parts):
    OUT.mkdir(exist_ok=True)
    body = "".join(parts) + f'<p><a href="{URL}">Open the dashboard</a> | <a href="{URL}paper-trading.xlsx">Download the Excel report</a></p><p style="color:#666;font-size:12px">Paper trading only. No real orders are placed.</p>'
    (OUT / "email.json").write_text(json.dumps({"subject": subject, "html": f'<div style="font-family:Arial,sans-serif;color:#191919;max-width:680px">{body}</div>'}, ensure_ascii=False))
    print(f"EMAIL READY: out/email.json | {subject}")


def h(text):
    return f'<h3 style="margin:20px 0 6px">{escape(text)}</h3>'


def lst(items):
    return "<ul>" + "".join(f"<li>{escape(x)}</li>" for x in items) + "</ul>"


def grouped(rows):
    """Merge identical orders across portfolios: {symbol: (row, [ids])}."""
    out = {}
    for pid, r in rows:
        out.setdefault((r["symbol"], r["reason"] if "reason" in r else ""), (r, []))[1].append(pid)
    return out.values()


def score(d):
    return table(["Portfolio", "Value", "Return", "Nifty 500", "Worst fall", "Stocks"],
                 [[p["label"], rupees(p["equity"]), pct(p["return"]), pct(p["nifty"]), pct(p["max_fall"], False), len(p["holdings"])] for p in d["portfolios"] if not p["retired"]])


def plan_parts(plan):
    P = plan["portfolios"]
    sells = [(k, r) for k, v in P.items() for r in v["sell"]]
    buys = [(k, r) for k, v in P.items() for r in v["buy"]]
    parts = []
    if sells:
        parts += [h("Planned sales"), table(["Stock", "Last close", "Why", "Portfolios"], [[r["symbol"], r["close"], r["reason"], ", ".join(ids)] for r, ids in grouped(sells)])]
    if buys:
        parts += [h("Planned buys"), table(["Stock", "Last close", "Sector", "Portfolios"], [[r["symbol"], r["close"], r["sector"], ", ".join(ids)] for r, ids in grouped(buys)])]
    return parts, len(grouped(sells)), len(grouped(buys))


def evening_email(trades, alerts):
    d = gather()
    parts, ns, nb = plan_parts(d["plan"])
    near = sorted({h_["symbol"] for p in d["portfolios"] if not p["retired"] for h_ in p["holdings"] if not h_["sell_next"] and h_["stop_gap"] is not None and h_["stop_gap"] < 0.02})
    if not (trades or alerts or ns or nb):
        print("Quiet day: no trades, no orders, no alerts. No email.")
        return
    top = [h("Needs attention"), lst(alerts)] if alerts else []
    done = []
    if trades:
        done = [h(f"Filled at the open on {d['as_of']}"),
                table(["", "Stock", "Price", "Result", "Portfolios"], [[r["side"], r["symbol"], r["price"], pct(r["pnl_pct"]), ", ".join(ids)]
                      for r, ids in grouped([(t["portfolio"], t) for t in trades])])]
    if near:
        parts += [h("Within 2% of a stop"), f"<p>{escape(', '.join(near))}</p>"]
    subject = f"Paper trading {d['as_of']}: {ns} to sell, {nb} to buy on {d['plan']['for']}" + (" | needs attention" if alerts else "")
    save_email(subject, top + parts + done + [h("Where things stand"), score(d)])


def morning_email(plan, px, bad):
    P = plan["portfolios"]
    sells = [(k, r) for k, v in P.items() for r in v["sell"]]
    buys = [(k, r) for k, v in P.items() for r in v["buy"]]
    if not sells and not buys:
        print("No orders today. No email.")
        return
    rows = []
    for side, group in (("SELL", sells), ("BUY", buys)):
        for r, ids in grouped(group):
            v = px.get(r["symbol"])
            ok = v and r["symbol"] not in bad
            rows.append([side, r["symbol"], r["close"], v["open"] if ok else "not available", pct(v["open"] / v["prev_close"] - 1) if ok else "", v.get("ltp", "") if ok else "", ", ".join(ids)])
    used = sorted({v["source"] for v in px.values()})
    parts = [h("Today's paper orders at the opening price" + (f" ({' and '.join(used)})" if used else "")), table(["", "Stock", "Planned at", "Opened", "Gap", "Now", "Portfolios"], rows),
             "<p>Tonight's run books the trades at the official opening price.</p>"]
    if used != ["Groww"]:
        parts.append("<p>Groww was not available for every stock, so another source was tried. If its sign-in has expired, "
                     '<a href="https://claude.ai/customize/connectors">reconnect Groww</a>.</p>')
    if bad:
        parts.append(f"<p>Price looked wrong and was ignored: {escape(', '.join(bad))}</p>")
    save_email(f"Paper trading {plan['for']}: {len(rows)} orders at the open", parts)


def weekly_email():
    d = gather()
    if not d["dates"]:
        print("No sessions yet. No email.")
        return
    last = pd.Timestamp(d["dates"][-1])
    monday = str((last - pd.Timedelta(days=last.weekday())).date())
    eq, tr, sk = _csv("equity.csv", []), _csv("trades.csv", ["date", "portfolio", "side"]), _csv("skips.csv", ["date", "portfolio", "reason"])
    rows, closed = [], []
    nif = eq.drop_duplicates("date").set_index("date").nifty500
    for p in d["portfolios"]:
        e = eq[eq.portfolio == p["id"]].set_index("date").equity
        if p["retired"] or not len(e[e.index >= monday]):
            continue
        before = e[e.index < monday]
        t = tr[(tr.portfolio == p["id"]) & (tr.date >= monday)]
        rows.append([p["label"], pct(e.iloc[-1] / (before.iloc[-1] if len(before) else p["capital"]) - 1), pct(p["return"]), pct(p["max_fall"], False),
                     int((t.side == "BUY").sum()), int((t.side == "SELL").sum()), pct(p["win_rate"], False) or "none closed", rupees(p["equity"])])
        closed += [(p["id"], r) for r in t[t.side == "SELL"].to_dict("records")]
    st = _json(f"{_cfg()['default']}.json", {})
    prior = nif[nif.index < monday]
    nweek = nif.iloc[-1] / (prior.iloc[-1] if len(prior) else st["start_index"]) - 1
    parts = [h(f"Week of {monday}"), table(["Portfolio", "This week", "Since start", "Worst fall", "Buys", "Sales", "Win rate", "Value"], rows),
             f"<p>Nifty 500 this week: {pct(nweek)}. Since start: {pct(nif.iloc[-1] / st['start_index'] - 1)}.</p>"]
    if closed:
        parts += [h("Closed this week"), table(["Stock", "Result", "Why", "Portfolio"], [[r["symbol"], pct(r["pnl_pct"]), r["reason"], k] for k, r in closed])]
    w = sk[sk.date >= monday]
    if len(w):
        n = w.assign(reason=w.reason.str.split(":").str[0]).groupby("reason").size().sort_values(ascending=False)
        parts += [h("Signals not taken"), lst([f"{k}: {v}" for k, v in n.items()])]
    ready = [p["label"] for p in d["portfolios"] if p["ready"]]
    parts += [h("Improvement"), "<p>" + (f"Ready for your decision: {escape(', '.join(ready))} passed every promotion check." if ready else
              f"No version has passed the promotion checks. Sessions run so far: {d['portfolios'][0]['sessions']}. Minimum needed: {review.MIN_SESSIONS}.") + "</p>"]
    if d["alerts"]["alerts"]:
        parts += [h("Open alerts"), lst(d["alerts"]["alerts"])]
    save_email(f"Weekly paper-trading report, week of {monday}", parts)
