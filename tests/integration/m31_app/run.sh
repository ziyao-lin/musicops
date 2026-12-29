#!/usr/bin/env bash
# Optional cross-repository acceptance: use a built, unmodified V8 worker.
# All files and provider responses are synthetic; no production requests.
set -euo pipefail
: "${MUSICOPS_APP_CHECKOUT:?Path to the built V8 private App checkout}"
export MUSICOPS_APP_CHECKOUT="$(cd "$MUSICOPS_APP_CHECKOUT" && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../../.." && pwd)"
python="${PYTHON:-python}"
for mode in strict personal_auto; do
  state=$(mktemp -d)
  FIXTURE_MODE=$mode FIXTURE_STATE=$state PYTHONPATH="$here:$repo/src:$repo/tests" "$python" -m uvicorn fixture:app --host 127.0.0.1 --port 18781 > "$state/http.log" 2>&1 &
  pid=$!
  cleanup() {
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    rm -rf -- "$state"
  }
  trap cleanup EXIT
  ready=false
  for i in $(seq 1 100); do
    if ! kill -0 "$pid" 2>/dev/null; then cat "$state/http.log"; exit 1; fi
    if curl -sf http://127.0.0.1:18781/health/live >/dev/null; then ready=true; break; fi
    sleep .1
  done
  if [ "$ready" != true ]; then cat "$state/http.log"; exit 1; fi
  FIXTURE_MODE=$mode node "$here/e2e.mjs"
  cleanup
  trap - EXIT
done
