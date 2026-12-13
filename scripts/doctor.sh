#!/usr/bin/env bash
# Check the machine and the repository set-up.
# Output per check: OK, WARN or FAIL. Exit code 1 if any check is FAIL.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

fail=0
report() {
  printf '%-5s %s\n' "$1" "$2"
  [ "$1" = FAIL ] && fail=1
  return 0
}

# Machine
if command -v git >/dev/null 2>&1; then
  report OK "git: $(git --version)"
else
  report FAIL "git not found"
fi
if command -v pixi >/dev/null 2>&1; then
  report OK "pixi: $(pixi --version)"
else
  report FAIL "pixi not found. See https://pixi.sh"
fi

# Environment
if [ -d .pixi/envs/default ]; then
  report OK "pixi environment installed"
else
  report FAIL "pixi environment missing. Run: make setup"
fi
if [ -f pixi.lock ]; then
  report OK "pixi.lock present"
else
  report WARN "pixi.lock missing. Run: pixi install, then commit pixi.lock"
fi
# The environment holds absolute paths, so it breaks when the folder moves.
if [ -d .pixi/envs/default ] && [ -f pixi.lock ]; then
  if pixi run --frozen zotpair --version >/dev/null 2>&1; then
    report OK "zotpair runs from the working tree: $(pixi run --frozen zotpair --version 2>/dev/null)"
  else
    report FAIL "pixi environment does not run zotpair. Folder moved? Run: rm -rf .pixi/envs && make setup"
  fi
fi

# Hooks
hooks_dir="$(git rev-parse --git-path hooks 2>/dev/null || echo .git/hooks)"
for hook in pre-commit pre-push; do
  if [ -f "$hooks_dir/$hook" ] && grep -q pre-commit "$hooks_dir/$hook"; then
    report OK "git hook installed: $hook"
  else
    report FAIL "git hook missing: $hook. Run: make setup"
  fi
done

# Zotero (optional: tests do not need it)
if command -v curl >/dev/null 2>&1; then
  version="$(curl -s -m 2 -D - -o /dev/null http://localhost:23119/api/ 2>/dev/null | sed -n 's/^X-Zotero-Version: *//Ip' | tr -d '\r')"
  if [ -n "$version" ]; then
    report OK "Zotero local API answers (Zotero $version)"
  else
    report WARN "Zotero local API not reachable. Needed for real syncs only, not for the tests."
  fi
fi

exit "$fail"
