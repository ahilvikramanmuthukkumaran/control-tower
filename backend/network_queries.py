"""Exact (non-LLM) queries over the supply network in network.db.

Everything the planner needs to know about the network, and every number
that appears in a plan (cost, delay, revenue protected), comes from here.
"""
import re
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(__file__).resolve().parent / "network.db"


def _conn():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def find_port(port_name):
    """Find a port by name. Forgiving: ignores case and the word 'port'."""
    cleaned = re.sub(r"\bport\b", "", str(port_name).lower()).strip()
    with closing(_conn()) as conn:
        row = conn.execute(
            "SELECT * FROM ports WHERE lower(name) = ?", (cleaned,)
        ).fetchone()
    return dict(row) if row else None


def get_supplier(supplier_id):
    with closing(_conn()) as conn:
        row = conn.execute(
            "SELECT * FROM suppliers WHERE supplier_id = ?", (str(supplier_id),)
        ).fetchone()
    return dict(row) if row else None


def supplier_exposure(supplier_id):
    """Open orders, quantity and revenue that depend on this supplier."""
    with closing(_conn()) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS open_orders,
                   COALESCE(SUM(quantity), 0) AS open_quantity,
                   COALESCE(SUM(revenue), 0) AS revenue_at_risk
            FROM orders
            WHERE supplier_id = ? AND status = 'open'
            """,
            (str(supplier_id),),
        ).fetchone()
    return {
        "open_orders": row["open_orders"],
        "open_quantity": row["open_quantity"],
        "revenue_at_risk": round(row["revenue_at_risk"], 2),
    }


def affected_suppliers(port_name):
    """Suppliers that ship via this port and have open orders, biggest risk first."""
    port = find_port(port_name)
    if port is None:
        return {"error": f"unknown port: {port_name}"}
    with closing(_conn()) as conn:
        rows = conn.execute(
            """
            SELECT s.supplier_id, s.name, s.category,
                   COUNT(o.order_id) AS open_orders,
                   SUM(o.quantity) AS open_quantity,
                   SUM(o.revenue) AS revenue_at_risk
            FROM suppliers s
            JOIN orders o ON o.supplier_id = s.supplier_id AND o.status = 'open'
            WHERE s.main_port_id = ?
            GROUP BY s.supplier_id
            ORDER BY revenue_at_risk DESC
            """,
            (port["port_id"],),
        ).fetchall()
    return [
        {
            "supplier_id": r["supplier_id"],
            "name": r["name"],
            "category": r["category"],
            "open_orders": r["open_orders"],
            "open_quantity": r["open_quantity"],
            "revenue_at_risk": round(r["revenue_at_risk"], 2),
        }
        for r in rows
    ]


def switch_option(supplier_id, alternate_id):
    """Cost and delay of moving a supplier's open orders to one alternate.

    Returns None unless the pair is a real entry in the alternates table.
    extra_cost > 0 means the switch costs more; < 0 means it saves money.
    delay_change_days > 0 means slower; < 0 means faster.
    """
    sup = get_supplier(supplier_id)
    if sup is None:
        return None
    with closing(_conn()) as conn:
        alt = conn.execute(
            """
            SELECT alt.supplier_id, alt.name, alt.lead_time_days, alt.unit_cost,
                   p.port_id, p.name AS port_name
            FROM alternates a
            JOIN suppliers alt ON a.alternate_supplier_id = alt.supplier_id
            JOIN ports p ON alt.main_port_id = p.port_id
            WHERE a.supplier_id = ? AND a.alternate_supplier_id = ?
            """,
            (str(supplier_id), str(alternate_id)),
        ).fetchone()
    if alt is None:
        return None
    exposure = supplier_exposure(supplier_id)
    return {
        "supplier_id": sup["supplier_id"],
        "supplier_name": sup["name"],
        "alternate_supplier_id": alt["supplier_id"],
        "alternate_name": alt["name"],
        "alternate_port": alt["port_name"],
        "alternate_port_id": alt["port_id"],
        "open_orders": exposure["open_orders"],
        "revenue_protected": exposure["revenue_at_risk"],
        "extra_cost": round(exposure["open_quantity"] * (alt["unit_cost"] - sup["unit_cost"]), 2),
        "delay_change_days": alt["lead_time_days"] - sup["lead_time_days"],
    }


def get_alternate_options(supplier_id):
    """All alternates for a supplier, each with its computed cost and delay."""
    if get_supplier(supplier_id) is None:
        return {"error": f"unknown supplier: {supplier_id}"}
    with closing(_conn()) as conn:
        alt_ids = [
            r["alternate_supplier_id"]
            for r in conn.execute(
                "SELECT alternate_supplier_id FROM alternates WHERE supplier_id = ?",
                (str(supplier_id),),
            )
        ]
    return [switch_option(supplier_id, a) for a in alt_ids]