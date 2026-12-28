"""Daily NSE prices: download, corporate-action adjustments and the price panel.

Raw prices are stored exactly as NSE published them, one small file per session.
Adjustments live in data/adjustments.csv and are applied on load, never written back.
"""
import csv, gzip, io, json, re, time, urllib.error, urllib.parse, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DAILY = ROOT / "data" / "daily"
INDEX = ROOT / "data" / "index.csv"
ADJ = ROOT / "data" / "adjustments.csv"
RENAMES = ROOT / "data" / "renames.csv"
STOCKS = ROOT / "data" / "stocks.csv"
SECTORS = ROOT / "config" / "sectors.csv"
NSE = "https://nsearchives.nseindia.com"
PRICE = ["open", "high", "low", "close"]


class DataError(Exception):
    """Data is missing or wrong. The run must stop without trading."""


def get(url, tries=4):
    """Return bytes, or None for a 404. Any other failure raises DataError."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for k in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = e
        if k < tries - 1:
            time.sleep(2 ** k)
    raise DataError(f"Could not download {url}: {err}")


# ---------------------------------------------------------------- download

def parse_bhavcopy(raw, day):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        d = pd.read_csv(z.open(z.namelist()[0]), low_memory=False)
    d = d[(d.FinInstrmTp == "STK") & d.SctySrs.isin(["EQ", "BE", "BZ"])]
    if d.empty:
        raise DataError(f"NSE file for {day} is empty")
    if date.fromisoformat(d.TradDt.iloc[0]) != day:
        return None
    out = pd.DataFrame({"symbol": d.TckrSymb.str.strip(), "open": d.OpnPric, "high": d.HghPric, "low": d.LwPric,
                        "close": d.ClsPric, "volume": d.TtlTradgVol})
    out = out[(out[PRICE] > 0).all(axis=1) & (out.volume > 0)]
    if len(out) < 1000:
        raise DataError(f"NSE file for {day} has only {len(out)} stocks")
    return out.sort_values("volume", ascending=False).drop_duplicates("symbol").sort_values("symbol")


def index_closes(day):
    """Nifty 500 and Nifty 50 closes. NSE posts its index file late in the evening, so Yahoo covers the gap until then."""
    raw = get(f"{NSE}/content/indices/ind_close_all_{day:%d%m%Y}.csv")
    if raw:
        ix = pd.read_csv(io.BytesIO(raw)).set_index("Index Name")
        if pd.to_datetime(ix["Index Date"].iloc[0], dayfirst=True).date() == day:
            c = ix["Closing Index Value"]
            return float(c["Nifty 500"]), float(c["Nifty 50"]), "NSE"
    out = []
    for sym in ("%5ECRSLDX", "%5ENSEI"):
        raw = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1mo&interval=1d")
        r = json.loads(raw)["chart"]["result"][0] if raw else {"timestamp": []}
        px = {pd.Timestamp(t, unit="s", tz="UTC").tz_convert("Asia/Kolkata").date(): c
              for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"])} if r["timestamp"] else {}
        if not px.get(day):
            raise DataError(f"No index close for {day} yet, from NSE or Yahoo")
        out.append(round(px[day], 2))
    return (*out, "Yahoo")


def fetch_day(day):
    """Download one session. Returns (index row, bars), or None when NSE has no session on that date."""
    raw = get(f"{NSE}/content/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip")
    bars = parse_bhavcopy(raw, day) if raw else None
    if bars is None:
        return None
    n500, n50, src = index_closes(day)
    return {"date": str(day), "nifty500": n500, "nifty50": n50, "source": src}, bars


def sessions():
    return [date.fromisoformat(p.name[:10]) for p in sorted(DAILY.glob("*.csv.gz"))]


def update(until, start=None, workers=12):
    """Fetch every session after the last one stored, up to and including `until`. Returns the new session dates."""
    have = sessions()
    d0 = have[-1] + timedelta(1) if have else start
    days = [d0 + timedelta(i) for i in range((until - d0).days + 1)]
    with ThreadPoolExecutor(workers) as ex:
        got = [r for r in ex.map(fetch_day, days) if r]
    if got:
        old = [pd.read_csv(INDEX)] if INDEX.exists() else []
        pd.concat(old + [pd.DataFrame([r for r, _ in got])]).drop_duplicates("date", keep="last").sort_values("date").to_csv(INDEX, index=False)
    for row, bars in got:  # the index is saved first, so a stored session always has its index close
        with open(DAILY / f"{row['date']}.csv.gz", "wb") as f, gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as z:
            z.write(bars.to_csv(index=False).encode())
    return [r["date"] for r, _ in got]


def refresh_reference():
    """Current NSE stock list (excludes ETFs and funds), symbol changes, and sectors for newly listed stocks."""
    raw = get(f"{NSE}/content/equities/EQUITY_L.csv")
    if raw:
        d = pd.read_csv(io.BytesIO(raw), skipinitialspace=True, keep_default_na=False)
        now = pd.DataFrame({"symbol": d["SYMBOL"].str.strip(), "name": d["NAME OF COMPANY"].str.strip()})
        # delisted stocks stay in the list through the frozen sector map, so past rankings do not change
        gone = [s for s in pd.read_csv(SECTORS, keep_default_na=False).symbol if s not in set(now.symbol)]
        pd.concat([now, pd.DataFrame({"symbol": gone, "name": ""})]).sort_values("symbol").to_csv(STOCKS, index=False)
    raw = get(f"{NSE}/content/equities/symbolchange.csv")
    if raw:
        rows = [r for r in csv.reader(io.StringIO(raw.decode("latin-1"))) if len(r) >= 4]
        d = pd.DataFrame([(r[-3].strip(), r[-2].strip(), r[-1].strip()) for r in rows], columns=["old", "new", "date"])
        d["date"] = pd.to_datetime(d.date, format="%d-%b-%Y", errors="coerce")
        d = d[d.date >= "2025-01-01"].sort_values(["date", "old"])
        d.to_csv(RENAMES, index=False, date_format="%Y-%m-%d")
    raw = get(f"{NSE}/content/indices/ind_niftytotalmarket_list.csv")
    if raw:
        sec = pd.read_csv(SECTORS)
        new = pd.read_csv(io.BytesIO(raw))
        new = new[~new.Symbol.isin(sec.symbol)]
        alias = {"Oil, Gas & Consumable Fuels": "Oil Gas & Consumable Fuels",
                 "Media, Entertainment & Publication": "Media Entertainment & Publication"}
        add = pd.DataFrame({"symbol": new.Symbol, "sector": new.Industry.replace(alias), "source": f"NSE {date.today()}"})
        if len(add):
            pd.concat([sec, add]).sort_values("symbol").to_csv(SECTORS, index=False)


# ---------------------------------------------------------------- corporate actions

def yahoo_splits(symbol, since):
    """Splits and bonuses since a date, as (ex-date, price factor). None if Yahoo does not know the symbol."""
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}.NS?range=2y&interval=1mo&events=splits"
    raw = get(u, tries=3)
    if raw is None:
        return None
    r = (json.loads(raw)["chart"]["result"] or [{}])[0]
    out = []
    for e in r.get("events", {}).get("splits", {}).values():
        d = (pd.Timestamp(e["date"], unit="s", tz="UTC").tz_convert("Asia/Kolkata")).date()
        if d >= since and e["numerator"] > 0:
            out.append((d, e["denominator"] / e["numerator"]))
    return out


def yahoo_quote(symbol, day):
    """Today's opening, latest and previous closing price, or None if Yahoo has nothing dated `day`."""
    raw = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}.NS?range=1d&interval=1d", tries=2)
    r = (json.loads(raw)["chart"]["result"] or [None])[0] if raw else None
    if not r or not r.get("timestamp"):
        return None
    if str(pd.Timestamp(r["timestamp"][-1], unit="s", tz="UTC").tz_convert("Asia/Kolkata").date()) != day:
        return None
    m, opened = r["meta"], r["indicators"]["quote"][0]["open"][-1]
    if not opened:
        return None
    return {"open": round(opened, 2), "ltp": m["regularMarketPrice"], "prev_close": m["chartPreviousClose"], "source": "Yahoo"}


def read_adjustments():
    if not ADJ.exists():
        return pd.DataFrame(columns=["symbol", "date", "factor", "kind", "source"])
    return pd.read_csv(ADJ)


def add_adjustments(rows):
    """rows: (symbol, date, factor, kind, source). The first record for a symbol and date wins."""
    d = pd.concat([read_adjustments(), pd.DataFrame(rows, columns=["symbol", "date", "factor", "kind", "source"])])
    d["date"] = d.date.astype(str)
    d.drop_duplicates(["symbol", "date"]).sort_values(["date", "symbol"]).to_csv(ADJ, index=False)


def replace_adjustments(rows, drop=()):
    """Like add_adjustments, but these rows win over what is recorded. `drop` lists extra (symbol, date) pairs to remove."""
    gone, d = {x[:2] for x in rows} | set(drop), read_adjustments()
    d[np.array([k not in gone for k in zip(d.symbol, d.date.astype(str))], bool)].to_csv(ADJ, index=False)
    add_adjustments(rows)


def refresh_splits(symbols, since):
    def one(s):
        try:
            return [(s, str(d), f, "split", "Yahoo") for d, f in (yahoo_splits(s, since) or [])], None
        except DataError as e:
            return [], f"{s}: {e}"
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, symbols))
    rows = [r for a, _ in res for r in a]
    if rows:
        add_adjustments(rows)
    return [e for _, e in res if e]


def purpose_factor(text):
    """Price factor of a split or bonus from NSE's wording, or None. 'BONUS 1:1' gives 0.5."""
    t, f = str(text).upper(), 1.0
    m = re.search(r"BON\w*\s*-?\s*(\d+)\s*:\s*(\d+)", t)
    if m:
        f *= int(m[2]) / (int(m[1]) + int(m[2]))
    m = re.search(r"(?:FV|SPL|SUB|CONS)[^:]*?R[SE]\.?\s?(\d+(?:\.\d+)?)[/\- ]*\s?TO\s?R[SE]\.?\s?(\d+(?:\.\d+)?)", t)
    if m:
        f *= float(m[2]) / float(m[1])
    return None if f == 1.0 else f


def nse_actions(day):
    """Splits and bonuses in the list NSE published on `day`: {(symbol, ex-date): (factor, wording)}. It covers the coming days."""
    raw = get(f"{NSE}/archives/equities/bhavcopy/pr/PR{day:%d%m%y}.zip")
    if not raw:
        return {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next((n for n in z.namelist() if n.lower().startswith("bc")), None)
        d = pd.read_csv(z.open(name), dtype=str, encoding="latin-1", keep_default_na=False) if name else pd.DataFrame()
    d.columns = [c.strip().upper() for c in d.columns]
    if not {"SYMBOL", "EX_DT", "PURPOSE"} <= set(d.columns):
        raise DataError(f"NSE's corporate-action list for {day} has changed its layout")
    found = {}
    for sym, ex, why in zip(d.SYMBOL.str.strip(), d.EX_DT.str.strip(), d.PURPOSE.str.strip()):
        f, when = purpose_factor(why), pd.to_datetime(ex, format="%d/%m/%Y" if "/" in ex else "%Y-%m-%d", errors="coerce")
        if f and not pd.isna(when):
            found.setdefault((sym, str(when.date())), {})[why] = f
    # one line per event, so a split and a bonus on the same day multiply
    return {k: (float(np.prod(list(e.values()))), " and ".join(sorted(e))) for k, e in found.items()}


def reconcile(p, actions, applied=()):
    """Correct recorded splits from NSE's list. Where the two differ, the factor closer to the actual opening jump is kept.

    applied: (symbol, date) pairs already booked in a ledger. They are reported and never changed here.
    """
    ren, book = read_renames(), read_adjustments()
    old = {(r.symbol, str(r.date)): r for r in book.itertuples()}
    rows, notes, drop = [], [], []
    for (sym, ex), (f, words) in sorted(actions.items()):
        sym = renamed(sym, ex, ren)
        j, t = p.col.get(sym), int(p.dates.searchsorted(pd.Timestamp(ex)))
        if j is None or not 0 < t < len(p.dates) or not p.traded[t:, j].any() or not p.traded[:t, j].any():
            continue
        first = t + int(np.argmax(p.traded[t:, j]))
        opened = str(p.dates[first].date())
        r = old.get((sym, ex))
        if r is None and opened != ex and getattr(old.get((sym, opened)), "kind", "") == "gap":
            r = old[sym, opened]  # no trading on the ex-date, so the jump was recorded on the next session
        if r is not None and str(r.date) == ex and abs(r.factor / f - 1) <= 0.001:
            continue
        jump = p.raw_open[first, j] / p.raw_close[np.flatnonzero(p.traded[:t, j])[-1], j]
        far = lambda x: abs(np.log(jump / x))
        if far(f) >= 0.3 or (r is not None and r.kind != "gap" and far(f) > far(r.factor)):
            notes.append(f"CHECK: {sym} {ex}: NSE says {words} (factor {f:.4g}) but the price opened at {jump:.4g} of the last close")
        elif r is not None and (sym, str(r.date)) in applied:
            notes.append(f"CHECK: {sym} {ex}: NSE says {words} (factor {f:.4g}) but {r.factor:.4g} is already booked in a portfolio")
        else:
            rows.append((sym, ex, f, "split", f"NSE: {words}"))
            if r is not None:
                drop.append((sym, str(r.date)))
            notes.append(f"From NSE: {sym} {ex} {words}, factor {f:.4g}" + ("" if r is None else f" replaces {r.factor:.4g} ({r.kind}, {r.source})"))
    if rows:
        replace_adjustments(rows, drop)
    return notes


# ---------------------------------------------------------------- panel

class Panel:
    """Dates x symbols arrays. `raw_*` are as traded; the others are adjusted for signals."""

    def __init__(self, dates, syms, raw, index, sectors, adjustments):
        self.dates = pd.DatetimeIndex(dates)
        self.syms = list(syms)
        self.col = {s: j for j, s in enumerate(self.syms)}
        self.raw_open, self.raw_high, self.raw_low, self.raw_close, self.raw_volume = (raw[k] for k in PRICE + ["volume"])
        self.traded = ~np.isnan(self.raw_close)
        f = np.ones_like(self.raw_close)
        self.factors = {}
        for a in adjustments.itertuples():
            if a.symbol in self.col and a.factor != 1:
                t = self.dates.searchsorted(pd.Timestamp(a.date))
                if 0 < t < len(self.dates):
                    f[:t, self.col[a.symbol]] *= a.factor
                    self.factors[(t, a.symbol)] = self.factors.get((t, a.symbol), 1.0) * a.factor
        self.close, self.high, self.volume = self.raw_close * f, self.raw_high * f, self.raw_volume / f
        self.index = np.asarray(index, float)
        self.sector = [sectors.get(s) for s in self.syms]


def renamed(symbol, when, renames):
    """Follow symbol changes that took effect after `when`."""
    for r in renames.itertuples():
        if r.old == symbol and str(r.date) > str(when):
            symbol = r.new
    return symbol


def read_renames():
    return pd.read_csv(RENAMES) if RENAMES.exists() else pd.DataFrame(columns=["old", "new", "date"])


def load(until=None):
    days = [d for d in sessions() if until is None or d <= until]
    ren = read_renames()
    frames = []
    for d in days:
        x = pd.read_csv(DAILY / f"{d}.csv.gz", keep_default_na=False)
        live = ren[ren.date > str(d)]
        if len(live):
            m = {s: renamed(s, d, live) for s in live.old}
            x["symbol"] = x.symbol.replace(m)
            x = x.drop_duplicates("symbol")
        x["date"] = d
        frames.append(x)
    long = pd.concat(frames)
    ok = set(pd.read_csv(STOCKS, keep_default_na=False).symbol)
    long = long[long.symbol.isin(ok)]
    wide = {k: long.pivot(index="date", columns="symbol", values=k).sort_index(axis=1) for k in PRICE + ["volume"]}
    ix = pd.read_csv(INDEX).set_index("date").nifty500.reindex([str(d) for d in days])
    if ix.isna().any():
        raise DataError(f"Nifty 500 close missing for {list(ix.index[ix.isna()])}")
    sec = pd.read_csv(SECTORS, keep_default_na=False)
    sectors = {}
    for s, v in zip(sec.symbol, sec.sector):
        sectors[renamed(s, "2026-12-24", ren)] = v
    return Panel(pd.to_datetime([str(d) for d in days]), wide["close"].columns, {k: v.values.astype(float) for k, v in wide.items()}, ix.values,
                 sectors, read_adjustments())


def find_gaps(p, first=1):
    """Overnight jumps beyond exchange limits that no recorded adjustment explains (same thresholds as the backtest)."""
    out = []
    for j, s in enumerate(p.syms):
        k = np.flatnonzero(p.traded[:, j])
        if len(k) < 7:
            continue
        adj = p.close[k, j] / p.raw_close[k, j]
        o, c = p.raw_open[k, j] * adj, p.close[k, j]
        g = o[1:] / c[:-1]
        days = np.diff(p.dates.values[k]).astype("timedelta64[D]").astype(int)
        hit = ((g < 0.785) | (g > 1.45)) & (np.arange(len(g)) > 5) & ((days <= 10) | (g > 2) | (g < 0.5))
        out += [(s, str(p.dates[k[i + 1]].date()), float(g[i])) for i in np.flatnonzero(hit) if k[i + 1] >= first]
    return out
