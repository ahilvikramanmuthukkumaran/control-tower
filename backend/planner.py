"""Planner: an LLM that calls tools over the network and proposes plans.

Flow:  event -> LLM (calls tools) -> JSON plans -> validator -> ranked plans.
The LLM only chooses WHICH supplier to switch to and explains why. Costs,
delays and revenue numbers are added by code from the database, never by
the LLM, so they cannot be hallucinated.
"""
import json
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq

import network_queries as nq
from impact import impact_for_port
from validator import validate_plan

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
MAX_ROUNDS = 6

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_affected_suppliers",
            "description": (
                "List suppliers that ship through a port and have open orders, "
                "with the revenue at risk. Biggest risk first."
            ),
            "parameters": {
                "type": "object",
                "properties": {"port_name": {"type": "string", "description": "Port name, e.g. Chennai"}},
                "required": ["port_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_alternate_options",
            "description": (
                "List the alternate suppliers for one supplier, each with the "
                "extra cost and delay change of switching to it."
            ),
            "parameters": {
                "type": "object",
                "properties": {"supplier_id": {"type": "string", "description": "Supplier id, e.g. S01"}},
                "required": ["supplier_id"],
            },
        },
    },
]

SYSTEM_PROMPT = """You are a supply chain planner. A disruption has hit a port.
1. Call get_affected_suppliers for the disrupted port.
2. For the 3 suppliers with the most revenue at risk, call get_alternate_options.
3. Propose 2 or 3 plans that switch an affected supplier to one of its listed alternates.

Rules:
- Only use supplier ids returned by the tools. Never invent ids.
- Do not calculate costs or delays; the system adds them.
- Reply with JSON only, no other text, in exactly this format:
{"plans": [{"strategy": "switch_supplier", "supplier_id": "S01", "alternate_supplier_id": "S02", "explanation": "one or two sentences"}]}"""


def run_tool(name, args):
    """Run one tool the LLM asked for. Errors go back to the LLM, not the user."""
    try:
        if name == "get_affected_suppliers":
            return nq.affected_suppliers(args["port_name"])
        if name == "get_alternate_options":
            return nq.get_alternate_options(args["supplier_id"])
        return {"error": f"unknown tool: {name}"}
    except Exception as exc:  # a bad tool call must not crash the whole run
        return {"error": str(exc)}


def run_agent(client, model, event):
    """Let the LLM call tools until it answers. Returns its final text."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Disruption event: {json.dumps(event)}"},
    ]
    for _ in range(MAX_ROUNDS):
        resp = client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS, tool_choice="auto"
        )
        msg = resp.choices[0].message
        if not msg.tool_calls:
            return msg.content or ""
        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.function.name, "arguments": c.function.arguments},
                }
                for c in msg.tool_calls
            ],
        })
        for call in msg.tool_calls:
            try:
                args = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "name": call.function.name,
                "content": json.dumps(run_tool(call.function.name, args)),
            })
    return ""  # ran out of rounds without a final answer


def parse_plans(text):
    """Pull the list of plans out of the LLM's reply. Returns (plans, error)."""
    cleaned = re.sub(r"```(?:json)?", "", text or "").strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        return [], "no JSON found in the reply"
    try:
        data = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        return [], f"invalid JSON: {exc}"
    plans = data.get("plans") if isinstance(data, dict) else None
    if not isinstance(plans, list):
        return [], "JSON has no 'plans' list"
    return plans, None


def generate_plans(event, client=None, model=MODEL):
    """Event in, validated and ranked plans out."""
    port = nq.find_port(event.get("port", ""))
    if port is None:
        return {"error": f"unknown port: {event.get('port')}"}

    client = client or Groq(api_key=os.getenv("GROQ_API_KEY"))
    started = time.perf_counter()
    raw = run_agent(client, model, event)
    seconds = round(time.perf_counter() - started, 2)

    plans, parse_error = parse_plans(raw)
    accepted, rejected, seen = [], [], set()
    for plan in plans:
        ok, reasons = validate_plan(plan, port["port_id"])
        if ok:
            key = (str(plan["supplier_id"]), str(plan["alternate_supplier_id"]))
            if key in seen:
                ok, reasons = False, ["duplicate plan"]
            seen.add(key)
        if ok:
            option = nq.switch_option(plan["supplier_id"], plan["alternate_supplier_id"])
            accepted.append({**option, "strategy": plan["strategy"], "explanation": plan["explanation"]})
        else:
            rejected.append({"plan": plan, "reasons": reasons})

    # rank: protect the most revenue first, then the cheapest switch
    accepted.sort(key=lambda p: (-p["revenue_protected"], p["extra_cost"]))
    for i, p in enumerate(accepted, start=1):
        p["rank"] = i

    return {
        "event": event,
        "impact": impact_for_port(port["name"]),
        "plans": accepted,
        "rejected": rejected,
        "hallucination_rate": round(len(rejected) / len(plans), 2) if plans else None,
        "parse_error": parse_error,
        "seconds": seconds,
        "model": model,
    }


if __name__ == "__main__":
    result = generate_plans({"type": "port_strike", "port": "Chennai", "severity": "high"})
    if "error" in result:
        raise SystemExit(result["error"])
    imp = result["impact"]
    print(f"Event: {result['event']}")
    print(f"Impact: {imp['open_orders']} open orders, {imp['revenue_at_risk']:,.0f} at risk")
    print(f"Model: {result['model']}  Time: {result['seconds']}s\n")
    for p in result["plans"]:
        print(f"#{p['rank']} switch {p['supplier_id']} -> {p['alternate_supplier_id']} "
              f"({p['alternate_name']}, via {p['alternate_port']})")
        print(f"   protects {p['revenue_protected']:,.0f} | extra cost {p['extra_cost']:,.0f} "
              f"| delay change {p['delay_change_days']:+d} days")
        print(f"   {p['explanation']}")
    print(f"\nRejected plans: {len(result['rejected'])}  hallucination rate: {result['hallucination_rate']}")
    for r in result["rejected"]:
        print("  -", r["reasons"])
    if result["parse_error"]:
        print("Parse error:", result["parse_error"])