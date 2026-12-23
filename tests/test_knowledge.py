"""Exercise opt-in, removal and privacy checks in disposable local repositories."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class KnowledgeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"],
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        self.source = self.home / "personal knowledge"
        for part in ("scripts", "skills"):
            shutil.copytree(ROOT / part, self.source / part)
        (self.source / "AGENTS.md").write_text("personal rules")
        self.project = self.home / "game"
        self.other = self.home / "unlisted"
        self.registry = self.source / "projects.local.json"
        self.registry.write_text(json.dumps({"game": "~/game"}))
        for folder in (self.project, self.other):
            folder.mkdir()
            self.execute(folder, "git", "init", "-q")
            (folder / "AGENTS.md").write_text("project rules, optional agent/AGENTS.md")
        self.global_file = self.home / ".codex" / "AGENTS.md"
        self.global_file.parent.mkdir()
        self.global_file.write_text("Unrelated global instructions")
        self.global_skills = self.home / ".agents" / "skills"
        self.global_skills.mkdir(parents=True)
        self.skill = Path(".agents/skills/privacy-check/scripts/check.py")
        self.checker = self.source / "skills/privacy-check/scripts/check.py"

    def tearDown(self):
        self.assertEqual(self.global_file.read_text(), "Unrelated global instructions")
        self.assertEqual(list(self.global_skills.iterdir()), [])
        self.assertFalse((self.other / "agent").exists())
        self.assertFalse((self.other / ".agents").exists())

    def execute(self, cwd, *args, code=0):
        result = subprocess.run(args, cwd=cwd, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout + result.stderr

    def sync(self, *args, name="game", code=0):
        return self.execute(self.source, sys.executable, "-B", "scripts/sync.py",
                            "--project", name, *args, code=code)

    def test_scope(self):
        self.execute(self.source, sys.executable, "-B", "scripts/sync.py", "--apply", code=2)
        self.sync("--apply", name="unlisted", code=2)
        self.sync("--check", code=1)
        self.assertFalse((self.project / "agent").exists())
        self.assertFalse((self.project / ".agents").exists())
        self.registry.write_text(json.dumps({"game": str(self.other)}))
        self.sync("--apply", code=2)
        self.registry.unlink()
        self.sync("--apply", code=2)
        self.execute(self.other, sys.executable, "-B", self.checker, code=2)

    def test_links_and_removal(self):
        exclude = self.project / ".git/info/exclude"
        exclude.write_text("# local preference without final newline")
        before = exclude.read_bytes()
        existing = self.project / ".agents/skills/game-dev/SKILL.md"
        existing.parent.mkdir(parents=True)
        existing.write_text("game specific")
        def state():
            return self.execute(self.project, "git", "status", "--short", "--untracked-files=all")
        initial = state()
        self.sync("--apply")
        self.sync("--check")
        self.sync("--apply")
        self.assertEqual(state(), initial)
        self.assertEqual(existing.read_text(), "game specific")
        self.assertEqual((self.project / "AGENTS.md").read_text(), "project rules, optional agent/AGENTS.md")
        self.assertEqual((self.project / "agent/AGENTS.md").read_text(), "personal rules")
        for skill in ("git-workflow", "code-review", "privacy-check"):
            link = self.project / ".agents/skills" / skill
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), self.source / "skills" / skill)
        (self.source / "AGENTS.md").write_text("update")
        self.assertEqual((self.project / "agent/AGENTS.md").read_text(), "update")
        (self.project / "agent/skills/privacy-check").unlink()
        self.sync("--check", code=1)
        self.sync("--apply")
        self.assertTrue((self.project / self.skill).is_file())
        extra = self.project / "agent/personal-notes.md"
        extra.write_text("do not expose")
        self.sync("--remove", code=2)
        self.assertTrue(extra.exists())
        self.assertEqual(state(), initial)
        extra.unlink()
        self.sync("--remove")
        self.sync("--remove")
        self.assertEqual(before, exclude.read_bytes())
        self.assertFalse((self.project / "agent").exists())
        self.assertFalse((self.project / ".agents/skills/privacy-check").is_symlink())
        self.assertTrue(existing.is_file())
        self.assertEqual(initial, state())
        self.execute(self.project, sys.executable, "-B", self.checker, code=2)

    def test_conflicts(self):
        custom = self.project / "agent"
        custom.mkdir()
        self.sync("--apply", code=2)
        custom.rmdir()
        custom.symlink_to(self.other, target_is_directory=True)
        self.sync("--apply", code=2)
        custom.unlink()
        other = self.project / ".agents/skills/code-review"
        other.mkdir(parents=True)
        self.sync("--apply", code=2)
        self.assertFalse(custom.exists())
        self.assertTrue(other.is_dir())
        other.rmdir()
        (self.project / "AGENTS.override.md").write_text("Already overridden")
        self.sync("--apply", code=2)
        self.assertFalse(custom.exists())

    def test_privacy_scope(self):
        self.sync("--apply")
        check = (sys.executable, "-B", self.skill)
        def execute(*args, code=0):
            return self.execute(self.project, *args, code=code)
        execute("git", "config", "user.name", "Example")
        execute("git", "config", "user.email", "example" + "@" + "users.noreply.github.com")
        sample = self.project / "plain text"
        sample.write_text("safe")
        execute("git", "add", "--", sample.name)
        example = "wx" + "abcdef01" * 2
        sample.write_text(example)
        execute(*check, "--staged")
        before = (self.project / ".git/index").read_bytes()
        reported = execute(*check, code=1)
        self.assertIn("云环境标识", reported)
        self.assertNotIn(example, reported)
        self.assertEqual(before, (self.project / ".git/index").read_bytes())
        execute("git", "add", "--", sample.name)
        sample.write_text("safe")
        reported = execute(*check, "--staged", code=1)
        self.assertIn("云环境标识", reported)
        self.assertNotIn(example, reported)
        self.execute(self.other, sys.executable, "-B", self.checker, code=2)
        self.registry.write_text("{}")
        execute(*check, code=2)


if __name__ == "__main__":
    unittest.main()
