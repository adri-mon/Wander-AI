import asyncio
import copy
import os
import uuid
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="Wander AI Itinerary API")

# In Render env vars, set ALLOWED_ORIGINS="https://adri-mon.github.io"
# (root origin only — no trailing slash, no repo path)
raw_origins = os.getenv("ALLOWED_ORIGINS", "https://adri-mon.github.io")
allowed_origins = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
DECIDER_URL = "https://openrouter.ai/api/v1/decisions"
DECIDER_MODEL = os.getenv("OPENROUTER_MODEL", "perplexity/pplx-decider-v1.3:free")

CATEGORY_QUERY = {
    "food": "restaurant",
    "stay": "hotel",
    "sight": "tourist attraction",
    "transit": "train station",
}


class PlanTripRequest(BaseModel):
    origin: str
    destination: str
    days: int = 3
    travellers: int = 1
    mode: str = "Road Trip (Driving)"
    pace: str = "balanced"
    totalBudget: float = 0
    comments: str = ""
    currency: str = "INR"


class ModifyTripRequest(BaseModel):
    instruction: str
    currentTrip: Dict[str, Any]
    activeDay: int = 1


def format_hhmm(total_mins: int) -> str:
    total_mins %= 24 * 60
    return f"{total_mins // 60:02d}:{total_mins % 60:02d}"


async def ask_decider(state: List[Any], questions: Dict[str, Any]) -> Dict[str, Any]:
    if not OPENROUTER_API_KEY:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured.")

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            DECIDER_URL,
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": allowed_origins[0] if allowed_origins else "https://adri-mon.github.io",
                "X-OpenRouter-Title": "Wander AI Itinerary Planner",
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


async def search_places(query: str, limit: int = 6) -> List[Dict[str, Any]]:
    """Uses OpenStreetMap Nominatim (free, no key) to fetch real places."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": query, "format": "json", "limit": limit},
            headers={"User-Agent": "WanderAI/1.0"},
        )
    if resp.status_code != 200:
        return []
    return resp.json()


async def find_nearby_place(
    destination: str,
    category: str,
    anchor_lat: Optional[float],
    anchor_lng: Optional[float],
) -> Optional[Dict[str, Any]]:
    keyword = CATEGORY_QUERY.get(category, "attraction")
    params: Dict[str, Any] = {
        "q": f"{keyword} in {destination}",
        "format": "json",
        "limit": 5,
    }
    if anchor_lat is not None and anchor_lng is not None:
        delta = 0.09
        params["viewbox"] = (
            f"{anchor_lng - delta},{anchor_lat + delta},{anchor_lng + delta},{anchor_lat - delta}"
        )

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://nominatim.openstreetmap.org/search",
            params=params,
            headers={"User-Agent": "WanderAI/1.0"},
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
        "endTime": "15:00",
        "durationMins": 60,
        "estimatedCost": 300 if category == "food" else 0,
        "notes": f"Added nearby in {destination}.",
    }


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/api/plan-trip")
async def plan_trip(payload: PlanTripRequest) -> Dict[str, Any]:
    day_count = max(1, min(14, payload.days))
    per_day = {"relaxed": 3, "balanced": 4, "packed": 5}.get(payload.pace, 4)

    sights, foods = await asyncio.gather(
        search_places(f"tourist attractions in {payload.destination}", limit=day_count * per_day),
        search_places(f"restaurants in {payload.destination}", limit=day_count * 2),
    )

    pool: List[Dict[str, Any]] = []
    seen_names = set()

    for i, item in enumerate(sights):
        name = item.get("display_name", "").split(",")[0].strip() or f"Stop {i + 1}"
        key = name.lower()
        if key in seen_names:
            continue
        seen_names.add(key)
        pool.append({
            "name": name,
            "category": "sight",
            "lat": float(item["lat"]),
            "lng": float(item["lon"]),
            "durationMins": 120,
            "estimatedCost": 150,
        })

    for i, item in enumerate(foods):
        name = item.get("display_name", "").split(",")[0].strip() or f"Meal {i + 1}"
        key = name.lower()
        if key in seen_names:
            continue
        seen_names.add(key)
        pool.append({
            "name": name,
            "category": "food",
            "lat": float(item["lat"]),
            "lng": float(item["lon"]),
            "durationMins": 60,
            "estimatedCost": 450,
        })

    if not pool:
        raise HTTPException(
            status_code=404,
            detail=f"Could not find places for '{payload.destination}'. Try a broader city or region name.",
        )

    days_out: List[Dict[str, Any]] = []
    cursor = 0
    for d in range(1, day_count + 1):
        start_cursor = 9 * 60
        stops: List[Dict[str, Any]] = []
        for _ in range(per_day):
            src = pool[cursor % len(pool)]
            cursor += 1
            dur = src["durationMins"]
            end_cursor = start_cursor + dur
            stops.append({
                "id": str(uuid.uuid4())[:8],
                "name": src["name"],
                "category": src["category"],
                "lat": src["lat"],
                "lng": src["lng"],
                "startTime": format_hhmm(start_cursor),
                "endTime": format_hhmm(end_cursor),
                "durationMins": dur,
                "estimatedCost": src["estimatedCost"],
                "notes": payload.comments or f"{payload.mode} • {payload.pace} pace",
            })
            start_cursor = end_cursor + 30
        days_out.append({
            "day": d,
            "title": f"{payload.destination} — Day {d}",
            "stops": stops,
        })

    return {
        "assistantNote": f"Planned {day_count} days from {payload.origin} to {payload.destination}.",
        "trip": {
            "title": f"{payload.origin} → {payload.destination}",
            "origin": payload.origin,
            "destination": payload.destination,
            "travellers": payload.travellers,
            "mode": payload.mode,
            "pace": payload.pace,
            "totalBudget": payload.totalBudget,
            "comments": payload.comments,
            "currency": payload.currency,
            "days": days_out,
        },
    }


@app.post("/api/modify-trip")
async def modify_trip(payload: ModifyTripRequest) -> Dict[str, Any]:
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
            "assistantNote": "Couldn't map that edit. Try 'move last stop earlier', 'remove [stop]', or 'add a restaurant'.",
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
            destination=trip.get("destination", ""),
            category=cat,
            anchor_lat=float(anchor["lat"]) if anchor and anchor.get("lat") is not None else None,
            anchor_lng=float(anchor["lng"]) if anchor and anchor.get("lng") is not None else None,
        )
        if place:
            day_obj.setdefault("stops", []).append(place)
            note = f"Added {place['name']} ({cat}) to Day {payload.activeDay}."
        else:
            note = f"No nearby '{cat}' place found. Try adding it manually."

    return {"assistantNote": note, "trip": trip}
