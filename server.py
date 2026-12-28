import json
import os
import re
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="Wander Itinerary API")

# In Render env vars, set ALLOWED_ORIGINS="https://adri-mon.github.io"
# (root origin only — no trailing slash, no /repo-name)
raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173")
allowed_origins = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "baidu/ernie-5.5-flash-preview:free")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class ModifyTripRequest(BaseModel):
    instruction: str
    currentTrip: Dict[str, Any]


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


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/api/modify-trip")
async def modify_trip(payload: ModifyTripRequest) -> Dict[str, Any]:
    if not OPENROUTER_API_KEY:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY is not configured.")

    system_prompt = """You edit an existing travel itinerary JSON based on the user's request.
Return ONLY one JSON object with this exact shape:
{
  "assistantNote": "short 1-sentence summary of changes",
  "trip": { ...full updated Trip object... }
}
Rules:
- Keep unchanged days and stops intact; reuse existing stop "id" values when a stop stays.
- Every stop must have numeric "lat", "lng", and "category" in ["stay","food","sight","transit"].
- Do not output markdown fences or extra commentary."""

    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(
            OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "X-Title": "Wander Itinerary Planner",
            },
            json={
                "model": OPENROUTER_MODEL,
                "temperature": 0.3,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "instruction": payload.instruction,
                                "currentTrip": payload.currentTrip,
                            }
                        ),
                    },
                ],
            },
        )

    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"OpenRouter error ({resp.status_code}): {resp.text[:200]}",
        )

    data = resp.json()
    content: Optional[str] = (
        data.get("choices", [{}])[0].get("message", {}).get("content")
    )
    if not content:
        raise HTTPException(status_code=502, detail="OpenRouter returned an empty response.")

    try:
        parsed = extract_json_object(content)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    raw_trip = parsed.get("trip", parsed)
    if not isinstance(raw_trip, dict) or not isinstance(raw_trip.get("days"), list):
        raise HTTPException(status_code=502, detail="Updated trip is missing a valid days list.")

    return {
        "assistantNote": parsed.get("assistantNote", "Itinerary updated."),
        "trip": raw_trip,
    }
