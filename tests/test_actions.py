import numpy as np
import pandas as pd
import pytest

from trader import data as D

DAYS = [str(d.date()) for d in pd.bdate_range("2026-01-01", periods=30)]


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "ADJ", tmp_path / "adjustments.csv")
    monkeypatch.setattr(D, "RENAMES", tmp_path / "renames.csv")


def panel(prices, day=20):
    """One stock per entry, at 100 until session `day`, then at the given price. None means no trading that day."""
    raw = np.full((len(DAYS), len(prices)), 100.0)
    for j, px in enumerate(prices.values()):
        raw[day:, j] = px if np.isscalar(px) else px[0]
        if not np.isscalar(px):
            raw[day:day + px[1], j] = np.nan
    return D.Panel(DAYS, list(prices), {k: raw.copy() for k in D.PRICE + ["volume"]}, np.ones(len(DAYS)), {}, D.read_adjustments())


def book():
    return {(r.symbol, str(r.date)): (round(r.factor, 4), r.kind) for r in D.read_adjustments().itertuples()}


@pytest.mark.parametrize("text,factor", [
    ("BONUS 1:1", 0.5), ("BONUS 4:1", 0.2), ("BONUS 1:10", 10 / 11), ("FVSPLT FRM RS 10 TO RS 2", 0.2), ("FV SPLT FRM RS 5 TO RE 1", 0.2),
    ("SPLDIV - RS 12 PER SH", None), ("SCH AGMT-BONUS NCRPS 4:1", None), ("DIV-RS 5", None)])
def test_nse_wording(text, factor):
    assert D.purpose_factor(text) == (pytest.approx(factor) if factor else None)


def test_same_day_bonus_corrects_the_split(files):
    D.add_adjustments([("AAA", DAYS[20], 0.2, "split", "Yahoo")])
    D.reconcile(panel({"AAA": 5.0}), {("AAA", DAYS[20]): (0.05, "BONUS 3:1 and split")})
    assert book() == {("AAA", DAYS[20]): (0.05, "split")}
    assert np.allclose(panel({"AAA": 5.0}).close, 5.0)


def test_small_bonus_that_yahoo_missed_is_added(files):
    D.reconcile(panel({"AAA": 91.0}), {("AAA", DAYS[20]): (10 / 11, "BONUS 1:10")})
    assert book() == {("AAA", DAYS[20]): (0.9091, "split")}


def test_postponed_event_is_not_applied(files):
    notes = D.reconcile(panel({"AAA": 100.0}), {("AAA", DAYS[20]): (0.2, "split")})
    assert notes[0].startswith("CHECK") and not book()


def test_no_trading_on_the_ex_date_is_not_counted_twice(files):
    D.add_adjustments([("AAA", DAYS[22], 0.33, "gap", "rule")])
    D.reconcile(panel({"AAA": (33.0, 2)}), {("AAA", DAYS[20]): (1 / 3, "BONUS 2:1")})
    assert book() == {("AAA", DAYS[20]): (0.3333, "split")}


def test_an_event_already_booked_is_reported_not_changed(files):
    D.add_adjustments([("AAA", DAYS[20], 0.2, "split", "Yahoo")])
    notes = D.reconcile(panel({"AAA": 5.0}), {("AAA", DAYS[20]): (0.05, "x")}, {("AAA", DAYS[20])})
    assert "already booked in a portfolio" in notes[0] and book()["AAA", DAYS[20]][0] == 0.2


def test_symbol_changes_are_followed(files):
    pd.DataFrame([("OLD", "NEW", DAYS[25])], columns=["old", "new", "date"]).to_csv(D.RENAMES, index=False)
    D.reconcile(panel({"NEW": 50.0}), {("OLD", DAYS[20]): (0.5, "BONUS 1:1")})
    assert ("NEW", DAYS[20]) in book()
