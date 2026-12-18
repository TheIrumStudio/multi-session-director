# One folder or several

## Choose

| | Same folder | One worktree each |
|---|---|---|
| Good for | edits to separate files, projects with a huge import or build cache, work nobody else must build meanwhile | overlapping files, risky changes, long work, anything that needs its own branch or must build alone |
| Costs | half-written code of others can break your build; commits need care | another checkout and its caches, a merge at the end, ignored files (`.env`, caches) must be set up again |
| Tokens | Claude Code sessions can share a cached beginning | each folder starts its own |

Use worktrees by default when each session can build in one at a reasonable cost. The shared
folder is for projects where it cannot, such as a game whose import cache takes an hour.

In a worktree, commit as usual. Merge one branch at a time, and run the tests after each merge.
Remove a worktree only after checking for uncommitted and ignored files you still need.

## Rules in a shared folder

- Change only the files your brief says you own.
- No `git stash`, `reset --hard`, `checkout`, `switch`, `clean` or `add .`. They act on
  everybody's work.
- If your build breaks in a file you do not own, look at `git status` first: it is probably
  half-written. Test in a worktree of the last commit plus your files, and leave theirs alone.
- End programs by the process id you started, never by a shared name.

## Committing only your files

The index is shared, so a plain `git add` and `git commit` include what others have staged, and
can fail or mix when two run together. `pathcommit.py` instead:

1. builds a private index from the last commit and adds only the named files;
2. runs the `pre-commit` and `commit-msg` hooks on it, and signs if git is set to sign;
3. moves the branch only if it still points where it did. If another session committed
   meanwhile, it starts again on top of that commit. Without this check the new tree would
   silently undo the other commit;
4. updates the shared index for your files only.

```
python3 scripts/pathcommit.py -m "Show heights in feet" --from-handoff notes/handoffs/feet.md --commit
```

For a longer message or trailers such as `Co-Authored-By`, use `-F FILE`.

It refuses folders, files that are half staged, and repositories in the middle of a merge. It
does not push. It needs git 2.36 or later, and write access to `.git`, which the Codex workspace
sandbox does not give without approval.

### A file with two sessions' edits

List the changes, then name yours. Files, hunks and patches can go in one commit:

```
python3 scripts/pathcommit.py --list-hunks docs/rules.md
python3 scripts/pathcommit.py -m "Add the units rule" src/units.py --hunk docs/rules.md@1a2b3c4d --commit
```

An id is made from the changed lines, so it stays valid while others edit elsewhere in the file.
The other changes stay uncommitted in the folder.

Edits with two or fewer unchanged lines between them share one hunk. Then save a normal diff
(`git diff -U1 -- FILE`) to a temporary file, remove the other session's lines, and pass it with
`--patch`. If the two edits depend on each other, let one session commit both, with the other
owner's agreement. In a handoff, mark such a file `(part: which lines)`;
`--from-handoff` then stops instead of taking all of it.

Some hooks check the files on disk and not the index, so they see everybody's changes.
