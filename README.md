# Multi-Session Director

A skill for Claude Code and Codex that helps you run several coding-agent sessions on one codebase without clashes, lost work or wasted tokens.

<img src="docs/demo.gif" alt="The walkthrough: a vague brief is stopped, a forgotten device lock is taken over, a build log is cut down, and only one session's file is committed" width="100%">

It gives your agent:

- a **first question**: should this be split at all? One session, a helper agent or a separate session, with the costs of splitting counted;
- **short templates** for briefs and handoff notes, and a checker that catches vague briefs, two sessions claiming one file, and "done" without evidence;
- a **lock** for things only one session can use at a time: an editor, an emulator, a port;
- a **safe commit** that takes only your files from a folder other sessions are editing;
- **token tools**: size and repeats of always-loaded files, one section of a big document, short logs, and a before-and-after comparison per finished feature.

The scripts need Python 3.10 or newer and nothing else. They never start agents, push, or use the network. The token tool reads your local session logs and prints only numbers, model names, times and session ids.

## Install

Claude Code:

```
/plugin marketplace add TheIrumStudio/multi-session-director
/plugin install multi-session-director@multi-session-director
```

Codex:

```
codex plugin marketplace add TheIrumStudio/multi-session-director
codex plugin add multi-session-director@multi-session-director
```

Gemini CLI:

```
gemini extensions install https://github.com/TheIrumStudio/multi-session-director
```

The token reports read Claude Code and Codex logs only. The other tools do not depend on the host.

For another tool that reads the Agent Skills format, copy `skills/multi-session-director` into its skills folder.

Then ask, for example:

- "Should this be one session or three? Write the briefs."
- "Find out why our agent sessions use so many tokens, and cut it."
- "Two sessions keep fighting over the emulator. Set up locks."
- "Can I close these finished sessions?"

## Try it

```
python3 examples/tide-clock/walkthrough.py
```

The walkthrough plays two sessions in a temporary copy of a small made-up project. No agent is started. It checks briefs, lends devices, takes over a forgotten one, refuses a "confirmed" without evidence, and commits one session's file while the other's stays untouched.

## The scripts

They are in `skills/multi-session-director/scripts/`. Each has `--help`.

| Script | Use | Writes |
|---|---|---|
| `reslock.py` | borrow and return shared resources | lock files in `.git`, or a folder you choose |
| `pathcommit.py` | commit only named files or hunks | a commit, only with `--commit` |
| `notecheck.py` | check briefs and handoffs, sum up many | nothing |
| `contextsize.py` | size of always-loaded files, repeats, sections | nothing |
| `quietrun.py` | run a command, print errors, keep the full log | the log file |
| `sessiontokens.py` | report and compare tokens, estimate a split | nothing |
| `director_config.py` | check and print the project's settings | nothing |

## Settings

Copy `skills/multi-session-director/assets/config.json` to `.director/config.json` in your project and delete what you do not need. Tiers, resources, note types, statuses, translated headings and the files each host loads are all settings. [Extending](skills/multi-session-director/references/extending.md) has a working example of each.

## How much does it save?

We do not give a percentage, because it depends on your project. What we can say:

- **One real project, one month:** one developer, one game, Claude Code, 2026-11-22 to 2026-12-22, read with `sessiontokens.py report`. 1,855 sessions and 517 helper agents made 126,126 requests. 98.1% of all input was re-read from the cache. A session's first request was 93,849 tokens at the median, and the project's `CLAUDE.md` was about 2,300 of those (an estimate). Helper agents used 4.9% of all tokens. This describes one machine. It is not a saving.
- **A real log:** `quietrun.py --read` printed 7,486 of 36,384,497 characters of that project's Unity editor log.
- **Measured on the sample files:** `quietrun.py` printed 745 of 41,018 characters of the sample build log and kept both errors. This shows how the tool works, not what you will save.
- **Arithmetic:** with the made-up inputs in [splitting.md](skills/multi-session-director/references/splitting.md), splitting a short job cost 44% more input and splitting a long one 36% less. Splitting is not always cheaper.
- **Yours:** `sessiontokens.py compare` measures tokens per finished feature before and after a change of habits.

The sample session logs in `examples/` are invented. Their numbers are not results.

## Other tools

Claude Code's own [agent teams](https://code.claude.com/docs/en/agent-teams) (experimental) give one lead and its teammates a shared task list and messages, and other community plugins offer worktree workflows and file claims. [ccusage](https://github.com/ryoppippi/ccusage) reports daily usage and cost. [Token Shield](https://github.com/khalilmaaouni/token-shield) covers habits inside a Claude Code session, such as caching and compacting. This plugin is about the part between sessions, in either host: whether to split, what each session is told, who holds which device, what counts as done, and what a finished feature cost. It works beside all of them and copies code from none.

## Limits

- The lock only works if every session uses it, on macOS or Linux, on a local disk. Windows needs WSL.
- In Codex's workspace sandbox `.git` is read-only: set `lock_dir`, and approve commits. See [host notes](skills/multi-session-director/references/hosts.md).
- `pathcommit.py` needs git 2.36 or newer.
- Token counts in `contextsize.py` are rough estimates, marked `~`.
- Session log formats are not a public interface and may change.
- What was tested, and what was not, is in [evals/RESULTS.md](evals/RESULTS.md).

## Tests

```
python3 -m unittest discover -s tests
```

MIT licence. 한국어: [README.ko.md](README.ko.md)
