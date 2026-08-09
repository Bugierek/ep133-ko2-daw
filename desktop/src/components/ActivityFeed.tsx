import { useEffect, useRef } from "react";
import type { DeviceEvent } from "../hooks/useLiveEvents";

function describe(event: DeviceEvent): string {
  switch (event.type) {
    case "note_on":
    case "note_off": {
      const on = event.type === "note_on" && (event.velocity ?? 0) > 0;
      if (event.group && event.physicalLabel) {
        return `${on ? "on " : "off"}  ${event.group}/"${event.physicalLabel}"  vel ${event.velocity ?? 0}  [${event.source ?? "?"}]`;
      }
      return `${on ? "on " : "off"}  note ${event.note} (outside pad range)`;
    }
    case "control_change":
      return `CC${event.control} = ${event.value}`;
    case "device_transport":
      return `device transport: ${event.action}`;
    case "pad_selected":
      return `selected ${event.group}/p${event.archivePad} on-device`;
    case "debug_frame":
      return `⚠ DEVICE DEBUG FRAME: ${event.text as string}`;
    default:
      return event.type;
  }
}

export function ActivityFeed({ events }: { events: DeviceEvent[] }) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [events.length]);

  return (
    <div className="activity-feed">
      {events.map((event) => (
        <div key={event.seq} className={`activity-line ${event.type}`}>
          {describe(event)}
        </div>
      ))}
      <div ref={bottomRef} />
    </div>
  );
}
