import html
import json
from uuid import uuid4

import pandas as pd
import streamlit as st
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage
from langgraph.types import Command

from config.settings import (DEMO_MODE, GROQ_API_KEY, GROQ_MODEL,
                             groq_key_diagnostic, validate_config)
from config.database import test_connection
from workflow.graph import build_workflow
from ui.presentation import (
    build_chart_figure,
    chart_data,
    data_observations,
    display_dataframe,
    explain_sql,
    kpi_cards,
    normalize_insights,
    numeric_summary_dataframe,
    pretty_sql,
    prepare_result,
    strip_ansi,
)


st.set_page_config(
    page_title="AI SQL Data Assistant",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .main-title {font-size: 2.15rem; font-weight: 750; margin-bottom: 0.2rem;}
    .sub-title {color: #667085; font-size: 1rem; margin-bottom: 1.2rem;}
    .info-card {padding: 1rem; border: 1px solid rgba(128,128,128,.25);
                border-radius: 12px; min-height: 112px;}
    .section-label {font-size: .82rem; font-weight: 700; letter-spacing: .06em;
                    text-transform: uppercase; color: #667085; margin: .4rem 0 .25rem;}
    .question-card {font-size: 1.05rem; font-weight: 600;}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def load_agent():
    """Create one workflow instance per Streamlit server process."""
    llm = ChatGroq(
        model=GROQ_MODEL,
        temperature=0,
        api_key=GROQ_API_KEY,
    )
    return build_workflow(llm)


def initialize_session():
    defaults = {
        "thread_id": str(uuid4()),
        "pending_result": None,
        "last_result": None,
        "question_history": [],
        "pending_question": None,
        "last_question": "",
        "question_text": "",
        "db_checked": False,
        "db_error": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def run_query(question: str):
    st.session_state.thread_id = str(uuid4())
    agent = load_agent()
    config = {"configurable": {"thread_id": st.session_state.thread_id}}
    result = agent.invoke(
        {
            "question": question,
            "messages": [HumanMessage(content=question)],
        },
        config=config,
    )
    st.session_state.pending_result = result if result.get("__interrupt__") else None
    if not result.get("__interrupt__"):
        st.session_state.last_result = result
        st.session_state.last_question = question
        st.session_state.question_history.append(question)


def resume_workflow(decision: str):
    agent = load_agent()
    config = {"configurable": {"thread_id": st.session_state.thread_id}}
    # LangChain HumanInTheLoopMiddleware uses a HITLResponse in batched mode.
    resume_value = {"decisions": [{"type": decision}]}
    result = agent.invoke(Command(resume=resume_value), config=config)
    st.session_state.pending_result = result if result.get("__interrupt__") else None
    if not result.get("__interrupt__"):
        st.session_state.last_result = result
        pending = st.session_state.get("pending_question")
        if pending:
            st.session_state.last_question = pending
            st.session_state.question_history.append(pending)
        st.session_state.pending_question = None


def get_hitl_review_details(interrupt_value):
    """Normalize the middleware interrupt payload for the Streamlit review panel."""
    if hasattr(interrupt_value, "model_dump"):
        interrupt_value = interrupt_value.model_dump()
    if not isinstance(interrupt_value, dict):
        return {"query": "", "tool_name": "execute_sql", "description": str(interrupt_value)}

    action_requests = interrupt_value.get("action_requests", [])
    if action_requests:
        action = action_requests[0]
        if hasattr(action, "model_dump"):
            action = action.model_dump()
        if not isinstance(action, dict):
            action = {}
        arguments = action.get("args", action.get("arguments", {}))
        if not isinstance(arguments, dict):
            arguments = {}
        return {
            "query": arguments.get("query", ""),
            "tool_name": action.get("name", "execute_sql"),
            "description": action.get("description", "Review the SQL tool call before execution."),
        }

    # Fallback keeps the page informative if the installed LangChain version
    # changes the interrupt payload representation.
    return {
        "query": interrupt_value.get("sql_query", ""),
        "tool_name": "execute_sql",
        "description": interrupt_value.get("description", "Review the SQL tool call before execution."),
    }


def dataframe_from_result(result):
    try:
        records = json.loads(result.get("records", "[]"))
        return pd.DataFrame(records)
    except Exception:
        return pd.DataFrame()


def show_sql_explanation(query: str):
    """Render the plain-English structure of the generated SQL."""
    explanation = explain_sql(query)
    left, right = st.columns(2)
    midpoint = (len(explanation) + 1) // 2
    for column, items in ((left, explanation[:midpoint]), (right, explanation[midpoint:])):
        with column:
            for label, text in items:
                st.markdown(f"- **{label}:** {text}")


def show_sql_card(query: str, *, expanded: bool = True):
    """Collapsible, syntax-highlighted and copy-friendly SQL card."""
    with st.expander("💻 Generated SQL query", expanded=expanded):
        if query:
            # st.code provides syntax highlighting and a built-in copy button.
            st.code(pretty_sql(query), language="sql")
            st.markdown('<div class="section-label">What this query does</div>', unsafe_allow_html=True)
            show_sql_explanation(query)
        else:
            st.info("No SQL query was returned.")


def show_structured_chart(df: pd.DataFrame):
    """Bar/line chart with readable month/category labels."""
    prepared_chart = chart_data(df)
    if prepared_chart is None:
        st.info("A chart needs at least two rows and one numeric column.")
        return
    chart_df, x_label, y_label, is_time_series = prepared_chart
    default = "Line" if is_time_series else "Bar"
    chart_type = st.radio(
        "Chart type",
        ["Bar", "Line"],
        index=["Bar", "Line"].index(default),
        horizontal=True,
        key="result_chart_type",
    )
    # Matplotlib with positional x: preserves chronological month order and
    # a data-based y scale (st.line_chart re-sorts text labels alphabetically).
    fig = build_chart_figure(chart_df, x_label, y_label, chart_type)
    st.pyplot(fig, use_container_width=True)
    import matplotlib.pyplot as plt
    plt.close(fig)
    st.caption(f"{chart_type} chart: {y_label} by {x_label}")


def show_insights(df: pd.DataFrame, insight_text: str):
    """Deterministic data observations plus cleaned AI insight bullets."""
    observations = data_observations(df)
    ai_bullets = normalize_insights(insight_text)
    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.markdown("**📌 Key observations from the data**")
            for bullet in observations:
                st.markdown(f"- {bullet}")
    with right:
        with st.container(border=True):
            st.markdown("**💡 AI business insights**")
            if ai_bullets:
                for bullet in ai_bullets:
                    st.markdown(f"- {bullet}")
            else:
                st.info("No AI insight text was generated for this query.")


initialize_session()

_config_problems = validate_config()
if _config_problems:
    st.error("Setup is not complete yet. Fix these in your .env file, then restart the app:")
    for _problem in _config_problems:
        st.write(f"- {_problem}")
    if DEMO_MODE:
        st.info("Demo mode needs only GROQ_API_KEY in Streamlit Secrets "
                "(App settings -> Secrets), plus DEMO_MODE = \"true\".")
    else:
        st.info("Copy .env.example to .env, add your Groq API key and MySQL "
                "credentials, set DB_NAME and ALLOWED_TABLES to your real tables. "
                "See FIXES.md for step-by-step Windows instructions.")
    st.stop()

st.markdown('<div class="main-title">📊 AI SQL Data Assistant</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-title">Ask questions in plain English. The AI writes SQL, '
    'checks it, requests your approval, and explains the results.</div>',
    unsafe_allow_html=True,
)
if DEMO_MODE:
    st.info("🧪 **Demo mode — sample sales data.** You are exploring 500 sample "
            "orders (2024–2025) across products, categories, regions and cities. "
            "No real database is connected; ask a question below to try the agent.")

with st.sidebar:
    st.header("About this application")
    st.write(
        ("This demo lets you explore sample sales data without manually "
         if DEMO_MODE else
         "This application lets you explore your MySQL data without manually ") +
        "writing every SQL query. You ask a question in everyday English; "
        "the AI prepares a SQL query and explains the result."
    )
    st.divider()
    st.subheader("How it works")
    st.markdown(
        """
        1. **Ask** – Enter a question.
        2. **Generate SQL** – AI converts it into a SQL query.
        3. **Validate** – A validator checks that it is a permitted read-only query.
        4. **Human approval** – LangChain HumanInTheLoopMiddleware pauses the database tool.
        5. **Execute** – The tool runs only after you approve it.
        6. **Analyze** – Pandas summarizes the returned data.
        7. **Visualize** – A chart helps reveal patterns.
        8. **Explain** – AI produces business-friendly insights.
        """
    )
    st.divider()
    st.subheader("Database connection")
    if st.button("Test demo data" if DEMO_MODE else "Test MySQL connection",
                 use_container_width=True):
        try:
            test_connection()
            st.session_state.db_checked = True
            st.session_state.db_error = None
            st.success("Demo sample data is ready." if DEMO_MODE
                       else "MySQL connection successful.")
        except Exception as exc:
            st.session_state.db_checked = False
            st.session_state.db_error = str(exc)
            st.error("Connection failed. Check your settings/secrets.")
    if st.session_state.db_error:
        with st.expander("View connection error"):
            st.code(strip_ansi(st.session_state.db_error))
    _diag = groq_key_diagnostic()
    st.caption(f"Groq key check: present={_diag['present']}, "
               f"length={_diag['length']}, starts with gsk_={_diag['starts_with_gsk']}, "
               f"spaces={_diag['has_spaces']}, ascii={_diag['ascii_only']}, "
               f"last4={_diag['last4']}, fingerprint={_diag['fingerprint']}")
    st.caption("Demo mode: sample data only, no database credentials needed."
               if DEMO_MODE else
               "Credentials are read from your local .env file.")

st.subheader("Ask your data question")
examples = [
    "Show total sales by month for 2024 and 2025.",
    "Which product category has the highest total sales?",
    "Show the top 10 products by total revenue.",
    "Show total sales by region.",
    "How many orders are there in each city?",
    "Show the top 10 customers by total order value.",
] if DEMO_MODE else [
    "Show the total sales by month.",
    "Which product category has the highest sales?",
    "Show the top 10 customers by total order value.",
    "How many orders are there in each city?",
]
def _apply_example():
    choice = st.session_state.get("example_choice", "")
    if choice and choice != "Choose an example...":
        st.session_state.question_text = choice

st.selectbox("Try an example question", ["Choose an example..."] + examples,
             key="example_choice", on_change=_apply_example)
with st.form("question_form", clear_on_submit=False):
    question = st.text_area(
        "Enter your question",
        key="question_text",
        placeholder="Example: Show total sales by product category",
        height=90,
    )
    submitted = st.form_submit_button("Generate SQL query", type="primary", use_container_width=True)

if submitted:
    if not question.strip():
        st.warning("Please enter a question first.")
    else:
        st.session_state.pending_question = question.strip()
        st.session_state.last_result = None
        with st.spinner("The AI is preparing and validating your SQL query..."):
            try:
                run_query(question.strip())
            except Exception as exc:
                st.error("The workflow could not start. Check the configuration and terminal error.")
                st.exception(exc)

pending = st.session_state.pending_result
if pending and pending.get("__interrupt__"):
    interrupt_info = pending["__interrupt__"][0].value
    review = get_hitl_review_details(interrupt_info)
    st.divider()
    st.subheader("🔐 Step 2 — Review and approve the SQL")
    st.caption(
        "The database tool is paused and will not run until you approve this exact query."
    )

    with st.container(border=True):
        st.markdown('<div class="section-label">Your question</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="question-card">{html.escape(str(st.session_state.get("pending_question", "")))}</div>',
            unsafe_allow_html=True,
        )
        st.write("")
        show_sql_card(review["query"], expanded=True)
        st.success(
            "✅ Safety check passed: read-only SELECT, approved table(s) only, "
            "and the execution tool validates it again before running."
        )
        st.caption(f"Tool requesting approval: `{review['tool_name']}` · {review['description']}")

        approve_col, reject_col = st.columns(2)
        with approve_col:
            approve = st.button(
                "✅ Approve and run query",
                type="primary",
                use_container_width=True,
            )
        with reject_col:
            reject = st.button("❌ Reject query", use_container_width=True)
        st.caption(
            "To change the query, reject it and ask the question again with "
            "the correction. Edited SQL is never run without validation and approval."
        )

    if approve or reject:
        decision = "approve" if approve else "reject"
        with st.spinner("Continuing the workflow..."):
            try:
                resume_workflow(decision)
                st.rerun()
            except Exception as exc:
                st.error("Could not resume the workflow.")
                st.exception(exc)

result = st.session_state.last_result
if result:
    st.divider()
    if result.get("error") and not result.get("executed"):
        st.subheader("⚠️ Query not executed")
        if st.session_state.get("last_question"):
            st.markdown(f"**Question:** {st.session_state.last_question}")
        st.error(strip_ansi(result["error"]))
        if result.get("sql_query"):
            show_sql_card(result["sql_query"], expanded=False)
    elif result.get("executed"):
        raw_df = dataframe_from_result(result)
        df = prepare_result(raw_df)

        st.subheader("✅ Step 3 — Structured result")
        if st.session_state.get("last_question"):
            with st.container(border=True):
                st.markdown('<div class="section-label">Question</div>', unsafe_allow_html=True)
                st.markdown(
                    f'<div class="question-card">{html.escape(str(st.session_state.last_question))}</div>',
                    unsafe_allow_html=True,
                )

        # 1) KPI cards first, so the answer is visible without scrolling
        # through raw SQL or JSON.
        cards = kpi_cards(df, row_count=result.get("row_count", len(df)))
        if cards:
            card_columns = st.columns(len(cards))
            for column, card in zip(card_columns, cards):
                with column:
                    with st.container(border=True):
                        st.metric(card["label"], card["value"], help=card.get("help"))
                        if card.get("help"):
                            st.caption(card["help"])

        if df.empty:
            st.info("The query ran successfully but returned no rows.")
        else:
            # 2) Chart before the detailed table.
            st.markdown("### 📈 Chart")
            with st.container(border=True):
                show_structured_chart(df)

            # 3) Formatted table (Jan 2024, ₹ totals, readable headings).
            st.markdown("### 📋 Data table")
            st.dataframe(
                display_dataframe(df),
                use_container_width=True,
                hide_index=True,
            )
            download_col, note_col = st.columns([1, 3])
            with download_col:
                st.download_button(
                    "⬇️ Download CSV",
                    data=raw_df.to_csv(index=False).encode("utf-8"),
                    file_name="ai_sql_query_results.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
            with note_col:
                st.caption("CSV contains the original returned values; the table above is formatted for reading.")

            # 4) Insights as bullets, not a raw paragraph/JSON block.
            st.markdown("### 💡 Insights")
            show_insights(df, result.get("insights", ""))

            # 5) Supporting detail stays available but collapsed.
            summary_df = numeric_summary_dataframe(df)
            if not summary_df.empty:
                with st.expander("🔎 Numeric summary", expanded=False):
                    st.dataframe(summary_df, use_container_width=True, hide_index=True)

        show_sql_card(result.get("sql_query", ""), expanded=False)
    else:
        st.info(strip_ansi(result.get("error", "The workflow finished without a query result.")))

if st.session_state.question_history:
    with st.expander("Recent questions in this session"):
        for index, old_question in enumerate(reversed(st.session_state.question_history[-10:]), start=1):
            st.write(f"{index}. {old_question}")

st.divider()
st.caption(
    ("Learning-project note: this demo uses synthetic sample data. "
     if DEMO_MODE else
     "Learning-project note: use a dedicated MySQL account with SELECT-only permissions. ") +
    "Review every proposed query before approving it. Session memory is temporary and "
    "is cleared when the Streamlit session or application restarts."
)
