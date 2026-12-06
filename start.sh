#!/bin/bash
# Start the xHelm Office demo (dummy data). Passcode lives in ./.passcode (mode 600).
# ./start.sh        -> start web server (and tunnel if not already running)
# ./start.sh web    -> (re)start only the web server, leave the tunnel alone
cd "$(dirname "$0")"
export PORT=${PORT:-3330} BIND=${BIND:-127.0.0.1}
export DEMO_PASSCODE="$(cat .passcode 2>/dev/null)"
if [ -f demo.pid ] && kill -0 "$(cat demo.pid)" 2>/dev/null; then kill "$(cat demo.pid)"; sleep 1; fi
nohup ${PYTHON:-python3} server.py > demo.log 2>&1 &
echo $! > demo.pid; echo "demo pid $(cat demo.pid) on :$PORT"
if [ "$1" != "web" ] && [ -f tunnel.yml ]; then
  if [ -f tunnel.pid ] && kill -0 "$(cat tunnel.pid)" 2>/dev/null; then echo "tunnel already running pid $(cat tunnel.pid)";
  else nohup ${CLOUDFLARED:-cloudflared} tunnel --no-autoupdate --config tunnel.yml run > tunnel.log 2>&1 & echo $! > tunnel.pid; echo "tunnel pid $(cat tunnel.pid)"; fi
fi
