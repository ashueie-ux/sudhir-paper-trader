import json
import shutil

import pytest

from trader import data as D, review


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    f = tmp_path / "portfolios.json"
    shutil.copy(D.ROOT / "config" / "portfolios.json", f)
    monkeypatch.setattr(review, "CFG", f)
    monkeypatch.setattr(review, "LOG", tmp_path / "log.csv")
    return f


def test_challenger_limits(cfg):
    review.add_challenger("C001-L1", "S0616-L1", ["trail=0.12"], "test", "2027-01-03")
    new = json.loads(cfg.read_text())["portfolios"][-1]
    assert new["params"]["trail"] == 0.12 and new["role"] == "challenger"
    for args in [("C002-L1", ["trail=0.2"], "2027-01-10"),   # too soon
                 ("C002-L1", ["trail=0.9"], "2027-03-03"),   # out of range
                 ("C002-L1", ["capital=5"], "2027-03-03"),   # not a rule
                 ("C002-L1", ["trail=0.12"], "2027-03-03")]:  # already tried
        with pytest.raises(SystemExit):
            review.add_challenger(args[0], "S0616-L1", args[1], "test", args[2])


def test_default_cannot_be_retired(cfg):
    with pytest.raises(SystemExit):
        review.retire("S0616-L1", "no", "2027-01-03")
