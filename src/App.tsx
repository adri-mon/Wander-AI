import { useTripStore } from "./state/useTripStore";
import { AiEditBar } from "./components/AiEditBar";
import { RouteMap } from "./components/RouteMap";

export default function App() {
  const {
    trip,
    activeDay,
    setActiveDay,
    currentDayPlan,
    totalCost,
    replaceTrip,
    removeStop,
    moveStop,
  } = useTripStore();

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 p-4 md:p-6">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold">{trip.title}</h1>
          <p className="text-sm text-slate-600">
            {trip.origin} → {trip.destination}
          </p>
        </div>
        <div className="rounded-lg border bg-white px-4 py-2 text-sm font-medium">
          Est. Budget: {trip.currency} {totalCost.toLocaleString()}
        </div>
      </header>

      <div className="mb-4">
        <AiEditBar
          trip={trip}
          activeDay={activeDay}
          onApplyTrip={(nextTrip) => replaceTrip(nextTrip)}
        />
      </div>

      {/* Day tabs */}
      <div className="mb-4 flex gap-2 overflow-x-auto">
        {trip.days.map((d) => (
          <button
            key={d.day}
            onClick={() => setActiveDay(d.day)}
            className={`rounded-lg border px-4 py-1.5 text-sm font-medium whitespace-nowrap ${
              d.day === activeDay
                ? "bg-blue-600 text-white border-blue-600"
                : "bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            Day {d.day}: {d.title}
          </button>
        ))}
      </div>

      {/* Split view: Stops list + Map */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section className="lg:col-span-5 space-y-2">
          {currentDayPlan?.stops.length === 0 && (
            <div className="rounded-xl border border-dashed bg-white p-6 text-center text-sm text-slate-500">
              No stops left on Day {activeDay}.
            </div>
          )}

          {currentDayPlan?.stops.map((stop, idx) => (
            <div
              key={stop.id}
              className="flex items-start justify-between gap-3 rounded-xl border bg-white p-3 shadow-sm"
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-blue-600 text-xs font-bold text-white">
                    {idx + 1}
                  </span>
                  <h3 className="font-semibold text-sm">{stop.name}</h3>
                </div>
                <p className="mt-1 text-xs text-slate-500 capitalize">
                  {stop.category}
                  {stop.startTime ? ` • ${stop.startTime}` : ""}
                  {stop.durationMins ? ` • ${stop.durationMins} min` : ""}
                  {typeof stop.estimatedCost === "number"
                    ? ` • ${trip.currency} ${stop.estimatedCost}`
                    : ""}
                </p>
                {stop.notes && (
                  <p className="mt-1 text-xs text-slate-600">{stop.notes}</p>
                )}
              </div>

              <div className="flex flex-col gap-1">
                <button
                  onClick={() => moveStop(activeDay, idx, idx - 1)}
                  disabled={idx === 0}
                  className="rounded border px-2 py-0.5 text-xs disabled:opacity-30"
                  title="Move earlier"
                >
                  ↑
                </button>
                <button
                  onClick={() => moveStop(activeDay, idx, idx + 1)}
                  disabled={idx === currentDayPlan.stops.length - 1}
                  className="rounded border px-2 py-0.5 text-xs disabled:opacity-30"
                  title="Move later"
                >
                  ↓
                </button>
                <button
                  onClick={() => removeStop(activeDay, stop.id)}
                  className="rounded border px-2 py-0.5 text-xs text-red-600"
                  title="Remove stop"
                >
                  ✕
                </button>
              </div>
            </div>
          ))}
        </section>

        <section className="lg:col-span-7 min-h-[420px] rounded-xl border bg-white p-2 shadow-sm">
          <RouteMap stops={currentDayPlan?.stops ?? []} />
        </section>
      </div>
    </div>
  );
}
