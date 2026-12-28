import json

import pytest

from tests.test_records import home  # noqa: F401
from trader import data as D, report, run

DAY = "2026-12-28"
QUOTE = {"open": 101.0, "ltp": 102.0, "prev_close": 100.0}


@pytest.fixture
def yahoo(monkeypatch):
    asked = []
    monkeypatch.setattr(D, "yahoo_quote", lambda s, day: asked.append(s) or {**QUOTE, "source": "Yahoo"})
    return asked


def test_groww_first_then_nse(yahoo):
    px = run.live_prices({"AAA": QUOTE, "BBB": {**QUOTE, "source": "NSE", "time": DAY + " 09:27:01"}}, {"AAA", "BBB"}, DAY)
    assert [px[s]["source"] for s in ("AAA", "BBB")] == ["Groww", "NSE"] and not yahoo


def test_old_or_undated_nse_prices_are_refused(yahoo):
    px = run.live_prices({"AAA": {**QUOTE, "source": "NSE", "time": "2026-12-24 15:59:00"}, "BBB": {**QUOTE, "source": "NSE"}}, {"AAA", "BBB"}, DAY)
    assert yahoo == ["AAA", "BBB"] and px["AAA"]["source"] == "Yahoo"


def test_every_source_down_still_finishes(monkeypatch):
    def down(s, day):
        raise D.DataError("down")
    monkeypatch.setattr(D, "yahoo_quote", down)
    assert run.live_prices({}, {"AAA"}, DAY) == {}


def test_morning_email_without_groww(home, yahoo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(run, "today", lambda: DAY)
    monkeypatch.setattr(report, "OUT", home / "out")
    buy = {"symbol": "AAA", "qty": 1, "close": 100.0, "value": 100, "sector": "A"}
    run.write(run.STATE / "plan.json", {"as_of": "2026-12-24", "for": DAY, "portfolios": {"S0616-L1": {"sell": [], "buy": [buy], "paused": False}}})
    (home / "live.json").write_text(json.dumps({"AAA": {**QUOTE, "source": "NSE", "time": DAY + " 09:27:01"}}))
    run.live(home / "live.json")
    mail = json.loads((home / "out" / "email.json").read_text())
    assert "opening price (NSE)" in mail["html"] and "reconnect Groww" in mail["html"] and "+1.0%" in mail["html"]
    assert json.loads((run.STATE / "live_opens.json").read_text())["source"] == {"AAA": "NSE"}


def test_all_sources_down_email_says_not_available(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(run, "today", lambda: DAY)
    monkeypatch.setattr(report, "OUT", home / "out")
    monkeypatch.setattr(D, "yahoo_quote", lambda s, day: None)
    buy = {"symbol": "AAA", "qty": 1, "close": 100.0, "value": 100, "sector": "A"}
    run.write(run.STATE / "plan.json", {"as_of": "2026-12-24", "for": DAY, "portfolios": {"S0616-L1": {"sell": [], "buy": [buy], "paused": False}}})
    run.live(home / "missing.json")
    mail = json.loads((home / "out" / "email.json").read_text())
    assert "not available" in mail["html"] and "reconnect Groww" in mail["html"]
