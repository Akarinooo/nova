"""Spotify Premium playback via the Web API, plays on the PC's Spotify app.

One-time sign-in: python spotify.py  (needs SPOTIPY_CLIENT_ID / SPOTIPY_CLIENT_SECRET in .env)
"""
import ctypes
import difflib
import os
import time
from pathlib import Path

import psutil
import spotipy
from dotenv import load_dotenv
from spotipy.oauth2 import SpotifyOAuth

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
SCOPES = "user-modify-playback-state user-read-playback-state user-library-read playlist-read-private"


def _auth(open_browser: bool = False) -> SpotifyOAuth:
    return SpotifyOAuth(
        scope=SCOPES,
        redirect_uri="http://127.0.0.1:8888/callback",
        cache_path=str(ROOT / ".spotify_cache"),
        open_browser=open_browser,
    )


def available() -> bool:
    return (ROOT / ".spotify_cache").exists() and bool(os.environ.get("SPOTIPY_CLIENT_ID"))


def _client() -> spotipy.Spotify:
    return spotipy.Spotify(auth_manager=_auth())


def _pc_device(sp: spotipy.Spotify) -> str | None:
    """The PC's Spotify device id, launching the desktop app if it isn't running."""
    if not any((p.info["name"] or "").lower() == "spotify.exe" for p in psutil.process_iter(["name"])):
        os.startfile("spotify:")
    for _ in range(30):  # the app takes a few seconds to register with Spotify's servers
        devices = sp.devices()["devices"]
        pc = [d for d in devices if d["type"] == "Computer"] or devices
        if pc:
            if not pc[0]["is_active"]:
                # An idle desktop app ignores play commands until playback is transferred to it.
                sp.transfer_playback(pc[0]["id"], force_play=False)
                time.sleep(1.5)
            return pc[0]["id"]
        time.sleep(0.5)
    return None


def _start(sp: spotipy.Spotify, device: str, **kwargs) -> bool:
    """Start playback and confirm it really started; retry once (a freshly opened app often drops the first command)."""
    for attempt in range(3):
        try:
            sp.start_playback(device_id=device, **kwargs)
        except spotipy.SpotifyException as e:
            print(f"start_playback attempt {attempt + 1} failed: {e}", flush=True)
        time.sleep(1.5)
        state = sp.current_playback()
        if state and state.get("is_playing"):
            return True
        print(f"attempt {attempt + 1}: not playing yet", flush=True)
    return False


def _match(query: str, item: dict) -> float:
    """How well a search result matches what was asked, by name (or "name artist")."""
    q = query.lower()
    name = item["name"].lower()
    artists = " ".join(a["name"].lower() for a in item.get("artists", []))
    score = max(difflib.SequenceMatcher(None, q, name).ratio(),
                difflib.SequenceMatcher(None, q, f"{name} {artists}").ratio())
    return score + (0.5 if name in q or q in name else 0)


def play(kind: str, query: str = "") -> str:
    """kind: liked | playlist | album | artist | track | resume | pause"""
    sp = _client()
    if kind == "pause":
        state = sp.current_playback()
        if state and state.get("is_playing"):
            try:
                sp.pause_playback()
            except spotipy.SpotifyException:
                # This PC's Spotify app rejects API pause ("Restriction violated"); the media key works.
                ctypes.windll.user32.keybd_event(0xB3, 0, 0, 0)
                ctypes.windll.user32.keybd_event(0xB3, 0, 2, 0)
        return "Paused."
    device = _pc_device(sp)
    if not device:
        return "Spotify didn't show up as a device. Is the desktop app logged in?"

    if kind == "resume":
        state = sp.current_playback()
        if state and state.get("is_playing"):
            return "Spotify is already playing."
        if _start(sp, device):
            return "Resumed Spotify."
        kind = "liked"  # nothing to resume (fresh app, empty queue): fall back to Liked Songs

    # This PC's Spotify app ignores plain track lists (`uris`) but plays contexts (playlist,
    # album, artist, the Liked Songs collection), so everything below is sent as a context.
    if kind == "liked":
        sp.shuffle(True, device_id=device)
        if not _start(sp, device, context_uri=f"spotify:user:{sp.current_user()['id']}:collection"):
            return "I told Spotify to play your Liked Songs but it didn't start. Try again in a moment."
        return "Playing your Liked Songs on shuffle."

    if kind == "playlist":
        mine = sp.current_user_playlists(limit=50)["items"]
        match = next((p for p in mine if p and query.lower() in p["name"].lower()), None)
        if match:
            if not _start(sp, device, context_uri=match["uri"]):
                return f"Spotify didn't start {match['name']}. Try again in a moment."
            return f"Playing your playlist {match['name']}."

    search_type = "playlist" if kind == "playlist" else kind
    items = sp.search(q=query, type=search_type, limit=5)[f"{search_type}s"]["items"]
    items = [i for i in items if i]
    if not items:
        return f"Couldn't find a {kind} called {query}."
    item = max(items, key=lambda i: _match(query, i))
    if kind == "track":  # play the song inside its album, starting at that track
        ok = _start(sp, device, context_uri=item["album"]["uri"], offset={"uri": item["uri"]})
    else:
        ok = _start(sp, device, context_uri=item["uri"])
    if not ok:
        return f"Spotify didn't start {item['name']}. Try again in a moment."
    by = f" by {item['artists'][0]['name']}" if item.get("artists") else ""
    return f"Playing {item['name']}{by}."


if __name__ == "__main__":
    auth = _auth(open_browser=True)
    auth.get_access_token(as_dict=False)
    print("Spotify signed in. Token cached in pc_agent/.spotify_cache")
