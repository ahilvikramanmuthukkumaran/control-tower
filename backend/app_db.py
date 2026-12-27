"""Storage for the application's own data: incidents and their proposed plans.

Kept in a separate file (app.db) from the network data (network.db), so
re-running load_db.py never wipes incidents or decisions.
"""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).resolve().parent / "app.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    event_type TEXT,
    port TEXT,
    severity TEXT,
    status TEXT NOT NULL DEFAULT 'pending_review',
    open_orders INTEGER,
    revenue_at_risk REAL,
    model TEXT,
    seconds REAL,
    hallucination_rate REAL,
    parse_error TEXT,
    rejected_json TEXT
);

CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    rank INTEGER,
    supplier_id TEXT,
    alternate_supplier_id TEXT,
    revenue_protected REAL,
    extra_cost REAL,
    delay_change_days INTEGER,
    explanation TEXT,
    status TEXT NOT NULL DEFAULT 'proposed'
);
"""


def _conn():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def init():
    with closing(_conn()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def save_incident(event, result):
    """Store an incident and its accepted plans. Returns the new incident id."""
    impact = result["impact"]
    with closing(_conn()) as conn:
        cur = conn.execute(
            """
            INSERT INTO incidents
                (created_at, event_type, port, severity, open_orders, revenue_at_risk,
                 model, seconds, hallucination_rate, parse_error, rejected_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                event.get("type"), event.get("port"), event.get("severity"),
                impact["open_orders"], impact["revenue_at_risk"],
                result["model"], result["seconds"], result["hallucination_rate"],
                result["parse_error"], json.dumps(result["rejected"]),
            ),
        )
        incident_id = cur.lastrowid
        conn.executemany(
            """
            INSERT INTO plans
                (incident_id, rank, supplier_id, alternate_supplier_id, revenue_protected,
                 extra_cost, delay_change_days, explanation)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (incident_id, p["rank"], p["supplier_id"], p["alternate_supplier_id"],
                 p["revenue_protected"], p["extra_cost"], p["delay_change_days"], p["explanation"])
                for p in result["plans"]
            ],
        )
        conn.commit()
    return incident_id


def list_incidents():
    with closing(_conn()) as conn:
        rows = conn.execute(
            """
            SELECT id, created_at, event_type, port, severity, status,
                   open_orders, revenue_at_risk
            FROM incidents ORDER BY id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_incident(incident_id):
    with closing(_conn()) as conn:
        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if inc is None:
            return None
        plans = conn.execute(
            "SELECT * FROM plans WHERE incident_id = ? ORDER BY rank", (incident_id,)
        ).fetchall()
    incident = dict(inc)
    incident["rejected"] = json.loads(incident.pop("rejected_json") or "[]")
    incident["plans"] = [dict(p) for p in plans]
    return incident