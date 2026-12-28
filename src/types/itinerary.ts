export type StopCategory = "stay" | "food" | "sight" | "transit";

export interface Stop {
  id: string;
  name: string;
  category: StopCategory;
  lat: number;
  lng: number;
  startTime?: string;      // e.g., "09:30"
  durationMins?: number;   // e.g., 90
  estimatedCost?: number;  // in trip.currency
  notes?: string;
}

export interface DayPlan {
  day: number;
  title: string;
  date?: string;           // ISO YYYY-MM-DD
  stops: Stop[];
}

export interface Trip {
  id: string;
  title: string;
  origin: string;
  destination: string;
  currency: string;        // e.g., "INR", "USD"
  days: DayPlan[];
  updatedAt: string;
}

export interface TripPromptInput {
  origin: string;
  destination: string;
  days: number;
  budget: "budget" | "mid-range" | "luxury";
  pace: "relaxed" | "balanced" | "packed";
  interests: string[];
  currency?: string;
}
