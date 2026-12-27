"""What each scheduled agent is doing, for the dashboard. Standard library only, so it runs before anything is installed.

  python3 -m trader.status morning start|done|failed

It commits and pushes docs/agents.json and nothing else. If that fails it says so and exits normally: the picture on the
dashboard must never stop a job.
"""
import json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = "docs/agents.json"
AGENTS = ("morning", "evening", "weekly", "improver")
STATES = {"start": "working", "done": "done", "failed": "failed"}


def record(root, agent, event, now=None):
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path = root / FILE
    try:
        d = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        d = {}
    old = d.get(agent, {})
    d[agent] = {"state": STATES[event], "started": now if event == "start" else old.get("started", now), "finished": None if event == "start" else now}
    path.write_text(json.dumps({k: d[k] for k in AGENTS if k in d}, indent=1) + "\n")


def publish(root, message):
    git = lambda *a: subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, timeout=120)
    git("add", FILE)
    c = git("commit", "-m", message, "--", FILE)
    if c.returncode:
        return c.stdout + c.stderr
    for last in (False, True):
        p = git("push", "origin", "HEAD:main")
        if not p.returncode:
            return None
        if last or git("pull", "--rebase", "--autostash", "origin", "main").returncode:
            git("rebase", "--abort")
            return p.stderr


def main(args):
    if len(args) != 2 or args[0] not in AGENTS or args[1] not in STATES:
        raise SystemExit(__doc__)
    try:
        record(ROOT, *args)
        problem = publish(ROOT, f"{args[0]} agent: {STATES[args[1]]}")
    except (OSError, subprocess.SubprocessError) as e:
        problem = e
    print(f"Dashboard status not updated, carry on with the job: {problem}" if problem else f"Dashboard shows {args[0]}: {STATES[args[1]]}")


if __name__ == "__main__":
    main(sys.argv[1:])
