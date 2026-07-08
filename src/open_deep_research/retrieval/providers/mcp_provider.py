"""Broker-native MCP source-family retrieval provider."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig

from open_deep_research.evidence.schema import RetrievalResult, SearchResult
from open_deep_research.utils import load_mcp_tools


def _stringify_tool_output(output: Any) -> str:
    """Normalize MCP tool output into text suitable for evidence snippets."""

    if output is None:
        return ""
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        return "\n".join(_stringify_tool_output(item) for item in output)
    if isinstance(output, dict):
        return "\n".join(
            f"{key}: {_stringify_tool_output(value)}"
            for key, value in output.items()
        )
    content = getattr(output, "content", None)
    if content is not None:
        return _stringify_tool_output(content)
    return str(output)


async def _invoke_tool(tool: Any, query: str) -> Any:
    """Invoke an MCP tool with a few common query-shaped payloads."""

    payloads: list[Any] = [
        {"query": query},
        {"input": query},
        {"text": query},
        query,
    ]
    last_error: Exception | None = None
    for payload in payloads:
        try:
            if hasattr(tool, "ainvoke"):
                return await tool.ainvoke(payload)
            if hasattr(tool, "invoke"):
                return tool.invoke(payload)
        except Exception as exc:
            last_error = exc
            continue
    if last_error:
        raise last_error
    raise TypeError(f"MCP tool {getattr(tool, 'name', '<unnamed>')} is not invokable")


async def retrieve_mcp(
    *,
    task_id: str,
    query: str,
    max_results: int,
    config: RunnableConfig | None,
) -> RetrievalResult:
    """Retrieve evidence from configured MCP tools and normalize as SearchResult rows."""

    config = config or {"configurable": {}}
    search_errors: list[str] = []
    try:
        tools = await load_mcp_tools(config, existing_tool_names=set())
    except Exception as exc:
        tools = []
        search_errors.append(f"mcp_tools_load_failed: {exc}")

    if not tools:
        return RetrievalResult(
            task_id=task_id,
            query=query,
            provider="mcp",
            retrieval_status="failed",
            fallback_used=False,
            source_count=0,
            effective_source_count=0,
            search_errors=search_errors or ["no configured MCP tools available"],
            results=[],
        )

    results: list[SearchResult] = []
    for tool in tools[:max_results]:
        tool_name = getattr(tool, "name", "mcp_tool")
        try:
            output = await _invoke_tool(tool, query)
        except Exception as exc:
            search_errors.append(f"{tool_name}: {exc}")
            continue
        snippet = _stringify_tool_output(output).strip()
        if not snippet:
            search_errors.append(f"{tool_name}: empty MCP result")
            continue
        results.append(
            SearchResult(
                title=f"MCP tool result: {tool_name}",
                url=f"mcp://{tool_name}/{task_id}",
                snippet=snippet[:2000],
                provider="mcp",
                score=1.0,
                raw={
                    "tool_name": tool_name,
                    "query": query,
                    "output": snippet,
                },
            )
        )

    source_count = len(results)
    status = "success" if source_count else "failed"
    return RetrievalResult(
        task_id=task_id,
        query=query,
        provider="mcp",
        retrieval_status=status,
        fallback_used=False,
        source_count=source_count,
        effective_source_count=source_count,
        search_errors=search_errors,
        results=results,
    )
