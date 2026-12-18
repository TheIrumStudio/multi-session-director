# Sharing an editor, an emulator or a port

`scripts/reslock.py` lends named slots. It cannot stop a session that ignores it, so the rule
"borrow first" belongs in the always-loaded instructions, in one line.

## Set up

```json
{
  "resources": {
    "editor":   {"slots": ["editor-1", "editor-2"], "stale_minutes": 60, "min_free_disk_gb": 20},
    "emulator": {"slots": ["5560", "5562"], "stale_minutes": 15, "scope": "machine",
                 "guard": ["./tools/enough-memory.sh"], "cleanup": ["./tools/reset-emulator.sh"]}
  },
  "lock_order": ["editor", "emulator"]
}
```

| Key | Meaning |
|---|---|
| `slots` | The names handed out. Use something the command needs: a folder, a port, a device id |
| `stale_minutes` | Without a beat for this long, the next `get` may take the slot. Default 60, to tune: longer than your longest silent step |
| `scope` | `repo` (default): shared by all worktrees of the repository. `machine`: shared by every project of this user that uses the same resource and slot names |
| `guard` | A command run before lending. Any exit code but 0 refuses (exit 3) |
| `cleanup` | Run when a slot is taken over from a session that vanished, before the new one gets it. `DIRECTOR_SLOT` and `DIRECTOR_PREVIOUS_OWNER` are set |
| `min_free_disk_gb` | Refuse when the project's disk has less free |
| `lock_order` | Take resources in this order. Borrowing backwards is refused, so two sessions cannot wait for each other forever |

`guard` and `cleanup` run commands from the project's config with your rights, as build scripts
do. Read them before using a config you did not write.

## Use

- **One command:** `reslock.py run editor --owner login-form -- ./build.sh --project {slot}`.
  It beats by itself and returns the slot when the command ends, fails or is interrupted.
- **Several steps:** `get`, then `beat` before each use, then `put`. `beat` both refreshes and
  checks. Stop if it exits 4.
- **A program you leave open:** `get editor --owner NAME --pid <its process id>`. While that
  process lives, the slot is not taken over, even without beats. Use the long-lived program's
  id, not that of the shell a tool call runs in, which ends at once.
- **Nothing free:** `--wait 600` waits inside one command. Give your host's command timeout room.
- **Two different resources:** return the first before waiting for the second when you can.

Owner names must be unique per session. The same name twice is refused, because otherwise two
sessions could both believe they hold one slot.

## What went wrong without this

| Failure | What the tool does |
|---|---|
| A script had slot 2 written in, the session had borrowed slot 1, and returning "its" slot freed someone else's | `put` and `beat` check the owner |
| A long test stopped beating, the device was reset for another session, and the first went on taking screenshots of a stranger's screen | `beat` and `check` fail with exit 4 |
| Two sessions noticed the same expired lock together and both took it | Every change happens under one system lock (`flock`) |
| A session crashed while holding a slot | `run` leases are free again once both the tool and its command are gone; others expire |
| A live editor looked abandoned | A slot with a living registered process is never taken over |
| One waited for the emulator while holding the editor, another did the reverse | `lock_order` |

## Limits

- macOS and Linux, on a local disk. `flock` on network folders may not work. Windows: use WSL.
- **Sandboxes:** Codex keeps `.git` read-only in its workspace sandbox, and the default lock
  folder is inside `.git`. Set `"lock_dir": ".director/locks"` (and ignore it in git). Worktrees
  then no longer share locks; for that, use an absolute folder that every session may write to.
- Waiting sessions are not served in order.
- A clock moved forwards makes beats look old. Processes registered with `run` or `--pid` still
  protect their slots.
- An unreadable lock file counts as held. A person clears it with `put --force`.
