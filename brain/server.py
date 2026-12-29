"""HTTP API for the Android app. Binds to localhost only.

Run: uvicorn server:app --host 127.0.0.1 --port 8765
"""
from pathlib import Path
import threading

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from fastapi import FastAPI  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from jarvis import Jarvis  # noqa: E402
import usage  # noqa: E402

app = FastAPI()
jarvis = Jarvis()
_lock = threading.Lock()


class Utterance(BaseModel):
    text: str


@app.post("/ask")
def ask(u: Utterance) -> dict:
    with _lock:
        reply = jarvis.ask(u.text)
        # "listen": False tells the app to skip its follow-up window (e.g. music is now playing).
        return {"reply": reply, "listen": not jarvis.music_started}


@app.get("/usage")
def usage_summary() -> dict:
    return usage.summary()


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/reset")
def reset() -> dict:
    with _lock:
        jarvis.messages.clear()
        jarvis.pending_approval = None
        jarvis.pending_action = None
    return {"ok": True}
