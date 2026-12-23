# Nova

Nova (code name Jarvis) is a voice assistant for a spare Android phone. The `brain/` folder is a Python agent that runs in Termux and writes its own skills.

## Phase 1: test the brain (PC or phone)
```bash
cd brain
pip install -r requirements.txt
cp .env.example .env   # add ANTHROPIC_API_KEY
python cli.py
```
Try "what's the moon phase tonight?". Jarvis writes a skill, asks for approval, then answers. Restart and ask again: it reuses the skill.

## On the phone (Termux, from F-Droid)
```bash
pkg install python git
pip install -r requirements.txt
uvicorn server:app --host 127.0.0.1 --port 8765
```
The Android app (phase 2) POSTs `{"text": ...}` to `http://127.0.0.1:8765/ask` and speaks `reply` aloud.

## Phase 2: the Android app (`android/`)
1. Download `vosk-model-small-en-us-0.15.zip` from alphacephei.com/vosk/models and unzip its contents into `android/app/src/main/assets/model-en-us/`. Add a file named `uuid` in that folder containing any text (e.g. `v1`); change it whenever you swap models.
2. Copy `android/local.properties.example` to `android/local.properties`.
3. Open the `android` folder in Android Studio, let it sync, then Run onto the phone (USB debugging on).
4. In Termux, start the brain (`termux-wake-lock` first so Android doesn't kill it), then tap **Start Jarvis**.
5. Disable battery optimization for both Jarvis and Termux.

Say "Jarvis" (the current wake word), wait for the beep, then speak. If Jarvis ends with a question ("Shall I?"), it listens again without needing the wake word.

## Where things are stored
- `brain/skills/*.py` and `skills/manifest.json`: learned skills. Commit these so you can roll back.
- `brain/memory/facts.json`: what Jarvis remembers about you.
