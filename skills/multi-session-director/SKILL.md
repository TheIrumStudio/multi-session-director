---
name: multi-session-director
description: Plan and run work across several coding-agent sessions on one codebase while keeping token use down. Covers whether to split at all (one session, helper agent or separate session), short complete briefs, file ownership, handoff notes with evidence, model tiers, locks for a shared editor, emulator or port, committing only your own files in a shared folder, trimming always-loaded instruction files, and measuring tokens before and after from local Claude Code or Codex logs. Use when someone wants to run or coordinate parallel agent sessions, write a brief or handoff, stop sessions overwriting each other or fighting over a device, close finished sessions safely, or find out why multi-session work burns so many tokens and cut it. Not for explaining a single bill or usage limit, prompt caching in an app's own API code, writing thread or database locks in application code, plain git questions, or building a multi-agent product with an SDK.
license: MIT
---

# Multi-Session Director

Several sessions on one codebase fail in a few repeatable ways: work is split so finely that
nobody finishes it, two sessions edit one file, one takes another's emulator, "done" turns out
to mean "written", and every session pays again to load the same context. This skill prevents
those with the least process that works.

Scripts are in `scripts/` beside this file and need only Python 3.10+. Run them from the
project, with the path to this folder: `python3 <this folder>/scripts/<name>.py`. They read
`.director/config.json` if the project has one; copy [assets/config.json](assets/config.json)
to start. Each has `--help`. Examples below shorten the path to `scripts/`.

Where to begin:

- **Asked to prepare or start sessions:** read the notes already there, then sections 1 and 2.
- **Asked about token use:** section 3, and measure first.
- **Sessions clash over files or a device:** sections 4 and 5.
- **Asked to close, continue or hand over work:** section 6, then 7.

## 1. Decide whether to split

Start with one session. Split only when the gain is clear, because each new session loads the
host's instructions and tools again, re-reads the code, and knows only what its brief says.

| Use | When |
|---|---|
| This session | The default. Steps depend on each other, or touch the same files |
| A helper agent | Much reading for a small answer, an independent check, or a mechanical chore on a cheaper tier. Its reading stays out of your context |
| A separate session | A result of its own, files of its own, no need for another session's unfinished work, and someone may want to steer it alone |

Split by **outcome, not by size or phase**. One feature stays in one session from the open
questions to the finished change. Cutting it into "decide", "build" and "check" sessions looks
cheaper per request, but unstated knowledge is lost at each cut and sessions close with little
done. For the arithmetic and a worked decision, read
[references/splitting.md](references/splitting.md).

Before running anything in parallel, name the files each session owns. If two need the same
file, run them one after the other or give the file to one of them. When both features must be
connected in one file (an app's entry point, a menu), one session owns it, and connecting the
other is a named last step after both, not something each does on its own.

## 2. Brief each session

Copy [assets/brief.md](assets/brief.md). A brief has a goal, the one to three things to read,
the files it owns, what is already decided, and a checkable end. Leave out the story of how you
got there; link a file instead. Questions the user must answer go under "Ask first"; do not
write a guess under "Decided". If an old brief for the same work exists, update that one. Never
hand over a whole conversation to save writing a brief: the new session then pays for all of it
on every request.

State the model tier every time. In many hosts a session or helper with no model set inherits
the opener's, so silence means the most expensive one. The config's `tiers` can name your host's
model for each.

| Tier | For |
|---|---|
| decide | open decisions, new structure, risky review, directing |
| build | making something already decided, fixing, testing |
| carry | moving, listing, committing a given list, finding error lines |

A `build` session that meets an open decision asks; it does not decide quietly.

```
python3 scripts/notecheck.py brief notes/briefs/*.md     # complete, short, no two claim one file
```

## 3. Keep every session small

Most input tokens in a long session are the same context sent again, so what matters is how
much is in it and how many requests re-send it. In order of effect for most projects:

1. **Load less at the start.** `contextsize.py audit` sizes the files every session loads and
   finds rules written twice. Keep rules there, move status and history to linked documents.
   Disconnect tools the project does not use.
2. **Read sections, not files.** `contextsize.py sections FILE`, then
   `contextsize.py read FILE "Heading"`. Search before opening code.
3. **Keep logs out.** `quietrun.py -- COMMAND` saves the full log and prints errors and the end.
4. **Do not look twice.** Put findings in a file and give its path. Do not repeat a helper's search.
5. **Do not poll or chat.** A message makes the other session send its whole context again. Wait
   inside one command (`--wait`), rely on the host's finished notice, put detail in notes.
6. **Leave the cache alone.** Choose model, effort and tools when the session starts; use a
   helper for a cheaper step instead of switching the session back and forth.

Never claim a saving you did not measure. `sessiontokens.py compare` reads local logs, counts
only numbers, and compares cost per finished feature. Read
[references/tokens.md](references/tokens.md) before advising on savings: it separates what is
documented, what is arithmetic and what is habit, and shows how to measure.

## 4. Share an editor, emulator or port

List the resource under `resources` in the config, then:

```
python3 scripts/reslock.py run editor --owner <unique session name> -- <command using {slot}>
python3 scripts/reslock.py get editor --owner <name> --wait 600      # prints editor/<slot>
python3 scripts/reslock.py beat editor/<slot> --owner <name>         # before each use in long work
python3 scripts/reslock.py put  editor/<slot> --owner <name>
```

Prefer `run`; it cannot forget to return the slot. Use the slot name that `get` printed, never
one written into a script. `{slot}` is optional: use it when the command must know which one it
got. `get` and `run` take over a slot whose holder has gone silent by themselves, so there is
nothing to clear by hand. If `beat` exits 4 the slot is no longer yours: stop touching it,
because what you see there now is someone else's work. Exit 2 means nothing is free: do other
work or wait, and never clear another session's lock or kill its process. `put --force` is a
person's decision. Setup, limits and sandboxes: [references/locks.md](references/locks.md).

## 5. Commit from a shared folder

With other sessions' changes in the same folder, `git add` and `git commit` take whatever they
staged. Commit exactly your files through a private index, and read the preview's line counts:

```
python3 scripts/pathcommit.py -m "Message" path/one path/two            # preview only
python3 scripts/pathcommit.py -m "Message" path/one path/two --commit
python3 scripts/pathcommit.py --list-hunks shared/file                  # two sessions' edits in one file
python3 scripts/pathcommit.py -m "Message" --hunk shared/file@<id> --commit
```

Commit only when the user or the brief says so. Never stash, reset, switch branches or clean in
a shared folder. To choose between a shared folder and worktrees, or when edits sit too close to
separate, read [references/shared-folder.md](references/shared-folder.md).

## 6. Finish with evidence

Copy [assets/handoff.md](assets/handoff.md). Use these words exactly:

| Status | Means |
|---|---|
| applied, awaiting check | it is in the project **and** the real code path uses it |
| confirmed | both of those, **and** someone saw it in a named build or run |

A test scene, a file on disk or a passing unit test alone is not "confirmed". Write what you did
not verify. If one item was broken, check its siblings before reporting.

```
python3 scripts/notecheck.py handoff notes/handoffs/<name>.md
python3 scripts/notecheck.py summary notes/handoffs        # the director reads this, not every note
```

The checker reads the note, not the truth. Before you close a session or repeat its claim, open
the lines it cites and run the brief's "Done when" yourself.

Close or archive a session only when its work is finished, no decision is open, its child
sessions are finished, and nobody is talking to it. A "ready" line alone is not enough; verify
the other three. If it stopped for an answer, it is blocked, not finished.

## 7. Direct

The director keeps the list, opens and closes sessions, and collects decisions; it does not
build. Cap active sessions (`max_active_sessions`, default 4, to tune) and count those waiting
for an answer too, since the person is usually the bottleneck. Ask related questions together
with options and a recommendation, and only those the project's documents do not already answer.
Turn a correction given twice into a checklist line or a script. Read
[references/directing.md](references/directing.md) when you are the director or hand the role on.

## Open when needed

- [references/hosts.md](references/hosts.md): which files load, model settings and sandbox limits in Claude Code, Codex and other tools.
- [references/extending.md](references/extending.md): add a tier, resource, note type, status, host or translated heading.

## Boundaries

Opening sessions costs the user's money and attention: do it when they asked for parallel work,
otherwise propose it with the split and the tiers. These scripts never start agents, push, send
anything, or change host settings.
