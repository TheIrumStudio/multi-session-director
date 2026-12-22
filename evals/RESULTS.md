# What was checked

Date: 2026-12-17. macOS 27 (Apple silicon), Python 3.15, git 2.56, Claude Code 2.1.347, Codex CLI 0.177.4.

## Automatic tests

`python3 -m unittest discover -s tests`: 58 tests pass. They include:

- eight processes borrowing and returning two slots in a loop, with never two holders of one slot;
- twelve processes seeing the same expired slot at once, five rounds, always exactly one winner;
- a holder that is stopped, killed, reuses a process id, sits in another worktree, or goes silent;
- eight sessions committing at once, and a commit made by another session in the middle of ours;
- made-up Claude Code and Codex logs with repeated, copied and half-written lines, and a check
  that no prompt text or folder name is printed.

On 2026-12-22 the repository's workflow ran the same tests and the walkthrough on Ubuntu with
Python 3.10 and 3.13. All passed.

To see whether the two lock races are really tested, the `flock` call was removed in a copy. Both
tests then failed.

## Checked by hand

- **Real logs, one developer's machine:** the number of Claude Code responses counted by
  `sessiontokens.py` matched a separate count of unique response ids. In 155 Codex logs, the sum of the
  requests equalled the running total that Codex itself had written, in every one.
- **Codex sandbox** (`codex sandbox`, workspace-write): the default lock folder is blocked and the
  error says what to set. With `lock_dir` set to `.director/locks`, `get`, `run` and `status` work.
- **Install:** from a local copy of this repository into empty Claude Code and Codex
  configurations. Both listed the plugin as enabled.
- `claude plugin validate --strict`, also with `--profile directory`: nothing to report.

## Fresh agents

Two agents (Claude Sonnet 5.5) that were given only the installed skill folder and a copy of the
example, with the two tasks in [evals.json](evals.json). Both finished with the expected outcome.

| Task | Went well | Got in the way | Changed |
|---|---|---|---|
| Direct two sessions | Briefs without overlap; one owner for the shared entry file; found the vague brief and the unsupported "confirmed"; noticed that the code behind a tidy handoff was missing | `summary` said "archive yes" for that handoff; no place for open questions in a brief; unclear where to start | `summary` now says "not ruled out" and the skill says to look at the real thing; cited files and lines must exist; "Ask first" in the template; a short list of starting points; advice for a file both features need |
| Commit in a shared folder | Committed exactly its own file and paragraph; left the staged file and the other paragraph alone; borrowed and returned a device | Had to write its own filter to separate two edits in one file; the preview showed names only | `--list-hunks` and `--hunk`; line counts in the preview; advice on stale slots, `{slot}` and long messages |

The changes were tested by the automatic tests. The two tasks were **not** run again afterwards.

## Not tested

- **Linux by hand.** The workflow runs the tests and the walkthrough on Ubuntu (see above), but
  nobody has used the scripts on a Linux machine.
- Python 3.11, 3.12 and 3.14, network folders, and Windows with or without WSL.
- Whether the skill starts by itself for the prompts in `evals.json`; the fresh agents were told to read it.
- Gemini CLI. The extension file follows its documented format, but it was not installed or run there.
- A fresh agent in Codex. Installing and the sandbox were checked, a full task was not.
- Real savings. No before-and-after comparison of real projects has been made, so none is claimed.
- Several real sessions working at once with this plugin. The tests use processes, not agents.
