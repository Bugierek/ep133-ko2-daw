// Subscribes to the sidecar's live event push (device_event notifications,
// see sidecar/notifier.py + src-tauri/src/sidecar.rs's reader thread, which
// forwards any JSON-RPC message with no matching pending request id as a
// `device-event` Tauri event). Keeps a rolling log plus a derived "what's
// lit right now" map the pad grid reads directly, instead of every
// component re-deriving it from the raw event list.
import { listen } from "@tauri-apps/api/event";
import { useEffect, useRef, useState } from "react";
import type { Group } from "../lib/deviceLayout";

export interface DeviceEvent {
  seq: number;
  type: string;
  ts: number;
  note?: number;
  velocity?: number;
  channel?: number;
  group?: Group;
  archivePad?: number;
  physicalLabel?: string;
  source?: "playback" | "press";
  control?: number;
  value?: number;
  action?: string;
  [key: string]: unknown;
}

const MAX_LOG = 200;

export interface LitPad {
  group: Group;
  physicalLabel: string;
  source: "playback" | "press";
}

export function useLiveEvents() {
  const [log, setLog] = useState<DeviceEvent[]>([]);
  // group -> physicalLabel -> source, cleared on note_off. A Map so pad
  // components can do an O(1) "am I lit" check without scanning the log.
  const litRef = useRef<Map<string, LitPad>>(new Map());
  const [litVersion, setLitVersion] = useState(0);

  useEffect(() => {
    const unlisten = listen<{ method?: string; params?: DeviceEvent }>("device-event", (event) => {
      // The Rust reader forwards the raw JSON-RPC notification object;
      // unwrap to just the event payload (see notifier.py: method is
      // always "device_event", params is the live_midi event dict).
      const payload = (event.payload as { params?: DeviceEvent }).params ?? (event.payload as DeviceEvent);
      if (!payload || typeof payload !== "object") return;

      setLog((prev) => {
        const next = [...prev, payload];
        return next.length > MAX_LOG ? next.slice(next.length - MAX_LOG) : next;
      });

      if ((payload.type === "note_on" || payload.type === "note_off") && payload.group && payload.physicalLabel) {
        const key = `${payload.group}:${payload.physicalLabel}`;
        const isOn = payload.type === "note_on" && (payload.velocity ?? 0) > 0;
        if (isOn) {
          litRef.current.set(key, {
            group: payload.group,
            physicalLabel: payload.physicalLabel,
            source: payload.source === "playback" ? "playback" : "press",
          });
        } else {
          litRef.current.delete(key);
        }
        setLitVersion((v) => v + 1);
      }
    });
    return () => {
      unlisten.then((fn) => fn());
    };
  }, []);

  function isLit(group: Group, physicalLabel: string): LitPad | undefined {
    return litRef.current.get(`${group}:${physicalLabel}`);
  }

  // Which group has *any* pad currently lit -- for the group-selector
  // strip, which shows activity per-bank rather than per-pad. Recomputed
  // from the same lit map, not tracked separately, so it can never drift
  // out of sync with isLit().
  function groupActivity(): Partial<Record<Group, LitPad>> {
    const out: Partial<Record<Group, LitPad>> = {};
    for (const lit of litRef.current.values()) {
      out[lit.group] = lit;
    }
    return out;
  }

  return { log, isLit, groupActivity, litVersion };
}
