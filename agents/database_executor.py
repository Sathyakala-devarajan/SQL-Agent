import json
import pandas as pd
from sqlalchemy import text
from langchain_core.tools import tool

from config.database import get_engine
from agents.sql_validator import validate_sql


@tool
def execute_sql(query: str) -> str:
    """Execute one validated, read-only MySQL SELECT query after human approval.

    The HumanInTheLoopMiddleware pauses this tool call and asks the user
    to approve or reject it before this function is allowed to run.
    """
    # Defense in depth: validate again immediately before database access.
    validation = validate_sql(query)
    if not validation["valid"]:
        return json.dumps({
            "executed": False,
            "error": validation["message"],
            "records": "[]",
            "columns": [],
            "row_count": 0,
        })

    engine = get_engine()
    try:
        with engine.connect() as connection:
            df = pd.read_sql_query(text(validation["query"]), connection)

        print("\n[AGENT 3 - DATABASE EXECUTOR]")
        print(df.head(10).to_string(index=False) if not df.empty else "Query returned no rows.")

        return json.dumps({
            "executed": True,
            "records": df.to_json(orient="records", date_format="iso"),
            "columns": list(df.columns),
            "row_count": int(len(df)),
            "error": "",
        }, default=str)
    except Exception as exc:
        return json.dumps({
            "executed": False,
            "error": str(exc),
            "records": "[]",
            "columns": [],
            "row_count": 0,
        })
    finally:
        engine.dispose()
