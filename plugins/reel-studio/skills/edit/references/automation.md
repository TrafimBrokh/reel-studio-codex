# Clip volume and effect keyframes

In the desktop editor select an audio clip, video or image. Open **Монтаж → Ключи громкости и эффектов**. Choose a parameter, enter a time in seconds from the clip start and a percentage, then add a key. Click an existing key to seek, update or remove just that parameter. To animate preset strength, choose the visual effect under **Оформление** first.

The following [v2 timeline](timeline.md) uses two seconds of a local video with audio. Put `shot 1.mp4` beside `project.json`.

```json
{
  "version": 2, "fps": 25, "width": 640, "height": 360,
  "clips": [{
    "id": "opening", "kind": "video", "track": 0, "path": "shot 1.mp4",
    "at": 0, "duration": 2, "effect": "mono", "strength": 0, "volume": 0,
    "keyframes": [
      {"t": 0.4, "volume": 1},
      {"t": 1, "strength": 1, "contrast": 1.15},
      {"t": 1.6, "volume": 0.3},
      {"t": 2, "strength": 0, "brightness": 1.1}
    ]
  }]
}
```

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/timeline.py" check project.json
python3 -B "$S/timeline.py" render project.json -o "first export"
```

- Each parameter interpolates linearly on its own from its base value at time zero. An explicit key at zero overrides the base. The last value holds. Times follow the edited clip after speed changes. The editor snaps new times to project frames.
- All five parameters default to 1. `strength` ranges from 0 to 1 and controls the selected preset, including blur radius. The preset name stays fixed for the clip. Independent `saturation`, `contrast` and `brightness` multipliers range from 0 to 2 and apply after the preset.
- `volume` ranges from 0 to 2. Export evaluates gain at 48 kHz and combines it with track gain, fades and the master limiter. A zero base can rise to a later volume key. Mute the track to silence the entire curve. Browser preview caps playback at 100% and CSS color can differ slightly from Core Image. Verify the exported file.
