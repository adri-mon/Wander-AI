import { Trip } from "../types/itinerary";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, "") ||
  "http://localhost:8000";

export interface ModifyTripResult {
  trip: Trip;
  assistantNote?: string;
}

export async function modifyTrip(
  currentTrip: Trip,
  activeDay: number,
  instruction: string
): Promise<ModifyTripResult> {
  const res = await fetch(`${API_BASE_URL}/api/modify-trip`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      instruction,
      currentTrip,
      activeDay,
    }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Server error (${res.status})`);
  }

  const data = await res.json();
  return {
    assistantNote: data.assistantNote,
    trip: {
      ...(data.trip as Trip),
      updatedAt: new Date().toISOString(),
    },
  };
}
