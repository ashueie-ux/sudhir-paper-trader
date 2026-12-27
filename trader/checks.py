"""Company checks from Groww figures. They can only reject a stock, never add one, and only for portfolios with veto on.

The limits are untested judgement calls taken from the style research. They are frozen so the paper test means something.
"""
import json
from datetime import date

from . import data as D

VALID_DAYS = 100
MAX_PE, MIN_ROE, MAX_DEBT = 100, 8, 2


def reasons(f, sector):
    out = []
    if f.get("eps") is not None and f["eps"] <= 0:
        out.append("loss-making over the last 12 months")
    if f.get("pe") is not None and f["pe"] > MAX_PE:
        out.append(f"P/E above {MAX_PE}")
    if f.get("roe") is not None and f["roe"] < MIN_ROE:
        out.append(f"return on equity below {MIN_ROE}%")
    if f.get("debt_to_equity") is not None and f["debt_to_equity"] > MAX_DEBT and sector != "Financial Services":
        out.append(f"debt more than {MAX_DEBT} times equity")
    return out


def needed(candidates, saved, day):
    old = lambda s: s not in saved or (date.fromisoformat(day) - date.fromisoformat(saved[s]["date"])).days > VALID_DAYS
    return [c["symbol"] for c in candidates if old(c["symbol"])]


def record(figures, day):
    """figures: {symbol: {eps, pe, roe, debt_to_equity}} with null for anything Groww does not show."""
    path = D.ROOT / "state" / "checks.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    sec = D.pd.read_csv(D.SECTORS, keep_default_na=False).set_index("symbol").sector
    for s, f in figures.items():
        extra = set(f) - {"eps", "pe", "roe", "debt_to_equity"}
        if extra or any(v is not None and not isinstance(v, (int, float)) for v in f.values()):
            raise SystemExit(f"{s}: only numbers or null for eps, pe, roe and debt_to_equity")
        saved[s] = {"date": day, "rejected": reasons(f, sec.get(s))}
        print(s, saved[s]["rejected"] or "passes")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(dict(sorted(saved.items())), indent=1) + "\n")


def vetoes(saved):
    return {s: v["rejected"] for s, v in saved.items() if v["rejected"]}
