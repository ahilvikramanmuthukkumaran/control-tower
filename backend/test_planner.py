"""Offline test: runs the whole planner with a FAKE LLM (no API key, no internet).

The fake LLM calls the tools, then answers with 4 plans: 1 good and 3 bad.
The validator must keep the good one and reject the 3 bad ones.

Run:  python test_planner.py
"""
import json
from types import SimpleNamespace

import network_queries as nq
from planner import generate_plans


def tool_call(call_id, name, args):
    return SimpleNamespace(
        id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(args))
    )


def reply(content=None, tool_calls=None):
    msg = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class FakeClient:
    """Returns pre-written replies one by one, like a scripted LLM."""

    def __init__(self, script):
        self.script = list(script)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        return self.script.pop(0)


def main():
    affected = nq.affected_suppliers("Chennai")
    sup = affected[0]["supplier_id"]
    alts = nq.get_alternate_options(sup)
    good_alt = alts[0]["alternate_supplier_id"]

    all_ids = [s["supplier_id"] for s in affected]
    listed = {a["alternate_supplier_id"] for a in alts}
    not_listed = next(
        s for s in ("S%02d" % i for i in range(1, 41))
        if s != sup and s not in listed
    )
    chennai_id = nq.find_port("Chennai")["port_id"]
    elsewhere = next(
        "S%02d" % i for i in range(1, 41)
        if nq.get_supplier("S%02d" % i)["main_port_id"] != chennai_id
    )

    plans = {"plans": [
        {"strategy": "switch_supplier", "supplier_id": sup, "alternate_supplier_id": good_alt,
         "explanation": "Switch to the alternate at another port."},
        {"strategy": "switch_supplier", "supplier_id": "S99", "alternate_supplier_id": good_alt,
         "explanation": "Invented supplier."},
        {"strategy": "switch_supplier", "supplier_id": sup, "alternate_supplier_id": not_listed,
         "explanation": "Real supplier but not a listed alternate."},
        {"strategy": "switch_supplier", "supplier_id": elsewhere, "alternate_supplier_id": good_alt,
         "explanation": "Supplier is not at the disrupted port."},
    ]}

    client = FakeClient([
        reply(tool_calls=[tool_call("c1", "get_affected_suppliers", {"port_name": "Chennai port"})]),
        reply(tool_calls=[tool_call("c2", "get_alternate_options", {"supplier_id": sup})]),
        reply(content="```json\n" + json.dumps(plans) + "\n```"),
    ])

    result = generate_plans(
        {"type": "port_strike", "port": "Chennai", "severity": "high"}, client=client
    )

    assert result["parse_error"] is None, result["parse_error"]
    assert len(result["plans"]) == 1, result["plans"]
    assert len(result["rejected"]) == 3, result["rejected"]
    assert result["hallucination_rate"] == 0.75
    best = result["plans"][0]
    assert best["rank"] == 1 and best["supplier_id"] == sup
    assert best["revenue_protected"] == affected[0]["revenue_at_risk"]

    print("Accepted plan:", best["supplier_id"], "->", best["alternate_supplier_id"],
          "| extra cost", best["extra_cost"], "| delay", best["delay_change_days"])
    for r in result["rejected"]:
        print("Rejected:", r["reasons"])
    print("\nAll tests passed.")


if __name__ == "__main__":
    main()