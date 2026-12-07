"""In-memory validation, contribution accounting and scenario calculations."""

import csv
import io
from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd


DIMENSIONS = {
    "Category": "Category",
    "Campaign": "Campaign",
    "City": "City",
    "Product": "Product",
    "Sales_Channel": "Sales channel",
}
REQUIRED = (
    "Units", "Gross_Sales_INR", "Net_Sales_INR", "Unit_Cost_INR",
    "Delivery_Cost_INR", "Return_Handling_Cost_INR", "Returned",
)
LEVERS = ("Markdown reduction", "Returns prevented", "Delivery cost reduction")
MAX_BYTES = 20 * 1024 * 1024
MAX_ORDERS = 200_000


class DataError(ValueError):
    """Safe validation message: never include raw rows or unknown input values."""


def load_orders(content: bytes) -> tuple[pd.DataFrame, list[str]]:
    if not content:
        raise DataError("The CSV is empty. Upload a file with a header and order rows.")
    if len(content) > MAX_BYTES:
        raise DataError("The CSV exceeds the 20 MB upload limit.")
    try:
        with io.TextIOWrapper(io.BytesIO(content), encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source, strict=True)
            header = [name.strip() for name in next(reader, [])]
            if not header or len(set(header)) != len(header) or "" in header:
                raise DataError("Use a non-empty CSV header with unique, non-blank column names.")
            missing = [name for name in REQUIRED if name not in header]
            if missing:
                raise DataError("Missing required columns: " + ", ".join(missing) + ".")
            records = []
            for row in reader:
                if not row or (len(row) == 1 and not row[0].strip()):
                    continue
                if len(row) != len(header):
                    raise DataError(f"CSV line {reader.line_num:,} has a different field count than the header.")
                if len(records) >= MAX_ORDERS:
                    raise DataError("Use a CSV with at most 200,000 order rows.")
                records.append(row)
    except UnicodeDecodeError:
        raise DataError("Save the file as a UTF-8 CSV and upload it again.") from None
    except csv.Error:
        raise DataError("The CSV has invalid quoting or a field that is too large.") from None
    if not records:
        raise DataError("The CSV contains no order rows.")

    optional = (
        *DIMENSIONS, "Order_ID", "Order_Date", "Customer_Rating", "Actual_Delivery_Hours",
        "Promised_Delivery_Hours", "Contribution_Profit_INR", "List_Price_INR", "Discount_Pct", "Return_Reason",
    )
    raw = pd.DataFrame(records, columns=header)
    orders = raw[[name for name in (*REQUIRED, *optional) if name in raw]].copy()
    warnings = []
    if "Order_ID" in orders:
        orders["Order_ID"] = orders["Order_ID"].str.strip()
        if orders["Order_ID"].eq("").any():
            raise DataError("Order_ID contains blanks. Supply a unique ID for each order or omit the column.")
        deduplicated = orders.loc[~raw.assign(Order_ID=orders["Order_ID"]).duplicated()].copy()
        removed = len(orders) - len(deduplicated)
        orders = deduplicated
        if removed:
            warnings.append(f"Removed {removed:,} exact duplicate order rows.")
        if orders["Order_ID"].duplicated().any():
            raise DataError("Order_ID repeats across different rows. Upload one row per order.")

    for name in REQUIRED[:-1]:
        values = pd.to_numeric(orders[name], errors="coerce").astype(float)
        bad = ~np.isfinite(values) | values.lt(0) | values.gt(1e12)
        if name == "Units":
            bad |= values.le(0) | values.mod(1).ne(0)
        if bad.any():
            expected = "positive whole numbers" if name == "Units" else "finite nonnegative numbers (at most 1 trillion)"
            raise DataError(f"{name}: {bad.sum():,} invalid rows. Enter {expected}; do not leave blanks.")
        orders[name] = values

    if orders["Net_Sales_INR"].gt(orders["Gross_Sales_INR"]).any():
        raise DataError("Net_Sales_INR exceeds Gross_Sales_INR. Net sales must be after discount, before refund.")
    returned = orders["Returned"].str.strip().str.lower().map({
        "yes": True, "no": False, "true": True, "false": False, "1": True, "0": False,
    })
    if returned.isna().any():
        raise DataError(f"Returned: {returned.isna().sum():,} invalid rows. Use Yes/No, True/False or 1/0.")
    orders["Returned"] = returned.astype(bool)
    if (orders["Return_Handling_Cost_INR"].gt(0) & ~orders["Returned"]).any():
        warnings.append("Some kept orders carry a return-handling charge. It remains expensed and is not avoidable in scenarios.")

    for name in (*DIMENSIONS, "Return_Reason"):
        if name in orders:
            orders[name] = orders[name].str.strip().replace("", "(Not provided)")
    if "Order_Date" in orders:
        supplied = orders["Order_Date"].str.strip().ne("")
        orders["Date"] = pd.to_datetime(orders["Order_Date"].str.strip(), format="%Y-%m-%d", errors="coerce")
        bad = supplied & orders["Date"].isna()
        if bad.any():
            warnings.append(f"Ignored {bad.sum():,} invalid order dates (expected YYYY-MM-DD); financial rows were retained.")

    optional_numbers = {
        "Customer_Rating": (1, 5),
        "Actual_Delivery_Hours": (0, 1e12),
        "Promised_Delivery_Hours": (0, 1e12),
        "Contribution_Profit_INR": (-1e24, 1e24),
        "List_Price_INR": (0, 1e12),
        "Discount_Pct": (0, 100),
    }
    for name in optional_numbers.keys() & orders.columns:
        original = orders[name].str.strip()
        values = pd.to_numeric(original, errors="coerce").astype(float)
        valid = values.between(*optional_numbers[name])
        bad = original.ne("") & ~valid
        if bad.any():
            warnings.append(f"Excluded {bad.sum():,} invalid {name} values from that measure only.")
        orders[name] = values.where(valid)

    orders["Gross"] = orders["Gross_Sales_INR"]
    orders["Booked"] = orders["Net_Sales_INR"]
    orders["Discount"] = orders["Gross"] - orders["Booked"]
    orders["Refund"] = orders["Booked"].where(orders["Returned"], 0)
    orders["Revenue"] = orders["Booked"] - orders["Refund"]
    orders["ProductCost"] = orders["Units"] * orders["Unit_Cost_INR"]
    orders["DeliveryCost"] = orders["Delivery_Cost_INR"]
    orders["HandlingCost"] = orders["Return_Handling_Cost_INR"]
    orders["Profit"] = orders["Revenue"] - orders["ProductCost"] - orders["DeliveryCost"] - orders["HandlingCost"]

    if "Contribution_Profit_INR" in orders:
        gap = (orders["Profit"] - orders["Contribution_Profit_INR"]).abs()
        if gap.gt(0.02).any():
            warnings.append(
                f"{gap.gt(0.02).sum():,} rows differ from supplied contribution by more than ₹0.02. "
                "The dashboard uses the reconciliation model; verify the source definition before acting."
            )
        elif gap.notna().any():
            warnings.append(f"Calculated profit reconciles within ₹0.02 on all {gap.notna().sum():,} rows with supplied profit.")
    if "Discount_Pct" in orders:
        gap = (orders["Booked"] - orders["Gross"] * (1 - orders["Discount_Pct"] / 100)).abs()
        if gap.gt(0.02).any():
            warnings.append(
                f"Displayed discount percentages differ from booked sales on {gap.gt(0.02).sum():,} rows. "
                "The app uses gross minus booked sales as the actual discount."
            )
    if "List_Price_INR" in orders:
        gap = (orders["Gross"] - orders["Units"] * orders["List_Price_INR"]).abs()
        if gap.gt(0.02).any():
            warnings.append(f"Gross sales differ from units × list price on {gap.gt(0.02).sum():,} rows; recorded gross sales are used.")
    if {"Actual_Delivery_Hours", "Promised_Delivery_Hours"} <= set(orders.columns):
        paired = orders["Actual_Delivery_Hours"].notna() & orders["Promised_Delivery_Hours"].notna()
        orders["OnTime"] = orders["Actual_Delivery_Hours"].le(orders["Promised_Delivery_Hours"]).where(paired)
    return orders, warnings


def ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator > 0 else np.nan


@dataclass(frozen=True)
class Result:
    gross: float
    booked: float
    refunds: float
    product_cost: float
    delivery: float
    handling: float
    returns: float
    orders: int

    @property
    def discount(self) -> float:
        return self.gross - self.booked

    @property
    def revenue(self) -> float:
        return self.booked - self.refunds

    @property
    def profit(self) -> float:
        return self.revenue - self.product_cost - self.delivery - self.handling

    @property
    def margin(self) -> float:
        return ratio(self.profit, self.revenue)

    @property
    def return_rate(self) -> float:
        return ratio(self.returns, self.orders)


@dataclass(frozen=True)
class Portfolio:
    base: Result
    returned_discount: float
    returned_handling: float

    @classmethod
    def from_orders(cls, orders: pd.DataFrame) -> "Portfolio":
        totals = orders[["Gross", "Booked", "Refund", "ProductCost", "DeliveryCost", "HandlingCost"]].sum()
        returned = orders.loc[orders["Returned"]]
        base = Result(*map(float, totals), len(returned), len(orders))
        return cls(base, float(returned["Discount"].sum()), float(returned["HandlingCost"].sum()))

    def simulate(self, changes: tuple[float, float, float]) -> Result:
        if len(changes) != 3 or any(not np.isfinite(value) or not 0 <= value <= 1 for value in changes):
            raise ValueError("Enter three intervention fractions between 0 and 1.")
        markdown, prevention, delivery = changes
        base = self.base
        # Apply new prices before refunds. Only orders still returned lose that revenue.
        return Result(
            base.gross,
            base.booked + markdown * base.discount,
            (base.refunds + markdown * self.returned_discount) * (1 - prevention),
            base.product_cost,
            base.delivery * (1 - delivery),
            base.handling - prevention * self.returned_handling,
            base.returns * (1 - prevention),
            base.orders,
        )


@dataclass(frozen=True)
class Goal:
    status: str
    best: float
    changes: tuple[float, float, float] | None


def seek_goal(portfolio: Portfolio, kind: str, target: float, limits: tuple[float, float, float]) -> Goal:
    if kind not in {"profit", "margin"} or not np.isfinite(target):
        raise ValueError("Enter a finite target and choose profit or margin.")
    portfolio.simulate(limits)  # Validate the intervention box.
    zero = (0.0, 0.0, 0.0)
    endpoints = list(product(*[(0.0, cap) if cap else (0.0,) for cap in limits]))
    scores = [(point, getattr(portfolio.simulate(point), kind)) for point in endpoints]
    valid = [(point, score) for point, score in scores if np.isfinite(score)]
    if not valid:
        return Goal("undefined", np.nan, None)
    best = max(score for _, score in valid)
    if best < target:
        # Profit and revenue are multi-affine. Interior values are mixtures of
        # corner values; for margins, zero-revenue corners have nonpositive profit.
        return Goal("unattainable", best, None)
    baseline = getattr(portfolio.base, kind)
    if np.isfinite(baseline) and baseline >= target:
        return Goal("baseline", best, zero)

    candidates = []
    for endpoint, score in valid:
        if score < target:
            continue
        lower, upper = 0.0, 1.0
        for _ in range(45):
            fraction = (lower + upper) / 2
            trial = tuple(fraction * value for value in endpoint)
            outcome = getattr(portfolio.simulate(trial), kind)
            if np.isfinite(outcome) and outcome >= target:
                upper = fraction
            else:
                lower = fraction
        # Round up to 0.01 percentage point so shown settings remain feasible.
        rounded = tuple(min(cap, np.ceil(upper * value * 10_000) / 10_000)
                        for value, cap in zip(endpoint, limits))
        outcome = getattr(portfolio.simulate(rounded), kind)
        candidate = rounded if np.isfinite(outcome) and outcome >= target else endpoint
        outcome = getattr(portfolio.simulate(candidate), kind)
        if np.isfinite(outcome) and outcome >= target:
            candidates.append(candidate)
    if not candidates:
        return Goal("not_found", best, None)
    return Goal("feasible", best, min(candidates, key=sum))


def segment_summary(orders: pd.DataFrame, key: str) -> pd.DataFrame:
    grouped = orders.groupby(key, observed=True, dropna=True)
    summary = grouped.agg(
        Orders=("Profit", "size"), Gross=("Gross", "sum"), Booked=("Booked", "sum"),
        Revenue=("Revenue", "sum"), Profit=("Profit", "sum"), Returns=("Returned", "sum"),
    )
    summary["Margin"] = summary["Profit"].div(summary["Revenue"].where(summary["Revenue"].gt(0)))
    summary["Return rate"] = summary["Returns"].div(summary["Orders"])
    return summary
