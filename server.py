import copy
import os
import uuid
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="Wander Itinerary API")

raw_origins = os.getenv("ALLOWED_ORIGINS", "https://adri-mon.github.io")
allowed_origins = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
DECIDER_URL = "https://openrouter.ai/api/v1/decisions"
DECIDER_MODEL = "perplexity/pplx-decider-v1.3:free"

CATEGORY_QUERY = {
    "food": "restaurant",
    "stay": "hotel",
    "sight": "tourist attraction",
    "transit": "train station",
}


class ModifyTripRequest(BaseModel):
    instruction: str
    currentTrip: Dict[str, Any]
    activeDay: int = 1


async def ask_decider(state: List[Any], questions: Dict[str, Any]) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            DECIDER_URL,
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": allowed_origins[0] if allowed_origins else "https://adri-mon.github.io",
                "X-OpenRouter-Title": "Wander Itinerary Planner",
            },
            json={
                "model": DECIDER_MODEL,
                "state": state,
                "questions": questions,
            },
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"OpenRouter decisions error ({resp.status_code}): {resp.text[:200]}",
        )
    return resp.json()["answers"]


async def find_nearby_place(
    destination: str,
    category: str,
    anchor_lat: Optional[float],
    anchor_lng: Optional[float],
) -> Optional[Dict[str, Any]]:
    """Uses OpenStreetMap Nominatim (free, no key) to find a real place."""
    keyword = CATEGORY_QUERY.get(category, "attraction")
    query = f"{keyword} in {destination}"
    params: Dict[str, Any] = {
        "q": query,
        "format": "json",
        "limit": 5,
    }
    if anchor_lat is not None and anchor_lng is not None:
        # Small bounding bias (~10 km) around the anchor stop
        delta = 0.09
        params["viewbox"] = (
            f"{anchor_lng - delta},{anchor_lat + delta},{anchor_lng + delta},{anchor_lat - delta}"
        )

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://nominatim.openstreetmap.org/search",
            params=params,
            headers={"User-Agent": "WanderItineraryPlanner/1.0"},
        )
    if resp.status_code != 200:
        return None
    results = resp.json()
    if not results:
        return None
    top = results[0]
    name = top.get("display_name", "").split(",")[0].strip() or f"New {category}"
    return {
        "id": str(uuid.uuid4())[:8],
        "name": name,
        "category": category,
        "lat": float(top["lat"]),
        "lng": float(top["lon"]),
        "startTime": "14:00",
        "durationMins": 60,
        "estimatedCost": 300 if category == "food" else 0,
        "notes": f"Added nearby in {destination}.",
    }


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/api/modify-trip")
async def modify_trip(payload: ModifyTripRequest) -> Dict[str, Any]:
    if not OPENROUTER_API_KEY:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured.")

    trip = copy.deepcopy(payload.currentTrip)
    days = trip.get("days", [])
    day_obj = next((d for d in days if d.get("day") == payload.activeDay), None)
    if not day_obj:
        raise HTTPException(status_code=400, detail=f"Day {payload.activeDay} not found.")

    stops = day_obj.get("stops", [])
    stop_criteria = {
        s["id"]: f"{s['name']} ({s.get('category', 'sight')})"
        for s in stops
        if "id" in s and "name" in s
    }
    stop_criteria["none"] = "None of the existing stops match"

    answers = await ask_decider(
        state=[
            f"Destination: {trip.get('destination', '')}",
            f"Active day: Day {payload.activeDay}",
            f"Current stops: {[s['name'] for s in stops]}",
            f"User edit request: {payload.instruction}",
        ],
        questions={
            "action": {
                "type": "choice",
                "instructions": "What edit action is the user asking for?",
                "criteria": {
                    "remove_stop": "Delete or skip an existing stop",
                    "move_earlier": "Move a stop earlier in the day",
                    "move_later": "Move a stop later in the day",
                    "add_category": "Add a new stop (food, stay, sight, or transit)",
                    "unclear": "Request is unrelated or too vague to edit",
                },
            },
            "target_stop": {
                "type": "choice",
                "instructions": "Which existing stop is the user referring to?",
                "criteria": stop_criteria,
            },
            "new_category": {
                "type": "choice",
                "instructions": "If adding a stop, what category is it?",
                "criteria": {
                    "stay": "Hotel, hostel, or accommodation",
                    "food": "Restaurant, cafe, or street food",
                    "sight": "Attraction, landmark, park, or museum",
                    "transit": "Station, airport, or transport hub",
                },
            },
            "is_valid_edit": {
                "type": "noul",
                "instructions": "Is this a clear request to modify the travel itinerary?",
                "criteria": {
                    "true": "Yes, a concrete itinerary change is requested",
                    "false": "No, it is chat, off-topic, or ambiguous",
                },
            },
        },
    )

    if answers["is_valid_edit"]["noul"] < 0.5 or answers["action"]["choice"] == "unclear":
        return {
            "assistantNote": "Couldn't map that edit. Try 'move Prinsep Ghat earlier', 'remove Victoria Memorial', or 'add a cafe'.",
            "trip": trip,
        }

    action = answers["action"]["choice"]
    target_id = answers["target_stop"]["choice"]
    note = "Itinerary updated."

    if action == "remove_stop" and target_id != "none":
        day_obj["stops"] = [s for s in stops if s["id"] != target_id]
        note = "Removed the selected stop."

    elif action in ("move_earlier", "move_later") and target_id != "none":
        idx = next((i for i, s in enumerate(stops) if s["id"] == target_id), None)
        if idx is not None:
            new_idx = max(0, idx - 1) if action == "move_earlier" else min(len(stops) - 1, idx + 1)
            moved = stops.pop(idx)
            stops.insert(new_idx, moved)
            day_obj["stops"] = stops
            note = f"Moved {moved['name']} {'earlier' if action == 'move_earlier' else 'later'}."

    elif action == "add_category":
        cat = answers["new_category"]["choice"]
        anchor = stops[-1] if stops else None
        place = await find_nearby_place(
            destination=trip.get("destination", "Kolkata"),
            category=cat,
            anchor_lat=float(anchor["lat"]) if anchor and "lat" in anchor else None,
            anchor_lng=float(anchor["lng"]) if anchor and "lng" in anchor else None,
        )
        if place:
            day_obj.setdefault("stops", []).append(place)
            note = f"Added {place['name']} ({cat}) to Day {payload.activeDay}."
        else:
            note = f"No nearby '{cat}' place found. Try adding it manually."

    return {"assistantNote": note, "trip": trip}
