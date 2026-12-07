"""Editorial panels and chart views; financial calculations stay in analytics."""

from base64 import b64encode
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analytics import Result, segment_summary


TEAL = "#087F77"
NAVY = "#183B54"
RED = "#AC4657"
AMBER = "#AD6628"
ASSETS = Path(__file__).resolve().parent / "assets"
COVER = b64encode((ASSETS / "fulfillment-cover.webp").read_bytes()).decode("ascii")
DELIVERY = b64encode((ASSETS / "delivery-editorial.webp").read_bytes()).decode("ascii")


def cover() -> None:
    st.html("""
<style>
.block-container { max-width: 1510px; padding-top: 2.35rem; padding-bottom: 3rem; }
.report-header, .operations-cover {
  border-radius: 20px; color: #f8faf5; overflow: hidden; background-color: #071c2a;
  background-size: cover; background-repeat: no-repeat; background-position: center 54%;
}
.report-header {
  min-height: clamp(218px, 22vw, 316px); display: flex; align-items: flex-end;
  padding: clamp(24px, 4vw, 56px); margin-bottom: 8px;
}
.report-header h1 { max-width: 680px; color: #fff; margin: 0; padding: 0;
  font-size: clamp(2.2rem, 5.4vw, 4.85rem); line-height: 0.97; letter-spacing: -0.055em; }
.report-header p { color: #e4edf0; margin: 16px 0 0; font-size: clamp(.96rem, 1.4vw, 1.16rem); }
.report-header .report-label { color: #f7c98f; margin: 0 0 15px; font-size: .75rem;
  font-weight: 750; letter-spacing: .15em; text-transform: uppercase; }
.operations-cover { min-height: 218px; display: flex; flex-direction: column;
  justify-content: flex-end; padding: 28px; background-position: center 55%; }
.operations-cover h2 { color: #fff; padding: 0; margin: 0; font-size: clamp(1.45rem, 3vw, 2.5rem); }
.operations-cover p { color: #f1f5f4; margin: 8px 0 0; max-width: 35rem; }
[data-testid="stMetric"] { background: #fff; border: 1px solid #dde5e4; border-top: 3px solid #81b0a9;
  padding: 13px 14px; min-height: 106px; border-radius: 14px; box-shadow: 0 2px 7px #17364b09; }
[data-testid="stMetricValue"] { font-size: clamp(1.02rem, 2.04vw, 1.76rem); letter-spacing: -.025em; }
[data-testid="stMetricLabel"] p { color: #3b5463; font-size: .8rem; font-weight: 640; }
[data-testid="stMetric"] [data-testid="stMetricValue"] > div { white-space: normal; overflow-wrap: anywhere; }
[data-testid="stVerticalBlockBorderWrapper"] > div { border-radius: 16px; }
[data-testid="stTabs"] [role="tablist"] { gap: .32rem; border-bottom: 1px solid #d7e2e2; }
[data-testid="stTabs"] [role="tab"] { padding-left: .75rem; padding-right: .75rem; }
[data-testid="stTabs"] [role="tab"] p { font-size: .88rem; font-weight: 650; }
@media (max-width: 670px) {
  .block-container { padding-top: 1.4rem; }
  .report-header { background-position: 60% center; }
  .operations-cover { min-height: 190px; }
}
</style>
""")
    st.html(f"""
<div class="report-header" style="background-image:linear-gradient(90deg,#051724ed,#051724aa 44%,#05172422),url(data:image/webp;base64,{COVER})">
  <div><p class="report-label">Executive performance review</p><h1>Commerce<br>Profitability</h1>
  <p>Follow the money from gross sales to contribution. Test what could improve it.</p></div>
</div>""")


def chart_layout(fig: go.Figure, *, height: int = 335) -> go.Figure:
    fig.update_layout(
        template="plotly_white", height=height, margin=dict(l=14, r=18, t=22, b=29),
        font=dict(color="#244252", family="Arial, sans-serif", size=12), paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff", hoverlabel=dict(font_size=13, bgcolor="#122f40", font_color="#ffffff"),
        modebar_remove=["toImage"], legend=dict(font=dict(size=11)),
    )
    fig.update_xaxes(gridcolor="#edf2f1", zerolinecolor="#b1c4c8", automargin=True)
    fig.update_yaxes(gridcolor="#edf2f1", zerolinecolor="#b1c4c8", automargin=True)
    return fig


def operations_cover() -> None:
    st.html(f"""
<div class="operations-cover" style="background-image:linear-gradient(90deg,#051724ef,#05172485 48%,#05172425),url(data:image/webp;base64,{DELIVERY})">
  <h2>Delivery &amp; returns</h2>
  <p>See how consistently orders arrive on time, why they come back, and where service issues are concentrated.</p>
</div>""")


def plot(fig: go.Figure, key: str, height: int = 335) -> None:
    st.plotly_chart(chart_layout(fig, height=height), width="stretch", key=key)


def operations(orders: pd.DataFrame) -> None:
    operations_cover()
    left, right = st.columns(2)
    with left, st.container(border=True):
        st.subheader("Delivery against promise")
        if "OnTime" not in orders or not orders["OnTime"].notna().any():
            st.info("Upload actual and promised delivery hours to see the delivery mix.")
        else:
            counts = orders["OnTime"].dropna().value_counts().reindex([True, False], fill_value=0)
            pie = go.Figure(go.Pie(
                labels=["On time", "Late"], values=counts, sort=False, hole=.73,
                marker=dict(colors=[TEAL, AMBER]), textinfo="none",
                hovertemplate="%{label}: %{value:,} orders (%{percent})<extra></extra>",
            ))
            pie.add_annotation(text=f"<b>{counts.iloc[0] / counts.sum():.1%}</b><br>on time", showarrow=False, font=dict(size=18))
            pie.update_layout(legend=dict(orientation="h", x=.5, xanchor="center", y=-.06))
            plot(pie, "delivery_mix", 290)
            st.caption(f"{counts.sum():,} orders with both delivery times; late means actual exceeds promised.")
    with right, st.container(border=True):
        st.subheader("Why orders came back")
        returned = orders.loc[orders["Returned"]]
        if returned.empty or "Return_Reason" not in returned:
            st.info("Return reasons are not available for the current selection.")
        else:
            reasons = segment_summary(returned, "Return_Reason").nlargest(8, "Orders").iloc[::-1]
            bars = go.Figure(go.Bar(
                x=reasons["Orders"], y=reasons.index, orientation="h", marker_color=AMBER,
                customdata=reasons["Booked"],
                hovertemplate="%{y}<br>%{x:,} orders<br>₹%{customdata:,.2f} refunded<extra></extra>",
            ))
            bars.update_xaxes(title="Returned orders", tickformat=",d")
            bars.update_yaxes(type="category")
            plot(bars, "return_reasons", 290)
            st.caption("Up to eight reasons ranked by orders. Missing reasons are shown as not provided.")

    if "Customer_Rating" in orders and orders["Customer_Rating"].notna().any():
        with st.container(border=True):
            st.subheader("Customer rating distribution")
            labels = ["1 to <2", "2 to <3", "3 to <4", "4 to <5", "5"]
            bands = pd.cut(orders["Customer_Rating"], [1, 2, 3, 4, 5, 6], right=False, labels=labels)
            fig = go.Figure()
            for label, status, color in (("Kept", False, TEAL), ("Returned", True, RED)):
                counts = bands[orders["Returned"].eq(status)].value_counts().reindex(labels, fill_value=0)
                fig.add_bar(x=labels, y=counts, name=label, marker_color=color,
                            hovertemplate="%{x}: %{y:,} ratings<extra>%{fullData.name}</extra>")
            fig.update_layout(barmode="stack", legend=dict(orientation="h", y=1.13))
            fig.update_yaxes(title="Orders with a rating")
            plot(fig, "rating_mix", 300)
            st.caption("Valid ratings only. This comparison is descriptive; it does not establish why an order was returned.")


def segment_map(summary: pd.DataFrame) -> None:
    points = summary.dropna(subset=["Margin"]).nlargest(60, "Revenue")
    if points.empty:
        return
    with st.container(border=True):
        st.subheader("Revenue vs. contribution margin")
        fig = go.Figure(go.Scatter(
            x=points["Revenue"], y=points["Margin"], mode="markers", text=points.index,
            customdata=points[["Orders", "Profit", "Return rate"]],
            marker=dict(size=9 + 26 * np.sqrt(points["Orders"] / points["Orders"].max()),
                        color=np.where(points["Profit"].lt(0), RED, TEAL), opacity=.77,
                        line=dict(width=1, color="#ffffff")),
            hovertemplate=("<b>%{text}</b><br>Revenue: ₹%{x:,.2f}<br>Margin: %{y:.2%}"
                           "<br>Orders: %{customdata[0]:,}<br>Contribution: ₹%{customdata[1]:,.2f}"
                           "<br>Return rate: %{customdata[2]:.2%}<extra></extra>"),
        ))
        fig.add_hline(y=0, line_dash="dot", line_color="#788e99")
        fig.update_xaxes(title="Recognized revenue (₹)", tickformat="~s", rangemode="tozero")
        fig.update_yaxes(title="Contribution margin", tickformat=".0%")
        plot(fig, "segment_opportunities", 350)
        st.caption("Larger bubbles represent more orders. Red indicates negative contribution. Up to 60 positive-revenue segments, ranked by revenue.")


def scenario_bridge(base: Result, scenario: Result) -> None:
    with st.container(border=True):
        st.subheader("What drives the modeled change?")
        labels = ["Historical", "Revenue<br>recovered", "Delivery<br>savings", "Handling<br>savings", "Modeled"]
        changes = [scenario.revenue - base.revenue, base.delivery - scenario.delivery, base.handling - scenario.handling]
        fig = go.Figure(go.Waterfall(
            x=labels, y=[base.profit, *changes, 0],
            customdata=[base.profit, *changes, scenario.profit],
            measure=["absolute", "relative", "relative", "relative", "total"],
            increasing=dict(marker=dict(color=TEAL)), decreasing=dict(marker=dict(color=RED)),
            totals=dict(marker=dict(color=NAVY)), connector=dict(line=dict(color="#8cabb2")),
            hovertemplate="%{x}: ₹%{customdata:,.2f}<extra></extra>",
        ))
        fig.update_yaxes(title="Contribution (₹)", tickformat="~s")
        plot(fig, "scenario_bridge", 294)
        st.caption("Recovered revenue combines markdown and refund effects after their interaction. Product cost stays fixed.")
