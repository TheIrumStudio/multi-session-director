import json
import sys
import unittest

from helpers import Project, clean_env

import contextsize
import quietrun
import sessiontokens


def claude(id_, time, model="model-a", session="s1", new=10, read=0, write=0, out=5, **extra):
    return json.dumps({"type": "assistant", "timestamp": time, "sessionId": session, **extra, "message": {
        "id": id_, "model": model, "content": [{"type": "text", "text": "SECRET WORDS"}],
        "usage": {"input_tokens": new, "cache_read_input_tokens": read, "cache_creation_input_tokens": write, "output_tokens": out}}})


def codex(type_, time, **payload):
    return json.dumps({"type": type_, "timestamp": time, "payload": payload})


def codex_usage(time, total, **last):
    return codex("event_msg", time, type="token_count", info={"total_token_usage": {"total_tokens": total}, "last_token_usage": last})


class SessionTokensTest(Project):
    def setUp(self):
        super().setUp()
        self.write("claude/projects/-home-me-game/s1.jsonl", "\n".join([
            claude("m1", "2030-01-01T10:00:00Z", new=10, write=990),
            claude("m1", "2030-01-01T10:00:01Z", new=10, write=990),  # second block of one response
            '{"type": "user", "message": {"content": "SECRET WORDS"}}',
            claude("m2", "2030-01-01T10:01:00Z", new=0, read=1000, write=500),
            claude("m3", "2030-01-01T10:02:00Z", model="<synthetic>", new=99999),
            '{"broken',
        ]))
        self.write("claude/projects/-home-me-game/s1/subagents/agent-1.jsonl",
                   claude("h1", "2030-01-01T10:01:30Z", model="model-b", new=100, isSidechain=True))
        self.write("claude/projects/-home-me-site/s2.jsonl", "\n".join([
            claude("m1", "2030-01-01T10:00:00Z", session="s2", new=10, write=990),  # copied by a fork
            claude("n1", "2030-02-01T10:00:00Z", session="s2", new=0, read=1000, write=10)]))
        usage = dict(input_tokens=1000, cached_input_tokens=800, cache_write_input_tokens=50, output_tokens=20)
        self.write("codex/sessions/2030/01/r.jsonl", "\n".join([
            codex("session_meta", "2030-01-01T09:00:00Z", id="c1", cwd="/home/me/game"),
            codex("turn_context", "2030-01-01T09:00:00Z", model="model-c"),
            codex_usage("2030-01-01T09:00:01Z", 1020, **usage),
            codex_usage("2030-01-01T09:00:02Z", 1020, **usage),  # repeated, nothing new was sent
            codex_usage("2030-01-01T09:00:03Z", 2040, **usage)]))
        self.env = clean_env(CLAUDE_CONFIG_DIR=str(self.root / "claude"), CODEX_HOME=str(self.root / "codex"))

    def tokens(self, *args, **kw):
        return self.tool("sessiontokens.py", *args, env=self.env, **kw)

    def report(self, *args):
        return json.loads(self.tokens("report", "--days", "99999", "--json", *args).stdout)

    def test_counts_each_response_once(self):
        r = self.report("--host", "claude-code", "--project", "game")
        self.assertEqual((r["requests"], r["input"], r["cache_write"], r["cache_read"], r["output"]), (3, 110, 1490, 1000, 15))
        self.assertEqual((r["sessions"], r["helpers"]), (1, 1))
        self.assertEqual((r["median_first_request"], r["median_largest_request"]), (1000, 1500))
        self.assertEqual(sorted(r["models"]), ["model-a", "model-b"])
        self.assertEqual(self.report("--host", "claude-code")["requests"], 4)

    def test_codex_cached_input_is_not_counted_twice(self):
        r = self.report("--host", "codex", "--project", "/home/me/game")
        self.assertEqual((r["requests"], r["input"], r["cache_read"], r["cache_write"], r["output"]), (2, 300, 1600, 100, 40))
        self.assertEqual(list(r["models"]), ["model-c"])

    def test_never_shows_content_or_folders(self):
        for args in (["report", "--days", "99999", "--sessions"], ["report", "--days", "99999", "--sessions", "--json"],
                     ["compare", "--before", "2030-01-01..2030-01-02", "--after", "2030-02-01..2030-02-02"]):
            out = self.tokens(*args)
            for private in ("SECRET", "game", "home", "claude/"):
                self.assertNotIn(private, out.stdout + out.stderr)

    def test_compare_per_finished_unit(self):
        args = ["compare", "--host", "claude-code", "--before", "2030-01-01..2030-01-01", "--after", "2030-02-01..2030-02-01"]
        out = json.loads(self.tokens(*args, "--before-units", "3", "--after-units", "1", "--json").stdout)
        change = {c["measure"]: (c["before"], c["after"]) for c in out["changes"]}
        self.assertEqual(change["requests"], (1, 1))
        self.assertEqual(change["output"], (5, 5))
        self.assertIsNone(out["after"]["median_first_request"], "that session continues an older one")
        self.assertIn("not its cause", self.tokens(*args).stdout)
        self.tokens(*args, "--before-units", "3", code=2)
        self.tokens("compare", "--before", "yesterday", "--after", "2030-02-01..2030-02-01", code=2)
        self.tokens("compare", "--before-sessions", "s1", "--after-sessions", "nope", code=1)
        self.tokens("compare", "--before-sessions", "s1", "--after-sessions", "c1")

    def test_cost_only_at_configured_prices(self):
        self.assertIsNone(self.report()["cost"])
        price = {"input": 1e6, "cache_read": 0, "cache_write": 0, "output": 0}
        self.configure(prices=[{"match": "model-a", **price}])
        self.assertIsNone(self.report()["cost"])
        self.assertEqual(self.report()["unpriced_models"], ["model-b", "model-c"])
        self.configure(prices=[{"match": "model-", **price}])
        self.assertEqual(self.report("--host", "claude-code", "--project", "game")["cost"], 110)

    def test_split_arithmetic(self):
        def split(**kw):
            args = [x for k, v in kw.items() for x in (f"--{k.replace('_', '-')}", str(v))]
            return json.loads(self.tokens("split", *args, "--json").stdout)
        r = split(start=100, growth=10, requests=4, parts=2, reread=20, read_ratio=0.5, write_ratio=2)
        # One session sends 100, 110, 120, 130. Two send 100, 110 and 120, 130.
        self.assertEqual(r["one_session"], {"sent": 460, "re_read": 330, "new": 130, "weighted": 425.0})
        self.assertEqual((r["split"]["sent"], r["split"]["re_read"], r["split"]["new"]), (460, 220, 240))
        self.assertGreater(split(start=70000, growth=1500, requests=30, parts=3)["weighted_change"], 0)
        self.assertLess(split(start=70000, growth=1500, requests=300, parts=3)["weighted_change"], 0)
        self.tokens("split", "--start", "1", "--growth", "1", "--requests", "2", "--parts", "3", code=2)


class ContextSizeTest(Project):
    def test_audit(self):
        rule = "Always run the formatter on every changed file before you finish your work"
        self.write("CLAUDE.md", f"# Rules\n@docs/more.md\n- {rule}.\n" + "x\n" * 200)
        self.write("docs/more.md", "# More\nShort.\n")
        self.write("AGENTS.md", f"* **{rule}!**\n")
        self.write("big.md", "# Big\n한글 네 자\n")
        out = json.loads(self.tool("contextsize.py", "audit", "big.md", "--json").stdout)
        self.assertEqual({f["file"]: f["always_loaded"] for f in out["files"]},
                         {"CLAUDE.md": ["claude-code"], "docs/more.md": ["claude-code"], "AGENTS.md": ["codex"], "big.md": []})
        self.assertEqual([(r["a"], r["b"]) for r in out["repeats"]], [("CLAUDE.md:3", "AGENTS.md:1")])
        self.assertEqual(out["over_limit"], ["CLAUDE.md: 203 lines, limit 200"])
        self.assertIn("OVER LIMIT", self.tool("contextsize.py", "audit", "--strict", code=1).stdout)

    def test_estimate(self):
        self.assertEqual(contextsize.estimate("abcd" * 10, 4), 10)
        self.assertEqual(contextsize.estimate("한글", 4), 2)

    def test_read_one_section(self):
        self.write("d.md", "# A\nintro\n## Locks\none\n```\n# not a heading\n```\n### Detail\ntwo\n## Other\nthree\n## Locks later\n")
        self.assertIn("    3-9 ", self.tool("contextsize.py", "sections", "d.md").stdout)
        self.assertEqual(self.tool("contextsize.py", "read", "d.md", "locks").stdout,
                         "## Locks\none\n```\n# not a heading\n```\n### Detail\ntwo\n")
        self.assertIn("2 headings match", self.tool("contextsize.py", "read", "d.md", "lock", code=2).stderr)
        self.assertIn("no heading", self.tool("contextsize.py", "read", "d.md", "zebra", code=2).stderr)


class QuietRunTest(Project):
    def test_condense(self):
        lines = [f"step {i} ok" for i in range(500)]
        lines[100] = "a.c:10: error: bad thing"
        lines[200] = "a.c:99: error: bad thing"
        lines[300] = "0 errors so far"
        out, total, matches = quietrun.condense("\n".join(lines), tail=2)
        self.assertEqual((total, matches), (500, 2))
        self.assertEqual(out, ["99: step 98 ok", "100: step 99 ok", "101: a.c:10: error: bad thing   [x2]", "102: step 101 ok",
                               "103: step 102 ok", "--- last 2 lines", "499: step 498 ok", "500: step 499 ok"])

    def test_run_keeps_exit_code_and_full_log(self):
        code = "import sys\nfor i in range(300): print('line', i)\nprint('ValueError: no', file=sys.stderr)\nsys.exit(3)"
        out = self.tool("quietrun.py", "--log", "full.log", "--", sys.executable, "-c", code, code=3).stdout
        self.assertIn("ValueError: no", out)
        self.assertIn("exit code 3", out)
        self.assertLess(len(out.splitlines()), 20)
        self.assertEqual(len((self.root / "full.log").read_text().splitlines()), 301)
        self.assertIn("ValueError", self.tool("quietrun.py", "--read", "full.log").stdout)
        self.tool("quietrun.py", "--", "no-such-program-here", code=127)
        self.tool("quietrun.py", code=2)
        self.tool("quietrun.py", "--read", "none.log", code=2)

    def test_error_codes_and_names_match(self):
        for line in ("x.cs(1,2): error CS0103: no", "java.lang.NullPointerException", "FAILED (failures=1)", "Traceback (most recent call last):"):
            self.assertEqual(quietrun.condense(line)[2], 1, line)
        for line in ("0 errors, 0 failed", "no errors found", "terrorize"):
            self.assertEqual(quietrun.condense(line)[2], 0, line)


if __name__ == "__main__":
    unittest.main()
