# app.py — Flipkart Minutes Dark-Store Analytics Copilot (LangGraph + Open-Weight LLM + FastMCP 4.2 + Plotly)
from __future__ import annotations

import os
import uuid
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from client.async_runner import AsyncLoopRunner
from client.auth_tokens import STORE_MANAGERS, mint_manager_jwt
from client.charts import ChartBundle, build_charts_from_audit
from client.graph import build_langgraph_agent, run_agent_turn
from client.guardrails_input import check_cross_store_intent
from client.llm import get_active_model_name

load_dotenv()


QUICK_PROMPTS: list[tuple[str, str]] = [
    ("📋 Shift Handover Brief", "Give me my shift handover briefing."),
    ("🔥 Category Stockout Heatmap", "Show my store's live inventory summary and category stockout health across all categories."),
    ("📊 ABC Pareto Revenue Curve", "Run an ABC Pareto analysis of my top 15 SKUs by net revenue."),
    ("⏱️ Per-Minute Depletion Curve", "Plot the minute-by-minute stock depletion and burn rate for Full Cream Milk 500ml."),
    ("🚚 Hourly Delivery SLA Monitor", "Chart my hourly average and P90 delivery times against the 15-minute SLA target."),
    ("🧾 Supplier Restock PO Draft", "Generate a supplier-grouped restock purchase order for all low-stock items."),
    ("⚠️ 3-Day Expiry Spoilage Risk", "Which batches expire in the next 3 days, and how much cost is at risk by category?"),
]


@st.cache_resource
def get_async_runner() -> AsyncLoopRunner:
    """Single persistent background event loop shared across all Streamlit reruns."""
    return AsyncLoopRunner()


def run_async(coro):
    """Execute an async coroutine safely on the persistent event loop."""
    return get_async_runner().run(coro)


def render_charts(charts: list[ChartBundle], msg_idx: int) -> None:
    """Render interactive Plotly charts alongside sortable data tables and CSV export."""
    for chart_idx, bundle in enumerate(charts):
        tab_chart, tab_data = st.tabs([f"📈 {bundle.title}", "📋 Underlying Data"])
        with tab_chart:
            st.plotly_chart(
                bundle.figure,
                width="stretch",
                key=f"plotly_msg_{msg_idx}_chart_{chart_idx}",
            )
        with tab_data:
            st.dataframe(bundle.dataframe, width="stretch", hide_index=True)
            csv_bytes = bundle.dataframe.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="Download CSV",
                data=csv_bytes,
                file_name=f"{bundle.title.lower().replace(' ', '_')}.csv",
                mime="text/csv",
                key=f"dl_msg_{msg_idx}_chart_{chart_idx}",
            )


def render_audit(audit: list[dict[str, Any]]) -> None:
    """Display verified MCP tool invocations and arguments (plus SQL if Tier-2 was used)."""
    if not audit:
        return
    with st.expander("🔍 Verified MCP Tool & SQL Audit Trail"):
        for step in audit:
            st.markdown(f"**Tool:** `{step['tool']}`")
            st.json(step.get("args", {}))
            raw = step.get("raw_payload")
            if isinstance(raw, dict) and raw.get("executed_sql"):
                st.markdown("**Executed Read-Only SQL (RLS-Scoped):**")
                st.code(raw["executed_sql"], language="sql")


def init_manager_session(manager: dict[str, Any]) -> None:
    """Mint a store-scoped JWT and re-bind the LangGraph MCP agent on store switch."""
    st.session_state.active_store_id = manager["store_id"]
    st.session_state.thread_id = f"store_{manager['store_id']}_{uuid.uuid4().hex[:8]}"
    st.session_state.chat_ui = []
    st.session_state.pending_prompt = None

    token = mint_manager_jwt(manager)
    try:
        graph, tool_names = run_async(build_langgraph_agent(token, manager))
        st.session_state.graph = graph
        st.session_state.tool_names = tool_names
    except Exception as exc:
        st.error(
            f"Cannot connect to MCP Server at `{os.getenv('MCP_SERVER_URL', 'http://127.0.0.1:8000/mcp')}`.\n\n"
            f"Error: {exc}\n\nMake sure `python main.py` is running in another terminal."
        )
        st.stop()


# --------------------------------------------------------------------------- #
# Page Config & Sidebar
# --------------------------------------------------------------------------- #
st.set_page_config(
    page_title="Flipkart Minutes Store Copilot",
    page_icon="📦",
    layout="wide",
)

with st.sidebar:
    st.title("🔐 Manager Session")
    labels = [f"{m['manager_name']} — {m['store_name']}" for m in STORE_MANAGERS]
    selected_idx = st.selectbox(
        "Authenticated Store Manager",
        range(len(STORE_MANAGERS)),
        format_func=lambda i: labels[i],
    )
    active_manager = STORE_MANAGERS[selected_idx]

    if st.session_state.get("active_store_id") != active_manager["store_id"]:
        init_manager_session(active_manager)

    st.success(
        f"**Tenant Scope:** Store #{active_manager['store_id']} ({active_manager['city']})\n\n"
        "PostgreSQL RLS + Read-Only Enforced"
    )
    st.caption(f"LLM: `{get_active_model_name()}`")

    st.divider()
    st.subheader("⚡ Quick Analytics")
    for btn_label, quick_q in QUICK_PROMPTS:
        if st.button(btn_label, width="stretch", key=f"qp_{btn_label}"):
            st.session_state.pending_prompt = quick_q

    st.divider()
    with st.expander("🛠️ Loaded MCP Tools", expanded=False):
        for name in st.session_state.get("tool_names", []):
            st.markdown(f"- `{name}`")

    if st.button("🗑️ Clear Conversation", width="stretch"):
        st.session_state.thread_id = f"store_{active_manager['store_id']}_{uuid.uuid4().hex[:8]}"
        st.session_state.chat_ui = []
        st.session_state.pending_prompt = None
        st.rerun()

# --------------------------------------------------------------------------- #
# Main Workspace & Chat History
# --------------------------------------------------------------------------- #
st.title(f"📦 {active_manager['store_name']} — AI Analytics Copilot")
st.caption(
    "Ask questions in plain English about live stock, category stockouts, ABC Pareto revenue, "
    "expiry risk, per-minute burn rates, replenishment POs, and delivery SLA."
)

for idx, entry in enumerate(st.session_state.chat_ui):
    with st.chat_message(entry["role"]):
        st.markdown(entry["content"])
        if entry.get("charts"):
            render_charts(entry["charts"], msg_idx=idx)
        if entry.get("audit"):
            render_audit(entry["audit"])

typed_prompt = st.chat_input(
    "Ask about your store (e.g., ABC Pareto analysis, category stockout heatmap, hourly SLA)..."
)
prompt = typed_prompt or st.session_state.pop("pending_prompt", None)

if prompt:
    st.session_state.chat_ui.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        blocked_msg = check_cross_store_intent(prompt, active_manager["store_id"])
        if blocked_msg:
            st.warning(blocked_msg)
            st.session_state.chat_ui.append(
                {"role": "assistant", "content": blocked_msg, "charts": [], "audit": []}
            )
        else:
            with st.spinner("Analyzing dark-store data via MCP..."):
                try:
                    out = run_async(
                        run_agent_turn(
                            st.session_state.graph,
                            st.session_state.thread_id,
                            prompt,
                        )
                    )
                    answer, audit = out["answer"], out["audit"]
                    charts = build_charts_from_audit(audit)
                except Exception as exc:
                    answer, audit, charts = f"Execution error: {exc}", [], []

            new_msg_idx = len(st.session_state.chat_ui)
            st.markdown(answer)
            if charts:
                render_charts(charts, msg_idx=new_msg_idx)
            if audit:
                render_audit(audit)

            st.session_state.chat_ui.append(
                {
                    "role": "assistant",
                    "content": answer,
                    "charts": charts,
                    "audit": audit,
                }
            )
