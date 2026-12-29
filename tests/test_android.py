"""Offline JVM checks without Gradle, an emulator or the Android SDK."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1] / "native/android"
MAIN = ROOT / "app/src/main"


class AndroidTests(unittest.TestCase):
    def test_application(self):
        manifest = ET.parse(MAIN / "AndroidManifest.xml")
        activity = manifest.find("application/activity")
        attr = "{http://schemas.android.com/apk/res/android}"
        self.assertEqual(activity.get(attr + "name"), ".EditorActivity")
        for path in (MAIN / "res").rglob("*.xml"):
            ET.parse(path)
        for permission in manifest.iter("uses-permission"):
            self.assertEqual(permission.get("{http://schemas.android.com/tools}node"), "remove")

    def test_timeline(self):
        javac, java = shutil.which("javac"), shutil.which("java")
        if not javac or not java or subprocess.run(
            [javac, "-version"], capture_output=True
        ).returncode:
            self.skipTest("JDK unavailable")
        with tempfile.TemporaryDirectory() as output:
            subprocess.run([javac, "-encoding", "UTF-8", "-d", output,
                            MAIN / "java/org/reelstudio/editor/Timeline.java",
                            ROOT / "checks/TimelineTest.java"], check=True)
            subprocess.run([java, "-ea", "-cp", output, "org.reelstudio.editor.TimelineTest"],
                           check=True)


if __name__ == "__main__":
    unittest.main()
