"""Permanent records: the SQLite database, the audit log and daily snapshots.

The text files in state/ are the ledger. The database is rebuilt from them on every evening run, so it can never
disagree with the ledger and a damaged copy costs nothing.
"""
import csv, hashlib, json, os, sqlite3, subprocess
from datetime import datetime, timezone

from . import data as D

STATE = D.ROOT / "state"
FIELDS = {
    "trades": ["date", "portfolio", "side", "symbol", "qty", "price", "value", "reason", "entry_date", "pnl", "pnl_pct"],
    "skips": ["date", "portfolio", "symbol", "reason"],
    "equity": ["date", "portfolio", "equity", "cash", "holdings", "drawdown", "nifty500"],
    "holdings": ["date", "portfolio", "symbol", "sector", "qty", "entry_date", "entry", "last", "peak", "stop_level", "sell_next"],
    "signals": ["as_of", "for", "symbol", "sector", "score", "volatility", "high_ratio", "close"],
    "audit": ["time_utc", "command", "result", "prices_to", "prices_sha256", "rules_sha256", "code", "sessions", "trades", "detail"],
}
TEXT = {"date", "portfolio", "side", "symbol", "reason", "entry_date", "sector", "as_of", "for", "time_utc", "command", "result",
        "prices_to", "prices_sha256", "rules_sha256", "code", "detail"}


def log(name, rows):
    path = STATE / f"{name}.csv"
    fresh = not path.exists()
    path.parent.mkdir(exist_ok=True)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS[name], lineterminator="\n")
        if fresh:
            w.writeheader()
        w.writerows(rows)


def stop_level(s, x):
    """The close that triggers the trailing stop, or None for rules without one."""
    return x["peak"] * (1 - s["params"]["trail"]) if s["params"]["trail"] else None


def snapshot(s, day):
    """One row per holding at the close of `day`."""
    out = []
    for sym, x in sorted(s["positions"].items()):
        level = stop_level(s, x)
        out.append({"date": day, "portfolio": s["id"], "symbol": sym, "sector": x["sector"], "qty": x["qty"], "entry_date": x["entry_date"],
                    "entry": round(x["entry"], 2), "last": round(x["last"], 2), "peak": round(x["peak"], 2),
                    "stop_level": None if level is None else round(level, 2), "sell_next": int(x["stop"] or x["sector_due"])})
    return out


def log_signals(as_of, for_day, candidates):
    path = STATE / "signals.csv"
    if path.exists():
        with open(path, newline="") as f:
            if any(r["as_of"] == as_of and r["for"] == for_day for r in csv.DictReader(f)):
                return
    log("signals", [{"as_of": as_of, "for": for_day, "symbol": c["symbol"], "sector": c["sector"], "score": round(c["score"], 5),
                     "volatility": round(c["sigma"], 5), "high_ratio": round(c["high_ratio"], 5), "close": c["close"]} for c in candidates])


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else ""


def audit(command, result, sessions=0, trades=0, detail=""):
    """One line per command that can change the ledger: what ran, on which prices, rules and code."""
    days = D.sessions()
    code = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=D.ROOT, capture_output=True, text=True).stdout.strip()
    log("audit", [{"time_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "command": command, "result": result,
                   "prices_to": str(days[-1]) if days else "", "prices_sha256": _sha(D.DAILY / f"{days[-1]}.csv.gz") if days else "",
                   "rules_sha256": _sha(D.ROOT / "config" / "portfolios.json"), "code": code, "sessions": sessions, "trades": trades,
                   "detail": " ".join(str(detail).split())[:300]}])


def build_db(path=None):
    """Write state/paper.db from the text files. Built beside the old copy and swapped in only when complete."""
    path = path or STATE / "paper.db"
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    try:
        for name, cols in FIELDS.items():
            db.execute(f'CREATE TABLE {name} ({", ".join(f"""\"{c}\" {"TEXT" if c in TEXT else "NUMERIC"}""" for c in cols)})')
            f = STATE / f"{name}.csv"
            if f.exists():
                with open(f, newline="") as h:
                    rows = [[r[c] if r[c] != "" else None for c in cols] for r in csv.DictReader(h)]
                db.executemany(f'INSERT INTO {name} VALUES ({",".join("?" * len(cols))})', rows)
        db.execute("CREATE TABLE portfolios (id TEXT PRIMARY KEY, role TEXT, label TEXT, created TEXT, retired TEXT, params TEXT, cash NUMERIC, equity NUMERIC, last_date TEXT)")
        for p in json.loads((D.ROOT / "config" / "portfolios.json").read_text())["portfolios"]:
            f = STATE / f"{p['id']}.json"
            s = json.loads(f.read_text()) if f.exists() else {}
            db.execute("INSERT INTO portfolios VALUES (?,?,?,?,?,?,?,?,?)", (p["id"], p["role"], p["label"], p["created"], p.get("retired"),
                       json.dumps(p["params"], sort_keys=True), s.get("cash"), s.get("equity"), s.get("last_date")))
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("the new database failed its integrity check")
    finally:
        db.close()
    os.replace(tmp, path)
    return path
