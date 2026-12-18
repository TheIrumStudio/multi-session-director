#!/usr/bin/env python3
"""Read token counts from local Claude Code and Codex session logs. Numbers only.

  sessiontokens.py report  [--days N] [--project TEXT] [--sessions]
  sessiontokens.py compare --before FROM..TO --after FROM..TO [--before-units N --after-units N]
  sessiontokens.py compare --before-sessions ID,ID --after-sessions ID,ID [...units]
  sessiontokens.py split   --start TOKENS --growth TOKENS --requests N --parts K [--reread TOKENS]

report   totals per model, the size of the first request, and how much was re-read
compare  the same numbers for two groups; "units" are finished features, so you compare
         cost per finished feature and not per day
split    arithmetic only: does one long session or K short ones re-read more? An ESTIMATE

It opens log files on this machine, keeps only counters, model names, times and ids, and
never prints or sends prompts, replies, file names or folder names.

Exit codes: 0 ok · 1 no matching usage found · 2 bad usage or config.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import director_config as dc  # noqa: E402

KINDS = ("input", "cache_read", "cache_write", "output")


def when(text):
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def records(path, *needed):
    """Parsed lines that contain one of these words; skipping the rest first is much faster."""
    try:
        with open(path, encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if not any(word in line for word in needed):
                    continue
                try:
                    record = json.loads(line)
                except ValueError:  # a line still being written
                    continue
                if isinstance(record, dict):
                    yield record
    except OSError as exc:
        print(f"skipped one unreadable log: {exc.strerror}", file=sys.stderr)


def count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def files(root, pattern, since):
    """Logs changed since then; older ones cannot hold newer requests."""
    return sorted(p for p in root.glob(pattern) if not since or p.stat().st_mtime >= since.timestamp())


def claude_requests(root, since):
    """One row per API response. A response is logged once per content block, with the same
    usage each time, and again when a session is resumed or forked, so ids are counted once."""
    seen, continued = set(), set()
    for path in files(root, "*/**/*.jsonl", since):
        project = path.relative_to(root).parts[0]
        for record in records(path, '"usage"'):
            message = record.get("message")
            usage = message.get("usage") if isinstance(message, dict) else None
            if record.get("type") != "assistant" or not isinstance(usage, dict):
                continue
            if message.get("model") == "<synthetic>":
                continue
            helper = bool(record.get("isSidechain")) or "subagents" in path.parts
            session, thread = str(record.get("sessionId") or path.stem), path.stem if helper else "main"
            key = message.get("id") or record.get("uuid")
            if key in seen:
                continued.add((session, thread))
                continue
            seen.add(key)
            yield {"host": "claude-code", "project": project, "session": session, "thread": thread, "helper": helper,
                   "continued": (session, thread) in continued, "time": when(record.get("timestamp")),
                   "model": message.get("model") or "unknown",
                   "input": count(usage.get("input_tokens")), "cache_read": count(usage.get("cache_read_input_tokens")),
                   "cache_write": count(usage.get("cache_creation_input_tokens")), "output": count(usage.get("output_tokens"))}


def codex_requests(root, since):
    """Codex's input count includes the cached part, so that part is taken out of it."""
    for path in files(root, "**/*.jsonl", since):
        session, project, model, last = path.stem, "", "unknown", None
        for record in records(path, '"session_meta"', '"turn_context"', '"token_count"'):
            payload = record.get("payload")
            if not isinstance(payload, dict):
                continue
            if record.get("type") == "session_meta":
                session, project = str(payload.get("id") or session), str(payload.get("cwd") or "")
            elif record.get("type") == "turn_context":
                model = payload.get("model") or model
            elif payload.get("type") == "token_count" and isinstance(payload.get("info"), dict):
                total, usage = payload["info"].get("total_token_usage"), payload["info"].get("last_token_usage")
                if not isinstance(usage, dict) or total == last:  # repeated when only rate limits changed
                    continue
                last = total
                read, write = count(usage.get("cached_input_tokens")), count(usage.get("cache_write_input_tokens"))
                yield {"host": "codex", "project": project, "session": session, "thread": "main", "helper": False,
                       "continued": False, "time": when(record.get("timestamp")), "model": model,
                       "input": max(count(usage.get("input_tokens")) - read - write, 0), "cache_read": read,
                       "cache_write": write, "output": count(usage.get("output_tokens"))}


def collect(args, since=None):
    rows = []
    if args.host in ("all", "claude-code"):
        rows += claude_requests(Path(args.claude_logs).expanduser(), since)
    if args.host in ("all", "codex"):
        rows += codex_requests(Path(args.codex_logs).expanduser(), since)
    if args.project:
        # Claude Code stores a project folder with separators turned into dashes.
        wanted = {args.project.lower(), "".join(c if c.isalnum() else "-" for c in args.project.lower())}
        rows = [r for r in rows if any(w in r["project"].lower() for w in wanted)]
    rows = sorted((r for r in rows if r["time"]), key=lambda r: r["time"])
    begun = set()
    for row in rows:  # marked before any date filter: a session that began earlier has no start in the window
        row["first"] = not row["continued"] and (row["session"], row["thread"]) not in begun
        begun.add((row["session"], row["thread"]))
    return rows


def cost(row, prices):
    for price in prices:
        if price["match"].lower() in row["model"].lower():
            return sum(row[k] * price[k] for k in KINDS) / 1e6
    return None


def context(row):
    return row["input"] + row["cache_read"] + row["cache_write"]


def median(values):
    values = sorted(values)
    middle = len(values) // 2
    return None if not values else values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2


def summarize(rows, prices):
    threads = defaultdict(list)
    for row in rows:
        threads[row["session"], row["thread"]].append(row)
    models = defaultdict(lambda: dict.fromkeys((*KINDS, "requests"), 0))
    for row in rows:
        for kind in KINDS:
            models[row["model"]][kind] += row[kind]
        models[row["model"]]["requests"] += 1
    starts, peaks = [], []
    for (_, thread), items in threads.items():
        if thread == "main":
            starts += [context(r) for r in items if r["first"]]
            peaks.append(max(map(context, items)))
    costs = [cost(r, prices) for r in rows]
    total = {k: sum(r[k] for r in rows) for k in KINDS}
    sent = total["input"] + total["cache_read"] + total["cache_write"]
    return {"sessions": len({r["session"] for r in rows}), "helpers": sum(1 for _, t in threads if t != "main"),
            "requests": len(rows), **total, "re_read_share": round(total["cache_read"] / sent, 4) if sent else None,
            "helper_share": round(sum(context(r) + r["output"] for r in rows if r["helper"]) / (sent + total["output"]), 4) if sent else None,
            "median_first_request": median(starts), "median_largest_request": median(peaks),
            "cost": round(sum(costs), 4) if prices and None not in costs else None,
            "unpriced_models": sorted({r["model"] for r, c in zip(rows, costs) if c is None}) if prices else [],
            "models": {m: dict(v) for m, v in sorted(models.items(), key=lambda i: -sum(i[1][k] for k in KINDS))}}


def number(value):
    return "-" if value is None else f"{value:,.0f}" if abs(value) >= 100 or value == int(value) else f"{value:,.3g}"


def share(value):
    return "-" if value is None else f"{value:.1%}"


def print_summary(s):
    print(f"{s['sessions']} sessions, {s['helpers']} helper agents, {s['requests']} requests (MEASURED)")
    print(f"\n{'model':<28}{'requests':>9}{'new input':>13}{'cache write':>13}{'re-read':>15}{'output':>12}")
    for model, m in s["models"].items():
        print(f"{model[:27]:<28}{m['requests']:>9}{m['input']:>13,}{m['cache_write']:>13,}{m['cache_read']:>15,}{m['output']:>12,}")
    print(f"\nre-read from cache, share of all input   {share(s['re_read_share'])}")
    print(f"used by helper agents, share of all      {share(s['helper_share'])}")
    print(f"first request of a session, median       {number(s['median_first_request'])}  <- paid again by every new session")
    print(f"largest request of a session, median     {number(s['median_largest_request'])}")
    print_cost(s)


def print_cost(s):
    if s["cost"] is not None:
        print(f"cost at your configured prices           {s['cost']:,.2f}")
    elif s["unpriced_models"]:
        print(f"cost: no price for {', '.join(s['unpriced_models'])}")


def window(text):
    start, dots, end = text.partition("..")
    first, last = when(start), when(end)
    if not dots or not first or not last or first > last:
        raise ValueError(f"'{text}' is not FROM..TO with ISO dates, like 2030-01-01..2030-01-07")
    if len(end) == 10:  # a bare date means the whole day
        last += timedelta(days=1)
    return lambda row: first <= row["time"] < last


def chosen(text):
    ids = [i.strip() for i in text.split(",") if i.strip()]
    return lambda row: any(row["session"].startswith(i) for i in ids)


def compare(args, prices):
    rows, groups = collect(args), []
    for name in ("before", "after"):
        dates, ids = getattr(args, name), getattr(args, f"{name}_sessions")
        if bool(dates) == bool(ids):
            raise ValueError(f"give --{name} or --{name}-sessions")
        keep = window(dates) if dates else chosen(ids)
        groups.append(summarize([r for r in rows if keep(r)], prices))
    if not all(g["requests"] for g in groups):
        print("no usage found for " + " and ".join(n for n, g in zip(("before", "after"), groups) if not g["requests"]), file=sys.stderr)
        return 1
    units = [args.before_units, args.after_units]
    if (units[0] is None) != (units[1] is None) or any(u is not None and u <= 0 for u in units):
        raise ValueError("give both --before-units and --after-units, above 0")
    lines = []
    for key in ("requests", *KINDS, "cost"):
        a, b = groups[0][key], groups[1][key]
        if a is None or b is None:
            continue
        if units[0]:
            a, b = a / units[0], b / units[1]
        lines.append({"measure": key, "before": a, "after": b, "change": round(b / a - 1, 4) if a else None})
    result = {"per_unit": bool(units[0]), "before": groups[0], "after": groups[1], "changes": lines}
    if args.json:
        print(json.dumps(result))
        return 0
    print(f"MEASURED, {'per finished unit' if units[0] else 'totals (add --before-units/--after-units to compare per finished feature)'}\n")
    print(f"{'':<14}{'before':>16}{'after':>16}{'change':>10}")
    for line in lines:
        change = "-" if line["change"] is None else f"{line['change']:+.1%}"
        print(f"{line['measure']:<14}{number(line['before']):>16}{number(line['after']):>16}{change:>10}")
    for name, g in zip(("before", "after"), groups):
        print(f"\n{name}: {g['sessions']} sessions; median first request {number(g['median_first_request'])}, largest {number(g['median_largest_request'])}; "
              f"models: {', '.join(g['models'])}")
    print("\nThis shows a difference, not its cause. Different work in the two groups moves every number.")
    return 0


def split(args):
    """Each request re-sends everything so far. With growth g per request and a start of S,
    request i (from 0) sends S + g*i tokens; what is new is written, the rest is re-read."""
    def session(requests, start):
        sent = sum(start + args.growth * i for i in range(requests))
        new = start + args.growth * (requests - 1)
        return sent, sent - new, new

    def weigh(re_read, new):
        return re_read * args.read_ratio + new * args.write_ratio

    sizes = [args.requests // args.parts + (i < args.requests % args.parts) for i in range(args.parts)]
    one = session(args.requests, args.start)
    many = [session(n, args.start + (args.reread if i else 0)) for i, n in enumerate(sizes)]
    many = tuple(sum(p[i] for p in many) for i in range(3))
    a, b = weigh(*one[1:]), weigh(*many[1:])
    result = {"one_session": {"sent": one[0], "re_read": one[1], "new": one[2], "weighted": a},
              "split": {"parts": args.parts, "sent": many[0], "re_read": many[1], "new": many[2], "weighted": b},
              "weighted_change": round(b / a - 1, 4)}
    # Requests of extra work (finding one's place again, redoing lost work) that would use up the gain.
    last = args.start + args.reread + args.growth * sizes[-1]
    spare = (a - b) / (last * args.read_ratio + args.growth * args.write_ratio)
    result["break_even_extra_requests"] = max(int(spare), 0)
    if args.json:
        print(json.dumps(result))
        return 0
    print("ESTIMATE from the numbers you gave; output tokens are left out because both ways write the same.\n")
    print(f"{'':<22}{'re-read':>14}{'new':>12}{'weighted':>14}")
    for name, v in (("one session", result["one_session"]), (f"{args.parts} sessions", result["split"])):
        print(f"{name:<22}{v['re_read']:>14,}{v['new']:>12,}{v['weighted']:>14,.0f}")
    print(f"\nsplitting changes the weighted input by {result['weighted_change']:+.1%}")
    if spare > 0:
        print(f"that gain is gone after about {result['break_even_extra_requests']} extra requests spent re-learning or redoing work")
    else:
        print("splitting costs more here, even if nothing is lost in the handoff")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", help="config file holding 'prices' (default: search upwards for .director/config.json)")
    sub = parser.add_subparsers(dest="action", required=True)
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")) / "projects"
    codex = Path(os.environ.get("CODEX_HOME", "~/.codex")) / "sessions"
    logs = argparse.ArgumentParser(add_help=False)
    logs.add_argument("--host", choices=("all", "claude-code", "codex"), default="all")
    logs.add_argument("--project", help="only projects whose folder contains this text")
    logs.add_argument("--claude-logs", default=str(claude), help="default: %(default)s")
    logs.add_argument("--codex-logs", default=str(codex), help="default: %(default)s")
    logs.add_argument("--json", action="store_true")
    cmd = sub.add_parser("report", parents=[logs])
    cmd.add_argument("--days", type=float, default=7, help="how far back (default: 7)")
    cmd.add_argument("--sessions", action="store_true", help="also list each session by id")
    cmd = sub.add_parser("compare", parents=[logs])
    for name in ("before", "after"):
        cmd.add_argument(f"--{name}", metavar="FROM..TO", help="ISO dates or times; a bare end date includes that day (UTC)")
        cmd.add_argument(f"--{name}-sessions", metavar="ID,ID", help="session ids, or their first characters")
        cmd.add_argument(f"--{name}-units", type=float, help="finished features in this group")
    cmd = sub.add_parser("split")
    cmd.add_argument("--start", type=int, required=True, help="tokens in a new session's first request (see report)")
    cmd.add_argument("--growth", type=int, required=True, help="tokens added per request")
    cmd.add_argument("--requests", type=int, required=True, help="requests the whole job needs")
    cmd.add_argument("--parts", type=int, required=True, help="sessions to split it into")
    cmd.add_argument("--reread", type=int, default=0, help="tokens each later session reads to catch up")
    cmd.add_argument("--read-ratio", type=float, default=0.1, help="price of a cached token against a new one (default: 0.1; models differ)")
    cmd.add_argument("--write-ratio", type=float, default=1.25, help="price of writing a token to the cache (default: 1.25)")
    cmd.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action == "split":
            if min(args.start, args.growth) < 0 or args.reread < 0 or not 1 <= args.parts <= args.requests:
                raise ValueError("--parts must be between 1 and --requests, and token counts must not be negative")
            if args.read_ratio <= 0 or args.write_ratio <= 0 or not args.start + args.growth:
                raise ValueError("ratios and the size of a request must be above 0")
            return split(args)
        prices = dc.load(args.config)[0]["prices"]
        if args.action == "compare":
            return compare(args, prices)
        since = datetime.now(timezone.utc) - timedelta(days=args.days)
        rows = [r for r in collect(args, since) if r["time"] >= since]
        if not rows:
            print("no usage found; check --days, --project and the log folders", file=sys.stderr)
            return 1
        result = summarize(rows, prices)
        if args.sessions:
            by = defaultdict(list)
            for row in rows:
                by[row["session"]].append(row)
            result["by_session"] = sorted(({"session": k, "start": min(r["time"] for r in v).isoformat(timespec="minutes"),
                                            **{m: s[m] for m in ("requests", *KINDS, "median_largest_request", "cost")}, "models": list(s["models"])}
                                           for k, v in by.items() for s in [summarize(v, prices)]),
                                          key=lambda s: -(s["input"] + s["cache_read"] + s["cache_write"] + s["output"]))
        if args.json:
            print(json.dumps(result))
            return 0
        print_summary(result)
        if args.sessions:
            print(f"\n{'session':<10}{'started (UTC)':<18}{'requests':>9}{'all input':>14}{'output':>10}{'largest':>10}  models")
            for s in result["by_session"]:
                print(f"{s['session'][:8]:<10}{s['start'][:16]:<18}{s['requests']:>9}{s['input'] + s['cache_read'] + s['cache_write']:>14,}"
                      f"{s['output']:>10,}{number(s['median_largest_request']):>10}  {', '.join(s['models'])}")
        return 0
    except (dc.ConfigError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
