"""Structured, testable presentation helpers for SQL results.

The workflow returns records/SQL/insights.  This module turns those raw values
into the pieces Streamlit renders as cards, a formatted table, a chart and
bullets.  It deliberately does no database or LLM work.
"""

from __future__ import annotations

import math
import re
from typing import Any

import pandas as pd

try:  # sqlglot is already a project dependency; keep a plain-text fallback.
    import sqlglot
    from sqlglot import exp
except Exception:  # pragma: no cover - exercised only in a broken install
    sqlglot = None
    exp = None


_MONEY_WORDS = (
    "sales", "revenue", "amount", "price", "cost", "profit", "income",
    "value", "spend", "expense", "salary", "total_sales", "selling",
)
_COUNT_WORDS = ("count", "orders", "quantity", "qty", "units", "customers")
_ID_WORDS = ("id", "key", "code", "year")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: Any) -> str:
    """Remove terminal colour/underline codes before showing text in the UI."""
    return _ANSI_RE.sub("", str(text or ""))


_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])(?:-\d{2})?$")


def pretty_sql(query: str) -> str:
    """Return multi-line, copy-friendly SQL; never change its meaning."""
    query = (query or "").strip()
    if not query:
        return ""
    if sqlglot is not None:
        try:
            parsed = sqlglot.parse_one(query, read="mysql")
            if parsed is not None:
                return parsed.sql(dialect="mysql", pretty=True)
        except Exception:
            pass
    # Conservative fallback: line breaks before major clauses only.
    text = re.sub(r"\s+", " ", query)
    for clause in ("FROM", "WHERE", "GROUP BY", "HAVING", "ORDER BY", "LIMIT"):
        text = re.sub(rf"\s+{clause}\s+", f"\n{clause} ", text, flags=re.I)
    return text


def _node_sql(node: Any) -> str:
    if node is None:
        return ""
    try:
        return node.sql(dialect="mysql")
    except Exception:
        return str(node)


def explain_sql(query: str) -> list[tuple[str, str]]:
    """Explain the visible structure of a SELECT in plain-English bullets."""
    query = (query or "").strip()
    if not query:
        return [("Query", "No SQL was returned.")]
    if sqlglot is None or exp is None:
        return [("Query", "Read-only SQL query prepared for your approval.")]

    try:
        tree = sqlglot.parse_one(query, read="mysql")
    except Exception:
        return [("Query", "Read-only SQL query prepared for your approval.")]
    if tree is None:
        return [("Query", "Read-only SQL query prepared for your approval.")]

    items: list[tuple[str, str]] = []

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    tables = []
    for table in tree.find_all(exp.Table):
        if table.name and table.name.lower() not in cte_names and table.name not in tables:
            tables.append(table.name)
    if tables:
        items.append(("Data source", ", ".join(f"`{name}`" for name in tables)))

    select = tree.find(exp.Select)
    if select is not None and select.expressions:
        outputs = []
        for expression in select.expressions:
            alias = expression.alias_or_name
            outputs.append(humanize_column(alias) if alias else _node_sql(expression))
        items.append(("Output columns", ", ".join(outputs)))

    aggregates = []
    for func in tree.find_all(exp.AggFunc):
        label = _node_sql(func)
        if label and label not in aggregates:
            aggregates.append(label)
    # DATE_FORMAT(...,'%Y-%m') is the important monthly grouping in the
    # user's example, even though it is not itself an aggregate.
    if re.search(r"DATE_FORMAT\s*\([^)]*%Y-%m", query, flags=re.I):
        items.append(("Time period", "Dates are grouped by month (`YYYY-MM`)."))
    if aggregates:
        items.append(("Calculation", "; ".join(aggregates)))

    joins = list(tree.find_all(exp.Join))
    if joins:
        join_text = "; ".join(_node_sql(join) for join in joins)
        items.append(("Table join", join_text))

    where = tree.args.get("where") if hasattr(tree, "args") else None
    if where is not None:
        items.append(("Filter", _node_sql(where.this if hasattr(where, "this") else where)))
    else:
        items.append(("Filter", "No WHERE filter — all rows in the approved table(s) are considered."))

    group = tree.args.get("group") if hasattr(tree, "args") else None
    if group is not None:
        grouped = ", ".join(_node_sql(item) for item in group.expressions)
        items.append(("Grouping", grouped or _node_sql(group)))

    having = tree.args.get("having") if hasattr(tree, "args") else None
    if having is not None:
        items.append(("Group filter", _node_sql(having.this if hasattr(having, "this") else having)))

    order = tree.args.get("order") if hasattr(tree, "args") else None
    if order is not None:
        ordered = ", ".join(_node_sql(item) for item in order.expressions)
        items.append(("Sorting", ordered or _node_sql(order)))

    limit = tree.args.get("limit") if hasattr(tree, "args") else None
    if limit is not None:
        items.append(("Row limit", f"Maximum {_node_sql(limit.expression)} rows returned."))

    items.append(("Safety", "Read-only SELECT; validated before approval and again before execution."))
    return items


def humanize_column(column: Any) -> str:
    text = str(column).strip().replace("_", " ").replace("-", " ")
    text = re.sub(r"\s+", " ", text)
    replacements = {"Id": "ID", "Sql": "SQL", "Qty": "Qty", "Yoy": "YoY"}
    return " ".join(replacements.get(word, word.capitalize()) for word in text.split(" "))


def _is_money_column(column: Any) -> bool:
    name = str(column).lower()
    return any(word in name for word in _MONEY_WORDS)


def _is_percent_column(column: Any) -> bool:
    name = str(column).lower()
    return any(word in name for word in ("percent", "percentage", "pct", "rate", "margin"))


def _indian_grouping(number: float, decimals: int = 2) -> str:
    """Format with Indian digit grouping, e.g. 12,34,567.89."""
    sign = "-" if number < 0 else ""
    number = abs(float(number))
    rendered = f"{number:.{decimals}f}"
    whole, dot, fraction = rendered.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return f"{sign}{whole}{dot}{fraction}" if decimals else f"{sign}{whole}"


def format_value(value: Any, column: Any = "") -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except Exception:
        pass
    if isinstance(value, (int, float)) or _looks_numeric(value):
        number = float(value)
        if _is_money_column(column):
            return f"₹{_indian_grouping(number, 2)}"
        if _is_percent_column(column):
            # Values such as 0.258 are proportions; 25.8 is already a percent.
            shown = number * 100 if -1 <= number <= 1 else number
            return f"{shown:,.2f}%"
        if float(number).is_integer() and abs(number) < 1_000_000_000:
            return _indian_grouping(number, 0)
        return _indian_grouping(number, 2)
    return str(value)


def _looks_numeric(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        float(str(value).replace(",", ""))
        return True
    except Exception:
        return False


def _coerce_numeric_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce numeric-looking object columns (common for MySQL decimals)."""
    result = df.copy()
    for column in result.columns:
        if pd.api.types.is_numeric_dtype(result[column]):
            continue
        converted = pd.to_numeric(
            result[column].astype(str).str.replace(",", "", regex=False),
            errors="coerce",
        )
        non_empty = result[column].notna() & (result[column].astype(str).str.strip() != "")
        if non_empty.any() and converted[non_empty].notna().mean() >= 0.9:
            result[column] = converted
    return result


def _month_series(series: pd.Series) -> pd.Series | None:
    """Parse YYYY-MM / dates when a column really represents months."""
    values = series.dropna().astype(str).str.strip()
    if values.empty:
        return None
    if values.map(lambda value: bool(_MONTH_RE.match(value))).mean() >= 0.8:
        return pd.to_datetime(series.astype(str).str.slice(0, 7), format="%Y-%m", errors="coerce")
    for fmt in ("%b %Y", "%B %Y", "%b-%Y", "%B-%Y", "%Y/%m", "%m/%Y"):
        parsed = pd.to_datetime(values, format=fmt, errors="coerce")
        if parsed.notna().mean() >= 0.8:
            return pd.to_datetime(series.astype(str).str.strip(), format=fmt, errors="coerce")
    name = str(series.name).lower()
    if "month" in name:
        parsed = pd.to_datetime(series, errors="coerce")
        if parsed.notna().mean() >= 0.8:
            return parsed.dt.to_period("M").dt.to_timestamp()
    return None


def _label_column(df: pd.DataFrame, numeric_cols: list[Any]) -> Any | None:
    for column in df.columns:
        if column in numeric_cols:
            continue
        if _month_series(df[column]) is not None:
            return column
    for column in df.columns:
        if column not in numeric_cols:
            return column
    return None


def _primary_numeric_column(df: pd.DataFrame) -> Any | None:
    numeric = list(df.select_dtypes(include="number").columns)
    if not numeric:
        return None

    def score(column: Any) -> tuple[int, int]:
        name = str(column).lower()
        points = 0
        if _is_money_column(column):
            points += 50
        if any(word in name for word in _COUNT_WORDS):
            points += 30
        if name.startswith("total") or "_total" in name or "sum" in name:
            points += 20
        if any(word == name or name.endswith(f"_{word}") for word in _ID_WORDS):
            points -= 60
        if _is_percent_column(column):
            points -= 10
        return points, -list(df.columns).index(column)

    return max(numeric, key=score)


def prepare_result(df: pd.DataFrame) -> pd.DataFrame:
    """Numeric-coerced, chronologically sorted copy used by every visual."""
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()
    result = _coerce_numeric_columns(df)
    numeric = list(result.select_dtypes(include="number").columns)
    label = _label_column(result, numeric)
    if label is not None:
        months = _month_series(result[label])
        if months is not None:
            result = result.assign(_sort_month=months).sort_values("_sort_month").drop(columns="_sort_month")
    return result.reset_index(drop=True)


def display_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Human-readable table: Jan 2024 labels and formatted numbers."""
    prepared = prepare_result(df)
    if prepared.empty:
        return prepared
    display = pd.DataFrame(index=prepared.index)
    for column in prepared.columns:
        months = _month_series(prepared[column])
        if months is not None:
            display[humanize_column(column)] = months.dt.strftime("%b %Y")
        elif pd.api.types.is_numeric_dtype(prepared[column]):
            display[humanize_column(column)] = prepared[column].map(
                lambda value, col=column: format_value(value, col)
            )
        else:
            display[humanize_column(column)] = prepared[column].map(
                lambda value: "—" if pd.isna(value) else str(value)
            )
    return display


def kpi_cards(df: pd.DataFrame, row_count: int | None = None) -> list[dict[str, str]]:
    prepared = prepare_result(df)
    cards = [{
        "label": "Rows returned",
        "value": _indian_grouping(row_count if row_count is not None else len(prepared), 0),
        "help": f"{len(prepared.columns)} column(s)",
    }]
    if prepared.empty:
        return cards

    numeric = _primary_numeric_column(prepared)
    if numeric is None:
        return cards

    values = pd.to_numeric(prepared[numeric], errors="coerce").dropna()
    if values.empty:
        return cards
    metric_name = humanize_column(numeric)
    is_average_metric = _is_percent_column(numeric) or "average" in str(numeric).lower() or "avg" in str(numeric).lower()
    average_name = metric_name.removeprefix("Total ")
    if is_average_metric:
        cards.append({"label": f"Average {average_name}", "value": format_value(values.mean(), numeric), "help": "Across returned rows"})
    else:
        total_label = metric_name if metric_name.startswith("Total ") else f"Total {metric_name}"
        cards.append({"label": total_label, "value": format_value(values.sum(), numeric), "help": "Across returned rows"})
        cards.append({"label": f"Average {average_name}", "value": format_value(values.mean(), numeric), "help": "Per returned row"})

    peak_index = values.idxmax()
    label_col = _label_column(prepared, list(prepared.select_dtypes(include="number").columns))
    if label_col is not None:
        raw_label = prepared.loc[peak_index, label_col]
        months = _month_series(prepared[label_col])
        peak_label = months.loc[peak_index].strftime("%b %Y") if months is not None and pd.notna(months.loc[peak_index]) else str(raw_label)
        cards.append({
            "label": f"Peak {humanize_column(label_col)}",
            "value": peak_label,
            "help": f"{metric_name}: {format_value(values.max(), numeric)}",
        })
    else:
        cards.append({"label": f"Highest {metric_name}", "value": format_value(values.max(), numeric), "help": "Single returned row"})
    return cards[:4]


def chart_data(df: pd.DataFrame) -> tuple[pd.DataFrame, str, str, bool] | None:
    """Return (chart_df, x_label, y_label, is_time_series)."""
    prepared = prepare_result(df)
    if prepared.empty or len(prepared) < 2:
        return None
    y_col = _primary_numeric_column(prepared)
    if y_col is None:
        return None
    numeric = list(prepared.select_dtypes(include="number").columns)
    x_col = _label_column(prepared, numeric)
    if x_col is None:
        chart = prepared[[y_col]].head(30).copy()
        chart.columns = [humanize_column(y_col)]
        return chart, "Row", humanize_column(y_col), False

    months = _month_series(prepared[x_col])
    if months is not None:
        chart = pd.DataFrame({
            humanize_column(x_col): months.dt.strftime("%b %Y"),
            humanize_column(y_col): pd.to_numeric(prepared[y_col], errors="coerce"),
            "_sort": months,
        }).dropna(subset=["_sort"]).sort_values("_sort")
        # Duplicate months (should not happen after GROUP BY) are combined.
        chart = chart.groupby([humanize_column(x_col), "_sort"], as_index=False)[humanize_column(y_col)].sum()
        chart = chart.sort_values("_sort").drop(columns="_sort").set_index(humanize_column(x_col))
        return chart, humanize_column(x_col), humanize_column(y_col), True

    chart = prepared[[x_col, y_col]].copy()
    chart[y_col] = pd.to_numeric(chart[y_col], errors="coerce")
    chart = chart.groupby(x_col, dropna=False)[y_col].sum().sort_values(ascending=False).head(20).to_frame()
    chart.index = chart.index.map(lambda value: "—" if pd.isna(value) else str(value))
    chart.columns = [humanize_column(y_col)]
    chart.index.name = humanize_column(x_col)
    return chart, humanize_column(x_col), humanize_column(y_col), False


def chart_y_limits(values, *, zero_baseline: bool = False) -> tuple[float, float] | None:
    """Y-axis limits from the data itself, with padding.

    Line charts get [min - pad, max + pad] so the trend is visible instead
    of being flattened by an auto-scaled axis far below zero. Bar charts
    keep a zero baseline. All-positive data never dips below zero.
    """
    numeric = pd.to_numeric(pd.Series(list(values)), errors="coerce").dropna()
    numeric = numeric[numeric.map(math.isfinite)]
    if numeric.empty:
        return None
    low, high = float(numeric.min()), float(numeric.max())
    span = high - low
    pad = span * 0.1 if span > 0 else max(abs(high) * 0.1, 1.0)
    lower, upper = low - pad, high + pad
    if zero_baseline:
        lower = min(0.0, lower) if low < 0 else 0.0
        upper = max(0.0, upper)
    elif low >= 0:
        lower = max(0.0, lower)
    if upper <= lower:
        upper = lower + 1.0
    return lower, upper


def build_chart_figure(chart_df: pd.DataFrame, x_label: str, y_label: str,
                       chart_type: str = "Line"):
    """Matplotlib figure that plots rows in chart_df order.

    Streamlit's built-in line/bar charts re-sort text x labels (so
    "Jan 2024", "Feb 2024" became Apr, Aug, Dec...) and auto-scale the
    y-axis. Plotting against positional x keeps the chronological order
    chart_data() already produced, and chart_y_limits() keeps the scale
    tied to the data.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    y_col = chart_df.columns[0]
    plot_df = chart_df.copy()
    plot_df[y_col] = pd.to_numeric(plot_df[y_col], errors="coerce")
    plot_df = plot_df.dropna(subset=[y_col])
    labels = [str(value) for value in plot_df.index]
    positions = list(range(len(plot_df)))
    values = plot_df[y_col].astype(float)

    fig, ax = plt.subplots(figsize=(10, 4.2))
    if chart_type == "Bar":
        ax.bar(positions, values, color="#0F766E", width=0.65)
    else:
        ax.plot(positions, values, color="#0F766E", linewidth=2.2,
                marker="o", markersize=4)
        ax.fill_between(positions, values, alpha=0.08, color="#0F766E")
    limits = chart_y_limits(values, zero_baseline=(chart_type == "Bar"))
    if limits is not None:
        ax.set_ylim(*limits)
    ax.set_xticks(positions)
    ax.set_xticklabels(labels, rotation=45 if len(labels) > 6 else 0,
                       ha="right" if len(labels) > 6 else "center", fontsize=9)
    ax.set_xlabel(x_label)
    ax.set_ylabel(y_label)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _pos: f"{v:,.0f}"))
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    return fig


def data_observations(df: pd.DataFrame) -> list[str]:
    """Deterministic observations calculated only from returned rows."""
    prepared = prepare_result(df)
    if prepared.empty:
        return ["The query returned no rows, so there is nothing to chart or summarise."]
    observations = [f"The result contains {len(prepared):,} row(s) and {len(prepared.columns)} column(s)."]
    y_col = _primary_numeric_column(prepared)
    if y_col is None:
        return observations
    values = pd.to_numeric(prepared[y_col], errors="coerce")
    valid = values.dropna()
    if valid.empty:
        return observations
    metric = humanize_column(y_col)
    label_col = _label_column(prepared, list(prepared.select_dtypes(include="number").columns))

    def label_at(index: Any) -> str:
        if label_col is None:
            return f"row {int(index) + 1}"
        months = _month_series(prepared[label_col])
        if months is not None and pd.notna(months.loc[index]):
            return months.loc[index].strftime("%b %Y")
        return str(prepared.loc[index, label_col])

    peak_index, low_index = valid.idxmax(), valid.idxmin()
    observations.append(
        f"Highest {metric}: {format_value(valid.max(), y_col)} ({label_at(peak_index)})."
    )
    if len(valid) > 1 and low_index != peak_index:
        observations.append(
            f"Lowest {metric}: {format_value(valid.min(), y_col)} ({label_at(low_index)})."
        )
    if not _is_percent_column(y_col):
        total_label = metric if metric.startswith("Total ") else f"Total {metric}"
        observations.append(
            f"{total_label} across the returned rows is {format_value(valid.sum(), y_col)}; "
            f"the average is {format_value(valid.mean(), y_col)}."
        )

    if label_col is not None and _month_series(prepared[label_col]) is not None and len(valid) > 1:
        first_index, last_index = valid.index[0], valid.index[-1]
        first, last = float(valid.iloc[0]), float(valid.iloc[-1])
        if first != 0:
            change = (last - first) / abs(first) * 100
            direction = "increased" if change > 0 else "decreased" if change < 0 else "stayed the same"
            observations.append(
                f"From {label_at(first_index)} to {label_at(last_index)}, {metric} {direction} "
                f"by {abs(change):,.1f}% ({format_value(first, y_col)} → {format_value(last, y_col)})."
            )
    return observations


def normalize_insights(text: str) -> list[str]:
    """Turn LLM markdown/numbered prose into clean bullet strings."""
    if not text or not str(text).strip():
        return []
    bullets: list[str] = []
    for raw_line in str(text).splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Drop standalone markdown headings; keep their content if inline.
        if re.match(r"^#{1,6}\s+", line):
            continue
        line = re.sub(r"^\d+[.)]\s*", "", line)
        line = re.sub(r"^(?:[-*]\s+|•\s*)", "", line)
        line = re.sub(r"^\*\*(.+?)\*\*:\s*", r"\1: ", line)
        line = line.replace("**", "").strip()
        if line and line.lower() not in {"key observations", "important patterns or exceptions", "business takeaway"}:
            bullets.append(line)
    if len(bullets) == 1 and len(bullets[0]) > 240:
        sentences = re.split(r"(?<=[.!?])\s+", bullets[0])
        bullets = [sentence.strip() for sentence in sentences if sentence.strip()]
    return bullets


def numeric_summary_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    prepared = prepare_result(df)
    numeric = list(prepared.select_dtypes(include="number").columns)
    if prepared.empty or not numeric:
        return pd.DataFrame()
    rows = []
    for column in numeric:
        values = pd.to_numeric(prepared[column], errors="coerce")
        rows.append({
            "Metric": humanize_column(column),
            "Total": format_value(values.sum(), column),
            "Average": format_value(values.mean(), column),
            "Minimum": format_value(values.min(), column),
            "Maximum": format_value(values.max(), column),
            "Missing": int(values.isna().sum()),
        })
    return pd.DataFrame(rows)
