import json
import pandas as pd

def data_analysis_agent(state):
    records = state.get("records", "[]")
    df = pd.DataFrame(json.loads(records))
    if df.empty:
        return {"analysis": "The query returned no rows.", "dataframe_json": records}

    summary = {
        "rows": int(df.shape[0]),
        "columns": list(df.columns),
        "missing_values": df.isna().sum().to_dict(),
        "numeric_summary": df.describe(include="number").round(2).to_dict(),
    }
    print("\n[AGENT 4 - DATA ANALYSIS]")
    print(df.describe(include="all").to_string())
    return {"analysis": json.dumps(summary, default=str, indent=2), "dataframe_json": records}
