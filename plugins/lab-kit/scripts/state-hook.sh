#!/usr/bin/env bash
# lab-kit state hook: print the short ledger state, which Claude Code adds as context on
# SessionStart and UserPromptSubmit. Never blocks the prompt: always exit 0, never build anything.
#
# Project root: $CLAUDE_PROJECT_DIR, else the git top level of the cwd. A root without
# ledger/cards is not a lab project (or a worktree without one): print nothing.
# Binary: $LAB_KIT_BIN, else <root>/.cache/labtest (built by `lab`). Missing or older than its
# sources (<root>/labtest): one line saying so.
[ -t 0 ] || cat >/dev/null 2>&1 || true   # drain stdin (hook JSON)
root=${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}
[ -n "$root" ] && [ -d "$root/ledger/cards" ] || exit 0
bin=${LAB_KIT_BIN:-$root/.cache/labtest}
if [ ! -x "$bin" ]; then
  echo "lab state: unavailable (no $bin; run ./lab state once to build it)"
  exit 0
fi
if [ -d "$root/labtest" ] && [ -n "$(find "$root/labtest" -newer "$bin" -type f 2>/dev/null | head -1)" ]; then
  echo "lab state: unavailable (labtest binary is older than its sources; run ./lab state once to rebuild it)"
  exit 0
fi
if ! out=$(cd "$root" && timeout 5 "$bin" -root "$root" state --brief 2>&1); then
  echo "lab state: failed: $(printf '%s' "$out" | head -1)"
  exit 0
fi
printf '%s\n' "$out"
exit 0
