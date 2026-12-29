"""Check the Android share contract and exercise reference storage on a local JVM."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1] / "native/android"
MAIN = ROOT / "app/src/main"


class AndroidShareTests(unittest.TestCase):
    def test_share_contract(self):
        manifest = ET.parse(MAIN / "AndroidManifest.xml")
        attr = "{http://schemas.android.com/apk/res/android}"
        receiver = next(activity for activity in manifest.iter("activity")
                        if activity.get(attr + "name") == ".ShareActivity")
        self.assertEqual(receiver.get(attr + "exported"), "true")
        share = receiver.find("intent-filter")
        self.assertEqual(share.find("action").get(attr + "name"), "android.intent.action.SEND")
        self.assertEqual(share.find("category").get(attr + "name"), "android.intent.category.DEFAULT")
        self.assertEqual({data.get(attr + "mimeType") for data in share.iter("data")},
                         {"text/plain", "video/*"})

    def test_references(self):
        javac, java = shutil.which("javac"), shutil.which("java")
        if not javac or not java or subprocess.run(
            [javac, "-version"], capture_output=True
        ).returncode:
            self.skipTest("JDK unavailable")
        with tempfile.TemporaryDirectory() as output:
            subprocess.run([javac, "-encoding", "UTF-8", "-d", output,
                            MAIN / "java/org/reelstudio/editor/ReferenceShelf.java",
                            ROOT / "checks/ReferenceShelfTest.java"], check=True)
            subprocess.run([java, "-ea", "-cp", output,
                            "org.reelstudio.editor.ReferenceShelfTest", output], check=True)


if __name__ == "__main__":
    unittest.main()
