#!/bin/bash
# Fresh test copy of the demo on port 3330, clean data, a test-only passcode.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
[ -f run/demo.pid ] && kill $(cat run/demo.pid) 2>/dev/null; sleep 0.5
P=$(cat run/.passcode 2>/dev/null)
rm -rf run
mkdir -p run
tar -C "$ROOT" -cf - \
  --exclude=run --exclude=.git --exclude=tests --exclude=screenshots-app \
  --exclude=screenshots-landing --exclude=screenshots-live --exclude=classic-shots \
  --exclude=hardtest-shots --exclude=static --exclude='*.md' \
  server.py chief.py llm.py office.py start.sh stop.sh app.html welcome.html index.html \
  hardtest modeltest build-src static 2>/dev/null | tar -C run -xf -
# static is needed for the pages
if [ ! -d run/static ]; then cp -R static run/static; fi
if [ -n "$P" ]; then echo "$P" > run/.passcode; else python3 -c "import secrets;print(secrets.token_hex(6))" > run/.passcode; fi
chmod 600 run/.passcode
cd run && ROUTINE_TICK=${ROUTINE_TICK:-0} PYTHON=python3 BIND=127.0.0.1 ./start.sh web >/dev/null && sleep 1.5 && curl -s localhost:3330/healthz
