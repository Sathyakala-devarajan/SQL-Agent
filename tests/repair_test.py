"""Auto-repair tests: no Groq key or MySQL needed.

Run: python tests/repair_test.py
Covers the reported failure: "Expected END after CASE" on a complex
COUNT(DISTINCT CASE WHEN DATE(...) = CURDATE() - INTERVAL 2 DAY ...) * 100
percentage query, with ANSI underline codes leaking into the UI message.
"""
import os, sys, tempfile
os.environ.setdefault("GROQ_API_KEY", "dummy")
os.environ.setdefault("DB_USER", "u"); os.environ.setdefault("DB_PASSWORD", "p")
os.environ.setdefault("DB_NAME", "db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.sql_validator import validate_sql, strip_ansi
from ui.presentation import strip_ansi as ui_strip_ansi

# 1) Valid COUNT(DISTINCT CASE...) percentage query passes validation.
valid_pct = (
    "SELECT (COUNT(DISTINCT CASE WHEN DATE(od.order_date) = "
    "DATE_SUB(CURDATE(), INTERVAL 2 DAY) THEN od.customer_id ELSE NULL END) "
    "* 100.0) / NULLIF(COUNT(DISTINCT od.customer_id), 0) AS pct "
    "FROM order_details_v1 od"
)
result = validate_sql(valid_pct)
assert result["valid"], result
print("valid CASE percentage query OK")

# 2) Malformed version (missing END, as generated) fails as REPAIRABLE,
#    and the message contains no ANSI escape codes.
malformed = (
    "SELECT COUNT(DISTINCT CASE WHEN DATE(od.order_date) = "
    "CURDATE() - INTERVAL 2 DAY THEN od.customer_id) * 100 "
    "FROM order_details_v1 od"
)
result = validate_sql(malformed)
assert not result["valid"] and result["repairable"], result
assert "Expected END after CASE" in result["message"], result
assert "\x1b" not in result["message"], repr(result["message"])
assert strip_ansi("\x1b[4m100\x1b[0m") == "100"
assert ui_strip_ansi("\x1b[4m100\x1b[0m") == "100"
print("malformed CASE -> repairable, ANSI stripped OK")

# 3) Security rejections are NOT repairable (never sent back for rewriting).
for bad in ("DELETE FROM order_details_v1",
            "SELECT * FROM secret_table",
            "SELECT LOAD_FILE('/etc/passwd') FROM order_details_v1"):
    result = validate_sql(bad)
    assert not result["valid"] and not result["repairable"], (bad, result)
print("security rejections not repairable OK")

# 4) Full graph with fake LLM: malformed -> auto-repair -> valid -> HITL.
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from sqlalchemy import create_engine, text
import agents.sql_generator as sg, agents.database_executor as de

sg.get_database_schema = lambda: {
    "order_details_v1": ["customer_id (int)", "order_date (date)", "city (varchar)"]}
eng = create_engine(f"sqlite:///{tempfile.mktemp(suffix='.db')}")
with eng.begin() as c:
    c.execute(text("CREATE TABLE order_details_v1 "
                   "(customer_id INTEGER, order_date TEXT, city TEXT)"))
    c.execute(text("INSERT INTO order_details_v1 VALUES "
                   "(1,'2026-12-29','Chennai'),(2,'2026-12-29','Madurai')"))
de.get_engine = lambda: eng


class Fake(GenericFakeChatModel):
    def bind_tools(self, tools, **kw):
        return self


def build(msgs):
    from workflow.graph import build_workflow
    return build_workflow(Fake(messages=iter(msgs)))


repaired = ("SELECT COUNT(DISTINCT CASE WHEN city = 'Chennai' "
            "THEN customer_id ELSE NULL END) AS chennai_customers "
            "FROM order_details_v1")
app = build([
    AIMessage(content=malformed),          # initial generation: broken
    AIMessage(content=repaired),           # repair attempt 1: fixed
    AIMessage(content="", tool_calls=[{"name": "execute_sql",
        "args": {"query": repaired + " LIMIT 1000"},
        "id": "call1", "type": "tool_call"}]),
    AIMessage(content="Done"),
    AIMessage(content="One Chennai customer."),
])
cfg = {"configurable": {"thread_id": "repair-ok"}}
r = app.invoke({"question": "percentage of customers 2 days ago",
                "messages": [HumanMessage(content="q")]}, config=cfg)
assert r.get("__interrupt__"), f"repaired query should reach HITL approval: {r}"
r = app.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config=cfg)
assert r["executed"] and "chennai_customers" in r["records"], r
assert r.get("repair_attempts") == 1, r
print("graph malformed -> repair -> HITL approve -> executed OK")

# 5) Repair budget exhausted: still broken after 2 attempts -> invalid,
#    nothing executed, friendly error, no ANSI codes.
app = build([AIMessage(content=malformed)] * 3)  # initial + 2 repairs
cfg = {"configurable": {"thread_id": "repair-exhausted"}}
r = app.invoke({"question": "percentage", "messages": [HumanMessage(content="q")]},
               config=cfg)
assert not r.get("__interrupt__") and not r.get("executed"), r
assert r.get("repair_attempts") == 2, r
assert "Auto-repair was tried 2" in r["error"], r["error"]
assert "\x1b" not in r["error"], repr(r["error"])
print("repair exhausted -> invalid, not executed OK")

# 6) Security rejection: no repair attempted at all.
app = build([AIMessage(content="DELETE FROM order_details_v1")])
cfg = {"configurable": {"thread_id": "security"}}
r = app.invoke({"question": "delete", "messages": [HumanMessage(content="q")]},
               config=cfg)
assert not r.get("__interrupt__") and not r.get("executed"), r
assert r.get("repair_attempts", 0) == 0, r
print("security rejection -> no repair OK")

print("ALL REPAIR TESTS PASSED")
