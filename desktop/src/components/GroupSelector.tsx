import { GROUPS, type Group } from "../lib/deviceLayout";
import type { LitPad } from "../hooks/useLiveEvents";

interface Props {
  selected: Group;
  onSelect: (group: Group) => void;
  activityByGroup: Partial<Record<Group, LitPad>>;
}

export function GroupSelector({ selected, onSelect, activityByGroup }: Props) {
  return (
    <div className="group-selector">
      {GROUPS.map((group) => {
        const activity = activityByGroup[group];
        return (
          <button
            key={group}
            className={`group-btn ${group === selected ? "selected" : ""} ${activity ? `lit-${activity.source}` : ""}`}
            onClick={() => onSelect(group)}
          >
            {group}
          </button>
        );
      })}
    </div>
  );
}
