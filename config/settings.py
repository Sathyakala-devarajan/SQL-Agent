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

def _clean(value):
    # Strip whitespace and stray surrounding quotes from pasted secrets.
    value = str(value).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1].strip()
    return value

def _get(name, default=""):
    # Environment (.env / host env vars) wins; Streamlit Secrets is fallback.
    value = _clean(os.getenv(name, ""))
    if value:
        return value
    secret = _secret(name)
    return _clean(secret) if secret else default

def _int(name, default):
    try:
        return int(_get(name, str(default)))
    except ValueError:
        return default

def _bool(name, default=False):
    value = _get(name, "").strip().lower()
    if value in {"true", "1", "yes", "y", "on"}:
        return True
    if value in {"false", "0", "no", "n", "off"}:
        return False
    return default

# DEMO_MODE=true runs against seeded sample sales data (SQLite) instead of
# MySQL - used for the Streamlit Community Cloud demo deployment.
DEMO_MODE = _bool("DEMO_MODE", False)
DEMO_TABLES = ("order_details_v1", "product_hierarchy_v1", "store_cities_v1")

GROQ_API_KEY = _get("GROQ_API_KEY")
GROQ_MODEL = _get("GROQ_MODEL", "openai/gpt-oss-120b")
DB_HOST = _get("DB_HOST", "127.0.0.1")
DB_PORT = _int("DB_PORT", 3306)
DB_USER = _get("DB_USER")
DB_PASSWORD = _get("DB_PASSWORD")
DB_NAME = _get("DB_NAME")
_allowed_raw = _get("ALLOWED_TABLES", "")
# In demo mode the sample tables are the default; ignore the generic
# placeholder example from older templates so the demo works out of the box.
if DEMO_MODE and _allowed_raw.strip().lower() in ("", "orders,customers,products"):
    _allowed_raw = ",".join(DEMO_TABLES)
ALLOWED_TABLES = {i.strip().lower() for i in _allowed_raw.split(",") if i.strip()} \
    or set(DEMO_TABLES)
MAX_ROWS = min(max(_int("MAX_ROWS", 1000), 1), 1000)

def validate_config():
    """Return human-readable setup problems (empty list = ready to run)."""
    problems = []
    # Demo mode uses seeded sample data: only the Groq key is required.
    required = {"GROQ_API_KEY": GROQ_API_KEY}
    if not DEMO_MODE:
        required.update({"DB_USER": DB_USER, "DB_PASSWORD": DB_PASSWORD,
                         "DB_NAME": DB_NAME})
    for name, value in required.items():
        if value.lower() in _PLACEHOLDERS:
            problems.append(f"{name} is missing or still a placeholder in .env or Streamlit Secrets")
    if not ALLOWED_TABLES:
        problems.append("ALLOWED_TABLES is empty in .env or Streamlit Secrets")
    if not DEMO_MODE and not (1 <= DB_PORT <= 65535):
        problems.append(f"DB_PORT is not a valid port: {DB_PORT}")
    return problems


def groq_key_diagnostic():
    """Safe format check for the Groq key; never returns the key itself."""
    key = GROQ_API_KEY or ""
    import hashlib
    return {
        "present": bool(key),
        "length": len(key),
        "starts_with_gsk": key.startswith("gsk_"),
        "has_spaces": any(ch.isspace() for ch in key),
        "ascii_only": key.isascii(),
        "last4": key[-4:] if len(key) >= 4 else "",
        "fingerprint": hashlib.sha256(key.encode()).hexdigest()[:10] if key else "",
    }
