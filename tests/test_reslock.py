import json
import os
import signal
import subprocess
import sys
import time
import unittest

from helpers import Project, clean_env


@unittest.skipIf(sys.platform == "win32", "flock only")
class ReslockTest(Project):
    def setUp(self):
        super().setUp()
        self.configure(
            resources={"editor": {"slots": ["e1", "e2"], "stale_minutes": 10}, "device": {"slots": ["d1"]}},
            lock_order=["editor", "device"],
        )

    def lock(self, *args, **kw):
        return self.tool("reslock.py", *args, **kw)

    def slot_file(self, slot="editor/e1"):
        return self.root / ".director/locks" / f"{slot}.json"

    def age(self, slot, minutes, **changes):
        path = self.slot_file(slot)
        record = json.loads(path.read_text())
        record["beat"] -= minutes * 60
        record.update(changes)
        path.write_text(json.dumps(record))

    def states(self):
        return {r["slot"]: r["state"] for r in json.loads(self.lock("status", "--json").stdout)}

    def test_borrow_and_return(self):
        self.assertEqual(self.lock("get", "editor", "--owner", "a").stdout, "editor/e1\n")
        self.assertEqual(self.lock("get", "editor", "--owner", "b").stdout, "editor/e2\n")
        self.lock("get", "editor", "--owner", "c", code=2)
        self.lock("put", "editor/e1", "--owner", "a")
        self.assertEqual(self.states(), {"editor/e1": "free", "editor/e2": "held", "device/d1": "free"})

    def test_only_the_holder_may_return_or_beat(self):
        self.lock("get", "editor", "--owner", "a")
        for action in ("put", "beat", "check"):
            self.assertIn("held by a", self.lock(action, "editor/e1", "--owner", "b", code=4).stderr)
        self.lock("put", "editor/e1", code=1)
        self.lock("beat", "editor/e1", "--owner", "a")
        self.lock("put", "editor/e1", "--force")
        self.lock("beat", "editor/e1", "--owner", "a", code=4)

    def test_same_owner_twice_is_refused(self):
        self.lock("get", "editor", "--owner", "a")
        self.assertIn("already holds", self.lock("get", "editor", "--owner", "a", code=4).stderr)

    def test_lock_order(self):
        self.lock("get", "device", "--owner", "a")
        self.assertIn("lock_order", self.lock("get", "editor", "--owner", "a", code=4).stderr)
        self.lock("put", "device/d1", "--owner", "a")
        self.lock("get", "editor", "--owner", "a")
        self.lock("get", "device", "--owner", "a")

    def test_quiet_slot_is_taken_over_and_the_old_owner_finds_out(self):
        self.lock("get", "device", "--owner", "a")
        self.age("device/d1", 59)
        self.lock("get", "device", "--owner", "b", code=2)
        self.age("device/d1", 2)
        self.assertIn("took over device/d1: a", self.lock("get", "device", "--owner", "b").stderr)
        self.assertIn("Stop using it", self.lock("beat", "device/d1", "--owner", "a", code=4).stderr)
        self.lock("put", "device/d1", "--owner", "a", code=4)

    def test_beat_resets_the_limit(self):
        self.lock("get", "device", "--owner", "a")
        self.age("device/d1", 61)
        self.lock("beat", "device/d1", "--owner", "a")
        self.lock("get", "device", "--owner", "b", code=2)

    def test_live_process_is_never_taken_over(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.lock("get", "device", "--owner", "a", "--pid", process.pid)
        self.age("device/d1", 600)
        self.assertEqual(self.states()["device/d1"], "quiet")
        self.lock("get", "device", "--owner", "b", code=2)
        process.kill()
        process.wait()
        self.lock("get", "device", "--owner", "b")

    def test_reused_pid_does_not_protect(self):
        self.lock("get", "device", "--owner", "a", "--pid", os.getpid())
        record = json.loads(self.slot_file("device/d1").read_text())
        self.assertTrue(record["processes"][0]["started"], "this system reports no process start time")
        self.age("device/d1", 600, processes=[{"pid": os.getpid(), "started": "another time"}])
        self.lock("get", "device", "--owner", "b")

    def test_another_hosts_pid_is_ignored(self):
        self.lock("get", "device", "--owner", "a")
        self.age("device/d1", 600, host="elsewhere", processes=[{"pid": os.getpid(), "started": None}])
        self.lock("get", "device", "--owner", "b")

    def test_damaged_file_is_not_treated_as_free(self):
        self.lock("get", "device", "--owner", "a")
        self.slot_file("device/d1").write_text("{")
        self.lock("get", "device", "--owner", "b", code=2)
        self.assertIn("unreadable", self.lock("status").stdout)
        self.lock("put", "device/d1", "--force")
        self.lock("get", "device", "--owner", "b")

    def test_guard_cleanup_and_environment(self):
        write = "import os,sys; open('log','a').write(os.environ['DIRECTOR_SLOT']+' '+os.environ['DIRECTOR_PREVIOUS_OWNER']+'\\n'); sys.exit(os.path.exists('fail'))"
        self.configure(resources={
            "device": {"slots": ["d1"], "cleanup": [sys.executable, "-c", write]},
            "full": {"slots": ["f1"], "guard": [sys.executable, "-c", "print('no memory'); raise SystemExit(1)"]},
            "big": {"slots": ["b1"], "min_free_disk_gb": 1e9},
        })
        out = self.lock("get", "full", "--owner", "a", code=3)
        self.assertEqual((out.stdout, "no memory" in out.stderr), ("", True))
        self.lock("get", "big", "--owner", "a", code=3)
        self.lock("get", "device", "--owner", "a")
        self.assertFalse((self.root / "log").exists(), "a free slot needs no cleanup")
        self.age("device/d1", 61)
        self.write("fail", "")
        self.lock("get", "device", "--owner", "b", code=3)
        self.assertEqual(self.states()["device/d1"], "dirty")
        (self.root / "fail").unlink()
        self.assertEqual(self.lock("get", "device", "--owner", "b").stdout, "device/d1\n")
        self.assertEqual((self.root / "log").read_text(), "d1 a\nd1 a\n")

    def test_run_passes_slot_and_exit_code_and_returns(self):
        code = "import os,sys; print(os.environ['DIRECTOR_SLOT'], sys.argv[1]); sys.exit(7)"
        out = self.lock("run", "editor", "--owner", "a", "--", sys.executable, "-c", code, "--port={slot}", code=7)
        self.assertEqual(out.stdout, "e1 --port=e1\n")
        self.assertEqual(self.states()["editor/e1"], "free")
        self.lock("run", "editor", "--owner", "a", "--", "no-such-program-here", code=127)
        self.assertEqual(self.states()["editor/e1"], "free")

    def start_run(self, owner="a"):
        process = subprocess.Popen(
            self.command("reslock.py", "run", "device", "--owner", owner, "--", sys.executable, "-c",
                         "import os,time; open('child','w').write(str(os.getpid())); time.sleep(60)"),
            cwd=self.root, env=clean_env(), stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.until(lambda: self.slot_file("device/d1").exists() and (self.root / "child").exists()
                   and len(json.loads(self.slot_file("device/d1").read_text())["processes"]) == 2)
        return process, int((self.root / "child").read_text())

    def until(self, ready, seconds=20):
        end = time.time() + seconds
        while not ready():
            self.assertLess(time.time(), end, "timed out")
            time.sleep(0.05)

    def test_run_stopped_by_a_signal_returns_the_slot(self):
        process, _ = self.start_run()
        process.send_signal(signal.SIGTERM)
        self.assertEqual(process.wait(20), 128 + signal.SIGTERM)
        self.assertEqual(self.states()["device/d1"], "free")

    def test_killed_run_keeps_the_slot_until_its_command_ends(self):
        process, child = self.start_run()
        process.kill()
        process.wait()
        self.lock("get", "device", "--owner", "b", code=2)
        os.kill(child, signal.SIGKILL)
        self.until(lambda: self.states()["device/d1"] == "stale")
        self.lock("get", "device", "--owner", "b")

    def test_wait_gets_the_slot_when_it_comes_back(self):
        self.lock("get", "device", "--owner", "a")
        waiting = subprocess.Popen(self.command("reslock.py", "get", "device", "--owner", "b", "--wait", "30"),
                                   cwd=self.root, env=clean_env(), stdout=subprocess.PIPE, text=True)
        time.sleep(0.5)
        self.assertIsNone(waiting.poll())
        self.lock("put", "device/d1", "--owner", "a")
        self.assertEqual(waiting.communicate(timeout=30)[0], "device/d1\n")

    def test_expired_slot_has_one_winner(self):
        """Many sessions notice the same expired slot at once."""
        for round_ in range(5):
            self.lock("get", "device", "--owner", "old", code=None)
            self.age("device/d1", 600)
            racers = [subprocess.Popen(self.command("reslock.py", "get", "device", "--owner", f"r{i}"),
                                       cwd=self.root, env=clean_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                      for i in range(12)]
            codes = [r.wait(60) for r in racers]
            self.assertEqual(sorted(codes), [0] + [2] * 11, f"round {round_}")
            self.lock("put", "device/d1", "--force")

    def test_never_two_holders(self):
        """Workers borrow and return in a loop; each slot's marker file must never already exist."""
        worker = ("import os,subprocess,sys,time\n"
                  "tool,me=sys.argv[1],sys.argv[2]\n"
                  "def lock(*a): return subprocess.run([sys.executable,tool,*a],capture_output=True,text=True)\n"
                  "for _ in range(6):\n"
                  "    got=lock('get','editor','--owner',me,'--wait','60')\n"
                  "    if got.returncode: sys.exit('get: '+got.stderr)\n"
                  "    slot=got.stdout.strip(); mark='mark-'+slot.replace('/','-')\n"
                  "    os.close(os.open(mark,os.O_CREAT|os.O_EXCL)); time.sleep(0.02); os.unlink(mark)\n"
                  "    back=lock('put',slot,'--owner',me)\n"
                  "    if back.returncode: sys.exit('put: '+back.stderr)\n")
        workers = [subprocess.Popen([sys.executable, "-c", worker, self.command("reslock.py")[1], f"w{i}"],
                                    cwd=self.root, env=clean_env(), stderr=subprocess.PIPE, text=True) for i in range(8)]
        for process in workers:
            _, error = process.communicate(timeout=110)
            self.assertEqual(process.returncode, 0, error)
        self.assertEqual(self.states()["editor/e1"], "free")

    def test_worktrees_share_locks(self):
        self.repo()
        self.write("a.txt", "a")
        self.git("add", "a.txt", ".director/config.json")
        self.git("commit", "-qm", "first")
        other = self.root.parent / "other"
        self.git("worktree", "add", "-q", str(other))
        self.lock("get", "device", "--owner", "a")
        self.lock("get", "device", "--owner", "b", code=2, cwd=other)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_machine_scope_and_lock_dir(self):
        self.configure(resources={"port": {"slots": ["4001"], "scope": "machine"}})
        env = clean_env(XDG_STATE_HOME=str(self.root / "state"))
        self.lock("get", "port", "--owner", "a", env=env)
        self.assertTrue((self.root / "state/multi-session-director/locks/port/4001.json").exists())
        self.configure(resources={"port": {"slots": ["4001"], "scope": "machine"}}, lock_dir="elsewhere")
        self.lock("get", "port", "--owner", "a", env=env)
        self.assertTrue((self.root / "elsewhere/port/4001.json").exists())

    def test_clear_errors(self):
        self.assertIn("known: editor, device", self.lock("get", "printer", "--owner", "a", code=1).stderr)
        self.assertIn("RESOURCE/NAME", self.lock("put", "editor/e9", "--owner", "a", code=1).stderr)
        self.lock("run", "editor", "--owner", "a", code=1)
        self.lock("get", "editor", code=1)
        self.lock("nonsense", code=1)
        self.configure(resources={"x": {"slots": ["../up"]}})
        self.assertIn("slot names", self.lock("status", code=1).stderr)
        if os.geteuid():
            self.configure(resources={"x": {"slots": ["a"]}}, lock_dir="blocked/locks")
            (self.root / "blocked").mkdir(mode=0o500)
            self.assertIn("DIRECTOR_LOCK_DIR", self.lock("get", "x", "--owner", "a", code=1).stderr)


if __name__ == "__main__":
    unittest.main()
