# client/charts.py — Unified Time-Series & Non-Time-Series Plotly Chart Factory
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

log = logging.getLogger("fk-minutes-client.charts")

TIME_COL_HINTS = (
    "date",
    "time",
    "timestamp",
    "minute",
    "bucket",
    "hour",
    "day",
    "week",
    "month",
)

STOCK_STATUS_ORDER = ["OUT_OF_STOCK", "REORDER", "NEAR_REORDER", "OK", "OVERSTOCK"]


@dataclass
class ChartBundle:
    title: str
    figure: go.Figure
    dataframe: pd.DataFrame


def _apply_standard_layout(
    fig: go.Figure,
    title: str,
    x_title: str,
    y_title: str,
    height: int = 430,
) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0.01, font=dict(size=16)),
        template="plotly_white",
        hovermode="x unified",
        height=height,
        margin=dict(l=50, r=45, t=65, b=50),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0),
        xaxis=dict(title=x_title, showgrid=True, gridcolor="rgba(0,0,0,0.06)"),
        yaxis=dict(title=y_title, showgrid=True, gridcolor="rgba(0,0,0,0.06)"),
    )
    return fig


# =========================================================================== #
# A. TIME-SERIES CHARTS
# =========================================================================== #
def _build_depletion_curve(payload: dict[str, Any]) -> ChartBundle | None:
    points = payload.get("points") or []
    if len(points) < 2:
        return None

    df = pd.DataFrame(points)
    df["snapshot_time"] = pd.to_datetime(df["snapshot_time"], errors="coerce")
    df["qty_available"] = pd.to_numeric(df["qty_available"], errors="coerce")
    df["units_sold_last_minute"] = pd.to_numeric(df["units_sold_last_minute"], errors="coerce")
    df = df.dropna(subset=["snapshot_time"]).sort_values("snapshot_time")

    products = df["product_name"].dropna().unique().tolist()
    store = payload.get("store", "Dark Store")

    if len(products) == 1:
        sku_name = products[0]
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        fig.add_trace(
            go.Bar(
                x=df["snapshot_time"],
                y=df["units_sold_last_minute"],
                name="Units Sold / Min",
                marker_color="rgba(255, 127, 14, 0.45)",
            ),
            secondary_y=True,
        )
        fig.add_trace(
            go.Scatter(
                x=df["snapshot_time"],
                y=df["qty_available"],
                name="Live Stock (Qty)",
                mode="lines+markers",
                line=dict(color="#2563eb", width=3),
            ),
            secondary_y=False,
        )
        _apply_standard_layout(fig, f"{store} — Per-Minute Depletion: {sku_name}", "Time", "Available Qty")
        fig.update_yaxes(title_text="Units Sold / Min", secondary_y=True, showgrid=False, rangemode="tozero")
        fig.update_yaxes(rangemode="tozero", secondary_y=False)
        return ChartBundle(title=f"Depletion Curve — {sku_name}", figure=fig, dataframe=df)

    fig = go.Figure()
    for prod in products:
        sub = df[df["product_name"] == prod]
        fig.add_trace(
            go.Scatter(
                x=sub["snapshot_time"],
                y=sub["qty_available"],
                name=str(prod),
                mode="lines+markers",
                customdata=sub["units_sold_last_minute"],
                hovertemplate="%{y} units left (sold %{customdata}/min)<extra>" + str(prod) + "</extra>",
            )
        )
    _apply_standard_layout(fig, f"{store} — Multi-SKU Per-Minute Stock Depletion", "Time", "Available Qty")
    fig.update_yaxes(rangemode="tozero")
    return ChartBundle(title="Per-Minute Stock Depletion", figure=fig, dataframe=df)


def _build_peak_order_minutes(payload: dict[str, Any]) -> ChartBundle | None:
    peaks = payload.get("peaks") or []
    if len(peaks) < 2:
        return None

    df = pd.DataFrame(peaks)
    df["minute_bucket"] = pd.to_datetime(df["minute_bucket"], errors="coerce")
    for col in ("order_count", "total_units_sold", "minute_revenue"):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["minute_bucket"]).sort_values("minute_bucket")

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(x=df["minute_bucket"], y=df["order_count"], name="Orders / Min", marker_color="#2563eb"),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=df["minute_bucket"],
            y=df["total_units_sold"],
            name="Units Sold",
            mode="lines+markers",
            line=dict(color="#f97316", width=2.5),
        ),
        secondary_y=True,
    )
    store = payload.get("store", "Dark Store")
    _apply_standard_layout(fig, f"{store} — Peak 1-Minute Order Bursts", "Minute Bucket", "Order Count")
    fig.update_yaxes(title_text="Total Units Sold", secondary_y=True, showgrid=False)
    return ChartBundle(title="Peak 1-Minute Order Bursts", figure=fig, dataframe=df)


def _build_sales_trend(payload: dict[str, Any]) -> ChartBundle | None:
    mode = payload.get("mode")
    rows = payload.get("breakdown") or []
    if mode not in ("daily_trend", "hourly_heatmap") or len(rows) < 2:
        return None

    df = pd.DataFrame(rows)
    for col in ("valid_orders", "units_sold", "net_revenue", "gross_profit"):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    if mode == "daily_trend":
        df["bucket"] = pd.to_datetime(df["bucket"], errors="coerce")
        df = df.dropna(subset=["bucket"]).sort_values("bucket")
        x_vals, x_label = df["bucket"], "Date"
        title_suffix = "Daily Revenue, Gross Profit & Orders"
    else:
        df["bucket"] = pd.to_numeric(df["bucket"], errors="coerce")
        df = df.dropna(subset=["bucket"]).sort_values("bucket")
        x_vals = df["bucket"].astype(int).map(lambda h: f"{h:02d}:00")
        x_label = "Hour of Day (IST)"
        title_suffix = "Hourly Demand & Revenue Profile"

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Bar(x=x_vals, y=df["net_revenue"], name="Net Revenue (₹)", marker_color="#2563eb"), secondary_y=False)
    if "gross_profit" in df:
        fig.add_trace(go.Bar(x=x_vals, y=df["gross_profit"], name="Gross Profit (₹)", marker_color="#10b981"), secondary_y=False)
    fig.add_trace(
        go.Scatter(
            x=x_vals,
            y=df["valid_orders"],
            name="Valid Orders",
            mode="lines+markers",
            line=dict(color="#ef4444", width=2.5),
        ),
        secondary_y=True,
    )
    store = payload.get("store", "Dark Store")
    _apply_standard_layout(fig, f"{store} — {title_suffix}", x_label, "Amount (₹ INR)")
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="Order Count", secondary_y=True, showgrid=False, rangemode="tozero")
    return ChartBundle(title=title_suffix, figure=fig, dataframe=df)


def _build_hourly_sla(payload: dict[str, Any]) -> ChartBundle | None:
    rows = payload.get("hourly") or []
    if len(rows) < 2:
        return None

    df = pd.DataFrame(rows)
    df["order_hour"] = pd.to_numeric(df["order_hour"], errors="coerce")
    for col in ("delivered_orders", "cancelled_orders", "avg_delivery_mins", "p90_delivery_mins"):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["order_hour"]).sort_values("order_hour")
    hour_labels = df["order_hour"].astype(int).map(lambda h: f"{h:02d}:00")

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=hour_labels,
            y=df["delivered_orders"],
            name="Delivered Orders",
            marker_color="rgba(148, 163, 184, 0.35)",
        ),
        secondary_y=True,
    )
    fig.add_trace(
        go.Scatter(
            x=hour_labels,
            y=df["avg_delivery_mins"],
            name="Avg Delivery (min)",
            mode="lines+markers",
            line=dict(color="#2563eb", width=3),
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=hour_labels,
            y=df["p90_delivery_mins"],
            name="P90 Delivery (min)",
            mode="lines+markers",
            line=dict(color="#dc2626", width=2.5, dash="dot"),
        ),
        secondary_y=False,
    )
    fig.add_hline(
        y=15,
        line_dash="dash",
        line_color="#f59e0b",
        annotation_text="15-min SLA Target",
        annotation_position="top right",
        secondary_y=False,
    )
    store = payload.get("store", "Dark Store")
    _apply_standard_layout(fig, f"{store} — Hourly Delivery SLA & Tail Latency", "Hour of Day (IST)", "Delivery Time (mins)")
    fig.update_yaxes(title_text="Delivered Orders", secondary_y=True, showgrid=False, rangemode="tozero")
    fig.update_yaxes(rangemode="tozero", secondary_y=False)
    return ChartBundle(title="Hourly Delivery SLA & Tail Latency", figure=fig, dataframe=df)


# =========================================================================== #
# B. NON-TIME-SERIES ANALYTICAL CHARTS
# =========================================================================== #
def _build_category_stockout_heatmap(payload: dict[str, Any]) -> ChartBundle | None:
    items = payload.get("items") or []
    if not items:
        return None

    df = pd.DataFrame(items)
    if "category" not in df or "stock_status" not in df:
        return None

    store = payload.get("store", "Dark Store")
    pivot = pd.crosstab(df["category"], df["stock_status"])

    # Keep canonical severity column order (only statuses present, or full 5 if summary)
    present_cols = [c for c in STOCK_STATUS_ORDER if c in pivot.columns]
    if payload.get("mode") == "summary":
        pivot = pivot.reindex(columns=STOCK_STATUS_ORDER, fill_value=0)
    else:
        pivot = pivot.reindex(columns=present_cols, fill_value=0)

    # Sort categories with the highest OOS + REORDER risk at the top
    risk_cols = [c for c in ("OUT_OF_STOCK", "REORDER") if c in pivot.columns]
    if risk_cols:
        pivot["_risk"] = pivot[risk_cols].sum(axis=1)
        pivot = pivot.sort_values("_risk", ascending=True).drop(columns=["_risk"])

    if pivot.shape[1] == 1:
        # Single-status filter (e.g., oos only): crisp horizontal bar chart
        status_col = pivot.columns[0]
        fig = go.Figure(
            go.Bar(
                x=pivot[status_col],
                y=pivot.index,
                orientation="h",
                marker_color="#dc2626" if status_col == "OUT_OF_STOCK" else "#f59e0b",
                text=pivot[status_col],
                textposition="outside",
            )
        )
        _apply_standard_layout(
            fig,
            f"{store} — {status_col.replace('_', ' ').title()} SKUs by Category",
            "SKU Count",
            "Category",
            height=max(360, 38 * len(pivot)),
        )
        fig.update_layout(hovermode="y unified")
        return ChartBundle(title=f"Category {status_col.replace('_', ' ').title()} Breakdown", figure=fig, dataframe=pivot.reset_index())

    fig = go.Figure(
        data=go.Heatmap(
            z=pivot.values,
            x=[c.replace("_", " ").title() for c in pivot.columns],
            y=pivot.index.tolist(),
            colorscale="YlOrRd",
            text=pivot.values,
            texttemplate="%{text}",
            textfont=dict(size=12),
            colorbar=dict(title="SKU Count"),
            hovertemplate="Category: %{y}<br>Status: %{x}<br>SKUs: %{z}<extra></extra>",
        )
    )
    _apply_standard_layout(
        fig,
        f"{store} — Category Stockout & Inventory Health Heatmap",
        "Stock Health Status",
        "Product Category",
        height=max(400, 36 * len(pivot)),
    )
    fig.update_layout(hovermode="closest")
    return ChartBundle(title="Category Stockout Heatmap", figure=fig, dataframe=pivot.reset_index())


def _build_abc_pareto_chart(payload: dict[str, Any]) -> ChartBundle | None:
    items = payload.get("items") or []
    if len(items) < 2:
        return None

    df = pd.DataFrame(items)
    for col in ("net_revenue", "gross_profit", "cumulative_rev_pct", "units_sold"):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.sort_values("net_revenue", ascending=False)

    color_map = {"A": "#2563eb", "B": "#f59e0b", "C": "#94a3b8"}
    bar_colors = [color_map.get(str(c), "#2563eb") for c in df.get("abc_class", ["A"] * len(df))]

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=df["product_name"],
            y=df["net_revenue"],
            name="Net Revenue (₹)",
            marker_color=bar_colors,
            customdata=df[["abc_class", "gross_profit"]],
            hovertemplate="<b>%{x}</b><br>Revenue: ₹%{y:,.2f}<br>Gross Profit: ₹%{customdata[1]:,.2f}<br>ABC Class: %{customdata[0]}<extra></extra>",
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=df["product_name"],
            y=df["cumulative_rev_pct"],
            name="Cumulative Revenue %",
            mode="lines+markers",
            line=dict(color="#dc2626", width=3),
        ),
        secondary_y=True,
    )
    fig.add_hline(
        y=80,
        line_dash="dash",
        line_color="#16a34a",
        annotation_text="80% Pareto Cutoff (Class A)",
        annotation_position="bottom right",
        secondary_y=True,
    )
    store = payload.get("store", "Dark Store")
    _apply_standard_layout(fig, f"{store} — ABC Pareto Revenue Analysis", "Product (SKU)", "Net Revenue (₹ INR)", height=470)
    fig.update_xaxes(tickangle=-35)
    fig.update_yaxes(title_text="Cumulative Revenue (%)", range=[0, 105], secondary_y=True, showgrid=False)
    return ChartBundle(title="ABC Pareto Revenue & Cumulative %", figure=fig, dataframe=df)


def _build_sku_or_category_bar(payload: dict[str, Any]) -> ChartBundle | None:
    mode = payload.get("mode")
    store = payload.get("store", "Dark Store")

    if mode == "dead_stock":
        rows = payload.get("dead_stock_skus") or []
        if not rows:
            return None
        df = pd.DataFrame(rows)
        df["locked_capital_cost"] = pd.to_numeric(df["locked_capital_cost"], errors="coerce").fillna(0)
        df = df.sort_values("locked_capital_cost", ascending=True).tail(20)
        fig = go.Figure(
            go.Bar(
                x=df["locked_capital_cost"],
                y=df["product_name"],
                orientation="h",
                marker_color="#ef4444",
                text=df["locked_capital_cost"].map(lambda v: f"₹{v:,.0f}"),
                textposition="outside",
            )
        )
        _apply_standard_layout(fig, f"{store} — Dead Stock Locked Capital (₹)", "Locked Capital at Cost (₹)", "SKU", height=max(380, 32 * len(df)))
        fig.update_layout(hovermode="y unified")
        return ChartBundle(title="Dead Stock Locked Capital", figure=fig, dataframe=df.sort_values("locked_capital_cost", ascending=False))

    if mode == "category_mix":
        rows = payload.get("breakdown") or []
        if not rows:
            return None
        df = pd.DataFrame(rows)
        for col in ("net_revenue", "gross_profit", "units_sold"):
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
        df = df.sort_values("net_revenue", ascending=True)
        fig = go.Figure()
        fig.add_trace(go.Bar(y=df["bucket"], x=df["net_revenue"], name="Net Revenue (₹)", orientation="h", marker_color="#2563eb"))
        fig.add_trace(go.Bar(y=df["bucket"], x=df["gross_profit"], name="Gross Profit (₹)", orientation="h", marker_color="#10b981"))
        _apply_standard_layout(fig, f"{store} — Category Revenue & Gross Profit Mix", "Amount (₹ INR)", "Category", height=max(380, 38 * len(df)))
        fig.update_layout(barmode="group", hovermode="y unified")
        return ChartBundle(title="Category Revenue & Profit Mix", figure=fig, dataframe=df.sort_values("net_revenue", ascending=False))

    if mode == "sku_ranking":
        rows = payload.get("items") or []
        if not rows:
            return None
        df = pd.DataFrame(rows)
        for col in ("net_revenue", "gross_profit", "gross_margin_pct"):
            if col in df:
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
        df_plot = df.iloc[::-1]  # Keep top-ranked at top of horizontal bar
        fig = go.Figure()
        fig.add_trace(go.Bar(y=df_plot["product_name"], x=df_plot["net_revenue"], name="Net Revenue (₹)", orientation="h", marker_color="#2563eb"))
        fig.add_trace(go.Bar(y=df_plot["product_name"], x=df_plot["gross_profit"], name="Gross Profit (₹)", orientation="h", marker_color="#10b981"))
        _apply_standard_layout(fig, f"{store} — Top SKU Revenue vs. Gross Profit", "Amount (₹ INR)", "Product", height=max(400, 38 * len(df_plot)))
        fig.update_layout(barmode="group", hovermode="y unified")
        return ChartBundle(title="Top SKU Performance", figure=fig, dataframe=df)

    return None


def _build_expiry_risk_chart(payload: dict[str, Any]) -> ChartBundle | None:
    batches = payload.get("batches") or []
    if not batches:
        return None

    df = pd.DataFrame(batches)
    df["days_left"] = pd.to_numeric(df["days_left"], errors="coerce").fillna(0)
    df["cost_at_risk"] = pd.to_numeric(df["cost_at_risk"], errors="coerce").fillna(0)

    def _urgency(d: float) -> str:
        if d < 0:
            return "Expired"
        if d <= 1:
            return "≤ 1 Day (Critical)"
        if d <= 3:
            return "2–3 Days (Watch)"
        return "4+ Days"

    df["urgency"] = df["days_left"].map(_urgency)
    grouped = df.groupby(["category", "urgency"], as_index=False)["cost_at_risk"].sum()
    cat_order = grouped.groupby("category")["cost_at_risk"].sum().sort_values(ascending=True).index.tolist()

    palette = {
        "Expired": "#7f1d1d",
        "≤ 1 Day (Critical)": "#dc2626",
        "2–3 Days (Watch)": "#f59e0b",
        "4+ Days": "#3b82f6",
    }

    fig = go.Figure()
    for bucket, color in palette.items():
        sub = grouped[grouped["urgency"] == bucket]
        if sub.empty:
            continue
        fig.add_trace(
            go.Bar(
                y=sub["category"],
                x=sub["cost_at_risk"],
                name=bucket,
                orientation="h",
                marker_color=color,
            )
        )
    store = payload.get("store", "Dark Store")
    _apply_standard_layout(fig, f"{store} — Spoilage Cost Exposure by Category", "Cost at Risk (₹ INR)", "Category", height=max(360, 42 * len(cat_order)))
    fig.update_layout(barmode="stack", hovermode="y unified", yaxis=dict(categoryorder="array", categoryarray=cat_order))
    return ChartBundle(title="Expiry Spoilage Exposure by Category", figure=fig, dataframe=df)


def _build_replenishment_chart(payload: dict[str, Any]) -> ChartBundle | None:
    records = payload.get("records") or []
    if not records:
        return None

    mode = payload.get("mode")
    df = pd.DataFrame(records)
    store = payload.get("store", "Dark Store")

    if mode == "po_draft":
        df["po_cost_inr"] = pd.to_numeric(df["po_cost_inr"], errors="coerce").fillna(0)
        sup = (
            df.groupby("supplier_name", as_index=False)
            .agg(total_po_cost=("po_cost_inr", "sum"), sku_count=("sku", "count"), lead_time_hours=("lead_time_hours", "first"))
            .sort_values("total_po_cost", ascending=True)
        )
        fig = go.Figure(
            go.Bar(
                y=sup["supplier_name"],
                x=sup["total_po_cost"],
                orientation="h",
                marker_color="#2563eb",
                text=sup.apply(lambda r: f"₹{r['total_po_cost']:,.0f} ({int(r['sku_count'])} SKUs)", axis=1),
                textposition="outside",
            )
        )
        _apply_standard_layout(fig, f"{store} — Restock PO Value by Supplier", "Estimated PO Cost (₹ INR)", "Supplier", height=max(360, 45 * len(sup)))
        fig.update_layout(hovermode="y unified")
        return ChartBundle(title="Supplier Restock PO Spend", figure=fig, dataframe=sup.sort_values("total_po_cost", ascending=False))

    if mode in ("doi_and_leadtime_risk", "supplier_scorecard"):
        df["lead_time_hours"] = pd.to_numeric(df["lead_time_hours"], errors="coerce")
        df["hours_of_cover"] = pd.to_numeric(df["hours_of_cover"], errors="coerce")
        valid = df.dropna(subset=["lead_time_hours", "hours_of_cover"])
        if valid.empty:
            return None

        colors = ["#dc2626" if bool(r) else "#10b981" for r in valid["stockout_before_delivery_risk"]]
        fig = go.Figure(
            go.Scatter(
                x=valid["lead_time_hours"],
                y=valid["hours_of_cover"],
                mode="markers",
                text=valid["product_name"],
                marker=dict(size=12, color=colors, line=dict(width=1, color="#ffffff")),
                customdata=valid[["supplier_name", "qty_available", "reliability_score"]],
                hovertemplate=(
                    "<b>%{text}</b><br>Supplier: %{customdata[0]}<br>"
                    "Lead Time: %{x}h | Stock Cover: %{y:.1f}h<br>"
                    "Live Qty: %{customdata[1]} | Reliability: %{customdata[2]}<extra></extra>"
                ),
            )
        )
        max_axis = float(max(valid["lead_time_hours"].max(), valid["hours_of_cover"].max())) * 1.05
        fig.add_trace(
            go.Scatter(
                x=[0, max_axis],
                y=[0, max_axis],
                mode="lines",
                name="Stockout Danger Line (Cover = Lead Time)",
                line=dict(color="#dc2626", dash="dash"),
            )
        )
        _apply_standard_layout(
            fig,
            f"{store} — Stock Cover vs. Supplier Lead Time (Red = Stockout Risk)",
            "Supplier Lead Time (Hours)",
            "Remaining Stock Cover (Hours)",
        )
        fig.update_layout(hovermode="closest")
        return ChartBundle(title="Lead-Time Stockout Risk Matrix", figure=fig, dataframe=valid)

    return None


def _build_basket_chart(payload: dict[str, Any]) -> ChartBundle | None:
    mode = payload.get("mode")
    store = payload.get("store", "Dark Store")

    if mode == "basket_economics":
        econ = payload.get("economics") or {}
        if not econ:
            return None
        tiers = pd.DataFrame(
            [
                {"tier": "< ₹100", "orders": int(econ.get("tier_under_100") or 0)},
                {"tier": "₹100 – ₹299", "orders": int(econ.get("tier_100_to_299") or 0)},
                {"tier": "₹300 – ₹499", "orders": int(econ.get("tier_300_to_499") or 0)},
                {"tier": "₹500+", "orders": int(econ.get("tier_500_plus") or 0)},
            ]
        )
        fig = go.Figure(
            go.Bar(
                x=tiers["tier"],
                y=tiers["orders"],
                marker_color=["#94a3b8", "#3b82f6", "#10b981", "#8b5cf6"],
                text=tiers["orders"],
                textposition="outside",
            )
        )
        _apply_standard_layout(fig, f"{store} — Order Value Tier Distribution", "Order Value Tier", "Order Count")
        return ChartBundle(title="Order Value Tier Distribution", figure=fig, dataframe=tiers)

    if mode == "bought_together":
        pairs = payload.get("pairs") or []
        if not pairs:
            return None
        df = pd.DataFrame(pairs)
        df["pair"] = df["product_a"].astype(str) + " + " + df["product_b"].astype(str)
        df["co_occurrence_orders"] = pd.to_numeric(df["co_occurrence_orders"], errors="coerce").fillna(0)
        df_plot = df.sort_values("co_occurrence_orders", ascending=True)
        fig = go.Figure(
            go.Bar(
                y=df_plot["pair"],
                x=df_plot["co_occurrence_orders"],
                orientation="h",
                marker_color="#8b5cf6",
                text=df_plot["co_occurrence_orders"],
                textposition="outside",
            )
        )
        _apply_standard_layout(fig, f"{store} — Frequently Bought Together (Rack Slotting)", "Co-Occurrence Orders", "Product Pair", height=max(380, 34 * len(df_plot)))
        fig.update_layout(hovermode="y unified")
        return ChartBundle(title="Frequently Bought Together Pairs", figure=fig, dataframe=df)

    if mode == "anchor_penetration":
        anchors = payload.get("anchors") or []
        if not anchors:
            return None
        df = pd.DataFrame(anchors)
        df["basket_penetration_pct"] = pd.to_numeric(df["basket_penetration_pct"], errors="coerce").fillna(0)
        df_plot = df.sort_values("basket_penetration_pct", ascending=True)
        fig = go.Figure(
            go.Bar(
                y=df_plot["product_name"],
                x=df_plot["basket_penetration_pct"],
                orientation="h",
                marker_color="#0ea5e9",
                text=df_plot["basket_penetration_pct"].map(lambda v: f"{v:.1f}%"),
                textposition="outside",
            )
        )
        _apply_standard_layout(fig, f"{store} — Anchor SKU Basket Penetration (%)", "% of Valid Orders", "Product", height=max(380, 34 * len(df_plot)))
        fig.update_layout(hovermode="y unified")
        return ChartBundle(title="Anchor SKU Basket Penetration", figure=fig, dataframe=df)

    return None


def _build_cancellation_oos_chart(payload: dict[str, Any]) -> ChartBundle | None:
    rows = payload.get("cancelled_skus") or []
    if not rows:
        return None
    df = pd.DataFrame(rows)
    for col in ("cancelled_order_hits", "current_live_qty", "reorder_level"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
    df_plot = df.sort_values("cancelled_order_hits", ascending=True).tail(15)
    colors = [
        "#dc2626" if q <= r else "#3b82f6"
        for q, r in zip(df_plot["current_live_qty"], df_plot["reorder_level"])
    ]
    fig = go.Figure(
        go.Bar(
            y=df_plot["product_name"],
            x=df_plot["cancelled_order_hits"],
            orientation="h",
            marker_color=colors,
            text=df_plot.apply(lambda r: f"{int(r['cancelled_order_hits'])} hits (live: {int(r['current_live_qty'])})", axis=1),
            textposition="outside",
        )
    )
    store = payload.get("store", "Dark Store")
    _apply_standard_layout(
        fig,
        f"{store} — SKUs in Cancelled Orders (Red = Currently Low/OOS)",
        "Cancelled Order Appearances",
        "Product",
        height=max(380, 34 * len(df_plot)),
    )
    fig.update_layout(hovermode="y unified")
    return ChartBundle(title="OOS-Linked Cancellation Diagnostics", figure=fig, dataframe=df)


# =========================================================================== #
# C. TIER-2 AD-HOC SQL AUTO-DETECTOR (TIME-SERIES OR CATEGORICAL BAR)
# =========================================================================== #
def _build_adhoc_sql_chart(payload: dict[str, Any]) -> ChartBundle | None:
    rows = payload.get("rows") or []
    if len(rows) < 2 or not isinstance(rows[0], dict):
        return None

    df = pd.DataFrame(rows)
    store = payload.get("store", "Dark Store")

    # 1. Try time-series line chart first
    time_col = next((c for c in df.columns if any(h in c.lower() for h in TIME_COL_HINTS)), None)
    if time_col:
        is_hour = "hour" in time_col.lower()
        x_series = pd.to_numeric(df[time_col], errors="coerce") if is_hour else pd.to_datetime(df[time_col], errors="coerce")
        if x_series.notna().sum() >= 2:
            df_ts = df.copy()
            df_ts[time_col] = x_series
            df_ts = df_ts.dropna(subset=[time_col]).sort_values(time_col)
            metric_cols = []
            for col in df_ts.columns:
                if col == time_col or col.lower().endswith("_id"):
                    continue
                conv = pd.to_numeric(df_ts[col], errors="coerce")
                if conv.notna().sum() >= 2:
                    df_ts[col] = conv
                    metric_cols.append(col)
            if metric_cols:
                fig = go.Figure()
                for mcol in metric_cols[:3]:
                    fig.add_trace(
                        go.Scatter(
                            x=df_ts[time_col],
                            y=df_ts[mcol],
                            name=mcol.replace("_", " ").title(),
                            mode="lines+markers",
                            line=dict(width=2.5),
                        )
                    )
                _apply_standard_layout(fig, f"{store} — Custom Time-Series Analysis", time_col.replace("_", " ").title(), "Value")
                return ChartBundle(title="Custom Time-Series Trend", figure=fig, dataframe=df_ts)

    # 2. Fallback: Categorical bar chart if <= 25 rows with 1 label column + numeric metrics
    if len(df) <= 25:
        cat_cols, num_cols = [], []
        for col in df.columns:
            if col.lower().endswith("_id"):
                continue
            conv = pd.to_numeric(df[col], errors="coerce")
            if conv.notna().sum() == len(df):
                df[col] = conv
                num_cols.append(col)
            else:
                cat_cols.append(col)

        if cat_cols and num_cols:
            label_col = cat_cols[0]
            fig = go.Figure()
            for mcol in num_cols[:2]:
                fig.add_trace(go.Bar(x=df[label_col].astype(str), y=df[mcol], name=mcol.replace("_", " ").title()))
            _apply_standard_layout(fig, f"{store} — Custom SQL Comparison", label_col.replace("_", " ").title(), "Value")
            fig.update_layout(barmode="group")
            fig.update_xaxes(tickangle=-30)
            return ChartBundle(title="Custom SQL Chart", figure=fig, dataframe=df)

    return None


# =========================================================================== #
# D. PUBLIC ROUTER
# =========================================================================== #
def build_charts_from_audit(audit_steps: list[dict[str, Any]]) -> list[ChartBundle]:
    """Inspect all MCP tool outputs from an agent turn and generate interactive Plotly charts."""
    charts: list[ChartBundle] = []

    for step in audit_steps:
        tool_name = step.get("tool", "")
        payload = step.get("raw_payload")
        if not isinstance(payload, dict):
            continue

        mode = payload.get("mode") or step.get("args", {}).get("mode")
        try:
            bundle: ChartBundle | None = None

            if tool_name == "get_live_inventory_health":
                bundle = _build_category_stockout_heatmap(payload)

            elif tool_name == "get_batch_expiry_and_fefo":
                bundle = _build_expiry_risk_chart(payload)

            elif tool_name == "get_realtime_burn_rate_forecast":
                if mode == "depletion_curve":
                    bundle = _build_depletion_curve(payload)
                elif mode == "peak_order_minutes":
                    bundle = _build_peak_order_minutes(payload)

            elif tool_name == "get_replenishment_and_supplier_risk":
                bundle = _build_replenishment_chart(payload)

            elif tool_name == "get_sales_margin_and_assortment":
                if mode in ("daily_trend", "hourly_heatmap"):
                    bundle = _build_sales_trend(payload)
                elif mode == "abc_pareto":
                    bundle = _build_abc_pareto_chart(payload)
                elif mode in ("sku_ranking", "category_mix", "dead_stock"):
                    bundle = _build_sku_or_category_bar(payload)

            elif tool_name == "get_basket_and_affinity_metrics":
                bundle = _build_basket_chart(payload)

            elif tool_name == "get_fulfillment_sla_and_cancellations":
                if mode == "hourly_sla":
                    bundle = _build_hourly_sla(payload)
                elif mode == "cancellation_oos_audit":
                    bundle = _build_cancellation_oos_chart(payload)

            elif tool_name == "execute_readonly_analytics_sql":
                bundle = _build_adhoc_sql_chart(payload)

            if bundle is not None:
                charts.append(bundle)
        except Exception as exc:
            log.warning("Chart rendering skipped for %s (%s): %s", tool_name, mode, exc)

    return charts