"""Web calls must have arguments and repeated failures must terminate."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from pi.context_management import ContextManagedLLM, web_calls_in_latest_turn
from pi.mcp_servers.onit_tools_mcp_server import server


@pytest.mark.asyncio
async def test_web_tool_schemas_require_input():
    tools = {tool.name: tool for tool in await server.list_tools()}
    assert "query" in tools["search"].input_schema["required"]
    assert "url" in tools["fetch_content"].input_schema["required"]


def test_web_calls_reset_on_next_user_turn():
    call = {"role": "assistant", "tool_calls": [{"function": {"name": "search"}}]}
    assert web_calls_in_latest_turn([{"role": "user"}, call, call]) == 2
    assert web_calls_in_latest_turn([call, {"role": "user"}]) == 0


@pytest.mark.asyncio
async def test_limit_disables_tools_for_one_completion_and_restores_choice():
    call = {"role": "assistant", "tool_calls": [{"function": {"name": "fetch_content"}}]}
    messages = [{"role": "user", "content": "question"}] + [call] * 4
    class Context:
        tool_choice = "auto"
        def get_messages(self): return messages
        def set_tool_choice(self, choice): self.tool_choice = choice
        def set_messages(self, value): raise AssertionError("no trim expected")
    context = Context()
    llm = object.__new__(ContextManagedLLM)
    llm._context_timing = SimpleNamespace(record=lambda *a, **k: None)
    llm._history_chars = 24000
    async def completion(_self, ctx):
        assert ctx.tool_choice == "none"
        return "answer"
    with patch("pi.context_management.OpenAILLMService.get_chat_completions", new=completion):
        assert await llm.get_chat_completions(context) == "answer"
    assert context.tool_choice == "auto"
