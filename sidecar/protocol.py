"""Minimal JSON-RPC 2.0 over stdio, line-delimited.

PROJECT_PLAN.md Phase 3 calls for "JSON-RPC over stdio"; this picks
newline-delimited JSON (one request/response object per line) rather than
LSP-style `Content-Length:` framing -- simpler to implement and debug (every
message is grep-able, curl-with-echo-testable) and sufficient for a local
subprocess with no partial-write/binary-safety concerns. If a future need
for embedded newlines in transport (not in JSON payloads, which never
contain a raw newline) shows up, that's the point to switch framing, not
before.

No device/business logic lives here -- this module only knows how to read
one request, call a handler, and write one response. See methods.py for the
actual RPC surface.
"""
from __future__ import annotations

import json
import threading

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class RpcError(Exception):
    """Raise from a method handler to return a specific JSON-RPC error code
    instead of the generic -32603 internal-error catch-all."""

    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _error_response(request_id, code, message, data=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def handle_line(line, methods):
    """Parse one JSON-RPC request line, dispatch to `methods`, return the
    response dict (or None for a notification -- a request with no "id",
    which per spec gets no response at all)."""
    request_id = None
    try:
        request = json.loads(line)
    except json.JSONDecodeError as exc:
        return _error_response(None, PARSE_ERROR, f"invalid JSON: {exc}")

    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or "method" not in request:
        return _error_response(request.get("id") if isinstance(request, dict) else None,
                                INVALID_REQUEST, "not a valid JSON-RPC 2.0 request object")

    request_id = request.get("id")
    method_name = request["method"]
    params = request.get("params", {})
    is_notification = "id" not in request

    handler = methods.get(method_name)
    if handler is None:
        if is_notification:
            return None
        return _error_response(request_id, METHOD_NOT_FOUND, f"unknown method {method_name!r}")

    try:
        result = handler(**params) if isinstance(params, dict) else handler(*params)
    except RpcError as exc:
        if is_notification:
            return None
        return _error_response(request_id, exc.code, exc.message, exc.data)
    except TypeError as exc:
        if is_notification:
            return None
        return _error_response(request_id, INVALID_PARAMS, str(exc))
    except Exception as exc:  # noqa: BLE001 - never let a handler crash the sidecar process
        if is_notification:
            return None
        return _error_response(request_id, INTERNAL_ERROR, f"{type(exc).__name__}: {exc}")

    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


class Notifier:
    """Thread-safe pusher for unsolicited JSON-RPC notifications (a message
    with no "id" -- server-to-client, the direction request/response alone
    doesn't cover). Shares a lock with serve()'s own response writes so a
    background thread pushing notifications (e.g. live device events) can
    never interleave a partial line with a request/response write and
    corrupt the line-delimited framing."""

    def __init__(self, out_stream, lock):
        self._out_stream = out_stream
        self._lock = lock

    def notify(self, method, params=None):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        with self._lock:
            self._out_stream.write(json.dumps(message) + "\n")
            self._out_stream.flush()


def serve(methods, in_stream, out_stream, lock=None):
    """Block reading one JSON-RPC request per line from in_stream until EOF,
    dispatching to `methods` (a name -> callable dict) and writing one
    response line per non-notification request to out_stream (flushed
    immediately -- a subprocess pipe is not line-buffered by default on all
    platforms, and the client is presumably blocked waiting for this line).

    `lock` should be the same lock passed to any `Notifier` sharing this
    out_stream from another thread -- see that class's docstring. A fresh
    lock is created if the caller has no notifier and doesn't care."""
    lock = lock or threading.Lock()
    for line in in_stream:
        line = line.strip()
        if not line:
            continue
        response = handle_line(line, methods)
        if response is not None:
            with lock:
                out_stream.write(json.dumps(response) + "\n")
                out_stream.flush()
