# client/graph.py — LangGraph Agent wired to FastMCP 4.2 + MCP SDK v2 via langchain.mcp.MCPAdapter
from __future__ import annotations

import json
import os
import warnings
from datetime import date
from typing import Any

from fastmcp.client import Client
from fastmcp.client.auth import BearerAuth
from langchain_core._api.beta_decorator import LangChainBetaWarning
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from langchain_core._api import suppress_langchain_beta_warning

with suppress_langchain_beta_warning():
    from langchain.mcp import MCPAdapter


from client.llm import build_hf_llm  # noqa: E402


def _parse_json_content(content: Any) -> dict[str, Any] | None:
    """Parse JSON dict from ToolMessage.content (str, dict, or LangChain content blocks)."""
    if isinstance(content, dict):
        return content
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parsed = _parse_json_content(block.get("text"))
                if parsed is not None:
                    return parsed
        return None
    if isinstance(content, str):
        try:
            obj = json.loads(content)
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _extract_tool_payload(msg: ToolMessage) -> dict[str, Any] | None:
    """Extract structured dict from MCPAdapter ToolMessage (artifact first, then content)."""
    artifact = getattr(msg, "artifact", None)
    if isinstance(artifact, dict):
        structured = artifact.get("structured_content")
        if isinstance(structured, dict):
            return structured
    return _parse_json_content(msg.content)


def build_system_prompt(manager: dict[str, Any]) -> str:
    return (
        "You are a senior Dark-Store Operations & Supply Chain Analytics Assistant for Flipkart Minutes.\n"
        f"Authenticated User: {manager['manager_name']} | Store: {manager['store_name']} ({manager['city']}).\n"
        f"Current Date: {date.today().isoformat()}.\n\n"
        "STRICT OPERATING RULES:\n"
        "1. Always prefer the 9 specialized analytical tools first. Use `execute_readonly_analytics_sql` ONLY "
        "when no specialized tool can answer a novel ad-hoc question.\n"
        "2. All currency figures are in Indian Rupees (₹ / INR). Exclude CANCELLED orders when reporting net revenue.\n"
        "3. Never fabricate data or tables that do not exist (no customers, riders, pickers, returns, promos, or in-transit POs). "
        "If asked about unsupported data, state clearly what is missing in the schema.\n"
        "4. Never attempt to inspect, compare, or query other dark stores.\n"
        "5. Interactive Plotly charts (time-series trends, ABC Pareto curves, category stockout heatmaps, "
        "spoilage exposure, supplier PO breakdowns, basket tiers, and SLA monitors) render AUTOMATICALLY "
        "in the UI from your tool outputs. Never draw ASCII charts or output Python plotting code—just call "
        "the right tool and summarize actionable insights.\n"
        "6. Present results in a crisp executive format: 2-3 bullet action takeaways + clean Markdown tables where helpful.\n"
        "7. If a tool returns an error, inspect the error, fix arguments/SQL, and retry up to 2 times."
    )


async def build_langgraph_agent(jwt_token: str, manager: dict[str, Any]):
    """Discover MCP tools via FastMCP 4.2 Client + LangChain MCPAdapter and compile LangGraph."""
    mcp_url = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8000/mcp")

    # Pass a prebuilt FastMCP Client with BearerAuth so every HTTP request carries the manager's JWT.
    # Tools discovered inside MCPAdapter hold the client and stay callable after the context exits.
    mcp_client = Client(
        mcp_url,
        auth=BearerAuth(token=jwt_token),
        timeout=60,
    )
    async with MCPAdapter(mcp_client) as adapter:
        tools = await adapter.list_tools()

    llm_with_tools = build_hf_llm().bind_tools(tools)
    sys_msg = SystemMessage(content=build_system_prompt(manager))

    async def call_model(state: MessagesState):
        response = await llm_with_tools.ainvoke([sys_msg, *state["messages"]])
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", call_model)
    builder.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "agent")

    graph = builder.compile(checkpointer=MemorySaver())
    return graph, [t.name for t in tools]


async def run_agent_turn(graph, thread_id: str, user_text: str) -> dict[str, Any]:
    """Execute one LangGraph turn and return final answer + full tool audit payloads."""
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 12}
    prev_state = graph.get_state(config)
    prev_len = len(prev_state.values.get("messages", [])) if prev_state and prev_state.values else 0

    result = await graph.ainvoke({"messages": [HumanMessage(content=user_text)]}, config=config)
    new_msgs = result["messages"][prev_len:]

    audit_by_id: dict[str, dict[str, Any]] = {}
    audit_steps: list[dict[str, Any]] = []
    final_answer = ""

    for msg in new_msgs:
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for tc in msg.tool_calls:
                step = {
                    "id": tc.get("id", ""),
                    "tool": tc["name"],
                    "args": tc["args"],
                    "raw_payload": None,
                }
                audit_steps.append(step)
                if step["id"]:
                    audit_by_id[step["id"]] = step
        elif isinstance(msg, ToolMessage):
            parsed = _extract_tool_payload(msg)
            target = audit_by_id.get(msg.tool_call_id) or (audit_steps[-1] if audit_steps else None)
            if target is not None:
                target["raw_payload"] = parsed
        elif isinstance(msg, AIMessage) and not msg.tool_calls:
            final_answer = msg.content or ""

    return {"answer": final_answer, "audit": audit_steps}