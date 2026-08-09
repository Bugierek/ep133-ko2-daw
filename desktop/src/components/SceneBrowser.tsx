import { GROUPS } from "../lib/deviceLayout";
import type { Scene } from "../lib/project";

interface Props {
  scenes: Scene[];
  currentScene?: number; // 1-based cursor -- trailer byte 3, see project-format.md's scenes member
  song?: number[]; // 1-based scene numbers in song-list order
}

export function SceneBrowser({ scenes, currentScene, song }: Props) {
  if (scenes.length === 0) {
    return (
      <div className="panel scene-browser">
        <h3>Scenes</h3>
        <div className="status">no scenes -- read a project first</div>
      </div>
    );
  }

  return (
    <div className="panel scene-browser">
      <h3>Scenes</h3>
      <p className="scene-caveat">
        External MIDI start plays the cursor scene (marked below), looped -- the song list is
        <strong> not</strong> followed by external transport, only on-device SONG-mode UI.
      </p>
      <div className="scene-table">
        <div className="scene-row scene-header">
          <span className="scene-num">#</span>
          {GROUPS.map((g) => (
            <span key={g} className="scene-group">
              {g}
            </span>
          ))}
          <span className="scene-sig">Sig</span>
        </div>
        {scenes.map((scene, i) => {
          const sceneNumber = i + 1;
          const isCursor = sceneNumber === currentScene;
          return (
            <div key={i} className={`scene-row ${isCursor ? "cursor" : ""}`}>
              <span className="scene-num">
                {sceneNumber}
                {isCursor && <span className="cursor-marker"> ▶</span>}
              </span>
              {scene.groupPatterns.map((patternIndex, gi) => (
                <span key={gi} className="scene-group">
                  {patternIndex || "–"}
                </span>
              ))}
              <span className="scene-sig">
                {scene.timeSignature[0]}/{scene.timeSignature[1]}
              </span>
            </div>
          );
        })}
      </div>
      {song && song.length > 0 && (
        <div className="song-list">
          <span className="song-label">Song:</span>
          {song.map((sceneNumber, i) => (
            <span key={i} className="song-entry">
              {sceneNumber}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
