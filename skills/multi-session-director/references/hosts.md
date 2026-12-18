# Host notes

Read 2026-12-17. Hosts change quickly; trust the linked page over this one.

## Claude Code

- **Loads every session:** `CLAUDE.md` files from the project and its parents, the user's own,
  `.claude/rules/` without a path filter, and everything they `@import`.
  ([memory](https://code.claude.com/docs/en/memory)) `contextsize.py` covers the project's
  files, not the user's.
- **Tier:** set the model when opening a session or calling a helper. A subagent without a model
  normally runs on the opener's. ([subagents](https://code.claude.com/docs/en/sub-agents))
- **Worktrees:** `claude --worktree NAME`; `.worktreeinclude` copies chosen ignored files.
  ([worktrees](https://code.claude.com/docs/en/worktrees))
- **Agent teams** (experimental) have their own task list and messages for teammates of one
  lead. Use them for that; use this skill's notes and locks for sessions that live on their own,
  in different hosts, or over several days. ([agent teams](https://code.claude.com/docs/en/agent-teams))
- **Logs:** `~/.claude/projects/`, or under `CLAUDE_CONFIG_DIR`.

## Codex

- **Loads every session:** `AGENTS.md` from the project root down to the working folder, up to
  32 KiB together by default. ([AGENTS.md](https://developers.openai.com/codex/guides/agents-md))
- **Tier:** a subagent inherits the model and effort of its parent unless set.
  ([subagents](https://developers.openai.com/codex/subagents))
- **Sandbox:** `.git` is read-only in the workspace sandbox, including a worktree's real git
  folder. ([security](https://developers.openai.com/codex/agent-approvals-security)) Set
  `lock_dir` in the config as [locks.md](locks.md) describes. `pathcommit.py --commit` needs
  approval to run outside the sandbox; its preview does not.
- **Logs:** `~/.codex/sessions/`, or under `CODEX_HOME`.

## Both on one project

Keep the rules in one file. Either make `CLAUDE.md` a single line, `@AGENTS.md`, plus what only
Claude Code needs, or link one file to the other. Give both hosts the same `lock_dir`.

## Any other tool

The notes are Markdown and the scripts are ordinary commands, so any agent that can run Python
can use them. Add its instruction files under `always_loaded` in the config.
`sessiontokens.py` reads Claude Code and Codex logs only; [extending.md](extending.md) shows how
to add another.
