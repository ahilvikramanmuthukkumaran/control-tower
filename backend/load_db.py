import csv
import sqlite3
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DB = Path(__file__).resolve().parent / "network.db"

SCHEMA = """
DROP TABLE IF EXISTS alternates;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS suppliers;
DROP TABLE IF EXISTS ports;

CREATE TABLE ports (
    port_id TEXT PRIMARY KEY,
    name TEXT,
    region TEXT,
    latitude REAL,
    longitude REAL
);

CREATE TABLE suppliers (
    supplier_id TEXT PRIMARY KEY,
    name TEXT,
    category TEXT,
    main_port_id TEXT REFERENCES ports(port_id),
    lead_time_days INTEGER,
    unit_cost REAL
);

CREATE TABLE alternates (
    supplier_id TEXT REFERENCES suppliers(supplier_id),
    alternate_supplier_id TEXT REFERENCES suppliers(supplier_id)
);

CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT,
    city TEXT
);

CREATE TABLE orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT REFERENCES customers(customer_id),
    supplier_id TEXT REFERENCES suppliers(supplier_id),
    category TEXT,
    quantity INTEGER,
    revenue REAL,
    due_date TEXT,
    status TEXT
);
"""

# load parents before children
TABLES = ["ports", "suppliers", "alternates", "customers", "orders"]


def load_table(conn, table):
    with open(DATA / f"{table}.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    cols = list(rows[0].keys())
    marks = ",".join("?" for _ in cols)
    conn.executemany(
        f"INSERT INTO {table} ({','.join(cols)}) VALUES ({marks})",
        [tuple(r[c] for c in cols) for r in rows],
    )
    return len(rows)


if __name__ == "__main__":
    conn = sqlite3.connect(DB)
    conn.executescript(SCHEMA)
    for t in TABLES:
        print(f"{t}: {load_table(conn, t)} rows")
    conn.commit()
    conn.close()
    print("Database written to", DB)