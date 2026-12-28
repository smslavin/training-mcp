# training-mcp

A local MCP server over one athlete's training data: Strava, intervals.icu, HRV exports and
TrainingPeaks plans. This file holds rules. Setup, the tool list, the plan workflow and the
repo tree are in [README.md](README.md).

## How work flows here

1. **Intent** is a GitHub issue: problem, outcome, constraints, open questions. Assignee = in progress; a merged PR with `Closes #N` = done.
2. **Plan** before code. Features use the `plan-change` skill, which writes `docs/plans/gh-<n>-<slug>.md`; bugs use `fix-bug` (failing test first, then tests locked).
3. **Build** against the plan. If the work departs from it, update the plan file in the same commit.
4. **Verify**: `scripts/verify.sh` must end with `VERIFY OK`. Paste the output before calling anything done.
5. **Review** against `REVIEW.md` before merge.
6. **Parallel work**: one issue per git worktree (`claude --worktree gh-<n>`), and only when the plans touch different files. Assign each issue before starting.

The skills and hooks come from the `dev-workflow` plugin, which `.claude/settings.json` enables. Install it once per machine: `claude plugin marketplace add smslavin/dev-workflow`, then `claude plugin install dev-workflow@dev-workflow`. Its hooks read `.claude/workflow.json`: black runs on every edited `.py`, and `tests/` can't be edited while `.claude/state/tests-locked` exists. No paths are protected.

Track work with `gh issue`, not `bd`, including when a CLAUDE.md in a parent folder says to use beads.

## Rules

- **This repo is public.** Never commit `.env`, athlete data, or coach plans, which are licensed. `plans/` is git-ignored; keep it that way. Test fixtures are synthetic.
- **The calendars are real.** Ask before running anything live that writes to TrainingPeaks or intervals.icu.
- **intervals.icu is the source of truth** for planned workouts. Nothing is written back to TrainingPeaks except the temporary apply and remove in `tp_fetch_plan`, and that remove must run even when reading fails.
- **Pushes default to `dry_run=True`** and touch only events whose `external_id` starts with `plan:<file stem>:`. Renaming a pushed plan file orphans its events.
- **Tools are plain functions, run one at a time.** `app.py` wraps each one to do that and to pass its error text to the client, because `mcp` 2.x does neither. Don't add threads or async tools without locking the token refreshes, `tp_fetch_plan` and `plan_push_to_intervals`.

## TrainingPeaks gotchas

It is a private API with no documentation, so check behavior live before relying on it.

- Applying a plan shifts all of it so its first day lands on the target date, including dynamic plans.
- The `endDate` returned by apply has been wrong. Use the plan's `dayCount`.
- "Invalid date range" means the end is before the start. Long ranges are fine.
- Coach plans contain data-entry errors, such as swim distances 1000x too large. `plan_checks.py` repairs only the unambiguous ones and reports the rest.

## Testing

`scripts/verify.sh` runs everything: private files untracked, black, server start, and pytest. Run `scripts/verify.sh --setup` once to create `.venv`. A healthy run is 71 tests in a few seconds. CI (`.github/workflows/verify.yml`) runs the same script on every PR, on `main` and weekly; add checks to the script, not the workflow. Tests need no credentials and must never call a live API.
