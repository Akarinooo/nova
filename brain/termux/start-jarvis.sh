#!/data/data/com.termux/files/usr/bin/sh
# Termux:Boot runs this at phone startup. Copy to ~/.termux/boot/ and chmod +x.
termux-wake-lock
cd ~/brain || exit 1
# Keep exactly one brain running: restart it if it dies, but never start a second
# copy while one is healthy (that just fails on the port and retries forever).
while true; do
    if curl -s -m 3 http://127.0.0.1:8765/health >/dev/null 2>&1; then
        sleep 30
        continue
    fi
    echo "--- start $(date)" >> brain.log
    uvicorn server:app --host 127.0.0.1 --port 8765 >> brain.log 2>&1
    sleep 5
done
