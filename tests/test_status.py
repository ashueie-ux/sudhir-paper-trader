import json
import subprocess

import pytest

from trader import status


def git(path, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=path, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for k in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{k}_NAME", "t")
        monkeypatch.setenv(f"GIT_{k}_EMAIL", "t@example.com")
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "remote")
    git(tmp_path, "clone", "-q", "remote", "work")
    work = tmp_path / "work"
    (work / "docs").mkdir()
    (work / "ledger").write_text("1")
    git(work, "checkout", "-q", "-B", "main")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "first")
    git(work, "push", "-q", "origin", "main")
    monkeypatch.setattr(status, "ROOT", work)
    return tmp_path


def online(repo):
    return json.loads(git(repo / "remote", "show", "main:docs/agents.json"))


def test_start_and_finish_reach_the_remote(repo):
    status.main(["morning", "start"])
    assert online(repo)["morning"]["state"] == "working" and online(repo)["morning"]["finished"] is None
    started = online(repo)["morning"]["started"]
    status.main(["morning", "done"])
    assert online(repo)["morning"]["state"] == "done" and online(repo)["morning"]["started"] == started and online(repo)["morning"]["finished"]


def test_only_the_status_file_is_committed(repo):
    (repo / "work" / "ledger").write_text("half finished")
    status.main(["evening", "failed"])
    assert git(repo / "remote", "show", "main:ledger") == "1" and (repo / "work" / "ledger").read_text() == "half finished"


def test_newer_remote_work_is_kept(repo):
    git(repo, "clone", "-q", "remote", "other")
    (repo / "other" / "new").write_text("x")
    git(repo / "other", "add", "-A")
    git(repo / "other", "commit", "-qm", "other")
    git(repo / "other", "push", "-q", "origin", "main")
    (repo / "work" / "ledger").write_text("unsaved")
    status.main(["weekly", "start"])
    assert online(repo)["weekly"]["state"] == "working" and git(repo / "remote", "show", "main:new") == "x"
    assert (repo / "work" / "ledger").read_text() == "unsaved"


def test_a_failed_push_does_not_stop_the_job(repo, capsys):
    git(repo / "work", "remote", "set-url", "origin", str(repo / "gone"))
    status.main(["morning", "start"])
    assert "carry on" in capsys.readouterr().out
