"""Check the iPhone Share extension contract and exercise real item providers offline."""

from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import tempfile
import unittest


IOS = Path(__file__).resolve().parents[1] / 'native' / 'ios'


class ShareExtensionTest(unittest.TestCase):
    def test_share_configuration(self):
        extension = plistlib.loads((IOS / 'ShareInfo.plist').read_bytes())['NSExtension']
        self.assertEqual(extension['NSExtensionPointIdentifier'], 'com.apple.share-services')
        self.assertEqual(extension['NSExtensionPrincipalClass'], '$(PRODUCT_MODULE_NAME).ShareViewController')
        rule = extension['NSExtensionAttributes']['NSExtensionActivationRule']
        self.assertEqual(rule['NSExtensionActivationSupportsMovieWithMaxCount'], 1)
        self.assertEqual(rule['NSExtensionActivationSupportsWebURLWithMaxCount'], 1)
        self.assertTrue(rule['NSExtensionActivationSupportsText'])
        groups = plistlib.loads((IOS / 'Share.entitlements').read_bytes())
        self.assertEqual(groups['com.apple.security.application-groups'], ['group.$(REEL_BASE_ID)'])
        project = (IOS / 'ReelStudio.xcodeproj/project.pbxproj').read_text()
        self.assertEqual(project.count('CODE_SIGN_ENTITLEMENTS = Share.entitlements;'), 4)
        self.assertIn('PRODUCT_BUNDLE_IDENTIFIER = "$(REEL_BASE_ID).share";', project)

    @unittest.skipUnless(platform.system() == 'Darwin' and int(platform.mac_ver()[0].split('.')[0]) >= 15
                         and all(shutil.which(x) for x in ('swiftc', 'ffmpeg')),
                         'macOS 15+, Swift and FFmpeg required')
    def test_receive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            runner = root / 'check'
            subprocess.run(['swiftc', '-j', '1', '-target', platform.machine() + '-apple-macos15.0',
                            IOS / 'ReferenceKit/ReferenceLibrary.swift', IOS / 'ShareExtension/Receive.swift',
                            IOS / 'Checks/CheckShare.swift', '-o', runner], check=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=green:s=160x90:r=30:d=0.25',
                            '-threads', '1', '-c:v', 'libx264', root / 'sample clip.mp4'], check=True)
            subprocess.run([runner, root], check=True, timeout=60, cwd=root)


if __name__ == '__main__':
    unittest.main()
