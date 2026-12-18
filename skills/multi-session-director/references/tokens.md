# Spending fewer tokens

## Where they go

In a session, each request sends everything so far. Hosts cache the unchanged beginning, and
cached tokens are cheaper, but they still count. Run
`python3 scripts/sessiontokens.py report --days 7` and look at three numbers:

| Number | If it is high |
|---|---|
| median first request | Shorten what loads at the start, and open fewer small sessions |
| re-read share, with a large median "largest request" | Keep reading and logs out of the main session |
| share of the most expensive model | Set tiers in briefs; give chores to a cheaper helper |

## What each claim rests on

**Documented** (Claude Code, read 2026-12-17; check again, these change):

- The cache matches an exact beginning, so a change near the start makes everything after it
  new. Switching model or effort, and compacting, break it. Editing a source file, or the root
  `CLAUDE.md`, does not; the edited `CLAUDE.md` also does not apply until the session is
  cleared, compacted or restarted. ([prompt caching](https://code.claude.com/docs/en/prompt-caching))
- Parallel sessions in the same folder can share a cached beginning. Sessions in different
  folders, worktrees included, do not. (same page)
- Cached reads cost 0.1 times a new token on most models and less on some; writing costs 1.25
  times for a five-minute cache and 2 times for an hour. ([pricing](https://platform.claude.com/docs/en/about-claude/pricing))
- Aim for under 200 lines per `CLAUDE.md`. Splitting it with `@imports` does not save anything,
  because imports load too. ([memory](https://code.claude.com/docs/en/memory))
- Each teammate in an agent team has its own context; the docs give about 7 times the tokens of
  a standard session when teammates run in plan mode. ([costs](https://code.claude.com/docs/en/costs))

**Documented** (Codex, read 2026-12-17): project instruction files stop loading at 32 KiB
together by default ([AGENTS.md](https://developers.openai.com/codex/guides/agents-md)), and
subagents use more tokens than one agent doing the same work
([subagents](https://developers.openai.com/codex/subagents)).

**Arithmetic**: a line in an always-loaded file is sent with every request of every session. A
10,000-token log read at request 20 of 100 is sent 80 more times, mostly at the cached price.

**Habit, not measured here**: short briefs, files in place of messages, one person directing.
They are cheap and prevent redoing work, but this skill has no number for them. Do not invent one.

## The levers

1. **Always-loaded files.** Keep what every task needs: how to test, what never to do, where
   things are. Move status, history and single-area rules out, and leave a link that says when
   to open it. `contextsize.py audit` shows sizes and repeats. A rule repeated in `CLAUDE.md`
   and `AGENTS.md` is not paid twice by one host, but the two copies drift apart: keep the text
   in one and have the other import or link to it.
2. **Tools and connectors.** Definitions may load at the start. Turn off the ones this project
   never uses, in the host's settings, between sessions. That is the user's setting: suggest it.
3. **Big documents.** Give a section: `docs/design.md#Units`. Split a document when sessions
   regularly need one part only.
4. **Logs and command output.** `quietrun.py -- make test`. Raise `--max` or open the saved log
   at a line number when the excerpt is not enough. If it printed no error but the exit code is
   not 0, set `--pattern` for that tool.
5. **Images.** View several as one contact sheet at low size, then zoom into the suspicious one.
6. **Wide searches.** A helper agent reads, you keep the conclusion. Ask for file:line, not text.
7. **Waiting.** A sleeping session is free; a polling one is not. Use one blocking command.
8. **Model tier.** Match the tier to the decision left, not to how important the feature is.
   Cheaper per token is not cheaper per feature if it has to be redone: compare per feature.

## Measure a change

1. Note the date and change **one** habit.
2. Work normally until each side has several finished features of similar size.
3. Compare per feature:

```
python3 scripts/sessiontokens.py compare --project my-game \
  --before 2030-03-01..2030-03-07 --before-units 6 \
  --after  2030-03-08..2030-03-14 --after-units 5
```

4. Report what it is: "per finished feature, re-read tokens fell from A to B; the second week
   had more small fixes". A difference is not proof of cause, and weeks differ.

Count a feature as finished when its handoff says `confirmed`, so redoing work shows up in the
number. Raw token counts of different models are not comparable in money: add `prices` to the
config (per million tokens, from your provider's page) to get a cost. No prices are shipped
because they go out of date.

What the tool cannot see: work done on another machine, logs already deleted, web or cloud
sessions, and the quality of the result.

## Other tools

For daily and monthly bills use a usage reporter such as
[ccusage](https://github.com/ryoppippi/ccusage). For habits inside a single Claude Code session
(when to compact, clear or rewind, which plugins to remove) see
[Token Shield](https://github.com/khalilmaaouni/token-shield). In Claude Code, `/usage` also
breaks usage down. This skill covers the part between sessions: whether to split, what each one
loads, and cost per finished feature across Claude Code and Codex logs.
