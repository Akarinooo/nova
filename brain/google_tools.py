"""Built-in Google Calendar, Gmail and Tasks tools.

Sign in once on the PC with `python google_auth.py`; it writes google_token.json,
which the brain refreshes automatically.
"""
import base64
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

ROOT = Path(__file__).parent
TOKEN = ROOT / "google_token.json"
SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/tasks",
]


def available() -> bool:
    return TOKEN.exists()


def _service(api: str, version: str):
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return build(api, version, credentials=creds, cache_discovery=False)


def _local(dt: datetime) -> datetime:
    return dt.astimezone() if dt.tzinfo else dt.replace(tzinfo=datetime.now().astimezone().tzinfo)


# ---------- Calendar ----------
def calendar_events(days: int = 1, start_offset_days: int = 0) -> str:
    start = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    start += timedelta(days=start_offset_days)
    end = start + timedelta(days=days)
    items = _service("calendar", "v3").events().list(
        calendarId="primary", timeMin=start.isoformat(), timeMax=end.isoformat(),
        singleEvents=True, orderBy="startTime", maxResults=25,
    ).execute().get("items", [])
    if not items:
        return "No events."
    lines = []
    for e in items:
        s = e["start"].get("dateTime", e["start"].get("date"))
        lines.append(f"{s}  {e.get('summary', '(no title)')}" + (f" @ {e['location']}" if e.get("location") else ""))
    return "\n".join(lines)


def calendar_add(title: str, start: str, end: str = "", location: str = "") -> str:
    s = _local(datetime.fromisoformat(start))
    e = _local(datetime.fromisoformat(end)) if end else s + timedelta(hours=1)
    body = {"summary": title, "start": {"dateTime": s.isoformat()}, "end": {"dateTime": e.isoformat()}}
    if location:
        body["location"] = location
    _service("calendar", "v3").events().insert(calendarId="primary", body=body).execute()
    return f"Added '{title}' on {s:%a %d %b %H:%M}."


# ---------- Gmail ----------
def gmail_search(query: str = "is:unread newer_than:2d", max_results: int = 5) -> str:
    gmail = _service("gmail", "v1")
    msgs = gmail.users().messages().list(userId="me", q=query, maxResults=max_results).execute().get("messages", [])
    if not msgs:
        return "No matching emails."
    lines = []
    for m in msgs:
        full = gmail.users().messages().get(
            userId="me", id=m["id"], format="metadata", metadataHeaders=["From", "Subject"]
        ).execute()
        h = {x["name"]: x["value"] for x in full["payload"]["headers"]}
        lines.append(f"From {h.get('From', '?')}: {h.get('Subject', '(no subject)')} | {full.get('snippet', '')[:150]}")
    return "\n".join(lines)


def gmail_send(to: str, subject: str, body: str) -> str:
    msg = MIMEText(body)
    msg["to"], msg["subject"] = to, subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    _service("gmail", "v1").users().messages().send(userId="me", body={"raw": raw}).execute()
    return f"Email sent to {to}."


# ---------- Tasks ----------
def tasks_list() -> str:
    items = _service("tasks", "v1").tasks().list(tasklist="@default", showCompleted=False).execute().get("items", [])
    if not items:
        return "No open tasks."
    return "\n".join(f"- {t['title']}" + (f" (due {t['due'][:10]})" if t.get("due") else "") for t in items)


def tasks_add(title: str, due: str = "") -> str:
    body = {"title": title}
    if due:  # Google Tasks only keeps the date part
        body["due"] = f"{due[:10]}T00:00:00.000Z"
    _service("tasks", "v1").tasks().insert(tasklist="@default", body=body).execute()
    return f"Added task '{title}'."


HANDLERS = {
    "calendar_events": calendar_events,
    "calendar_add": calendar_add,
    "gmail_search": gmail_search,
    "gmail_send": gmail_send,
    "tasks_list": tasks_list,
    "tasks_add": tasks_add,
}
# Tools in this set only run after the user says yes; enforced in Jarvis.ask, not by the model.
NEEDS_CONFIRMATION = {"gmail_send"}


def _obj(props: dict, required: list) -> dict:
    return {"type": "object", "properties": props, "required": required}


TOOLS = [
    {"name": "calendar_events", "description": "List events on the user's Google Calendar.",
     "input_schema": _obj({
         "days": {"type": "integer", "description": "How many days to cover (default 1)"},
         "start_offset_days": {"type": "integer", "description": "0 = today, 1 = tomorrow, -1 = yesterday"},
     }, [])},
    {"name": "calendar_add", "description": "Add an event to the user's Google Calendar.",
     "input_schema": _obj({
         "title": {"type": "string"},
         "start": {"type": "string", "description": "Local ISO datetime, e.g. 2026-10-12T15:00"},
         "end": {"type": "string", "description": "Local ISO datetime; default start + 1h"},
         "location": {"type": "string"},
     }, ["title", "start"])},
    {"name": "gmail_search", "description": "Search the user's Gmail. Returns sender, subject and snippet.",
     "input_schema": _obj({
         "query": {"type": "string", "description": "Gmail search syntax; default unread from last 2 days"},
         "max_results": {"type": "integer"},
     }, [])},
    {"name": "gmail_send", "description": "Send an email from the user's Gmail. The user is asked to confirm first.",
     "input_schema": _obj({
         "to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"},
     }, ["to", "subject", "body"])},
    {"name": "tasks_list", "description": "List the user's open Google Tasks.", "input_schema": _obj({}, [])},
    {"name": "tasks_add", "description": "Add a Google Task (to-do / reminder).",
     "input_schema": _obj({
         "title": {"type": "string"},
         "due": {"type": "string", "description": "Optional due date, YYYY-MM-DD"},
     }, ["title"])},
]
