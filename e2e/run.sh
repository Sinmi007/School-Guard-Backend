#!/usr/bin/env bash
# End-to-end tests for Àjò (backend + ../School-Guard frontend).
#
#   bash e2e/run.sh local [suite ...] [--video]   throwaway DB + local servers, then cleaned up
#   bash e2e/run.sh live  [suite ...] [--video]   deployed site; test data deleted afterwards
#   bash e2e/run.sh up | down                     only start / stop the local stack (for iterating)
#
# Suites: see e2e/suites/*.py (ajo.py is the shared library). No suite names = all.
# Needs: Python 3 + playwright (with Chrome), Node, the frontend repo at ../School-Guard.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
FRONT="$ROOT/../School-Guard"
OUT="$ROOT/e2e/out"
STATE="$OUT/.stack"
mkdir -p "$OUT"

ALL="access students drivers transport parents trips live driver_app notifications"
mode="${1:-}"; shift || true
video=""; suites=""
for a in "$@"; do
  if [ "$a" = "--video" ]; then video="--video"; else suites="$suites $a"; fi
done
suites="${suites:-$ALL}"

winkill() { # kill a process tree started from this shell (Git Bash on Windows or Unix)
  local pid=$1
  if [ -r "/proc/$pid/winpid" ]; then taskkill //PID "$(cat /proc/$pid/winpid)" //T //F >/dev/null 2>&1 || true
  else kill "$pid" 2>/dev/null || true; fi
}

wait_up() { for _ in $(seq 90); do curl -s -o /dev/null "$1" && return 0; sleep 2; done; echo "timed out waiting for $1"; return 1; }

stack_up() {
  echo "── local stack: throwaway database"
  node e2e/tools/testdb.js create || return 1
  eval "$(node e2e/tools/testdb.js env)"
  export PORT=4100 APP_BASE_URL=http://localhost:3100 SMTP_HOST="" THROTTLE_LIMIT=1000 NODE_ENV=development
  # Throwaway push keys for this run only (never written to disk).
  eval "$(node -e "const k=require('web-push').generateVAPIDKeys();console.log('export VAPID_PUBLIC_KEY='+k.publicKey+' VAPID_PRIVATE_KEY='+k.privateKey+' VAPID_SUBJECT=mailto:e2e@example.com')")"
  npx prisma migrate deploy >/dev/null || return 1
  npm run -s db:seed >/dev/null || return 1
  echo "── local stack: backend (build + start on :4100)"
  npx nest build >/dev/null || return 1
  node dist/main.js > "$OUT/backend.log" 2>&1 &
  echo "BACK=$!" > "$STATE"
  echo "── local stack: frontend (build + start on :3100)"
  ( cd "$FRONT" && for i in 1 2 3; do env -u NODE_ENV -u PORT NEXT_PUBLIC_API_URL=http://localhost:4100 npx next build > "$OUT/frontend-build.log" 2>&1 && exit 0; sleep 10; done; exit 1 ) \
    || { echo "frontend build failed: see e2e/out/frontend-build.log"; return 1; }
  ( cd "$FRONT" && env -u NODE_ENV -u PORT node node_modules/next/dist/bin/next start -p 3100 > "$OUT/frontend.log" 2>&1 ) &
  echo "FRONT=$!" >> "$STATE"
  wait_up http://localhost:4100/ && wait_up http://localhost:3100/login
}

stack_down() {
  if [ -f "$STATE" ]; then
    # shellcheck disable=SC1090
    . "$STATE"
    [ -n "${BACK:-}" ] && winkill "$BACK"
    [ -n "${FRONT:-}" ] && winkill "$FRONT"
    rm -f "$STATE"
  fi
  # Next's server can outlive its parent on Windows: stop whatever still holds :3100/:4100 for us.
  for port in 3100 4100; do
    for p in $(netstat -ano 2>/dev/null | tr -d '\r' | awk -v p=":$port" '$2 ~ p"$" && $4=="LISTENING" {print $5}' | sort -u); do
      taskkill //PID "$p" //T //F >/dev/null 2>&1 || true
    done
  done
  node e2e/tools/testdb.js drop >/dev/null 2>&1 && echo "── local stack stopped; throwaway database dropped"
}

run_suites() {
  local target=$1 failed=0
  for s in $suites; do
    echo "════ $s ($target)"
    python "e2e/suites/$s.py" --target "$target" $video || failed=1
  done
  return $failed
}

case "$mode" in
  up)    stack_up || { stack_down; exit 1; }; echo "── local stack ready (stop with: bash e2e/run.sh down)"; wait ;;
  down)  stack_down ;;
  local) stack_up || { stack_down; exit 1; }; run_suites local; rc=$?; stack_down; exit $rc ;;
  live)
    date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/live-start.txt"
    run_suites live; rc=$?
    echo "── deleting live test data"
    node e2e/tools/cleanup.js "$OUT/live-start.txt" --apply
    exit $rc ;;
  *) sed -n '2,9p' "$0"; exit 2 ;;
esac
