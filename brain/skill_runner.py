"""Runs one skill: python -P skill_runner.py <skill.py>, JSON kwargs on stdin.

The environment comes from the brain process, without Nova's own secrets. The files that
hold those secrets can't be opened either. This is a guard, not a sandbox: a skill can
still start other programs, so read what a skill does before approving it.
"""
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.realpath(__file__))
SECRET_FILES = {os.path.join(ROOT, n) for n in (".env", "google_token.json", "google_client.json")}


def _block_secret_files(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        if os.path.realpath(os.fsdecode(args[0])) in SECRET_FILES:
            raise PermissionError("Skills can't open Nova's secret files; use os.environ for skill keys.")


sys.addaudithook(_block_secret_files)

spec = importlib.util.spec_from_file_location("skill", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(module.run(**json.loads(sys.stdin.read() or "{}")))
