import { Trip, TripPromptInput } from "../types/itinerary";

export const ITINERARY_JSON_SCHEMA = {
  type: "object",
  properties: {
    title: { type: "string" },
    origin: { type: "string" },
    destination: { type: "string" },
    currency: { type: "string" },
    days: {
      type: "array",
      items: {
        type: "object",
        properties: {
          day: { type: "number" },
          title: { type: "string" },
          stops: {
            type: "array",
            items: {
              type: "object",
              properties: {
                name: { type: "string" },
                category: {
                  type: "string",
                  enum: ["stay", "food", "sight", "transit"],
                },
                lat: { type: "number" },
                lng: { type: "number" },
                startTime: { type: "string" },
                durationMins: { type: "number" },
                estimatedCost: { type: "number" },
                notes: { type: "string" },
              },
              required: ["name", "category", "lat", "lng"],
            },
          },
        },
        required: ["day", "title", "stops"],
      },
    },
  },
  required: ["title", "origin", "destination", "currency", "days"],
};

export function buildItineraryPrompt(input: TripPromptInput): string {
  const currency = input.currency ?? "INR";
  return `You are a travel itinerary planner. Return ONLY valid JSON matching the requested schema (no markdown fences, no commentary).

Trip request:
- Origin: ${input.origin}
- Destination: ${input.destination}
- Duration: ${input.days} day(s)
- Budget tier: ${input.budget}
- Pace: ${input.pace}
- Interests: ${input.interests.join(", ") || "general sightseeing"}
- Currency: ${currency}

Rules:
1. Order stops geographically each day to minimize backtracking.
2. Provide realistic approximate latitude/longitude coordinates for each stop.
3. Use 24-hour HH:MM format for startTime and numeric values for estimatedCost.
4. Include at least 3-5 stops per day depending on pace.`;
}

/**
 * Safely parses LLM JSON output and injects IDs + updatedAt
 * so it is ready for useTripStore.replaceTrip().
 */
export function parseGeneratedTrip(rawJson: string): Trip {
  const cleaned = rawJson
    .trim()
    .replace(/^```json\s*/i, "")
    .replace(/```$/i, "");
  const parsed = JSON.parse(cleaned);

  return {
    id: crypto.randomUUID(),
    title: parsed.title,
    origin: parsed.origin,
    destination: parsed.destination,
    currency: parsed.currency ?? "INR",
    updatedAt: new Date().toISOString(),
    days: (parsed.days ?? []).map((day: any, dIdx: number) => ({
      day: day.day ?? dIdx + 1,
      title: day.title ?? `Day ${dIdx + 1}`,
      stops: (day.stops ?? []).map((stop: any) => ({
        ...stop,
        id: crypto.randomUUID(),
      })),
    })),
  };
}
