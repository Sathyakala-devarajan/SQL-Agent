# Agentic AI SQL Analytics Assistant (VS Code + Streamlit + MySQL)

This learning project lets a user ask questions about MySQL data in plain English.
The existing SQL Generator Agent and SQL Validation Agent are retained. After
validation, a LangChain agent calls the `execute_sql` tool. The built-in
`HumanInTheLoopMiddleware` pauses that tool call and asks a person to approve or
reject it before the database tool can run.

The remaining workflow uses Pandas for analysis, Streamlit charts for visualization,
and Groq for business-friendly insights.

## 1. Requirements

- Python 3.10 or newer
- MySQL Server running locally or on an approved database host
- A MySQL database with tables you are allowed to read
- Groq API key

## 2. Open in VS Code

1. Extract the ZIP.
2. Open the `ai_sql_agent_project` folder in VS Code.
3. Open Terminal > New Terminal.
4. Create and activate a virtual environment:

   Windows PowerShell:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   Windows Command Prompt:
   ```bat
   py -m venv .venv
   .\.venv\Scripts\activate.bat
   ```

5. Install dependencies:
   ```bash
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

   **Version note:** The built-in `HumanInTheLoopMiddleware` requires LangChain 1.x.
   Do not downgrade `langchain` to 0.3.x for this version of the project.

## 3. Configure environment variables

1. Copy `.env.example` and rename the copy to `.env`.
2. Add your real Groq API key and MySQL credentials.
3. Set `DB_NAME` to your actual database.
4. Set `ALLOWED_TABLES` to the exact table names the agent may read.

Example:
```env
GROQ_API_KEY=your_real_key
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=ai_agent
DB_PASSWORD=your_mysql_password
DB_NAME=your_database
ALLOWED_TABLES=orders,customers,products
MAX_ROWS=1000
```

Do not share your `.env` file or commit it to Git.

## 4. MySQL permissions

Use a dedicated read-only MySQL account. Run the following as a MySQL administrator,
replacing the database and username as required:

```sql
CREATE USER 'ai_agent'@'localhost' IDENTIFIED BY 'Use_A_Strong_Password';
GRANT SELECT ON your_database.* TO 'ai_agent'@'localhost';
FLUSH PRIVILEGES;
```

If your MySQL client connects as `127.0.0.1` and the account above does not match,
an administrator may also need to create/grant the corresponding
`'ai_agent'@'127.0.0.1'` account. Do not grant INSERT, UPDATE, DELETE, DROP, or
schema privileges to the agent.

## 5. Run the Streamlit application

```bash
streamlit run streamlit_app.py
```

Open the local URL shown in the terminal (usually `http://localhost:8501`).

1. Use **Test MySQL connection** in the sidebar.
2. Enter a question such as:
   - Show total sales by month.
   - Which product category has the highest sales?
   - Show the top 10 customers by total order value.
3. Click **Generate SQL query**.
4. The SQL Generator Agent creates a query.
5. The SQL Validation Agent checks the query.
6. LangChain `HumanInTheLoopMiddleware` pauses the `execute_sql` tool call.
7. Review the SQL displayed in the approval panel.
8. Click **Approve and run query** or **Reject query**.
9. Review the structured approval card: question, formatted SQL, plain-English
   query explanation and safety check. Approve or reject the exact query.
10. If approved, read the structured result in order: KPI cards, chart,
    formatted data table, bullet insights, numeric summary and collapsible SQL.
11. Download the original returned values as CSV if required.

To run the terminal version instead:
```bash
python main.py
```

## 6. Project workflow

```text
User question
     |
     v
SQL Generator Agent             (existing code retained)
     |
     v
SQL Validation Agent            (existing code retained)
     |
     v
Execution Agent / execute_sql tool
     |
     v
LangChain HumanInTheLoopMiddleware
     |
     +---- Reject ----> Stop execution
     |
     +---- Approve ---> Revalidate SQL -> Execute in MySQL
                                      |
                                      v
                                Pandas Analysis
                                      |
                                      v
                                Visualization
                                      |
                                      v
                                AI Insights
```

## 7. How Human-in-the-Loop works here

The middleware is configured on the agent that owns the `execute_sql` tool:

```python
HumanInTheLoopMiddleware(
    interrupt_on={
        "execute_sql": {
            "allowed_decisions": ["approve", "reject"],
            "description": "Review this SQL query before it runs against MySQL.",
        }
    }
)
```

- `execute_sql` is the tool that accesses MySQL.
- The middleware intercepts the tool call before the function executes.
- The Streamlit page displays the tool name and SQL arguments.
- **Approve** resumes the paused LangGraph workflow and permits the tool call.
- **Reject** prevents the tool call from running.
- A LangGraph checkpointer stores the paused state so the same run can resume.

The middleware uses the default batched approval mode. The resume response is:
```python
Command(resume={"decisions": [{"type": "approve"}]})
```
For rejection:
```python
Command(resume={"decisions": [{"type": "reject"}]})
```

## 8. Project structure

```text
ai_sql_agent_project/
├── agents/
│   ├── sql_generator.py       # Existing SQL Generator Agent
│   ├── sql_validator.py       # Existing SQL Validation Agent
│   ├── database_executor.py   # execute_sql tool (approval protected)
│   ├── data_analysis.py
│   ├── visualization.py
│   └── insight_generator.py
├── config/
│   ├── settings.py
│   └── database.py
├── workflow/
│   └── graph.py               # LangGraph workflow + middleware
├── ui/
│   └── presentation.py        # SQL explanation, KPIs, chart/table formatting
├── tests/
│   ├── smoke_test.py          # Workflow/validator self-check
│   └── presentation_test.py   # Structured-output self-check
├── .env.example
├── .gitignore
├── main.py
├── streamlit_app.py
└── requirements.txt
```

## 9. Important safety and learning notes

- The SQL Validator Agent validates the generated SQL before it reaches the execution
  agent. The `execute_sql` tool validates it again immediately before database access.
- The middleware approval is an additional human checkpoint; it does not replace SQL
  validation or MySQL permissions.
- Use a MySQL account with `SELECT` privileges only. Keep `ALLOWED_TABLES` limited
  to the tables required for the lesson.
- `InMemorySaver` retains workflow state only while the application process is running.
  Restarting the app starts a new session.
- The SQL tool call displayed in the approval panel is the actual tool call that the
  middleware is asking permission to execute.
- This is a learning project, not a production security boundary. Review generated
  SQL and enforce least-privilege database permissions.
- If package installation or execution produces an error, copy the complete traceback
  and check the installed versions before changing the workflow code.

## 10. Troubleshooting
See **FIXES.md** — setup checklist, common errors (`.env` naming, MySQL
connection, Groq key, allowlisted tables) and Windows run steps.
Quick self-checks without API key/MySQL:
`python tests/smoke_test.py` and `python tests/presentation_test.py`

## Deploy on Streamlit Community Cloud

### Demo deployment (sample data, recommended first)

The app has a built-in **demo mode**: it seeds 500 sample sales orders
(2024-2025) into a temporary SQLite database automatically, so the public
demo works without any database server.

1. Push this repository to GitHub (public repo:
   `Sathyakala-devarajan/SQL-Agent`). Never commit `.env` or
   `.streamlit/secrets.toml` - both are listed in `.gitignore`.
2. Go to https://share.streamlit.io and sign in with GitHub.
3. Click **Create app** -> **Deploy a public app from GitHub**.
4. Select repository `Sathyakala-devarajan/SQL-Agent`, branch `main`,
   and main file path `streamlit_app.py`.
5. Open **Advanced settings -> Secrets** and paste only:

   ```toml
   GROQ_API_KEY = "your_real_groq_api_key"
   DEMO_MODE = "true"
   ```

6. Click **Deploy**. The app shows a "Demo mode - sample sales data"
   banner; try "Show total sales by month for 2024 and 2025."

### Real MySQL deployment (later)

Set `DEMO_MODE = "false"` in Secrets and add `DB_HOST`, `DB_PORT`,
`DB_USER`, `DB_PASSWORD`, `DB_NAME` and `ALLOWED_TABLES`
(see `.streamlit/secrets.toml.example`).

Streamlit Community Cloud **cannot connect to MySQL on your laptop**
(`localhost` / `127.0.0.1` will not work in deployment). For the live
app you need a **cloud MySQL database** with:

- a read-only user (`SELECT` only) for the agent,
- remote connections allowed from Streamlit Cloud, and
- the exact tables named in `ALLOWED_TABLES`.

Keep the Groq API key and database password only in Streamlit Secrets
(or your local `.env`) - never in GitHub code or the README.
