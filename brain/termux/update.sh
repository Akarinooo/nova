#!/data/data/com.termux/files/usr/bin/sh
# Installs code pushed from the PC into Download/nova-update.
# Never touches skills/, memory/ or .env, so learned skills survive.
main() {
SRC=~/storage/downloads/nova-update
[ -d "$SRC" ] || { echo "Nothing to update: $SRC not found"; exit 1; }
cp "$SRC"/*.py "$SRC"/requirements.txt ~/brain/
# Use Termux's prebuilt cryptography (compiling it needs Rust); set the API level
# in case some other package does need to build.
pkg install -y python-cryptography >/dev/null 2>&1
export ANDROID_API_LEVEL=$(getprop ro.build.version.sdk)
pip install -q -r ~/brain/requirements.txt
# Secrets: move into Termux's private storage and delete the shared copy.
if [ -f "$SRC/google_token.json" ]; then
    mv "$SRC/google_token.json" ~/brain/ && chmod 600 ~/brain/google_token.json
    echo "Google sign-in installed."
fi
mkdir -p ~/.termux/boot
# Remove every old boot script (incl. stray copies with odd names) so only one brain loop runs.
pkill -f "termux/boot/" 2>/dev/null
rm -f ~/.termux/boot/*
cp "$SRC"/termux/start-jarvis.sh ~/.termux/boot/
chmod +x ~/.termux/boot/start-jarvis.sh
cp "$SRC"/termux/update.sh ~/update.sh
chmod +x ~/update.sh
if [ -f "$SRC/pc.env" ]; then
    # Replace any old PC settings, then delete the shared copy.
    grep -v '^NOVA_PC_' ~/brain/.env > ~/brain/.env.tmp; mv ~/brain/.env.tmp ~/brain/.env
    cat "$SRC/pc.env" >> ~/brain/.env && rm "$SRC/pc.env"
    chmod 600 ~/brain/.env
    echo "PC control settings installed."
fi
pkill -f "uvicorn server:app"
# Start one fresh brain loop now (the old loops were stopped above); it survives closing Termux.
nohup sh ~/.termux/boot/start-jarvis.sh >/dev/null 2>&1 &
echo "Brain restarting..."
echo "Update installed."
}
main "$@"; exit
