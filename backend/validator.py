"""Checks every LLM-proposed plan against the real data before anyone sees it.

A plan that fails any check is rejected. The rejection rate is the
"hallucination rate" metric for the research part of the project.
"""
from network_queries import get_supplier, supplier_exposure, switch_option

REQUIRED_KEYS = ("strategy", "supplier_id", "alternate_supplier_id", "explanation")
ALLOWED_STRATEGIES = {"switch_supplier"}


def validate_plan(plan, event_port_id):
    """Return (is_valid, list_of_reasons_it_failed)."""
    if not isinstance(plan, dict):
        return False, ["plan is not a JSON object"]

    missing = [k for k in REQUIRED_KEYS if not plan.get(k)]
    if missing:
        return False, [f"missing fields: {', '.join(missing)}"]

    reasons = []
    strategy = plan["strategy"]
    supplier_id = str(plan["supplier_id"])
    alternate_id = str(plan["alternate_supplier_id"])

    if strategy not in ALLOWED_STRATEGIES:
        reasons.append(f"unsupported strategy: {strategy}")

    supplier = get_supplier(supplier_id)
    alternate = get_supplier(alternate_id)

    if supplier is None:
        reasons.append(f"supplier {supplier_id} does not exist")
    else:
        if supplier["main_port_id"] != event_port_id:
            reasons.append(f"supplier {supplier_id} is not at the disrupted port")
        elif supplier_exposure(supplier_id)["open_orders"] == 0:
            reasons.append(f"supplier {supplier_id} has no open orders at risk")

    if alternate is None:
        reasons.append(f"alternate {alternate_id} does not exist")
    elif alternate["main_port_id"] == event_port_id:
        reasons.append(f"alternate {alternate_id} uses the disrupted port")

    if supplier is not None and alternate is not None:
        if switch_option(supplier_id, alternate_id) is None:
            reasons.append(f"{alternate_id} is not a listed alternate for {supplier_id}")

    return (not reasons), reasons