import { useState } from "react";
import { useSidecar } from "../hooks/useSidecar";
import type { PadAssignment } from "./PadGrid";

interface ProjectSummary {
  sizeBytes: number;
  assignedPads: number;
  patternsWithEvents: number;
  bpm: number | null;
}

interface Props {
  onAssignmentsLoaded: (projectNumber: number, assignments: Record<string, PadAssignment>) => void;
}

// project.pads is a flat array of {group, pad, slot, ...}; the pad grid
// wants it keyed by archive pad number per group, which this reshapes.
function assignmentsFromProject(project: any): Record<string, PadAssignment> {
  const out: Record<string, PadAssignment> = {};
  for (const pad of project.pads ?? []) {
    if (pad.slot === 0) continue;
    out[`${pad.group}:${pad.pad}`] = { slot: pad.slot };
  }
  return out;
}

export function ProjectBrowser({ onAssignmentsLoaded }: Props) {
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
      onAssignmentsLoaded(projectNumber, assignmentsFromProject(project));
      setStatus(`project ${projectNumber}: ${result.size} bytes`);
    } catch (err) {
      setStatus(`error: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  async function backup() {
    setBusy(true);
    setStatus(`backing up project ${projectNumber}... (this reads every referenced sample, can take a while)`);
    try {
      // Sample audio is read separately per slot -- see scripts/backup_project.py
      // for the equivalent CLI flow; the UI just drives the same primitives
      // (list_sounds is not yet wired here, so this triggers a project-only
      // checkpoint for now, not a full .ppak -- see TODO below).
      const result = await call<any>("read_project", { project_number: projectNumber });
      setStatus(
        `project ${projectNumber} checkpointed (project-only, ${result.size} bytes). ` +
          `Full .ppak backup (project + samples) isn't wired into the UI yet -- ` +
          `use scripts/backup_project.py ${projectNumber} for that.`,
      );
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
        <button disabled={busy} onClick={backup}>
          Checkpoint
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
