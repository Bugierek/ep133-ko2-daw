import { useState } from "react";
import { useSidecar } from "../hooks/useSidecar";
import type { PadAssignment } from "./PadGrid";
import type { Pattern, Scene } from "../lib/project";

interface ProjectSummary {
  sizeBytes: number;
  assignedPads: number;
  patternsWithEvents: number;
  bpm: number | null;
}

interface Props {
  onAssignmentsLoaded: (projectNumber: number, assignments: Record<string, PadAssignment>) => void;
  onPatternsLoaded?: (patterns: Pattern[], timeSignature: [number, number]) => void;
  onScenesLoaded?: (scenes: Scene[], currentScene: number | undefined, song: number[] | undefined) => void;
}

// project.pads is a flat array of {group, pad, slot, ...}; the pad grid
// wants it keyed by archive pad number per group, which this reshapes.
// slotNames is a separate lookup (from list_sounds, called alongside --
// the project itself only stores slot *numbers*, never sample names, see
// README's "how it remembers which sample was loaded into a pad") so the
// pad grid can show what's actually assigned, not just that something is.
function assignmentsFromProject(project: any, slotNames: Record<number, string>): Record<string, PadAssignment> {
  const out: Record<string, PadAssignment> = {};
  for (const pad of project.pads ?? []) {
    if (pad.slot === 0) continue;
    out[`${pad.group}:${pad.pad}`] = { slot: pad.slot, name: slotNames[pad.slot] };
  }
  return out;
}

export function ProjectBrowser({ onAssignmentsLoaded, onPatternsLoaded, onScenesLoaded }: Props) {
  const { call } = useSidecar();
  const [projectNumber, setProjectNumber] = useState(1);
  const [summary, setSummary] = useState<ProjectSummary | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  async function readProject() {
    setBusy(true);
    setStatus(`reading project ${projectNumber}...`);
    try {
      const result = await call<any>("read_project", { project_number: projectNumber });
      const project = result.project;
      const assigned = (project.pads ?? []).filter((p: any) => p.slot !== 0);
      const patternsWithEvents = (project.patterns ?? []).filter((p: any) => p.events?.length);
      setSummary({
        sizeBytes: result.size,
        assignedPads: assigned.length,
        patternsWithEvents: patternsWithEvents.length,
        bpm: project.settings?.bpm ?? null,
      });

      // Sample names live in a separate device-wide library (list_sounds),
      // never in the project itself -- best-effort: a project loads fine
      // even if this lookup fails, just without names in the pad grid.
      let slotNames: Record<number, string> = {};
      try {
        const sounds = await call<{ id: number; name: string }[]>("list_sounds");
        slotNames = Object.fromEntries(sounds.map((s) => [s.id, s.name]));
      } catch {
        // non-fatal -- pad grid just shows slot numbers without names
      }

      onAssignmentsLoaded(projectNumber, assignmentsFromProject(project, slotNames));
      const cursor = project.currentScene ?? 1;
      const currentSceneData = project.scenes?.[cursor - 1] ?? project.scenes?.[0];
      onPatternsLoaded?.(project.patterns ?? [], currentSceneData?.timeSignature ?? [4, 4]);
      onScenesLoaded?.(project.scenes ?? [], project.currentScene, project.song);
      setStatus(`project ${projectNumber}: ${result.size} bytes`);
    } catch (err) {
      setStatus(`error: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  async function checkpoint() {
    // Deliberately project-only (assignments/patterns/scenes/song, no
    // sample audio) -- fast, and matches write_project's own recovery-copy
    // convention ("read the target project first, keep the result"). For
    // a full project+samples backup, see the Backup / Restore panel below
    // (backup_project RPC method) -- this button is not a lesser version
    // of that, it's the other of the two intentionally different backup
    // modes (see docs/control-surface-design.md / README's "Two kinds of
    // backup").
    setBusy(true);
    setStatus(`checkpointing project ${projectNumber} (project-only, no samples)...`);
    try {
      const result = await call<any>("read_project", { project_number: projectNumber });
      setStatus(`project ${projectNumber} checkpointed: ${result.size} bytes (project-only, no samples)`);
    } catch (err) {
      setStatus(`error: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel project-browser">
      <h3>Project Browser</h3>
      <div className="row">
        <input
          type="number"
          min={1}
          max={9}
          value={projectNumber}
          onChange={(e) => setProjectNumber(Number(e.target.value) || 1)}
        />
        <button disabled={busy} onClick={readProject}>
          Read + load into pad grid
        </button>
        <button disabled={busy} onClick={checkpoint}>
          Checkpoint (project only)
        </button>
      </div>
      {summary && (
        <div className="summary">
          <div>{summary.sizeBytes} bytes</div>
          <div>{summary.assignedPads} assigned pads</div>
          <div>{summary.patternsWithEvents} patterns with events</div>
          {summary.bpm !== null && <div>{summary.bpm} BPM</div>}
        </div>
      )}
      {status && <div className="status">{status}</div>}
    </div>
  );
}
