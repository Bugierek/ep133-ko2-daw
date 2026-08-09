import { useState } from "react";
import { useSidecar } from "../hooks/useSidecar";

interface SoundNode {
  id: number;
  name: string;
  size: number;
}

export function SampleBrowser() {
  const { call } = useSidecar();
  const [sounds, setSounds] = useState<SoundNode[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");

  async function refresh() {
    setBusy(true);
    setStatus("listing /sounds...");
    try {
      const result = await call<SoundNode[]>("list_sounds");
      setSounds(result.sort((a, b) => a.id - b.id));
      setStatus(`${result.length} occupied slots (of 999)`);
    } catch (err) {
      setStatus(`error: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="panel sample-browser">
      <h3>Sample Browser</h3>
      <div className="row">
        <button disabled={busy} onClick={refresh}>
          Refresh
        </button>
        {status && <span className="status inline">{status}</span>}
      </div>
      {sounds.length > 0 && (
        <div className="sample-list">
          {sounds.map((s) => (
            <div key={s.id} className="sample-row">
              <span className="sample-slot">{s.id}</span>
              <span className="sample-name">{s.name}</span>
              <span className="sample-size">{s.size}B</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
