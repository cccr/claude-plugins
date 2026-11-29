# lab-kit

A toolkit for projects run by a Lead agent over a file-based research ledger: cards in
`ledger/cards/`, a generated state, role agents. It grows here piece by piece (the card code,
`lab ui`, role briefs and a `/lab-new` skill come later); the first piece is the state hook.

## State hook

On `SessionStart` and every `UserPromptSubmit`, `scripts/state-hook.sh` prints the short ledger
state, which Claude Code adds to the turn as context:

    ## Current state (generated at 2026-11-29 12:58:40 EST; this is live, trust it over memory)
    Now: runner, checkout, disk ...
    Needs you: nothing.
    ## Queue (top)
    - P1 E-0026 ...

The agent then answers "what waits for me / what's next" from the files as they are now, including
changes made by the user or other agents since its last turn.

### What a project provides

- `ledger/cards/` at the project root (`$CLAUDE_PROJECT_DIR`, else the git top level). Without it
  the hook prints nothing, so the plugin can stay enabled everywhere.
- A binary that supports `<bin> -root <root> state --brief`: `$LAB_KIT_BIN`, else
  `<root>/.cache/labtest`. If it is missing, or older than the sources in `<root>/labtest/`, the
  hook prints one "unavailable" line and the agent falls back to running the state command itself.

The hook never builds anything, has a 5 s limit on the binary and always exits 0: it can't block a
prompt.

## Install

    /plugin marketplace add cccr/claude-plugins
    /plugin install lab-kit@cccr

Restart the session so the hooks load. A working install shows "Current state (generated at ...)"
in the first turn; `/hooks` lists both hooks.
