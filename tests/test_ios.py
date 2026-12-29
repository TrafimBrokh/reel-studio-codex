"""Render synthetic media with the same Swift code that runs in the iPhone app."""

import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest


IOS = Path(__file__).resolve().parents[1] / 'native' / 'ios'


@unittest.skipUnless(platform.system() == 'Darwin' and int(platform.mac_ver()[0].split('.')[0]) >= 15
                     and all(shutil.which(x) for x in ('swiftc', 'ffmpeg', 'ffprobe')),
                     'macOS 15+, Swift and FFmpeg required')
class NativeMovieTest(unittest.TestCase):
    def test_export(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            runner = root / 'check'
            sources = [IOS / 'ReelStudio' / (name + '.swift') for name in ('Timeline', 'Frames', 'Movie', 'Look', 'AudioLayer', 'Title', 'CaptionSource')]
            subprocess.run(['swiftc', '-j', '2', '-target', platform.machine() + '-apple-macos15.0',
                            *sources, IOS / 'Checks/CheckMovie.swift', '-o', runner], check=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=320x180:r=30:d=1',
                            '-f', 'lavfi', '-i', 'anullsrc=d=1', '-threads', '1', '-c:v', 'libx264',
                            '-c:a', 'aac', root / 'test movie.mp4'], check=True)
            subprocess.run([runner, root], check=True, timeout=90)
            output = root / 'result.mp4'
            probe = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-of', 'json',
                                                       '-show_streams', output]))
            video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
            self.assertTrue(any(s['codec_type'] == 'audio' for s in probe['streams']))
            self.assertEqual((video['width'], video['height']), (1080, 1080))
            self.assertAlmostEqual(float(video['duration']), 0.8, delta=0.04)

            def pixel(second, origin="40:40"):
                return subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', second, '-i', output,
                                                '-frames:v', '1', '-vf', f'crop=8:8:{origin},scale=1:1',
                                                '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])

            self.assertGreater(pixel('0.2')[0], 200)  # filled canvas
            self.assertLess(pixel('0.2', '540:540')[0], 20)  # masked centre
            self.assertLess(pixel('0.6')[0], 20)  # letterboxed
            centre = subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', '0.6', '-i', output,
                                              '-frames:v', '1', '-vf', 'crop=640:140:220:470',
                                              '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
            self.assertGreater(max(centre[1::3]), 200)  # white letters on red
            self.assertLess(min(centre[0::3]), 100)  # title background


if __name__ == '__main__':
    unittest.main()
