"""Runs one skill: python -P skill_runner.py <skill.py>, JSON kwargs on stdin.

Environment (including .env secrets) is inherited from the brain process.
"""
import importlib.util
import json
import sys

spec = importlib.util.spec_from_file_location("skill", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(module.run(**json.loads(sys.stdin.read() or "{}")))
