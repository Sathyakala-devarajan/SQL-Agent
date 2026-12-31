"""Environment settings.

Importing this module must never crash the app: if .env is missing or still
contains placeholder values, validate_config() reports exactly what to fix so
Streamlit/CLI can show a friendly setup message instead of a traceback.
"""
import os
from dotenv import load_dotenv

load_dotenv()

_PLACEHOLDERS = {"", "your_groq_api_key_here", "your_password_here",
                 "your_database", "your_databaselocal", "your model name", "your access table", "lost", "change_me", "changeme", "xxx", "todo"}

def _secret(name):
    """Read from Streamlit secrets when running under Streamlit.

    Returns "" outside Streamlit / when secrets are not configured.
    Never prints secret values.
    """
    try:
        import streamlit as st
        value = st.secrets.get(name, "")
        return str(value).strip() if value is not None else ""
    except Exception:
        return ""

def _get(name, default=""):
    # Environment (.env / host env vars) wins; Streamlit Secrets is fallback.
    value = os.getenv(name, "").strip()
    if value:
        return value
    secret = _secret(name)
    return secret if secret else default

def _int(name, default):
    try:
        return int(_get(name, str(default)))
    except ValueError:
        return default

GROQ_API_KEY = _get("GROQ_API_KEY")
GROQ_MODEL = _get("GROQ_MODEL", "openai/gpt-oss-120b")
DB_HOST = _get("DB_HOST", "127.0.0.1")
DB_PORT = _int("DB_PORT", 3306)
DB_USER = _get("DB_USER")
DB_PASSWORD = _get("DB_PASSWORD")
DB_NAME = _get("DB_NAME")
ALLOWED_TABLES = {i.strip().lower() for i in _get(
    "ALLOWED_TABLES",
    "order_details_v1,product_hierarchy_v1,store_cities_v1").split(",") if i.strip()}
MAX_ROWS = min(max(_int("MAX_ROWS", 1000), 1), 1000)

def validate_config():
    """Return human-readable setup problems (empty list = ready to run)."""
    problems = []
    for name, value in {"GROQ_API_KEY": GROQ_API_KEY, "DB_USER": DB_USER,
                        "DB_PASSWORD": DB_PASSWORD, "DB_NAME": DB_NAME}.items():
        if value.lower() in _PLACEHOLDERS:
            problems.append(f"{name} is missing or still a placeholder in .env or Streamlit Secrets")
    if not ALLOWED_TABLES:
        problems.append("ALLOWED_TABLES is empty in .env or Streamlit Secrets")
    if not (1 <= DB_PORT <= 65535):
        problems.append(f"DB_PORT is not a valid port: {DB_PORT}")
    return problems
