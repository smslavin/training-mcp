#!/usr/bin/env bash
# One command to check work before calling it done.
# CI (.github/workflows/verify.yml) runs this script too, so add new checks here.
#
#   scripts/verify.sh            run every check
#   scripts/verify.sh --setup    (re)create .venv from requirements-dev.txt
#
# Uses no credentials and calls no live API. Exits non-zero on the first failing
# check. A healthy run ends with "VERIFY OK".
set -euo pipefail
cd "$(dirname "$0")/.."

setup() {
  echo "==> creating .venv"
  uv venv .venv --python 3.11 --clear -q
  uv pip install -q --python .venv -r requirements-dev.txt
}

case "${1:-}" in
  --setup) setup; exit 0 ;;
  "") ;;
  *) echo "usage: $0 [--setup]" >&2; exit 64 ;;
esac

[ -d .venv ] || { echo "no .venv: run scripts/verify.sh --setup" >&2; exit 1; }
bin=.venv/bin; [ -d .venv/Scripts ] && bin=.venv/Scripts

echo "==> private files"
# This repo is public: credentials and licensed coach plans must stay untracked.
private="$(git ls-files -- .env plans)"
if [ -n "$private" ]; then
  printf 'tracked but must stay private:\n%s\n' "$private" >&2
  exit 1
fi

echo "==> black"
"$bin/black" --check -q --exclude '/(\.venv|plans)/' . ||
  { echo "needs formatting: run $bin/black on the changed files" >&2; exit 1; }

echo "==> server starts and registers its tools"
"$bin/python" -c '
import asyncio, server
names = {t.name for t in asyncio.run(server.mcp.list_tools())}
missing = [p for p in ("strava_", "intervals_", "tp_", "plan_") if not any(n.startswith(p) for n in names)]
assert not missing, f"no tools registered for {missing}"
print(f"{len(names)} tools")
'

echo "==> pytest"
"$bin/python" -m pytest -q

echo "VERIFY OK"
