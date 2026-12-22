import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent / "network.db"


def impact_for_port(port_name):
    """Open orders (and revenue at risk) whose supplier ships via this port."""
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT o.order_id, c.name AS customer, s.name AS supplier,
               o.revenue, o.due_date
        FROM orders o
        JOIN suppliers s ON o.supplier_id = s.supplier_id
        JOIN ports p     ON s.main_port_id = p.port_id
        JOIN customers c ON o.customer_id = c.customer_id
        WHERE o.status = 'open' AND lower(p.name) = lower(?)
        ORDER BY o.revenue DESC
        """,
        (port_name.strip(),),
    ).fetchall()
    conn.close()
    return {
        "port": port_name,
        "open_orders": len(rows),
        "revenue_at_risk": round(sum(r["revenue"] for r in rows), 2),
        "suppliers_affected": len({r["supplier"] for r in rows}),
        "customers_affected": len({r["customer"] for r in rows}),
        "top_orders": [dict(r) for r in rows[:3]],
    }


if __name__ == "__main__":
    for name in ["Chennai", "Kochi", "Paradip"]:
        r = impact_for_port(name)
        print(name, "->", r["open_orders"], "open orders,",
              f"{r['revenue_at_risk']:,.0f} at risk,",
              r["suppliers_affected"], "suppliers,",
              r["customers_affected"], "customers")