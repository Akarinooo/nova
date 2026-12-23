"""One-time Google sign-in. Run on the PC: python google_auth.py

Needs google_client.json (OAuth "Desktop app" client from Google Cloud Console)
next to this file. Writes google_token.json, which the brain uses from then on.
"""
from google_auth_oauthlib.flow import InstalledAppFlow

from google_tools import ROOT, SCOPES, TOKEN

flow = InstalledAppFlow.from_client_secrets_file(str(ROOT / "google_client.json"), SCOPES)
creds = flow.run_local_server(port=0)
TOKEN.write_text(creds.to_json(), encoding="utf-8")
print(f"Signed in. Token saved to {TOKEN}")
