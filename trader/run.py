"""Commands the scheduled agents run. See AGENTS.md for when each one is used.

  python -m trader.run fetch            download prices, corporate actions; list what needs a decision
  python -m trader.run record-checks F  save Groww company figures from JSON file F
  python -m trader.run mark-gap S D K   record a price jump in a held stock as "demerger" or "real"
  python -m trader.run close            process every new session, then write the dashboard and the email
  python -m trader.run live F           compare today's prices in JSON file F (Groww or NSE) with the plan; write the morning email
  python -m trader.run weekly           write the weekly email
  python -m trader.run records          rebuild the database, the Excel report and the dashboard from the ledger
  python -m trader.run review           print paper results and promotion checks
  python -m trader.run add-challenger ID --base ID --set key=value --why TEXT
  python -m trader.run retire ID --why TEXT
"""
import argparse, json, sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from . import checks, data as D, engine, records, report, review
from .records import log
from .signals import Signals, week_of

ROOT = D.ROOT
STATE, OUT = ROOT / "state", ROOT / "out"
WINDOW_DAYS = 600  # calendar days of prices each run needs
LIST_SESSIONS = 10  # how many of NSE's daily corporate-action lists each run reads again


def read(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def write(path, obj):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def config():
    return read(ROOT / "config" / "portfolios.json")


def active(cfg):
    return [p for p in cfg["portfolios"] if not p.get("retired")]


def next_session(last):
    """The next trading day after the last stored session that has not already gone by."""
    off = set(read(ROOT / "config" / "holidays.json")["holidays"])
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    d = max(date.fromisoformat(str(last)) + timedelta(1), now.date() + timedelta(now.hour >= 16))
    while d.weekday() > 4 or str(d) in off:
        d += timedelta(1)
    return str(d)


def load_state(p, cfg):
    s = read(STATE / f"{p['id']}.json")
    if s is None:
        s = engine.new_state(p["id"], p["params"], cfg["capital"])
        s["start"], s["applied"] = p["created"], []
    if s["params"] != p["params"]:
        raise SystemExit(f"{p['id']}: rules in config differ from the frozen rules in its ledger. Changed rules need a new ID.")
    return s


def rename_positions(s):
    ren = D.read_renames()
    for sym in list(s["positions"]):
        new = D.renamed(sym, s["last_date"], ren)
        if new != sym:
            s["positions"][new] = s["positions"].pop(sym)


def held(cfg):
    return {sym: x["entry_date"] for p in active(cfg) for sym, x in load_state(p, cfg)["positions"].items()}


def check_coverage(p):
    n = p.traded.sum(axis=1)
    if n[-1] < 0.9 * np.median(n[-22:-1]):
        raise D.DataError(f"Only {n[-1]} stocks traded on {p.dates[-1].date()}, usually about {int(np.median(n[-22:-1]))}")


# ---------------------------------------------------------------- evening

def fetch():
    cfg = config()
    now = today()
    D.DAILY.mkdir(parents=True, exist_ok=True)
    D.refresh_reference()
    new = D.update(now, start=now - timedelta(WINDOW_DAYS))
    p = D.load()
    check_coverage(p)
    value = np.median(np.nan_to_num(p.raw_close * p.raw_volume)[-126:], axis=0)
    names = {p.syms[j] for j in np.argsort(-value)[:800]} | set(held(cfg))
    errors = D.refresh_splits(sorted(names), p.dates[0].date())
    # Yahoo misses some events, such as a bonus on the same day as a split, so NSE's own list has the last word
    states = [load_state(q, cfg) for q in active(cfg)]
    since = min(s["last_date"] or s["start"] for s in states)
    booked = {tuple(k.split()) for s in states for k in s["applied"]}
    actions = {}
    for d in p.dates[-LIST_SESSIONS:].union(p.dates[p.dates > since]):
        actions.update(D.nse_actions(d.date()))  # a later list can add a bonus to a split
    notes = D.reconcile(p, actions, booked)
    p = D.load()
    mine = held(cfg)
    known = {(r.symbol, str(r.date)): r.factor for r in D.read_adjustments().itertuples()}
    ask, auto = [], []
    for s, d, f in D.find_gaps(p):
        if known.get((s, d)) == 1:  # checked and found to be a real move
            continue
        if (s, d) in booked:
            notes.append(f"CHECK: {s} {d}: the price still jumps by {f - 1:+.1%} after the adjustment already booked in a portfolio")
        elif s in mine and d > mine[s] and (s, d) not in known:
            ask.append((s, d, f))
        else:  # a jump left over on a recorded date means that record was incomplete
            auto.append((s, d, f * known.get((s, d), 1.0), "gap", "jump beyond exchange limits, same rule as backtest"))
    D.replace_adjustments(auto)
    write(OUT / "notes.json", [n for n in notes if "booked in a portfolio" in n])
    print("\n".join(notes))
    print(f"Prices up to {p.dates[-1].date()} ({p.traded[-1].sum()} stocks). Sessions downloaded in this container: {len(new)}.")
    if errors:
        print(f"Split check failed for {len(errors)} stocks: {errors[:3]}")
    for s, d, f in ask:
        print(f"DECIDE: held stock {s} opened {f - 1:+.1%} on {d}. Find out why, then run mark-gap {s} {d} demerger|real")
    if any(x["params"]["veto"] for x in active(cfg)):
        sig = Signals(D.load())
        floor = min(x["params"]["near_high"] for x in active(cfg) if x["params"]["veto"])
        due = [c for t in np.flatnonzero(p.dates > since) for c in sig.entries(t)]  # orders `close` is about to book, in case their check was missed
        up = [c for c in due + sig.upcoming(week_of(next_session(p.dates[-1].date()))) if c["high_ratio"] >= floor]
        up = list({c["symbol"]: c for c in up}.values())
        todo = checks.needed(up, read(STATE / "checks.json", {}), str(now))
        if todo:
            nm = D.pd.read_csv(D.STOCKS, keep_default_na=False).set_index("symbol").name
            print("COMPANY CHECKS NEEDED:")
            for s in todo:
                print(f"  {s} = {nm.get(s, '')}")


def close():
    cfg, ctl = config(), read(ROOT / "config" / "control.json")
    p = D.load()
    check_coverage(p)
    sig = Signals(p)
    days = [str(d.date()) for d in p.dates]
    adj = D.read_adjustments()
    vet = checks.vetoes(read(STATE / "checks.json", {}))
    alerts, traded_now, states = read(OUT / "notes.json", []), [], []
    live = read(STATE / "live_opens.json", {})
    for q in active(cfg):
        s = load_state(q, cfg)
        if s["last_date"]:
            rename_positions(s)
        first = s["last_date"] or s["start"]
        todo = [t for t, d in enumerate(days) if d > first]
        if todo and todo[0] == 0:
            raise D.DataError("Price history starts after the last processed session")
        if "start_index" not in s:
            s["start_index"] = float(p.index[max(t for t, d in enumerate(days) if d <= first)])
        for t in todo:
            d = days[t]
            bars = {p.syms[j]: tuple(float(x[t, j]) for x in (p.raw_open, p.raw_high, p.raw_low, p.raw_close)) for j in np.flatnonzero(p.traded[t])}
            for a in adj[adj.symbol.isin(list(s["positions"])) & (adj.factor != 1)].itertuples():
                key = f"{a.symbol} {a.date}"
                x = s["positions"][a.symbol]
                if x["entry_date"] < str(a.date) <= d and key not in s["applied"]:
                    late = str(a.date) <= (s["last_date"] or "")
                    last = x["last"]
                    engine.apply_corporate_action(s, a.symbol, a.factor, last if late else last * a.factor)
                    if late:  # the last mark was already at the new price
                        x["last"] = last
                        x["stop"] = q["params"]["cadence"] == "daily" and last <= x["peak"] * (1 - q["params"]["trail"])
                    s["applied"].append(key)
                    alerts.append(f"{a.symbol}: {a.kind} on {a.date} applied to the holding, price factor {a.factor:.4g}")
            before = s["equity"]
            cand = [c for c in sig.entries(t) if c["high_ratio"] >= q["params"]["near_high"]]
            tr, sk = engine.step(s, d, bars, cand, lambda sec, t=t: sig.sector_ok(sec, t), cfg["limits"], vet, ctl["halt_buys"], ctl["halt_all"])
            log("trades", tr)
            log("skips", sk)
            log("equity", [{"date": d, "portfolio": q["id"], "equity": round(s["equity"], 2), "cash": round(s["cash"], 2), "holdings": len(s["positions"]),
                            "drawdown": round(1 - s["equity"] / s["peak"], 5), "nifty500": round(float(p.index[t]), 2)}])
            log("holdings", records.snapshot(s, d))
            traded_now += tr
            if abs(s["equity"] / before - 1) > cfg["limits"]["daily_move_alarm"]:
                ctl["halt_buys"], ctl["note"] = True, f"Automatic stop on {d}: {q['id']} moved {s['equity'] / before - 1:+.1%} in one day. Check the data."
                write(ROOT / "config" / "control.json", ctl)
                alerts.append(ctl["note"])
            if q["params"]["trigger"] and s["pause_left"] == q["params"]["pause"]:
                alerts.append(f"{q['id']} hit its portfolio loss limit. It sells everything and stops buying for {q['params']['pause']} sessions.")
        for sym, x in s["positions"].items():
            if x["idle"] in (10, 40, 100) and todo:
                alerts.append(f"{sym} has not traded for {x['idle']} sessions")
        write(STATE / f"{q['id']}.json", s)
        states.append((q, s, len(todo)))
    last = days[-1]
    for sym, px in live.get("open", {}).items() if live.get("date") == last else []:
        j = p.col.get(sym)
        if j is not None and p.traded[-1, j] and abs(px / p.raw_open[-1, j] - 1) > 0.005:
            alerts.append(f"{sym}: {live.get('source', {}).get(sym, 'Groww')} opening price {px} differs from NSE's {p.raw_open[-1, j]}")
    nxt = next_session(last)
    up = sig.upcoming(week_of(nxt))
    plans = {q["id"]: engine.plan(s, nxt, [c for c in up if c["high_ratio"] >= q["params"]["near_high"]], cfg["limits"], vet, ctl["halt_buys"], ctl["halt_all"])
             for q, s, _ in states}
    write(STATE / "plan.json", {"as_of": last, "for": nxt, "portfolios": plans})
    unchecked = sorted({b["symbol"] for q, *_ in states if q["params"]["veto"] for b in plans[q["id"]]["buy"]} - set(read(STATE / "checks.json", {})))
    if unchecked:
        alerts.append(f"Company checks are missing for {', '.join(unchecked)}. Sign in to Groww again before the evening run on {nxt}, or S0616-V1 books them unchecked.")
    if ctl["halt_buys"] or ctl["halt_all"]:
        alerts.append("Safety switch is on: " + (ctl["note"] or "set by hand"))
    floor = min(q["params"]["near_high"] for q, *_ in states)
    records.log_signals(last, nxt, [c for c in up if c["high_ratio"] >= floor])
    sessions = max((n for *_, n in states), default=0)
    records.audit("close", "ok", sessions, len(traded_now), f"plan for {nxt}")
    alerts = extras(last, list(dict.fromkeys(alerts)))
    if sessions:
        report.evening_email(traded_now, alerts)
    else:
        print("No new session. Dashboard refreshed, no email.")


def extras(last, alerts):
    """The dashboard, the Excel report and the database. The ledger is already saved, so a failure here is reported and never blocks it."""
    write(STATE / "alerts.json", {"date": last, "alerts": alerts})
    for name, build in (("Excel report", report.excel_report), ("database", records.build_db)):
        try:
            build()
        except Exception as e:
            alerts.append(f"The {name} could not be updated ({type(e).__name__}: {e}). The ledger is not affected.")
            write(STATE / "alerts.json", {"date": last, "alerts": alerts})
    report.dashboard()
    return alerts


def rebuild():
    saved = read(STATE / "alerts.json", {"date": "", "alerts": []})
    print("\n".join(extras(saved["date"], saved["alerts"])) or "Records rebuilt.")


# ---------------------------------------------------------------- the rest

def live_prices(px, wanted, day):
    """Prices for the planned stocks. NSE connector prices must carry today's date. Yahoo fills anything still missing."""
    out = {}
    for s in sorted(wanted):
        v = {"source": "Groww", **px.get(s, {})}
        if v["source"] not in ("Groww", "NSE"):
            raise SystemExit(f"{s}: source must be Groww or NSE")
        if v.get("open") and (v["source"] == "Groww" or str(v.get("time", ""))[:10] == day):
            out[s] = v
            continue
        try:
            v = D.yahoo_quote(s, day)
        except (D.DataError, KeyError, ValueError) as e:
            print(f"{s}: no price from Yahoo either ({e})")
            v = None
        if v:
            out[s] = v
    return out


def live(path):
    plan = read(STATE / "plan.json")
    if plan["for"] != str(today()):
        print(f"The saved plan is for {plan['for']}, not today. No email.")
        return
    wanted = {o["symbol"] for v in plan["portfolios"].values() for o in v["sell"] + v["buy"]}
    px = live_prices(read(Path(path), {}), wanted, plan["for"])
    bad = [s for s, v in px.items() if not v.get("open") or not v.get("prev_close") or abs(v["open"] / v["prev_close"] - 1) > 0.21]
    write(STATE / "live_opens.json", {"date": plan["for"], "open": {s: v["open"] for s, v in px.items() if s not in bad},
                                         "source": {s: v["source"] for s, v in px.items() if s not in bad}})
    report.morning_email(plan, px, bad)


def mark_gap(symbol, day, kind):
    p = D.load()
    f = [g for s, d, g in D.find_gaps(p) if s == symbol and d == day]
    if not f or kind not in ("demerger", "real"):
        raise SystemExit("No unexplained jump for that stock and date, or the kind is not demerger/real")
    D.add_adjustments([(symbol, day, f[0] if kind == "demerger" else 1.0, kind, "checked by the evening agent")])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("fetch", "close", "weekly", "review", "records"):
        sub.add_parser(c)
    for c in ("live", "record-checks"):
        sub.add_parser(c).add_argument("file")
    g = sub.add_parser("mark-gap")
    for a in ("symbol", "day", "kind"):
        g.add_argument(a)
    n = sub.add_parser("add-challenger")
    n.add_argument("id"), n.add_argument("--base", required=True), n.add_argument("--set", action="append", required=True), n.add_argument("--why", required=True)
    r = sub.add_parser("retire")
    r.add_argument("id"), r.add_argument("--why", required=True)
    a = ap.parse_args()
    try:
        if a.cmd == "live":
            live(a.file)
        elif a.cmd == "record-checks":
            checks.record(json.loads(Path(a.file).read_text()), str(today()))
        elif a.cmd == "mark-gap":
            mark_gap(a.symbol, a.day, a.kind)
        elif a.cmd == "add-challenger":
            review.add_challenger(a.id, a.base, a.set, a.why, str(today()))
        elif a.cmd == "retire":
            review.retire(a.id, a.why, str(today()))
        else:
            {"fetch": fetch, "close": close, "weekly": report.weekly_email, "review": review.show, "records": rebuild}[a.cmd]()
        if a.cmd in ("mark-gap", "record-checks", "add-challenger", "retire"):
            records.audit(a.cmd, "ok", detail=json.dumps({k: v for k, v in vars(a).items() if k not in ("cmd", "file")}))
    except D.DataError as e:
        if a.cmd == "close":
            records.audit("close", "stopped", detail=e)
        print(f"STOPPED, nothing was traded: {e}")
        sys.exit(2)


if __name__ == "__main__":
    main()
