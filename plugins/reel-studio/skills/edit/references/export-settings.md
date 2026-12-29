# Bitrate, size estimates and export presets

Open **Проект → Экспорт с настройками** for a live estimate. Choose an output
format, resolution, frame rate and target bitrates. The regular one-click export
still uses the project's original size, frame rate and quality settings.

```sh
S="$SKILL_DIR/scripts"
python3 "$S/timeline.py" estimate "my edit.json" --preset reels --start 2 --end 8
python3 "$S/timeline.py" render "my edit.json" --preset reels --start 2 --end 8 --out "reels excerpt"
python3 "$S/timeline.py" render "my edit.json" --format webm --video-kbps 4000 --audio-kbps 128 --out "web preview"
```

| Preset | Canvas | Video kbps | Audio kbps |
| --- | --- | ---: | ---: |
| `reels` | 1080×1920 | 10,000 | 192 |
| `shorts` | 1080×1920 | 12,000 | 192 |
| `tiktok` | 1080×1920 | 8,000 | 160 |
| `youtube` | 1920×1080 | 12,000 | 256 |
| `preview` | Project | 1,800 | 96 |
| `master` | Project | 24,000 | 320 |

These are local starting points. Check framing if the canvas shape changes.
The default is MP4 with H.264 and AAC. WebM uses VP9 and Opus. Explicit
`--size`, `--video-kbps` (100–100000) and `--audio-kbps` (32–320) override
preset values. The project frame rate is preserved unless you supply `--fps`.
All presets use lossy encoding and run locally without uploading anything.

Estimation needs a preset or video target. It multiplies frame-aligned seconds
by the combined target bitrate, excluding audio when the mixer emits no stream.
The CLI reports bytes and the editor uses decimal units. The final size varies
with content, encoder rate control and container overhead. Very short or still
clips can differ substantially. Verify the actual file before relying on a limit.
