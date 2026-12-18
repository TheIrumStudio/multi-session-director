#!/usr/bin/env python3
"""Borrow and return shared resources (an editor, an emulator, a port) between sessions.

  reslock.py status [--json]
  reslock.py run   RESOURCE --owner NAME [--wait SECONDS] -- COMMAND [ARGS...]
  reslock.py get   RESOURCE --owner NAME [--wait SECONDS] [--pid PID] [--json]
  reslock.py beat  SLOT --owner NAME     still using it; fails if you lost it
  reslock.py check SLOT --owner NAME     still mine? (changes nothing)
  reslock.py put   SLOT --owner NAME     give it back
  reslock.py put   SLOT --force          a person clears someone else's slot

Prefer `run`: it borrows, keeps the slot alive, and returns it even if the command
fails. In COMMAND, {slot} becomes the slot name; DIRECTOR_SLOT holds it too.
SLOT is RESOURCE/NAME exactly as `get` printed it. NAME must be unique per session.

Exit codes: 0 ok · 1 bad usage or config · 2 nothing free (do other work, or --wait)
· 3 a guard or cleanup command, or the free-disk limit, refused
· 4 you do not hold this slot, already hold one, or asked in the wrong order.
`run` returns the command's own exit code once it has started.

Works on macOS and Linux with a local disk (it uses flock).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import director_config as dc  # noqa: E402

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

DEFAULT_STALE_MINUTES = 60  # a default to tune: longer than your longest silent step


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def warn(message):
    print(message, file=sys.stderr)


# --- processes -------------------------------------------------------------

def start_time(pid):
    """A process's start time, so a reused pid is not mistaken for the old process."""
    with contextlib.suppress(OSError, IndexError):
        # The command name (field 2) may hold spaces and brackets; start time is field 22.
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        env = dict(os.environ, LC_ALL="C", TZ="UTC")
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=5, env=env)
        return out.stdout.strip() or None
    return None


def alive(process):
    pid, started = process["pid"], process.get("started")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    now = start_time(pid)
    # When either start time is unknown, assume it is the same process: keeping a lock
    # too long costs a wait, taking one from a live editor costs its work.
    return not (started and now and started != now)


def describe(pid):
    return {"pid": pid, "started": start_time(pid)}


# --- storage ---------------------------------------------------------------

class Store:
    """One folder of slot files. Every change happens while holding one flock."""

    def __init__(self, folder):
        self.folder = Path(folder)

    @contextlib.contextmanager
    def mutex(self):
        if fcntl is None:
            raise Refused(1, "reslock needs flock, which this system's Python does not have (Windows is not supported; use WSL)")
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            handle = open(self.folder / ".mutex", "a")
        except OSError as exc:
            raise Refused(1, f"cannot write locks in {self.folder}: {exc.strerror}. "
                             "If a sandbox blocks it, set 'lock_dir' in .director/config.json or DIRECTOR_LOCK_DIR "
                             "to a folder every session may write to") from exc
        with handle:
            fcntl.flock(handle, fcntl.LOCK_EX)  # the system releases it if we crash
            yield

    def path(self, resource, slot):
        return self.folder / resource / f"{slot}.json"

    def read(self, resource, slot):
        try:
            return json.loads(self.path(resource, slot).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except ValueError:
            # Writes are atomic, so this is hand-made damage. Never guess that it is free.
            return {"owner": "?", "lease": None, "since": 0, "beat": time.time(), "damaged": True}

    def write(self, resource, slot, record):
        path = self.path(resource, slot)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(record, out)
        os.replace(name, path)

    def clear(self, resource, slot):
        self.path(resource, slot).unlink(missing_ok=True)


def lock_folder(config, root, scope):
    chosen = os.environ.get("DIRECTOR_LOCK_DIR") or config["lock_dir"]
    if chosen:
        folder = Path(os.path.expanduser(chosen))
        return folder if folder.is_absolute() else Path(root) / folder
    if scope == "machine":
        state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
        return Path(state) / "multi-session-director/locks"
    # The common git dir is shared by every worktree of a repository, so sessions in
    # different worktrees see the same locks.
    with contextlib.suppress(OSError):
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-common-dir"], capture_output=True, text=True)
        if out.returncode == 0:
            return (Path(root) / out.stdout.strip()).resolve() / "director-locks"
    return Path(root) / ".director/locks"


# --- the lock itself -------------------------------------------------------

class Locks:
    def __init__(self, config, root):
        self.config, self.root = config, Path(root)
        self.host = socket.gethostname()

    def resource(self, name):
        try:
            return self.config["resources"][name]
        except KeyError:
            known = ", ".join(self.config["resources"]) or "none; add some under 'resources' in .director/config.json"
            raise Refused(1, f"unknown resource '{name}' (known: {known})") from None

    def store(self, name):
        return Store(lock_folder(self.config, self.root, self.resource(name).get("scope", "repo")))

    def split(self, slot):
        resource, _, name = slot.partition("/")
        if name not in self.resource(resource)["slots"]:
            raise Refused(1, f"unknown slot '{slot}'; use RESOURCE/NAME as printed by get")
        return resource, name

    def state(self, resource, record):
        """free, dirty, held, quiet (no beat, but still protected) or stale (may be taken)."""
        if record is None:
            return "free"
        if record.get("dirty"):
            return "dirty"
        limit = self.resource(resource).get("stale_minutes", DEFAULT_STALE_MINUTES) * 60
        late = time.time() - record["beat"] >= limit
        processes = record.get("processes") or []
        if record.get("host") == self.host and processes:
            if any(alive(p) for p in processes):
                return "quiet" if late else "held"
            if record.get("managed"):  # `run` died without cleaning up
                return "stale"
        return "stale" if late else "held"

    def rows(self):
        for name, res in self.config["resources"].items():
            store = self.store(name)
            for slot in res["slots"]:
                record = store.read(name, slot)
                yield name, slot, record, self.state(name, record)

    def refuse_wrong_order(self, resource, owner):
        order = self.config["lock_order"]
        for name, slot, record, state in self.rows():
            if not record or record.get("owner") != owner or state in ("free", "dirty"):
                continue
            if name == resource:
                raise Refused(4, f"{owner} already holds {name}/{slot}. Keep using it, or put it back first. "
                                 "If that was another session, the two need different names")
            if resource in order and name in order and order.index(name) > order.index(resource):
                raise Refused(4, f"put {name}/{slot} back first: 'lock_order' takes {resource} before {name}. "
                                 "Two sessions waiting for each other's slot would never finish")

    def refuse_by_guard(self, resource):
        res = self.resource(resource)
        need = res.get("min_free_disk_gb")
        if need:
            free = shutil.disk_usage(self.root).free / 1e9
            if free < need:
                raise Refused(3, f"only {free:.1f} GB of disk free; {resource} needs {need}")
        if res.get("guard") and self.command(res["guard"], resource, "", "") != 0:
            raise Refused(3, f"the guard command for {resource} refused")

    def command(self, argv, resource, slot, previous):
        env = dict(os.environ, DIRECTOR_RESOURCE=resource, DIRECTOR_SLOT=slot, DIRECTOR_PREVIOUS_OWNER=previous)
        try:
            # Its output goes to stderr so that `get` prints only the slot on stdout.
            return subprocess.run(argv, cwd=self.root, env=env, stdout=sys.stderr.fileno()).returncode
        except OSError as exc:
            warn(f"cannot run {argv[0]}: {exc.strerror}")
            return 127

    def get(self, resource, owner, wait=0, pid=None, managed=False):
        res, store = self.resource(resource), self.store(resource)
        self.refuse_wrong_order(resource, owner)
        self.refuse_by_guard(resource)
        deadline = time.monotonic() + wait
        while True:
            taken = self.try_get(resource, res, store, owner, pid, managed)
            if taken:
                break
            left = deadline - time.monotonic()
            if left <= 0:
                raise Refused(2, f"every {resource} slot is in use (see status)")
            time.sleep(min(left, random.uniform(0.5, 1.5)))
        slot, record, previous = taken
        if previous and res.get("cleanup"):
            if self.command(res["cleanup"], resource, slot, previous) != 0:
                with store.mutex():
                    now = store.read(resource, slot)
                    if now and now.get("lease") == record["lease"]:
                        store.write(resource, slot, {"dirty": True, "owner": previous})
                raise Refused(3, f"cleanup of {resource}/{slot} after {previous} failed; the slot stays out of use until it succeeds")
        return slot, record

    def try_get(self, resource, res, store, owner, pid, managed):
        with store.mutex():
            records = {slot: store.read(resource, slot) for slot in res["slots"]}
            for record in records.values():  # the same name twice at once
                if record and record.get("owner") == owner and self.state(resource, record) in ("held", "quiet"):
                    raise Refused(4, f"{owner} already holds a {resource} slot")
            # Untouched free slots first, so an expired one keeps its evidence longest.
            for wanted in ("free", "dirty", "stale"):
                for slot, record in records.items():
                    if self.state(resource, record) != wanted:
                        continue
                    previous = None if wanted == "free" else record["owner"]
                    if wanted == "stale":
                        warn(f"took over {resource}/{slot}: {previous} has not been heard from for "
                             f"{(time.time() - record['beat']) / 60:.0f} min")
                    now = time.time()
                    fresh = {"owner": owner, "lease": uuid.uuid4().hex, "since": now, "beat": now,
                             "host": self.host, "managed": managed,
                             "processes": [describe(pid)] if pid else []}
                    store.write(resource, slot, fresh)
                    return slot, fresh, previous
        return None

    def mine(self, store, resource, slot, owner, lease=None):
        record = store.read(resource, slot)
        if not record or record.get("dirty"):
            raise Refused(4, f"{resource}/{slot} is free; {owner} does not hold it (lost to the time limit, or already returned)")
        if record["owner"] != owner or (lease and record["lease"] != lease):
            raise Refused(4, f"{resource}/{slot} is held by {record['owner']}, not {owner}. Stop using it")
        return record

    def beat(self, slot, owner, lease=None, add_pid=None):
        resource, name = self.split(slot)
        store = self.store(resource)
        with store.mutex():
            record = self.mine(store, resource, name, owner, lease)
            record["beat"] = time.time()
            if add_pid:
                record["processes"].append(describe(add_pid))
            store.write(resource, name, record)

    def check(self, slot, owner):
        resource, name = self.split(slot)
        self.mine(self.store(resource), resource, name, owner)

    def put(self, slot, owner=None, lease=None, force=False):
        resource, name = self.split(slot)
        store = self.store(resource)
        with store.mutex():
            if force:
                record = store.read(resource, name)
                if record:
                    warn(f"forced: {slot} was held by {record.get('owner')}")
            else:
                self.mine(store, resource, name, owner, lease)
            store.clear(resource, name)


def run(locks, resource, owner, wait, command):
    """Hold a slot for exactly as long as a command runs."""
    stopped = []

    def stop(number, _frame):
        stopped.append(number)
        if child and child.poll() is None:
            child.send_signal(number)
        elif not child:
            raise KeyboardInterrupt  # still waiting for a slot

    child = None
    old = {s: signal.signal(s, stop) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        try:
            name, record = locks.get(resource, owner, wait=wait, pid=os.getpid(), managed=True)
        except KeyboardInterrupt:
            return 130
        slot, lease = f"{resource}/{name}", record["lease"]
        done, lost = threading.Event(), []
        try:
            warn(f"borrowed {slot}")
            env = dict(os.environ, DIRECTOR_RESOURCE=resource, DIRECTOR_SLOT=name)
            try:
                child = subprocess.Popen([part.replace("{slot}", name) for part in command], env=env)
            except OSError as exc:
                warn(f"cannot run {command[0]}: {exc.strerror}")
                return 127
            if stopped:
                child.send_signal(stopped[-1])
            locks.beat(slot, owner, lease, add_pid=child.pid)
            limit = locks.resource(resource).get("stale_minutes", DEFAULT_STALE_MINUTES) * 60

            def keep():
                while not done.wait(min(60, limit / 4)):
                    try:
                        locks.beat(slot, owner, lease)
                    except Refused as exc:  # e.g. someone forced it while this machine slept
                        lost.append(str(exc))
                        child.terminate()
                        return
                    except OSError as exc:
                        warn(f"could not refresh {slot}: {exc}")

            threading.Thread(target=keep, daemon=True).start()
            code = child.wait()
            if lost:
                warn(f"stopped the command: {lost[0]}")
                return 4
            return code if code >= 0 else 128 - code
        finally:
            done.set()
            with contextlib.suppress(Refused):  # already lost: not ours to clear
                locks.put(slot, owner, lease)
                warn(f"returned {slot}")
    finally:
        for number, handler in old.items():
            signal.signal(number, handler)


def show(locks, as_json):
    rows = []
    for resource, slot, record, state in locks.rows():
        row = {"slot": f"{resource}/{slot}", "state": state}
        if record:
            row["owner"] = record.get("owner")
            if "beat" in record:
                row["held_minutes"] = round((time.time() - record["since"]) / 60, 1) if record["since"] else None
                row["beat_minutes_ago"] = round((time.time() - record["beat"]) / 60, 1)
            if record.get("damaged"):
                row["damaged"] = True
        rows.append(row)
    if as_json:
        print(json.dumps(rows, ensure_ascii=False))
        return
    notes = {"quiet": "no beat, but its process is alive", "stale": "the next get may take it", "dirty": "needs cleanup; the next get retries it"}
    for row in rows:
        line = f"{row['slot']:<28} {row['state']:<6}"
        if row.get("owner"):
            line += f" {row['owner']}"
        if "beat_minutes_ago" in row:
            line += f" (beat {row['beat_minutes_ago']} min ago)"
        if row["state"] in notes:
            line += f" - {notes[row['state']]}"
        if row.get("damaged"):
            line += " - unreadable lock file; ask a person, then put --force"
        print(line)
    if not rows:
        print("no resources configured; add some under 'resources' in .director/config.json")


class Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse exits with 2, which means "nothing free" here
        self.print_usage(sys.stderr)
        self.exit(1, f"error: {message}\n")


def build_parser():
    parser = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", help="config file (default: search upwards for .director/config.json)")
    sub = parser.add_subparsers(dest="action", required=True)
    status = sub.add_parser("status", help="who holds what")
    status.add_argument("--json", action="store_true")
    for action in ("get", "run"):
        cmd = sub.add_parser(action)
        cmd.add_argument("resource")
        cmd.add_argument("--owner", required=True, help="this session's unique name")
        cmd.add_argument("--wait", type=float, default=0, metavar="SECONDS", help="wait this long for a free slot (default: 0)")
        if action == "get":
            cmd.add_argument("--pid", type=int, help="long-lived process that uses the slot; while it lives the slot is never taken over")
            cmd.add_argument("--json", action="store_true")
        else:
            cmd.epilog = "Put the command after --, for example: run editor --owner me -- make build"
    for action in ("beat", "check", "put"):
        cmd = sub.add_parser(action)
        cmd.add_argument("slot", help="RESOURCE/NAME")
        cmd.add_argument("--owner", help="this session's unique name")
        if action == "put":
            cmd.add_argument("--force", action="store_true", help="clear it whoever holds it; a person's decision")
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command = []
    if "--" in argv:  # everything after it belongs to `run`'s command, options included
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    args = build_parser().parse_args(argv)
    try:
        config, root = dc.load(args.config)
        locks = Locks(config, root)
        if getattr(args, "owner", None) is None and args.action in ("beat", "check", "put") and not getattr(args, "force", False):
            raise Refused(1, "--owner is required")
        if args.action == "status":
            show(locks, args.json)
        elif args.action == "get":
            if args.pid is not None and not alive({"pid": args.pid}):
                raise Refused(1, f"no process {args.pid}")
            slot, _ = locks.get(args.resource, args.owner, args.wait, args.pid)
            full = f"{args.resource}/{slot}"
            print(json.dumps({"slot": full, "name": slot}) if args.json else full)
        elif args.action == "run":
            if not command:
                raise Refused(1, "give a command after --")
            return run(locks, args.resource, args.owner, args.wait, command)
        elif args.action == "beat":
            locks.beat(args.slot, args.owner)
        elif args.action == "check":
            locks.check(args.slot, args.owner)
            print(f"{args.slot} is yours")
        elif args.action == "put":
            locks.put(args.slot, args.owner, force=args.force)
            print(f"returned {args.slot}")
        return 0
    except dc.ConfigError as exc:
        warn(f"error: {exc}")
        return 1
    except Refused as exc:
        warn(f"error: {exc}")
        return exc.code
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
