import { useState } from "react";
import { Trip } from "../types/itinerary";
import { modifyTrip } from "../services/modifyTrip";

interface AiEditBarProps {
  trip: Trip;
  activeDay: number;
  onApplyTrip: (next: Trip, note?: string) => void;
}

export function AiEditBar({ trip, activeDay, onApplyTrip }: AiEditBarProps) {
  const [instruction, setInstruction] = useState("");
  const [previousTrip, setPreviousTrip] = useState<Trip | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleModify(e: React.FormEvent) {
    e.preventDefault();
    if (!instruction.trim()) return;

    setLoading(true);
    setStatus(null);
    try {
      const snapshot = structuredClone(trip);
      const { trip: updated, assistantNote } = await modifyTrip(
        trip,
        activeDay,
        instruction.trim()
      );
      setPreviousTrip(snapshot);
      onApplyTrip(updated, assistantNote);
      setStatus(assistantNote ?? "Itinerary updated.");
      setInstruction("");
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Update failed.");
    } finally {
      setLoading(false);
    }
  }

  function handleUndo() {
    if (!previousTrip) return;
    onApplyTrip(previousTrip, "Reverted last AI edit.");
    setPreviousTrip(null);
    setStatus("Reverted to previous version.");
  }

  return (
    <form onSubmit={handleModify} className="space-y-2 rounded-xl border p-3 bg-white">
      <div className="flex gap-2">
        <input
          type="text"
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          placeholder={`Edit Day ${activeDay} (e.g., "Move Prinsep Ghat earlier" or "Remove Victoria Memorial")`}
          disabled={loading}
          className="flex-1 rounded border px-3 py-2 text-sm"
        />
        <button
          type="submit"
          disabled={loading}
          className="rounded border px-4 py-2 text-sm font-medium bg-blue-600 text-white disabled:opacity-50"
        >
          {loading ? "Deciding..." : "Apply Edit"}
        </button>
        {previousTrip && (
          <button
            type="button"
            onClick={handleUndo}
            className="rounded border px-3 py-2 text-sm"
          >
            Undo
          </button>
        )}
      </div>
      {status && <p className="text-xs text-slate-600">{status}</p>}
    </form>
  );
}
