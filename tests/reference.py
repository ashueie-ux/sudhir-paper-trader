"""The original research simulator (retest_sudhir.py, simulate), kept as the yardstick for the live ledger.

Only the ranking noise is removed. Fractional shares, no sector cap and no order cap, as in the research.
"""
import numpy as np


def simulate(close, opens, daily, month_ends, rule, cost):
    trail, cadence, trigger, wait, size_by_vol = rule
    cash = equity = local_peak = 1.0
    restart = -1
    positions, history, exits = {}, [], []
    for t in range(len(close)):
        if t == restart:
            local_peak = equity
        elif trigger and t > restart and equity <= local_peak * (1 - trigger):
            restart = t + wait
        blocked = set()
        for j, (qty, paid, due, top, stop) in list(positions.items()):
            px = opens[t, j]
            if px > 0 and (t < restart or stop or t == due):
                cash += qty * px * (1 - cost)
                exits.append((t, j))
                del positions[j]
                if stop:
                    blocked.add(j)
        if t >= restart and len(positions) < 40 and t in daily:
            pool = [x for x in daily[t] if x[0] not in positions and x[0] not in blocked]
            for m in np.argsort(-np.array([x[2] for x in pool]), kind="stable"):
                if len(positions) >= 40:
                    break
                j, due, _, mult = pool[m]
                target = equity / 40 * (mult if size_by_vol else 1)
                paid = min(cash, target)
                if paid < target / 4:
                    continue
                cash -= paid
                positions[j] = [paid / (opens[t, j] * (1 + cost)), paid, due, opens[t, j], False]
        value = 0.0
        for j, pos in positions.items():
            px = close[t, j]
            value += pos[0] * px
            pos[3] = max(pos[3], px)
            if trail and (cadence == "daily" or month_ends[t]) and px <= pos[3] * (1 - trail):
                pos[4] = True
        equity = cash + value
        local_peak = max(local_peak, equity)
        history.append(equity)
    return np.array(history), exits
