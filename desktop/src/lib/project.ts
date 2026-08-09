// Shared types matching core/decode.py's ep.project.v1 output shape --
// having these in one place (instead of `any` scattered through
// ProjectBrowser and friends) is what makes PatternView possible to write
// without re-guessing the field names.
import type { Group } from "./deviceLayout";

export interface Pad {
  group: Group;
  pad: number; // archive pad number, 1..12
  slot: number; // 0 = unassigned
  rootNote?: number;
  playMode?: number;
  [key: string]: unknown;
}

export interface PatternEvent {
  tick: number;
  pad: number; // archive pad number this event triggers
  note: number; // musical pitch relative to the pad's root, NOT pad identity
  velocity: number;
  duration: number;
  flag?: number;
}

export interface AutomationEvent {
  tick: number;
  parameterID: number;
  value: number; // 0..32767
}

export interface Pattern {
  id: string; // e.g. "A01"
  bars: number;
  events: PatternEvent[];
  automation?: AutomationEvent[];
}

export interface Scene {
  groupPatterns: number[]; // 1-based pattern index per group A-D, 0 = none
  timeSignature: [number, number];
}

export interface Project {
  schema: string;
  pads: Pad[];
  patterns: Pattern[];
  scenes?: Scene[];
  currentScene?: number;
  song?: number[];
  settings?: { bpm?: number; [key: string]: unknown };
  baseArchiveBase64: string;
  [key: string]: unknown;
}
