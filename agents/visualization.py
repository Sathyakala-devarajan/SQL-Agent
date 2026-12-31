import json
import pandas as pd

def visualization_agent(state):
    """Classify the result for visualization; Streamlit renders the chart in its UI."""
    df = pd.DataFrame(json.loads(state.get("dataframe_json", "[]")))
    if df.empty:
        print("\n[AGENT 5 - VISUALIZATION] No data available for chart.")
        return {"chart_type": "none"}

    numeric_cols = list(df.select_dtypes(include="number").columns)
    if not numeric_cols:
        print("\n[AGENT 5 - VISUALIZATION] No numeric columns available for chart.")
        return {"chart_type": "none"}

    date_cols = [
        c for c in df.columns
        if any(word in c.lower() for word in ("date", "month", "year", "day"))
    ]
    categorical_cols = [
        c for c in df.columns
        if c not in numeric_cols and df[c].nunique(dropna=True) <= 25
    ]

    if date_cols and len(df) > 1:
        chart_type = "line"
    elif categorical_cols:
        chart_type = "bar"
    else:
        chart_type = "histogram"

    print(f"\n[AGENT 5 - VISUALIZATION] Suggested chart: {chart_type}")
    return {"chart_type": chart_type}
