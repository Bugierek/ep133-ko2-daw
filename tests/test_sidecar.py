"""Tests for the JSON-RPC sidecar (PROJECT_PLAN.md Phase 3).

Two layers: protocol.py's framing/dispatch is tested directly with fake
in-process methods (no subprocess, no device, no epsysex needed) --  then a
real subprocess test spawns `python3 -m sidecar` and exercises `compile`
through the actual standalone test client, which is Phase 3's stated
acceptance test ("every method works via the standalone test client").
`identity`/`read_project`/`list_sounds` are NOT subprocess-tested here --
they need real hardware, which this suite must never touch unattended.
"""
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
REFERENCE_REPO = ROOT / "references" / "repos" / "ep-series-sysex"

from sidecar import protocol  # noqa: E402

try:
    sys.path.insert(0, str(REFERENCE_REPO))
    from epsysex import compile as _epcompile  # noqa: F401,E402
    HAVE_EPSYSEX = True
except ImportError:
    HAVE_EPSYSEX = False


class ProtocolFramingTest(unittest.TestCase):
    def setUp(self):
        self.methods = {
            "add": lambda a, b: a + b,
            "boom": self._boom,
            "custom_error": self._custom_error,
        }

    @staticmethod
    def _boom():
        raise ValueError("kaboom")

    @staticmethod
    def _custom_error():
        raise protocol.RpcError(protocol.INVALID_PARAMS, "bad params on purpose", data={"hint": "test"})

    def test_successful_call(self):
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "add", "params": {"a": 2, "b": 3}})
        response = protocol.handle_line(request, self.methods)
        self.assertEqual(response, {"jsonrpc": "2.0", "id": 1, "result": 5})

    def test_positional_params(self):
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "add", "params": [2, 3]})
        response = protocol.handle_line(request, self.methods)
        self.assertEqual(response["result"], 5)

    def test_invalid_json_is_parse_error(self):
        response = protocol.handle_line("not json{{{", self.methods)
        self.assertEqual(response["error"]["code"], protocol.PARSE_ERROR)

    def test_missing_jsonrpc_field_is_invalid_request(self):
        request = json.dumps({"id": 1, "method": "add", "params": {"a": 1, "b": 1}})
        response = protocol.handle_line(request, self.methods)
        self.assertEqual(response["error"]["code"], protocol.INVALID_REQUEST)

    def test_unknown_method(self):
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "nope", "params": {}})
        response = protocol.handle_line(request, self.methods)
        self.assertEqual(response["error"]["code"], protocol.METHOD_NOT_FOUND)

    def test_notification_gets_no_response_even_on_unknown_method(self):
        request = json.dumps({"jsonrpc": "2.0", "method": "nope", "params": {}})
        self.assertIsNone(protocol.handle_line(request, self.methods))

    def test_notification_gets_no_response_on_success(self):
        request = json.dumps({"jsonrpc": "2.0", "method": "add", "params": {"a": 1, "b": 1}})
        self.assertIsNone(protocol.handle_line(request, self.methods))

    def test_handler_exception_becomes_internal_error_not_a_crash(self):
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "boom", "params": {}})
        response = protocol.handle_line(request, self.methods)
        self.assertEqual(response["error"]["code"], protocol.INTERNAL_ERROR)
        self.assertIn("kaboom", response["error"]["message"])

    def test_rpc_error_preserves_code_and_data(self):
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "custom_error", "params": {}})
        response = protocol.handle_line(request, self.methods)
        self.assertEqual(response["error"]["code"], protocol.INVALID_PARAMS)
        self.assertEqual(response["error"]["data"], {"hint": "test"})

    def test_bad_params_shape_is_invalid_params_not_internal_error(self):
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "add", "params": {"a": 1}})  # missing b
        response = protocol.handle_line(request, self.methods)
        self.assertEqual(response["error"]["code"], protocol.INVALID_PARAMS)

    def test_serve_processes_multiple_lines_and_skips_blanks(self):
        lines = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "add", "params": {"a": 1, "b": 1}}),
            "",
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "add", "params": {"a": 2, "b": 2}}),
        ]) + "\n"
        out = io.StringIO()
        protocol.serve(self.methods, io.StringIO(lines), out)
        responses = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r["result"] for r in responses], [2, 4])


@unittest.skipUnless(HAVE_EPSYSEX, "reference repo not cloned — run scripts/fetch-references.sh")
class SidecarSubprocessTest(unittest.TestCase):
    """Real subprocess, real stdio pipes -- but only ever calling the pure
    `compile` method, never anything that touches a device."""

    def test_compile_via_standalone_client_matches_direct_compile(self):
        from rpc_test_client import RpcClient  # noqa: E402 - sys.path set up above

        process = subprocess.Popen(
            [sys.executable, "-m", "sidecar"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            client = RpcClient(process)
            doc = json.loads((ROOT / "examples" / "one-pattern.json").read_text())
            result = client.call("compile", doc=doc)
        finally:
            process.stdin.close()
            process.terminate()
            process.wait(timeout=2)

        import base64
        tar_bytes = base64.b64decode(result["tarBase64"])
        self.assertEqual(result["sizeBytes"], len(tar_bytes))
        direct = _epcompile.compile_project(doc)
        self.assertEqual(tar_bytes, direct)  # sidecar's compile is byte-identical to calling epsysex directly

    def test_compile_error_surfaces_as_rpc_error_not_a_hang(self):
        """epsysex's compiler is deliberately lenient about missing sections
        (an all-defaults doc compiles fine -- verified separately), so this
        needs input that's genuinely invalid, not just sparse: a scene with
        a partial-zero group-pattern reference, which project-format.md's
        safety invariant 4 says every real device rejects with a debug loop."""
        from rpc_test_client import RpcClient  # noqa: E402

        process = subprocess.Popen(
            [sys.executable, "-m", "sidecar"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            client = RpcClient(process)
            bad_doc = {"schema": "ep.project.v1", "scenes": [{"groupPatterns": [5, 0, 0, 0]}]}
            with self.assertRaises(RuntimeError) as ctx:
                client.call("compile", doc=bad_doc)
            self.assertIn("compile failed", str(ctx.exception))
        finally:
            process.stdin.close()
            process.terminate()
            process.wait(timeout=2)

    def test_write_project_rejects_wrong_acknowledgement_before_touching_device(self):
        """write_project's acknowledge-string check runs before any device
        connection is attempted -- confirmed by the fact this test passes
        with no EP-133 connected at all. Real device I/O (and the
        active-slot guard beyond the acknowledge string) is NOT covered
        here; that needs actual hardware and a human watching, which this
        test suite must never assume it has."""
        from rpc_test_client import RpcClient  # noqa: E402

        process = subprocess.Popen(
            [sys.executable, "-m", "sidecar"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            client = RpcClient(process)
            with self.assertRaises(RuntimeError) as ctx:
                client.call("write_project", project_number=9, tar_base64="", acknowledge="nope")
            self.assertIn("acknowledge must be exactly", str(ctx.exception))
        finally:
            process.stdin.close()
            process.terminate()
            process.wait(timeout=2)

    def test_upload_sound_rejects_wrong_acknowledgement_before_touching_device(self):
        from rpc_test_client import RpcClient  # noqa: E402

        process = subprocess.Popen(
            [sys.executable, "-m", "sidecar"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            client = RpcClient(process)
            with self.assertRaises(RuntimeError) as ctx:
                client.call("upload_sound", slot=999, pcm_base64="", acknowledge="nope")
            self.assertIn("acknowledge must be exactly", str(ctx.exception))
        finally:
            process.stdin.close()
            process.terminate()
            process.wait(timeout=2)

    def test_delete_sound_rejects_wrong_acknowledgement_before_touching_device(self):
        from rpc_test_client import RpcClient  # noqa: E402

        process = subprocess.Popen(
            [sys.executable, "-m", "sidecar"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            client = RpcClient(process)
            with self.assertRaises(RuntimeError) as ctx:
                client.call("delete_sound", slot=999, acknowledge="nope")
            self.assertIn("acknowledge must be exactly", str(ctx.exception))
        finally:
            process.stdin.close()
            process.terminate()
            process.wait(timeout=2)

    def test_compile_is_lenient_about_missing_sections(self):
        """Documents the compiler's actual behavior (easy to assume the
        opposite): a doc with only 'schema' set still compiles -- the device
        accepts far less than it emits, per project-format.md's
        canonicalization rules."""
        from rpc_test_client import RpcClient  # noqa: E402

        process = subprocess.Popen(
            [sys.executable, "-m", "sidecar"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            client = RpcClient(process)
            result = client.call("compile", doc={"schema": "ep.project.v1"})
            self.assertGreater(result["sizeBytes"], 0)
        finally:
            process.stdin.close()
            process.terminate()
            process.wait(timeout=2)


if __name__ == "__main__":
    unittest.main()
