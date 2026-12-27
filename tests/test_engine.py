import numpy as np
import pandas as pd
import pytest

from tests.reference import simulate
from trader import engine as E

LIMITS = {"max_order": 0.04, "sector_cap": 0.40}
OPEN = {"max_order": 1.0, "sector_cap": 0}
P = {"max_positions": 40, "near_high": 0.9, "review": 126, "trail": 0.15, "cadence": "daily", "trigger": 0.20, "pause": 63, "vol_size": True, "veto": False}


def cand(s, sector="A", score=1.0, sigma=0.35, close=100.0):
    return {"symbol": s, "sector": sector, "score": score, "sigma": sigma, "close": close, "signal_date": "2027-01-01"}


def flat(*syms, px=100.0):
    return {s: (px, px + 1, px - 1, px) for s in syms}


def run(state, day, bars, cands=(), ok=True, limits=LIMITS, **kw):
    return E.step(state, day, bars, list(cands), lambda s: ok, limits, **kw)


@pytest.mark.parametrize("cadence,vol", [("daily", True), ("monthly", False)])
@pytest.mark.parametrize("trigger", [0.04, 0.20])
@pytest.mark.parametrize("seed", range(6))
def test_ledger_matches_original_simulator(cadence, vol, trigger, seed):
    rng = np.random.default_rng(seed)
    T, N, review = 420, 90, 40
    days = pd.bdate_range("2027-01-01", periods=T)
    ret = rng.normal(0, 0.012, (T, 1)) + rng.normal(0.0002, 0.025, (T, N))
    close = 100 * np.exp(np.cumsum(ret, axis=0))
    opens = close * np.exp(rng.normal(0, 0.006, (T, N)))
    traded = rng.random((T, N)) > 0.03
    opens[~traded] = 0
    raw = np.where(traded, close, np.nan)
    close = pd.DataFrame(raw).ffill().bfill().values
    strong = rng.random(T) > 0.4
    bars_of = [np.flatnonzero(traded[:, j]) for j in range(N)]
    daily, live = {}, {}
    for t in range(1, T, 5):
        for j in np.flatnonzero(traded[t]):
            if rng.random() < 0.15:
                k = bars_of[j]
                i = np.searchsorted(k, t)  # the signal sits on the previous own bar
                due = next((k[m + 1] for m in range(i - 1 + review, len(k) - 1, review) if not strong[k[m]]), -1)
                score, sigma = rng.random(), rng.uniform(0.2, 0.8)
                daily.setdefault(t, []).append((j, due, score, np.clip(0.35 / sigma, 0.5, 1.5)))
                live.setdefault(t, []).append(cand(f"S{j:03}", score=score, sigma=sigma, close=1e9))
    month_ends = np.r_[np.diff(days.month) != 0, True]
    want, exits = simulate(close, opens, daily, month_ends, (0.15, cadence, trigger, 63, vol), E.COST)
    st = E.new_state("X", {**P, "cadence": cadence, "trigger": trigger, "vol_size": vol, "review": review}, 1e13)
    got, sold = [], 0
    for t in range(T):
        b = {f"S{j:03}": (opens[t, j], 1e12, 0.0, close[t, j]) for j in np.flatnonzero(traded[t])}
        c = sorted(live.get(t, []), key=lambda r: (-r["score"], r["symbol"]))
        tr, _ = run(st, str(days[t].date()), b, c, ok=bool(strong[t]), limits=OPEN)
        sold += sum(x["side"] == "SELL" for x in tr)
        got.append(st["equity"] / 1e13)
    assert sold == len(exits) > 50
    np.testing.assert_allclose(got, want, rtol=1e-7)


def test_buys_whole_shares_and_charges_cost():
    s = E.new_state("X", P, 1_000_000)
    tr, _ = run(s, "2027-01-04", flat("AAA", px=333.0), [cand("AAA", close=333.0)])
    assert tr[0]["qty"] == 74 and s["cash"] == pytest.approx(1_000_000 - 74 * 333 * 1.002)


def test_limits_skip_and_log():
    s = E.new_state("X", P, 1_000_000)
    names = [f"S{i:02}" for i in range(30)]
    tr, sk = run(s, "2027-01-04", flat(*names), [cand(n) for n in names])
    held = sum(x["qty"] * x["last"] for x in s["positions"].values())
    assert held <= 400_000 and any(k["reason"] == "sector limit reached" for k in sk)
    _, sk = run(E.new_state("X", P, 1_000_000), "2027-01-04", flat("BIG", px=90_000.0), [cand("BIG", close=90_000.0)])
    assert sk[0]["reason"] == "one share costs more than the order size"


def test_stop_sells_next_open_and_blocks_same_day_rebuy():
    s = E.new_state("X", P, 1_000_000)
    run(s, "2027-01-04", flat("AAA"), [cand("AAA")])
    run(s, "2027-01-05", {"AAA": (99, 99, 80, 84)})
    assert s["positions"]["AAA"]["stop"]
    tr, _ = run(s, "2027-01-06", flat("AAA", px=83), [cand("AAA", close=84)])
    assert [t["side"] for t in tr] == ["SELL"] and not s["positions"]


def test_locked_circuits_and_missing_prices_do_not_fill():
    s = E.new_state("X", P, 1_000_000)
    _, sk = run(s, "2027-01-04", {"UP": (105.0, 105.0, 105.0, 105.0)}, [cand("UP")])
    assert sk[0]["reason"] == "locked at upper circuit"
    run(s, "2027-01-05", flat("AAA"), [cand("AAA")])
    run(s, "2027-01-06", {"AAA": (99, 99, 80, 84)})
    run(s, "2027-01-07", {})
    run(s, "2027-01-08", {"AAA": (75.0, 75.0, 75.0, 75.0)})
    assert "AAA" in s["positions"]
    run(s, "2027-01-11", flat("AAA", px=74.0))
    assert "AAA" not in s["positions"]


def test_bonus_keeps_value_and_stop_level():
    s = E.new_state("X", P, 1_000_000)
    run(s, "2027-01-04", flat("AAA"), [cand("AAA")])
    eq = s["equity"]
    E.apply_corporate_action(s, "AAA", 0.5, 50.0)
    run(s, "2027-01-05", flat("AAA", px=50.0))
    assert s["equity"] == pytest.approx(eq) and not s["positions"]["AAA"]["stop"]


def test_veto_only_removes():
    v = {**P, "veto": True}
    s = E.new_state("X", v, 1_000_000)
    tr, sk = run(s, "2027-01-04", flat("AAA", "BBB"), [cand("AAA"), cand("BBB")], vetoes={"AAA": ["loss-making"]})
    assert [t["symbol"] for t in tr] == ["BBB"] and "loss-making" in sk[0]["reason"]


def test_switches():
    s = E.new_state("X", P, 1_000_000)
    assert not run(s, "2027-01-04", flat("AAA"), [cand("AAA")], halt_buys=True)[0]
    run(s, "2027-01-05", flat("AAA"), [cand("AAA")])
    run(s, "2027-01-06", {"AAA": (99, 99, 80, 84)})
    assert not run(s, "2027-01-07", flat("AAA", px=83), halt_all=True)[0]
    assert run(s, "2027-01-08", flat("AAA", px=83))[0][0]["side"] == "SELL"


def test_same_day_twice_is_refused():
    s = E.new_state("X", P, 1_000_000)
    run(s, "2027-01-04", {})
    with pytest.raises(ValueError):
        run(s, "2027-01-04", {})


def test_plan_matches_what_step_does():
    s = E.new_state("X", P, 1_000_000)
    c = [cand("AAA"), cand("BBB", sigma=0.9)]
    pl = E.plan(s, "2027-01-04", c, LIMITS)
    tr, _ = run(s, "2027-01-04", flat("AAA", "BBB"), c)
    assert [(b["symbol"], b["qty"]) for b in pl["buy"]] == [(t["symbol"], t["qty"]) for t in tr]
