// Ported from core/live_midi.py's GROUPS/PAD_NOTE_OFFSET/ARCHIVE_TO_PHYSICAL_LABEL
// tables -- keep in sync with that module if the pad-numbering tables ever
// change (they're live-calibrated against real hardware, see
// scripts/listen_notes.py, not derived from anything that could drift here
// independently).
//
// Standing convention this session (see the project's saved feedback
// memory): talk to the user in physical keypad labels, never archive pad
// numbers. The UI does the same -- PHYSICAL_KEYPAD_ROWS is the layout used
// for rendering, archive numbers are secondary/metadata only.

export const GROUPS = ["A", "B", "C", "D"] as const;
export type Group = (typeof GROUPS)[number];

// Physical key -> archive pad number (1..12). Matches TE's own EP Sample
// Tool layout: one shared 4x3 keypad, top row first.
export const PHYSICAL_KEYPAD_ROWS: string[][] = [
  ["7", "8", "9"],
  ["4", "5", "6"],
  ["1", "2", "3"],
  [".", "0", "ENTER"],
];

export const PHYSICAL_TO_ARCHIVE: Record<string, number> = {
  "7": 1, "8": 2, "9": 3,
  "4": 4, "5": 5, "6": 6,
  "1": 7, "2": 8, "3": 9,
  ".": 10, "0": 11, ENTER: 12,
};

export const ARCHIVE_TO_PHYSICAL: Record<number, string> = Object.fromEntries(
  Object.entries(PHYSICAL_TO_ARCHIVE).map(([label, archive]) => [archive, label]),
);
