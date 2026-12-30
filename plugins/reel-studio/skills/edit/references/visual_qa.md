# Inspect a finished video

Scan a local MP4, MOV or WebM with FFmpeg and Pillow. Use the actual export. Add a matching full [timeline](timeline.md) and its source files for layout checks. For a trimmed range, omit `--project` or provide the matching trimmed project with times starting at zero.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/visual_qa.py" "edit/export/export.mp4" \
  --project "edit/project.json" --out "edit/picture review"
```

Read `report.json`. Jump to the start of each item, watch a few frames on both sides and compare against the original. Each `start` is inclusive and `end` exclusive in seconds. Use `imageTime` for the frame saved as `image`. The optional output directory must be new. It holds up to 12 private JPEG previews from the video. Without `--out` the command prints the same findings without images and writes no files.

## Interpret the results

| Code | Evidence | Review |
| --- | --- | --- |
| `black`, `dark`, `highlights` | Sustained low or high luma | Check fades, skin detail and deliberate white backgrounds. |
| `flat`, `blur` | Low contrast or low edge energy in a small preview | Inspect focus at full resolution. A gradient can trigger the same signal. |
| `freeze` | Nearly identical textured frames over 1.25 seconds or longer | Check for a stalled source. A still or speaking pause can be intentional. |
| `flash` | A large brightness jump followed by a quick return to a similar picture | Inspect the cut frame by frame. This detector cannot establish flash safety. |
| `visual_gap` | No enabled picture or text clips covering an interval | Check the background or an unintended gap between cuts. |
| `duration_mismatch` | Video differs from the full timeline by more than about one project frame | Check whether a range was exported. |
| `title_unsafe`, `title_clipped` | Native text bounds leave editor guides or the canvas | Check title position, font and scale at export size. |
| `title_collision` | Two native text boxes overlap by over 10% of the smaller area | Reposition a layer or change its timing. |

The timeline checks use the project you supply. They cannot verify that this file produced the video. They compare title geometry at clip midpoints and at the midpoint of each overlap. They can miss animation near a cut, occlusion, image-based captions and text already inside the footage. The layout check follows the editor guides, with 7% left, 12% right, 10% top and 18% bottom margins.

## Limits

The scanner runs locally and uses deterministic measurements. It reads a constant-rate preview with a 160-pixel long edge at up to 60 samples per second and 120,000 samples total. Variable-rate material and downsampling can shift timing or skip a brief defect. Use SDR footage for exposure checks. A confidence value indicates how strong a signal is under the rule. It cannot determine creative intent. A `clear` result means no configured threshold was met. Watch the film and check the audio separately.

Use videos up to three hours and 8192 pixels per side. The optional timeline allows up to 4096 clips and 128 simultaneous text clips. At most 256 detailed findings appear, with errors and warnings first in selection, then sorted by time. Check `summary.truncated` and the total count for longer reports. Reports include clip identifiers, and preview images can contain readable text or faces. Keep the report folder as private as the original video.
