# Plan: Run scripts/verify.sh in GitHub Actions on every PR

Issue: #26 · Status: done · Accepted: 2026-12-28

## Intent
`scripts/verify.sh` runs only when someone remembers it, so a PR can merge with failing
tests or a broken install. Run it on every PR and every push to `main`, with the result
shown on the PR.

## Files that change
- `.github/workflows/verify.yml` (new): one workflow, one job named `verify`.

  ```yaml
  name: Verify

  on:
    pull_request:
    push:
      branches: [main]
    schedule:
      - cron: "17 9 * * 1"  # Mondays: catch dependency releases that break a fresh install
    workflow_dispatch:

  permissions:
    contents: read

  jobs:
    verify:
      runs-on: ubuntu-latest
      timeout-minutes: 10
      steps:
        - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
          with:
            persist-credentials: false
        - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951  # v10.4.2
        - run: scripts/verify.sh --setup
        - run: scripts/verify.sh
  ```

- `scripts/verify.sh`: header comment says CI runs this script, in place of "There is no CI".
- `CLAUDE.md`, Testing section: replace "There is no CI, so nothing else will catch a
  failure" with: CI (`.github/workflows/verify.yml`) runs the same script on every PR, on
  `main` and weekly; add checks to the script, not the workflow.

`uv` downloads Python 3.11 itself when the runner lacks it, so there is no Python setup step.

## Other repos
none

## Order of work
1. Add the workflow and update the two docs on `chore/gh-26-ci-verify`. Run `scripts/verify.sh`.
2. Open a draft PR with `Closes #26`. Confirm the `verify` check passes on it.
3. Prove it can fail: from that branch, open a throwaway draft PR with one unformatted
   `.py` file. Confirm the check fails at the black step, then close the PR and delete
   its branch.
4. After the merge, confirm the run on `main` passes. Then add a ruleset for `main` that
   requires the `verify` check. This is a GitHub setting, not a file, so ask before
   changing it.

## Risks
- **A dependency release turns an unrelated PR red.** Only `black` is pinned exactly. The
  weekly run should find most of these first; the fix is a pin in its own PR.
- **Linux behaves differently from the Mac.** CI is the first Linux run of these tests.
  Step 2 shows any difference before the merge.
- **The required check locks out direct pushes to `main`.** Work already goes through PRs.
  The repo owner can edit or disable the ruleset if CI itself is down.
- **Schedules stop quietly.** GitHub disables scheduled workflows in a public repo after
  60 days without activity. PR runs are not affected.
- **Untrusted PRs.** The repo is public, so forks can open PRs. The workflow uses
  `pull_request` (never `pull_request_target`), no secrets and a read-only token.

## Rejected alternatives
- Repeating black and pytest as workflow steps: they would drift from the script.
- Version tags for the actions: tags can be moved, and `setup-uv` has no `v10` tag. Commit
  SHAs need a manual bump now and then.
- A lock file for all dependencies: it would stop surprise breaks, but it changes how the
  repo is installed. Worth its own issue if the weekly run fails often.
- A matrix of Python versions or operating systems: the server runs on one Mac with 3.11.

## Proof
- The `verify` check passes on the PR, and its log ends with `VERIFY OK`.
- The `verify` check fails on the throwaway PR with the unformatted file.
- After the merge, the run on `main` passes.
- `grep -rn "no CI" CLAUDE.md scripts` finds nothing.
- `scripts/verify.sh` ends with `VERIFY OK`.

Checked while planning: in a fresh clone with no `.env` and an empty environment, setup and
verify pass on macOS in about 7 seconds.

## Changes during build
- None. PR checks proven: `verify` passed on #27 and failed on the throwaway #28 at the black
  step. Step 4 (the run on `main`, then the ruleset) happens after the merge.
