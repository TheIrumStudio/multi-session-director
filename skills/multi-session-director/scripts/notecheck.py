#!/usr/bin/env python3
"""Check briefs and handoff notes, and sum up many handoffs in one small table.

  notecheck.py brief   FILE...  [--json]   is each brief short and complete; do two claim the same files?
  notecheck.py handoff FILE...  [--json]   does each status have its evidence; is it safe to archive?
  notecheck.py TYPE    FILE...  [--json]   any other note type from the config
  notecheck.py summary FOLDER   [--json]   one line per handoff, plus the open decisions

It checks what a note says, not whether it is true: look at the real thing before closing.

Paths inside notes are relative to the project root (the folder holding .director/,
else the repository root, else the current folder).

Exit codes: 0 ok · 1 problems found · 2 bad usage or config. Reads only.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import director_config as dc  # noqa: E402

EMPTY = {"", "-", "—", "n/a", "none", "no", "tbd", "todo", "?", "..."}
NONE = {"none", "none.", "no", "0", "-"}
PLACEHOLDER = re.compile(r"<[a-z][^>\n]*>|\bTBD\b|\bTODO\b")
EVIDENCE_CELLS = ("Where it is", "What uses it", "Seen in")


class NoteError(Exception):
    pass


def parse(text):
    """Split a note into its title, 'Key: value' fields and '## Section' bodies."""
    note = {"title": "", "fields": {}, "sections": {}}
    current, fenced = None, False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.match(r"(#{1,6})\s+(.*?)\s*#*$", line)
        if heading and len(heading.group(1)) == 1 and not note["title"]:
            note["title"] = heading.group(2)
        elif heading and len(heading.group(1)) == 2:
            current = heading.group(2)
            note["sections"].setdefault(current, [])
        elif current is None:
            field = re.match(r"\s*[-*]?\s*\**([^:*|]+?)\**\s*:\**\s*(.*)$", line)
            if field:
                note["fields"][field.group(1).strip().lower()] = field.group(2).strip()
        else:
            note["sections"][current].append(line)
    note["sections"] = {k: "\n".join(v).strip() for k, v in note["sections"].items()}
    return note


def section(note, rule, name):
    names = [n.lower() for n in rule["sections"].get(name, [name])]
    for title, body in note["sections"].items():
        if title.lower() in names:
            return body
    return None


def bullets(body):
    """The first `code span` of each list item, or the item's first word."""
    found = []
    for line in (body or "").splitlines():
        item = re.match(r"\s*[-*]\s+(.*)", line)
        if not item or item.group(1).strip().lower() in NONE:
            continue
        code = re.match(r"`([^`]+)`", item.group(1))
        found.append(code.group(1) if code else item.group(1).split()[0])
    return found


def files_to_commit(text, config):
    """Whole files listed under "Files to commit". Items marked (part) need a patch, so they stop."""
    rule = config["notes"]["handoff"]
    body = section(parse(text), rule, "Files to commit")
    if body is None:
        raise NoteError("the note has no 'Files to commit' section")
    partial = [line.strip() for line in body.splitlines() if re.match(r"\s*[-*]\s.*\(part\b", line)]
    if partial:
        raise NoteError("these files are shared, commit your part with --hunk or --patch: " + "; ".join(partial))
    return bullets(body)


def table(body):
    rows = [[c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            for line in (body or "").splitlines() if line.strip().startswith("|")]
    return [r for r in rows[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]


def words(text):
    """Words, counting each CJK character as half a word because those scripts do not use spaces."""
    cjk = len(re.findall(r"[぀-ヿ㐀-鿿가-힯]", text))
    rest = len(re.findall(r"[^\s぀-ヿ㐀-鿿가-힯]+", text))
    return rest + cjk // 2


def check_common(note, text, kind, rule, problems):
    if not note["title"]:
        problems.append("no '# Title' line")
    for name in rule.get("fields", []):
        if note["fields"].get(name.lower(), "") == "":
            problems.append(f"no '{name}:' line above the first section")
    for name in rule["sections"]:
        body = section(note, rule, name)
        if body is None:
            problems.append(f"no '## {name}' section")
        elif not body:
            problems.append(f"'## {name}' is empty; write 'none' if there is nothing")
    unfenced = re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)
    left = sorted({m.group(0) for m in PLACEHOLDER.finditer(unfenced)})
    if left:
        problems.append("unfilled placeholders: " + ", ".join(left[:5]))
    limit, count = rule.get("max_words"), words(text)
    if limit and count > limit:
        problems.append(f"{count} words, over the limit of {limit}; move detail to a file and link it")


def check_brief(note, config, rule, root, problems):
    tier = note["fields"].get("tier", "").split(" ")[0].strip("`")
    if tier and tier not in config["tiers"]:
        problems.append(f"tier '{tier}' is not one of {', '.join(config['tiers'])}")
    for name in bullets(section(note, rule, "Read first")):
        path = name.split("#")[0]
        if not re.match(r"https?:", name) and not any(c in path for c in "*?[") and not (root / path).exists():
            problems.append(f"'Read first' names a missing file: {path}")


def check_handoff(note, config, rule, root, problems):
    fields = note["fields"]
    status, statuses = fields.get("status", "").lower(), config["statuses"]
    known = {s.lower(): n for s, n in statuses.items()}
    if status and status not in known:
        problems.append(f"status '{status}' is not one of: {', '.join(statuses)}")
    need = known.get(status, 0)
    rows = table(section(note, rule, "Evidence"))
    if need and not rows:
        problems.append(f"status '{status}' needs an evidence table (Item | {' | '.join(EVIDENCE_CELLS)})")
    for row in rows:
        cells = (row[1:] + [""] * 3)[:3]
        blank = [EVIDENCE_CELLS[i] for i in range(need) if cells[i].lower() in EMPTY]
        if blank:
            problems.append(f"'{row[0]}' is called '{status}' without: {', '.join(blank)}")
        for cell in cells[:2]:
            cited = re.match(r"`?([\w./-]+\.\w+)(?::(\d+))?`?$", cell)
            if cited and not line_exists(root / cited.group(1), int(cited.group(2) or 1)):
                problems.append(f"'{row[0]}' cites {cited.group(0)}, which does not exist")
    for name in bullets(section(note, rule, "Files to commit")):
        if not (root / name).exists() and not tracked(root, name):
            problems.append(f"'Files to commit' names a file that never existed: {name}")
        elif (root / name).is_dir():
            problems.append(f"'Files to commit' names a folder: {name}; list its files")
    if fields.get("archive", "").lower().startswith("ready"):
        why = not_archivable(fields, config)
        if why:
            problems.append("marked ready to archive, but " + "; ".join(why))


def line_exists(path, number):
    try:
        return path.read_bytes().count(b"\n") + 1 >= number
    except OSError:
        return False


def not_archivable(fields, config):
    why = []
    if fields.get("status", "").lower() not in [s.lower() for s in config["archive_statuses"]]:
        why.append(f"status is '{fields.get('status', '')}'")
    if fields.get("open decisions", "").lower() not in NONE:
        why.append("decisions are open")
    if fields.get("child sessions", "").lower() not in NONE | {"all finished", "all archived"}:
        why.append("child sessions are not finished")
    return why


def tracked(root, name):
    out = subprocess.run(["git", "--literal-pathspecs", "log", "-1", "--format=%h", "--", name], cwd=root, capture_output=True, text=True)
    return out.returncode == 0 and bool(out.stdout.strip())


def fixed_part(pattern):
    return re.split(r"[*?\[]", pattern, maxsplit=1)[0]


def overlap(a, b):
    """Could one file match both patterns? Errs towards yes."""
    a, b = a.removeprefix("./"), b.removeprefix("./")
    a, b = a + "**" if a.endswith("/") else a, b + "**" if b.endswith("/") else b
    if a == b or fnmatch.fnmatchcase(a, b) or fnmatch.fnmatchcase(b, a):
        return True
    if fixed_part(a) == a or fixed_part(b) == b:  # one is a plain path the other did not match
        return False
    (pa, sa), (pb, sb) = ((fixed_part(p), re.split(r"[*?\]]", p)[-1]) for p in (a, b))
    return (pa.startswith(pb) or pb.startswith(pa)) and (sa.endswith(sb) or sb.endswith(sa))


def project_root(config_root, has_config):
    if has_config:
        return config_root
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return Path(out.stdout.strip()) if out.returncode == 0 else Path.cwd()


def check_files(kind, files, config, root):
    rule = config["notes"][kind]
    results, owners = [], []
    for file in files:
        text = Path(file).read_text(encoding="utf-8")
        note, problems = parse(text), []
        check_common(note, text, kind, rule, problems)
        if kind == "brief":
            check_brief(note, config, rule, root, problems)
            mine = bullets(section(note, rule, "Owns"))
            for other, theirs in owners:
                shared = sorted({f"{a} / {b}" if a != b else a for a in mine for b in theirs if overlap(a, b)})
                if shared:
                    problems.append(f"claims the same files as {other}: {', '.join(shared)}")
            owners.append((file, mine))
        elif kind == "handoff":
            check_handoff(note, config, rule, root, problems)
        results.append({"file": str(file), "words": words(text), "problems": problems})
    return results


def summary(folder, config, root):
    rule, rows = config["notes"]["handoff"], []
    for path in sorted(Path(folder).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        note, problems = parse(text), []
        fields = note["fields"]
        if "status" not in fields:
            continue
        check_common(note, text, "handoff", rule, problems)
        check_handoff(note, config, rule, root, problems)
        decisions = fields.get("open decisions", "")
        pending = section(note, rule, "Decisions") or ("" if decisions.lower() in NONE else decisions)
        rows.append({"note": path.name, "status": fields["status"], "archive": "no: " + "; ".join(w) if (w := not_archivable(fields, config)) else "not ruled out",
                     "to_commit": len(bullets(section(note, rule, "Files to commit"))), "problems": len(problems), "decisions": pending})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", help="brief, handoff, summary, or a note type from the config")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--config", help="config file (default: search upwards for .director/config.json)")
    args = parser.parse_args(argv)
    try:
        config, config_root = dc.load(args.config)
        root = project_root(config_root, args.config or dc.find())
        if args.kind == "summary":
            if len(args.paths) != 1 or not Path(args.paths[0]).is_dir():
                raise NoteError("summary takes one folder of handoff notes")
            rows = summary(args.paths[0], config, root)
            if args.json:
                print(json.dumps(rows, ensure_ascii=False))
                return 0
            for row in rows:
                print(f"{row['note']} | {row['status']} | archive {row['archive']} | {row['to_commit']} file(s) to commit"
                      + (f" | {row['problems']} PROBLEM(S), run: handoff" if row["problems"] else ""))
            for row in rows:
                if row["decisions"]:
                    print(f"\nDecisions from {row['note']}:\n{row['decisions']}")
            return 0
        if args.kind not in config["notes"]:
            raise NoteError(f"unknown note type '{args.kind}' (known: {', '.join(config['notes'])}, summary)")
        results = check_files(args.kind, args.paths, config, root)
    except (dc.ConfigError, NoteError, OSError, UnicodeDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(results, ensure_ascii=False))
    else:
        for result in results:
            print(f"{'PROBLEM' if result['problems'] else 'ok     '} {result['file']} ({result['words']} words)")
            for problem in result["problems"]:
                print(f"  - {problem}")
    return 1 if any(r["problems"] for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
