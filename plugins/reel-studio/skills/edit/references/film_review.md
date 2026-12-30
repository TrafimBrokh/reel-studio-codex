# Review an export and repair a copy

Start with a local MP4, MOV or WebM up to 30 minutes. Use a fresh destination every time. The scan inspects the rendered file even when an editable [timeline](timeline.md) is supplied. Timeline checks require the matching full project and its media.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/film_review.py" "edit/export/export.mp4" \
  --project "edit/project.json" --out "review/first pass"
```

Open `review/first pass/review.html` locally. This self-contained Russian report needs no server, JavaScript or internet. Expand the segment table and use the timecodes to watch the original at each flagged moment. The report can contain embedded thumbnails, model notes and private audience data. The JSON, quality evidence and optional repair folder stay beside it. Check what is safe to share.

- Add `--opening` for a [dense view of the opening](opening_review.md). Review four stills per second for up to eight seconds alongside sound onset, possible cuts and questions. The pass continues at up to one frame per second through the rest of the movie. Check the movie itself for motion and speech.
- [Visual checks](visual_qa.md) flag candidate problems such as interruptions, clipping or text outside the frame. The scan samples frames. A dark opening or held image can be intentional.
- [Direction](film_director.md) estimates attention, composition, pacing and emotional tone from editing cues. Scores range from 0 to 100. They do not measure an audience.
- [Apple Vision](face_review.md) checks face framing and title placement on macOS. Use `--no-faces` to skip it.
- For actual [audience retention](retention.md), pass `--retention "metrics.csv"` with UTF-8 data for this exact cut. The report plots these measurements separately, including values above 100%. The CSV needs unambiguous units such as `seconds,retention_percent`.
- To request a [local vision critique](film_vision.md), explicitly pass `--model` with an installed, local-only Ollama vision model. The selected frames go to the local model server. Model notes can be wrong and cannot trigger automatic changes. The default command makes no model request.

## Producer review

Add `--frames` for a [local sequence of frames](producer_frames.md) and a viewing checklist in `frames/review.md`. Review the spoken lines with the video playing. Frame samples alone cannot establish lip sync or meaning.

Only when the user explicitly authorizes uploading this specific finished MP4, including its audio, and any API fees, use `--gemini-upload`. This runs [Google Gemini](gemini_review.md) on the input export once. The cloud service gets no CSV, project JSON, brand notes or source directory. The report keeps its recommendations separate from automatic repairs. If Gemini fails, read the warnings and use the local frame guide. A report without a `gemini` result does not establish that the video was never sent. Check cleanup status if a transfer began.

For a line-by-line comparison, get separate approval for the spoken text. Add `--script work/script/spoken.txt --allow-script` to that same upload. Keep directions, brand notes and personal data out. The HTML report labels missing lines, late graphics and overfull frames. Verify the claims against the actual film. A model can miss or misidentify an event.

The output JSON distinguishes `gemini`, `opening`, `frames` and `vision`. The last field is the optional local Ollama pass. A revised movie always needs fresh permission for a new upload.

## Optional automatic repair

After verifying the input pair, request [a repaired copy](visual_repair.md). Use the full export at the original frame size and rate. Pass `--lock-track` once per protected zero-based track, for example `--lock-track 2` to protect the third track.

```sh
python3 -B "$S/film_review.py" "edit/export/export.mp4" \
  --project "edit/project.json" --fix --out "review/copy"
```

On successful repair, open `review/copy/repair/project.json` to edit further. Keep the original media available. The tool renders a new video only when a supported change was made. Compare the original with the new video, read the repeated visual checks and review skipped changes by hand. The director analysis, audience data and model notes describe the input video. Run another pass on the revised video to update the director analysis. Import fresh audience data only after it exists for that version.

## Automation

`film_review.review(video, out, *, project=None, model=None, csv_text=None, faces=True, fix=False, locked=(), progress=None, gemini=False, frames=False, opening=False, script=None, allow_script=False)` accepts file paths and optional CSV text. Its return value is saved in `review.json`. A callback receives a stage name when that step starts, ending with `done` after writing the reports. The CLI prints a short JSON summary.

The core `quality` and `director` stages must succeed. Optional `faces`, `vision`, `retention` and `repair` results are null if omitted or unavailable. Read `warnings` for incomplete checks, and inspect `repair.video` before claiming a new export. Optional failures leave the rest of the report available. A zero exit code means the report was written, including any unresolved issues. Invalid input files, an existing output directory or an unreadable CSV stop the CLI. After a failed run choose another fresh destination.
