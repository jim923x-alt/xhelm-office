#!/bin/bash
# Full regression. Fresh data before each suite.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export ROUTINE_TICK=0 PYTHON=python3 BIND=127.0.0.1
tests/reset_run.sh >/dev/null && (cd run && python3 hardtest/ht.py all 3 | head -5)
tests/reset_run.sh >/dev/null && (cd run && python3 hardtest/edges.py | head -5)
tests/reset_run.sh >/dev/null && python3 tests/office_test.py run 3
for r in 1 2 3; do tests/reset_run.sh >/dev/null && python3 tests/ui_test.py run $r; done
for r in 1 2 3; do tests/reset_run.sh >/dev/null && python3 tests/welcome_test.py run $r $([ $r = 1 ] && echo shots); done
