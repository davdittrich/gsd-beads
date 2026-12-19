---
name: gsd-beads-sync
description: "Use after a gsd PLAN.md is written (plan:post), or when asked to sync a plan's tasks into beads (bd) issues under a phase epic, binding identity via <beads-id>"
argument-hint: "[phase directory or number]"
allowed-tools:
  - Read
  - Bash
---

Display `GSD > BEADS SYNC` before any tool call.

Phase: the workflow's `PHASE_DIR` (`phase_dir`), else `$ARGUMENTS`. `sync.py` checks `beads.enabled` and `bd` itself: when either is off it prints one skip
line, notes a `bd` failure in the scope's `STATE.md` under `### Blockers/Concerns`, and exits 0.
This step is `onError: skip`: sync never fails a phase.

## Step 1 -- Sync dispatch

One Bash call, passing the phase:

```bash
_B="${GSD_HOME:-${HOME:-}}"
case "$_B" in /?*) ;; *) echo "gsd-beads: no absolute GSD_HOME or HOME; refusing to resolve sync.py" >&2; exit 1;; esac
_G="$_B/.gsd/capabilities/beads"
_P="${CLAUDE_PLUGIN_ROOT:+$CLAUDE_PLUGIN_ROOT/scripts/sync.py}"; case "$_P" in /?*) ;; *) _P= ;; esac
if [ -e "$_G/capability.json" ] || [ -L "$_G/capability.json" ]; then SYNC_PY="$_G/scripts/sync.py"
elif [ -f "$_P" ]; then SYNC_PY="$_P"
else SYNC_PY=; fi
if [ ! -f "$SYNC_PY" ]; then
  echo "gsd-beads: sync.py not found in global or plugin roots" >&2
  exit 1
fi
python3 -I "$SYNC_PY" create-issues <phase directory>
```

It syncs every live plan in gsd-core wave order and never strips a task body; superseded plans
are skipped. `create-issues <PLAN.md path>` syncs one plan by hand and strips per
`beads.sync_mode`.

For each plan the script parses every `<task>` block in the plan, verifies every existing `<beads-id>` before any
create, resolves or creates one phase epic, and resolves or creates one issue per task.
`<beads-id>` is authoritative: a renamed task keeps its issue, and a title never identifies one.
The script rewrites the plan with the resolved `beads_epic` and each missing `<beads-id>`; exact
`auto` and `tracer` tasks also gain `tracker-id="beads:<id>"`. Every other task keeps its bytes
apart from the inserted `<beads-id>`.

Omit `<beads-id>` entirely from a task not yet bound to an issue. A placeholder such as `TBD` is
not an identity: one shaped like a bd id (lowercase, hyphenated, e.g. `gsd-beads-xy2`) reads as a
deleted issue, so sync reports a divergence and creates nothing for that task.

## Step 2 -- Report

Print each summary line `sync.py` printed: `Synced <n> issue(s) -> epic <id>` or the skip
notice (`bd unavailable -- sync skipped`, or ``beads enabled but no bd workspace, and auto `bd init` did not succeed -- sync skipped; run `bd init` ``).
`<n>` counts newly created issues only, so a re-run of a
fully synced plan legitimately prints `Synced 0 issue(s)`.

When every task's stored `<beads-id>` diverged from bd, `sync.py` also prints
`beads-sync: 0 of <n> task(s) bound`. Stop and investigate that line before proceeding: no issue
exists for this phase.
