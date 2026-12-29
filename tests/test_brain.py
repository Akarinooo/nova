"""Unit tests for Nova's brain skill lifecycle, env isolation, memory, and server locking."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BRAIN_DIR = Path(__file__).resolve().parent.parent / "brain"
if str(BRAIN_DIR) not in sys.path:
    sys.path.insert(0, str(BRAIN_DIR))

try:
    import anthropic  # noqa: F401
except ImportError:
    sys.modules["anthropic"] = mock.MagicMock()

import jarvis as jarvis_mod  # noqa: E402


class TestJarvisBrain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.skills_patch = mock.patch.object(jarvis_mod, "SKILLS_DIR", self.tmp_path / "skills")
        self.memory_patch = mock.patch.object(jarvis_mod, "MEMORY_FILE", self.tmp_path / "memory" / "facts.json")
        self.anthropic_patch = mock.patch.object(jarvis_mod.anthropic, "Anthropic")
        self.skills_patch.start()
        self.memory_patch.start()
        self.anthropic_patch.start()
        self.j = jarvis_mod.Jarvis()

    def tearDown(self):
        self.skills_patch.stop()
        self.memory_patch.stop()
        self.anthropic_patch.stop()
        self.tmp.cleanup()

    def test_create_skill_rejects_invalid_names(self):
        for bad in ("../escape", "BadName", "a", "has space", "foo-bar"):
            res = self.j._create_skill(bad, "desc", {}, "def run(): return 'ok'")
            self.assertIn("Invalid name", res)

    def test_create_skill_rejects_syntax_error(self):
        res = self.j._create_skill("broken_skill", "desc", {}, "def run(:\n  pass")
        self.assertIn("Syntax error", res)

    def test_skill_requires_approval_before_running(self):
        res = self.j._create_skill("echo_msg", "Echoes text", {}, "def run(msg=''): return f'hi {msg}'")
        self.assertIn("needs user approval", res)
        self.assertEqual(self.j.pending_approval, "echo_msg")

        blocked = self.j._run_skill("echo_msg", {"msg": "nova"})
        self.assertIn("awaiting user approval", blocked)

        self.j._approve_pending()
        self.assertIsNone(self.j.pending_approval)

        out = self.j._run_skill("echo_msg", {"msg": "nova"})
        self.assertEqual(out.strip(), "hi nova")

    def test_skill_subprocess_strips_internal_secrets(self):
        code = (
            "import os\n"
            "def run():\n"
            "    return f\"{os.environ.get('ANTHROPIC_API_KEY', 'MISSING')}|"
            "{os.environ.get('NOVA_PC_TOKEN', 'MISSING')}|"
            "{os.environ.get('NOVA_TEST_PUBLIC_VAR', 'MISSING')}\"\n"
        )
        self.j._create_skill("env_check", "Checks env", {}, code)
        self.j._approve_pending()

        with mock.patch.dict(
            os.environ,
            {
                "ANTHROPIC_API_KEY": "sk-secret",
                "NOVA_PC_TOKEN": "pc-secret",
                "NOVA_TEST_PUBLIC_VAR": "visible",
            },
        ):
            out = self.j._run_skill("env_check", {})
        self.assertEqual(out.strip(), "MISSING|MISSING|visible")

    def test_skill_cannot_open_secret_files(self):
        runner = self.tmp_path / "skill_runner.py"
        shutil.copy(jarvis_mod.RUNNER, runner)
        (self.tmp_path / ".env").write_text("KEY=dummy")
        (self.tmp_path / "notes.txt").write_text("public")
        code = (
            "from pathlib import Path\n"
            "def run(path):\n"
            "    try:\n"
            "        return Path(path).read_text()\n"
            "    except PermissionError:\n"
            "        return 'BLOCKED'\n"
        )
        self.j._create_skill("read_file", "Reads a file", {}, code)
        self.j._approve_pending()
        with mock.patch.object(jarvis_mod, "RUNNER", runner):
            for name, expected in ((".env", "BLOCKED"), ("skills/../.env", "BLOCKED"), ("notes.txt", "public")):
                out = self.j._run_skill("read_file", {"path": str(self.tmp_path / name)})
                self.assertEqual(out.strip(), expected)

    def test_memory_remember_and_forget(self):
        self.assertEqual(self.j._remember("city", "Singapore"), "Remembered.")
        facts = jarvis_mod._load_json(jarvis_mod.MEMORY_FILE, {})
        self.assertEqual(facts, {"city": "Singapore"})

        self.assertEqual(self.j._forget("city"), "Forgotten.")
        facts = jarvis_mod._load_json(jarvis_mod.MEMORY_FILE, {})
        self.assertEqual(facts, {})


if __name__ == "__main__":
    unittest.main()
