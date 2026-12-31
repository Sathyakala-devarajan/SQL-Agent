from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from config.settings import (ALLOWED_TABLES, DB_HOST, DB_PORT, DB_USER,
                             DB_PASSWORD, DB_NAME, DEMO_MODE)

def get_engine():
    if DEMO_MODE:
        from config.demo_data import ensure_demo_database
        db_path = ensure_demo_database()
        return create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )
    url = URL.create(
        drivername="mysql+pymysql",
        username=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
    )
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 10},
    )

def test_connection():
    engine = get_engine()
    try:
        with engine.connect() as connection:
            if DEMO_MODE:
                count = connection.execute(
                    text("SELECT COUNT(*) FROM order_details_v1")).scalar()
                print(f"Demo mode: sample sales data ready ({count} orders).")
            else:
                db_name = connection.execute(text("SELECT DATABASE()")).scalar()
                print(f"Connected successfully to MySQL database: {db_name}")
    finally:
        engine.dispose()

def get_database_schema():
    """Read table and column metadata for only the configured allowlisted tables."""
    engine = get_engine()
    try:
        with engine.connect() as conn:
            if DEMO_MODE:
                # SQLite has no INFORMATION_SCHEMA; PRAGMA gives columns.
                # Table names come only from the fixed demo allowlist.
                from config.demo_data import DEMO_TABLES
                rows = []
                for table in DEMO_TABLES:
                    if table not in ALLOWED_TABLES:
                        continue
                    for _cid, column, data_type, *_rest in conn.execute(
                            text(f"PRAGMA table_info({table})")).fetchall():
                        rows.append((table, column, (data_type or "text").lower()))
            else:
                rows = conn.execute(text(
                    """
                    SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE
                    FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = :db_name
                    ORDER BY TABLE_NAME, ORDINAL_POSITION
                    """
                ), {"db_name": DB_NAME}).fetchall()

        schema = {}
        for table, column, data_type in rows:
            if table.lower() in ALLOWED_TABLES:
                schema.setdefault(table, []).append(f"{column} ({data_type})")
        return schema
    finally:
        engine.dispose()
