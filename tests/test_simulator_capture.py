"""Verify capture targeting and recorder shutdown without touching a simulator."""
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import simulator_capture as simulator


UDID = "12345678-ABCD-4000-8000-0123456789AB"
BUNDLE = "org.example.Demo"
DEVICE = dict(udid=UDID, state="Booted", isAvailable=True)
VIDEO = dict(codec_type="video", codec_name="h264", width=720, height=1280, duration="10.00")


def timeout():
    return subprocess.TimeoutExpired("recordVideo", 10)


class SimulatorCapture(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="capture project ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.out = self.root / "app tour"
        self.device = DEVICE
        self.runtime = "com.apple.CoreSimulator.SimRuntime.iOS-18-0"
        self.container = str(self.root / "Demo.app")
        self.launch = f"{BUNDLE}: 123"
        self.probe = dict(streams=[VIDEO])
        self.recorder = Mock()
        self.recorder.wait.side_effect = [timeout(), 0]
        self.commands = []
        run = patch.object(subprocess, "run", side_effect=self.command)
        record = patch.object(subprocess, "Popen", side_effect=self.record)
        self.run_tool = run.start()
        self.addCleanup(run.stop)
        self.start_recorder = record.start()
        self.addCleanup(record.stop)

    def command(self, args, **kwargs):
        self.assertFalse(kwargs.get("shell"))
        self.assertNotIn("SIMCTL_CHILD_PRIVATE", kwargs["env"])
        self.commands.append(args[0] if args[0] == "ffprobe" else args[2])
        if args[0] == "ffprobe":
            output = json.dumps(self.probe)
        else:
            output = {
                ("xcrun", "simctl", "list", "devices", "booted", "--json"):
                    json.dumps({"devices": {self.runtime: [self.device]}}),
                ("xcrun", "simctl", "get_app_container", UDID, BUNDLE, "app"): self.container,
                ("xcrun", "simctl", "launch", UDID, BUNDLE): self.launch,
            }[tuple(args)]
        return subprocess.CompletedProcess(args, 0, stdout=output, stderr="")

    def record(self, args, **kwargs):
        self.assertFalse(kwargs.get("shell"))
        self.assertTrue(kwargs["start_new_session"])
        self.assertNotIn("SIMCTL_CHILD_PRIVATE", kwargs["env"])
        self.assertEqual(args[:-1], ["xcrun", "simctl", "io", UDID, "recordVideo", "--codec=h264"])
        self.commands.append("recordVideo")
        target = Path(args[-1])
        self.assertIn(self.root, target.resolve().parents)
        target.write_bytes(b"synthetic recording")
        return self.recorder

    def capture(self, udid=UDID, bundle=BUNDLE, seconds=10):
        with redirect_stderr(io.StringIO()):
            return simulator.capture(udid, bundle, seconds, self.out)

    @patch.dict(os.environ, SIMCTL_CHILD_PRIVATE="synthetic")
    def test_explicit_target_graceful_stop_and_private_receipt(self):
        receipt = self.capture(udid=UDID.lower())
        self.assertEqual(self.commands, ["list", "get_app_container", "launch", "recordVideo", "ffprobe"])
        self.assertEqual(self.recorder.method_calls, [
            call.wait(timeout=10), call.send_signal(signal.SIGINT), call.wait(timeout=15)])
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)
        for path in self.out.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        raw = (self.out / "capture.json").read_text(encoding="utf-8")
        self.assertNotIn(UDID, raw.upper())
        self.assertNotIn(str(self.root), raw)
        self.assertEqual(json.loads(raw), receipt)
        self.assertEqual(receipt["bundle"], BUNDLE)
        self.assertEqual(receipt["requestedSeconds"], 10)
        self.assertEqual(receipt["duration"], 10.0)
        self.assertEqual((receipt["width"], receipt["height"]), (720, 1280))
        self.assertEqual(receipt["codec"], "h264")
        self.assertIs(receipt["audio"], False)
        self.assertEqual(receipt["file"], "capture.mp4")
        self.assertEqual((self.out / receipt["file"]).read_bytes(), b"synthetic recording")

    def test_invalid_target_or_duration_before_any_commands(self):
        for options in (dict(udid="booted"), dict(udid=UDID + "0"), dict(bundle="Demo"),
                        dict(bundle="org..Demo"), dict(bundle="org.example/Demo"),
                        dict(seconds=0), dict(seconds=61), dict(seconds=1.5)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.capture(**options)
        self.run_tool.assert_not_called()
        self.start_recorder.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_no_overwrites_or_dangling_links(self):
        self.out.symlink_to("missing", target_is_directory=True)
        with self.assertRaises(FileExistsError):
            self.capture()
        self.assertTrue(self.out.is_symlink())
        self.out.unlink()
        self.out.mkdir()
        path = self.out / "capture.mp4"
        path.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            self.capture()
        self.assertEqual(path.read_bytes(), b"existing")
        self.run_tool.assert_not_called()
        self.start_recorder.assert_not_called()

    def test_no_fallback_to_another_simulator(self):
        for change in (dict(state="Shutdown"), dict(isAvailable=False), dict(udid=UDID[::-1])):
            self.device = dict(DEVICE, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.capture()
        self.device = DEVICE
        self.runtime = "com.apple.CoreSimulator.SimRuntime.tvOS-18-0"
        with self.assertRaises(ValueError):
            self.capture()
        self.assertEqual(self.commands, ["list"] * 4)
        self.start_recorder.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_require_installed_app_and_confirm_launch_before_recording(self):
        self.container = ""
        with self.assertRaises(ValueError):
            self.capture()
        self.assertNotIn("launch", self.commands)
        self.container = str(self.root / "Demo.app")
        self.launch = "org.example.Other: 123"
        with self.assertRaises(ValueError):
            self.capture()
        self.start_recorder.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_preflight_failure_hides_device_diagnostics(self):
        self.run_tool.side_effect = subprocess.CalledProcessError(
            1, ["xcrun", "simctl", "list"], stderr="private device details")
        with self.assertRaises(ValueError) as error:
            self.capture()
        self.assertNotIn("private device details", str(error.exception))
        self.start_recorder.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_incomplete_recordings_are_discarded(self):
        for waits in ([0], [timeout(), 1], [timeout(), timeout(), timeout(), 0]):
            self.recorder.wait.side_effect = waits
            with self.subTest(waits=waits), self.assertRaises(ValueError):
                self.capture()
            self.assertEqual(list(self.root.iterdir()), [])
        self.recorder.terminate.assert_called_once()
        self.recorder.kill.assert_called_once()
        self.assertNotIn("ffprobe", self.commands)

    def test_interrupt_stops_recorder_and_discards_partial_file(self):
        self.recorder.wait.side_effect = [KeyboardInterrupt(), 0]
        with self.assertRaises(KeyboardInterrupt):
            self.capture()
        self.recorder.send_signal.assert_called_once_with(signal.SIGINT)
        self.assertEqual(self.recorder.wait.call_count, 2)
        self.assertNotIn("ffprobe", self.commands)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_reject_invalid_or_audible_recording(self):
        examples = ([], [VIDEO, dict(codec_type="audio")], [dict(VIDEO, duration="nan")],
                    [dict(VIDEO, width=0)], [dict(VIDEO, codec_name="hevc")])
        for streams in examples:
            self.probe = dict(streams=streams)
            self.recorder.wait.side_effect = [timeout(), 0]
            with self.subTest(streams=streams), self.assertRaises(ValueError):
                self.capture()
            self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.commands.count("ffprobe"), len(examples))

    def test_receipt_write_failure_removes_unfinished_export(self):
        link = os.link

        def fail_second_link(source, destination):
            if Path(destination).name == "capture.json":
                raise OSError("No space left")
            return link(source, destination)

        with patch.object(os, "link", side_effect=fail_second_link), self.assertRaises(OSError):
            self.capture()
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
