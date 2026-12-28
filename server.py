import asyncio
import copy
import json
import os
import re
import uuid
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="Wander AI Itinerary API")

# Render env var: ALLOWED_ORIGINS="https://adri-mon.github.io"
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
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL_ID = os.getenv("OPENROUTER_MODEL", "prime-intellect/intellect-4:free")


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


def extract_json_object(raw: str) -> Dict[str, Any]:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"```\s*$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("Model did not return valid JSON.")
        return json.loads(cleaned[start : end + 1])


async def call_intellect_reasoning(
    messages: List[Dict[str, Any]],
    verify_prompt: Optional[str] = None,
) -> Dict[str, Any]:
    if not OPENROUTER_API_KEY:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured.")

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": allowed_origins[0] if allowed_origins else "https://adri-mon.github.io",
        "X-OpenRouter-Title": "Wander AI Itinerary Planner",
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp1 = await client.post(
            CHAT_URL,
            headers=headers,
            json={
                "model": MODEL_ID,
                "messages": messages,
                "reasoning": {"enabled": True},
            },
        )
        if resp1.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"OpenRouter error ({resp1.status_code}): {resp1.text[:240]}",
            )

        msg1 = resp1.json().get("choices", [{}])[0].get("message", {})
        if not verify_prompt:
            return msg1

        # Second reasoning pass preserving reasoning_details unmodified
        followup_messages = list(messages) + [
            {
                "role": "assistant",
                "content": msg1.get("content"),
                "reasoning_details": msg1.get("reasoning_details"),
            },
            {"role": "user", "content": verify_prompt},
        ]

        resp2 = await client.post(
            CHAT_URL,
            headers=headers,
            json={
                "model": MODEL_ID,
                "messages": followup_messages,
                "reasoning": {"enabled": True},
            },
        )
        if resp2.status_code != 200:
            return msg1

        msg2 = resp2.json().get("choices", [{}])[0].get("message", {})
        return msg2 if msg2.get("content") else msg1


async def search_places(query: str, limit: int = 8) -> List[Dict[str, Any]]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": query, "format": "json", "limit": limit},
            headers={"User-Agent": "WanderAI/1.0"},
        )
    if resp.status_code != 200:
        return []
    return resp.json()


def normalize_trip(raw_trip: Dict[str, Any], fallback: Dict[str, Any]) -> Dict[str, Any]:
    days_out: List[Dict[str, Any]] = []
    raw_days = raw_trip.get("days") if isinstance(raw_trip.get("days"), list) else []

    for d_idx, day in enumerate(raw_days):
        stops_out: List[Dict[str, Any]] = []
        raw_stops = day.get("stops") if isinstance(day, dict) and isinstance(day.get("stops"), list) else []
        for s in raw_stops:
            if not isinstance(s, dict):
                continue
            cat = str(s.get("category", "sight")).lower()
            if cat not in ("stay", "food", "sight", "transit"):
                cat = "sight"
            lat = s.get("lat")
            lng = s.get("lng")
            stops_out.append({
                "id": str(s.get("id") or uuid.uuid4())[:8],
                "name": str(s.get("name") or "Stop").strip(),
                "category": cat,
                "lat": float(lat) if lat is not None and str(lat).strip() != "" else None,
                "lng": float(lng) if lng is not None and str(lng).strip() != "" else None,
                "startTime": str(s.get("startTime") or "09:30"),
                "endTime": str(s.get("endTime") or "11:00"),
                "durationMins": int(s.get("durationMins") or 90),
                "estimatedCost": float(s.get("estimatedCost") or 0),
                "notes": str(s.get("notes") or ""),
            })
        days_out.append({
            "day": int(day.get("day") or (d_idx + 1)),
            "title": str(day.get("title") or f"Day {d_idx + 1}"),
            "stops": stops_out,
        })

    return {
        **fallback,
        "title": str(raw_trip.get("title") or fallback.get("title") or ""),
        "origin": str(raw_trip.get("origin") or fallback.get("origin") or ""),
        "destination": str(raw_trip.get("destination") or fallback.get("destination") or ""),
        "currency": str(raw_trip.get("currency") or fallback.get("currency") or "INR"),
        "days": days_out or fallback.get("days", []),
    }


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok", "model": MODEL_ID}


@app.post("/api/plan-trip")
async def plan_trip(payload: PlanTripRequest) -> Dict[str, Any]:
    day_count = max(1, min(14, payload.days))
    per_day = {"relaxed": 3, "balanced": 4, "packed": 5}.get(payload.pace, 4)

    sights, foods = await asyncio.gather(
        search_places(f"tourist attractions in {payload.destination}", limit=min(20, day_count * per_day)),
        search_places(f"restaurants in {payload.destination}", limit=min(12, day_count * 2)),
    )

    place_hints = [
        {
            "name": item.get("display_name", "").split(",")[0].strip(),
            "category": "sight",
            "lat": float(item["lat"]),
            "lng": float(item["lon"]),
        }
        for item in sights
        if item.get("lat") and item.get("lon")
    ] + [
        {
            "name": item.get("display_name", "").split(",")[0].strip(),
            "category": "food",
            "lat": float(item["lat"]),
            "lng": float(item["lon"]),
        }
        for item in foods
        if item.get("lat") and item.get("lon")
    ]

    fallback_days: List[Dict[str, Any]] = []
    cursor = 0
    for d in range(1, day_count + 1):
        start_mins = 9 * 60
        stops = []
        for _ in range(per_day):
            if not place_hints:
                break
            src = place_hints[cursor % len(place_hints)]
            cursor += 1
            dur = 60 if src["category"] == "food" else 120
            stops.append({
                "id": str(uuid.uuid4())[:8],
                "name": src["name"] or f"Stop {cursor}",
                "category": src["category"],
                "lat": src["lat"],
                "lng": src["lng"],
                "startTime": format_hhmm(start_mins),
                "endTime": format_hhmm(start_mins + dur),
                "durationMins": dur,
                "estimatedCost": 400 if src["category"] == "food" else 150,
                "notes": payload.comments or f"{payload.mode} • {payload.pace} pace",
            })
            start_mins += dur + 30
        fallback_days.append({"day": d, "title": f"{payload.destination} — Day {d}", "stops": stops})

    fallback_trip = {
        "title": f"{payload.origin} → {payload.destination}",
        "origin": payload.origin,
        "destination": payload.destination,
        "travellers": payload.travellers,
        "mode": payload.mode,
        "pace": payload.pace,
        "totalBudget": payload.totalBudget,
        "comments": payload.comments,
        "currency": payload.currency,
        "days": fallback_days,
    }

    system_prompt = (
        "You are WANDER AI, a travel itinerary planner. "
        "Return ONLY valid JSON with keys 'assistantNote' (string) and 'trip' (object with 'days', each having 'day', 'title', 'stops'). "
        "Each stop must have id, name, category (stay|food|sight|transit), lat, lng, startTime (HH:MM), endTime (HH:MM), durationMins, estimatedCost, notes. "
        "Respect travel mode, pace, budget, travellers, and user comments. Prefer the provided grounded coordinates when matching."
    )

    user_prompt = json.dumps({
        "origin": payload.origin,
        "destination": payload.destination,
        "days": day_count,
        "travellers": payload.travellers,
        "mode": payload.mode,
        "pace": payload.pace,
        "totalBudget": payload.totalBudget,
        "comments": payload.comments,
        "currency": payload.currency,
        "groundedPlaces": place_hints[:24],
    })

    try:
        msg = await call_intellect_reasoning(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            verify_prompt=(
                "Verify every day's timings don't overlap, coordinates are present, "
                "and user comments/budget are respected. Output ONLY the final JSON object."
            ),
        )
        parsed = extract_json_object(str(msg.get("content") or ""))
        raw_trip = parsed.get("trip") if isinstance(parsed.get("trip"), dict) else parsed
        trip = normalize_trip(raw_trip, fallback_trip)
        note = str(parsed.get("assistantNote") or f"Planned {day_count} days for {payload.origin} → {payload.destination}.")
        return {"assistantNote": note, "trip": trip}
    except Exception:
        return {
            "assistantNote": f"Planned {day_count} days using grounded map stops for {payload.origin} → {payload.destination}.",
            "trip": fallback_trip,
        }


@app.post("/api/modify-trip")
async def modify_trip(payload: ModifyTripRequest) -> Dict[str, Any]:
    current_trip = copy.deepcopy(payload.currentTrip)

    system_prompt = (
        "You are WANDER AI. Edit the given travel itinerary JSON according to the user's instruction "
        f"focusing on Day {payload.activeDay}. "
        "Return ONLY valid JSON with keys 'assistantNote' (string) and 'trip' (full updated trip object)."
    )

    user_prompt = json.dumps({
        "activeDay": payload.activeDay,
        "instruction": payload.instruction,
        "currentTrip": current_trip,
    })

    msg = await call_intellect_reasoning(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        verify_prompt="Double-check the requested edit was applied cleanly and return ONLY the JSON object.",
    )

    parsed = extract_json_object(str(msg.get("content") or ""))
    raw_trip = parsed.get("trip") if isinstance(parsed.get("trip"), dict) else parsed
    updated_trip = normalize_trip(raw_trip, current_trip)
    note = str(parsed.get("assistantNote") or "Itinerary updated.")
    return {"assistantNote": note, "trip": updated_trip}
