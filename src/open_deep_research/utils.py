"""Utility functions and helpers for the Deep Research agent."""

import asyncio
import json
import logging
import os
import re
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

import aiohttp
import httpx
from duckduckgo_search import DDGS
from duckduckgo_search.exceptions import DuckDuckGoSearchException
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    MessageLikeRepresentation,
    filter_messages,
    get_buffer_string,
    message_to_dict,
)
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import (
    BaseTool,
    InjectedToolArg,
    StructuredTool,
    ToolException,
    tool,
)
from langchain_deepseek import ChatDeepSeek
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.config import get_store
from mcp import McpError

from open_deep_research.configuration import Configuration, SearchAPI
from open_deep_research.prompts import summarize_webpage_prompt
from open_deep_research.state import ResearchComplete, Summary


class ReasoningAwareChatDeepSeek(ChatDeepSeek):
    """DeepSeek adapter that replays reasoning_content in multi-turn calls.

    DeepSeek thinking models require the previous assistant reasoning trace to be
    passed back on subsequent turns. LangChain stores it in
    AIMessage.additional_kwargs["reasoning_content"], but the default payload
    conversion drops it. This adapter restores the field before the request is sent.
    """

    def _get_request_payload(
        self,
        input_,
        *,
        stop=None,
        **kwargs,
    ) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        messages = self._convert_input(input_).to_messages()

        for original_message, payload_message in zip(messages, payload.get("messages", []), strict=False):
            if (
                isinstance(original_message, AIMessage)
                and payload_message.get("role") == "assistant"
            ):
                reasoning_content = original_message.additional_kwargs.get("reasoning_content")
                if reasoning_content:
                    payload_message["reasoning_content"] = reasoning_content

        return payload


def build_chat_model(
    model_name: str,
    max_tokens: int,
    api_key: str | None,
    tags: list[str] | None = None,
) -> BaseChatModel:
    """Build a provider-compatible chat model instance."""
    if model_name.lower().startswith("deepseek:"):
        return ReasoningAwareChatDeepSeek(
            model=model_name.split(":", 1)[1],
            max_tokens=max_tokens,
            api_key=api_key,
            tags=tags,
        )

    return init_chat_model(
        model=model_name,
        max_tokens=max_tokens,
        api_key=api_key,
        tags=tags,
    )


def extract_model_usage(message: Any) -> dict[str, int | None]:
    """Extract provider token usage from a LangChain message when available."""

    def _int_or_none(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    usage_metadata = getattr(message, "usage_metadata", None) or {}
    response_metadata = getattr(message, "response_metadata", None) or {}
    token_usage = (
        response_metadata.get("token_usage")
        or response_metadata.get("usage")
        or response_metadata.get("usage_metadata")
        or {}
    )
    input_tokens = (
        usage_metadata.get("input_tokens")
        or usage_metadata.get("prompt_tokens")
        or token_usage.get("input_tokens")
        or token_usage.get("prompt_tokens")
    )
    output_tokens = (
        usage_metadata.get("output_tokens")
        or usage_metadata.get("completion_tokens")
        or token_usage.get("output_tokens")
        or token_usage.get("completion_tokens")
    )
    total_tokens = (
        usage_metadata.get("total_tokens")
        or token_usage.get("total_tokens")
        or token_usage.get("total")
    )
    input_token_count = _int_or_none(input_tokens)
    output_token_count = _int_or_none(output_tokens)
    total_token_count = _int_or_none(total_tokens)
    if total_token_count is None and (
        input_token_count is not None or output_token_count is not None
    ):
        total_token_count = (input_token_count or 0) + (output_token_count or 0)
    return {
        "input_tokens": input_token_count,
        "output_tokens": output_token_count,
        "total_tokens": total_token_count,
    }


def build_model_usage_trace(
    *,
    model_name: str,
    call_type: str,
    message: Any,
    max_tokens: int | None = None,
) -> dict[str, Any]:
    """Build a small trace payload for provider usage/cost auditing."""

    usage = extract_model_usage(message)
    usage_available = any(value is not None for value in usage.values())
    return {
        "schema_version": "model_usage_trace_v1",
        "calls": [
            {
                "call_type": call_type,
                "model": model_name,
                "max_tokens": max_tokens,
                "usage_available": usage_available,
                **usage,
            }
        ],
        "totals": {
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "total_tokens": usage["total_tokens"],
            "usage_available": usage_available,
        },
        "cost": {
            "status": "token_usage_recorded_no_price"
            if usage_available
            else "usage_not_reported_by_provider",
            "estimated_cost_usd": None,
            "note": (
                "Token usage is captured from provider metadata when available. "
                "Dollar cost is not estimated because provider pricing changes "
                "outside this repository."
            ),
        },
    }


def write_model_usage_trace(payload: dict[str, Any], output_path: str | Path) -> Path:
    """Persist model usage trace for run-level cost auditing."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path

##########################
# Tavily Search Tool Utils
##########################

async def _search_as_formatted_text(
    queries: list[str],
    max_results: int,
    config: RunnableConfig | None = None,
) -> str:
    """Execute queries through unified SearchClient, return formatted string."""
    from open_deep_research.search import SearchClient, SearchRequest
    from open_deep_research.search.errors import (
        SearchProviderChainError as _SearchProviderChainError,
    )

    chain_raw = os.getenv("SEARCH_PROVIDER_CHAIN", "").strip()
    if chain_raw:
        names = [n.strip() for n in chain_raw.split(",") if n.strip()]
    else:
        names = [os.getenv("SEARCH_API", "serper").strip()]

    import importlib
    chain_mod = importlib.import_module("open_deep_research.search.chain")
    registry_mod = importlib.import_module("open_deep_research.search.registry")
    client = SearchClient(
        chain_mod.SearchProviderChain(
            [registry_mod.create_provider(name) for name in names]
        )
    )

    all_results: list[dict] = []
    for query in queries:
        try:
            response = await client.search(
                SearchRequest(query=query, max_results=max_results)
            )
            for item in response.results:
                all_results.append({
                    "title": item.title, "url": item.url,
                    "snippet": item.snippet or "", "query": query,
                })
        except _SearchProviderChainError:
            continue

    unique: dict[str, dict] = {}
    for r in all_results:
        url = r["url"]
        if url and url not in unique:
            unique[url] = r

    if not unique:
        return "No search results found. All configured providers failed."

    formatted = "Search results: \n\n"
    for i, result in enumerate(unique.values(), start=1):
        formatted += f"\n\n--- SOURCE {i}: {result['title']} ---\n"
        formatted += f"Query: {result['query']}\nURL: {result['url']}\n\n"
        formatted += f"SNIPPET:\n{result['snippet']}\n\n"
        formatted += "\n\n" + "-" * 80 + "\n"
    return formatted


TAVILY_SEARCH_DESCRIPTION = (
    "A search engine optimized for comprehensive, accurate, and trusted results. "
    "Useful for when you need to answer questions about current events."
)
@tool("web_search", description=TAVILY_SEARCH_DESCRIPTION)
async def tavily_search(
    queries: list[str],
    max_results: Annotated[int, InjectedToolArg] = 5,
    topic: Annotated[Literal["general", "news", "finance"], InjectedToolArg] = "general",
    config: RunnableConfig = None
) -> str:
    """Fetch and summarize search results from Tavily search API.

    Args:
        queries: List of search queries to execute
        max_results: Maximum number of results to return per query
        topic: Topic filter for search results (general, news, or finance)
        config: Runtime configuration for API keys and model settings

    Returns:
        Formatted string containing summarized search results
    """
    # Step 1: Execute search queries asynchronously
    search_results = await tavily_search_async(
        queries,
        max_results=max_results,
        topic=topic,
        include_raw_content=True,
        config=config
    )
    
    # Step 2: Deduplicate results by URL to avoid processing the same content multiple times
    unique_results = {}
    for response in search_results:
        for result in response['results']:
            url = result['url']
            if url not in unique_results:
                unique_results[url] = {**result, "query": response['query']}
    
    # Step 3: Set up the summarization model with configuration
    configurable = Configuration.from_runnable_config(config)
    
    # Character limit to stay within model token limits (configurable)
    max_char_to_include = configurable.max_content_length
    
    # Initialize summarization model with retry logic
    model_api_key = get_api_key_for_model(configurable.summarization_model, config)
    summarization_model = init_chat_model(
        model=configurable.summarization_model,
        max_tokens=configurable.summarization_model_max_tokens,
        api_key=model_api_key,
        tags=["langsmith:nostream"]
    ).with_structured_output(
        Summary,
        **get_structured_output_kwargs(configurable.summarization_model),
    ).with_retry(
        stop_after_attempt=configurable.max_structured_output_retries
    )
    
    # Step 4: Create summarization tasks (skip empty content)
    async def noop():
        """No-op function for results without raw content."""
        return None
    
    summarization_tasks = [
        noop() if not result.get("raw_content") 
        else summarize_webpage(
            summarization_model,
            result['raw_content'][:max_char_to_include],
            model_name=configurable.summarization_model,
            timeout_seconds=configurable.summarization_timeout_seconds,
        )
        for result in unique_results.values()
    ]
    
    # Step 5: Execute all summarization tasks in parallel
    summaries = await asyncio.gather(*summarization_tasks)
    
    # Step 6: Combine results with their summaries
    summarized_results = {
        url: {
            'title': result['title'], 
            'content': result['content'] if summary is None else summary
        }
        for url, result, summary in zip(
            unique_results.keys(), 
            unique_results.values(), 
            summaries, strict=False
        )
    }
    
    # Step 7: Format the final output
    if not summarized_results:
        return "No valid search results found. Please try different search queries or use a different search API."
    
    formatted_output = "Search results: \n\n"
    for i, (url, result) in enumerate(summarized_results.items()):
        formatted_output += f"\n\n--- SOURCE {i+1}: {result['title']} ---\n"
        formatted_output += f"URL: {url}\n\n"
        formatted_output += f"SUMMARY:\n{result['content']}\n\n"
        formatted_output += "\n\n" + "-" * 80 + "\n"
    
    return formatted_output


DUCKDUCKGO_SEARCH_DESCRIPTION = (
    "DuckDuckGo web search for finding recent or general web information without an API key. "
    "Useful for broad web research and source discovery."
)


@tool("web_search", description=DUCKDUCKGO_SEARCH_DESCRIPTION)
async def duckduckgo_search(
    queries: list[str],
    max_results: Annotated[int, InjectedToolArg] = 5,
    region: Annotated[str, InjectedToolArg] = "wt-wt",
    safesearch: Annotated[Literal["on", "moderate", "off"], InjectedToolArg] = "moderate",
) -> str:
    """Fetch search results from DuckDuckGo and format them for the researcher.

    Args:
        queries: List of search queries to execute
        max_results: Maximum number of results to return per query
        region: DuckDuckGo region identifier
        safesearch: DuckDuckGo safe search level

    Returns:
        Formatted string containing DuckDuckGo search results
    """

    def _search(query: str) -> list[dict[str, str]]:
        last_error: Exception | None = None
        for backend in ("lite", "html", "auto"):
            try:
                with DDGS() as ddgs:
                    return ddgs.text(
                        keywords=query,
                        region=region,
                        safesearch=safesearch,
                        backend=backend,
                        max_results=max_results,
                    )
            except DuckDuckGoSearchException as exc:
                last_error = exc
                continue
        if last_error:
            raise last_error
        return []

    search_batches = await asyncio.gather(
        *[asyncio.to_thread(_search, query) for query in queries],
        return_exceptions=True,
    )

    unique_results: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for query, results in zip(queries, search_batches, strict=False):
        if isinstance(results, Exception):
            errors.append(f"{query}: {results}")
            continue
        for result in results or []:
            url = result.get("href")
            if not url or url in unique_results:
                continue
            unique_results[url] = {
                "query": query,
                "title": result.get("title", "Untitled result"),
                "body": result.get("body", ""),
                "url": url,
            }

    if not unique_results:
        if errors:
            return (
                "DuckDuckGo search did not return usable results. "
                "This can happen when DuckDuckGo rate-limits automated requests.\n\n"
                "Errors:\n- " + "\n- ".join(errors)
            )
        return "No valid DuckDuckGo search results found. Please try different search queries."

    formatted_output = "Search results: \n\n"
    for i, result in enumerate(unique_results.values(), start=1):
        formatted_output += f"\n\n--- SOURCE {i}: {result['title']} ---\n"
        formatted_output += f"Query: {result['query']}\n"
        formatted_output += f"URL: {result['url']}\n\n"
        formatted_output += f"SNIPPET:\n{result['body']}\n\n"
        formatted_output += "\n\n" + "-" * 80 + "\n"

    return formatted_output


##########################
# Serper Search Tool Utils
##########################
SERPER_SEARCH_DESCRIPTION = (
    "Google Search via Serper API. Returns organic search results. "
    "Useful for comprehensive web research with high-quality results."
)
@tool("web_search", description=SERPER_SEARCH_DESCRIPTION)
async def serper_search(
    queries: list[str],
    max_results: Annotated[int, InjectedToolArg] = 5,
    config: RunnableConfig = None,
) -> str:
    """Search via unified provider chain. All routing handled by SearchClient."""
    return await _search_as_formatted_text(queries, max_results, config)


async def get_serper_api_key(config: RunnableConfig | None = None):
    """Get Serper API key from environment or config."""
    should_get_from_config = os.getenv("GET_API_KEYS_FROM_CONFIG", "false")
    if should_get_from_config.lower() == "true" and config is not None:
        api_keys = config.get("configurable", {}).get("apiKeys", {})
        if api_keys:
            return api_keys.get("SERPER_API_KEY")
    return os.getenv("SERPER_API_KEY")


async def tavily_search_async(
    search_queries, 
    max_results: int = 5, 
    topic: Literal["general", "news", "finance"] = "general", 
    include_raw_content: bool = True, 
    config: RunnableConfig = None
):
    """Execute multiple Tavily search queries asynchronously.
    
    Args:
        search_queries: List of search query strings to execute
        max_results: Maximum number of results per query
        topic: Topic category for filtering results
        include_raw_content: Whether to include full webpage content
        config: Runtime configuration for API key access
        
    Returns:
        List of search result dictionaries from Tavily API
    """
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {get_tavily_api_key(config)}",
    }

    async def _search(client: httpx.AsyncClient, query: str) -> dict[str, Any]:
        response = await client.post(
            "/search",
            json={
                "query": query,
                "max_results": max_results,
                "include_raw_content": include_raw_content,
                "topic": topic,
            },
            timeout=60,
        )
        response.raise_for_status()
        return response.json()
    
    # Execute all search queries in parallel and return results
    async with httpx.AsyncClient(
        base_url="https://api.tavily.com",
        headers=headers,
    ) as client:
        search_results = await asyncio.gather(
            *[_search(client, query) for query in search_queries]
        )
    return search_results

async def summarize_webpage(
    model: BaseChatModel,
    webpage_content: str,
    *,
    model_name: str,
    timeout_seconds: int = 60,
) -> str:
    """Summarize webpage content using AI model with timeout protection.
    
    Args:
        model: The chat model configured for summarization
        webpage_content: Raw webpage content to be summarized
        
    Returns:
        Formatted summary with key excerpts, or original content if summarization fails
    """
    try:
        # Create prompt with current date context
        prompt_content = summarize_webpage_prompt.format(
            webpage_content=webpage_content, 
            date=get_today_str()
        )
        
        # Execute summarization with timeout to prevent hanging
        summary = await asyncio.wait_for(
            model.ainvoke(
                prepare_structured_output_messages(
                    model_name,
                    [HumanMessage(content=prompt_content)],
                )
            ),
            timeout=float(timeout_seconds),
        )
        
        # Format the summary with structured sections
        formatted_summary = (
            f"<summary>\n{summary.summary}\n</summary>\n\n"
            f"<key_excerpts>\n{summary.key_excerpts}\n</key_excerpts>"
        )
        
        return formatted_summary
        
    except TimeoutError:
        # Timeout during summarization - return original content
        logging.warning(
            "Summarization timed out after %s seconds, returning original content",
            timeout_seconds,
        )
        return webpage_content
    except Exception as e:
        # Other errors during summarization - log and return original content
        logging.warning(f"Summarization failed with error: {str(e)}, returning original content")
        return webpage_content

##########################
# Reflection Tool Utils
##########################

@tool(description="Strategic reflection tool for research planning")
def think_tool(reflection: str) -> str:
    """Tool for strategic reflection on research progress and decision-making.

    Use this tool after each search to analyze results and plan next steps systematically.
    This creates a deliberate pause in the research workflow for quality decision-making.

    When to use:
    - After receiving search results: What key information did I find?
    - Before deciding next steps: Do I have enough to answer comprehensively?
    - When assessing research gaps: What specific information am I still missing?
    - Before concluding research: Can I provide a complete answer now?

    Reflection should address:
    1. Analysis of current findings - What concrete information have I gathered?
    2. Gap assessment - What crucial information is still missing?
    3. Quality evaluation - Do I have sufficient evidence/examples for a good answer?
    4. Strategic decision - Should I continue searching or provide my answer?

    Args:
        reflection: Your detailed reflection on research progress, findings, gaps, and next steps

    Returns:
        Confirmation that reflection was recorded for decision-making
    """
    return f"Reflection recorded: {reflection}"

##########################
# MCP Utils
##########################

async def get_mcp_access_token(
    supabase_token: str,
    base_mcp_url: str,
) -> dict[str, Any] | None:
    """Exchange Supabase token for MCP access token using OAuth token exchange.
    
    Args:
        supabase_token: Valid Supabase authentication token
        base_mcp_url: Base URL of the MCP server
        
    Returns:
        Token data dictionary if successful, None if failed
    """
    try:
        # Prepare OAuth token exchange request data
        form_data = {
            "client_id": "mcp_default",
            "subject_token": supabase_token,
            "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
            "resource": base_mcp_url.rstrip("/") + "/mcp",
            "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        }
        
        # Execute token exchange request
        async with aiohttp.ClientSession() as session:
            token_url = base_mcp_url.rstrip("/") + "/oauth/token"
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            
            async with session.post(token_url, headers=headers, data=form_data) as response:
                if response.status == 200:
                    # Successfully obtained token
                    token_data = await response.json()
                    return token_data
                else:
                    # Log error details for debugging
                    response_text = await response.text()
                    logging.error(f"Token exchange failed: {response_text}")
                    
    except Exception as e:
        logging.error(f"Error during token exchange: {e}")
    
    return None

async def get_tokens(config: RunnableConfig):
    """Retrieve stored authentication tokens with expiration validation.
    
    Args:
        config: Runtime configuration containing thread and user identifiers
        
    Returns:
        Token dictionary if valid and not expired, None otherwise
    """
    store = get_store()
    
    # Extract required identifiers from config
    thread_id = config.get("configurable", {}).get("thread_id")
    if not thread_id:
        return None
        
    user_id = config.get("metadata", {}).get("owner")
    if not user_id:
        return None
    
    # Retrieve stored tokens
    tokens = await store.aget((user_id, "tokens"), "data")
    if not tokens:
        return None
    
    # Check token expiration
    expires_in = tokens.value.get("expires_in")  # seconds until expiration
    created_at = tokens.created_at  # datetime of token creation
    current_time = datetime.now(UTC)
    expiration_time = created_at + timedelta(seconds=expires_in)
    
    if current_time > expiration_time:
        # Token expired, clean up and return None
        await store.adelete((user_id, "tokens"), "data")
        return None

    return tokens.value

async def set_tokens(config: RunnableConfig, tokens: dict[str, Any]):
    """Store authentication tokens in the configuration store.
    
    Args:
        config: Runtime configuration containing thread and user identifiers
        tokens: Token dictionary to store
    """
    store = get_store()
    
    # Extract required identifiers from config
    thread_id = config.get("configurable", {}).get("thread_id")
    if not thread_id:
        return
        
    user_id = config.get("metadata", {}).get("owner")
    if not user_id:
        return
    
    # Store the tokens
    await store.aput((user_id, "tokens"), "data", tokens)

async def fetch_tokens(config: RunnableConfig) -> dict[str, Any]:
    """Fetch and refresh MCP tokens, obtaining new ones if needed.
    
    Args:
        config: Runtime configuration with authentication details
        
    Returns:
        Valid token dictionary, or None if unable to obtain tokens
    """
    # Try to get existing valid tokens first
    current_tokens = await get_tokens(config)
    if current_tokens:
        return current_tokens
    
    # Extract Supabase token for new token exchange
    supabase_token = config.get("configurable", {}).get("x-supabase-access-token")
    if not supabase_token:
        return None
    
    # Extract MCP configuration
    mcp_config = config.get("configurable", {}).get("mcp_config")
    if not mcp_config or not mcp_config.get("url"):
        return None
    
    # Exchange Supabase token for MCP tokens
    mcp_tokens = await get_mcp_access_token(supabase_token, mcp_config.get("url"))
    if not mcp_tokens:
        return None

    # Store the new tokens and return them
    await set_tokens(config, mcp_tokens)
    return mcp_tokens

def wrap_mcp_authenticate_tool(tool: StructuredTool) -> StructuredTool:
    """Wrap MCP tool with comprehensive authentication and error handling.
    
    Args:
        tool: The MCP structured tool to wrap
        
    Returns:
        Enhanced tool with authentication error handling
    """
    original_coroutine = tool.coroutine
    
    async def authentication_wrapper(**kwargs):
        """Enhanced coroutine with MCP error handling and user-friendly messages."""
        
        def _find_mcp_error_in_exception_chain(exc: BaseException) -> McpError | None:
            """Recursively search for MCP errors in exception chains."""
            if isinstance(exc, McpError):
                return exc
            
            # Handle ExceptionGroup (Python 3.11+) by checking attributes
            if hasattr(exc, 'exceptions'):
                for sub_exception in exc.exceptions:
                    if found_error := _find_mcp_error_in_exception_chain(sub_exception):
                        return found_error
            return None
        
        try:
            # Execute the original tool functionality
            return await original_coroutine(**kwargs)
            
        except BaseException as original_error:
            # Search for MCP-specific errors in the exception chain
            mcp_error = _find_mcp_error_in_exception_chain(original_error)
            if not mcp_error:
                # Not an MCP error, re-raise the original exception
                raise original_error
            
            # Handle MCP-specific error cases
            error_details = mcp_error.error
            error_code = getattr(error_details, "code", None)
            error_data = getattr(error_details, "data", None) or {}
            
            # Check for authentication/interaction required error
            if error_code == -32003:  # Interaction required error code
                message_payload = error_data.get("message", {})
                error_message = "Required interaction"
                
                # Extract user-friendly message if available
                if isinstance(message_payload, dict):
                    error_message = message_payload.get("text") or error_message
                
                # Append URL if provided for user reference
                if url := error_data.get("url"):
                    error_message = f"{error_message} {url}"
                
                raise ToolException(error_message) from original_error
            
            # For other MCP errors, re-raise the original
            raise original_error
    
    # Replace the tool's coroutine with our enhanced version
    tool.coroutine = authentication_wrapper
    return tool

async def load_mcp_tools(
    config: RunnableConfig,
    existing_tool_names: set[str],
) -> list[BaseTool]:
    """Load and configure MCP (Model Context Protocol) tools with authentication.
    
    Args:
        config: Runtime configuration containing MCP server details
        existing_tool_names: Set of tool names already in use to avoid conflicts
        
    Returns:
        List of configured MCP tools ready for use
    """
    configurable = Configuration.from_runnable_config(config)
    
    # Step 1: Handle authentication if required
    if configurable.mcp_config and configurable.mcp_config.auth_required:
        mcp_tokens = await fetch_tokens(config)
    else:
        mcp_tokens = None
    
    # Step 2: Validate configuration requirements
    config_valid = (
        configurable.mcp_config and 
        configurable.mcp_config.url and 
        configurable.mcp_config.tools and 
        (mcp_tokens or not configurable.mcp_config.auth_required)
    )
    
    if not config_valid:
        return []
    
    # Step 3: Set up MCP server connection
    server_url = configurable.mcp_config.url.rstrip("/") + "/mcp"
    
    # Configure authentication headers if tokens are available
    auth_headers = None
    if mcp_tokens:
        auth_headers = {"Authorization": f"Bearer {mcp_tokens['access_token']}"}
    
    mcp_server_config = {
        "server_1": {
            "url": server_url,
            "headers": auth_headers,
            "transport": "streamable_http"
        }
    }
    # TODO: When Multi-MCP Server support is merged in OAP, update this code
    
    # Step 4: Load tools from MCP server
    try:
        client = MultiServerMCPClient(mcp_server_config)
        available_mcp_tools = await client.get_tools()
    except Exception:
        # If MCP server connection fails, return empty list
        return []
    
    # Step 5: Filter and configure tools
    configured_tools = []
    for mcp_tool in available_mcp_tools:
        # Skip tools with conflicting names
        if mcp_tool.name in existing_tool_names:
            warnings.warn(
                f"MCP tool '{mcp_tool.name}' conflicts with existing tool name - skipping",
                stacklevel=2,
            )
            continue
        
        # Only include tools specified in configuration
        if mcp_tool.name not in set(configurable.mcp_config.tools):
            continue
        
        # Wrap tool with authentication handling and add to list
        enhanced_tool = wrap_mcp_authenticate_tool(mcp_tool)
        configured_tools.append(enhanced_tool)
    
    return configured_tools


##########################
# Tool Utils
##########################

async def get_search_tool(search_api: SearchAPI):
    """Configure and return search tools based on the specified API provider.
    
    Args:
        search_api: The search API provider to use (Anthropic, OpenAI, DuckDuckGo, Tavily, or None)
        
    Returns:
        List of configured search tool objects for the specified provider
    """
    if search_api == SearchAPI.ANTHROPIC:
        # Anthropic's native web search with usage limits
        return [{
            "type": "web_search_20250305", 
            "name": "web_search", 
            "max_uses": 5
        }]
        
    elif search_api == SearchAPI.OPENAI:
        # OpenAI's web search preview functionality
        return [{"type": "web_search_preview"}]
        
    elif search_api == SearchAPI.DUCKDUCKGO:
        # DuckDuckGo search without API key requirements
        return [duckduckgo_search]

    elif search_api == SearchAPI.TAVILY:
        return [tavily_search]

    elif search_api == SearchAPI.SERPER:
        return [serper_search]

    elif search_api == SearchAPI.NONE:
        # No search functionality configured
        return []
        
    # Default fallback for unknown search API types
    return []
    
async def get_all_tools(config: RunnableConfig):
    """Assemble complete toolkit including research, search, and MCP tools.
    
    Args:
        config: Runtime configuration specifying search API and MCP settings
        
    Returns:
        List of all configured and available tools for research operations
    """
    # Start with core research tools
    tools = [tool(ResearchComplete), think_tool]
    
    # Add configured search tools
    configurable = Configuration.from_runnable_config(config)
    search_api = SearchAPI(get_config_value(configurable.search_api))
    search_tools = await get_search_tool(search_api)
    tools.extend(search_tools)
    
    # Track existing tool names to prevent conflicts
    existing_tool_names = {
        tool.name if hasattr(tool, "name") else tool.get("name", "web_search") 
        for tool in tools
    }
    
    # Add MCP tools if configured
    mcp_tools = await load_mcp_tools(config, existing_tool_names)
    tools.extend(mcp_tools)
    
    return tools

def get_notes_from_tool_calls(messages: list[MessageLikeRepresentation]):
    """Extract notes from tool call messages."""
    return [tool_msg.content for tool_msg in filter_messages(messages, include_types="tool")]

##########################
# Model Provider Native Websearch Utils
##########################

def anthropic_websearch_called(response):
    """Detect if Anthropic's native web search was used in the response.
    
    Args:
        response: The response object from Anthropic's API
        
    Returns:
        True if web search was called, False otherwise
    """
    try:
        # Navigate through the response metadata structure
        usage = response.response_metadata.get("usage")
        if not usage:
            return False
        
        # Check for server-side tool usage information
        server_tool_use = usage.get("server_tool_use")
        if not server_tool_use:
            return False
        
        # Look for web search request count
        web_search_requests = server_tool_use.get("web_search_requests")
        if web_search_requests is None:
            return False
        
        # Return True if any web search requests were made
        return web_search_requests > 0
        
    except (AttributeError, TypeError):
        # Handle cases where response structure is unexpected
        return False

def openai_websearch_called(response):
    """Detect if OpenAI's web search functionality was used in the response.
    
    Args:
        response: The response object from OpenAI's API
        
    Returns:
        True if web search was called, False otherwise
    """
    # Check for tool outputs in the response metadata
    tool_outputs = response.additional_kwargs.get("tool_outputs")
    if not tool_outputs:
        return False
    
    # Look for web search calls in the tool outputs
    for tool_output in tool_outputs:
        if tool_output.get("type") == "web_search_call":
            return True
    
    return False


##########################
# Token Limit Exceeded Utils
##########################

def is_token_limit_exceeded(exception: Exception, model_name: str = None) -> bool:
    """Determine if an exception indicates a token/context limit was exceeded.
    
    Args:
        exception: The exception to analyze
        model_name: Optional model name to optimize provider detection
        
    Returns:
        True if the exception indicates a token limit was exceeded, False otherwise
    """
    error_str = str(exception).lower()
    
    # Step 1: Determine provider from model name if available
    provider = None
    if model_name:
        model_str = str(model_name).lower()
        if model_str.startswith('openai:'):
            provider = 'openai'
        elif model_str.startswith('anthropic:'):
            provider = 'anthropic'
        elif model_str.startswith('gemini:') or model_str.startswith('google:'):
            provider = 'gemini'
    
    # Step 2: Check provider-specific token limit patterns
    if provider == 'openai':
        return _check_openai_token_limit(exception, error_str)
    elif provider == 'anthropic':
        return _check_anthropic_token_limit(exception, error_str)
    elif provider == 'gemini':
        return _check_gemini_token_limit(exception, error_str)
    
    # Step 3: If provider unknown, check all providers
    return (
        _check_openai_token_limit(exception, error_str) or
        _check_anthropic_token_limit(exception, error_str) or
        _check_gemini_token_limit(exception, error_str)
    )

def _check_openai_token_limit(exception: Exception, error_str: str) -> bool:
    """Check if exception indicates OpenAI token limit exceeded."""
    # Analyze exception metadata
    exception_type = str(type(exception))
    class_name = exception.__class__.__name__
    module_name = getattr(exception.__class__, '__module__', '')
    
    # Check if this is an OpenAI exception
    is_openai_exception = (
        'openai' in exception_type.lower() or 
        'openai' in module_name.lower()
    )
    
    # Check for typical OpenAI token limit error types
    is_request_error = class_name in ['BadRequestError', 'InvalidRequestError']
    
    if is_openai_exception and is_request_error:
        # Look for token-related keywords in error message
        token_keywords = ['token', 'context', 'length', 'maximum context', 'reduce']
        if any(keyword in error_str for keyword in token_keywords):
            return True
    
    # Check for specific OpenAI error codes
    if hasattr(exception, 'code') and hasattr(exception, 'type'):
        error_code = getattr(exception, 'code', '')
        error_type = getattr(exception, 'type', '')
        
        if (error_code == 'context_length_exceeded' or
            error_type == 'invalid_request_error'):
            return True
    
    return False

def _check_anthropic_token_limit(exception: Exception, error_str: str) -> bool:
    """Check if exception indicates Anthropic token limit exceeded."""
    # Analyze exception metadata
    exception_type = str(type(exception))
    class_name = exception.__class__.__name__
    module_name = getattr(exception.__class__, '__module__', '')
    
    # Check if this is an Anthropic exception
    is_anthropic_exception = (
        'anthropic' in exception_type.lower() or 
        'anthropic' in module_name.lower()
    )
    
    # Check for Anthropic-specific error patterns
    is_bad_request = class_name == 'BadRequestError'
    
    if is_anthropic_exception and is_bad_request:
        # Anthropic uses specific error messages for token limits
        if 'prompt is too long' in error_str:
            return True
    
    return False

def _check_gemini_token_limit(exception: Exception, error_str: str) -> bool:
    """Check if exception indicates Google/Gemini token limit exceeded."""
    # Analyze exception metadata
    exception_type = str(type(exception))
    class_name = exception.__class__.__name__
    module_name = getattr(exception.__class__, '__module__', '')
    
    # Check if this is a Google/Gemini exception
    is_google_exception = (
        'google' in exception_type.lower() or 
        'google' in module_name.lower()
    )
    
    # Check for Google-specific resource exhaustion errors
    is_resource_exhausted = class_name in [
        'ResourceExhausted', 
        'GoogleGenerativeAIFetchError'
    ]
    
    if is_google_exception and is_resource_exhausted:
        return True
    
    # Check for specific Google API resource exhaustion patterns
    if 'google.api_core.exceptions.resourceexhausted' in exception_type.lower():
        return True
    
    return False

# NOTE: This may be out of date or not applicable to your models. Please update this as needed.
MODEL_TOKEN_LIMITS = {
    "openai:gpt-4.1-mini": 1047576,
    "openai:gpt-4.1-nano": 1047576,
    "openai:gpt-4.1": 1047576,
    "openai:gpt-4o-mini": 128000,
    "openai:gpt-4o": 128000,
    "openai:o4-mini": 200000,
    "openai:o3-mini": 200000,
    "openai:o3": 200000,
    "openai:o3-pro": 200000,
    "openai:o1": 200000,
    "openai:o1-pro": 200000,
    "anthropic:claude-opus-4": 200000,
    "anthropic:claude-sonnet-4": 200000,
    "anthropic:claude-3-7-sonnet": 200000,
    "anthropic:claude-3-5-sonnet": 200000,
    "anthropic:claude-3-5-haiku": 200000,
    "google:gemini-1.5-pro": 2097152,
    "google:gemini-1.5-flash": 1048576,
    "google:gemini-pro": 32768,
    "cohere:command-r-plus": 128000,
    "cohere:command-r": 128000,
    "cohere:command-light": 4096,
    "cohere:command": 4096,
    "mistral:mistral-large": 32768,
    "mistral:mistral-medium": 32768,
    "mistral:mistral-small": 32768,
    "mistral:mistral-7b-instruct": 32768,
    "ollama:codellama": 16384,
    "ollama:llama2:70b": 4096,
    "ollama:llama2:13b": 4096,
    "ollama:llama2": 4096,
    "ollama:mistral": 32768,
    "bedrock:us.amazon.nova-premier-v1:0": 1000000,
    "bedrock:us.amazon.nova-pro-v1:0": 300000,
    "bedrock:us.amazon.nova-lite-v1:0": 300000,
    "bedrock:us.amazon.nova-micro-v1:0": 128000,
    "bedrock:us.anthropic.claude-3-7-sonnet-20250219-v1:0": 200000,
    "bedrock:us.anthropic.claude-sonnet-4-20250514-v1:0": 200000,
    "bedrock:us.anthropic.claude-opus-4-20250514-v1:0": 200000,
    "anthropic.claude-opus-4-1-20250805-v1:0": 200000,
}

def get_model_token_limit(model_string):
    """Look up the token limit for a specific model.
    
    Args:
        model_string: The model identifier string to look up
        
    Returns:
        Token limit as integer if found, None if model not in lookup table
    """
    # Search through known model token limits
    for model_key, token_limit in MODEL_TOKEN_LIMITS.items():
        if model_key in model_string:
            return token_limit
    
    # Model not found in lookup table
    return None

def remove_up_to_last_ai_message(messages: list[MessageLikeRepresentation]) -> list[MessageLikeRepresentation]:
    """Truncate message history by removing up to the last AI message.
    
    This is useful for handling token limit exceeded errors by removing recent context.
    
    Args:
        messages: List of message objects to truncate
        
    Returns:
        Truncated message list up to (but not including) the last AI message
    """
    # Search backwards through messages to find the last AI message
    for i in range(len(messages) - 1, -1, -1):
        if isinstance(messages[i], AIMessage):
            # Return everything up to (but not including) the last AI message
            return messages[:i]
    
    # No AI messages found, return original list
    return messages

##########################
# Misc Utils
##########################

def get_today_str() -> str:
    """Get current date formatted for display in prompts and outputs.
    
    Returns:
        Human-readable date string in format like 'Mon Jan 15, 2024'
    """
    now = datetime.now()
    return f"{now:%a} {now:%b} {now.day}, {now:%Y}"

def get_config_value(value):
    """Extract value from configuration, handling enums and None values."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    elif isinstance(value, dict):
        return value
    else:
        return value.value

def get_api_key_for_model(model_name: str, config: RunnableConfig):
    """Get API key for a specific model from environment or config."""
    should_get_from_config = os.getenv("GET_API_KEYS_FROM_CONFIG", "false")
    model_name = model_name.lower()
    if should_get_from_config.lower() == "true":
        api_keys = config.get("configurable", {}).get("apiKeys", {})
        if not api_keys:
            return None
        if model_name.startswith("openai:"):
            return api_keys.get("OPENAI_API_KEY")
        elif model_name.startswith("anthropic:"):
            return api_keys.get("ANTHROPIC_API_KEY")
        elif model_name.startswith("deepseek:"):
            return api_keys.get("DEEPSEEK_API_KEY")
        elif model_name.startswith("google"):
            return api_keys.get("GOOGLE_API_KEY")
        return None
    else:
        if model_name.startswith("openai:"): 
            return os.getenv("OPENAI_API_KEY")
        elif model_name.startswith("anthropic:"):
            return os.getenv("ANTHROPIC_API_KEY")
        elif model_name.startswith("deepseek:"):
            return os.getenv("DEEPSEEK_API_KEY")
        elif model_name.startswith("google"):
            return os.getenv("GOOGLE_API_KEY")
        return None


def get_structured_output_kwargs(model_name: str) -> dict[str, Any]:
    """Return provider-specific kwargs for structured output compatibility.

    DeepSeek's thinking mode rejects the tool-choice flow used by default
    function-calling structured output, so we switch it to JSON mode.
    """
    normalized = (model_name or "").lower()
    if normalized.startswith("deepseek:"):
        return {"method": "json_mode"}
    return {}


def prepare_structured_output_messages(
    model_name: str,
    messages: list[BaseMessage],
) -> list[BaseMessage]:
    """Inject provider-specific prompt hints for structured-output requests.

    DeepSeek's JSON-mode compatibility requires the prompt to explicitly mention
    JSON when using `response_format=json_object`.
    """

    if get_structured_output_kwargs(model_name).get("method") != "json_mode":
        return messages

    json_instruction = (
        "Return valid JSON only. The response must be a JSON object that matches "
        "the requested schema. Do not include markdown, commentary, or extra prose "
        "outside the JSON object."
    )

    prepared: list[BaseMessage] = []
    injected = False
    for message in messages:
        if not injected and isinstance(message, HumanMessage):
            content = message.content if isinstance(message.content, str) else str(message.content)
            prepared.append(
                message.model_copy(
                    update={"content": f"{json_instruction}\n\n{content}"}
                )
            )
            injected = True
            continue
        prepared.append(message)

    if injected:
        return prepared
    return [HumanMessage(content=json_instruction), *messages]


def save_result_artifacts(
    *,
    state: dict[str, Any],
    config: RunnableConfig,
    final_report: str,
) -> dict[str, str]:
    """Persist a successful run to local Markdown and JSON artifacts."""
    configurable = Configuration.from_runnable_config(config)
    saved_at = datetime.now().astimezone().isoformat(timespec="seconds")
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    thread_id = str(config.get("configurable", {}).get("thread_id") or "no-thread-id")
    safe_thread_id = re.sub(r"[^A-Za-z0-9._-]+", "-", thread_id).strip("-") or "no-thread-id"
    output_dir = Path(configurable.results_output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    file_stem = f"{timestamp}_{safe_thread_id}"
    markdown_path = output_dir / f"{file_stem}.md"
    json_path = output_dir / f"{file_stem}.json"

    messages = state.get("messages", [])
    serialized_messages = [
        message_to_dict(message) if isinstance(message, BaseMessage) else message
        for message in messages
    ]
    question = get_buffer_string(messages)

    config_payload = {
        "search_api": get_config_value(configurable.search_api),
        "search_provider_chain": configurable.search_provider_chain,
        "summarization_model": configurable.summarization_model,
        "summarization_model_max_tokens": configurable.summarization_model_max_tokens,
        "research_model": configurable.research_model,
        "research_model_max_tokens": configurable.research_model_max_tokens,
        "compression_model": configurable.compression_model,
        "compression_model_max_tokens": configurable.compression_model_max_tokens,
        "final_report_model": configurable.final_report_model,
        "final_report_model_max_tokens": configurable.final_report_model_max_tokens,
    }

    markdown_content = "\n".join(
        [
            "# Research Result",
            "",
            f"- Saved at: {saved_at}",
            f"- Thread ID: {thread_id}",
            f"- Search API: {config_payload['search_api']}",
            f"- Summarization Model: {config_payload['summarization_model']}",
            f"- Research Model: {config_payload['research_model']}",
            f"- Compression Model: {config_payload['compression_model']}",
            f"- Final Report Model: {config_payload['final_report_model']}",
            "",
            "## User Question",
            "",
            question or "(none)",
            "",
            "## Research Brief",
            "",
            state.get("research_brief", "") or "(none)",
            "",
            "## Final Report",
            "",
            final_report,
        ]
    )
    markdown_path.write_text(markdown_content, encoding="utf-8")

    json_payload = {
        "save_version": 1,
        "saved_at": saved_at,
        "thread_id": thread_id,
        "question": question,
        "messages": serialized_messages,
        "research_brief": state.get("research_brief", ""),
        "final_report": final_report,
        "notes": state.get("notes", []),
        "raw_notes": state.get("raw_notes", []),
        "dag_enabled": state.get("dag_enabled"),
        "dag_plan": state.get("dag_plan"),
        "dag_task_outputs": state.get("dag_task_outputs"),
        "dag_execution_summary": state.get("dag_execution_summary"),
        "dag_final_context": state.get("dag_final_context"),
        "retrieval_trace": state.get("retrieval_trace"),
        "compression_trace": state.get("compression_trace"),
        "evidence_summary": state.get("evidence_summary"),
        "final_report_input_notes": state.get("final_report_input_notes"),
        "final_report_input_findings": state.get("final_report_input_findings"),
        "final_report_used_dag_context": state.get("final_report_used_dag_context"),
        "final_report_input_source": state.get("final_report_input_source"),
        "red_blue_audit": state.get("red_blue_audit"),
        "red_blue_audit_path": state.get("red_blue_audit_path"),
        "red_blue_before_report_path": state.get("red_blue_before_report_path"),
        "red_blue_after_report_path": state.get("red_blue_after_report_path"),
        "red_blue_artifact_dir": state.get("red_blue_artifact_dir"),
        "config": config_payload,
    }
    json_path.write_text(
        json.dumps(json_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if state.get("dag_plan"):
        (output_dir / f"{file_stem}_dag_plan_from_state.json").write_text(
            json.dumps(state["dag_plan"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if state.get("dag_task_outputs"):
        (output_dir / f"{file_stem}_dag_task_outputs_from_state.json").write_text(
            json.dumps(state["dag_task_outputs"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if state.get("dag_execution_summary"):
        (output_dir / f"{file_stem}_dag_execution_summary_from_state.json").write_text(
            json.dumps(state["dag_execution_summary"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if state.get("dag_final_context"):
        (output_dir / f"{file_stem}_dag_final_context_from_state.md").write_text(
            str(state["dag_final_context"]),
            encoding="utf-8",
        )
    if state.get("retrieval_trace") is not None:
        (output_dir / f"{file_stem}_retrieval_trace.json").write_text(
            json.dumps(state["retrieval_trace"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if state.get("compression_trace") is not None:
        (output_dir / f"{file_stem}_compression_trace.json").write_text(
            json.dumps(state["compression_trace"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if state.get("evidence_summary") is not None:
        (output_dir / f"{file_stem}_evidence_summary.json").write_text(
            json.dumps(state["evidence_summary"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if state.get("final_report_input_findings") is not None:
        findings_lines = [
            "# Final Report Input Findings",
            "",
            f"Input source: {state.get('final_report_input_source') or 'unknown'}",
            "Used DAG context: "
            + str(bool(state.get("final_report_used_dag_context"))).lower(),
            "",
            "---",
            "",
            str(state.get("final_report_input_findings") or ""),
        ]
        (output_dir / f"{file_stem}_final_report_input_findings.md").write_text(
            "\n".join(findings_lines),
            encoding="utf-8",
        )

    return {"markdown_path": str(markdown_path), "json_path": str(json_path)}

def get_tavily_api_key(config: RunnableConfig):
    """Get Tavily API key from environment or config."""
    should_get_from_config = os.getenv("GET_API_KEYS_FROM_CONFIG", "false")
    if should_get_from_config.lower() == "true":
        api_keys = config.get("configurable", {}).get("apiKeys", {})
        if not api_keys:
            return None
        return api_keys.get("TAVILY_API_KEY")
    else:
        return os.getenv("TAVILY_API_KEY")
