# lab-kit

A toolkit for projects run by a Lead agent over a file-based research ledger: cards in
`ledger/cards/`, a generated state, role agents. It grows here piece by piece (the card code,
`lab ui` and a `/lab-kit:new` skill come later). Pieces so far: the state hook and the role agents.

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
- A binary that supports `<bin> -root <root> state --brief`: the first of `$LAB_KIT_BIN`,
  `<root>/.cache/labkit`, `labkit` on PATH. If none exists, or `<root>/.cache/labkit` is older than a
  source dir listed (one per line, relative to the root or absolute) in `<root>/.cache/labkit.src`,
  the hook prints one "unavailable" line and the agent falls back to running the state command itself.
  Without a `labkit.src` file there is no staleness check.

The hook never builds anything, has a 5 s limit on the binary and always exits 0: it can't block a
prompt.

## Role agents

`lab-kit:analyst`, `lab-kit:coder`, `lab-kit:reviewer`, `lab-kit:spec-writer`, `lab-kit:librarian` and
`lab-kit:designer` (models and tools as the briefs need; all with `omitClaudeMd: true`, so a project
CLAUDE.md that opens with "you are the Lead" does not reach them). Each body is the generic brief: how
to read a card, commit rules, what to write into the card, the return format. It reads
`ledger/AUTONOMY.md`, then `docs/agents/<ROLE>.md` if the project has one (the project part: where it
conflicts with the generic brief, the project wins, and it must not repeat generic text), then the card.
Briefs use `./lab <cmd>` (state, card, wait) as the project's command surface; `./lab wait --match RE`
polls ntfy, and off the box takes `--url` or `NTFY_URL`.

A project that already has `.claude/agents/<role>.md` keeps working: plugin agents are namespaced, and
the project's own wins only under its own name. Switch the Lead brief to the `lab-kit:` names, then
delete the local agent files.

## Install

    /plugin marketplace add cccr/claude-plugins
    /plugin install lab-kit@cccr

Restart the session so the hooks load. A working install shows "Current state (generated at ...)"
in the first turn; `/hooks` lists both hooks.
