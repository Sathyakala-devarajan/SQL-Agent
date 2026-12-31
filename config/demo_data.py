"""Deterministic sample sales data for DEMO_MODE (Streamlit Cloud).

Creates a small SQLite database in the system temp directory so the public
demo works without a cloud MySQL server. The data is synthetic, seeded with
a fixed random seed, and rebuilt automatically if missing or incomplete.
No real customer data and no secrets are involved.
"""
import random
import sqlite3
import tempfile
from datetime import date
from pathlib import Path

DEMO_TABLES = ("order_details_v1", "product_hierarchy_v1", "store_cities_v1")
DEMO_ORDER_ROWS = 500

_PRODUCTS = [
    # product_id, product_name, category, subcategory, brand, base unit price (INR)
    (1, "Wireless Mouse", "Electronics", "Accessories", "TechPro", 899),
    (2, "Mechanical Keyboard", "Electronics", "Accessories", "TechPro", 3499),
    (3, "27-inch Monitor", "Electronics", "Displays", "ViewMax", 18999),
    (4, "Laptop Stand", "Electronics", "Accessories", "ErgoDesk", 1499),
    (5, "USB-C Hub", "Electronics", "Accessories", "TechPro", 2499),
    (6, "Noise-Cancel Headphones", "Electronics", "Audio", "SoundWave", 7999),
    (7, "Bluetooth Speaker", "Electronics", "Audio", "SoundWave", 3999),
    (8, "Smart Watch", "Electronics", "Wearables", "PulseFit", 12999),
    (9, "Office Chair", "Furniture", "Seating", "ErgoDesk", 11999),
    (10, "Standing Desk", "Furniture", "Desks", "ErgoDesk", 24999),
    (11, "Bookshelf", "Furniture", "Storage", "WoodCraft", 8999),
    (12, "Desk Lamp", "Furniture", "Lighting", "BrightLite", 1299),
    (13, "Cotton T-Shirt", "Clothing", "Casual", "UrbanThread", 799),
    (14, "Running Shoes", "Clothing", "Footwear", "StrideX", 4999),
    (15, "Denim Jacket", "Clothing", "Casual", "UrbanThread", 2999),
    (16, "Yoga Mat", "Fitness", "Equipment", "PulseFit", 999),
    (17, "Dumbbell Set", "Fitness", "Equipment", "IronCore", 5999),
    (18, "Resistance Bands", "Fitness", "Equipment", "PulseFit", 699),
    (19, "Air Fryer", "Home Appliances", "Kitchen", "HomeChef", 8999),
    (20, "Mixer Grinder", "Home Appliances", "Kitchen", "HomeChef", 5499),
    (21, "Electric Kettle", "Home Appliances", "Kitchen", "BrightLite", 1799),
    (22, "Notebook Pack", "Stationery", "Paper", "PaperTrail", 399),
    (23, "Gel Pen Set", "Stationery", "Writing", "PaperTrail", 299),
    (24, "Backpack", "Accessories", "Bags", "UrbanThread", 2199),
]

_STORES = [
    # store_id, store_name, city, state, region
    (1, "Chennai Central", "Chennai", "Tamil Nadu", "South"),
    (2, "Bengaluru MG Road", "Bengaluru", "Karnataka", "South"),
    (3, "Hyderabad Banjara Hills", "Hyderabad", "Telangana", "South"),
    (4, "Mumbai Andheri", "Mumbai", "Maharashtra", "West"),
    (5, "Pune Koregaon Park", "Pune", "Maharashtra", "West"),
    (6, "Delhi Connaught Place", "Delhi", "Delhi", "North"),
    (7, "Jaipur C-Scheme", "Jaipur", "Rajasthan", "North"),
    (8, "Kolkata Park Street", "Kolkata", "West Bengal", "East"),
    (9, "Ahmedabad CG Road", "Ahmedabad", "Gujarat", "West"),
    (10, "Kochi Marine Drive", "Kochi", "Kerala", "South"),
]

_SCHEMA = """
CREATE TABLE product_hierarchy_v1 (
    product_id INTEGER PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    brand TEXT NOT NULL,
    unit_price REAL NOT NULL
);
CREATE TABLE store_cities_v1 (
    store_id INTEGER PRIMARY KEY,
    store_name TEXT NOT NULL,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    region TEXT NOT NULL
);
CREATE TABLE order_details_v1 (
    order_id INTEGER PRIMARY KEY,
    order_date TEXT NOT NULL,
    customer_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL REFERENCES product_hierarchy_v1(product_id),
    store_id INTEGER NOT NULL REFERENCES store_cities_v1(store_id),
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    discount REAL NOT NULL,
    total_amount REAL NOT NULL,
    region TEXT NOT NULL,
    category TEXT NOT NULL
);
"""


def demo_db_path() -> Path:
    return Path(tempfile.gettempdir()) / "agentic_sql_agent_demo.db"


def _order_rows():
    """~500 deterministic orders across Jan 2024 - Dec 2025.

    Monthly volume grows over time with a festive-season (Oct-Dec) lift so
    monthly trend questions show a realistic pattern.
    """
    rng = random.Random(42)
    rows = []
    order_id = 1001
    months = [(year, month) for year in (2024, 2025) for month in range(1, 13)]
    # Weights: steady growth + Oct/Nov/Dec peak; normalised to 500 rows.
    weights = []
    for index, (_year, month) in enumerate(months):
        weight = 1.0 + index * 0.03
        if month in (10, 11, 12):
            weight *= 1.45
        weights.append(weight)
    counts = [round(DEMO_ORDER_ROWS * w / sum(weights)) for w in weights]
    counts[-1] += DEMO_ORDER_ROWS - sum(counts)

    for (year, month), count in zip(months, counts):
        for _ in range(count):
            product = rng.choice(_PRODUCTS)
            store = rng.choice(_STORES)
            day = rng.randint(1, 28)
            quantity = rng.choices([1, 2, 3, 4, 5], weights=[55, 25, 12, 5, 3])[0]
            # Small deterministic price variation around the catalogue price.
            unit_price = round(product[5] * rng.uniform(0.95, 1.05), 2)
            discount = rng.choices(
                [0.0, 0.05, 0.10, 0.15, 0.20], weights=[40, 25, 20, 10, 5]
            )[0]
            total = round(quantity * unit_price * (1 - discount), 2)
            rows.append((
                order_id,
                date(year, month, day).isoformat(),
                rng.randint(1, 120),          # customer_id
                product[0],                    # product_id
                store[0],                      # store_id
                quantity,
                unit_price,
                discount,
                total,
                store[4],                      # region
                product[2],                    # category
            ))
            order_id += 1
    rows.sort(key=lambda r: (r[1], r[0]))
    return rows


def _is_seeded(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
            counts = {
                table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in DEMO_TABLES
            }
        return (
            counts["order_details_v1"] == DEMO_ORDER_ROWS
            and counts["product_hierarchy_v1"] == len(_PRODUCTS)
            and counts["store_cities_v1"] == len(_STORES)
        )
    except sqlite3.Error:
        return False


def ensure_demo_database(path=None) -> Path:
    """Create/seed the demo SQLite DB if needed and return its path."""
    db_path = Path(path) if path else demo_db_path()
    if _is_seeded(db_path):
        return db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_suffix(".tmp.db")
    if tmp_path.exists():
        tmp_path.unlink()
    with sqlite3.connect(tmp_path) as conn:
        conn.executescript(_SCHEMA)
        conn.executemany(
            "INSERT INTO product_hierarchy_v1 VALUES (?, ?, ?, ?, ?, ?)",
            _PRODUCTS,
        )
        conn.executemany(
            "INSERT INTO store_cities_v1 VALUES (?, ?, ?, ?, ?)",
            _STORES,
        )
        conn.executemany(
            "INSERT INTO order_details_v1 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            _order_rows(),
        )
        conn.commit()
    tmp_path.replace(db_path)
    return db_path


if __name__ == "__main__":
    seeded = ensure_demo_database()
    with sqlite3.connect(seeded) as connection:
        for table in DEMO_TABLES:
            print(table, connection.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    print("Demo database:", seeded)
