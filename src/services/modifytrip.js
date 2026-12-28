import { DayPlan, Stop, Trip } from "../types/itinerary";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, "") ||
  "http://localhost:8000";

export interface ModifyTripResult {
  trip: Trip;
  assistantNote?: string;
}

export async function modifyTrip(
  currentTrip: Trip,
  instruction: string
): Promise<ModifyTripResult> {
  const res = await fetch(`${API_BASE_URL}/api/modify-trip`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ instruction, currentTrip }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Server error (${res.status})`);
  }

  const data = await res.json();
  const rawTrip = data.trip as Partial<Trip>;

  const normalizedDays: DayPlan[] = (rawTrip.days ?? []).map((day, dIdx) => {
    const stops: Stop[] = (Array.isArray(day.stops) ? day.stops : []).map(
      (stop) => ({
        id: typeof stop.id === "string" && stop.id ? stop.id : crypto.randomUUID(),
        name: String(stop.name ?? "Unnamed stop"),
        category: ["stay", "food", "sight", "transit"].includes(String(stop.category))
          ? (stop.category as Stop["category"])
          : "sight",
        lat: Number(stop.lat) || currentTrip.days[0]?.stops[0]?.lat || 22.5726,
        lng: Number(stop.lng) || currentTrip.days[0]?.stops[0]?.lng || 88.3639,
        startTime: stop.startTime ? String(stop.startTime) : undefined,
        durationMins:
          typeof stop.durationMins === "number" ? stop.durationMins : undefined,
        estimatedCost:
          typeof stop.estimatedCost === "number" ? stop.estimatedCost : undefined,
        notes: stop.notes ? String(stop.notes) : undefined,
      })
    );

    return {
      day: typeof day.day === "number" ? day.day : dIdx + 1,
      title: String(day.title ?? `Day ${dIdx + 1}`),
      date: day.date ? String(day.date) : undefined,
      stops,
    };
  });

  return {
    assistantNote: data.assistantNote,
    trip: {
      ...currentTrip,
      title: String(rawTrip.title ?? currentTrip.title),
      origin: String(rawTrip.origin ?? currentTrip.origin),
      destination: String(rawTrip.destination ?? currentTrip.destination),
      currency: String(rawTrip.currency ?? currentTrip.currency),
      days: normalizedDays,
      updatedAt: new Date().toISOString(),
    },
  };
}
