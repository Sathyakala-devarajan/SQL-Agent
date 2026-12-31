"""Structured-output tests for the user's monthly-sales example.

Run: python tests/presentation_test.py
No Groq key, MySQL server, or Streamlit server is required.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from ui.presentation import (
    chart_data,
    data_observations,
    display_dataframe,
    explain_sql,
    format_value,
    kpi_cards,
    normalize_insights,
    numeric_summary_dataframe,
    pretty_sql,
)

QUERY = (
    "SELECT DATE_FORMAT(order_date, '%Y-%m') AS month, "
    "SUM(selling_price) AS total_sales FROM order_details_v1 "
    "GROUP BY DATE_FORMAT(order_date, '%Y-%m') ORDER BY month LIMIT 1000"
)

formatted = pretty_sql(QUERY)
assert "\nFROM" in formatted and "\nGROUP BY" in formatted, formatted
assert "SUM(selling_price)" in formatted

explanation = dict(explain_sql(QUERY))
assert "order_details_v1" in explanation["Data source"], explanation
assert "Month" in explanation["Output columns"], explanation
assert "Total Sales" in explanation["Output columns"], explanation
assert "month" in explanation["Time period"].lower(), explanation
assert "SUM(selling_price)" in explanation["Calculation"], explanation
assert "1000" in explanation["Row limit"], explanation

# Deliberately out of order and numeric-as-text, as MySQL decimals can arrive.
df = pd.DataFrame({
    "month": ["2024-02", "2024-01", "2024-03"],
    "total_sales": ["200000.50", "100000", "300000"],
})
display = display_dataframe(df)
assert list(display.columns) == ["Month", "Total Sales"], display
assert list(display["Month"]) == ["Jan 2024", "Feb 2024", "Mar 2024"], display
assert display.iloc[0]["Total Sales"] == "₹1,00,000.00", display

cards = {card["label"]: card for card in kpi_cards(df)}
assert cards["Rows returned"]["value"] == "3", cards
assert cards["Total Sales"]["value"] == "₹6,00,000.50", cards
assert cards["Peak Month"]["value"] == "Mar 2024", cards
assert "₹3,00,000.00" in cards["Peak Month"]["help"], cards

chart, x_label, y_label, is_time_series = chart_data(df)
assert is_time_series and x_label == "Month" and y_label == "Total Sales"
assert list(chart.index) == ["Jan 2024", "Feb 2024", "Mar 2024"], chart
assert list(chart["Total Sales"]) == [100000.0, 200000.50, 300000.0], chart

observations = data_observations(df)
assert any("Highest Total Sales" in item and "Mar 2024" in item for item in observations)
assert any("increased by 200.0%" in item for item in observations), observations

bullets = normalize_insights(
    "## Key observations\n1. **Sales rose** in March.\n- February was higher than January."
)
assert bullets == ["Sales rose in March.", "February was higher than January."], bullets

summary = numeric_summary_dataframe(df)
assert summary.iloc[0]["Metric"] == "Total Sales"
assert summary.iloc[0]["Maximum"] == "₹3,00,000.00"
assert format_value(1234567.891, "total_sales") == "₹12,34,567.89"

print("presentation OK")
print("ALL PRESENTATION TESTS PASSED")
