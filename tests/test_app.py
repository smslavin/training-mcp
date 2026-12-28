import asyncio
import threading
import time

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from app import TrainingServer


@pytest.fixture
def server():
    return TrainingServer("test")


def test_calls_started_together_never_overlap(server):
    lock = threading.Lock()
    running = 0
    most_running = 0

    @server.tool()
    def slow() -> str:
        nonlocal running, most_running
        with lock:
            running += 1
            most_running = max(most_running, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        return "done"

    async def call_three():
        return await asyncio.gather(*(server.call_tool("slow", {}) for _ in range(3)))

    results = asyncio.run(call_three())

    assert [r.content[0].text for r in results] == ["done"] * 3
    assert most_running == 1


def test_error_text_reaches_the_caller(server):
    @server.tool()
    def login() -> str:
        raise RuntimeError("Copy a fresh cookie")

    with pytest.raises(ToolError, match="login: Copy a fresh cookie"):
        asyncio.run(server.call_tool("login", {}))


def test_async_tools_are_refused(server):
    async def fetch() -> str:
        return "done"

    with pytest.raises(TypeError, match="fetch"):
        server.tool()(fetch)


def test_parameters_survive_the_wrapper(server):
    @server.tool()
    def push(plan_file: str, days: int = 7) -> str:
        """Push a plan."""
        return f"{plan_file} {days}"

    [tool] = asyncio.run(server.list_tools())
    result = asyncio.run(server.call_tool("push", {"plan_file": "a.json"}))

    assert (tool.name, tool.description) == ("push", "Push a plan.")
    assert tool.input_schema["required"] == ["plan_file"]
    assert tool.input_schema["properties"] == {
        "plan_file": {"type": "string"},
        "days": {"type": "integer", "default": 7},
    }
    assert result.content[0].text == "a.json 7"
    assert push("a.json", 1) == "a.json 1"
