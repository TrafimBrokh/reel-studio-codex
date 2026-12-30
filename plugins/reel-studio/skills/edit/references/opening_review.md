# Review the first eight seconds

Run this on the local export with Python 3, Pillow, FFmpeg and ffprobe. Choose a new output directory for each cut. Keep it private because the stills can reveal footage and captions.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/opening_review.py" "edit/export/export.mp4" \
  --out "review/opening-v1" --rest-every 1
```

Open `review.md` in the output directory. It links the checks to individual stills and embeds `opening.jpg`. The contact sheet samples at 4 fps from 0 to 7.75 seconds, up to 32 stills. Shorter cuts stop earlier. For longer cuts, `--rest-every 1` captures one frame each second from 8 seconds through the rest of a short. The first page is `rest.jpg`. More follow as `rest-2.jpg` and so on, up to 32 frames per page. To cover long films with at most 180 additional frames, the tool increases the interval to the next whole number of seconds when necessary. Check `rest_every` for the actual spacing. Producer and the editor use this combined pass by default. Use `--rest-every 2` for two-second intervals or omit the flag for the opening alone.

Times mark playback positions. A low frame rate can show the same picture at several positions. The sampler skips positions before the video stream begins. It accepts MP4, MOV, M4V, WebM and MKV exports up to 30 minutes and 8192 pixels on each side.

## Check the evidence with a viewer

1. Ask someone to watch the opening once on mute. What do they expect to see next? Compare their answer with the payoff in the full export.
2. Read `review.json`. Follow each `review_requests` entry to its time and image. Check captions at full size. The contrast flag looks for a gap below 40 between the 5th and 95th percentiles of brightness on a 0–255 scale. This whole-frame measure can miss unreadable text.
3. Replay likely cuts. A mean absolute RGB change (`delta`) of 35 or more on a 0–255 scale flags a candidate. Values below 3 count toward `near_static_pct`. The longest gap measures time between sampled boundaries and likely cuts. Camera moves can look like cuts and a flash can fall between samples.
4. Play the export with sound. When `audio.status` is `ok`, `audio.onset_s` marks the start of the first quarter-second window reaching −40 dBFS RMS. Music or noise can trigger it. A null value means no onset was measured. Check for `no_audio` or `unavailable` before drawing conclusions.

Record one timecoded observation and a proposed change. Compare the revised opening at normal speed. These samples cannot establish speech clarity, sync or [audience retention](retention.md).
