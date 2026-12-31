# Fixes applied (2026-12-31)

## Most likely cause of your error
The app crashed immediately at startup if `.env` was missing, misnamed
(e.g. `.env.txt`), or still contained placeholder values:

```
ValueError: Missing GROQ_API_KEY. Add it to your .env file.
```

`config/settings.py` raised this at import time, before Streamlit could show
anything helpful. That is now fixed (see #1). Other common causes are covered
in Troubleshooting below.

## What was fixed
1. **Friendly setup check instead of a crash** — settings no longer raise at
   import. `validate_config()` lists exactly which `.env` values are missing
   or still placeholders; Streamlit shows them on screen, `main.py` prints
   them. Bad `DB_PORT`/`MAX_ROWS` values no longer crash either.
2. **SQL validator rejected valid queries** — CTE queries
   (`WITH t AS (...) SELECT ... FROM t`) failed with "Table(s) not in
   ALLOWED_TABLES: t", and UNION queries were rejected. Both now work.
   Also blocked dangerous functions (`LOAD_FILE`, `SLEEP`, `BENCHMARK`, ...)
   and `FOR UPDATE` locking, and fixed the node-walk check so write/DDL
   detection works across sqlglot versions.
3. **Follow-up questions could fail** — the SQL generator replayed the whole
   message history (including tool messages) into the Groq chat call. It now
   sends only the system prompt + your question.
4. **New question while approval was pending** — each question now starts a
   fresh workflow thread, so an unfinished approval can't break the next run.
5. **Example-question dropdown did nothing** — selecting an example now fills
   the question box (Streamlit ignores `value=` after first render).
6. **Literal `\n` printed in terminal** — fixed to real newlines.
7. **Requirements pinned to tested major versions** — LangChain/LangGraph 1.x
   (required for HumanInTheLoopMiddleware; 0.3.x will NOT work), Streamlit
   1.x, sqlglot <31, pandas <4, etc., so a future major release can't break
   the project on install.
8. **Model name is configurable** — set `GROQ_MODEL` in `.env` if Groq retires
   `llama-3.3-70b-versatile`.
9. Added `tests/smoke_test.py` (no API key/MySQL needed) and clearer
   `.env.example`.
10. **Structured output (v2)** — the generated SQL is no longer shown as one
    long raw line. Approval now shows the question, pretty-printed
    syntax-highlighted SQL with a copy button, and a plain-English
    explanation (data source, output columns, calculation, filter, grouping,
    sorting and row limit) before Approve/Reject. After execution the result
    is presented in order: KPI cards (rows, total, average, peak
    month/category), a bar/line chart with readable labels such as
    `Jan 2024`, a formatted data table (Indian number grouping and ₹ for
    money columns), CSV download, bullet-point data observations and AI
    insights, a collapsible numeric summary, and the SQL/explanation in a
    collapsible card. Raw JSON analysis is no longer shown. Presentation
    logic lives in `ui/presentation.py`; the workflow and security checks
    are unchanged. To change a query, reject it and ask again with the
    correction — edited SQL is never executed without validation/approval.

Architecture is unchanged: SQL Generator -> SQL Validator ->
HumanInTheLoopMiddleware approval -> execute_sql -> Pandas -> chart -> insights.

## Verified by testing
- `python -m compileall .` — all files compile.
- `python tests/smoke_test.py` — validator (SELECT/CTE/UNION allowed;
  DELETE/unknown table/LOAD_FILE blocked) and the full graph with a fake LLM:
  approval interrupt appears, Approve executes and returns rows + insights,
  Reject does not execute. ALL SMOKE TESTS PASSED.
- Streamlit app loads with dummy `.env`; with no `.env` it now shows the
  setup checklist instead of crashing.
- `python tests/presentation_test.py` — the monthly-sales SQL example is
  pretty-printed and explained; `2024-01` becomes `Jan 2024`; KPI cards,
  chronological chart data, ₹/Indian formatting, observations, insight
  bullets and numeric summary are verified.
- Tested with langchain 1.7.1, langgraph 1.3.6, streamlit 1.69, sqlglot 30.41,
  pandas 3.1.2 (Python 3.12). Not tested against your real MySQL/Groq account.

## How to run on Windows
1. Unzip, open the `ai_sql_agent_project` folder in VS Code.
2. Terminal > New Terminal, then:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
   If PowerShell blocks activation, run once:
   `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
3. Copy `.env.example`, rename the copy to exactly `.env` (not `.env.txt`),
   and fill in your real Groq API key, MySQL user/password, `DB_NAME`, and
   `ALLOWED_TABLES` (exact table names in that database).
4. Make sure MySQL Server is running and the user has SELECT permission.
5. Run:
   ```powershell
   streamlit run streamlit_app.py
   ```
   Open http://localhost:8501, click **Test MySQL connection** first.
6. Optional self-checks anytime:
   ```powershell
   python tests/smoke_test.py
   python tests/presentation_test.py
   ```

## Troubleshooting
- **"Setup is not complete"** — a value in `.env` is missing/placeholder, or
  the file is named `.env.txt`. In VS Code, check the exact filename.
- **"No allowlisted tables were found"** — `DB_NAME` is wrong, or
  `ALLOWED_TABLES` names don't match real tables (check spelling/case in
  MySQL Workbench: `SHOW TABLES;`).
- **Connection refused / Can't connect to MySQL** — MySQL service not started
  (Windows Services > MySQL > Start), or wrong host/port/password. If the
  user was created as `'ai_agent'@'localhost'`, also grant
  `'ai_agent'@'127.0.0.1'` (see README section 4).
- **Access denied for user** — wrong password, or no SELECT grant on that DB.
- **Groq 401 / invalid api key** — key copied with spaces/quotes, or still the
  placeholder. Paste the key alone, no quotes.
- **ModuleNotFoundError** — venv not activated, or pip installed into a
  different Python. Activate `.venv`, then `pip install -r requirements.txt`.
- **Port 8501 already in use** — `streamlit run streamlit_app.py --server.port 8502`

## Still needed from you
- Your real Groq API key in `.env` (never share it).
- Your MySQL database name, a SELECT-only user/password, and the exact
  table names for `ALLOWED_TABLES`.
- If it still errors, send the full terminal traceback + the exact step where
  it happens (install / connection test / generate / approve).

## v3 — SQL auto-repair for "Expected END after CASE" (2026-12-31)
Complex percentage questions made the LLM generate malformed SQL such as
`COUNT(DISTINCT CASE WHEN DATE(od.order_date) = CURDATE() - INTERVAL 2 DAY
THEN od.customer_id) * 100` (missing `ELSE ... END`), so validation failed
with `Expected END after CASE` and ANSI underline codes (`ESC[4m100ESC[0m`)
showed as garbage in the UI. Fixes:
- **Auto-repair loop** — when validation fails to *parse* the SQL, the broken
  query + validation error + schema + question are sent back to the generator
  for up to **2 repair attempts**, each re-validated. The repaired query still
  needs your HITL approval before execution; invalid SQL is never executed.
- **Security rejections are not repaired** — write/DDL, blocked functions and
  non-allowlisted tables go straight to "invalid" with no rewrite attempt.
- **Stricter generation/repair prompts** — balanced parentheses, complete
  `CASE WHEN ... THEN ... ELSE ... END` (including inside
  `COUNT(DISTINCT CASE ... END)`), wrapped percentage formula
  `(COUNT(...) * 100.0) / NULLIF(COUNT(...), 0)`, prefer
  `DATE_SUB(CURDATE(), INTERVAL 2 DAY)` over `CURDATE() - INTERVAL 2 DAY`,
  SQL only, no markdown.
- **ANSI codes stripped** from validation/UI error messages.
- CTE (`WITH ... SELECT`) extraction in the generator no longer drops the
  `WITH` clause.
- If repair still fails after 2 attempts, the app says so and asks you to
  rephrase the question more simply; nothing is executed.
- New test: `python tests/repair_test.py` (valid CASE percentage query,
  malformed repair mock through HITL approval, repair-exhausted, and
  security-no-repair cases). Smoke + presentation tests still pass.
