"""Nova PC agent: a whitelist of safe Windows actions the phone brain can trigger over Wi-Fi.

There is deliberately no "run any command" endpoint. Every request needs the
shared token from .env (header X-Nova-Token).

Run: pythonw agent.py   (start.vbs does this silently at login)
"""
import ctypes
import os
import secrets
import subprocess
import time
import webbrowser
from pathlib import Path

import psutil

import spotify
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
TOKEN = os.environ.get("NOVA_PC_TOKEN", "")
PORT = int(os.environ.get("NOVA_PC_PORT", "8766"))

START_MENUS = [
    Path(os.environ["ProgramData"]) / "Microsoft/Windows/Start Menu/Programs",
    Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs",
]
# Virtual-key codes for media keys.
KEYS = {"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD,
        "play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}


def check_token(x_nova_token: str = Header(default="")):
    if not TOKEN or not secrets.compare_digest(x_nova_token, TOKEN):
        raise HTTPException(401, "bad token")


app = FastAPI(dependencies=[Depends(check_token)])


class Name(BaseModel):
    name: str


class Url(BaseModel):
    url: str


class SpotifyReq(BaseModel):
    kind: str
    query: str = ""


class Media(BaseModel):
    key: str
    times: int = 1


def _press(key: str, times: int = 1) -> None:
    vk = KEYS[key]
    for _ in range(max(1, min(times, 50))):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def _shortcuts():
    for base in START_MENUS:
        yield from base.rglob("*.lnk")


def _running(exe: str) -> bool:
    return any((p.info["name"] or "").lower() == exe for p in psutil.process_iter(["name"]))


@app.get("/apps")
def list_apps() -> dict:
    return {"apps": sorted({p.stem for p in _shortcuts()})}


@app.post("/open_app")
def open_app(body: Name) -> dict:
    want = body.name.lower().strip()
    matches = [p for p in _shortcuts() if want in p.stem.lower()]
    if not matches:
        return {"result": f"No Start menu app matching '{body.name}'."}
    best = min(matches, key=lambda p: len(p.stem))  # "Code" beats "Code Insiders Uninstall"
    os.startfile(best)
    return {"result": f"Opened {best.stem}."}


@app.post("/open_url")
def open_url(body: Url) -> dict:
    if not body.url.startswith(("http://", "https://")):
        return {"result": "Only http(s) links are allowed."}
    webbrowser.open(body.url)
    return {"result": f"Opened {body.url}."}


@app.post("/media")
def media(body: Media) -> dict:
    if body.key not in KEYS:
        return {"result": f"Unknown key. Use one of: {', '.join(KEYS)}."}
    _press(body.key, body.times)
    return {"result": f"Pressed {body.key} x{body.times}."}


@app.post("/spotify/play")
def spotify_play() -> dict:
    """Start music. With Premium sign-in, uses the API (never pauses by accident); otherwise the media key."""
    if spotify.available():
        return spotify_search_play(SpotifyReq(kind="resume"))
    if not _running("spotify.exe"):
        os.startfile("spotify:")
        for _ in range(20):  # wait up to ~10s for it to launch
            time.sleep(0.5)
            if _running("spotify.exe"):
                break
        else:
            return {"result": "Spotify didn't start. Is the desktop app installed?"}
        time.sleep(4)  # let it finish loading before it will accept the play key
        _press("play_pause")
        return {"result": "Opened Spotify and started playing."}
    _press("play_pause")
    return {"result": "Toggled Spotify play/pause."}


@app.post("/spotify/search_play")
def spotify_search_play(body: SpotifyReq) -> dict:
    if not spotify.available():
        return {"result": "Spotify isn't signed in on the PC yet. Run python spotify.py in pc_agent."}
    try:
        return {"result": spotify.play(body.kind, body.query)}
    except Exception as e:
        print(f"Spotify error ({body.kind} {body.query!r}): {e!r}", flush=True)
        return {"result": f"Spotify error: {e}"}


@app.post("/power/{action}")
def power(action: str) -> dict:
    if action == "lock":
        ctypes.windll.user32.LockWorkStation()
    elif action == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
    elif action == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "30"])
    elif action == "restart":
        subprocess.Popen(["shutdown", "/r", "/t", "30"])
    elif action == "cancel":
        subprocess.Popen(["shutdown", "/a"])
    else:
        return {"result": "Unknown power action."}
    delayed = action in ("shutdown", "restart")
    return {"result": f"{action} done" + (" in 30 seconds; say cancel to abort." if delayed else ".")}


@app.get("/status")
def status() -> dict:
    procs = sorted(psutil.process_iter(["name", "memory_percent"]),
                   key=lambda p: p.info["memory_percent"] or 0, reverse=True)[:5]
    battery = psutil.sensors_battery()
    return {"result": (
        f"CPU {psutil.cpu_percent(interval=0.5)}%, RAM {psutil.virtual_memory().percent}%"
        + (f", battery {battery.percent:.0f}%{' charging' if battery.power_plugged else ''}" if battery else "")
        + ". Top memory: " + ", ".join(f"{p.info['name']} {p.info['memory_percent']:.1f}%" for p in procs)
    )}


if __name__ == "__main__":
    import sys

    import uvicorn
    if sys.stdout is None:  # pythonw has no console; uvicorn crashes without somewhere to log
        sys.stdout = sys.stderr = open(ROOT / "agent.log", "a", buffering=1, encoding="utf-8")
    if not TOKEN:
        raise SystemExit("Set NOVA_PC_TOKEN in pc_agent/.env first.")
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
