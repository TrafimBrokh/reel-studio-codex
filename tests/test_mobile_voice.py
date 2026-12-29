"""Read the mobile voice file using the desktop WAV reader."""
import io
from pathlib import Path
import shutil
import struct
import subprocess
import unittest
import wave


@unittest.skipUnless(shutil.which("node"), "Node.js for mobile logic")
class VoiceTests(unittest.TestCase):
    def test_recorded_wav(self):
        data = subprocess.run(["node", "--input-type=module", "-e", r"""
            import {voiceFile} from './voice.mjs';
            if (!globalThis.File) globalThis.File = (await import('node:buffer')).File;
            const audio = {length:5, sampleRate:48000, getChannelData:() => [-1.5,-.5,0,.5,1.5]};
            process.stdout.write(new Uint8Array(await voiceFile(audio).arrayBuffer()));
        """], cwd=Path(__file__).resolve().parents[1] / "mobile", check=True, stdout=subprocess.PIPE,
            timeout=15).stdout
        with wave.open(io.BytesIO(data), 'rb') as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 48000))
            self.assertEqual(struct.unpack('<5h', wav.readframes(5)), (-32768, -16384, 0, 16383, 32767))
