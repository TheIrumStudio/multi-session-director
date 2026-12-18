#!/usr/bin/env python3
"""Two sessions share one folder, two devices and one branch. No agent is started:
this script plays both sessions, in a temporary copy, and stops if a step goes wrong.

Usage: python3 walkthrough.py [--keep]
"""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent.parent / "skills/multi-session-director/scripts"
FEET = '''"""Turn a stored height into text for people."""


def height(metres):
    return f"{metres:.1f} m ({metres * 3.28084:.0f} ft)"
'''
CHART = '''"""The day's tides as one line, one character per hour."""
from tides import TIDES


def chart():
    marks = {hour: "#" if metres > 2 else "_" for hour, metres in TIDES}
    return "".join(marks.get(hour, "-") for hour in range(24))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep", action="store_true", help="leave the temporary copy for a closer look")
    keep = parser.parse_args().keep
    temp = Path(tempfile.mkdtemp(prefix="tide-clock-"))
    root = temp / "tide-clock"
    shutil.copytree(HERE, root, ignore=shutil.ignore_patterns("__pycache__"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "DIRECTOR_"))}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")

    def step(text):
        print(f"\n== {text}")

    def run(*words, expect=0, quiet=False):
        real = [sys.executable if w == "python3" else str(SCRIPTS / w) if w.endswith(".py") and (SCRIPTS / w).exists() else w for w in words]
        out = subprocess.run(real, cwd=root, env=env, capture_output=True, text=True)
        if not quiet:
            print("$ " + shlex.join(words))
            print("".join("  " + line + "\n" for line in (out.stdout + out.stderr).replace(str(temp), "").splitlines()), end="")
        if out.returncode != expect:
            sys.exit(f"expected exit code {expect}, got {out.returncode}\n{out.stderr}")
        return out.stdout

    try:
        for words in (["init", "-q", "-b", "main"], ["config", "user.name", "Walkthrough"],
                      ["config", "user.email", "walkthrough@example.invalid"], ["add", "."], ["commit", "-qm", "Start"]):
            run("git", *words, quiet=True)

        step("The director checks the briefs before opening sessions. The vague one is stopped (exit 1).")
        run("python3", "notecheck.py", "brief", "notes/briefs/feet.md", "notes/briefs/chart.md")
        run("python3", "notecheck.py", "brief", "notes/briefs/feet.md", "notes/briefs/rounding-too-vague.md", expect=1)

        step("What every session loads, and what is written twice.")
        run("python3", "contextsize.py", "audit")

        step("Session 'feet' reads one section of the design, not the whole file.")
        run("python3", "contextsize.py", "read", "docs/design.md", "Units")

        step("Both sessions edit the same folder. 'chart' borrows a device and forgets to return it.")
        (root / "src/units.py").write_text(FEET)
        (root / "src/chart.py").write_text(CHART)
        run("python3", "reslock.py", "get", "device", "--owner", "chart")
        run("python3", "reslock.py", "run", "device", "--owner", "feet", "--", "python3", "src/app.py", "4")
        run("python3", "reslock.py", "put", "device/device-1", "--owner", "feet", expect=4)

        step("Twenty minutes later (pretended) the forgotten slot can be taken over, and 'chart' is told.")
        slot = root / ".git/director-locks/device/device-1.json"
        record = json.loads(slot.read_text())
        record["beat"] -= 20 * 60
        slot.write_text(json.dumps(record))
        run("python3", "reslock.py", "status")
        run("python3", "reslock.py", "get", "device", "--owner", "icons")
        run("python3", "reslock.py", "get", "device", "--owner", "fonts")
        run("python3", "reslock.py", "beat", "device/device-1", "--owner", "chart", expect=4)

        step("A noisy build log, cut down to what matters.")
        run("python3", "quietrun.py", "--read", "logs/device-build.log", "--tail", "3")

        step("The handoffs. 'chart' claims more than it can show (exit 1).")
        run("python3", "notecheck.py", "handoff", "notes/handoffs/feet.md")
        run("python3", "notecheck.py", "handoff", "notes/handoffs/chart.md", expect=1)
        run("python3", "notecheck.py", "summary", "notes/handoffs")

        step("Only the finished work is committed. The other session's new file stays as it was.")
        run("python3", "pathcommit.py", "-m", "Show heights in feet too", "--from-handoff", "notes/handoffs/feet.md", "--commit")
        left = run("git", "status", "--short")
        if left != "?? src/chart.py\n":
            sys.exit("unexpected files were touched")

        step("Made-up session logs: the same feature before and after the change of habits.")
        run("python3", "sessiontokens.py", "compare", "--host", "claude-code", "--claude-logs", "logs/claude",
            "--before-sessions", "before", "--after-sessions", "after", "--before-units", "1", "--after-units", "1")
        print("\nAll steps behaved as expected.")
    finally:
        if keep:
            print(f"kept: {root}")
        else:
            shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    main()
