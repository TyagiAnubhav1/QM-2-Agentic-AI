"""Run with the project interpreter: python -m streamlit run app.py."""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analytics import DIMENSIONS, LEVERS, REQUIRED, DataError, Portfolio, load_orders, seek_goal, segment_summary
from visuals import AMBER, NAVY, RED, TEAL, chart_layout, cover, operations, operations_cover, plot, scenario_bridge, segment_map


st.set_page_config(page_title="Commerce Profitability", page_icon="📊", layout="wide", initial_sidebar_state="expanded")
cover()


def money(value: float) -> str:
    sign = "−" if value < 0 else ""
    return f"{sign}₹{abs(value):,.2f}"


def compact(value: float) -> str:
    magnitude = abs(value)
    sign = "−" if value < 0 else ""
    for unit, scale in (("cr", 10_000_000), ("L", 100_000), ("k", 1_000)):
        if magnitude >= scale:
            return f"{sign}₹{magnitude / scale:,.2f} {unit}"
    return money(value)


def percent(value: float) -> str:
    return f"{value:.2%}" if np.isfinite(value) else "—"


def show_filters(orders: pd.DataFrame) -> pd.DataFrame:
    st.sidebar.header("Filters")
    selection = pd.Series(True, index=orders.index)
    if "Date" in orders and orders["Date"].notna().any():
        start, end = orders["Date"].min().date(), orders["Date"].max().date()
        selected_dates = st.sidebar.date_input(
            "Order dates", (start, end), min_value=start, max_value=end, key="scope_dates",
        )
        if len(selected_dates) == 2 and selected_dates != (start, end):
            selection &= orders["Date"].between(*map(pd.Timestamp, selected_dates))
        elif len(selected_dates) != 2:
            st.sidebar.caption("Select both dates to apply the date filter.")
    for column, label in DIMENSIONS.items():
        if column in orders:
            selected = st.sidebar.multiselect(
                label, sorted(orders[column].unique()), key=f"scope_{column}",
                placeholder=f"All {label.lower()} values",
            )
            if selected:
                selection &= orders[column].isin(selected)
    status = st.sidebar.selectbox("Return status", ["All orders", "Kept orders", "Returned orders"], key="scope_status")
    if status != "All orders":
        selection &= orders["Returned"].eq(status == "Returned orders")
    st.sidebar.caption(f"{selection.sum():,} of {len(orders):,} orders selected")
    return orders.loc[selection]


def performance(orders: pd.DataFrame, portfolio: Portfolio) -> None:
    base = portfolio.base
    st.subheader("Historical performance")
    metrics = st.columns(5)
    metrics[0].metric("Gross sales", compact(base.gross), help=money(base.gross))
    metrics[1].metric("Recognized revenue", compact(base.revenue), help=money(base.revenue))
    metrics[2].metric("Contribution profit", compact(base.profit), help=money(base.profit))
    metrics[3].metric("Contribution margin", percent(base.margin), help="Contribution profit ÷ recognized revenue.")
    metrics[4].metric("Return rate", percent(base.return_rate), help="Returned orders ÷ selected orders.")
    st.caption(f"{base.orders:,} orders · {orders['Units'].sum():,.0f} units · {compact(base.booked)} booked sales before refunds")

    operational = st.columns(3)
    ratings = orders["Customer_Rating"].dropna() if "Customer_Rating" in orders else pd.Series(dtype=float)
    on_time = orders["OnTime"].dropna() if "OnTime" in orders else pd.Series(dtype=float)
    hours = orders["Actual_Delivery_Hours"].dropna() if "Actual_Delivery_Hours" in orders else pd.Series(dtype=float)
    operational[0].metric("Average satisfaction", f"{ratings.mean():.2f} / 5" if len(ratings) else "—")
    operational[0].caption(f"{len(ratings):,} valid ratings" if len(ratings) else "No valid ratings supplied")
    operational[1].metric("On-time delivery", percent(on_time.mean()) if len(on_time) else "—")
    operational[1].caption(f"{len(on_time):,} orders with both delivery times" if len(on_time) else "No paired delivery times")
    operational[2].metric("Average delivery time", f"{hours.mean():.1f} h" if len(hours) else "—")
    operational[2].caption(f"{len(hours):,} orders with actual times" if len(hours) else "No actual times supplied")

    bridge, comparison = st.columns([1.12, 1])
    with bridge, st.container(border=True):
        st.subheader("Sales-to-profit bridge")
        names = ["Gross", "Discounts", "Refunds", "Product", "Delivery", "Returns<br>handling", "Profit"]
        values = [base.gross, -base.discount, -base.refunds, -base.product_cost, -base.delivery, -base.handling, 0]
        waterfall = go.Figure(go.Waterfall(
            x=names, y=values, measure=["absolute"] + ["relative"] * 5 + ["total"],
            customdata=[*values[:-1], base.profit],
            totals=dict(marker=dict(color=TEAL)), increasing=dict(marker=dict(color=NAVY)),
            decreasing=dict(marker=dict(color=AMBER)), connector=dict(line=dict(color="#9BB0BD")),
            hovertemplate="%{x}: ₹%{customdata:,.2f}<extra></extra>",
        ))
        waterfall.update_yaxes(tickformat="~s", title="₹")
        st.plotly_chart(chart_layout(waterfall), width="stretch", key="bridge")
        st.caption("Subtract markdowns, refunded sales and costs to arrive at contribution.")
    with comparison, st.container(border=True):
        if "Date" in orders and orders["Date"].notna().any():
            st.subheader("Revenue and profit over time")
            daily = segment_summary(orders, "Date").sort_index()
            figure = go.Figure()
            for field, color in (("Revenue", NAVY), ("Profit", TEAL)):
                figure.add_scatter(x=daily.index, y=daily[field], name=field, mode="lines+markers",
                                   line=dict(color=color, width=2.5), marker=dict(size=4),
                                   fill="tozeroy" if field == "Revenue" else None,
                                   fillcolor="#dcebe8" if field == "Revenue" else None,
                                   hovertemplate="₹%{y:,.2f}")
            figure.update_yaxes(tickformat="~s", title="₹")
            figure.update_layout(legend=dict(orientation="h", y=1.13), hovermode="x unified")
            st.plotly_chart(chart_layout(figure), width="stretch", key="trend")
            st.caption("Orders without a valid date are omitted from this chart only.")
        else:
            st.subheader("Profit by return status")
            profits = orders.groupby("Returned")["Profit"].sum().reindex([False, True], fill_value=0)
            fig = go.Figure(go.Bar(x=["Kept", "Returned"], y=profits, marker_color=[TEAL, RED]))
            st.plotly_chart(chart_layout(fig), width="stretch", key="cohorts")


def management_insights(orders: pd.DataFrame, portfolio: Portfolio) -> None:
    base = portfolio.base
    st.subheader("Management Insights")
    returned = orders.loc[orders["Returned"]]
    loss_orders = int(orders["Profit"].lt(0).sum())
    st.write(
        f"**Profit conversion.** {money(base.gross)} in gross sales produced {money(base.revenue)} in recognized "
        f"revenue and {money(base.profit)} in contribution ({percent(base.margin)}). "
        f"{loss_orders:,} of {base.orders:,} orders had negative contribution."
    )
    if not returned.empty:
        st.write(
            f"**Returns.** {len(returned):,} orders ({percent(base.return_rate)}) were returned. "
            f"They reversed {money(base.refunds)} of revenue and contributed {money(returned['Profit'].sum())} "
            f"after costs. Review return reasons and service processes in high-volume segments before piloting a fix."
        )
        if "Return_Reason" in returned:
            reasons = returned["Return_Reason"].value_counts().drop("(Not provided)", errors="ignore")
            if not reasons.empty:
                st.text(f"Most frequent recorded return reason: {reasons.index[0]} ({reasons.iloc[0]:,} orders)")
    else:
        st.write("**Returns.** No returned orders were observed in this selection; the model shows no return-prevention benefit.")

    ranked = []
    for column, label in DIMENSIONS.items():
        if column not in orders:
            continue
        segments = segment_summary(orders, column)
        if len(segments) < 2:
            continue
        weakest = segments.sort_values("Profit").iloc[0]
        if weakest["Profit"] < 0:
            ranked.append((label, weakest))
    if ranked:
        label, weakest = min(ranked, key=lambda record: record[1]["Profit"])
        st.write("**Largest negative segment total across available dimensions.**")
        st.text(f"{label}: {weakest.name} · {money(weakest['Profit'])} across {weakest['Orders']:,.0f} orders")
        st.write(f"That segment booked **{money(weakest['Booked'])}** before refunds, with a "
                 f"**{percent(weakest['Margin'])}** margin and **{percent(weakest['Return rate'])}** return rate. "
                 "Compare its markdowns and returns with the rest of the selection before changing policy.")
        st.caption("Dimensions overlap. Do not add losses across categories, products, campaigns, channels and cities.")
    elif any(column in orders for column in DIMENSIONS):
        st.write("**Segment profitability.** No negative aggregate was found in dimensions with multiple groups. "
                 "Use the drill-down to compare margins and order counts; positive groups can still contain loss-making orders.")

    def isolated_lift(index: int) -> float:
        changes = tuple(0.10 if index == position else 0.0 for position in range(3))
        return portfolio.simulate(changes).profit - base.profit

    priorities = sorted(((isolated_lift(i), label) for i, label in enumerate(LEVERS)), reverse=True)
    with st.container(border=True):
        st.subheader("Interventions to assess first")
        actions = {
            "Markdown reduction": "Review promotions in high-sales, low-margin segments; pilot smaller markdowns and measure volume response.",
            "Returns prevented": "Investigate defect, fit and expectation issues in high-return segments; measure prevention cost.",
            "Delivery cost reduction": "Compare fulfillment routes and carrier terms without compromising on-time performance.",
        }
        material = [(uplift, label) for uplift, label in priorities if uplift > 0.005]
        if material:
            visual, recommendations = st.columns([1.1, 1])
            with visual:
                values, labels = zip(*reversed(material))
                figure = go.Figure(go.Bar(
                    x=values, y=labels, orientation="h", marker_color=TEAL,
                    hovertemplate="%{y}<br>₹%{x:,.2f} modeled lift<extra></extra>",
                ))
                figure.update_xaxes(title="Modeled contribution lift (₹)", tickformat="~s")
                plot(figure, "intervention_lift", 248)
            with recommendations:
                for uplift, label in material:
                    st.write(f"**{label} · {compact(uplift)}**  \n{actions[label]}")
        else:
            st.write("None of the three modeled levers has a material 10% lift for this selection.")
        st.caption("Ranked by separate 10% sensitivities at fixed volume. The lifts are not additive or guaranteed; "
                   "use Scenario Lab to evaluate combinations and consider implementation costs.")


def segments(orders: pd.DataFrame) -> None:
    st.subheader("Segment profitability")
    options = [name for name in DIMENSIONS if name in orders]
    if not options:
        st.info("Include Category, Campaign, City, Product or Sales_Channel for segment drill-downs.")
        return
    settings = st.columns([1, 1, 1])
    column = settings[0].selectbox("Group orders by", options, format_func=DIMENSIONS.get, key="scope_group")
    metric = settings[1].selectbox(
        "Chart measure", ["Profit", "Margin", "Return rate", "Revenue", "Gross", "Orders"], key="scope_measure",
    )
    order = settings[2].selectbox("Show first", ["Lowest", "Highest"], key="scope_sort")
    summary = segment_summary(orders, column)
    segment_map(summary)
    shown = summary.dropna(subset=[metric]).sort_values(metric, ascending=order == "Lowest").head(12).iloc[::-1]
    if not shown.empty:
        as_percentage = metric in {"Margin", "Return rate"}
        fig = go.Figure(go.Bar(
            x=shown[metric], y=shown.index, orientation="h",
            marker_color=[RED if value < 0 else TEAL for value in shown[metric]],
            customdata=shown[["Orders", "Revenue"]],
            hovertemplate=("%{y}<br>" + metric + (": %{x:.2%}" if as_percentage else ": %{x:,.2f}")
                           + "<br>Orders: %{customdata[0]:,}<br>Revenue: ₹%{customdata[1]:,.2f}<extra></extra>"),
        ))
        fig.update_yaxes(type="category", automargin=True)
        fig.update_xaxes(tickformat=".0%" if as_percentage else ",~s", title=metric)
        st.plotly_chart(chart_layout(fig, height=max(260, 32 * len(shown) + 80)), width="stretch", key="segments_bar")
    else:
        st.info("This measure is undefined for all segments in the selection.")
    display = summary.drop(columns="Returns").rename(columns={
        "Gross": "Gross sales (₹)", "Booked": "Booked sales (₹)",
        "Revenue": "Revenue (₹)", "Profit": "Contribution (₹)",
    })
    display["Margin"] *= 100
    display["Return rate"] *= 100
    st.dataframe(display.sort_values("Contribution (₹)"), width="stretch", column_config={
        "Margin": st.column_config.NumberColumn("Margin", format="%.2f%%"),
        "Return rate": st.column_config.NumberColumn("Return rate", format="%.2f%%"),
    })
    if "Return_Reason" in orders and orders["Returned"].any():
        with st.expander("Return reasons"):
            by_reason = segment_summary(orders.loc[orders["Returned"]], "Return_Reason")
            display_reasons = by_reason[["Orders", "Booked", "Profit"]].rename(columns={
                "Orders": "Returned orders", "Booked": "Refunds (₹)", "Profit": "Contribution (₹)",
            })
            st.dataframe(display_reasons.sort_values("Returned orders", ascending=False), width="stretch")

    with st.expander("Discount and return diagnostics"):
        discounts = orders["Discount"].div(orders["Gross"].where(orders["Gross"].gt(0)))
        labels = ["0–5%", ">5–15%", ">15–30%", ">30–50%", ">50%"]
        bands = pd.cut(discounts, [-0.0001, .05, .15, .30, .50, 1], labels=labels)
        by_discount = segment_summary(orders.assign(Band=bands), "Band")
        if by_discount.empty:
            st.info("No orders have positive gross sales for a discount-band comparison.")
        else:
            figure = go.Figure()
            for measure, color in (("Margin", NAVY), ("Return rate", TEAL)):
                figure.add_scatter(x=by_discount.index, y=by_discount[measure], name=measure,
                                   mode="lines+markers", line=dict(color=color, width=2))
            figure.update_yaxes(tickformat=".0%")
            figure.update_layout(legend=dict(orientation="h", y=1.13))
            st.plotly_chart(chart_layout(figure, height=285), width="stretch", key="discount_plot")
            st.dataframe(by_discount[["Orders", "Revenue", "Profit"]], width="stretch")
        st.caption("Bands use the actual markdown as a share of gross sales. Product mix and other differences "
                   "can explain the patterns; this is not evidence that discounts cause returns or lower margins.")


def compare(base, scenario) -> pd.DataFrame:
    fields = [
        ("Gross sales", "gross", "money"), ("Discounts", "discount", "money"),
        ("Booked sales before refunds", "booked", "money"), ("Refunds", "refunds", "money"),
        ("Recognized revenue", "revenue", "money"), ("Product cost", "product_cost", "money"),
        ("Delivery cost", "delivery", "money"), ("Return handling", "handling", "money"),
        ("Contribution profit", "profit", "money"), ("Contribution margin", "margin", "rate"),
        ("Returned orders (expected in simulation)", "returns", "count"), ("Return rate", "return_rate", "rate"),
    ]
    rows = []
    for label, attr, form in fields:
        old, new = getattr(base, attr), getattr(scenario, attr)
        if form == "rate":
            baseline, estimated = percent(old), percent(new)
            change = f"{(new - old) * 100:+.2f} pp" if np.isfinite(new - old) else "—"
        elif form == "count":
            baseline, estimated, change = f"{old:,.0f}", f"{new:,.1f}", f"{new - old:+,.1f}"
        else:
            baseline, estimated = money(old), money(new)
            change = ("+" if new - old > 0.005 else "") + money(new - old)
        rows.append((label, baseline, estimated, change))
    return pd.DataFrame(rows, columns=["Measure", "Historical", "Modeled", "Change"])


def scenario_lab(portfolio: Portfolio) -> None:
    base = portfolio.base
    st.subheader("Test an intervention")
    st.caption("All scenarios use the currently selected orders. Settings represent percentage changes, not percentage points.")
    messages = (
        "Recover this share of each order’s observed markdown, holding order volume fixed.",
        "Prevent this share of observed returns uniformly, preserving their sales and avoiding handling costs.",
        "Reduce observed delivery cost by this share across all selected orders.",
    )
    columns = st.columns(3)
    changes = tuple(
        column.slider(label + " (%)", 0.0, 100.0, 0.0, step=0.01, help=message, key=f"scope_lever_{i}") / 100
        for i, (column, label, message) in enumerate(zip(columns, LEVERS, messages))
    )
    scenario = portfolio.simulate(changes)
    result_cols = st.columns(3)
    result_cols[0].metric("Modeled contribution", compact(scenario.profit), f"{money(scenario.profit - base.profit)} vs historical")
    result_cols[1].metric("Modeled margin", percent(scenario.margin))
    result_cols[2].metric("Modeled return rate", percent(scenario.return_rate))
    scenario_bridge(base, scenario)
    with st.expander("See historical vs. modeled figures"):
        st.dataframe(compare(base, scenario), hide_index=True, width="stretch")

    st.subheader("Find a path to your target")
    target_col, type_col = st.columns([1, 1])
    target_type = type_col.selectbox("Target measure", ["Contribution profit (₹)", "Contribution margin (%)"], key="scope_target_type")
    is_margin = target_type == "Contribution margin (%)"
    current = (base.margin * 100 if np.isfinite(base.margin) else 0.0) if is_margin else base.profit
    target = target_col.number_input("Target value", value=float(np.floor(current * 100) / 100),
                                     step=0.1 if is_margin else 1000.0, key=f"scope_target_{is_margin}")
    st.write("Set the maximum change your team can evaluate for each lever.")
    limit_columns = st.columns(3)
    caps = tuple(
        col.slider(f"Max {label.lower()} (%)", 0, 100, 20, key=f"scope_limit_{i}") / 100
        for i, (col, label) in enumerate(zip(limit_columns, LEVERS))
    )
    try:
        goal = seek_goal(portfolio, "margin" if is_margin else "profit", target / 100 if is_margin else target, caps)
    except ValueError as error:
        st.error(str(error))
    else:
        fmt = percent if is_margin else money
        if goal.status == "undefined":
            st.warning("Margin is undefined throughout these limits because recognized revenue stays at zero.")
        elif goal.status == "unattainable":
            st.warning(f"Target is unattainable under this model and these limits. The modeled maximum is {fmt(goal.best)}.")
        elif goal.status == "not_found":
            st.warning("The search could not verify an implementable solution. This does not prove the target is unattainable.")
        elif goal.status == "baseline":
            st.success(f"The historical selection already meets the target. Modeled maximum under the limits: {fmt(goal.best)}.")
        else:
            recommendation = portfolio.simulate(goal.changes)
            achieved = recommendation.margin if is_margin else recommendation.profit
            st.success(f"Feasible in the model: {fmt(achieved)}. Modeled maximum under the limits: {fmt(goal.best)}.")
            st.write(" · ".join(f"**{label}:** {value:.2%}" for label, value in zip(LEVERS, goal.changes)))
            st.button("Use these settings in the scenario", on_click=apply_goal, args=(goal.changes,), key="scope_apply")
            st.dataframe(compare(base, recommendation), hide_index=True, width="stretch")
    st.caption("Goal-seek checks all corners of the intervention limits for the exact modeled maximum, "
               "then searches paths to feasible corners for low total settings. The recommended path is not a "
               "globally cheapest plan, and intervention costs are not included.")
    with st.expander("Scenario assumptions and limitations"):
        st.write(
            "Returns are prevented uniformly across the selected historical returned orders, including when a "
            "filter limits the baseline to returned orders. The order mix, volume, gross list prices and product "
            "costs are held fixed. Discounts are adjusted before refunds, so a returned sale is still refunded "
            "at its revised price unless the return is prevented. Delivery savings are applied once to historical "
            "outbound delivery cost. Only handling charges on prevented returns are avoided."
        )
        st.write(
            "No changes in demand, satisfaction, delivery speed, taxes, overhead, salvage, implementation costs or "
            "customer behavior are forecast. Extreme inputs are stress tests, not forecasts. Pilot promising "
            "interventions and measure volume, service and costs before making policy changes."
        )


def apply_goal(changes: tuple[float, float, float]) -> None:
    for index, value in enumerate(changes):
        st.session_state[f"scope_lever_{index}"] = round(value * 100, 2)


with st.sidebar:
    st.header("Order data")
    upload = st.file_uploader("Upload an orders CSV", type=["csv"], max_upload_size=20)
    st.caption("Public classroom app: do not upload confidential or personal data.")

content = upload.getvalue() if upload is not None else None
upload_id = upload.file_id if upload is not None else None
if st.session_state.get("active_upload_id") != upload_id:
    for state_key in list(st.session_state):
        if state_key.startswith("scope_"):
            del st.session_state[state_key]
    st.session_state.pop("active_upload_id", None)
    if upload_id is not None:
        st.session_state["active_upload_id"] = upload_id

if content is None:
    st.info("Upload a compatible CSV in the sidebar to see the dashboard. Any filename ending in .csv works.")
    left, right = st.columns([1.25, 1])
    with left:
        operations_cover()
    with right, st.container(border=True):
        st.subheader("What you can investigate")
        st.markdown(
            "**Performance** · Reconcile sales, discounts and costs.\n\n"
            "**Segments** · Compare revenue, margin and return rates.\n\n"
            "**Scenario Lab** · Test interventions and work backward from a profit target."
        )
    with st.expander("Required columns and file format"):
        st.write("Use a UTF-8, comma-separated file with one row per order. "
                 "Required financial columns and accepted formats are listed below.")
        st.code(", ".join(REQUIRED), language=None)
        st.caption("Add dimensions, order dates, customer ratings and delivery times for richer diagnostics.")
    st.stop()

try:
    orders, notes = load_orders(content)
except DataError as error:
    st.error(str(error))
    st.stop()

active = show_filters(orders)
if active.empty:
    st.warning("No orders match the selected filters. Change or clear a sidebar filter to continue.")
    st.stop()

portfolio = Portfolio.from_orders(active)
dashboard, drilldown, service, scenarios, methodology = st.tabs([
    "Overview", "Segment drill-down", "Delivery & returns", "Scenario Lab", "Definitions & data quality",
])
with dashboard:
    performance(active, portfolio)
    management_insights(active, portfolio)
with drilldown:
    segments(active)
with service:
    operations(active)
with scenarios:
    scenario_lab(portfolio)
with methodology:
    st.subheader("How financial performance is calculated")
    st.markdown("""
- **Gross sales**: recorded gross order value before discounts and refunds.
- **Discounts**: gross sales − recorded booked sales. The recorded net sales field is booked sales **before** refunds.
- **Refunds**: full booked sales for returned orders. **Recognized revenue** = booked sales − refunds.
- **Product cost**: units × unit cost, retained as an expense even on returned orders. Delivery and return handling are deducted once.
- **Contribution profit**: recognized revenue − product cost − delivery cost − return-handling cost. Excludes overhead, tax, and costs not supplied.
- **Contribution margin**: contribution profit ÷ recognized revenue, not the average of order-level margins. Undefined when recognized revenue is zero.
- **Return rate**: returned orders ÷ all selected orders. A CSV row represents one order; partial returns and resale recovery are not modeled.
- **Satisfaction and on-time performance**: average of valid ratings (1–5); actual delivery hours ≤ promised hours among orders with both times.
""")
    st.subheader("Upload checks")
    st.write(f"{len(orders):,} validated order rows. Checks below describe the entire upload, regardless of filters.")
    if notes:
        for note in notes:
            st.write(f"- {note}")
    else:
        st.write("No reconciliation or optional-field issues were flagged by the upload checks.")
    st.caption("Uploads and results are processed in session memory. No local dataset is loaded automatically.")
