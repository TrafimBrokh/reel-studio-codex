# Verify one approved recut

Use this when the creator wants an edit and a check of the resulting movie. The command applies one approved plan to an independent copy of the [timeline](timeline.md), renders it and runs a local [film review](film_review.md) on the new export. It stops for inspection. The new local review does not repeat cloud analysis, face detection or format-specific model checks. No upload, publication or further edit follows.

## Preview the change

Start with the full project, original media and matching `verdict.json` from the [review loop](review_loop.md). This continues the dial example. The proposed edit in `review/edits-01.json` moves the title above the dial. Set `SKILL_DIR` to the installed `edit` skill and work in the project folder.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/recut_plan.py" preview project.json review/verdict-01/verdict.json \
  review/edits-01.json --clip title --out review/plan-01
```

Reuse an existing preview if it still matches. Show the creator the target clips and before and after values in `review/plan-01/plan.json`. After approval of that exact preview, set `PLAN_ID` to its printed `plan` value. If the project, media, verdict or plan changes, preview again and obtain fresh approval.

## Render and inspect

Use a fresh private output directory. This command includes the apply step.

```sh
python3 -B "$S/verify_recut.py" project.json review/verdict-01/verdict.json \
  review/plan-01/plan.json --approved-plan "$PLAN_ID" --out review/verified-01
```

For a volume change, optionally add `--before-video export.mp4` after identifying the exact original MP4. Compare peak and RMS levels in dBFS over the shared interval of the affected clips and finding. If either measurement is missing, leave the comparison open. Listen to both versions for intelligibility, distortion and sync.

Open `verification.md` in the new folder and play `export/export.mp4`. Inspect `review/review.json` for warnings. Keep the editable `project.json` at the top level and retain its source media.

| Status in `verification.json` | What to check |
| --- | --- |
| `verified` | Inspect the measured evidence at the affected moment. |
| `open` | Recheck a finding that persists. |
| `needs_review` | Decide from playback whether the original problem is gone. |
| `reopened` | Check why an earlier closed issue returned. |
| `new` | Compare the original and revised shots for a regression. |

Each issue has an ID, evidence and a `targeted` flag showing whether the plan addressed it. For `title_unsafe` and `title_clipped`, the verifier checks whether moving or scaling a static, unobscured title brought it inside the safe area. For `visual_gap`, it checks coverage when a centred, full-frame video or image changes from zero to full opacity across the gap. This requires opaque media and visible contrast in every decoded frame of the gap. It cannot prove the restored shot tells the right story. A missing warning alone cannot prove the edit worked.

## Decide whether to continue

The command returns `needs_review` even when a measured fix passes. A human must sign off on meaning, pacing and sound. In the dial example, watch the needle stop and confirm the number stays readable. Fill in a fresh [manual review](review_loop.md) as `review/checks-02/manual.json`. Include `--resolved` only for a confirmed fix that no longer appears. Keep recurring notes with their original IDs.

```sh
python3 -B "$S/review_loop.py" review review/verified-01/review/review.json \
  --manual review/checks-02/manual.json --previous review/verified-01 \
  --resolved manual-note-dial-label --out review/verdict-02
```

In each `verdict.json`, `changes.verified` records measured fixes and `changes.resolved` records human confirmations for that pass. `changes.closed` carries previous closures forward until a finding returns in `changes.reopened`. The input verdict preserves up to five distinct plan IDs in `verificationHistory`. For a requested follow-up, preview against the revised project and its latest verdict. Obtain approval for the new plan before another pass.
