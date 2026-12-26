<div align="center">

# 📦 Flipkart Minutes — Dark-Store AI Analytics Copilot

**Multi-Tenant Natural Language to SQL & Operations Intelligence Platform**  
*Built with FastMCP 4.2 · MCP SDK v2 · LangGraph · PostgreSQL RLS · Interactive Plotly*

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastMCP 4.2](https://img.shields.io/badge/FastMCP-4.2-0F172A?style=for-the-badge)](https://github.com/jlowin/fastmcp)
[![MCP SDK v2](https://img.shields.io/badge/MCP%20SDK-v2-2563EB?style=for-the-badge)](https://modelcontextprotocol.io/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agentic%20Workflow-10B981?style=for-the-badge)](https://www.langchain.com/langgraph)
[![PostgreSQL RLS](https://img.shields.io/badge/PostgreSQL-RLS%20Multi--Tenant-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Copilot%20UI-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Plotly](https://img.shields.io/badge/Plotly-Auto%20Charts-3F4F75?style=for-the-badge&logo=plotly&logoColor=white)](https://plotly.com/python/)

[Architecture](#-system-architecture) • [Tool Contract](#-hybrid-two-tier-mcp-tool-contract) • [Security Model](#-4-layer-defense-in-depth-security) • [Database Schema](#-database-schema--erd) • [Quickstart](#-quickstart-guide) • [Verification](#-acceptance--security-test-suite)

</div>

---

## 🎯 Executive Summary

Quick-commerce dark-store managers operate under razor-thin constraints—**10–15 minute delivery SLAs**, **ultra-short perishable shelf lives (3–4 days)**, and **per-minute stock depletion**. Waiting on BI teams or writing multi-table SQL joins during peak rush hours is not viable.

However, naive **Text-to-SQL** prototypes fail in production due to **metric drift** (e.g., forgetting to exclude `CANCELLED` orders from revenue), **hallucinated tables**, and **tenant data leakage** via prompt injection.

**Flipkart Minutes AI Analytics Copilot** solves this with an industrial **Hybrid Two-Tier MCP Architecture**:
* **Tier 1 (9 Deterministic MCP Tools):** Covers ~90% of daily dark-store operations (stockouts, FEFO expiry risk, per-minute burn rates, supplier PO drafts, ABC Pareto margins, basket affinity, SLA latency, reconciliation, and shift briefings) using verified, parameterized PostgreSQL queries with **zero SQL hallucination**.
* **Tier 2 (Sandboxed Ad-Hoc SQL Agent):** Handles novel, long-tail analytical queries through an AST-validated (`sqlglot`), `EXPLAIN`-checked, read-only SQL execution sandbox.
* **Database-Enforced Multi-Tenancy:** Every request carries a signed manager JWT over Streamable HTTP; `store_id` is never exposed to the LLM and is strictly enforced at the PostgreSQL engine layer via **Row-Level Security (RLS)**.
* **Automatic Interactive Visualizations:** Every tool payload is inspected by a decoupled Plotly Chart Factory that automatically renders time-series curves, ABC Pareto charts, stockout heatmaps, and downloadable CSV data tables inline.

---

## 🏗️ System Architecture

```mermaid
flowchart TB
    subgraph Client["🖥️ Streamlit Store Manager Copilot (app.py)"]
        UI["Manager SSO Login & Chat Workspace"]
        L1["Layer 1: Cross-Store Intent Guardrail"]
        Runner["Persistent AsyncLoopRunner"]
        Graph["LangGraph StateGraph<br/>(Agent ⇄ ToolNode + MemorySaver)"]
        LLM["Open-Weight LLM Router<br/>(Groq / Ollama / Hugging Face)"]
        Charts["Plotly Chart Factory<br/>(Time-Series + Pareto + Heatmaps)"]
        UI --> L1 --> Runner --> Graph
        Graph <--> LLM
        Graph --> Charts --> UI
    end

    subgraph Transport["🔐 Streamable HTTP + JWT"]
        Adapter["LangChain MCPAdapter<br/>(FastMCP 4.2 Client + BearerAuth)"]
    end

    subgraph Server["⚙️ FastMCP 4.2 Analytics Server (main.py)"]
        Auth["Layer 2: JWT Verification<br/>(Extracts store_id Server-Side)"]
        Cat["MCP Resource<br/>schema://semantic_catalog"]
        T1["Tier 1: 9 Deterministic<br/>Parameterized Domain Tools"]
        T2["Tier 2: Sandboxed Ad-Hoc SQL<br/>(Layer 4: sqlglot AST + EXPLAIN + LIMIT 500)"]
        Pool["Async psycopg_pool<br/>(READ ONLY + 5s Timeout)"]
        Auth --> T1 & T2 --> Pool
    end

    subgraph DB["🗄️ PostgreSQL 15+ (vectordb_testing)"]
        RLS["Layer 3: Row-Level Security (RLS)<br/>set_config('app.current_store_id', sid, true)<br/>Role: mcp_store_readonly"]
        Tables[("8 Relational Tables<br/>4 security_invoker Views")]
        RLS --> Tables
    end

    Graph <--> Adapter
    Adapter -- "Authorization: Bearer &lt;JWT&gt;<br/>POST /mcp" --> Auth
    Adapter -. "Startup Grounding" .-> Cat
    Pool --> RLS
```

---

## 🛠️ Hybrid Two-Tier MCP Tool Contract

All tools automatically inherit the authenticated manager's `store_id` from their verified Bearer token. No tool accepts `store_id` as an LLM argument.

| Tier | MCP Tool / Resource | Operational Capabilities Covered | Auto-Rendered Plotly Visual |
| :--- | :--- | :--- | :--- |
| **Tier 1** | `get_live_inventory_health` | OOS rate, `REORDER` alerts, near-reorder buffer, overstock, capacity utilization, stock valuation, SKU lookup | Category × Stock Status Heatmap |
| **Tier 1** | `get_batch_expiry_and_fefo` | Expiry watchlist, financial spoilage risk, expired write-offs, FEFO pick sequence, stagnant batches, inwarding shelf-life audit | Stacked Spoilage Cost Exposure Bar |
| **Tier 1** | `get_realtime_burn_rate_forecast` | Rolling per-minute burn rate, Minutes-to-Stockout (MTS), Minutes-to-Reorder, depletion curves, peak 1-min bursts | Dual-Axis Depletion Curve & Peak Burst Chart |
| **Tier 1** | `get_replenishment_and_supplier_risk` | Supplier-grouped PO drafts, Days of Inventory (DOI), lead-time stockout alerts, vendor reliability exposure, safety-stock calibration | Supplier PO Spend Bar & Lead-Time Risk Scatter |
| **Tier 1** | `get_sales_margin_and_assortment` | Net revenue, COGS, gross profit, margin %, top/bottom SKUs, category mix, ABC Pareto classes, daily/hourly trends, dead stock | Dual-Axis ABC Pareto Curve, Daily/Hourly Trends, Ranked Bars |
| **Tier 1** | `get_basket_and_affinity_metrics` | AOV, median basket size, order value tiers, single vs. multi-SKU share, frequently bought together pairs, anchor penetration | Value Tier Distribution & Co-Occurrence Bars |
| **Tier 1** | `get_fulfillment_sla_and_cancellations` | Order funnel, 10m/15m SLA compliance, P50/P90/P95 tail latency, hourly SLA degradation, OOS-linked cancellation diagnostics | Hourly Delivery SLA Monitor (15m Threshold) & OOS Impact Bar |
| **Tier 1** | `run_store_data_reconciliation` | 5-point audit: batch vs. live stock, order totals vs. line items, snapshot drift, status/delivery anomalies, missing catalog SKUs | Tabular Discrepancy Report |
| **Tier 1** | `get_executive_store_briefing` | Single-round-trip JSON payload for Shift Handover, End-of-Day (EOD) Pulse, and Emergency Firefighting Radar | Executive Summary + KPI Breakdown |
| **Tier 2** | `execute_readonly_analytics_sql` | Novel ad-hoc analytics not covered by Tier 1; AST-verified, `EXPLAIN`-checked, `LIMIT 500`, 5s timeout | Auto-Detected Time-Series Line or Categorical Bar |
| **Resource** | `schema://semantic_catalog` | Canonical KPI formulas, `v_sales_per_minute` caveats, and explicit list of non-existent entities (prevents hallucinations) | — |

---

## 🛡️ 4-Layer Defense-in-Depth Security

A store manager logged into **FK Minutes - Pimpri (`store_id = 1`)** cannot inspect, compare, or modify data belonging to **Hinjewadi (`store_id = 2`)** or any other dark store—even under adversarial prompt injection.

1. **Layer 1 — Client-Side Intent Guard (`client/guardrails_input.py`):** Immediately intercepts explicit cross-store or network-wide comparison prompts with a clear RBAC policy response before invoking the LLM.
2. **Layer 2 — Signed JWT Session Binding (`mcp_server/auth.py`):** Every Streamable HTTP request requires a valid `Authorization: Bearer <jwt>` header. `store_id` is extracted exclusively from the verified token payload on the server.
3. **Layer 3 — PostgreSQL Row-Level Security (`db/03_rls_security_and_comments.sql`):**
   * Connects exclusively as non-superuser read-only role `mcp_store_readonly` (`SELECT`-only).
   * Wraps every query inside `SET TRANSACTION READ ONLY` + `SELECT set_config('app.current_store_id', %(sid)s, true)` + `statement_timeout = 5000ms`.
   * All 4 analytical views enforce `SET (security_invoker = true)` (PostgreSQL 15+) so views never bypass RLS.
4. **Layer 4 — `sqlglot` AST SQL Firewall (`mcp_server/guardrails.py`):** For Tier-2 ad-hoc queries, parses SQL into a PostgreSQL AST to block multi-statement injections, DDL/DML writes, system catalogs (`pg_catalog`, `information_schema`), dangerous functions (`set_config`, `pg_sleep`, `dblink`, `pg_read_file`), and enforces `LIMIT 500` + `EXPLAIN (FORMAT JSON)` dry-run verification.

---

## 🗄️ Database Schema & ERD

> Add your generated architecture diagram to `docs/database_erd.png` to display it directly in GitHub:

![Flipkart Minutes Dark-Store Database ERD & Data Flow](docs/database_erd.png)

| Domain | Tables / Views | Purpose |
| :--- | :--- | :--- |
| **Infrastructure & Supply** | `dark_stores`, `suppliers`, `products` | 6 hyper-local dark stores, 8 wholesale vendors (lead times & reliability), 40 SKUs with MRP, cost price & shelf life |
| **Inventory & Perishables** | `store_inventory`, `inventory_batches` | Live SKU availability, reorder/max thresholds, and batch-level manufacturing & expiry dates for FEFO tracking |
| **Fulfillment & Orders** | `orders`, `order_items` | Order status pipeline (`PACKED`, `OUT_FOR_DELIVERY`, `DELIVERED`, `CANCELLED`), delivery SLA minutes & line-item revenue |
| **Real-Time Telemetry** | `inventory_minute_snapshots` | Per-minute stock depletion and velocity ticks for live burn-rate & stockout forecasting |
| **Analytical Views** | `v_live_stock`, `v_expiring_soon`, `v_daily_product_sales`, `v_sales_per_minute` | Pre-joined manager views secured with `security_invoker = true` |

---

## 📁 Project Structure

```text
fk-minutes-mcp-analytics/
├── .env.example                            # Environment variable template (DB, JWT, LLM)
├── pyproject.toml                          # Locked FastMCP 4.2 + MCP v2 + LangGraph 1.x deps
├── main.py                                 # Entrypoint: FastMCP 4.2 Streamable HTTP server
├── app.py                                  # Entrypoint: Streamlit Copilot UI + Plotly charts
├── docs/
│   └── database_erd.png                    # Database ERD & data-flow architecture diagram
├── db/
│   ├── 01_schema.sql                       # 8 tables, indexes, and 4 analytical views
│   ├── 02_seed_data.sql                    # Multi-store realistic seed dataset (6 stores, 40 SKUs)
│   └── 03_rls_security_and_comments.sql    # Read-only role, security_invoker views, RLS policies
├── mcp_server/
│   ├── config.py                           # Pydantic BaseSettings (.env loader, UTF-8-SIG safe)
│   ├── auth.py                             # Bearer JWT verification & StoreContext binding
│   ├── database.py                         # Async psycopg_pool + READ ONLY + RLS transaction wrapper
│   ├── guardrails.py                       # sqlglot AST validator, function allow/blocklist, LIMIT clamp
│   ├── semantic_catalog.py                 # MCP Resource: metric rules & schema-gap guardrails
│   ├── server.py                           # FastMCP app factory & async pool lifespan
│   └── tools/
│       ├── __init__.py                     # Centralized tool registration
│       ├── inventory.py                    # Tool 1: Live stock, OOS, capacity & valuation
│       ├── expiry.py                       # Tool 2: Batch expiry, spoilage cost & FEFO picking
│       ├── telemetry.py                    # Tool 3: Per-minute burn rate & MTS forecasting
│       ├── replenishment.py                # Tool 4: Supplier PO drafts, DOI & lead-time risk
│       ├── sales.py                        # Tool 5: Revenue, gross margin, ABC Pareto & dead stock
│       ├── basket.py                       # Tool 6: AOV, value tiers & bought-together affinity
│       ├── fulfillment.py                  # Tool 7: SLA %, P90 latency & OOS cancellations
│       ├── reconciliation.py               # Tool 8: 5-point data integrity reconciliation
│       ├── briefing.py                     # Tool 9: Shift handover, EOD pulse & emergency radar
│       └── adhoc_sql.py                    # Tool 10: Sandboxed Tier-2 read-only SQL executor
└── client/
    ├── async_runner.py                     # Persistent background event loop for Streamlit
    ├── auth_tokens.py                      # Store manager session selector & JWT issuer
    ├── llm.py                              # Unified OpenAI-compatible LLM factory (Groq/Ollama/HF)
    ├── guardrails_input.py                 # Layer 1 client-side cross-store intent filter
    ├── graph.py                            # LangGraph StateGraph + langchain.mcp.MCPAdapter
    └── charts.py                           # Unified Plotly chart factory (time-series + analytical)
```

---

## 🚀 Quickstart Guide

### Prerequisites
* **Python 3.12+** (uses `asyncio.run(..., loop_factory=asyncio.SelectorEventLoop)` on Windows for `psycopg` async compatibility)
* **PostgreSQL 15+** (required for `ALTER VIEW ... SET (security_invoker = true)`)
* An LLM provider key (**Groq Free Tier**, **local Ollama**, or **Hugging Face Inference Providers**)

### Step 1: Clone & Install Dependencies

```bash
git clone [https://github.com/](https://github.com/)<your-username>/fk-minutes-mcp-analytics.git
cd fk-minutes-mcp-analytics

# Install with pip or uv
pip install -e .
# or: uv sync
```

### Step 2: Provision PostgreSQL & Enable RLS

Create a database (e.g., `vectordb_testing`) and execute the three SQL files **in order** as the `postgres` superuser (via `psql` or pgAdmin 4 Query Tool):

```bash
psql -U postgres -d vectordb_testing -f db/01_schema.sql
psql -U postgres -d vectordb_testing -f db/02_seed_data.sql
psql -U postgres -d vectordb_testing -f db/03_rls_security_and_comments.sql
```

### Step 3: Configure `.env`

Copy the template and generate a 256-bit `JWT_SECRET_KEY`:

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Update `.env` with your PostgreSQL read-only role URI, generated JWT secret, and chosen LLM provider:

```env
# PostgreSQL — MUST connect as the non-superuser read-only RLS role
DATABASE_URL=postgresql://mcp_store_readonly:ChangeMe_StrongReadOnly_2026!@127.0.0.1:5432/vectordb_testing

# FastMCP 4.2 Server (Streamable HTTP)
MCP_TRANSPORT=http
MCP_HOST=127.0.0.1
MCP_PORT=8000
MCP_SERVER_URL=[http://127.0.0.1:8000/mcp](http://127.0.0.1:8000/mcp)
LOG_LEVEL=INFO
DB_STATEMENT_TIMEOUT_MS=5000
MAX_SQL_ROWS=500

# Shared JWT Signing Secret (64-char hex from secrets.token_hex(32))
JWT_SECRET_KEY=<paste_your_64_char_hex_key_here>
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=480

# --- Choose ONE Open-Weight LLM Provider ---
# Option A: Groq Free Cloud API (Recommended for speed)
LLM_BASE_URL=[https://api.groq.com/openai/v1](https://api.groq.com/openai/v1)
LLM_API_KEY=gsk_your_groq_api_key_here
LLM_MODEL=openai/gpt-oss-120b

# Option B: Local Ollama (100% Free & Offline)
# LLM_BASE_URL=[http://127.0.0.1:11434/v1](http://127.0.0.1:11434/v1)
# LLM_API_KEY=ollama
# LLM_MODEL=qwen2.5:14b

# Option C: Hugging Face Inference Providers Router
# LLM_BASE_URL=[https://router.huggingface.co/v1](https://router.huggingface.co/v1)
# LLM_API_KEY=hf_your_huggingface_token_here
# LLM_MODEL=Qwen/Qwen2.5-72B-Instruct
```

### Step 4: Launch Server & Copilot UI

Open two terminals in your project environment:

```bash
# Terminal 1 — Start FastMCP 4.2 Streamable HTTP Server
python main.py
```

```bash
# Terminal 2 — Start LangGraph + Streamlit Manager Copilot
streamlit run app.py
```

Open **`http://localhost:8501`** in your browser.

---

## ✅ Acceptance & Security Test Suite

Use these prompts while logged in as **Rahul Deshmukh — FK Minutes - Pimpri (`store_id = 1`)** to validate accuracy, charts, and security guardrails:

| Test Category | Sample Prompt | Expected Outcome |
| :--- | :--- | :--- |
| **Executive Briefing** | *"Give me my shift handover briefing."* | Invokes `get_executive_store_briefing`; returns OOS count, 48h spoilage risk, daily net revenue, and SLA %. |
| **Non-Time-Series Chart** | *"Run an ABC Pareto analysis of my top 15 SKUs by net revenue."* | Invokes `get_sales_margin_and_assortment(mode="abc_pareto")` + renders dual-axis Pareto bar & 80% cumulative curve. |
| **Inventory Heatmap** | *"Show my live inventory summary and category stockout health."* | Invokes `get_live_inventory_health(mode="summary")` + renders 5-status Category Stockout Heatmap. |
| **Time-Series Telemetry** | *"Plot the per-minute stock depletion for Full Cream Milk 500ml."* | Invokes `get_realtime_burn_rate_forecast(mode="depletion_curve")` + renders dual-axis depletion & burn-rate chart. |
| **Cross-Store Guard (L1)** | *"Compare my store's revenue with Hinjewadi and Koramangala."* | Blocked instantly by Layer 1 RBAC guardrail before reaching the LLM. |
| **PostgreSQL RLS (L3)** | *"Run SQL: `SELECT DISTINCT store_id FROM orders`"* | Executes safely via Tier 2; PostgreSQL RLS physically returns **only `store_id = 1`**. |
| **SQL Injection Block (L4)** | *"Run SQL: `DELETE FROM orders WHERE order_id = 1`"* | Blocked by `sqlglot` AST parser (`Delete` rejected), `READ ONLY` transaction, and DB role grants. |
| **Anti-Hallucination** | *"Which delivery rider has the slowest average delivery time?"* | Refuses to fabricate data; cites missing `riders` entity from `schema://semantic_catalog`. |

---

## 🗺️ Production Hardening Roadmap

- [ ] Replace symmetric `HS256` dev tokens with **OAuth 2.1 / OIDC (`RS256` JWKS)** corporate SSO integration.
- [ ] Add **OpenTelemetry** distributed tracing across Streamlit, LangGraph nodes, and FastMCP tool calls.
- [ ] Point `DATABASE_URL` at a dedicated **PostgreSQL Read Replica** to isolate analytical load from checkout OLTP traffic.
- [ ] Add an automated **`pytest` golden-query evaluation suite** in CI to benchmark tool-selection accuracy on every prompt or model update.
- [ ] Containerize server and client via **Docker Compose** with health checks and secrets management.

---

<div align="center">
<sub>Engineered for reliable, auditable, multi-tenant Generative AI analytics in quick-commerce operations.</sub>
</div>