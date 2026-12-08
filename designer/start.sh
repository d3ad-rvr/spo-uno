#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
if curl -fsS --max-time 2 http://127.0.0.1:8000/api/token >/dev/null 2>&1; then
  echo "SPO Designer уже запущен на порту 8000."
  exit 0
fi
mkdir -p "$HOME/.spo-designer"
nohup python3 designer/server.py > "$HOME/.spo-designer/server.log" 2>&1 < /dev/null &
echo "SPO Designer запускается. Откройте Ports → 8000 → Open in Browser."
