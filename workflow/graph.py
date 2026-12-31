import json
from typing import Annotated, TypedDict

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import InMemorySaver

from agents.sql_generator import (build_sql_generator, build_sql_repair,
                                  sql_generator_agent, sql_repair_agent)
from agents.sql_validator import sql_validator_agent
from agents.database_executor import execute_sql
from agents.data_analysis import data_analysis_agent
from agents.visualization import visualization_agent
from agents.insight_generator import insight_generator_agent


class AgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    question: str
    sql_query: str
    is_valid: bool
    validation_message: str
    validation_repairable: bool
    repair_attempts: int
    executed: bool
    records: str
    columns: list
    row_count: int
    analysis: str
    dataframe_json: str
    chart_type: str
    insights: str
    error: str


def build_workflow(llm):
    # Keep the existing SQL Generator Agent and its prompt/chain.
    sql_chain = build_sql_generator(llm)
    repair_chain = build_sql_repair(llm)

    def generator_node(state):
        return sql_generator_agent(state, sql_chain)

    def repair_node(state):
        return sql_repair_agent(state, repair_chain)

    # LangChain middleware pauses the execute_sql tool call before the
    # tool function reaches MySQL. The parent StateGraph checkpointer
    # stores the paused execution and resumes it after user approval.
    execution_agent = create_agent(
        model=llm,
        tools=[execute_sql],
        system_prompt=(
            "You are the database execution assistant. "
            "You will receive one SQL query that has already passed the SQL "
            "validation agent. Call the execute_sql tool exactly once with "
            "that SQL query. Do not rewrite, optimize, or invent another query. "
            "If the tool call is rejected, do not try again; explain that the "
            "user rejected execution. Do not answer with fabricated results."
        ),
        middleware=[
            HumanInTheLoopMiddleware(
                interrupt_on={
                    "execute_sql": {
                        "allowed_decisions": ["approve", "reject"],
                        "description": "Review this validated SQL query before it runs against MySQL.",
                    }
                }
                # Default batched mode keeps the approval response simple:
                # {"decisions": [{"type": "approve"}]} or reject.
            )
        ],
    )

    def prepare_execution_node(state):
        # This message gives the execution sub-agent the exact validated SQL.
        instruction = (
            "Run the following validated SQL query using the execute_sql tool. "
            "Pass the query exactly as written; do not modify it.\n\n"
            f"{state.get('sql_query', '')}"
        )
        return {"messages": [HumanMessage(content=instruction)]}

    def collect_execution_result_node(state):
        # The tool returns a JSON string. Read the latest execute_sql result.
        for message in reversed(state.get("messages", [])):
            if isinstance(message, ToolMessage) and message.name == "execute_sql":
                content = message.content
                try:
                    payload = json.loads(content) if isinstance(content, str) else content
                except Exception:
                    payload = None

                if isinstance(payload, dict) and "executed" in payload:
                    return {
                        "executed": bool(payload.get("executed")),
                        "records": payload.get("records", "[]"),
                        "columns": payload.get("columns", []),
                        "row_count": payload.get("row_count", 0),
                        "error": payload.get("error", ""),
                    }

                return {
                    "executed": False,
                    "records": "[]",
                    "columns": [],
                    "row_count": 0,
                    "error": str(content) or "The SQL tool was rejected or did not return a result.",
                }

        return {
            "executed": False,
            "records": "[]",
            "columns": [],
            "row_count": 0,
            "error": "The execution agent did not return an execute_sql tool result.",
        }

    def insight_node(state):
        return insight_generator_agent(state, llm)

    MAX_REPAIR_ATTEMPTS = 2

    def after_validation(state):
        if state.get("is_valid"):
            return "prepare_execution"
        # Only parse/syntax failures get auto-repair (max 2 attempts, then
        # re-validated). Security rejections go straight to invalid and are
        # never executed or sent back for rewriting.
        if (state.get("validation_repairable")
                and int(state.get("repair_attempts", 0)) < MAX_REPAIR_ATTEMPTS):
            return "repair"
        return "invalid"

    def after_execution(state):
        return "analysis" if state.get("executed") else "failure"

    def invalid_node(state):
        print("\n[WORKFLOW] Query rejected by validator:", state.get("validation_message"))
        message = state.get("validation_message", "Invalid SQL.")
        if int(state.get("repair_attempts", 0)) > 0:
            message += (" Auto-repair was tried "
                        f"{state.get('repair_attempts')} time(s) and the query "
                        "still did not pass validation, so nothing was executed. "
                        "Please rephrase the question more simply.")
        return {"error": message}

    def failure_node(state):
        print("\n[WORKFLOW] Database execution did not complete:", state.get("error"))
        return {}

    graph = StateGraph(AgentState)
    graph.add_node("generate", generator_node)
    graph.add_node("validate", sql_validator_agent)
    graph.add_node("repair", repair_node)
    graph.add_node("prepare_execution", prepare_execution_node)

    # create_agent is a LangGraph subgraph. Its middleware interrupts are
    # propagated through this parent graph and use the parent's checkpointer.
    graph.add_node("execute_with_hitl", execution_agent)
    graph.add_node("collect_execution_result", collect_execution_result_node)

    graph.add_node("analysis", data_analysis_agent)
    graph.add_node("visualize", visualization_agent)
    graph.add_node("insights", insight_node)
    graph.add_node("invalid", invalid_node)
    graph.add_node("failure", failure_node)

    graph.add_edge(START, "generate")
    graph.add_edge("generate", "validate")
    graph.add_conditional_edges("validate", after_validation, {
        "prepare_execution": "prepare_execution",
        "repair": "repair",
        "invalid": "invalid",
    })
    graph.add_edge("repair", "validate")
    graph.add_edge("prepare_execution", "execute_with_hitl")
    graph.add_edge("execute_with_hitl", "collect_execution_result")
    graph.add_conditional_edges("collect_execution_result", after_execution, {
        "analysis": "analysis",
        "failure": "failure",
    })
    graph.add_edge("analysis", "visualize")
    graph.add_edge("visualize", "insights")
    graph.add_edge("insights", END)
    graph.add_edge("invalid", END)
    graph.add_edge("failure", END)

    # Parent checkpointer also persists the nested agent's HITL pause.
    memory = InMemorySaver()
    return graph.compile(checkpointer=memory)
