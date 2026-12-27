"""Weekly buy signals and sector strength. Rules match sudhir_claude() in the original backtest."""
import numpy as np
import pandas as pd

HIGH_BARS, VOL_BARS, MOM_BARS, SIGMA_BARS, RANK_SESSIONS = 250, 21, 126, 63, 126
UNIVERSE, SKIP_TOP, MIN_SECTOR, MAX_DELAY = 500, 100, 5, 5


class Signals:
    def __init__(self, p, near_high=0.80):  # the loosest any portfolio may use; each applies its own limit
        self.p = p
        T, N = p.close.shape
        self.week = np.asarray((p.dates - pd.Timestamp("2000-01-03")).days // 7)
        nan = lambda: np.full((T, N), np.nan)
        high, vbase, self.mom, self.sigma = nan(), nan(), nan(), nan()
        for j in range(N):
            k = np.flatnonzero(p.traded[:, j])
            if len(k) < 30:
                continue
            c, h, v = (pd.Series(x[k, j]) for x in (p.close, p.high, p.volume))
            high[k, j] = h.rolling(HIGH_BARS).max()
            vbase[k, j] = v.rolling(VOL_BARS).mean().shift(1)
            self.mom[k, j] = c / c.shift(MOM_BARS) - 1
            self.sigma[k, j] = c.pct_change().rolling(SIGMA_BARS).std(ddof=0) * np.sqrt(248)
        with np.errstate(invalid="ignore"):
            self.high_ratio = p.close / high
            self.near_high = p.close >= near_high * high
            self.busy = p.volume > vbase
        self._universe()
        self._sectors()

    def _universe(self):
        """Top 500 by median daily traded value over the prior 126 sessions, refreshed each January and July."""
        p = self.p
        T, N = p.close.shape
        value = np.nan_to_num(p.close * p.volume)
        half = np.asarray(p.dates.year * 2 + (p.dates.month > 6))
        starts = np.flatnonzero(np.r_[True, half[1:] != half[:-1]])
        self.rank = np.full((T, N), 10 ** 6)
        for a, z in zip(starts, [*starts[1:], T]):
            if a < RANK_SESSIONS:
                continue
            order = np.argsort(-np.median(value[a - RANK_SESSIONS:a], axis=0), kind="stable")
            self.rank[a:z, order] = np.arange(N)
        self.member = self.rank < UNIVERSE

    def _sectors(self):
        p = self.p
        close = pd.DataFrame(p.close).ffill()
        ret = close.pct_change(MOM_BARS, fill_method=None).where(self.member)
        bench = pd.Series(p.index).pct_change(MOM_BARS).values
        groups = {}
        for j, s in enumerate(p.sector):
            if s:
                groups.setdefault(s, []).append(j)
        self.sector_ret = {s: ret[c].median(axis=1).values for s, c in groups.items() if len(c) >= MIN_SECTOR}
        with np.errstate(invalid="ignore"):
            self.strong = {s: r > bench for s, r in self.sector_ret.items()}
        self.bench_ret = bench

    def sector_ok(self, sector, t):
        s = self.strong.get(sector)
        return bool(s is not None and s[t])

    def signal_at(self, t, j):
        return bool(self.member[t, j] and self.rank[t, j] >= SKIP_TOP and self.near_high[t, j] and self.busy[t, j]
                    and self.sector_ok(self.p.sector[j], t))

    def _row(self, s, j):
        return {"symbol": self.p.syms[j], "sector": self.p.sector[j], "signal_date": str(self.p.dates[s].date()),
                "score": float(self.mom[s, j]), "sigma": float(self.sigma[s, j]), "high_ratio": float(self.high_ratio[s, j]), "close": float(self.p.raw_close[s, j])}

    def _ranked(self, rows):
        return sorted(rows, key=lambda r: (-r["score"], r["symbol"]))

    def entries(self, t):
        """Candidates that can be bought at the open of session t, best first."""
        out = []
        for j in np.flatnonzero(self.p.traded[t]):
            for s in range(t - 1, max(t - MAX_DELAY, 0) - 1, -1):
                if self.p.traded[s, j]:  # the last bar before t must also be the last bar of its own week
                    if self.week[s] != self.week[t] and self.signal_at(s, j):
                        out.append(self._row(s, j))
                    break
        return self._ranked(out)

    def upcoming(self, next_week):
        """Candidates for the session after the last one held, whose week number is `next_week`."""
        T = len(self.p.dates)
        out = []
        for j in range(len(self.p.syms)):
            for s in range(T - 1, max(T - MAX_DELAY, 0) - 1, -1):
                if self.p.traded[s, j]:
                    if self.week[s] != next_week and self.signal_at(s, j):
                        out.append(self._row(s, j))
                    break
        return self._ranked(out)


def week_of(day):
    return (pd.Timestamp(day) - pd.Timestamp("2000-01-03")).days // 7
