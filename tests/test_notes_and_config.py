import json
import re
import unittest

from helpers import SKILL, Project

import director_config
import notecheck

BRIEF = """# Brief: login form
- Tier: build

## Goal
Show an error when the password is wrong.

## Read first
- `docs/auth.md#Errors`

## Owns
- `src/login/**`

## Decided
- Wording is in docs/auth.md.

## Done when
- The form test passes.
"""

HANDOFF = """# Handoff: login form
- Status: applied, awaiting check
- Open decisions: none
- Child sessions: none
- Archive: ready

## Done
- Error text under the field.

## Evidence
| Item | Where it is | What uses it | Seen in |
|---|---|---|---|
| error text | src/login/form.py:10 | src/app.py:3 | - |

## Files to commit
- `src/login/form.py`

## Not verified
- On a phone.

## Next
- none
"""


class NotesTest(Project):
    def setUp(self):
        super().setUp()
        self.configure()
        self.write("docs/auth.md", "x")
        self.write("src/login/form.py", "x\n" * 12)
        self.write("src/app.py", "x\n" * 3)

    def problems(self, kind, *texts, code=1):
        files = [self.write(f"notes/{i}.md", t) for i, t in enumerate(texts)]
        out = self.tool("notecheck.py", kind, *files, "--json", code=code)
        return [p for r in json.loads(out.stdout) for p in r["problems"]]

    def test_good_notes_pass(self):
        self.problems("brief", BRIEF, code=0)
        self.problems("handoff", HANDOFF, code=0)

    def test_templates_have_the_right_shape_but_must_be_filled_in(self):
        for kind in ("brief", "handoff"):
            text = (SKILL / f"assets/{kind}.md").read_text()
            found = self.problems(kind, text)
            self.assertTrue(any("unfilled placeholders" in p for p in found))
            self.assertFalse([p for p in found if "no '## " in p or "line above" in p], found)

    def test_brief_problems(self):
        self.assertEqual(self.problems("brief", BRIEF.replace("## Done when\n- The form test passes.\n", "")), ["no '## Done when' section"])
        self.assertEqual(self.problems("brief", BRIEF.replace("docs/auth.md#", "docs/gone.md#")), ["'Read first' names a missing file: docs/gone.md"])
        self.assertIn("tier 'huge'", self.problems("brief", BRIEF.replace("Tier: build", "Tier: huge"))[0])
        self.assertIn("over the limit", self.problems("brief", BRIEF + "word " * 500)[0])
        self.assertIn("TBD", self.problems("brief", BRIEF.replace("Show an error", "TBD"))[0])

    def test_two_briefs_for_the_same_files(self):
        other = BRIEF.replace("src/login/**", "src/login/form.py")
        self.assertIn("claims the same files", self.problems("brief", BRIEF, other)[0])
        self.problems("brief", BRIEF, BRIEF.replace("src/login/**", "src/logout/**"), code=0)

    def test_overlap(self):
        yes = [("a/b.py", "a/b.py"), ("a/**", "a/b/c.py"), ("a/", "a/b.py"), ("a/*.py", "a/b*"), ("**/*.md", "docs/**"), ("a/**", "a/b/**")]
        no = [("a/b.py", "a/c.py"), ("a/**", "b/**"), ("a/*.py", "a/*.md"), ("a/**", "ab.py")]
        for a, b in yes:
            self.assertTrue(notecheck.overlap(a, b) and notecheck.overlap(b, a), (a, b))
        for a, b in no:
            self.assertFalse(notecheck.overlap(a, b) or notecheck.overlap(b, a), (a, b))

    def test_status_needs_its_evidence(self):
        found = self.problems("handoff", HANDOFF.replace("applied, awaiting check", "confirmed"))
        self.assertEqual(found, ["'error text' is called 'confirmed' without: Seen in"])
        found = self.problems("handoff", HANDOFF.replace("src/app.py:3", ""))
        self.assertEqual(found, ["'error text' is called 'applied, awaiting check' without: What uses it"])
        found = self.problems("handoff", re.sub(r"\|.*\n", "", HANDOFF).replace("## Evidence\n", "## Evidence\nlooked fine\n"))
        self.assertIn("needs an evidence table", found[0])
        found = self.problems("handoff", HANDOFF.replace("src/app.py:3", "src/app.py:30").replace("form.py:10", "gone.py"))
        self.assertEqual(found, ["'error text' cites src/login/gone.py, which does not exist", "'error text' cites src/app.py:30, which does not exist"])
        self.assertIn("is not one of", self.problems("handoff", HANDOFF.replace("applied, awaiting check", "done"))[0])

    def test_archive_needs_everything_closed(self):
        text = HANDOFF.replace("Open decisions: none", "Open decisions: 1").replace("Child sessions: none", "Child sessions: icons still runs")
        self.assertEqual(self.problems("handoff", text), ["marked ready to archive, but decisions are open; child sessions are not finished"])

    def test_files_to_commit_exist(self):
        self.assertIn("never existed: src/x.py", self.problems("handoff", HANDOFF.replace("`src/login/form.py`", "`src/x.py`"))[0])
        self.assertIn("names a folder", self.problems("handoff", HANDOFF.replace("`src/login/form.py`", "`src/login`"))[0])

    def test_summary_lists_decisions(self):
        self.write("notes/a.md", HANDOFF)
        self.write("notes/b.md", HANDOFF.replace("Open decisions: none", "Open decisions: 1") + "\n## Decisions\n- Red or blue? Recommend red.\n")
        self.write("notes/readme.md", "# Not a handoff\n")
        out = self.tool("notecheck.py", "summary", "notes").stdout
        self.assertIn("a.md | applied, awaiting check | archive not ruled out | 1 file(s)", out)
        self.assertIn("b.md | applied, awaiting check | archive no: decisions are open", out)
        self.assertIn("Decisions from b.md:\n- Red or blue?", out)
        self.assertNotIn("readme", out)
        self.assertNotIn("PROBLEM", out.splitlines()[0])
        self.assertIn("1 PROBLEM(S)", out.splitlines()[1])

    def test_own_note_type_and_translated_heading(self):
        self.configure(notes={"review": {"fields": ["Verdict"], "sections": {"Findings": ["Findings", "발견"]}}})
        self.problems("review", "# R\n- Verdict: pass\n\n## 발견\n- 없음\n", code=0)
        self.assertEqual(self.problems("review", "# R\n- Verdict: pass\n"), ["no '## Findings' section"])
        self.tool("notecheck.py", "poem", "notes/0.md", code=2)


class ConfigTest(Project):
    def test_sample_config_is_valid(self):
        self.write(".director/config.json", (SKILL / "assets/config.json").read_text())
        self.assertIn("ok:", self.tool("director_config.py", "--check").stdout)
        self.write("deep/er/x", "")
        self.assertIn("editor-1", self.tool("director_config.py", cwd=self.root / "deep/er").stdout)

    def test_defaults_without_a_config(self):
        self.assertEqual(json.loads(self.tool("director_config.py").stdout), director_config.DEFAULTS)
        self.assertEqual(director_config.check(director_config.DEFAULTS), [])

    def test_mistakes_are_named(self):
        for config, message in (
            ({"resource": {}}, "unknown key 'resource'"),
            ({"resources": {"a": {"slots": []}}}, "'slots' must be"),
            ({"resources": {"a": {"slots": ["x"], "stale": 5}}}, "unknown key 'stale'"),
            ({"resources": {"a": {"slots": ["x"], "guard": "rm x"}}}, "list of strings"),
            ({"lock_order": ["a"]}, "unknown resource 'a'"),
            ({"prices": [{"match": "x"}]}, "each price needs"),
            ({"always_loaded": ["CLAUDE.md"]}, "must be an object"),
            ({"archive_statuses": ["finished"]}, "unknown status 'finished'"),
        ):
            self.configure(**config)
            self.assertIn(message, self.tool("director_config.py", "--check", code=1).stderr)


if __name__ == "__main__":
    unittest.main()
