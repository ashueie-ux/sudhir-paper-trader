"""The paper ledger. One call to step() moves one portfolio through one market session.

Everything is decided from earlier closes and filled at the session's opening price. There is no broker code here.
"""
import math

COST = 0.002  # charged on every buy and every sale


def new_state(pid, params, capital):
    return {"id": pid, "params": params, "capital": capital, "cash": float(capital), "equity": float(capital), "local_peak": float(capital),
            "peak": float(capital), "max_drawdown": 0.0, "pause_left": 0, "last_date": None, "positions": {}}


def size_factor(params, sigma):
    if not params["vol_size"]:
        return 1.0
    return min(1.5, max(0.5, 0.35 / sigma))


def due_sales(state, day):
    """Positions to sell at the open of `day`, with the reason. Also says whether the portfolio is, or becomes, paused."""
    P, pos = state["params"], state["positions"]
    paused = state["pause_left"] > 1
    fresh = False
    if state["pause_left"] == 0 and P["trigger"] and state["equity"] <= state["local_peak"] * (1 - P["trigger"]):
        paused = fresh = True
    if paused:
        return {s: "portfolio loss limit" for s in pos}, True, fresh
    month_turned = state["last_date"] is not None and state["last_date"][:7] != day[:7]
    out = {}
    for s, x in pos.items():
        if x["stop"] or (P["cadence"] == "monthly" and month_turned and x["last"] <= x["peak"] * (1 - P["trail"])):
            out[s] = "trailing stop"
        elif x["sector_due"]:
            out[s] = "sector weakness"
    return out, False, False


def order_budget(state, sector_value, c, cash, limits):
    """Rupees to spend on a candidate, or the reason it is skipped."""
    P, eq = state["params"], state["equity"]
    target = eq / P["max_positions"] * size_factor(P, c["sigma"])
    if cash < target / 4:
        return 0, "not enough cash"
    budget = min(cash, target, limits["max_order"] * eq)
    if limits["sector_cap"] and sector_value.get(c["sector"], 0) + budget > limits["sector_cap"] * eq:
        return 0, "sector limit reached"
    return budget, None


def apply_corporate_action(state, symbol, factor, price):
    """A split, bonus or demerger that multiplies the price by `factor`. Part shares are paid out in cash."""
    x = state["positions"].get(symbol)
    if not x:
        return
    shares = x["qty"] / factor
    x["qty"] = math.floor(shares + 1e-6)
    state["cash"] += max(0.0, shares - x["qty"]) * price
    for k in ("entry", "peak", "last"):
        x[k] *= factor


def step(state, day, bars, candidates, sector_ok, limits, vetoes=None, halt_buys=False, halt_all=False):
    """bars: symbol -> (open, high, low, close) as traded that day. Returns (trades, skips)."""
    P, pos, sid = state["params"], state["positions"], state["id"]
    if state["last_date"] and day <= state["last_date"]:
        raise ValueError(f"{sid} has already processed {day}")
    trades, skips = [], []
    skip = lambda s, why: skips.append({"date": day, "portfolio": sid, "symbol": s, "reason": why})

    # 1. exits at the open
    sales, paused, fresh = due_sales(state, day)
    if state["pause_left"] == 1:
        state["local_peak"] = state["equity"]
    state["pause_left"] = P["pause"] if fresh else max(0, state["pause_left"] - 1)
    stopped = set()
    for s, why in ({} if halt_all else sales).items():
        x, b = pos[s], bars.get(s)
        if why == "trailing stop":
            x["stop"] = True
        if b is None:
            skip(s, "sale waiting: no trading")
            continue
        if b[1] == b[2] and b[0] < x["last"] * 0.981:
            skip(s, "sale waiting: locked at lower circuit")
            continue
        got = x["qty"] * b[0] * (1 - COST)
        state["cash"] += got
        trades.append({"date": day, "portfolio": sid, "side": "SELL", "symbol": s, "qty": x["qty"], "price": round(b[0], 2), "value": round(got, 2),
                       "reason": why, "entry_date": x["entry_date"], "pnl": round(got - x["paid"], 2), "pnl_pct": round(got / x["paid"] - 1, 5)})
        del pos[s]
        if why == "trailing stop":
            stopped.add(s)

    # 2. entries at the open
    if not paused and not halt_all:
        sector_value = {}
        for x in pos.values():
            sector_value[x["sector"]] = sector_value.get(x["sector"], 0) + x["qty"] * x["last"]
        for c in candidates:
            s, b = c["symbol"], bars[c["symbol"]]
            if s in pos or s in stopped:
                continue
            if halt_buys:
                skip(s, "buying is switched off")
                continue
            if len(pos) >= P["max_positions"]:
                skip(s, "no free slot")
                continue
            if P.get("veto") and (vetoes or {}).get(s):
                skip(s, "company check: " + "; ".join(vetoes[s]))
                continue
            if b[1] == b[2] and b[0] > c["close"] * 1.019:
                skip(s, "locked at upper circuit")
                continue
            budget, why = order_budget(state, sector_value, c, state["cash"], limits)
            qty = math.floor(budget / (b[0] * (1 + COST)))
            if why or qty < 1:
                skip(s, why or "one share costs more than the order size")
                continue
            paid = qty * b[0] * (1 + COST)
            state["cash"] -= paid
            sector_value[c["sector"]] = sector_value.get(c["sector"], 0) + qty * b[0]
            pos[s] = {"qty": qty, "entry_date": day, "entry": b[0], "paid": paid, "peak": b[0], "last": b[0], "sector": c["sector"],
                      "signal_date": c["signal_date"], "bars": 0, "stop": False, "sector_due": False, "idle": 0}
            trades.append({"date": day, "portfolio": sid, "side": "BUY", "symbol": s, "qty": qty, "price": round(b[0], 2), "value": round(paid, 2),
                           "reason": f"signal {c['signal_date']}", "entry_date": day, "pnl": None, "pnl_pct": None})

    # 3. closing marks
    for s, x in pos.items():
        b = bars.get(s)
        x["idle"] = 0 if b else x["idle"] + 1
        if b:
            x["last"] = b[3]
            x["bars"] += 1
            if P["review"] and x["bars"] % P["review"] == 0 and not sector_ok(x["sector"]):
                x["sector_due"] = True
        x["peak"] = max(x["peak"], x["last"])
        if P["cadence"] == "daily" and x["last"] <= x["peak"] * (1 - P["trail"]):
            x["stop"] = True
    state["equity"] = state["cash"] + sum(x["qty"] * x["last"] for x in pos.values())
    state["local_peak"] = max(state["local_peak"], state["equity"])
    state["peak"] = max(state["peak"], state["equity"])
    state["max_drawdown"] = max(state["max_drawdown"], 1 - state["equity"] / state["peak"])
    state["last_date"] = day
    return trades, skips


def plan(state, day, candidates, limits, vetoes=None, halt_buys=False, halt_all=False):
    """Orders expected at the open of `day`, sized on the last close. The real quantity is set by the opening price."""
    sales, paused, _ = due_sales(state, day)
    if halt_all:
        return {"sell": [], "buy": [], "paused": paused}
    P, pos = state["params"], state["positions"]
    keep = {s: x for s, x in pos.items() if s not in sales}
    cash = state["cash"] + sum(pos[s]["qty"] * pos[s]["last"] * (1 - COST) for s in sales)
    sector_value = {}
    for x in keep.values():
        sector_value[x["sector"]] = sector_value.get(x["sector"], 0) + x["qty"] * x["last"]
    buys, slots = [], P["max_positions"] - len(keep)
    for c in [] if paused or halt_buys else candidates:
        s = c["symbol"]
        if s in keep or sales.get(s) == "trailing stop" or slots < 1 or (P.get("veto") and (vetoes or {}).get(s)):
            continue
        budget, why = order_budget(state, sector_value, c, cash, limits)
        qty = math.floor(budget / (c["close"] * (1 + COST)))
        if why or qty < 1:
            continue
        cost = qty * c["close"] * (1 + COST)
        cash -= cost
        slots -= 1
        sector_value[c["sector"]] = sector_value.get(c["sector"], 0) + qty * c["close"]
        buys.append({"symbol": s, "qty": qty, "close": c["close"], "value": round(cost), "sector": c["sector"]})
    return {"sell": [{"symbol": s, "qty": pos[s]["qty"], "close": pos[s]["last"], "reason": w} for s, w in sales.items()], "buy": buys, "paused": paused}
