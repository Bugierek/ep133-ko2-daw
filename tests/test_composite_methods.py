"""Tests for sidecar/methods.py's composite operations (backup_project,
restore_ppak) -- these compose read_project/read_sound/upload_sound/
write_project, which each individually have their own tests (and, for
write_project/upload_sound/backup_project, hardware verification), but the
*composition* itself (order of operations, occupied-slot handling, error
propagation) was previously only exercised live. Mocks core.device and
core.live_midi so this runs with no device, no subprocess, no epsysex.
"""
import base64
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))  # restore_ppak imports this at call time

from core import live_midi as lm  # noqa: E402
from core import pak  # noqa: E402
from sidecar import methods  # noqa: E402
from sidecar.protocol import RpcError  # noqa: E402

FAKE_PROJECT_DOC = {
    "pads": [
        {"group": "A", "pad": 7, "slot": 5},
        {"group": "A", "pad": 8, "slot": 8},
        {"group": "B", "pad": 7, "slot": 0},  # unassigned, must not be treated as a referenced slot
    ],
    "baseArchiveBase64": base64.b64encode(b"fake tar bytes").decode("ascii"),
}


class CompositeMethodTest(unittest.TestCase):
    def setUp(self):
        # live_midi.is_playing() gates every FILE-protocol method (including
        # the composites) -- make sure no earlier test left it True.
        lm._transport_running = False
        lm._device_clock_running = False

    def test_restore_ppak_refuses_while_playing(self):
        """Regression test: restore_ppak originally had no _refuse_if_playing()
        of its own, relying entirely on upload_sound/write_project's internal
        checks -- but its own occupied-slot lookup (client.list_sounds())
        runs before either of those and bypassed the guard completely. If
        this test used a real device, that call alone could wedge it while
        playing, before ever reaching a guarded call. Uses an obviously
        nonexistent path -- if the guard didn't fire first, this would raise
        a file-not-found error instead of the expected RpcError, which is
        exactly the kind of thing this test is here to catch."""
        lm._transport_running = True
        with self.assertRaises(RpcError) as ctx:
            methods.restore_ppak("/nonexistent/path.ppak", 9, "WRITE PROJECT 9")
        self.assertIn("transport is running", ctx.exception.message)

    def test_backup_project_refuses_while_playing(self):
        lm._transport_running = True
        with self.assertRaises(RpcError) as ctx:
            methods.backup_project(9)
        self.assertIn("transport is running", ctx.exception.message)

    @patch("core.device.read_sound")
    @patch("core.device.read_project")
    def test_backup_project_reads_every_referenced_slot_and_builds_a_valid_ppak(
        self, mock_read_project, mock_read_sound,
    ):
        mock_read_project.return_value = {"project": FAKE_PROJECT_DOC, "size": 999}

        def fake_read_sound(slot, **kwargs):
            return {
                "pcm_bytes": f"pcm-for-slot-{slot}".encode(),
                "meta": {"name": f"raw{slot}"},
                "metadata": {"name": f"sample{slot}", "samplerate": 46875, "channels": 1},
            }
        mock_read_sound.side_effect = fake_read_sound

        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            out_path = str(Path(tmp) / "test.ppak")
            result = methods.backup_project(9, out_path=out_path)

            self.assertEqual(result["sampleCount"], 2)  # slots 5 and 8, not the unassigned 0
            self.assertEqual(mock_read_sound.call_count, 2)
            called_slots = {call.args[0] for call in mock_read_sound.call_args_list}
            self.assertEqual(called_slots, {5, 8})

            with zipfile.ZipFile(out_path) as zf:
                names = zf.namelist()
                self.assertIn("/projects/P09.tar", names)
                self.assertIn("/sounds/005 sample5.wav", names)
                self.assertIn("/sounds/008 sample8.wav", names)
                self.assertEqual(zf.read("/projects/P09.tar"), b"fake tar bytes")

    @patch("core.device._client")
    def test_restore_ppak_uploads_samples_before_writing_project(self, mock_client_factory):
        mock_client = MagicMock()
        mock_client.list_sounds.return_value = []  # nothing occupied
        mock_client.write_project_archive_and_reload.return_value = {"activeProjectFid": 11000}
        mock_client_factory.return_value = mock_client

        call_order = []
        mock_client.upload_sound.side_effect = lambda *a, **k: call_order.append("upload") or {"slot": a[0], "bytes": 0}
        mock_client.write_project_archive_and_reload.side_effect = (
            lambda *a, **k: call_order.append("write") or {"activeProjectFid": 11000}
        )

        ppak_bytes = pak.build_ppak(
            9, b"restored tar bytes",
            [{"slot": 42, "name": "kick", "pcm_bytes": b"\x01\x02\x03\x04", "samplerate": 46875, "channels": 1}],
        )
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            ppak_path = Path(tmp) / "restore.ppak"
            ppak_path.write_bytes(ppak_bytes)

            result = methods.restore_ppak(str(ppak_path), 9, "WRITE PROJECT 9")

        self.assertEqual(result["uploadedSlots"], [42])
        self.assertEqual(call_order, ["upload", "write"])  # samples before project, see docstring
        mock_client.write_project_archive_and_reload.assert_called_once()
        written_tar = mock_client.write_project_archive_and_reload.call_args[0][1]
        self.assertEqual(written_tar, b"restored tar bytes")

    @patch("core.device._client")
    def test_restore_ppak_skips_occupied_slots_by_default(self, mock_client_factory):
        mock_client = MagicMock()
        mock_client.list_sounds.return_value = [{"id": 42, "name": "existing", "size": 100}]
        mock_client_factory.return_value = mock_client

        ppak_bytes = pak.build_ppak(
            9, b"tar",
            [{"slot": 42, "name": "kick", "pcm_bytes": b"\x01\x02", "samplerate": 46875, "channels": 1}],
        )
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            ppak_path = Path(tmp) / "restore.ppak"
            ppak_path.write_bytes(ppak_bytes)
            result = methods.restore_ppak(str(ppak_path), 9, "WRITE PROJECT 9")

        self.assertEqual(result["uploadedSlots"], [])
        mock_client.upload_sound.assert_not_called()
        mock_client.write_project_archive_and_reload.assert_called_once()  # project still written

    def test_restore_ppak_missing_project_entry_raises_before_any_upload(self):
        buffer_bytes = pak.build_ppak(9, b"tar", [])
        import io
        with zipfile.ZipFile(io.BytesIO(buffer_bytes)) as src:
            names = [n for n in src.namelist() if n != "/projects/P09.tar"]
            rebuilt = io.BytesIO()
            with zipfile.ZipFile(rebuilt, "w") as dst:
                for name in names:
                    dst.writestr(name, src.read(name))

        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            ppak_path = Path(tmp) / "broken.ppak"
            ppak_path.write_bytes(rebuilt.getvalue())
            with self.assertRaises(RpcError) as ctx:
                methods.restore_ppak(str(ppak_path), 9, "WRITE PROJECT 9")
            self.assertIn("no /projects/*.tar entry", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
