import { useCallback, useEffect, useMemo, useState } from "react";
import { Stop, Trip } from "../types/itinerary";

const STORAGE_KEY = "wander_itinerary_trip_v1";

const DEFAULT_TRIP: Trip = {
  id: "demo-kolkata-weekend",
  title: "Weekend in Kolkata",
  origin: "Bolpur",
  destination: "Kolkata",
  currency: "INR",
  updatedAt: new Date().toISOString(),
  days: [
    {
      day: 1,
      title: "Heritage & Riverfront",
      stops: [
        {
          id: "s1",
          name: "Victoria Memorial",
          category: "sight",
          lat: 22.5448,
          lng: 88.3426,
          startTime: "09:30",
          durationMins: 120,
          estimatedCost: 50,
          notes: "Go early to beat the afternoon heat.",
        },
        {
          id: "s2",
          name: "Prinsep Ghat",
          category: "sight",
          lat: 22.5567,
          lng: 88.3324,
          startTime: "16:30",
          durationMins: 90,
          estimatedCost: 0,
          notes: "Sunset walk along the Hooghly River.",
        },
      ],
    },
  ],
};

function loadInitialTrip(): Trip {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_TRIP;
    return JSON.parse(raw) as Trip;
  } catch {
    return DEFAULT_TRIP;
  }
}

export function useTripStore() {
  const [trip, setTrip] = useState<Trip>(loadInitialTrip);
  const [activeDay, setActiveDay] = useState<number>(1);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(trip));
    } catch {
      // Ignore storage quota errors in restricted browsing modes
    }
  }, [trip]);

  const currentDayPlan = useMemo(
    () => trip.days.find((d) => d.day === activeDay) ?? trip.days[0],
    [trip.days, activeDay]
  );

  const totalCost = useMemo(
    () =>
      trip.days.reduce(
        (sum, day) =>
          sum +
          day.stops.reduce((dSum, stop) => dSum + (stop.estimatedCost ?? 0), 0),
        0
      ),
    [trip.days]
  );

  const replaceTrip = useCallback((nextTrip: Trip) => {
    setTrip({ ...nextTrip, updatedAt: new Date().toISOString() });
    setActiveDay(nextTrip.days[0]?.day ?? 1);
  }, []);

  const addStop = useCallback((dayNum: number, stop: Omit<Stop, "id">) => {
    const newStop: Stop = { ...stop, id: crypto.randomUUID() };
    setTrip((prev) => ({
      ...prev,
      updatedAt: new Date().toISOString(),
      days: prev.days.map((d) =>
        d.day === dayNum ? { ...d, stops: [...d.stops, newStop] } : d
      ),
    }));
  }, []);

  const removeStop = useCallback((dayNum: number, stopId: string) => {
    setTrip((prev) => ({
      ...prev,
      updatedAt: new Date().toISOString(),
      days: prev.days.map((d) =>
        d.day === dayNum
          ? { ...d, stops: d.stops.filter((s) => s.id !== stopId) }
          : d
      ),
    }));
  }, []);

  const moveStop = useCallback(
    (dayNum: number, fromIndex: number, toIndex: number) => {
      setTrip((prev) => ({
        ...prev,
        updatedAt: new Date().toISOString(),
        days: prev.days.map((d) => {
          if (d.day !== dayNum) return d;
          if (toIndex < 0 || toIndex >= d.stops.length) return d;
          const updated = [...d.stops];
          const [moved] = updated.splice(fromIndex, 1);
          updated.splice(toIndex, 0, moved);
          return { ...d, stops: updated };
        }),
      }));
    },
    []
  );

  return {
    trip,
    activeDay,
    setActiveDay,
    currentDayPlan,
    totalCost,
    replaceTrip,
    addStop,
    removeStop,
    moveStop,
  };
}
