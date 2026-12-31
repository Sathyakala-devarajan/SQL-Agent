"""Smoke test: no Groq key or MySQL needed. Run: python tests/smoke_test.py"""
import os, sys
os.environ.setdefault("GROQ_API_KEY", "dummy")
os.environ.setdefault("DB_USER", "u"); os.environ.setdefault("DB_PASSWORD", "p")
os.environ.setdefault("DB_NAME", "db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.sql_validator import validate_sql
assert validate_sql("SELECT * FROM order_details_v1")["valid"]
assert validate_sql("WITH t AS (SELECT * FROM order_details_v1) SELECT * FROM t")["valid"], "CTE"
assert validate_sql("SELECT city FROM order_details_v1 UNION SELECT city FROM order_details_v1")["valid"], "UNION"
assert not validate_sql("DELETE FROM order_details_v1")["valid"]
assert not validate_sql("SELECT * FROM secret_table")["valid"]
assert not validate_sql("SELECT LOAD_FILE('/etc/passwd') FROM order_details_v1")["valid"]
print("validator OK")

# Full graph with a fake LLM + SQLite stand-in for MySQL.
import tempfile
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from sqlalchemy import create_engine, text
import agents.sql_generator as sg, agents.database_executor as de
sg.get_database_schema = lambda: {"order_details_v1": ["city (varchar)", "sales (decimal)"]}
eng = create_engine(f"sqlite:///{tempfile.mktemp(suffix='.db')}")
with eng.begin() as c:
    c.execute(text("CREATE TABLE order_details_v1 (city TEXT, sales REAL)"))
    c.execute(text("INSERT INTO order_details_v1 VALUES ('Chennai',100),('Madurai',50)"))
de.get_engine = lambda: eng

class Fake(GenericFakeChatModel):
    def bind_tools(self, tools, **kw):
        return self

def run(decision):
    msgs = [AIMessage(content="SELECT city, SUM(sales) AS total FROM order_details_v1 GROUP BY city"),
            AIMessage(content="", tool_calls=[{"name": "execute_sql",
                "args": {"query": "SELECT city, SUM(sales) AS total FROM order_details_v1 GROUP BY city LIMIT 1000"},
                "id": "call1", "type": "tool_call"}]),
            AIMessage(content="Done"), AIMessage(content="Chennai leads.")]
    from workflow.graph import build_workflow
    app = build_workflow(Fake(messages=iter(msgs)))
    cfg = {"configurable": {"thread_id": decision}}
    r = app.invoke({"question": "sales by city",
                    "messages": [HumanMessage(content="sales by city")]}, config=cfg)
    assert r.get("__interrupt__"), "HITL approval interrupt missing"
    return app.invoke(Command(resume={"decisions": [{"type": decision}]}), config=cfg)

approved = run("approve")
assert approved["executed"] and "Chennai" in approved["records"], approved
rejected = run("reject")
assert not rejected["executed"], rejected
print("graph approve/reject OK")
print("ALL SMOKE TESTS PASSED")
