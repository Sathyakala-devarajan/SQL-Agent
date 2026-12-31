import re
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.output_parsers import StrOutputParser
from config.database import get_database_schema
from config.settings import DEMO_MODE, MAX_ROWS

# Shared by first generation and auto-repair. Complex percentage/CASE queries
# are where LLMs most often drop an END or a closing parenthesis, which made
# sqlglot fail with "Expected END after CASE" before HITL approval.
STRICT_MYSQL_RULES = """
Strict MySQL syntax rules (follow exactly):
- Return exactly ONE read-only SELECT (or WITH ... SELECT) statement.
  SQL only: no markdown fences, no explanation, no comments, and never
  INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/TRUNCATE.
- Use only tables/columns in the supplied schema, with explicit JOINs.
- Balance every parenthesis. Before answering, mentally count opening and
  closing parentheses; they must match.
- Every CASE must be complete: CASE WHEN <condition> THEN <value>
  ELSE <value> END. Never omit ELSE or END, including inside aggregates.
  Valid pattern: COUNT(DISTINCT CASE WHEN <condition> THEN od.customer_id
  ELSE NULL END)
- Percentage pattern: wrap the whole numerator and denominator, e.g.
  (COUNT(DISTINCT CASE WHEN <condition> THEN od.customer_id ELSE NULL END)
   * 100.0) / NULLIF(COUNT(DISTINCT od.customer_id), 0)
- For relative dates prefer DATE_SUB(CURDATE(), INTERVAL 2 DAY) or
  DATE_ADD(CURDATE(), INTERVAL 2 DAY). Do not write
  DATE(col) = CURDATE() - INTERVAL 2 DAY.
- Keep the query as simple as the question allows; avoid nested CASE inside
  CASE unless truly required.
- Add a LIMIT no greater than {max_rows}.
"""


STRICT_SQLITE_RULES = """
Strict SQLite syntax rules (follow exactly):
- Return exactly ONE read-only SELECT (or WITH ... SELECT) statement.
  SQL only: no markdown fences, no explanation, no comments, and never
  INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/TRUNCATE.
- Use only tables/columns in the supplied schema, with explicit JOINs.
  order_date is stored as ISO text 'YYYY-MM-DD'.
- This is SQLite, NOT MySQL. Never use DATE_FORMAT, CURDATE, NOW, DATE_SUB,
  DATE_ADD, INTERVAL, MONTH(), YEAR(), IFNULL is allowed but prefer COALESCE.
- Month grouping: strftime('%Y-%m', order_date) AS month.
  Year: strftime('%Y', order_date). Today: date('now').
  Relative dates: date('now', '-2 days'), date(order_date, '+1 month').
- Balance every parenthesis. Every CASE must be complete:
  CASE WHEN <condition> THEN <value> ELSE <value> END.
- Percentage pattern: (COUNT(DISTINCT CASE WHEN <condition>
  THEN od.customer_id ELSE NULL END) * 100.0)
  / NULLIF(COUNT(DISTINCT od.customer_id), 0)
- Keep the query as simple as the question allows.
- Add a LIMIT no greater than {max_rows}.
"""

DIALECT_NAME = "SQLite" if DEMO_MODE else "MySQL"
STRICT_RULES = STRICT_SQLITE_RULES if DEMO_MODE else STRICT_MYSQL_RULES


def build_sql_generator(llm):
    prompt = ChatPromptTemplate.from_messages([
        ("system", "\nYou are a careful " + DIALECT_NAME
         + " analytics SQL generator.\n" + STRICT_RULES + """
Schema:
{schema}
"""),
        MessagesPlaceholder("history", optional=True),
        ("human", "User question: {question}")
    ])
    return prompt | llm | StrOutputParser()


def build_sql_repair(llm):
    """Chain used only when validation fails to PARSE the generated SQL."""
    prompt = ChatPromptTemplate.from_messages([
        ("system", """
You repair broken SQL analytics SQL. The previous query failed parsing/
validation; rewrite it as one correct query that answers the same question
with the same tables, columns, filters and meaning. Fix syntax only - do
not change the business logic, do not add tables, and do not weaken safety.
""" + STRICT_RULES + """
Schema:
{schema}
"""),
        ("human", """User question: {question}

Broken SQL:
{broken_sql}

Validation error:
{validation_error}

Repair attempt {attempt} of 2. Return the corrected SQL only.""")
    ])
    return prompt | llm | StrOutputParser()


def _schema_text() -> str:
    schema = get_database_schema()
    schema_text = "\n".join(
        f"{table}: {', '.join(columns)}" for table, columns in schema.items()
    )
    if not schema_text:
        raise RuntimeError(
            "No allowlisted tables were found. Check ALLOWED_TABLES"
            + ("" if DEMO_MODE else " and DB_NAME") + " in .env / Streamlit Secrets."
        )
    return schema_text


def extract_sql(raw: str) -> str:
    """Strip markdown fences/prose; keep WITH...SELECT CTEs intact."""
    text = re.sub(r"^```(?:sql)?\s*|\s*```$", "", (raw or "").strip(),
                  flags=re.I).strip()
    match = re.search(r"((?:WITH|SELECT)\b.*)", text, flags=re.I | re.S)
    sql = match.group(1).strip() if match else text
    return sql.rstrip(";").strip()


def sql_generator_agent(state, chain):
    raw_sql = chain.invoke({
        "max_rows": MAX_ROWS,
        "schema": _schema_text(),
        "history": [],  # replaying tool messages breaks the Groq chat call on follow-up questions
        "question": state["question"],
    })
    sql = extract_sql(raw_sql)
    print("\n[AGENT 1 - SQL GENERATOR]\n", sql)
    return {
        "sql_query": sql,
        "is_valid": False,
        "approved": False,
        "executed": False,
        "error": "",
        "repair_attempts": 0,
        "validation_repairable": False,
    }


def sql_repair_agent(state, chain):
    """One auto-repair attempt; result goes back through the validator.

    Never executes anything itself, so HITL approval and all security
    checks still apply to the repaired query exactly as to the original.
    """
    attempt = int(state.get("repair_attempts", 0)) + 1
    try:
        raw_sql = chain.invoke({
            "max_rows": MAX_ROWS,
            "schema": _schema_text(),
            "question": state.get("question", ""),
            "broken_sql": state.get("sql_query", ""),
            "validation_error": state.get("validation_message", ""),
            "attempt": attempt,
        })
        sql = extract_sql(raw_sql)
    except Exception as exc:  # LLM/schema failure: stop repairing, fail safe
        print(f"\n[AGENT 1B - SQL REPAIR] attempt {attempt} failed: {exc}")
        return {
            "repair_attempts": 2,  # exhaust budget -> invalid node, no execution
            "is_valid": False,
            "executed": False,
            "validation_repairable": False,
        }
    print(f"\n[AGENT 1B - SQL REPAIR] attempt {attempt}\n", sql)
    return {
        "sql_query": sql,
        "is_valid": False,
        "executed": False,
        "error": "",
        "repair_attempts": attempt,
        "validation_repairable": False,
    }
