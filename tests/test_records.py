import csv
import json
import sqlite3

import openpyxl
import pytest

from tests.test_engine import LIMITS, cand, flat
from trader import data as D, engine as E, excel, records, report, review, run

BASE = next(p for p in run.config()["portfolios"] if p["role"] == "baseline")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An empty copy of the project folders, so no test touches the real ledger."""
    for sub in ("state", "config", "docs", "data/daily"):
        (tmp_path / sub).mkdir(parents=True)
    for f in ("portfolios.json", "control.json"):
        (tmp_path / "config" / f).write_text((D.ROOT / "config" / f).read_text())
    (tmp_path / "trader").mkdir()
    (tmp_path / "trader" / "dashboard.html").write_text((D.ROOT / "trader" / "dashboard.html").read_text())
    monkeypatch.setattr(D, "ROOT", tmp_path)
    monkeypatch.setattr(D, "DAILY", tmp_path / "data" / "daily")
    for m in (records, report, excel, run):
        monkeypatch.setattr(m, "STATE", tmp_path / "state")
    for m in (report, run):
        monkeypatch.setattr(m, "ROOT", tmp_path)
    monkeypatch.setattr(report, "DOCS", tmp_path / "docs")
    monkeypatch.setattr(review, "CFG", tmp_path / "config" / "portfolios.json")
    return tmp_path


def book(home):
    """Two sessions in every portfolio, written the way `close` writes them."""
    cfg = run.config()
    for q in cfg["portfolios"]:
        s = run.load_state(q, cfg)
        s["start_index"] = 100.0
        for day, px in (("2027-01-04", 100.0), ("2027-01-05", 84.0)):
            tr, sk = E.step(s, day, flat("AAA", px=px), [cand("AAA")] if px == 100 else [], lambda x: True, LIMITS)
            records.log("trades", tr)
            records.log("skips", sk)
            records.log("equity", [{"date": day, "portfolio": q["id"], "equity": s["equity"], "cash": s["cash"], "holdings": len(s["positions"]), "drawdown": 0, "nifty500": 100}])
            records.log("holdings", records.snapshot(s, day))
        run.write(run.STATE / f"{q['id']}.json", s)
    run.write(run.STATE / "plan.json", {"as_of": "2027-01-05", "for": "2027-01-06", "portfolios": {}})
    return cfg


def test_baseline_never_stops_or_pauses():
    s = E.new_state("B", BASE["params"], 1_000_000)
    E.step(s, "2027-01-04", flat("AAA"), [cand("AAA")], lambda x: True, LIMITS)
    for i, px in enumerate((60.0, 30.0, 10.0)):
        tr, _ = E.step(s, f"2027-0{i + 2}-01", flat("AAA", px=px), [], lambda x: True, LIMITS)
        assert not tr
    assert s["positions"]["AAA"]["qty"] and s["pause_left"] == 0 and records.stop_level(s, s["positions"]["AAA"]) is None
    assert not report.warnings(s, "B", 0.4)


def test_baseline_still_sells_on_sector_weakness():
    s = E.new_state("B", {**BASE["params"], "review": 1}, 1_000_000)
    E.step(s, "2027-01-04", flat("AAA"), [cand("AAA")], lambda x: False, LIMITS)
    tr, _ = E.step(s, "2027-01-05", flat("AAA"), [], lambda x: False, LIMITS)
    assert tr[0]["reason"] == "sector weakness"


def test_database_equals_the_ledger_and_rebuilds(home):
    book(home)
    for _ in range(2):  # a second build replaces the first and adds nothing
        db = sqlite3.connect(records.build_db())
        for name in ("trades", "skips", "equity", "holdings"):
            f = home / "state" / f"{name}.csv"
            rows = list(csv.DictReader(open(f, newline=""))) if f.exists() else []
            assert db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] == len(rows)
        for pid, cash, equity, value in db.execute("SELECT p.id, p.cash, p.equity, SUM(h.qty * h.last) FROM portfolios p JOIN holdings h ON h.portfolio = p.id AND h.date = p.last_date GROUP BY p.id"):
            assert cash + value == pytest.approx(equity)
        db.close()


def test_excel_shows_the_ledger(home):
    cfg = book(home)
    wb = openpyxl.load_workbook(report.excel_report())
    top = {r[0]: r for r in wb["Summary"].iter_rows(min_row=2, max_row=len(cfg["portfolios"]) + 1, values_only=True)}
    for p in cfg["portfolios"]:
        assert top[p["label"]][2] == pytest.approx(run.load_state(p, cfg)["equity"])
    stops = {r[0]: r for r in wb["Holdings and stops"].iter_rows(min_row=2, values_only=True)}
    assert stops["S0616-L1"][9] == 85 and stops["S0616-L1"][11] == "Sell" and stops["S0000-L1"][9] is None


def test_excel_never_turns_data_into_a_formula(home):
    book(home)
    run.write(run.STATE / "alerts.json", {"alerts": ["=1+1"]})
    cell = openpyxl.load_workbook(report.excel_report())["Risk warnings"]["A2"]
    assert cell.value == "=1+1" and cell.data_type == "s"


def test_a_broken_report_never_blocks_the_ledger(home, monkeypatch):
    book(home)
    before = {f.name: f.read_bytes() for f in (home / "state").glob("S*.json")}
    monkeypatch.setattr(report, "excel_report", lambda: 1 / 0)
    alerts = run.extras("2027-01-05", [])
    assert "Excel report could not be updated" in alerts[0] and (home / "docs" / "index.html").exists() and (home / "state" / "paper.db").exists()
    assert before == {f.name: f.read_bytes() for f in (home / "state").glob("S*.json")}


def test_signals_are_logged_once(home):
    c = [{**cand("AAA"), "high_ratio": 0.95}]
    records.log_signals("2027-01-05", "2027-01-06", c)
    records.log_signals("2027-01-05", "2027-01-06", c)
    assert len(list(csv.DictReader(open(home / "state" / "signals.csv", newline="")))) == 1


def test_audit_records_the_rules_and_the_result(home):
    records.audit("close", "ok", 1, 2, "plan\nfor tomorrow")
    r = list(csv.DictReader(open(home / "state" / "audit.csv", newline="")))[0]
    assert r["result"] == "ok" and r["rules_sha256"] and r["detail"] == "plan for tomorrow"


def test_baseline_is_never_proposed(home):
    book(home)
    assert not next(r for r in review.results() if r["id"] == BASE["id"])["ready_to_propose"]
