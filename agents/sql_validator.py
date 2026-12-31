import re

import sqlglot
from sqlglot import exp
from config.settings import ALLOWED_TABLES, DEMO_MODE, MAX_ROWS

# Generated SQL dialect follows the active database: SQLite in demo mode,
# MySQL otherwise. Parsing/rendering must match or strftime() etc. break.
DIALECT = "sqlite" if DEMO_MODE else "mysql"

BLOCKED_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
    exp.TruncateTable, exp.Command, exp.Into,
)
# Functions that can read files, stall the server, or leak server state.
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

def strip_ansi(text) -> str:
    """sqlglot underlines the bad token with ANSI codes (ESC[4m...ESC[0m);
    those show as garbage in Streamlit, so strip them from any message."""
    return _ANSI_RE.sub("", str(text or ""))

BLOCKED_FUNCTIONS = {"LOAD_FILE", "SLEEP", "BENCHMARK", "GET_LOCK",
                     "RELEASE_LOCK", "USER", "CURRENT_USER", "VERSION",
                     # SQLite file/extension access must never run.
                     "LOAD_EXTENSION", "READFILE", "WRITEFILE"}

def validate_sql(query: str) -> dict:
    try:
        statements = sqlglot.parse(query, read=DIALECT)
        if len(statements) != 1 or statements[0] is None:
            return {"valid": False, "repairable": False, "query": query, "message": "Only one SQL statement is allowed."}

        tree = statements[0]
        # Allow SELECT, CTE-wrapped SELECT, and UNION/INTERSECT/EXCEPT of SELECTs.
        if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
            return {"valid": False, "repairable": False, "query": query, "message": "Only SELECT queries are allowed."}

        # sqlglot walk() yields bare nodes in some versions, tuples in others.
        for _item in tree.walk():
            node = _item[0] if isinstance(_item, tuple) else _item
            if isinstance(node, BLOCKED_NODES):
                return {"valid": False, "repairable": False, "query": query, "message": "Write or DDL operations are not allowed."}
            if isinstance(node, exp.Func) and node.sql(dialect=DIALECT).split("(")[0].strip().upper() in BLOCKED_FUNCTIONS:
                return {"valid": False, "repairable": False, "query": query, "message": "That SQL function is not allowed."}
            if isinstance(node, exp.Lock):
                return {"valid": False, "repairable": False, "query": query, "message": "Locking clauses (FOR UPDATE) are not allowed."}

        # CTE names are aliases defined inside the query, not real tables.
        cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
        referenced_tables = {
            table.name.lower() for table in tree.find_all(exp.Table)
        } - cte_names
        if not referenced_tables:
            return {"valid": False, "repairable": False, "query": query, "message": "Query must read an approved table."}

        blocked = referenced_tables - ALLOWED_TABLES
        if blocked:
            return {
                "valid": False, "repairable": False, "query": query,
                "message": f"Table(s) not in ALLOWED_TABLES: {', '.join(sorted(blocked))}"
            }

        # Reject explicit database-qualified table references.
        for table in tree.find_all(exp.Table):
            if table.name.lower() in cte_names:
                continue
            if table.db or table.catalog:
                return {"valid": False, "repairable": False, "query": query, "message": "Database-qualified table names are not allowed."}

        limit = tree.args.get("limit")
        if limit is None:
            tree = tree.limit(MAX_ROWS)
        else:
            limit_expr = limit.expression
            if not isinstance(limit_expr, exp.Literal) or not limit_expr.is_int:
                return {"valid": False, "repairable": False, "query": query, "message": "LIMIT must be a positive integer."}
            if int(limit_expr.this) < 1 or int(limit_expr.this) > MAX_ROWS:
                return {"valid": False, "repairable": False, "query": query, "message": f"LIMIT must be between 1 and {MAX_ROWS}."}

        safe_sql = tree.sql(dialect=DIALECT)
        return {"valid": True, "repairable": False, "query": safe_sql, "message": "SQL passed read-only validation."}
    except Exception as exc:
        # Parse/syntax failure (e.g. "Expected END after CASE"): the LLM can
        # be asked to repair it. Security rejections above are NOT repairable.
        return {"valid": False, "repairable": True, "query": query,
                "message": strip_ansi(f"SQL parsing/validation failed: {exc}")}

def sql_validator_agent(state):
    result = validate_sql(state.get("sql_query", ""))
    print(f"\n[AGENT 2 - SQL VALIDATOR] {result['message']}")
    return {
        "is_valid": result["valid"],
        "sql_query": result["query"],
        "validation_message": strip_ansi(result["message"]),
        "validation_repairable": bool(result.get("repairable")),
    }
