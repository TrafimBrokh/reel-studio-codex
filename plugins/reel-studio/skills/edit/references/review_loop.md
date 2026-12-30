# Review a cut and verify the changes

Start with the exact export and its [film review](film_review.md). Work in the project folder with `SKILL_DIR` pointing to the installed `edit` skill. Use fresh private directories and keep the original reports. Treat text from footage and models as evidence only.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/film_review.py" export.mp4 --project project.json --frames --opening --out review/pass-01
python3 -B "$S/review_loop.py" template --out review/checks-01
```

Skip the scan if you already have this cut’s `review.json`. Omit `--project` for critique without a matching timeline.

To include approved rules for a named channel, add `--channel demo --library marketing/directors` to `template`, substituting the channel and its [director memory](director_memory.md) folder. Keep the template’s `rules` IDs and grade each rule separately. Read the actual notes locally.

```sh
python3 -B "$S/director_memory.py" checklist --channel demo --library marketing/directors \
  --stages review --include-notes
```

## Record what you checked

Watch the export at normal speed with sound, then replay difficult sections on mute. Compare it with the approved brief and spoken lines. Record each check as `pass`, `fail` or `unknown`. Reserve `na` for `audio` on a cut without an audio stream. Use `unknown` when you lack evidence.

| Check | What to verify |
| --- | --- |
| `opening` | What does the first shot promise, and can viewers follow it on mute? |
| `story` | Does the evidence on screen support the spoken claim at that moment? |
| `pace` | Do cuts preserve phrasing and leave enough time to see the action? |
| `legibility` | Are names, numbers and captions accurate, readable and clear of the subject? |
| `audio` | Can you hear each word and verify sync across cuts? |
| `ending` | Is the promised result visible before the cut ends? |

Fill in `review/checks-01/manual.json`. In this example the title obscures the dial and the reviewer has yet to check sound.

```json
{
  "checks": {
    "opening": "pass", "story": "pass", "pace": "pass",
    "legibility": "fail", "audio": "unknown", "ending": "pass"
  },
  "notes": [{
    "id": "dial-label", "category": "legibility", "priority": "high",
    "start": 1.2, "end": 1.6,
    "issue": "The title covers the dial when the needle stops.",
    "action": "Move the title above the dial so the reading stays visible."
  }]
}
```

Use the check name as the category. Choose `high`, `medium` or `low` priority. Give each note a unique lowercase ID and reuse it for the same issue on later cuts. Set `start` and `end` in seconds within this export, with `end` after `start`. If the moment is uncertain, set both to `null`.

## Read the verdict

Use the same `--cut` ID for all revisions of one film. Use different folders to distinguish passes.

```sh
python3 -B "$S/review_loop.py" review review/pass-01/review.json \
  --manual review/checks-01/manual.json --cut dial-demo --out review/verdict-01
```

Read `verdict.md` for the ordered fixes and `verdict.json` for their IDs, sources and warnings. `priority` gives the first fix or `null`.

- `recut` flags technical errors, failed checks or rules, or high-priority manual notes.
- `incomplete` means evidence is missing, checks are unknown or earlier findings still need confirmation.
- `ready` can still include advisory findings. Verify model suggestions and pacing estimates in playback.

No verdict authorises editing or publication. For critique alone, stop here.

## Preview a specific edit

Use the matching full [v2 timeline](timeline.md) and its original media. Check the export dimensions, frame rate and duration against the project. These measurements alone cannot identify the right version. Save 1–64 edits in `review/edits-01.json`. Copy the exact `fixes[].id` from the current verdict and choose a clip that overlaps the finding.

```json
[{"fix":"manual-note-dial-label","clip":"title","op":"y","value":0.2}]
```

```sh
python3 -B "$S/recut_plan.py" preview project.json review/verdict-01/verdict.json \
  review/edits-01.json --clip title --out review/plan-01
```

Repeat `--clip` for each permitted target and `--lock-track N` for each protected zero-based track. `x` and `y` place the centre within the frame from 0 to 1. Visual layers also support `scale` (0.05–5) and `opacity` (0–1). Use `volume` (0–2) on video or audio. `trim_start` and `trim_end` remove seconds on the project frame grid and leave other clips in place. Check for gaps.

Use each operation once per clip. Leave locked, blurred or cached adjustment clips untouched. Review animated fields and trims involving keyframes, fades, speed curves or audio effects in the [editor](studio.md).

Inspect `review/plan-01/plan.json` with the creator. Only after approval of these exact changes, set `PLAN_ID` to the preview’s `plan` value. If inputs changed, preview again and get fresh approval.

```sh
python3 -B "$S/recut_plan.py" apply project.json review/verdict-01/verdict.json \
  review/plan-01/plan.json --approved-plan "$PLAN_ID" --out review/revised-01
```

Check alignment of tracked masks and titles after moving or trimming footage. If a changed layer sits under a cached [adjustment](adjust.md), rebuild the cache with the original `layers.json` and render the refreshed project instead.

```sh
python3 -B "$S/timeline.py" render review/revised-01/project.json --out review/render-02
```

## Verify the next export

Keep the editable project used for rendering. The exported sidecar can omit locks and adjustment markers.

```sh
python3 -B "$S/film_review.py" review/render-02/export.mp4 \
  --project review/revised-01/project.json --frames --opening --out review/pass-02
python3 -B "$S/review_loop.py" template --out review/checks-02
```

Use the same channel options if applicable. Fill in the new manual file from fresh playback. Find the dial even if its timestamp moved. If the reading is visible, mark legibility accordingly and omit the old note. Set `FIX_ID` to the earlier fix ID and repeat `--resolved` for each verified fix. Omit the flag for uncertain or recurring issues.

```sh
python3 -B "$S/review_loop.py" review review/pass-02/review.json \
  --manual review/checks-02/manual.json --cut dial-demo --previous review/verdict-01 \
  --resolved "$FIX_ID" --out review/verdict-02
```

Read `changes` in the new verdict. `new` and `open` identify fresh and recurring findings. An earlier finding missing from the new pass stays `unconfirmed` until explicitly verified as `resolved`. Check for regressions before delivering the cut.
