import { useState } from "react";
import "./App.css";
import { GroupSelector } from "./components/GroupSelector";
import { PadGrid, type PadAssignment } from "./components/PadGrid";
import { TransportBar } from "./components/TransportBar";
import { ActivityFeed } from "./components/ActivityFeed";
import { ProjectBrowser } from "./components/ProjectBrowser";
import { SampleBrowser } from "./components/SampleBrowser";
import { BackupRestorePanel } from "./components/BackupRestorePanel";
import { PatternBrowser } from "./components/PatternBrowser";
import { SceneBrowser } from "./components/SceneBrowser";
import { useSidecar } from "./hooks/useSidecar";
import { useLiveEvents } from "./hooks/useLiveEvents";
import type { Group } from "./lib/deviceLayout";
import type { Pattern, Scene } from "./lib/project";

export default function App() {
  const { call } = useSidecar();
  const { log, isLit, groupActivity } = useLiveEvents();
  const [selectedGroup, setSelectedGroup] = useState<Group>("A");
  const [connected, setConnected] = useState(false);
  const [connectionStatus, setConnectionStatus] = useState("");
  // Loaded from ProjectBrowser's "Read + load into pad grid" -- keyed by
  // "group:archivePad" to match assignmentsFromProject's shape there.
  const [assignmentsByProject, setAssignmentsByProject] = useState<Record<string, PadAssignment>>({});
  const [patterns, setPatterns] = useState<Pattern[]>([]);
  const [patternTimeSignature, setPatternTimeSignature] = useState<[number, number]>([4, 4]);
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [currentScene, setCurrentScene] = useState<number | undefined>(undefined);
  const [song, setSong] = useState<number[] | undefined>(undefined);
  const [globalError, setGlobalError] = useState("");

  // Transport/pad controls fire-and-forget (a UI that awaited every pad
  // press before showing feedback would feel laggy) -- but "fire and
  // forget" isn't "silently swallow errors": this still surfaces failures,
  // just without blocking the click.
  function fireAndForget(promise: Promise<unknown>) {
    promise.catch((err) => setGlobalError((err as Error).message));
  }

  async function handleConnect() {
    setConnectionStatus("connecting...");
    try {
      const result = await call<{ midi_in: string; midi_out: string }>("connect");
      setConnected(true);
      setConnectionStatus(`${result.midi_in}`);
    } catch (err) {
      setConnected(false);
      setConnectionStatus(`error: ${(err as Error).message}`);
    }
  }

  function assignmentsForGroup(group: Group): Record<number, PadAssignment> {
    const out: Record<number, PadAssignment> = {};
    for (const [key, assignment] of Object.entries(assignmentsByProject)) {
      const [g, padStr] = key.split(":");
      if (g === group) out[Number(padStr)] = assignment;
    }
    return out;
  }

  return (
    <div className="app">
      <header>
        <h1>EP-133 K.O. II — control surface</h1>
        <span className="connection-status">{connectionStatus}</span>
      </header>

      {globalError && (
        <div className="global-error" onClick={() => setGlobalError("")}>
          {globalError} <span className="dismiss">(dismiss)</span>
        </div>
      )}

      <TransportBar
        connected={connected}
        onConnect={handleConnect}
        onStart={(bpm) => fireAndForget(call("transport_start", { bpm }))}
        onStop={() => fireAndForget(call("transport_stop"))}
        onContinue={(bpm) => fireAndForget(call("transport_continue", { bpm }))}
      />

      <div className="surface">
        <GroupSelector
          selected={selectedGroup}
          onSelect={setSelectedGroup}
          activityByGroup={groupActivity()}
        />
        <PadGrid
          group={selectedGroup}
          assignments={assignmentsForGroup(selectedGroup)}
          isLit={isLit}
          onPadDown={(archivePad) =>
            fireAndForget(call("pad_on", { group: selectedGroup, pad: archivePad, velocity: 100 }))
          }
          onPadUp={(archivePad) => fireAndForget(call("pad_off", { group: selectedGroup, pad: archivePad }))}
        />
      </div>

      <section className="feed-section">
        <h3>Live activity</h3>
        <ActivityFeed events={log} />
      </section>

      <section className="panels">
        <ProjectBrowser
          onAssignmentsLoaded={(_projectNumber, assignments) => setAssignmentsByProject(assignments)}
          onPatternsLoaded={(loadedPatterns, timeSignature) => {
            setPatterns(loadedPatterns);
            setPatternTimeSignature(timeSignature);
          }}
          onScenesLoaded={(loadedScenes, loadedCurrentScene, loadedSong) => {
            setScenes(loadedScenes);
            setCurrentScene(loadedCurrentScene);
            setSong(loadedSong);
          }}
        />
        <SampleBrowser />
        <BackupRestorePanel />
        <PatternBrowser patterns={patterns} timeSignature={patternTimeSignature} />
        <SceneBrowser scenes={scenes} currentScene={currentScene} song={song} />
      </section>
    </div>
  );
}
