"""Guards against incompatible litellm/mcp version combinations.

litellm's `completion()` lazily imports its MCP gateway module whenever a
request carries `tools=` (every AI widget run does). That module imports
from the installed `mcp` package, so an `mcp` pin older than the one litellm
expects only fails at runtime, on the first tool-using request. The rest of
the suite mocks `litellm.acompletion` and never reaches that import. This
happened in v0.21.0: litellm 1.106 required `mcp.types.CacheableResult`
(mcp >= 2.2) while we pinned mcp < 2, and AI Insights stopped updating.
"""


def test_litellm_mcp_gateway_imports_with_installed_mcp():
    from litellm.responses.mcp.chat_completions_handler import acompletion_with_mcp

    assert callable(acompletion_with_mcp)
