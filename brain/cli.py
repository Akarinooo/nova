"""Text REPL for testing the brain without the phone app."""
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from jarvis import Jarvis  # noqa: E402

jarvis = Jarvis()
print("Nova online. Ctrl+C to quit.")
while True:
    try:
        text = input("you> ").strip()
    except (KeyboardInterrupt, EOFError):
        break
    if text:
        print("nova>", jarvis.ask(text))
