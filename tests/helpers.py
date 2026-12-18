import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
SKILL = PLUGIN / "skills/multi-session-director"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "DIRECTOR_"))}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", LC_ALL="C")
    env.update(extra)
    return env


class Project(unittest.TestCase):
    """A throwaway project folder with an optional config."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "project"
        self.root.mkdir()

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def configure(self, **config):
        self.write(".director/config.json", json.dumps(config))

    def command(self, script, *args):
        return [sys.executable, str(SCRIPTS / script), *map(str, args)]

    def tool(self, script, *args, code=0, env=None, cwd=None, stdin=None):
        out = subprocess.run(self.command(script, *args), cwd=cwd or self.root, env=env or clean_env(),
                             capture_output=True, text=True, input=stdin, timeout=120)
        if code is not None:
            self.assertEqual(out.returncode, code, f"{script} {args}\n{out.stdout}\n{out.stderr}")
        return out

    def git(self, *args, cwd=None, env=None, check=True):
        out = subprocess.run(["git", *args], cwd=cwd or self.root, env=env or clean_env(), capture_output=True, text=True)
        if check:
            self.assertEqual(out.returncode, 0, f"git {args}\n{out.stdout}\n{out.stderr}")
        return out.stdout.strip()

    def repo(self):
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
