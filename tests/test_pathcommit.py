import os
import subprocess
import unittest

from helpers import Project, clean_env

import pathcommit


class PathcommitTest(Project):
    def setUp(self):
        super().setUp()
        self.repo()
        for name in ("mine.txt", "theirs.txt", "shared.txt", "old.txt"):
            self.write(name, "".join(f"{name} line {i}\n" for i in range(20)))
        self.git("add", ".")
        self.git("commit", "-qm", "first")

    def commit(self, *args, **kw):
        return self.tool("pathcommit.py", "-m", "Mine", *args, **kw)

    def committed(self):
        return self.git("show", "--name-only", "--format=", "HEAD").split()

    def hook(self, name, body):
        path = self.write(f".git/hooks/{name}", "#!/bin/sh\n" + body)
        path.chmod(0o755)

    def test_leaves_other_peoples_work_alone(self):
        self.write("mine.txt", "new\n")
        self.write("theirs.txt", "half done\n")
        self.write("staged.txt", "staged by someone\n")
        self.git("add", "staged.txt")
        (self.root / "old.txt").unlink()
        self.write("made here [1].txt", "x\n")
        before, stored = self.git("rev-parse", "HEAD"), self.git("count-objects")
        out = self.commit("mine.txt", "old.txt", "made here [1].txt")
        self.assertEqual(self.git("count-objects"), stored)
        self.assertIn("would commit", out.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), before)
        self.commit("mine.txt", "old.txt", "made here [1].txt", "--commit")
        self.assertEqual(self.git("show", "--name-status", "--format=%s", "HEAD").split("\n"),
                         ["Mine", "", "A\tmade here [1].txt", "M\tmine.txt", "D\told.txt"])
        self.assertEqual(self.git("status", "--porcelain"), "A  staged.txt\n M theirs.txt")
        self.assertIn("nothing to commit", self.commit("mine.txt", "--commit").stdout)
        self.assertEqual([p.name for p in (self.root / ".git").glob("pathcommit-*")], [])

    def test_only_my_hunk_of_a_shared_file(self):
        lines = (self.root / "shared.txt").read_text().splitlines(True)
        self.write("shared.txt", "".join(["my line\n"] + lines[1:]))
        patch = self.root.parent / "mine.diff"
        patch.write_text(self.git("diff", "--", "shared.txt") + "\n")
        self.write("shared.txt", "".join(["my line\n"] + lines[1:-1] + ["their line\n"]))
        self.commit("--patch", patch, "--commit")
        self.assertIn("my line", self.git("show", "HEAD:shared.txt"))
        self.assertNotIn("their line", self.git("show", "HEAD:shared.txt"))
        self.assertIn("their line", (self.root / "shared.txt").read_text())
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertIn("shared.txt", self.commit("shared.txt").stdout)
        self.git("add", "shared.txt")
        self.assertIn("already staged", self.commit("--patch", patch, code=2).stderr)

    def test_choose_hunks_by_id(self):
        lines = (self.root / "shared.txt").read_text().splitlines(True)
        lines[4], lines[8], lines[12] = "my line\n", "their line\n", "my other line\n"
        self.write("shared.txt", "".join(lines))
        self.write("mine.txt", "new\n")
        listed = self.tool("pathcommit.py", "--list-hunks", "shared.txt").stdout
        ids = [line for line in listed.splitlines() if line.startswith("shared.txt@")]
        self.assertEqual(len(ids), 3)
        self.write("shared.txt", "added above by them\n" + "".join(lines))  # positions move, ids do not
        args = ["--hunk", ids[0], "--hunk", ids[2], "mine.txt"]
        self.assertIn("+2 -2  shared.txt", self.commit(*args).stdout)
        self.commit(*args, "--commit")
        self.assertEqual(sorted(self.committed()), ["mine.txt", "shared.txt"])
        lines[8] = "shared.txt line 8\n"
        self.assertEqual(self.git("show", "HEAD:shared.txt") + "\n", "".join(lines))
        self.assertEqual(self.git("diff", "--numstat"), "2\t1\tshared.txt")
        self.assertIn("no change", self.commit("--hunk", ids[0], code=1).stderr)
        self.assertIn("FILE@ID", self.commit("--hunk", "shared.txt", code=1).stderr)

    def test_refuses_folders_unknown_and_outside_files(self):
        self.write("folder/a.txt", "a")
        self.assertIn("is a folder", self.commit("folder", code=1).stderr)
        self.assertIn("no such file", self.commit("typo.txt", code=1).stderr)
        self.assertIn("outside", self.commit("../x", code=1).stderr)
        self.commit(code=1)

    def test_paths_are_relative_to_the_current_folder(self):
        self.write("folder/a.txt", "a")
        self.commit("a.txt", "--commit", cwd=self.root / "folder")
        self.assertEqual(self.committed(), ["folder/a.txt"])

    def test_refuses_a_half_staged_file_and_a_merge(self):
        self.write("mine.txt", "staged\n")
        self.git("add", "mine.txt")
        self.write("mine.txt", "later\n")
        self.assertIn("staged and then changed", self.commit("mine.txt", "--commit", code=2).stderr)
        self.git("add", "mine.txt")
        self.write(".git/MERGE_HEAD", "x")
        self.assertIn("under way", self.commit("mine.txt", "--commit", code=2).stderr)

    def test_hooks_run_and_can_refuse(self):
        self.write("mine.txt", "new\n")
        self.hook("pre-commit", "git diff --cached --name-only > seen; exit 1\n")
        before = self.git("rev-parse", "HEAD")
        self.assertIn("pre-commit hook refused", self.commit("mine.txt", "--commit", code=2).stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), before)
        self.assertEqual((self.root / "seen").read_text(), "mine.txt\n")
        self.hook("pre-commit", "echo tidy > mine.txt; git add mine.txt\n")
        self.hook("commit-msg", 'echo "Ticket: 1" >> "$1"\n')
        self.commit("mine.txt", "--commit")
        self.assertEqual(self.git("show", "HEAD:mine.txt"), "tidy")
        self.assertIn("Ticket: 1", self.git("log", "-1", "--format=%B"))
        self.write("mine.txt", "again\n")
        self.hook("pre-commit", "git add theirs.txt\n")
        self.write("theirs.txt", "half done\n")
        self.assertIn("added other files", self.commit("mine.txt", "--commit", code=2).stderr)

    def test_a_commit_made_meanwhile_is_kept(self):
        """Another session commits after we read HEAD; our tree must not undo it."""
        self.write("mine.txt", "new\n")
        self.write("theirs.txt", "done\n")
        self.hook("pre-commit", "[ -e once ] && exit 0; touch once\n"
                  "env -u GIT_INDEX_FILE git -c core.hooksPath=/dev/null commit -qm Theirs theirs.txt\n")
        out = self.commit("mine.txt", "--commit")
        self.assertIn("starting again", out.stderr)
        self.assertEqual(self.git("log", "--format=%s").split("\n"), ["Mine", "Theirs", "first"])
        self.assertEqual(self.git("show", "HEAD:theirs.txt"), "done")
        self.assertEqual(self.git("status", "--porcelain"), "?? once")

    def test_many_sessions_commit_at_once(self):
        names = [f"s{i}.txt" for i in range(8)]
        for name in names:
            self.write(name, name)
        jobs = [subprocess.Popen(self.command("pathcommit.py", "-m", name, name, "--commit"), cwd=self.root,
                                 env=clean_env(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) for name in names]
        results = [(j.communicate(timeout=60)[1], j.returncode) for j in jobs]
        for (error, code), name in zip(results, names):
            if code:  # allowed to give up, never to lose work
                self.assertIn("kept committing", error)
                self.commit(name, "--commit")
        self.assertEqual(set(names) - set(self.git("ls-tree", "--name-only", "HEAD").split()), set())
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_first_commit_of_a_new_repository(self):
        new = self.root / "new"
        new.mkdir()
        self.git("init", "-q", "-b", "main", cwd=new)
        self.git("config", "user.name", "Test", cwd=new)
        self.git("config", "user.email", "test@example.invalid", cwd=new)
        (new / "a").write_text("a")
        (new / "b").write_text("b")
        self.assertIn("+1 -0  a", self.commit("a", cwd=new).stdout)
        self.commit("a", "--commit", cwd=new)
        self.assertEqual(self.git("status", "--porcelain", cwd=new), "?? b")

    def test_works_in_a_worktree(self):
        other = self.root.parent / "other"
        self.git("worktree", "add", "-q", str(other))
        (other / "mine.txt").write_text("there\n")
        self.commit("mine.txt", "--commit", cwd=other)
        self.assertEqual(self.git("status", "--porcelain", cwd=other), "")
        self.assertNotIn("there", self.git("show", "main:mine.txt"))

    def test_files_from_a_handoff(self):
        self.write("mine.txt", "new\n")
        note = self.write("note.md", "# N\n\n## Files to commit\n- `mine.txt`\n")
        self.commit("--from-handoff", note, "--commit")
        self.assertEqual(self.committed(), ["mine.txt"])
        note = self.write("note.md", "# N\n\n## Files to commit\n- `shared.txt` (part: the first line)\n")
        self.assertIn("--patch", self.commit("--from-handoff", note, code=1).stderr)


if __name__ == "__main__":
    unittest.main()
