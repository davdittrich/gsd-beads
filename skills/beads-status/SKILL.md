---
name: gsd-beads-status
description: "Use when a gsd lifecycle point dispatches beads (execute:wave:pre, execute:wave:post, verify:post, ship:pre), or when asked for a phase's plan-task to bd-issue status report with orphans on both sides"
argument-hint: "<phase directory or number> [plan id...]"
allowed-tools:
  - Read
  - Bash
---

Display `GSD > BEADS STATUS` before any tool call.

Phase: the workflow's `PHASE_DIR` (`phase_dir`), else `$ARGUMENTS`. Every `<phase directory>` below is that phase. `sync.py` checks `beads.enabled` itself
and prints one skip line when it is off. Every point is `onError: skip`: a failure here never fails
the phase.

## Step 1 -- Pick the branch

Run exactly the branch for the dispatching point, then stop. The branches are not interchangeable:
closing at `execute:wave:pre` closes issues before the wave's work exists, and `verify:post` carries
no plan ids.

| Point | Branch |
|---|---|
| `execute:wave:pre`, before any executor `Agent()` spawns | Step 2a |
| `execute:wave:post`, after every plan in the wave merged | Step 2f, then Step 3 |
| `verify:post`, once per phase | Step 2b |
| `ship:pre`, once per phase | Step 2c |
| none (a direct `/gsd-beads-status [phase]` call) | Step 2e |

## Step 2a -- execute:wave:pre: compose the wave-status block

One Bash call, passing the phase and the workflow's whole `WAVE_PLAN_IDS` list:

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
python3 -I "$SYNC_PY" wave-status-block <phase directory> <plan id> [<plan id> ...]
```

It regenerates `BEADS.md` from live `bd` (a hand edit is overwritten, never merged) and prints a
`<beads_status>` block naming this wave's synced issues (id, title, status), or `no synced issues
for this wave`.

Paste that block verbatim into **every** executor `Agent()` call's `prompt=` string for this wave
before spawning any executor. Manifest-level fragments do not reach a spawned `Agent()` prompt, so
this paste is your own next action. Done when each executor prompt contains the block.

## Step 2b -- verify:post: regenerate BEADS.md

One Bash call, passing only the phase directory:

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
python3 -I "$SYNC_PY" regenerate-beads-md <phase directory>
```

It rewrites `BEADS.md` from live `bd` state, recomputing `blocking_open` and `diverged` for
`ship:pre`'s gate, prints no block, and changes nothing in `bd`. Report its stdout.

## Step 2c -- ship:pre: re-check live state, record an override

The ship gate already reads the `verify:post` snapshot of `BEADS.md`; issues opened since then are
unseen. First read `beads.legacy_phases` (`gsd_run query config-get beads.legacy_phases --default '[]'`). A phase listed there is
exempt: print nothing and stop. For any other phase, run Step 2b's command, which regenerates
`BEADS.md` from live `bd`. Then read
`{padded_phase}-BEADS.md`'s `blocking_open` and `diverged` frontmatter and `beads.ship_gate`
(`gsd_run query config-get beads.ship_gate --default true`). A field counts as nonzero when it is not `0` (`unknown` counts).

- `beads.ship_gate` is not `false` and a field is nonzero: print `SHIP BLOCKED: beads reports
  blocking_open=<n> diverged=<n> since the gate read BEADS.md. Do not push or create a PR; resolve
  them and rerun the ship.` Then stop. If HEAD is already pushed, the notice is advisory.
- `beads.ship_gate` is `false` and a field is nonzero: run the call below and report its summary
  (the git trailer, and the bd comment outcome or skip notice).
- Otherwise print nothing.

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
python3 -I "$SYNC_PY" ship-override <phase directory>
```

## Step 2e -- bare invocation: on-demand status

Pass `$ARGUMENTS` through as the phase.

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
python3 -I "$SYNC_PY" status <phase directory>
```

Print stdout verbatim, including both orphan sections ("Issues with no matching plan task" and
"Plan tasks with no bd issue"). Print it and stop: this branch only reads `bd`.

## Step 2f -- execute:wave:post: close completed plans' issues

One Bash call, passing only the phase. It closes the open issues of every completed plan in the
phase. A wave whose dispatch was skipped gets its issues closed at the next dispatch.

A plan counts as done when gsd-core pairs its `SUMMARY.md` with this plan alone and that file's
top-level frontmatter `status` is `complete` or absent. Any other value, `halted`, `blocked` and
`incomplete` included, leaves the plan open. A superseded plan is never complete: a human closes its issues.
Tasks without a `<beads-id>` are skipped without error.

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
python3 -I "$SYNC_PY" reconcile-stale-closed <phase directory>
```

`close-wave <phase directory> <plan id> [<plan id> ...]` is the manual form for named plans.
Both take the `<beads-id>` of every task in a complete plan, skip issues already closed, and
close the rest in one `bd close` call. On a `bd` failure (absent, failing or locked) `sync.py`
prints one notice, appends to the scope's `STATE.md` under
`### Blockers/Concerns`, and exits 0.

### `resolves_issues:` -- closing a standalone issue

A bd issue filed independently of any task has no `<beads-id>` link, so the close paths above never
reach it. List its id in the **frontmatter** of the completed plan's `SUMMARY.md`:

```yaml
resolves_issues: ["gsd-beads-he1"]
```

or

```yaml
resolves_issues:
  - "gsd-beads-he1"
```

`reconcile-stale-closed` adds every listed id to its candidates and closes those still open,
printing the marker-closed and rejected-entry counts on one line. Only the frontmatter is searched:
an id that appears in SUMMARY.md body prose never closes anything, so a phase that merely mentions
a newly filed follow-up cannot close it. A listed id may be any open bd issue, not only this phase's; ids are syntax-checked only. An unknown or already-closed id is a silent no-op.

## Step 3 -- Report

Print the one-line summary `sync.py` printed: `Closed <n> issue(s) across <m> plan(s) ...`, or
the skip notice (`bd unavailable -- sync skipped`, or ``beads enabled but no bd workspace, and auto `bd init` did not succeed -- sync skipped; run `bd init` ``).
