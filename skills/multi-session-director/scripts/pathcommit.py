#!/usr/bin/env python3
"""Commit only the files you name, in a working folder other sessions are editing too.

  pathcommit.py -m "Message" FILE...                 show what would be committed
  pathcommit.py -m "Message" FILE... --commit        commit it
  pathcommit.py --list-hunks FILE                    changes in a mixed file, each with an id
  pathcommit.py -m "Message" --hunk FILE@ID ...      commit only these changes of it
  pathcommit.py -m "Message" --patch mine.diff ...   the same from a diff you edited yourself
  pathcommit.py -m "Message" --from-handoff note.md  take the list under "Files to commit"

FILE, --hunk and --patch can be combined. Files are relative to the current directory;
paths in a patch or a handoff note are relative to the repository root. It builds the commit in a private index, so nothing
another session has staged is included, and it moves the branch only if nobody else
moved it meanwhile (otherwise it starts again on the new commit). It never pushes.

Exit codes: 0 done or nothing to do · 1 bad usage · 2 git, a hook or the state of the
repository stopped it; the branch did not move.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import director_config as dc  # noqa: E402
import notecheck  # noqa: E402

BUSY = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


class Stop(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


class Repo:
    def __init__(self, folder):
        self.top, self.extra = None, {}
        self.top = Path(self.git("rev-parse", "--show-toplevel", cwd=folder))

    def run(self, *args, index=None, cwd=None, stdin=None):
        # Literal pathspecs: a file named "a*.txt" must not match its neighbours.
        env = dict(os.environ, GIT_LITERAL_PATHSPECS="1", **self.extra)
        env.pop("GIT_INDEX_FILE", None)
        if index:
            env["GIT_INDEX_FILE"] = str(index)
        return subprocess.run(["git", *args], cwd=cwd or self.top, env=env, capture_output=True,
                              input=stdin, text=True, encoding="utf-8", errors="surrogateescape")

    def git(self, *args, **kw):
        out = self.run(*args, **kw)
        if out.returncode:
            raise Stop(f"git {args[0]} failed: {(out.stderr or out.stdout).strip()}")
        return out.stdout.rstrip("\n")

    def names(self, *args, **kw):
        return [n for n in self.git(*args, "-z", **kw).split("\0") if n]

    def head(self):
        out = self.run("rev-parse", "-q", "--verify", "HEAD^{commit}")
        return out.stdout.strip() if out.returncode == 0 else None

    def refuse_if_busy(self):
        for name in BUSY:
            if (self.top / self.git("rev-parse", "--git-path", name)).exists():
                raise Stop(f"a merge, rebase or cherry-pick is under way ({name}); finish it first")


def wanted_files(repo, names, base):
    files = []
    for name in names:
        path = Path(os.path.normpath(base / name))
        try:
            rel = path.relative_to(repo.top)
        except ValueError:
            raise Stop(f"{name} is outside this repository", 1) from None
        if path.is_dir() and not path.is_symlink():
            raise Stop(f"{name} is a folder. Name files: a folder may hold another session's work", 1)
        rel = rel.as_posix()
        if not os.path.lexists(path) and not repo.names("ls-files", "--", rel) and \
                not (repo.head() and repo.names("ls-tree", "--name-only", "HEAD", "--", rel)):
            raise Stop(f"no such file, now or in the last commit: {name}", 1)
        if rel not in files:
            files.append(rel)
    return files


def refuse_partly_staged(repo, files, patches):
    """Refreshing the shared index afterwards would drop what someone staged by hand."""
    for patch in patches:
        # "added<TAB>removed<TAB>path" records
        mixed = [line.split("\t", 2)[2] for line in repo.names("apply", "--numstat", str(patch))]
        taken = repo.names("diff", "--cached", "--name-only", "--no-renames", "--", *mixed) if mixed else []
        if taken:
            raise Stop("already staged by someone: " + ", ".join(taken) + ". Find out who before committing part of it")
    if not files:
        return
    staged = set(repo.names("diff", "--cached", "--name-only", "--no-renames", "--", *files))
    unstaged = set(repo.names("diff", "--name-only", "--no-renames", "--", *files))
    both = sorted(staged & unstaged)
    if both:
        raise Stop("staged and then changed again: " + ", ".join(both) +
                   ". Find out who staged it before committing")


def hunks(repo, rel):
    """The file's changes against the last commit as (id, text), after the diff's header.

    The id comes from the changed lines, not from a position, so it still names the same
    change after another session edits elsewhere in the file. One line of context keeps
    neighbouring edits apart while git can still place them."""
    diff = repo.git("diff", "--no-color", "--no-ext-diff", "--no-renames", "-U1", "HEAD", "--", rel) + "\n"
    head, *parts = re.split(r"(?m)^(?=@@ )", diff)
    found, seen = [], {}
    for part in parts:
        edits = "\n".join(line for line in part.split("\n")[1:] if line[:1] in ("+", "-"))
        key = hashlib.sha256(edits.encode("utf-8", "surrogateescape")).hexdigest()[:8]
        seen[key] = seen.get(key, 0) + 1
        found.append((key if seen[key] == 1 else f"{key}-{seen[key]}", part))
    return head, found


def patch_from_hunks(repo, chosen, base, folder):
    """Write one patch file holding the chosen hunks of each file."""
    wanted = {}
    for item in chosen:
        name, at, key = item.rpartition("@")
        if not at:
            raise Stop(f"--hunk takes FILE@ID, as --list-hunks prints it; got {item}", 1)
        wanted.setdefault(wanted_files(repo, [name], base)[0], []).append(key)
    text = ""
    for rel, keys in wanted.items():
        head, found = hunks(repo, rel)
        missing = set(keys) - {key for key, _ in found}
        if missing:
            raise Stop(f"{rel} has no change {', '.join(sorted(missing))} now; run --list-hunks again", 1)
        text += head + "".join(part for key, part in found if key in keys)
    path = Path(folder) / "hunks.diff"
    path.write_text(text, encoding="utf-8", errors="surrogateescape", newline="")
    return path


def build(repo, head, files, patches, index):
    index.unlink(missing_ok=True)
    repo.git("read-tree", head if head else "--empty", index=index)
    if files:
        # -A records deletions; every path is exact, so nothing else comes along.
        repo.git("add", "-A", "--", *files, index=index)
    for patch in patches:
        out = repo.run("apply", "--cached", "--whitespace=nowarn", str(patch), index=index)
        if out.returncode:
            raise Stop(f"{patch} does not apply to the last commit: {out.stderr.strip()}")


def changed(repo, head, index):
    if head:
        return repo.names("diff", "--cached", "--name-only", "--no-renames", head, index=index)
    return repo.names("ls-files", index=index)


def hook(repo, index, name, *args):
    out = repo.run("hook", "run", "--ignore-missing", name, *(("--", *args) if args else ()), index=index)
    if out.stderr.strip() or out.stdout.strip():
        print((out.stdout + out.stderr).strip(), file=sys.stderr)
    return out.returncode == 0


def commit(repo, message, files, patches, no_verify, tries=5):
    folder = Path(repo.git("rev-parse", "--absolute-git-dir"))
    # Beside the real index, so hooks and filters that look for it behave as usual.
    with tempfile.TemporaryDirectory(dir=folder, prefix="pathcommit-") as temp:
        index, text = Path(temp) / "index", Path(temp) / "message"
        for _ in range(tries):
            head = repo.head()
            build(repo, head, files, patches, index)
            before = changed(repo, head, index)
            if not before:
                return None, []
            if not no_verify and not hook(repo, index, "pre-commit"):
                raise Stop("the pre-commit hook refused")
            text.write_text(message.rstrip() + "\n", encoding="utf-8")
            if not no_verify and not hook(repo, index, "commit-msg", str(text)):
                raise Stop("the commit-msg hook refused")
            paths = changed(repo, head, index)
            extra = sorted(set(paths) - set(before))
            if extra:
                raise Stop("the pre-commit hook added other files: " + ", ".join(extra))
            tree = repo.git("write-tree", index=index)
            sign = ["-S"] if repo.run("config", "--type=bool", "commit.gpgsign").stdout.strip() == "true" else []
            new = repo.git("commit-tree", *sign, *(["-p", head] if head else []), "-F", str(text), tree)
            # Compare and swap: without the old value, a commit made by another session
            # since we read HEAD would be silently undone by our tree.
            moved = repo.run("update-ref", "-m", "commit: " + message.splitlines()[0], "HEAD", new, head or "0" * len(new))
            if moved.returncode == 0:
                refresh(repo, paths)
                hook(repo, None, "post-commit")
                return new, paths
            if repo.head() == head:
                raise Stop(f"could not move the branch: {moved.stderr.strip()}")
            print("another session committed meanwhile; starting again on its commit", file=sys.stderr)
        raise Stop("other sessions kept committing; try again")


def refresh(repo, paths):
    """Point the shared index at the new commit for our paths only. Otherwise git would
    show our commit as staged to be undone, and the next plain commit would undo it."""
    for _ in range(20):
        out = repo.run("reset", "-q", "--", *paths)
        if out.returncode == 0 or "index.lock" not in out.stderr:
            break
        time.sleep(0.25)
    if out.returncode:
        print(f"committed, but the shared index was not refreshed: {out.stderr.strip()}\n"
              "run: git reset -q -- " + " ".join(paths), file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", metavar="FILE", help="file to commit whole, including a deleted one")
    text = parser.add_mutually_exclusive_group(required=True)
    text.add_argument("-m", "--message")
    text.add_argument("-F", "--message-file", help="for longer messages and trailers")
    text.add_argument("--list-hunks", metavar="FILE", help="show the changes in FILE with their ids, and stop")
    parser.add_argument("--hunk", action="append", default=[], metavar="FILE@ID", help="one change from --list-hunks; may repeat")
    parser.add_argument("--patch", action="append", default=[], help="diff holding only your hunks; may repeat")
    parser.add_argument("--from-handoff", metavar="NOTE", help="read whole files from a handoff note's list")
    parser.add_argument("--commit", action="store_true", help="make the commit (default: only show it)")
    parser.add_argument("--no-verify", action="store_true", help="skip the pre-commit and commit-msg hooks")
    parser.add_argument("--config", help="director config, for translated headings in the note")
    args = parser.parse_args(argv)
    scratch = tempfile.TemporaryDirectory(prefix="pathcommit-")
    try:
        if args.list_hunks:
            repo = Repo(Path.cwd())
            _, found = hunks(repo, wanted_files(repo, [args.list_hunks], Path.cwd().resolve())[0])
            for key, part in found:
                print(f"{args.list_hunks}@{key}\n" + "\n".join("  " + line for line in part.rstrip("\n").split("\n")))
            if not found:
                print("no changes against the last commit (a new file has no hunks; commit it whole)")
            return 0
        message = args.message if args.message is not None else Path(args.message_file).read_text(encoding="utf-8")
        if not message.strip():
            raise Stop("the message is empty", 1)
        repo = Repo(Path.cwd())
        files = wanted_files(repo, args.files, Path.cwd().resolve())
        if args.from_handoff:
            config, _ = dc.load(args.config, start=repo.top)
            listed = notecheck.files_to_commit(Path(args.from_handoff).read_text(encoding="utf-8"), config)
            files += [f for f in wanted_files(repo, listed, repo.top) if f not in files]
        patches = [Path(p).resolve() for p in args.patch]
        for patch in patches:
            if not patch.is_file():
                raise Stop(f"no patch file {patch}", 1)
        if args.hunk:
            patches.append(patch_from_hunks(repo, args.hunk, Path.cwd().resolve(), scratch.name))
        if not files and not patches:
            raise Stop("name at least one file, --hunk or --patch", 1)
        repo.refuse_if_busy()
        refuse_partly_staged(repo, files, patches)
        if args.commit:
            new, paths = commit(repo, message, files, patches, args.no_verify)
            if new is None:
                print("nothing to commit: these files match the last commit")
                return 0
            print(f"committed {new[:12]}")
            counts = repo.git("show", "--numstat", "--no-renames", "--format=", new)
        else:
            with tempfile.TemporaryDirectory(prefix="pathcommit-") as temp:
                # New file contents go to a throwaway store, so that a preview writes nothing.
                objects = Path(temp) / "objects"
                objects.mkdir()
                repo.extra = {"GIT_OBJECT_DIRECTORY": str(objects), "GIT_ALTERNATE_OBJECT_DIRECTORIES":
                              str((repo.top / repo.git("rev-parse", "--git-path", "objects")).resolve())}
                index, head = Path(temp) / "index", repo.head()
                build(repo, head, files, patches, index)
                paths = changed(repo, head, index)
                against = head or repo.git("hash-object", "-w", "-t", "tree", "--stdin", stdin="")  # the empty tree
                counts = repo.git("diff", "--cached", "--numstat", "--no-renames", against, index=index)
            print("would commit (add --commit to do it):" if paths else "nothing to commit: these files match the last commit")
        for line in counts.splitlines():  # "-" instead of a number means a binary file
            added, removed, path = line.split("\t", 2)
            print(f"  +{added} -{removed}  {path}")
        return 0
    except (Stop, notecheck.NoteError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return getattr(exc, "code", 1)
    except (dc.ConfigError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        scratch.cleanup()


if __name__ == "__main__":
    sys.exit(main())
