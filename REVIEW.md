# Review instructions

Use for every change before merge (`/code-review`, or any review pass). Tag each
finding with its pass.

## Passes

- **Bugs**: logic errors, broken edge cases, date and day-offset arithmetic, unit
  conversion (meters, seconds, % of threshold), and trust in fields of the undocumented
  TrainingPeaks API.
- **Calendar safety**: the calendars are real and have no undo. Can any path leave an
  applied plan on the TrainingPeaks calendar, including when a read fails? Can a push
  change or delete an intervals.icu event this tool did not create for that plan file?
  Does writing still need an explicit `dry_run=False`? Does an empty or partial read fail
  or warn, not save a plausible-looking file?
- **Privacy**: this repo is public. Does the diff add credentials, athlete data, or coach
  plan content, in code, fixtures, docs or error messages?
- **Plan compliance**: the diff matches `docs/plans/gh-<n>-*.md` for the issue the PR
  closes: files, order, proof. Unplanned files changed, or "Proof" items not
  demonstrated, are Important.
- **Boundaries**: tests that need credentials or a live API; a CLAUDE.md or README
  statement this change made false.

## What Important means

Important: would break behavior, put a calendar or private data at risk, or contradict
the accepted plan. Everything else, including style and naming, is a Nit.

## Cap the nits

At most five nits; summarize the rest as a count.

## Do not report

Decisions CLAUDE.md lists as settled, and anything black and the checks in
`scripts/verify.sh` already enforce.
