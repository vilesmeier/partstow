from __future__ import annotations

import json

from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from pydantic import AnyUrl


async def mcp_client_flow(url: str, token: str, part_id: str) -> dict:
    """Drive the server with the official MCP Python SDK client."""
    async with streamablehttp_client(
        url, headers={"Authorization": f"Bearer {token}"}, timeout=20.0
    ) as (read_stream, write_stream, _get_session_id):
        async with ClientSession(read_stream, write_stream) as session:
            initialized = await session.initialize()
            tools = await session.list_tools()
            tool_names = {tool.name for tool in tools.tools}
            assert "search_parts" in tool_names
            assert not any("write" in name or "issue" in name for name in tool_names)
            called = await session.call_tool("search_parts", {"q": "MCP-CLIENT-1"})
            text = called.content[0].text
            search = json.loads(text)
            templates = await session.list_resource_templates()
            assert any(
                str(template.uriTemplate) == "partstow://parts/{part_id}"
                for template in templates.resourceTemplates
            )
            resource = await session.read_resource(AnyUrl(f"partstow://parts/{part_id}"))
            prompts = await session.list_prompts()
            prompt_names = {prompt.name for prompt in prompts.prompts}
            prompt = await session.get_prompt("compare_power_devices", {"part_ids": part_id})
            return {
                "server_name": initialized.serverInfo.name,
                "tool_count": len(tool_names),
                "search_total": search["total"],
                "resource_contains": resource.contents[0].text[:200],
                "prompt_text": " ".join(
                    getattr(message.content, "text", "") for message in prompt.messages
                ),
                "prompt_names": sorted(prompt_names),
                "search_is_error": called.isError,
            }
