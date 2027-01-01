import os
from typing import Any, Dict, List

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="WanderAI OpenRouter Server")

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
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "prime-intellect/intellect-4:free")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class PlanRequest(BaseModel):
    origin: str
    destination: str
    days: int = 3
    pax: int = 1
    budget: float = 0
    mode: str = "Road Trip (Driving)"
    pace: str = "Balanced Pace"
    comments: str = ""


class RefineRequest(BaseModel):
    instruction: str
    messages: List[Dict[str, Any]]


async def call_openrouter(messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not OPENROUTER_API_KEY:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured.")

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": allowed_origins[0] if allowed_origins else "https://adri-mon.github.io",
                "X-OpenRouter-Title": "WanderAI",
            },
            json={
                "model": OPENROUTER_MODEL,
                "messages": messages,
                "reasoning": {"enabled": True},
            },
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"OpenRouter error ({resp.status_code}): {resp.text[:240]}")
    return resp.json()["choices"][0]["message"]


async def geocode_destination(destination: str) -> List[Dict[str, Any]]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": destination, "format": "json", "limit": 5},
            headers={"User-Agent": "WanderAI/1.0"},
        )
    if resp.status_code != 200:
        return []
    return [
        {
            "name": item.get("display_name", "").split(",")[0].strip() or destination,
            "lat": float(item["lat"]),
            "lng": float(item["lon"]),
        }
        for item in resp.json()
        if item.get("lat") and item.get("lon")
    ]


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok", "model": OPENROUTER_MODEL}


@app.post("/api/plan-itinerary")
async def plan_itinerary(req: PlanRequest) -> Dict[str, Any]:
    prompt = (
        f"Act as an expert travel planner. Create a day-by-day itinerary from {req.origin} "
        f"to {req.destination}. Duration: {req.days} days. Group size: {req.pax} people. "
        f"Budget: INR {req.budget}. Mode: {req.mode}. Pace: {req.pace}. "
        f"Constraints/comments: {req.comments or 'None'}. "
        "Include stops, timings, food recommendations, and vibe suggestions using markdown headers and bullet points."
    )
    user_msg = {"role": "user", "content": prompt}

    msg1 = await call_openrouter([user_msg])
    assistant_msg_1 = {
        "role": "assistant",
        "content": msg1.get("content"),
        "reasoning_details": msg1.get("reasoning_details"),
    }
    verify_user_msg = {"role": "user", "content": "Are you sure? Double-check timings, pacing, and route order."}

    msg2 = await call_openrouter([user_msg, assistant_msg_1, verify_user_msg])
    assistant_msg_2 = {
        "role": "assistant",
        "content": msg2.get("content"),
        "reasoning_details": msg2.get("reasoning_details"),
    }

    stops = await geocode_destination(req.destination)
    return {
        "itinerary": msg2.get("content") or msg1.get("content") or "",
        "stops": stops,
        "messages": [user_msg, assistant_msg_1, verify_user_msg, assistant_msg_2],
    }


@app.post("/api/refine-itinerary")
async def refine_itinerary(req: RefineRequest) -> Dict[str, Any]:
    user_msg = {"role": "user", "content": req.instruction}
    conversation = list(req.messages) + [user_msg]
    msg = await call_openrouter(conversation)
    assistant_msg = {
        "role": "assistant",
        "content": msg.get("content"),
        "reasoning_details": msg.get("reasoning_details"),
    }
    return {
        "itinerary": msg.get("content") or "",
        "messages": conversation + [assistant_msg],
    }
