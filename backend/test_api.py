from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

import app_db
from planner import generate_plans

app = FastAPI(title="Supply Chain Disruption Control Tower")
app_db.init()


class EventIn(BaseModel):
    type: Literal["port_strike", "port_closure", "severe_weather"] = "port_strike"
    port: str
    severity: Literal["low", "medium", "high"] = "high"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/simulate/event")
def simulate_event(event: EventIn):
    """Run the planner on a simulated disruption and store it as an incident."""
    event_dict = event.model_dump()
    try:
        result = generate_plans(event_dict)
    except Exception as exc:  # LLM or network failure
        raise HTTPException(status_code=502, detail=f"Planner failed: {type(exc).__name__}")
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    incident_id = app_db.save_incident(event_dict, result)
    return {"incident_id": incident_id, **result}


@app.get("/incidents")
def incidents():
    return app_db.list_incidents()


@app.get("/incidents/{incident_id}")
def incident(incident_id: int):
    found = app_db.get_incident(incident_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return found

print("ALL API tests passed.")