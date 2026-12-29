"""Jarvis brain: Claude tool-use loop with persistent memory and self-written skills."""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import anthropic

try:
    import google_tools
except ImportError:  # Google libraries not installed; run without them
    google_tools = None
import pc_tools
import usage

ROOT = Path(__file__).parent
SKILLS_DIR = ROOT / "skills"
MEMORY_FILE = ROOT / "memory" / "facts.json"
RUNNER = ROOT / "skill_runner.py"
# Cheap model for everyday requests; the stronger model only when writing or fixing a skill.
MODEL = os.environ.get("JARVIS_MODEL", "claude-haiku-5-5")
SKILL_MODEL = os.environ.get("JARVIS_SKILL_MODEL", "claude-sonnet-5-5")
SKILL_TOOLS = {"create_skill"}
# After these start music, the app shouldn't keep listening: it would hear the song.
MUSIC_TOOLS = {"pc_spotify_play", "pc_spotify_search_play", "pc_media"}
YES = re.compile(r"^\s*(yes|yeah|yep|sure|do it|go ahead|approved?|confirm(ed)?)\b", re.I)

SYSTEM = """You are Nova, a voice assistant running on the user's spare Android phone.
Replies are spoken aloud: keep them short, natural, no markdown, no lists unless asked.

You can extend yourself. If no existing skill can do what the user asks, write one with
create_skill: a Python module defining `run(**kwargs) -> str`. Skills run in a subprocess
with a 30s timeout and may use the standard library plus packages listed in `deps`.
Read secrets from environment variables (os.environ), never hard-code them; if a key is
missing, tell the user which variable to add to .env. Prefer general, reusable skills
(e.g. "weather(city)" not "weather_in_paris").

A new or edited skill needs the user's approval before its first run. When run_skill
reports it is awaiting approval, briefly say what the skill does and ask "Shall I?".
Before any action that sends, deletes, buys, or is otherwise irreversible, ask first.
Use remember for durable facts and preferences about the user.

If Google tools (calendar_*, gmail_*, tasks_*) are available, use them for the user's
calendar, email and to-dos instead of writing skills. gmail_send is held until the user
says yes: read back the recipient and a one-line summary, then ask "Shall I send it?"."""

META_TOOLS = [
    {
        "name": "create_skill",
        "description": "Create or overwrite a reusable Python skill. Use when no existing skill fits the request.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "snake_case identifier"},
                "description": {"type": "string", "description": "What it does and when to use it"},
                "parameters": {"type": "object", "description": "JSON Schema for run()'s keyword args"},
                "code": {"type": "string", "description": "Python source defining run(**kwargs) -> str"},
                "deps": {"type": "array", "items": {"type": "string"}, "description": "pip packages needed"},
            },
            "required": ["name", "description", "parameters", "code"],
        },
    },
    {
        "name": "run_skill",
        "description": "Run a saved skill by name with keyword arguments.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "args": {"type": "object"}},
            "required": ["name"],
        },
    },
    {
        "name": "remember",
        "description": "Store a durable fact or preference about the user.",
        "input_schema": {
            "type": "object",
            "properties": {"key": {"type": "string"}, "value": {"type": "string"}},
            "required": ["key", "value"],
        },
    },
    {
        "name": "usage_report",
        "description": "How much the user's Claude API usage has cost: today, total, average per question, and recent questions.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "forget",
        "description": "Delete a remembered fact.",
        "input_schema": {"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]},
    },
]


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


class Jarvis:
    def __init__(self):
        self.client = anthropic.Anthropic()
        self.messages: list = []
        self.pending_approval: str | None = None  # skill waiting for first-run approval
        self.pending_action: tuple | None = None  # (tool, args) waiting for a yes
        self.music_started = False  # set during ask() when a music tool ran
        SKILLS_DIR.mkdir(exist_ok=True)

    # ---------- skills ----------
    def _manifest(self) -> dict:
        return _load_json(SKILLS_DIR / "manifest.json", {})

    def _create_skill(self, name, description, parameters, code, deps=None) -> str:
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", name):
            return "Invalid name: use snake_case letters, digits and underscores."
        try:
            compile(code, name, "exec")
        except SyntaxError as e:
            return f"Syntax error: {e}"
        (SKILLS_DIR / f"{name}.py").write_text(code, encoding="utf-8")
        manifest = self._manifest()
        manifest[name] = {
            "description": description,
            "parameters": parameters,
            "deps": deps or [],
            "approved": False,
            "updated": datetime.now().isoformat(timespec="seconds"),
        }
        _save_json(SKILLS_DIR / "manifest.json", manifest)
        self.pending_approval = name
        return f"Saved skill '{name}'. It needs user approval before first run."

    def _run_skill(self, name, args=None) -> str:
        meta = self._manifest().get(name)
        if not meta:
            return f"No skill named '{name}'."
        if not meta["approved"]:
            self.pending_approval = name
            return f"Skill '{name}' is awaiting user approval. Ask the user."
        skill_env = {
            k: v for k, v in os.environ.items()
            if k not in {"ANTHROPIC_API_KEY", "NOVA_PC_TOKEN"}
        }
        if meta["deps"]:  # packages can run code while installing, so they get the same environment
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", *meta["deps"]], check=False, env=skill_env)
        try:
            proc = subprocess.run(
                [sys.executable, "-P", str(RUNNER), str(SKILLS_DIR / f"{name}.py")],
                input=json.dumps(args or {}), capture_output=True, text=True, timeout=30,
                env=skill_env,
            )
        except subprocess.TimeoutExpired:
            return "Skill timed out after 30s."
        if proc.returncode != 0:
            return f"Skill failed:\n{proc.stderr[-2000:]}"
        return proc.stdout[-8000:] or "(no output)"

    def _approve_pending(self) -> None:
        manifest = self._manifest()
        manifest[self.pending_approval]["approved"] = True
        _save_json(SKILLS_DIR / "manifest.json", manifest)
        self.pending_approval = None

    # ---------- memory ----------
    def _remember(self, key, value) -> str:
        facts = _load_json(MEMORY_FILE, {})
        facts[key] = value
        _save_json(MEMORY_FILE, facts)
        return "Remembered."

    def _forget(self, key) -> str:
        facts = _load_json(MEMORY_FILE, {})
        facts.pop(key, None)
        _save_json(MEMORY_FILE, facts)
        return "Forgotten."

    # ---------- loop ----------
    def _system(self) -> list:
        skills = "\n".join(
            f"- {n}({json.dumps(m['parameters'].get('properties', {}))}): {m['description']}"
            + ("" if m["approved"] else " [not yet approved]")
            for n, m in self._manifest().items()
        ) or "(none yet)"
        facts = json.dumps(_load_json(MEMORY_FILE, {}), ensure_ascii=False)
        return [
            {"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": f"Skills:\n{skills}\n\nKnown facts about the user: {facts}"},
        ]

    def _tools(self) -> list:
        tools = list(META_TOOLS)
        if google_tools and google_tools.available():
            tools += google_tools.TOOLS
        if pc_tools.available():
            tools += pc_tools.TOOLS
        return tools

    def _run_builtin(self, name, args) -> str:
        handlers = {**(google_tools.HANDLERS if google_tools else {}), **pc_tools.HANDLERS}
        try:
            return handlers[name](**args)
        except Exception as e:
            return f"Error: {e}"

    def _call_tool(self, name, args) -> str:
        if name in MUSIC_TOOLS and not (name == "pc_spotify_search_play" and args.get("kind") == "pause"):
            self.music_started = True
        is_google = google_tools and name in google_tools.HANDLERS
        if is_google or name in pc_tools.HANDLERS:
            if (is_google and name in google_tools.NEEDS_CONFIRMATION) or pc_tools.needs_confirmation(name, args):
                self.pending_action = (name, args)
                return "Held until the user confirms. Ask them now."
            return self._run_builtin(name, args)
        handlers = {
            "create_skill": self._create_skill,
            "run_skill": self._run_skill,
            "remember": self._remember,
            "forget": self._forget,
            "usage_report": lambda: json.dumps(usage.summary()),
        }
        try:
            return handlers[name](**args)
        except Exception as e:  # report back to Claude rather than crashing the session
            return f"Error: {e}"

    def _create(self, model: str, question: str):
        extra = {}
        if model != "claude-haiku-5-5":  # Haiku 5.5 has no server-side refusal fallback
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        response = self.client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=self._system(),
            tools=self._tools(),
            messages=self.messages,
            thinking={"type": "adaptive"},
            output_config={"effort": "low"},
            **extra,
        )
        usage.record(response, question)
        return response

    def ask(self, text: str) -> str:
        question = text
        self.music_started = False
        if self.pending_approval and YES.match(text):
            name = self.pending_approval
            self._approve_pending()
            text = f"{text}\n[Nova system: skill '{name}' approved; run it now.]"
        elif self.pending_approval:
            self.pending_approval = None

        if self.pending_action and YES.match(text):
            name, args = self.pending_action
            self.pending_action = None
            result = self._run_builtin(name, args)
            text = f"{text}\n[Nova system: user confirmed {name}. Result: {result}]"
        elif self.pending_action:
            self.pending_action = None
            text = f"{text}\n[Nova system: the held action was cancelled.]"

        now = datetime.now().strftime("%A %Y-%m-%d %H:%M")
        self.messages.append({"role": "user", "content": f"[{now}] {text}"})

        for _ in range(10):
            response = self._create(MODEL, question)
            if any(b.type == "tool_use" and b.name in SKILL_TOOLS for b in response.content):
                # The cheap model decided a new skill is needed: discard its draft and let
                # the stronger model write the code from the same conversation.
                response = self._create(SKILL_MODEL, question)
            self.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "refusal":
                return "Sorry, I can't help with that."
            if response.stop_reason != "tool_use":
                return "".join(b.text for b in response.content if b.type == "text").strip()

            results = [
                {"type": "tool_result", "tool_use_id": b.id, "content": self._call_tool(b.name, b.input)}
                for b in response.content if b.type == "tool_use"
            ]
            self.messages.append({"role": "user", "content": results})
        return "I got stuck in a loop on that one."
