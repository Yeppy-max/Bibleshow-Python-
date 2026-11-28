#!/usr/bin/env bash
# Construiește Scriptona pe Arch Linux.
#   bash build-arch.sh            -> doar AppImage (nativ)
#   bash build-arch.sh exe        -> doar .exe (prin Wine)
#   bash build-arch.sh all        -> ambele
# Rezultatul apare în dist/.
set -euo pipefail
cd "$(dirname "$0")"
WHAT="${1:-appimage}"
want() { [[ "$WHAT" == "all" || "$WHAT" == "$1" ]]; }

echo "==> 1/5  Pachete de sistem (cere parola sudo)"
sudo pacman -S --needed --noconfirm nodejs npm python python-pip fuse2 unzip curl
if want exe; then sudo pacman -S --needed --noconfirm wine; fi

echo "==> 2/5  Dependențe Node (electron + electron-builder)"
npm install --save-dev electron electron-builder

echo "==> 3/5  Mediu Python pentru PyInstaller (Linux)"
python -m venv .venv
.venv/bin/pip install --upgrade pip flask pyinstaller

if want appimage; then
  echo "==> 4/5  AppImage: server împachetat + aplicația"
  rm -rf server-dist
  .venv/bin/pyinstaller --noconfirm --onefile --name bibleshow-server --distpath server-dist server/bibleshow.py
  npx electron-builder --linux --x64 --publish never
fi

if want exe; then
  echo "==> 5/5  .exe: Python pentru Windows în Wine, apoi server .exe și aplicația"
  export WINEPREFIX="$PWD/.wine-py" WINEARCH=win64 WINEDEBUG=-all
  PYVER=3.12.8
  if [[ ! -f "$WINEPREFIX/.python-instalat" ]]; then
    curl -fL -o /tmp/python-win.exe "https://www.python.org/ftp/python/$PYVER/python-$PYVER-amd64.exe"
    wineboot -u
    wine /tmp/python-win.exe /quiet InstallAllUsers=0 Include_launcher=0 Include_test=0
    touch "$WINEPREFIX/.python-instalat"
  fi
  WINPY="$(find "$WINEPREFIX/drive_c/users" -ipath '*/Programs/Python/Python312/python.exe' | head -1)"
  [[ -n "$WINPY" ]] || { echo "Nu găsesc python.exe în Wine."; exit 1; }
  wine "$WINPY" -m pip install --upgrade pip flask pyinstaller
  rm -rf server-dist
  wine "$WINPY" -m PyInstaller --noconfirm --onefile --name bibleshow-server --distpath server-dist server/bibleshow.py
  [[ -f server-dist/bibleshow-server.exe ]] || { echo "Serverul .exe nu s-a creat."; exit 1; }
  npx electron-builder --win --x64 --publish never
fi

echo; echo "Gata. Rezultate:"; ls -lh dist/*.AppImage dist/*.exe 2>/dev/null || true
