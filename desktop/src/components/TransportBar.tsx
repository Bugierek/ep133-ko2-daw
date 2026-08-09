import { useState } from "react";

interface Props {
  connected: boolean;
  onConnect: () => void;
  onStart: (bpm: number) => void;
  onStop: () => void;
  onContinue: (bpm: number) => void;
}

export function TransportBar({ connected, onConnect, onStart, onStop, onContinue }: Props) {
  const [bpm, setBpm] = useState(120);

  return (
    <div className="transport-bar">
      <button className={`connect-btn ${connected ? "connected" : ""}`} onClick={onConnect}>
        {connected ? "● Connected" : "○ Connect"}
      </button>
      <label className="bpm-field">
        BPM
        <input
          type="number"
          min={40}
          max={399}
          value={bpm}
          onChange={(e) => setBpm(Number(e.target.value) || 120)}
        />
      </label>
      <button onClick={() => onStart(bpm)}>▶ Start</button>
      <button onClick={onStop}>■ Stop</button>
      <button onClick={() => onContinue(bpm)}>⏵ Continue</button>
    </div>
  );
}
