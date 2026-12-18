#!/usr/bin/env python3
"""Find, check and print the project's director config.

Every script in this folder reads the same optional file, `.director/config.json`,
searched from the current directory upwards. Without it the defaults below apply.

Usage:
  director_config.py                 print the effective config as JSON
  director_config.py --check         only report problems
  director_config.py --config FILE   use this file instead of searching

Exit codes: 0 ok, 1 the config is missing (when named) or invalid.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

CONFIG_NAME = ".director/config.json"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")

DEFAULTS = {
    # What kind of thinking a job needs. "model" is whatever your host calls it;
    # leave it null and the tier is only a label in briefs.
    "tiers": {
        "decide": {"use_for": "open decisions, new structure, risky review, directing", "model": None},
        "build": {"use_for": "making something already decided, fixing, testing", "model": None},
        "carry": {"use_for": "moving, listing, committing a given file list, finding error lines", "model": None},
    },
    "max_active_sessions": 4,
    # Shared things only one session may use at a time. See references/locks.md.
    "resources": {},
    "lock_order": [],
    "lock_dir": None,
    # Note types checked by notecheck.py. A heading may list translations.
    "notes": {
        "brief": {
            "max_words": 400,
            "fields": ["Tier"],
            "sections": {
                "Goal": ["Goal"],
                "Read first": ["Read first"],
                "Owns": ["Owns"],
                "Done when": ["Done when"],
                "Decided": ["Decided"],
            },
        },
        "handoff": {
            "max_words": 700,
            "fields": ["Status", "Open decisions", "Child sessions", "Archive"],
            "sections": {
                "Done": ["Done"],
                "Evidence": ["Evidence"],
                "Files to commit": ["Files to commit"],
                "Not verified": ["Not verified"],
                "Next": ["Next"],
            },
        },
    },
    # How many evidence cells a status needs (Where it is / What uses it / Seen in).
    "statuses": {"in progress": 0, "blocked": 0, "applied, awaiting check": 2, "confirmed": 3},
    "archive_statuses": ["applied, awaiting check", "confirmed"],
    # Files each host loads in every session. Patterns are relative to the project root.
    "always_loaded": {
        "claude-code": ["CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md", ".claude/rules/**/*.md"],
        "codex": ["AGENTS.md", "AGENTS.override.md"],
    },
    "max_always_loaded_lines": 200,
    "max_always_loaded_bytes": 32768,
    # Optional prices per million tokens, for sessiontokens.py. None are shipped: they go stale.
    "prices": [],
}


class ConfigError(Exception):
    pass


def find(start=None):
    here = Path(start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / CONFIG_NAME).is_file():
            return folder / CONFIG_NAME
    return None


def load(path=None, start=None):
    """Return (config, root). root is the folder that holds .director/, or the start folder."""
    if path:
        path = Path(path).resolve()
        if not path.is_file():
            raise ConfigError(f"no config file at {path}")
    else:
        path = find(start)
    config = copy.deepcopy(DEFAULTS)
    if path is None:
        return config, Path(start or Path.cwd()).resolve()
    try:
        own = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if not isinstance(own, dict):
        raise ConfigError(f"{path}: the top level must be an object")
    problems = []
    for key, value in own.items():
        if key.startswith("_"):  # "_note" keys are comments
            continue
        if key not in DEFAULTS:
            problems.append(f"unknown key '{key}'")
        elif key in ("tiers", "notes") and isinstance(value, dict):
            config[key].update(value)
        else:
            config[key] = value
    problems += check(config)
    if problems:
        raise ConfigError(f"{path}: " + "; ".join(problems))
    root = path.parent.parent if path.parent.name == ".director" else path.parent
    return config, root


def _argv(value):
    return value is None or (isinstance(value, list) and value and all(isinstance(v, str) for v in value))


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check(config):
    problems = []
    for key, kind in (("tiers", dict), ("resources", dict), ("notes", dict), ("statuses", dict), ("always_loaded", dict),
                      ("lock_order", list), ("archive_statuses", list), ("prices", list)):
        if not isinstance(config[key], kind):
            problems.append(f"'{key}' must be {'an object' if kind is dict else 'a list'}")
    if problems:
        return problems
    for name, tier in config["tiers"].items():
        if not isinstance(tier, dict):
            problems.append(f"tier '{name}' must be an object")
    for name, res in config["resources"].items():
        if not NAME.match(name):
            problems.append(f"resource name '{name}' may use only letters, digits, '.', '_' and '-'")
        if not isinstance(res, dict):
            problems.append(f"resource '{name}' must be an object")
            continue
        for key in res:
            if key not in ("slots", "stale_minutes", "scope", "guard", "cleanup", "min_free_disk_gb", "note"):
                problems.append(f"resource '{name}': unknown key '{key}'")
        slots = res.get("slots")
        if not isinstance(slots, list) or not slots or len(set(map(str, slots))) != len(slots):
            problems.append(f"resource '{name}': 'slots' must be a list of different names")
        elif not all(isinstance(s, str) and NAME.match(s) for s in slots):
            problems.append(f"resource '{name}': slot names may use only letters, digits, '.', '_' and '-'")
        for key in ("stale_minutes", "min_free_disk_gb"):
            if key in res and not (_number(res[key]) and res[key] > 0):
                problems.append(f"resource '{name}': '{key}' must be a number above 0")
        if res.get("scope", "repo") not in ("repo", "machine"):
            problems.append(f"resource '{name}': 'scope' must be 'repo' or 'machine'")
        for key in ("guard", "cleanup"):
            if not _argv(res.get(key)):
                problems.append(f"resource '{name}': '{key}' must be a command as a list of strings")
    for host, patterns in config["always_loaded"].items():
        if not isinstance(patterns, list) or not all(isinstance(p, str) for p in patterns):
            problems.append(f"'always_loaded' for '{host}' must be a list of file patterns")
    for name in config["lock_order"]:
        if name not in config["resources"]:
            problems.append(f"'lock_order' names unknown resource '{name}'")
    for kind, rule in config["notes"].items():
        if not isinstance(rule, dict) or not isinstance(rule.get("sections"), dict) or not isinstance(rule.get("fields", []), list):
            problems.append(f"note type '{kind}' needs 'sections' (object) and 'fields' (list)")
    for status, cells in config["statuses"].items():
        if cells not in (0, 1, 2, 3):
            problems.append(f"status '{status}' must need 0 to 3 evidence cells")
    for status in config["archive_statuses"]:
        if status not in config["statuses"]:
            problems.append(f"'archive_statuses' names unknown status '{status}'")
    for price in config["prices"]:
        if not isinstance(price, dict) or "match" not in price or not all(
                _number(price.get(k)) for k in ("input", "cache_read", "cache_write", "output")):
            problems.append("each price needs 'match', 'input', 'cache_read', 'cache_write' and 'output'")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", help="config file (default: search upwards for %s)" % CONFIG_NAME)
    parser.add_argument("--check", action="store_true", help="print only whether the config is valid")
    args = parser.parse_args(argv)
    try:
        config, root = load(args.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.check:
        source = args.config or find()
        print(f"ok: {source}" if source else "ok: no config file, defaults in use")
    else:
        print(json.dumps(config, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
