"""Built-in tools that control the user's Windows PC through pc_agent over Wi-Fi.

Needs NOVA_PC_URL (e.g. http://192.168.x.x:8766) and NOVA_PC_TOKEN in .env.
"""
import json
import os
import urllib.error
import urllib.request


def available() -> bool:
    return bool(os.environ.get("NOVA_PC_URL") and os.environ.get("NOVA_PC_TOKEN"))


def _call(method: str, path: str, body: dict | None = None) -> str:
    req = urllib.request.Request(
        os.environ["NOVA_PC_URL"].rstrip("/") + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-Nova-Token": os.environ["NOVA_PC_TOKEN"], "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        return "The PC rejected the request: NOVA_PC_TOKEN doesn't match." if e.code == 401 else f"PC error {e.code}."
    except OSError as e:
        return f"PC unreachable ({e}). Is it on, on the same Wi-Fi, with the Nova agent running?"
    return data.get("result") or ", ".join(data.get("apps", []))[:3000]


HANDLERS = {
    "pc_open_app": lambda name: _call("POST", "/open_app", {"name": name}),
    "pc_list_apps": lambda: _call("GET", "/apps"),
    "pc_open_url": lambda url: _call("POST", "/open_url", {"url": url}),
    "pc_media": lambda key, times=1: _call("POST", "/media", {"key": key, "times": times}),
    "pc_power": lambda action: _call("POST", f"/power/{action}"),
    "pc_status": lambda: _call("GET", "/status"),
    "pc_spotify_play": lambda: _call("POST", "/spotify/play"),
    "pc_spotify_search_play": lambda kind, query="": _call("POST", "/spotify/search_play", {"kind": kind, "query": query}),
}


def needs_confirmation(name: str, args: dict) -> bool:
    return name == "pc_power" and args.get("action") in ("shutdown", "restart")


TOOLS = [
    {"name": "pc_open_app", "description": "Open an app on the user's PC by (part of) its Start menu name, e.g. 'chrome', 'code', 'spotify'.",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "pc_list_apps", "description": "List app names available to pc_open_app.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "pc_open_url", "description": "Open a website on the PC's default browser.",
     "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "pc_media", "description": "Press a media key on the PC. Each volume step is about 2%.",
     "input_schema": {"type": "object", "properties": {
         "key": {"type": "string", "enum": ["volume_up", "volume_down", "mute", "play_pause", "next", "previous"]},
         "times": {"type": "integer"}}, "required": ["key"]}},
    {"name": "pc_power", "description": "Lock, sleep, shut down or restart the PC, or cancel a pending shutdown. Shutdown/restart are held until the user says yes.",
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["lock", "sleep", "shutdown", "restart", "cancel"]}}, "required": ["action"]}},
    {"name": "pc_spotify_play", "description": "Play music on the PC with Spotify: opens Spotify if needed and starts playing from the user's library (or toggles play/pause if already open). Use pc_media for next/previous/volume.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "pc_spotify_search_play", "description": "Play something specific on the PC's Spotify (Premium): the user's Liked Songs, one of their playlists by name, or an album, artist or track from Spotify's catalog. Use this for all Spotify requests: kind=resume for 'play music' with nothing named, kind=pause to stop or pause the music.",
     "input_schema": {"type": "object", "properties": {
         "kind": {"type": "string", "enum": ["liked", "playlist", "album", "artist", "track", "resume", "pause"]},
         "query": {"type": "string", "description": "Name to search for; empty for liked/resume"}}, "required": ["kind"]}},
    {"name": "pc_status", "description": "PC CPU, RAM, battery and top memory-using apps.",
     "input_schema": {"type": "object", "properties": {}}},
]
