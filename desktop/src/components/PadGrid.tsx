import { PHYSICAL_KEYPAD_ROWS, PHYSICAL_TO_ARCHIVE, type Group } from "../lib/deviceLayout";
import type { LitPad } from "../hooks/useLiveEvents";

export interface PadAssignment {
  slot: number;
  name?: string;
}

interface Props {
  group: Group;
  assignments: Record<number, PadAssignment>; // keyed by archive pad number
  isLit: (group: Group, physicalLabel: string) => LitPad | undefined;
  onPadDown: (archivePad: number) => void;
  onPadUp: (archivePad: number) => void;
}

export function PadGrid({ group, assignments, isLit, onPadDown, onPadUp }: Props) {
  return (
    <div className="pad-grid">
      {PHYSICAL_KEYPAD_ROWS.flat().map((label) => {
        const archivePad = PHYSICAL_TO_ARCHIVE[label];
        const assignment = assignments[archivePad];
        const lit = isLit(group, label);
        const classes = [
          "pad",
          assignment ? "assigned" : "empty",
          lit ? `lit-${lit.source}` : "",
        ].join(" ");
        return (
          <button
            key={label}
            className={classes}
            onMouseDown={() => onPadDown(archivePad)}
            onMouseUp={() => onPadUp(archivePad)}
            onMouseLeave={() => onPadUp(archivePad)}
          >
            <span className="pad-label">{label}</span>
            <span className="pad-archive">p{String(archivePad).padStart(2, "0")}</span>
            {assignment?.name && <span className="pad-sample-name">{assignment.name}</span>}
          </button>
        );
      })}
    </div>
  );
}
