#!/usr/bin/env python3
"""Measure the files every session loads, find text written twice, and read big documents by section.

  contextsize.py audit [FILE...] [--json] [--strict]   size of always-loaded files, and repeats
  contextsize.py sections FILE [--json]                headings with line ranges and sizes
  contextsize.py read FILE "HEADING"                   print only that section

`audit` without files uses 'always_loaded' from the config, follows @imports, and adds
files you name to the search for repeats. Lines and bytes are counted; tokens are an
estimate (see --help text of --chars-per-token) and marked with "~".

Exit codes: 0 ok · 1 over a limit, with --strict · 2 bad usage or config. Reads only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import director_config as dc  # noqa: E402

WIDE = re.compile(r"[ᄀ-ᇿ⺀-鿿가-힯豈-﫿]")
IMPORT = re.compile(r"(?<![\w`])@((?:~|\.{1,2})?/?[\w./-]+\.\w+)")
MIN_WORDS = 8     # shorter lines repeat by chance
SHINGLE = 4       # words per fragment when comparing lines
ALIKE = 0.6       # share of fragments two lines must have in common


def estimate(text, chars_per_token):
    wide = len(WIDE.findall(text))
    return round((len(text) - wide) / chars_per_token + wide)


def headings(text):
    """[level, title, first line, last line] for each Markdown heading; a section includes its subsections."""
    found, fenced, lines = [], False, text.splitlines()
    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        match = None if fenced else re.match(r"(#{1,6})\s+(.*?)\s*#*$", line)
        if match:
            found.append([len(match.group(1)), match.group(2), number, len(lines)])
    for i, head in enumerate(found):
        for later in found[i + 1:]:
            if later[0] <= head[0]:
                head[3] = later[2] - 1
                break
    return found


def imports(path, text, seen):
    """Files pulled in with @path load at the same time, so they count too."""
    text = re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)
    for name in IMPORT.findall(text):
        target = (Path(name).expanduser() if name.startswith("~") else path.parent / name).resolve()
        if target.is_file() and target not in seen:
            seen.append(target)
            imports(target, target.read_text(encoding="utf-8", errors="replace"), seen)


def always_loaded(root, patterns):
    found = []
    for pattern in patterns:
        for path in sorted(root.glob(pattern)):
            path = path.resolve()  # AGENTS.md is often a link to CLAUDE.md
            if path.is_file() and path not in found:
                found.append(path)
    for path in list(found):
        imports(path, path.read_text(encoding="utf-8", errors="replace"), found)
    return found


def statements(path, text):
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        tokens = re.findall(r"\w+", line.lower())
        if not fenced and not line.startswith("#") and len(tokens) >= MIN_WORDS:
            yield {"path": path, "line": number, "words": tokens, "text": line.strip()}


def repeats(texts):
    """Pairs of lines that say nearly the same thing, longest first."""
    items = [s for path, text in texts for s in statements(path, text)]
    index, pairs = defaultdict(list), defaultdict(int)
    for i, item in enumerate(items):
        item["shingles"] = {tuple(item["words"][j:j + SHINGLE]) for j in range(len(item["words"]) - SHINGLE + 1)}
        for shingle in item["shingles"]:
            for other in index[shingle]:
                pairs[other, i] += 1
            index[shingle].append(i)
    found = []
    for (a, b), shared in pairs.items():
        total = len(items[a]["shingles"]) + len(items[b]["shingles"]) - shared
        if shared / total >= ALIKE:
            found.append((shared / total, items[a], items[b]))
    return sorted(found, key=lambda f: -len(f[1]["text"]) * f[0])


def show(path, root):
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def audit(args):
    config, root = dc.load(args.config)
    root = root.resolve()
    hosts = {host: always_loaded(root, patterns) for host, patterns in config["always_loaded"].items()}
    loaded = [p for paths in hosts.values() for p in paths]
    extra = [Path(f).resolve() for f in args.files]
    texts = {p: p.read_text(encoding="utf-8", errors="replace") for p in dict.fromkeys(loaded + extra)}
    files, over = [], []
    for path, text in texts.items():
        row = {"file": show(path, root), "always_loaded": [h for h, paths in hosts.items() if path in paths], "lines": len(text.splitlines()),
               "bytes": len(text.encode()), "tokens_estimate": estimate(text, args.chars_per_token)}
        files.append(row)
        if path in loaded and row["lines"] > config["max_always_loaded_lines"]:
            over.append(f"{row['file']}: {row['lines']} lines, limit {config['max_always_loaded_lines']}")
    totals = {host: {k: sum(f[k] for f in files if host in f["always_loaded"]) for k in ("lines", "bytes", "tokens_estimate")}
              for host, paths in hosts.items() if paths}
    for host, total in totals.items():
        if total["bytes"] > config["max_always_loaded_bytes"]:
            over.append(f"{host}, all files together: {total['bytes']} bytes, limit {config['max_always_loaded_bytes']}")
    twice = [{"alike": round(ratio, 2), "a": f"{show(a['path'], root)}:{a['line']}", "b": f"{show(b['path'], root)}:{b['line']}",
              "text": a["text"][:100]} for ratio, a, b in repeats(texts.items())]
    if args.json:
        print(json.dumps({"files": files, "always_loaded_totals": totals, "over_limit": over, "repeats": twice}, ensure_ascii=False))
    else:
        print(f"{'lines':>6} {'bytes':>8} {'~tokens':>8}  file")
        for row in sorted(files, key=lambda r: (not r["always_loaded"], -r["bytes"])):
            print(f"{row['lines']:>6} {row['bytes']:>8} {'~' + str(row['tokens_estimate']):>8}  {row['file']}{'' if row['always_loaded'] else '  (on demand)'}")
        for host, total in totals.items():
            print(f"{total['lines']:>6} {total['bytes']:>8} {'~' + str(total['tokens_estimate']):>8}  loaded in every {host} session")
        for line in over:
            print(f"OVER LIMIT  {line}")
        for row in twice[:args.top]:
            print(f"REPEAT  {row['a']} and {row['b']} ({row['alike']:.0%} alike): {row['text']}")
        if len(twice) > args.top:
            print(f"... and {len(twice) - args.top} more repeats (--top)")
    return 1 if args.strict and over else 0


def sections(args):
    text = Path(args.file).read_text(encoding="utf-8")
    lines, rows = text.splitlines(), []
    for level, title, first, last in headings(text):
        body = "\n".join(lines[first - 1:last])
        rows.append({"level": level, "title": title, "lines": [first, last], "tokens_estimate": estimate(body, args.chars_per_token)})
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    else:
        for row in rows:
            print(f"{row['lines'][0]:>5}-{row['lines'][1]:<5} {'~' + str(row['tokens_estimate']):>7}  {'  ' * (row['level'] - 1)}{row['title']}")
    return 0


def read(args):
    text = Path(args.file).read_text(encoding="utf-8")
    wanted, found = args.heading.lstrip("# ").lower(), headings(text)
    match = [h for h in found if h[1].lower() == wanted] or [h for h in found if wanted in h[1].lower()]
    if len(match) != 1:
        print(f"error: {'no heading' if not match else str(len(match)) + ' headings'} match '{args.heading}'"
              + "".join(f"\n  {h[2]}: {h[1]}" for h in (match or found)[:40]), file=sys.stderr)
        return 2
    print("\n".join(text.splitlines()[match[0][2] - 1:match[0][3]]).rstrip())
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", help="config file (default: search upwards for .director/config.json)")
    parser.add_argument("--chars-per-token", type=float, default=4.0,
                        help="for the estimate: characters per token outside Chinese, Japanese and Korean, "
                             "which count one token per character (default: 4, a rough rule; your host's own counter is exact)")
    sub = parser.add_subparsers(dest="action", required=True)
    cmd = sub.add_parser("audit")
    cmd.add_argument("files", nargs="*", help="more documents to include")
    cmd.add_argument("--json", action="store_true")
    cmd.add_argument("--strict", action="store_true", help="exit 1 when a limit is exceeded")
    cmd.add_argument("--top", type=int, default=15, help="repeats to print (default: 15)")
    cmd.set_defaults(go=audit)
    cmd = sub.add_parser("sections")
    cmd.add_argument("file")
    cmd.add_argument("--json", action="store_true")
    cmd.set_defaults(go=sections)
    cmd = sub.add_parser("read")
    cmd.add_argument("file")
    cmd.add_argument("heading")
    cmd.set_defaults(go=read)
    args = parser.parse_args(argv)
    if args.chars_per_token <= 0:
        parser.error("--chars-per-token must be above 0")
    try:
        return args.go(args)
    except (dc.ConfigError, OSError, UnicodeDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
