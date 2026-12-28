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
