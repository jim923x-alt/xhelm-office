#!/bin/bash
# Fresh test copy with neutral sample names (for landing/social screenshots only).
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
ROUTINE_TICK=0 tests/reset_run.sh >/dev/null && kill $(cat run/demo.pid) && sleep 0.5
python3 tests/sample_data.py run
cd run && ROUTINE_TICK=0 PYTHON=python3 BIND=127.0.0.1 ./start.sh web >/dev/null && sleep 1.5 && curl -s localhost:3330/healthz
