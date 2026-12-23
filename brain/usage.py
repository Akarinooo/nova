"""Logs the token usage and cost of every Claude API call to memory/usage.jsonl."""
import json
from datetime import datetime, date
from pathlib import Path

LOG = Path(__file__).parent / "memory" / "usage.jsonl"

# USD per million tokens: input, output, cache read, cache write (5-minute, 1.25x input).
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00, 0.20, 2.50),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}


def record(response, question: str) -> float:
    u = response.usage
    p_in, p_out, p_read, p_write = PRICES.get(response.model, PRICES["claude-sonnet-5-5"])
    tokens = {
        "input": u.input_tokens or 0,
        "output": u.output_tokens or 0,
        "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
        "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
    }
    cost = (tokens["input"] * p_in + tokens["output"] * p_out
            + tokens["cache_read"] * p_read + tokens["cache_write"] * p_write) / 1_000_000
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "time": datetime.now().isoformat(timespec="seconds"),
            "model": response.model, "question": question[:80], **tokens, "cost": round(cost, 6),
        }) + "\n")
    return cost


def summary() -> dict:
    if not LOG.exists():
        return {"calls": 0, "questions": 0, "today_usd": 0, "total_usd": 0, "recent": []}
    rows = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
    today = date.today().isoformat()
    # One question can take several API calls (tool use); group them for "per question" cost.
    per_q: dict[tuple, float] = {}
    for r in rows:
        key = (r["time"][:16], r["question"])
        per_q[key] = per_q.get(key, 0) + r["cost"]
    recent = [{"time": k[0], "question": k[1], "usd": round(v, 4)} for k, v in list(per_q.items())[-10:]]
    return {
        "calls": len(rows),
        "questions": len(per_q),
        "today_usd": round(sum(r["cost"] for r in rows if r["time"].startswith(today)), 4),
        "total_usd": round(sum(r["cost"] for r in rows), 4),
        "avg_per_question_usd": round(sum(per_q.values()) / len(per_q), 4),
        "recent": recent,
    }
