"""Self-improvement with brakes: new rule sets start as separate paper portfolios and are never promoted by code."""
import json

import pandas as pd

from . import data as D

CFG = D.ROOT / "config" / "portfolios.json"
LOG = D.ROOT / "research" / "log.csv"
MAX_CHALLENGERS, MIN_DAYS_BETWEEN = 3, 28
MIN_SESSIONS, MIN_TRADES = 126, 30
RANGES = {"trail": (0.08, 0.30), "trigger": (0.10, 0.30), "pause": (21, 126), "near_high": (0.80, 1.0), "review": (63, 252), "max_positions": (20, 50)}
CHOICES = {"cadence": ("daily", "monthly"), "vol_size": (True, False), "veto": (True, False)}


def _log(day, action, pid, why):
    LOG.parent.mkdir(exist_ok=True)
    row = pd.DataFrame([[day, action, pid, why]], columns=["date", "action", "id", "why"])
    row.to_csv(LOG, mode="a", header=not LOG.exists(), index=False)


def _save(cfg):
    CFG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")


def add_challenger(pid, base, changes, why, day):
    cfg = json.loads(CFG.read_text())
    ps = {p["id"]: p for p in cfg["portfolios"]}
    live = [p for p in ps.values() if p["role"] == "challenger" and not p.get("retired")]
    if pid in ps or not pid.replace("-", "").isalnum():
        raise SystemExit("The ID is taken or not plain letters and digits")
    if len(live) >= MAX_CHALLENGERS:
        raise SystemExit(f"Already {MAX_CHALLENGERS} challengers. Retire one first.")
    added = [p["created"] for p in ps.values() if p["role"] == "challenger" and p["id"] != "S0616-V1"]
    if added and (pd.Timestamp(day) - pd.Timestamp(max(added))).days < MIN_DAYS_BETWEEN:
        raise SystemExit(f"One new challenger every {MIN_DAYS_BETWEEN} days at most")
    params = dict(ps[base]["params"])
    for c in changes:
        k, v = c.split("=", 1)
        if k in RANGES:
            v = type(params[k])(json.loads(v))
            if not RANGES[k][0] <= v <= RANGES[k][1]:
                raise SystemExit(f"{k} must be between {RANGES[k][0]} and {RANGES[k][1]}")
        elif k in CHOICES:
            v = v if k == "cadence" else json.loads(v)
            if v not in CHOICES[k]:
                raise SystemExit(f"{k} must be one of {CHOICES[k]}")
        else:
            raise SystemExit(f"{k} cannot be changed. Allowed: {sorted([*RANGES, *CHOICES])}")
        params[k] = v
    if any(p["params"] == params for p in ps.values()):
        raise SystemExit("These rules have already been tried")
    days = D.sessions()
    created = max(str(days[-1]), day) if days else day
    cfg["portfolios"].append({"id": pid, "role": "challenger", "label": pid, "created": created, "why": why, "params": params})
    _save(cfg)
    _log(day, "added", pid, f"{', '.join(changes)} from {base}: {why}")
    print(f"{pid} starts in cash at the first session after {created}")


def retire(pid, why, day):
    cfg = json.loads(CFG.read_text())
    for p in cfg["portfolios"]:
        if p["id"] == pid and p["role"] == "challenger":
            p["retired"] = day
            _save(cfg)
            _log(day, "retired", pid, why)
            return
    raise SystemExit("Only a challenger can be retired")


def results():
    """Paper results per portfolio, plus how each compares with the default over the same sessions."""
    cfg = json.loads(CFG.read_text())
    st = D.ROOT / "state"
    if not (st / "equity.csv").exists():
        return []
    eq = pd.read_csv(st / "equity.csv")
    tr = pd.read_csv(st / "trades.csv") if (st / "trades.csv").exists() else pd.DataFrame(columns=["portfolio", "side", "pnl"])
    wide = eq.pivot(index="date", columns="portfolio", values="equity")
    dflt = cfg["default"]
    fall = lambda s: float((1 - s / s.cummax()).max())
    out = []
    for p in cfg["portfolios"]:
        if p["id"] not in wide:
            continue
        s = pd.concat([pd.Series([float(cfg["capital"])]), wide[p["id"]].dropna()])
        sold = tr[(tr.portfolio == p["id"]) & (tr.side == "SELL")]
        base = wide[dflt].loc[s.index[1]:s.index[-1]]
        prior = wide[dflt].loc[:s.index[1]].iloc[:-1]
        base = pd.concat([pd.Series([float(prior.iloc[-1]) if len(prior) else float(cfg["capital"])]), base])
        r = {"id": p["id"], "role": p["role"], "retired": p.get("retired"), "sessions": len(s) - 1, "return": float(s.iloc[-1] / s.iloc[0] - 1), "max_fall": fall(s),
             "sales": len(sold), "win_rate": float((sold.pnl > 0).mean()) if len(sold) else None,
             "default_return": float(base.iloc[-1] / base.iloc[0] - 1), "default_max_fall": fall(base)}
        r["checks"] = {f"at least {MIN_SESSIONS} sessions": r["sessions"] >= MIN_SESSIONS, f"at least {MIN_TRADES} completed trades": r["sales"] >= MIN_TRADES,
                       "smaller worst fall than the default": r["max_fall"] < r["default_max_fall"], "return at least as high": r["return"] >= r["default_return"]}
        r["ready_to_propose"] = p["id"] != dflt and p["role"] != "baseline" and not p.get("retired") and all(r["checks"].values())
        out.append(r)
    return out


def show():
    print(json.dumps(results(), indent=1))
