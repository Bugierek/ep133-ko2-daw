import { ARCHIVE_TO_PHYSICAL, type Group } from "../lib/deviceLayout";
import type { Pattern } from "../lib/project";

const TICKS_PER_BEAT = 96; // 96 PPQN, per project-format.md's pattern member spec

interface Props {
  pattern: Pattern;
  // Patterns don't carry their own time signature (it's per-scene, shared
  // by all 4 groups) -- default 4/4 if the caller doesn't have a scene to
  // pull it from. See project-format.md's scenes member.
  timeSignature?: [number, number];
}

export function PatternView({ pattern, timeSignature = [4, 4] }: Props) {
  const group = (pattern.id[0] as Group) ?? "A";
  const [numerator, denominator] = timeSignature;
  const ticksPerBar = TICKS_PER_BEAT * numerator * (4 / denominator);
  const totalTicks = pattern.bars * ticksPerBar;

  return (
    <div className="pattern-view">
      <div className="pattern-header">
        <span className="pattern-id">{pattern.id}</span>
        <span className="pattern-meta">
          {pattern.bars} bar{pattern.bars === 1 ? "" : "s"} · {pattern.events.length} note
          {pattern.events.length === 1 ? "" : "s"}
          {pattern.automation?.length ? ` · ${pattern.automation.length} automation points` : ""}
        </span>
      </div>

      <div className="pattern-timeline">
        {/* Bar dividers */}
        {Array.from({ length: pattern.bars + 1 }, (_, i) => (
          <div key={`bar-${i}`} className="bar-line" style={{ left: `${(i / pattern.bars) * 100}%` }} />
        ))}
        {pattern.events.map((event, i) => {
          const label = ARCHIVE_TO_PHYSICAL[event.pad] ?? "?";
          const left = totalTicks > 0 ? (event.tick / totalTicks) * 100 : 0;
          return (
            <div
              key={i}
              className="pattern-event"
              style={{ left: `${left}%` }}
              title={`${group}/"${label}" tick=${event.tick} note=${event.note} vel=${event.velocity} dur=${event.duration}`}
            >
              {label}
            </div>
          );
        })}
      </div>

      {pattern.automation && pattern.automation.length > 0 && (
        <div className="pattern-automation-lane">
          {pattern.automation.map((point, i) => {
            const left = totalTicks > 0 ? (point.tick / totalTicks) * 100 : 0;
            const height = (point.value / 32767) * 100;
            return (
              <div
                key={i}
                className="automation-point"
                style={{ left: `${left}%`, height: `${height}%` }}
                title={`param ${point.parameterID} = ${point.value} @ tick ${point.tick}`}
              />
            );
          })}
        </div>
      )}
    </div>
  );
}
