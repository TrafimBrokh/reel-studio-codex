"""Offline level measurements on synthetic flat-colour exports and calibration tones."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import verify_recut_audio


class VerifyRecutAudio(unittest.TestCase):
    def test_local_volume_evidence_requires_comparable_audible_exports(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)

        def export(name, gain, size="160x240"):
            target = root / (name + ".mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=s={size}:r=24:d=1",
                            "-f", "lavfi", "-i", "sine=frequency=400:sample_rate=48000:duration=1",
                            "-af", f"volume={gain}", "-c:a", "aac", "-c:v", "libx264",
                            "-threads", "1", target], check=True)
            return target

        before = export("before", 1)
        after = export("after", .5)
        clip = dict(id="voice", kind="audio", at=0, duration=1, volume=1)
        original = dict(width=160, height=240, fps=24, clips=[clip])
        revised = dict(original, clips=[dict(clip, volume=.5)])
        previous = dict(duration=1, export=dict(width=160, height=240, fps=24),
                        fixes=[dict(id="level", start=.25, end=.75)])
        edit = dict(fix="level", op="volume", clip="voice", value=.5)

        def measure(source, result, operation=edit):
            return verify_recut_audio.measure(source, result, dict(edits=[operation]),
                                              previous, original, revised)

        evidence = measure(before, after)["level"]
        self.assertEqual(evidence["code"], "audio_levels")
        self.assertEqual((evidence["start"], evidence["end"]), (.25, .75))
        drop = evidence["before"]["meanDbfs"] - evidence["after"]["meanDbfs"]
        self.assertAlmostEqual(drop, 6.02, delta=.5)
        self.assertEqual(measure(None, after), {})
        self.assertEqual(measure(before, before), {})
        self.assertEqual(measure(before, after, dict(edit, op="scale")), {})
        self.assertEqual(measure(before, export("muted", 0)), {})
        with self.assertRaises(ValueError):
            measure(root / "playlist.txt", after)
        with self.assertRaises(ValueError):
            measure(before, export("unrelated", .5, "240x160"))


if __name__ == "__main__":
    unittest.main()
