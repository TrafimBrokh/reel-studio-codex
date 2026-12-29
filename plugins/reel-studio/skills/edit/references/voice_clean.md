# Clean dialogue locally

Process a speech stem or a recording before mixing. Use a fresh destination. The source stays intact.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/voice_clean.py" --setup
python3 -B "$S/voice_clean.py" "camera take.mov" -o "clean/take.mov" --engine neural
python3 -B "$S/voice_clean.py" "narration.m4a" -o "clean/narration.wav" --target -18
```

- Optional setup downloads the [standard Xiph RNNoise model in FFmpeg format](https://github.com/richardpl/arnndn-models/tree/0fda24c46d78f0207d820bb970fbe85c1971b39c) from a pinned revision, checks SHA-256 and caches it under `~/.local/share/reel-studio/models/voice/`. No model weights ship with the plugin. Processing runs offline.
- Default `--engine auto` uses neural suppression when both the model and FFmpeg's `arnndn` filter are available. Otherwise it uses `--engine spectral` with adaptive FFT noise reduction and a soft gate. Check the engine in the JSON receipt. Explicit neural mode fails if unavailable.
- The first audio stream becomes 48 kHz mono. WAV is 24-bit PCM. M4A, MOV and MP4 use AAC. For MOV and MP4 the first picture stream is copied without re-encoding. Its codec must fit the container. Other tracks, subtitles and chapters are omitted. Use WAV instead if the video codec is incompatible. When adding the WAV, mute the original sound to avoid doubling.
- A rumble filter, speech presence EQ and compressor precede measured loudness adjustment. The default target is −16 LUFS. Gain increases are capped at 12 dB and a limiter controls peaks. Silence and very short inputs can fall outside loudness measurement. Final loudness can differ from target.
- Compare a quiet phrase, a breath and a loud passage against the original. Suppression can soften quiet consonants or distort background music. Avoid processing a final mix when the isolated dialogue is available.
