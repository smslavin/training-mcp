# Plan: Migrate the server to mcp 2.x

Issue: #29 · Status: done · Accepted: 2026-12-28

## Intent
The server is pinned to `mcp<2`. Move it to 2.x with no change in how its tools behave: one
call at a time, readable error messages, same names, parameters and results.

## What 2.x changes here
Measured by running the current server on 1.30.0 and 2.4.1 and calling both over stdio.

| | 1.30.0 | 2.4.1, class renamed only | 2.4.1, this plan |
|---|---|---|---|
| Three calls sent together | one at a time | all three overlap | one at a time |
| A tool raises `RuntimeError("Copy a fresh cookie")` | the client sees the message | the client sees only `Error executing tool <name>` | the client sees the message |
| Tool schemas | baseline | same, minus auto-generated `title` fields | same, minus `title` fields |

The existing 67 tests pass on 2.4.1 with only the class renamed, so they catch neither
regression. The second row matters most day to day: every `raise` in this repo is a
`RuntimeError` or `ValueError`, and their text tells the model what to do next (expired
TrainingPeaks cookie, HTTP status, bad plan file).

## Files that change
- `app.py`: subclass `MCPServer` and wrap each tool as it is registered.

  ```python
  import functools
  import inspect

  from mcp.server.mcpserver import MCPServer
  from mcp.server.mcpserver.exceptions import ToolError


  class TrainingServer(MCPServer):
      """Runs tools one at a time and reports their errors in full.

      mcp 2.x runs plain functions in worker threads, where calls can overlap, and hides
      the text of any exception that is not a ToolError. Tools here share token files and
      real calendars, and their error messages say how to recover.
      """

      def add_tool(self, fn, *args, **kwargs):
          if inspect.iscoroutinefunction(fn):
              raise TypeError(f"{fn.__name__}: tools must be plain functions")

          # Async, so it runs on the event loop; fn blocks the loop until it returns.
          @functools.wraps(fn)
          async def run(*a, **kw):
              try:
                  return fn(*a, **kw)
              except Exception as e:
                  raise ToolError(str(e)) from e

          super().add_tool(run, *args, **kwargs)


  mcp = TrainingServer("training-mcp")
  ```

  `@mcp.tool()` calls `add_tool` and still returns the original function, so no router
  changes, and code that calls a tool function directly is unaffected.
- `tests/test_app.py` (new), on a `TrainingServer` with throwaway tools:
  - calls started together with `asyncio.gather` never overlap
  - a tool's `RuntimeError` text reaches the caller
  - an `async def` tool is refused
  - a tool's parameters survive the wrapper: names, types, defaults, required
- `requirements.txt`, `environment.yml`: `mcp<2` becomes `mcp>=2,<3`.
- `CLAUDE.md`: replace the "`mcp` stays below 2" rule with: tools are plain functions
  registered through `app.py`, which runs them one at a time and passes error text on; don't
  add threads or async tools without locking the token refreshes, `tp_fetch_plan` and
  `plan_push_to_intervals`. Update the test count.
- `README.md`: the `app.py` line in the tree, and a line in the setup section: after
  updating, reinstall the requirements.

## Other repos
none

## Order of work
Claude Desktop starts the server from the main checkout, using its own conda environment on
1.x. Build in a separate git worktree so that checkout stays on working code.

1. In a worktree on `chore/gh-29-mcp-2`, change the two pins and only rename the class in
   `app.py`. Add `tests/test_app.py` and confirm the overlap and error-text tests fail.
2. Add the wrapper. Confirm they pass.
3. Update `CLAUDE.md` and `README.md`. Run `scripts/verify.sh --setup`, then
   `scripts/verify.sh`.
4. Repeat the stdio comparison of 1.x and 2.x: tool names, schemas, error text, overlap.
5. Open a draft PR with `Closes #29`.
6. After the merge, together: pull `main` in the main checkout, reinstall the requirements in
   the `training-mcp` conda environment, and restart Claude Desktop. Then make one read-only
   call per service: Strava, intervals.icu, HRV, and `tp_list_plans`. No fetch or push, since
   those write to real calendars.

## Risks
- **Code and environment out of step.** The new `app.py` fails to import on 1.x, and the old
  one fails on 2.x. Step 6 changes both together; the README line covers other users. To roll
  back, check out the previous commit and reinstall its requirements.
- **A long call blocks the server**, including pings, as it does today on 1.x.
- **Wrapped tools lose their signature.** The new test and the comparison in step 4 check it.
- **Two server processes.** Two MCP clients can each start one, and nothing serializes calls
  between them. This is already true on 1.x and is not addressed here.
- **Error text can contain local paths or API responses**, exactly as on 1.x. The server runs
  locally for one user.
- **2.x keeps moving.** The `<3` cap limits this, and the weekly CI run installs the newest 2.x.

## Rejected alternatives
- **Worker threads with one lock**: keeps pings answered during long calls, but adds
  cancellation and shutdown cases in the middle of a TrainingPeaks apply and remove.
- **Let read-only tools overlap, and lock the rest**: faster for parallel reads, but any read
  can trigger a token refresh, so the clients need their own locking. Worth its own issue if
  speed becomes a problem.
- **Raise `ToolError` in every tool**: 26 raise sites plus every `httpx` and file error, and
  one missed site hides its message again.
- **`async def` on all 66 tools**: a large diff, a direct call would return a coroutine, and
  error text would still be hidden.
- **Stay on 1.x**: safe for now, since it still gets critical fixes. It only delays the work.

## Proof
- `tests/test_app.py`: the overlap and error-text tests fail with only the class renamed and
  pass with the wrapper.
- The stdio comparison shows the same 66 tools, with schemas equal apart from `title`.
- `scripts/verify.sh` ends with `VERIFY OK` after a fresh `--setup`, and `verify` passes on the PR.
- `git grep -nE "FastMCP|mcp<2"` finds matches only in `docs/plans/`.
- After the merge, one read-only call per service works from Claude Desktop.

## Changes during build
- None. With only the class renamed, three of the four new tests failed (overlap, error text,
  async tool refused); all pass with the wrapper. Over stdio, 1.30.0 and 2.4.1 list the same
  66 tools with equal schemas apart from `title`. Step 6 (the Claude Desktop switchover)
  happens after the merge.
