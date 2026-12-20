#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
case "${1:-}" in
    --dry-run) printf '%s\n' 'PLAN: ShellCheck; YAML/environment validation; optional Compose validation; offline integration tests'; exit 0 ;;
    '') ;;
    *) printf '%s\n' 'Usage: scripts/check.sh [--dry-run]' >&2; exit 2 ;;
esac
command -v shellcheck >/dev/null || { printf '%s\n' 'Install ShellCheck first.' >&2; exit 1; }
find "$ROOT/scripts" "$ROOT/tests" -name '*.sh' -print0 | xargs -0 shellcheck -x
python3 "$ROOT/tests/validate.py"
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
    docker compose --env-file "$ROOT/compose/.env.example" -f "$ROOT/compose/docker-compose.yml" config --quiet
    echo 'PASS: Docker Compose configuration validation'
elif command -v docker-compose >/dev/null; then
    docker-compose --env-file "$ROOT/compose/.env.example" -f "$ROOT/compose/docker-compose.yml" config --quiet
    echo 'PASS: standalone Compose configuration validation'
else
    echo 'NOTE: Compose unavailable; YAML/structure validation only. Container startup is not tested.'
fi
python3 -W error::ResourceWarning -m unittest discover -s "$ROOT/tests" -p 'test_*.py' -v
