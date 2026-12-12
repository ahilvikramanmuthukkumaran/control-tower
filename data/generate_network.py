"""Generate a small synthetic supply network as CSV files.

Writes ports, suppliers, alternates, customers and orders into the same
folder as this script. Uses a fixed seed, so the output is identical on
every run.

Run from the project root:  python data/generate_network.py
"""
import csv
import random
from datetime import date, timedelta
from itertools import product
from pathlib import Path

random.seed(42)
OUT = Path(__file__).resolve().parent
BASE_DATE = date(2026, 12, 15)  # fixed "today" so the data never changes

# --- Raw material -----------------------------------------------------------
# (port_id, name, region, latitude, longitude, weight)
# weight makes some ports busier than others (rule 5: uneven data).
PORTS = [
    ("P01", "Chennai", "South", 13.08, 80.29, 5),
    ("P02", "Mumbai", "West", 18.95, 72.84, 6),
    ("P03", "Visakhapatnam", "East", 17.69, 83.22, 3),
    ("P04", "Kolkata", "East", 22.57, 88.36, 3),
    ("P05", "Kochi", "South", 9.97, 76.27, 2),
    ("P06", "Mundra", "West", 22.84, 69.72, 5),
    ("P07", "Tuticorin", "South", 8.76, 78.13, 2),
    ("P08", "Haldia", "East", 22.03, 88.06, 1),
    ("P09", "Kandla", "West", 23.03, 70.22, 2),
    ("P10", "Paradip", "East", 20.32, 86.61, 1),
]
CATEGORIES = ["Electronics", "Textiles", "Auto Parts", "Food", "Chemicals"]
ADJECTIVES = ["Apex", "Bright", "Coastal", "Delta", "Eastern", "Global", "Prime", "Royal"]
NOUNS = ["Trade", "Works", "Source", "Link", "Crest", "Axis", "Nova", "Peak"]
CITIES = ["Delhi", "Bengaluru", "Hyderabad", "Pune", "Ahmedabad", "Jaipur", "Lucknow", "Nagpur"]

N_SUPPLIERS_PER_CATEGORY = 8   # 5 categories x 8 = 40 suppliers
PORTS_PER_CATEGORY = 4         # each category uses 4 different ports
N_CUSTOMERS = 25
N_ORDERS = 300


def write_csv(name, header, rows):
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def weighted_sample(items, weights, k):
    """Pick k different items, favouring higher weights."""
    items, weights = list(items), list(weights)
    chosen = []
    for _ in range(k):
        pick = random.choices(range(len(items)), weights=weights, k=1)[0]
        chosen.append(items.pop(pick))
        weights.pop(pick)
    return chosen


# --- Ports ------------------------------------------------------------------
port_ids = [p[0] for p in PORTS]
port_weight = {p[0]: p[5] for p in PORTS}
write_csv(
    "ports.csv",
    ["port_id", "name", "region", "latitude", "longitude"],
    [p[:5] for p in PORTS],
)

# --- Suppliers (rule 2: each category spread over several ports) -----------
name_pool = random.sample(list(product(ADJECTIVES, NOUNS)), len(CATEGORIES) * N_SUPPLIERS_PER_CATEGORY)
suppliers = []  # (supplier_id, name, category, main_port_id, lead_time_days, unit_cost)
n = 0
for category in CATEGORIES:
    ports_used = weighted_sample(port_ids, [port_weight[p] for p in port_ids], PORTS_PER_CATEGORY)
    # first 4 suppliers: one per port, so every chosen port is covered
    assigned = list(ports_used)
    # the rest: random among the chosen ports, favouring busy ports
    assigned += random.choices(
        ports_used,
        weights=[port_weight[p] for p in ports_used],
        k=N_SUPPLIERS_PER_CATEGORY - PORTS_PER_CATEGORY,
    )
    for port in assigned:
        n += 1
        adj, noun = name_pool[n - 1]
        suppliers.append((
            f"S{n:02d}",
            f"{adj} {noun} Industries",
            category,
            port,
            random.randint(5, 30),
            round(random.uniform(50, 500), 2),
        ))
write_csv(
    "suppliers.csv",
    ["supplier_id", "name", "category", "main_port_id", "lead_time_days", "unit_cost"],
    suppliers,
)

# --- Alternates (rule 3: same category, different port) ---------------------
alternates = []
for sid, _, category, port, _, _ in suppliers:
    candidates = [s[0] for s in suppliers if s[2] == category and s[3] != port]
    for alt in random.sample(candidates, min(len(candidates), random.randint(1, 2))):
        alternates.append((sid, alt))
write_csv("alternates.csv", ["supplier_id", "alternate_supplier_id"], alternates)

# --- Customers --------------------------------------------------------------
customers = [(f"C{i:02d}", f"Retail Co {i:02d}", random.choice(CITIES)) for i in range(1, N_CUSTOMERS + 1)]
write_csv("customers.csv", ["customer_id", "name", "city"], customers)

# --- Orders (rules 4 and 5: mostly open, spread unevenly) -------------------
supplier_weight = [random.lognormvariate(0, 1) for _ in suppliers]  # a few suppliers get most orders
orders = []
for i in range(1, N_ORDERS + 1):
    sid, _, category, _, _, unit_cost = random.choices(suppliers, weights=supplier_weight, k=1)[0]
    quantity = random.randint(10, 500)
    revenue = round(quantity * unit_cost * random.uniform(1.2, 1.8), 2)
    due = BASE_DATE + timedelta(days=random.randint(-20, 60))
    status = "delivered" if random.random() < 0.15 else "open"
    orders.append((
        f"O{i:03d}", random.choice(customers)[0], sid, category,
        quantity, revenue, due.isoformat(), status,
    ))
write_csv(
    "orders.csv",
    ["order_id", "customer_id", "supplier_id", "category", "quantity", "revenue", "due_date", "status"],
    orders,
)

# --- Sanity check -----------------------------------------------------------
if __name__ == "__main__":
    port_of = {s[0]: s[3] for s in suppliers}
    cat_of = {s[0]: s[2] for s in suppliers}
    open_orders = [o for o in orders if o[7] == "open"]

    # rule checks: these fail loudly if the data is wrong
    for category in CATEGORIES:
        assert len({s[3] for s in suppliers if s[2] == category}) >= 3, f"{category}: too few ports"
    for sid, alt in alternates:
        assert cat_of[sid] == cat_of[alt], "alternate has a different category"
        assert port_of[sid] != port_of[alt], "alternate uses the same port"
    assert {s[0] for s in suppliers} == {a[0] for a in alternates}, "a supplier has no alternate"

    print(f"ports: {len(PORTS)}  suppliers: {len(suppliers)}  alternates: {len(alternates)}")
    print(f"customers: {len(customers)}  orders: {len(orders)}  open orders: {len(open_orders)}")
    print()
    print(f"{'port':<15}{'suppliers':>10}{'open orders':>13}{'open revenue':>15}")
    names = {p[0]: p[1] for p in PORTS}
    for pid in port_ids:
        sup_here = sum(1 for s in suppliers if s[3] == pid)
        mine = [o for o in open_orders if port_of[o[2]] == pid]
        print(f"{names[pid]:<15}{sup_here:>10}{len(mine):>13}{sum(o[5] for o in mine):>15,.0f}")
    print("\nAll rule checks passed. CSV files written to:", OUT)