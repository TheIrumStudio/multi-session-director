#!/usr/bin/env python3
"""Run a noisy command, keep its whole log in a file, and print only what matters.

  quietrun.py [options] -- COMMAND [ARGS...]
  quietrun.py [options] --read LOGFILE        do the same to a log you already have

Prints the lines that look like errors with a little context, the last lines, and where
the full log is. Repeats of one message (numbers ignored) are shown once with a count.

Exit code: the command's own (or 0 for --read; 2 for bad usage; 127 if it cannot start).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# Words, not substrings: "0 errors" and "no error" are dropped below.
DEFAULT = r"\b(error|errors|exception|fatal|failed|failure|fail|traceback|panic|undefined|unresolved|segmentation fault)\b|\w(Error|Exception)\b|\berror\w*\d+\b"
HARMLESS = re.compile(r"\b(0|no) (errors?|failures?|failed)\b", re.I)
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def condense(text, pattern=DEFAULT, context=2, limit=40, tail=10):
    lines = [ANSI.sub("", line).rsplit("\r", 1)[-1].rstrip() for line in text.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    wanted = re.compile(pattern, re.I)
    counts, first = {}, []
    for number, line in enumerate(lines):
        if wanted.search(HARMLESS.sub("", line)):
            key = re.sub(r"0x[0-9a-f]+|\d+", "#", line)
            if key not in counts:
                first.append((number, key))
            counts[key] = counts.get(key, 0) + 1
    out, shown = [], -1
    for number, key in first[:limit]:
        if number <= shown:  # already printed as context
            continue
        start, end = max(number - context, shown + 1, 0), min(number + context, len(lines) - 1)
        if out and start > shown + 1:
            out.append("  ...")
        for i in range(start, end + 1):
            again = counts[key] if i == number else 1
            out.append(f"{i + 1}: {lines[i][:400]}" + (f"   [x{again}]" if again > 1 else ""))
        shown = end
    hidden = len(first) - limit
    if hidden > 0:
        out.append(f"  ... {hidden} more different messages in the full log")
    rest = range(max(len(lines) - tail, shown + 1), len(lines))
    if rest:
        out += ([f"--- last {len(rest)} lines"] if out else []) + [f"{i + 1}: {lines[i][:400]}" for i in rest]
    return out, len(lines), sum(counts.values())


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command = []
    if "--" in argv:
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--read", metavar="LOGFILE", help="condense this file instead of running a command")
    parser.add_argument("--log", help="where to keep the full output (default: a new temporary file)")
    parser.add_argument("--pattern", default=DEFAULT, help="regular expression for lines to keep")
    parser.add_argument("--context", type=int, default=2, help="lines around each match (default: 2)")
    parser.add_argument("--max", type=int, default=40, help="different messages to show (default: 40)")
    parser.add_argument("--tail", type=int, default=10, help="last lines to show (default: 10)")
    args = parser.parse_args(argv)
    if bool(args.read) == bool(command):
        parser.error("give either --read LOGFILE or a command after --")
    try:
        re.compile(args.pattern)
    except re.error as exc:
        parser.error(f"--pattern: {exc}")
    code = 0
    try:
        if args.read:
            log = Path(args.read)
        else:
            if args.log:
                log = Path(args.log)
                out = open(log, "wb")
            else:
                out = tempfile.NamedTemporaryFile(prefix="quietrun-", suffix=".log", delete=False)
                log = Path(out.name)
            with out:
                try:
                    code = subprocess.run(command, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL).returncode
                except OSError as exc:
                    print(f"error: cannot run {command[0]}: {exc.strerror}", file=sys.stderr)
                    return 127
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    lines, total, matches = condense(text, args.pattern, args.context, args.max, args.tail)
    printed = "\n".join(lines)
    if printed:
        print(printed)
    result = "" if args.read else f"exit code {code}; "
    print(f"[{result}{matches} matching of {total} lines; printed {len(printed)} of {len(text)} characters; full log: {log}]")
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main())
