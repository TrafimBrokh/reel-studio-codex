# Multitrack editing

Run in the user's project. Set `S="$SKILL_DIR/scripts"` and choose fresh names. A v2 project is a UTF-8 JSON file that references the original media. Keep its directory layout intact when moving it. Check the media paths before opening a project received from someone else.

## Start a project

```sh
D="marketing/reels/intro"
python3 -B "$S/project.py" intro.mov interview.mp4 -o "$D/project.json" --name "Introduction" --size 1080x1920
```

Inputs start back to back with the full picture visible. Stills default to three seconds. Omit the inputs for a blank timeline. For an existing [dialogue edit](edit.md), use the import below instead. Give it the original SRT timed to the source recording. Omit `--captions` when none is available. The importer carries over retained spans and muted inserts. Reapply any external soundtrack or special cropping separately.

```sh
python3 -B "$S/project.py" --plan "$D/plan.json" --captions "$D/raw.srt" -o "$D/dialogue.json"
```

Edit the JSON with the user’s changes or open the [visual editor](studio.md). Avoid editing on disk and in a browser at the same time. Save a version before substantial revisions.

## Clip model

The following example works with at least four seconds of `interview.mp4` and two seconds of `detail.mov` beside the JSON. The insert keeps the speaker audible and moves slightly closer while on screen.

```json
{
  "version": 2, "name": "First look", "width": 1080, "height": 1920,
  "fps": 30, "background": "#10141C",
  "clips": [
    {"id":"speaker","kind":"video","path":"interview.mp4","track":0,
     "at":0,"duration":4,"fit":"contain"},
    {"id":"detail","kind":"video","path":"detail.mov","track":1,
     "at":1,"duration":2,"volume":0,"fadeIn":0.2,"fadeOut":0.2,
     "keyframes":[{"t":2,"scale":1.1}]},
    {"id":"title","kind":"text","text":"First look","track":2,
     "at":0.1,"duration":1.6,"y":0.2,"fontSize":82,"color":"#FFF4D8"}
  ]
}
```

- Use even canvas dimensions from 64 to 4096 pixels per side. Set `fps` to 24, 25, 30, 50 or 60. The default is 30. Every clip needs a unique string `id`, a `kind`, `track` (0–31), start `at` and `duration`. Times are seconds. Higher tracks appear in front. Later entries win ties. The last clip end defines the length. Gaps show the background.
- A `video`, `image` or `audio` clip needs a local `path` relative to the project file or an absolute path. `offset` is the starting time in the source. `duration` is the length on the output timeline. Source end is `offset + duration * speed`, with `speed` from 0.25 to 4. Set `volume` from 0 to 2, with 1 for the original gain. Mute cutaways with 0. Overlapping audio is mixed.
- For `text` supply `text`, optionally `fontSize` in canvas pixels and `color` in hex. Text is centered with a dark outline. Add `"caption": true` to include a text clip in the exported SRT. Keep these cues short, chronological and non-overlapping. Check names and numbers.
- `fit` is `cover` (center crop before transforms) or `contain` (full picture). Set `x` and `y` as fractions of the canvas measured from top left to the layer center. Both default to 0.5. `scale` ranges from 0.05 to 5. `rotation` is clockwise in degrees. `opacity` ranges from 0 to 1.
- Each entry of `keyframes` takes `t` in seconds from the clip start and any of `x`, `y`, `scale`, `rotation`, `opacity`, `volume`, `strength`, `saturation`, `contrast` or `brightness`. See [parameter ranges](automation.md). Values interpolate linearly from the base value at time zero. After the last key the value holds.
- `mask` supports `none`, `circle`, `ellipse` and `rounded`. A polygon such as `"maskPath":[[0,0],[1,0],[0.5,1]]` overrides the preset. Use normalized layer coordinates. Choose one `effect` from `none`, `mono`, `warm`, `cool`, `vivid` and `blur`. Use [matte.py](matte.md) for a moving subject.
- `fadeIn` and `fadeOut` are seconds and affect both picture and sound. For a dissolve, overlap the outgoing shot with the next shot on a higher track and fade in the upper shot over the overlap. Avoid fading both pictures to the background.

## Frame rate

Pick the delivery rate at project creation when possible. A render override makes a new export and project copy while preserving the original file.

```sh
python3 -B "$S/project.py" interview.mp4 --fps 25 -o "$D/interview.json"
python3 -B "$S/timeline.py" check "$D/interview.json" --fps 50
python3 -B "$S/timeline.py" render "$D/interview.json" --fps 50 --out "$D/interview-50"
```

Timeline times remain in seconds. Adjacent clips share a rounded boundary. Very short clips can collapse at a lower rate, so verify the target with `check` and extend any reported clips. Resampling repeats or drops source frames. It does not generate intermediate motion. Audio is mixed at 48 kHz, and the SRT and edit report use the export frame grid. Legacy single-source plans retain their original 30 fps timing when imported. Fractional rates such as 29.97 are unsupported.

## Check, render and review

```sh
python3 -B "$S/timeline.py" check "$D/project.json"
python3 -B "$S/timeline.py" render "$D/project.json" --out "$D/v2"
python3 -B "$S/reel.py" review "$D/v2/export.mp4" --plan "$D/v2/project.json" -o "$D/v2/check"
```

Check validates source files, durations and layer parameters. The renderer compiles the Core Image helper on first use and caches it locally. MP4 uses H.264 and AAC, WebM uses VP9 and Opus (`--format webm`). Audio is included if any active clip has sound. `--duck` lowers standalone audio in response to sound from video clips and audio clips marked `"role":"voice"`. It also responds to non-speech sounds. Mute unnecessary tracks. `--size 720x1280` overrides the canvas. Inspect any change in framing.

An export folder includes the video, `project.json`, `build.md` and `captions.srt` when caption clips exist. Verify the decode, look at sampled frames around edits and keyframes, and check sound and movement during playback. Review the SDR output carefully with HDR sources. For multiple exports or detached work see [jobs](jobs.md).

## Marks and track settings

These optional top-level fields preserve review notes and mixer controls across sessions. A marker uses timeline seconds. Track numbers are zero-based string keys.

```json
{
  "markers": [{"at": 1.6, "label": "Reveal"}],
  "trackSettings": {
    "0": {"name": "Host", "group": "Speech", "gain": 1, "mute": false, "solo": true},
    "1": {"name": "Detail", "hidden": false}
  }
}
```

The editor groups tracks by matching names in `group`. `gain` multiplies clip volume and ranges from 0 to 2. When any occupied track has `solo` enabled, only solo tracks can be heard. Mute still takes priority. A hidden track loses its picture and exported captions while its sound stays active. The timeline length includes muted and hidden clips.
