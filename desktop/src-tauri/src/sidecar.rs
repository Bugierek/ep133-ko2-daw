//! Spawns the Python sidecar (`python3 -m sidecar`, see ../../sidecar/) and
//! bridges its line-delimited JSON-RPC 2.0 stdio protocol (sidecar/protocol.py)
//! to Tauri: `rpc_call` (a Tauri command) sends one request and awaits its
//! response by id; anything the sidecar writes with no matching pending id
//! (a notification -- see docs/control-surface-design.md's "Live data flow")
//! is forwarded to the frontend as a `device-event` Tauri event instead.
//!
//! Dev-mode only for now: locates the sidecar via CARGO_MANIFEST_DIR-relative
//! paths (this crate lives at <project_root>/desktop/src-tauri), not a
//! bundled binary. Packaging the sidecar as a proper Tauri sidecar binary
//! (PyInstaller or similar) is a later, separate step -- see
//! `sidecar_python_and_cwd` for exactly where that would plug in.
//!
//! Two-phase startup on purpose (see `spawn_child` / `start_reader`): the
//! reader thread looks up `SidecarState` via `app.state::<SidecarState>()`,
//! which panics if that type isn't `app.manage()`-registered yet. Splitting
//! spawn (build the state) from starting the reader (needs the state
//! already registered) avoids a startup race where a fast sidecar response
//! could arrive before `app.manage()` has run.

use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicI64, Ordering};
use std::sync::mpsc;
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, Manager};

pub struct SidecarState {
    stdin: Mutex<std::process::ChildStdin>,
    pending: Mutex<HashMap<i64, mpsc::Sender<Value>>>,
    next_id: AtomicI64,
    _child: Mutex<Child>,
}

/// Project root is two levels up from this crate's manifest dir
/// (<root>/desktop/src-tauri -> <root>). Prefers the project's own .venv
/// interpreter (matches every other Python entry point in this repo) and
/// falls back to a bare `python3` on PATH if the venv isn't there.
fn sidecar_python_and_cwd() -> (PathBuf, PathBuf) {
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let project_root = manifest_dir
        .parent()
        .expect("src-tauri has a parent")
        .parent()
        .expect("desktop has a parent")
        .to_path_buf();
    let venv_python = project_root.join(".venv").join("bin").join("python3");
    let python = if venv_python.exists() {
        venv_python
    } else {
        PathBuf::from("python3")
    };
    (python, project_root)
}

/// Phase 1: spawn the process, build the state. Caller must `app.manage()`
/// this before calling `start_reader` -- see module docs.
pub fn spawn_child() -> (SidecarState, ChildStdout) {
    let (python, cwd) = sidecar_python_and_cwd();
    let mut child = Command::new(&python)
        .args(["-m", "sidecar"])
        .current_dir(&cwd)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap_or_else(|e| {
            panic!(
                "failed to spawn sidecar ({} -m sidecar in {}): {e}",
                python.display(),
                cwd.display()
            )
        });

    let stdin = child.stdin.take().expect("sidecar stdin piped");
    let stdout = child.stdout.take().expect("sidecar stdout piped");
    let stderr = child.stderr.take().expect("sidecar stderr piped");

    std::thread::spawn(move || {
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            eprintln!("[sidecar stderr] {line}");
        }
    });

    let state = SidecarState {
        stdin: Mutex::new(stdin),
        pending: Mutex::new(HashMap::new()),
        next_id: AtomicI64::new(1),
        _child: Mutex::new(child),
    };
    (state, stdout)
}

/// Phase 2: start reading responses/notifications. Call only after
/// `app.manage(state)` has already run for the state `spawn_child` returned.
pub fn start_reader(app: AppHandle, stdout: ChildStdout) {
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let Ok(parsed) = serde_json::from_str::<Value>(&line) else {
                eprintln!("[sidecar] non-JSON line: {line}");
                continue;
            };
            let id = parsed.get("id").and_then(Value::as_i64);
            let state = app.state::<SidecarState>();
            let sender = id.and_then(|id| state.pending.lock().expect("pending lock").remove(&id));
            match sender {
                Some(sender) => {
                    let _ = sender.send(parsed);
                }
                None => {
                    // No pending request waiting on this id (or no id at
                    // all) -- a notification. Forward to the frontend.
                    let _ = app.emit("device-event", parsed);
                }
            }
        }
    });
}

#[tauri::command]
pub fn rpc_call(
    state: tauri::State<SidecarState>,
    method: String,
    params: Option<Value>,
) -> Result<Value, String> {
    let id = state.next_id.fetch_add(1, Ordering::SeqCst);
    let (tx, rx) = mpsc::channel();
    state.pending.lock().map_err(|e| e.to_string())?.insert(id, tx);

    let request = json!({
        "jsonrpc": "2.0",
        "id": id,
        "method": &method,
        "params": params.unwrap_or_else(|| json!({})),
    });
    {
        let mut stdin = state.stdin.lock().map_err(|e| e.to_string())?;
        writeln!(stdin, "{}", request).map_err(|e| e.to_string())?;
        stdin.flush().map_err(|e| e.to_string())?;
    }

    // Blocking recv with a generous timeout -- device I/O (sample reads,
    // project writes) genuinely takes multiple seconds; see
    // live-deployment.md's measured interruption windows. This runs inside
    // Tauri's command executor thread pool, not the UI thread, so blocking
    // here doesn't freeze the window.
    let response = rx
        .recv_timeout(std::time::Duration::from_secs(60))
        .map_err(|_| {
            state.pending.lock().ok().map(|mut p| p.remove(&id));
            format!("sidecar did not respond to {method:?} within 60s")
        })?;

    if let Some(error) = response.get("error") {
        return Err(error.to_string());
    }
    Ok(response.get("result").cloned().unwrap_or(Value::Null))
}
