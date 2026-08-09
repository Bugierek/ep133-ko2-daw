// Request/response bridge to the Python sidecar via Tauri's `rpc_call`
// command (src-tauri/src/sidecar.rs). One function, `call`, mirroring
// scripts/rpc_test_client.py's RpcClient on the Python side -- same shape,
// same job, different language.
import { invoke } from "@tauri-apps/api/core";

export class RpcCallError extends Error {}

export function useSidecar() {
  async function call<T = unknown>(method: string, params?: Record<string, unknown>): Promise<T> {
    try {
      return (await invoke("rpc_call", { method, params: params ?? {} })) as T;
    } catch (err) {
      // Rust's rpc_call returns Err(String) on RPC errors or transport
      // failures; Tauri surfaces that as the rejection value directly.
      throw new RpcCallError(typeof err === "string" ? err : JSON.stringify(err));
    }
  }

  return { call };
}
