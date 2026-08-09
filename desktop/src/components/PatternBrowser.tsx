import { useState } from "react";
import { PatternView } from "./PatternView";
import type { Pattern } from "../lib/project";

interface Props {
  patterns: Pattern[];
  timeSignature?: [number, number];
}

export function PatternBrowser({ patterns, timeSignature }: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const withEvents = patterns.filter((p) => p.events.length > 0);
  const selected = withEvents.find((p) => p.id === selectedId) ?? withEvents[0] ?? null;

  if (withEvents.length === 0) {
    return (
      <div className="panel pattern-browser">
        <h3>Patterns</h3>
        <div className="status">no patterns with events -- read a project first</div>
      </div>
    );
  }

  return (
    <div className="panel pattern-browser">
      <h3>Patterns</h3>
      <div className="row">
        <select value={selected?.id} onChange={(e) => setSelectedId(e.target.value)}>
          {withEvents.map((p) => (
            <option key={p.id} value={p.id}>
              {p.id} ({p.events.length} notes)
            </option>
          ))}
        </select>
      </div>
      {selected && <PatternView pattern={selected} timeSignature={timeSignature} />}
    </div>
  );
}
