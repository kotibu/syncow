#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python -m PyInstaller --clean --noconfirm --onefile --exclude-module PIL --name syncow --paths . linux/desktop.py
tar -czf dist/syncow-linux-x86_64.tar.gz -C dist syncow -C .. README.md
