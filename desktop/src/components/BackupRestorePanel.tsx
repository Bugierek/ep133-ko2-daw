import { useState } from "react";
import { useSidecar } from "../hooks/useSidecar";

export function BackupRestorePanel() {
  const { call } = useSidecar();
  const [projectNumber, setProjectNumber] = useState(9);
  const [ppakPath, setPpakPath] = useState("");
  const [allowActiveSlot, setAllowActiveSlot] = useState(false);
  const [allowOverwrite, setAllowOverwrite] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");

  async function backup() {
    setBusy(true);
    setStatus(`backing up project ${projectNumber} (reads every referenced sample -- can take a while)...`);
    try {
      const result = await call<{ path: string; sizeBytes: number; sampleCount: number }>(
        "backup_project",
        { project_number: projectNumber },
      );
      setStatus(`backed up: ${result.path} (${result.sizeBytes} bytes, ${result.sampleCount} samples)`);
    } catch (err) {
      setStatus(`error: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  async function restore() {
    if (!ppakPath) {
      setStatus("enter a .ppak path first");
      return;
    }
    setBusy(true);
    setStatus(`restoring ${ppakPath} to project ${projectNumber}...`);
    try {
      const result = await call<{ uploadedSlots: number[]; project: unknown }>("restore_ppak", {
        ppak_path: ppakPath,
        project_number: projectNumber,
        acknowledge: `WRITE PROJECT ${projectNumber}`,
        allow_active_slot: allowActiveSlot,
        allow_overwrite: allowOverwrite,
      });
      setStatus(`restored: ${result.uploadedSlots.length} samples uploaded, project ${projectNumber} written`);
    } catch (err) {
      setStatus(`error: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel backup-restore">
      <h3>Backup / Restore (.ppak — project + samples)</h3>
      <div className="row">
        <label>
          Project
          <input
            type="number"
            min={1}
            max={9}
            value={projectNumber}
            onChange={(e) => setProjectNumber(Number(e.target.value) || 1)}
          />
        </label>
        <button disabled={busy} onClick={backup}>
          Full backup
        </button>
      </div>
      <div className="row">
        <input
          className="path-field"
          placeholder="/path/to/backup.ppak"
          value={ppakPath}
          onChange={(e) => setPpakPath(e.target.value)}
        />
        <button disabled={busy} onClick={restore}>
          Restore
        </button>
      </div>
      <div className="row checkboxes">
        <label>
          <input type="checkbox" checked={allowActiveSlot} onChange={(e) => setAllowActiveSlot(e.target.checked)} />
          allow overwriting the device's active project slot
        </label>
        <label>
          <input type="checkbox" checked={allowOverwrite} onChange={(e) => setAllowOverwrite(e.target.checked)} />
          allow overwriting occupied sample slots
        </label>
      </div>
      {status && <div className="status">{status}</div>}
    </div>
  );
}
