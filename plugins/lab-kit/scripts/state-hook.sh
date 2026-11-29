#!/usr/bin/env bash
# lab-kit state hook: print the short ledger state, which Claude Code adds as context on
# SessionStart and UserPromptSubmit. Never blocks the prompt: always exit 0, never build anything.
#
# Project root: $CLAUDE_PROJECT_DIR, else the git top level of the cwd. A root without
# ledger/cards is not a lab project (or a worktree without one): print nothing.
# Binary, first that exists: $LAB_KIT_BIN, <root>/.cache/labkit, `labkit` on PATH. A project binary
# (<root>/.cache/labkit) older than a source dir is stale: one line saying so. The source dirs are
# the lines of <root>/.cache/labkit.src (relative to <root>, or absolute), if that file exists.
# $LAB_KIT_BIN and a PATH labkit are not checked for staleness.
[ -t 0 ] || cat >/dev/null 2>&1 || true   # drain stdin (hook JSON)
root=${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}
[ -n "$root" ] && [ -d "$root/ledger/cards" ] || exit 0
bin=
if [ -n "$LAB_KIT_BIN" ]; then
  bin=$LAB_KIT_BIN
  [ -x "$bin" ] || { echo "lab state: unavailable (LAB_KIT_BIN=$bin is not executable)"; exit 0; }
elif [ -x "$root/.cache/labkit" ]; then
  bin=$root/.cache/labkit
  if [ -f "$root/.cache/labkit.src" ]; then
    while IFS= read -r d; do
      [ -n "$d" ] || continue
      case $d in /*) ;; *) d=$root/$d ;; esac
      if [ -d "$d" ] && [ -n "$(find "$d" -newer "$bin" -type f 2>/dev/null | head -1)" ]; then
        echo "lab state: unavailable (labkit binary is older than its sources in $d; run ./lab state once to rebuild it)"
        exit 0
      fi
    done < "$root/.cache/labkit.src"
  fi
elif command -v labkit >/dev/null 2>&1; then
  bin=$(command -v labkit)
else
  echo "lab state: unavailable (no \$LAB_KIT_BIN, no $root/.cache/labkit, no labkit on PATH; run ./lab state once to build it)"
  exit 0
fi
if ! out=$(cd "$root" && timeout 5 "$bin" -root "$root" state --brief 2>&1); then
  echo "lab state: failed: $(printf '%s' "$out" | head -1)"
  exit 0
fi
printf '%s\n' "$out"
exit 0
