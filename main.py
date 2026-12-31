from uuid import uuid4

from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage
from langgraph.types import Command

from config.settings import GROQ_API_KEY, GROQ_MODEL, validate_config
from config.database import test_connection
from workflow.graph import build_workflow


def main():
    print("=" * 65)
    print("          AGENTIC AI - MYSQL SQL ANALYTICS ASSISTANT")
    print("=" * 65)

    problems = validate_config()
    if problems:
        print("Setup is not complete. Fix these in your .env file:")
        for problem in problems:
            print(" -", problem)
        print("Copy .env.example to .env and fill in your real values. See FIXES.md.")
        return

    test_connection()

    llm = ChatGroq(
        model=GROQ_MODEL,
        temperature=0,
        api_key=GROQ_API_KEY,
    )
    app = build_workflow(llm)
    config = {"configurable": {"thread_id": str(uuid4())}}

    print("\nAsk a data question. Type 'exit' to stop.")
    while True:
        question = input("\nYou: ").strip()
        if question.lower() in {"exit", "quit"}:
            print("Goodbye.")
            break
        if not question:
            continue

        try:
            result = app.invoke(
                {"question": question, "messages": [HumanMessage(content=question)]},
                config=config,
            )

            while result.get("__interrupt__"):
                request = result["__interrupt__"][0].value
                if hasattr(request, "model_dump"):
                    request = request.model_dump()
                print("\n--- LANGCHAIN HUMAN-IN-THE-LOOP MIDDLEWARE ---")
                for action in request.get("action_requests", []):
                    print("Tool:", action.get("name"))
                    print("Arguments:", action.get("args"))
                decision = input("Approve or reject? (approve/reject): ").strip().lower()
                if decision not in {"approve", "reject"}:
                    decision = "reject"
                result = app.invoke(
                    Command(resume={"decisions": [{"type": decision}]}),
                    config=config,
                )

            if result.get("insights"):
                print("\n===== FINAL INSIGHTS =====\n", result["insights"])
            elif result.get("error"):
                print("\nWorkflow message:", result["error"])
        except Exception as exc:
            print("\nApplication error:", exc)
            print("Check your .env values, MySQL permissions, schema and Groq API key.")


if __name__ == "__main__":
    main()
