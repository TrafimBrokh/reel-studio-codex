# Check faces against titles and frame edges

Use this offline check on an exported video. It requires macOS, Apple Vision, Xcode Command Line Tools, FFmpeg and Pillow. No account or model download is needed.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/face_review.py" "edit/export/export.mp4" \
  --project "edit/project.json" --out "edit/face-review.json"
```

Omit `--project` for a standalone video. Omit `--out` for JSON on stdout. File output requires a fresh filename. Treat reports as private because they contain timestamps and normalized face rectangles. The detector keeps no crops, face identities, emotion labels or recognized words. The temporary raw frames are removed after the check.

## Reading the result

- `face_edge` marks a detected face covering at least 1.2% of the frame and coming within 2.5% of an edge. Review the shot before changing an intentional close-up.
- `face_title` marks a possible overlap. A native title includes a `clipId`. For text visible in the finished picture alone, Apple Vision supplies line locations. These warnings have no clip ID or suggested edit.
- The optional project should be the exact full timeline that produced the video. The checker uses its text layout, track visibility, fades and transforms. If duration differs by more than a frame or aspect differs, `summary.projectAligned` is false and native title checks are skipped. A match cannot establish that the video came from that timeline.
- `evidence.suggestedY` is a proposed vertical center measured from the top of the frame. It is offered only for simple titles when a lane within the editor guides clears all sampled faces and other detected text during that title. Check the result in motion. For moving captions before export see [caption positioning](caption_position.md).
- `summary.overlaps` counts sampled frames with at least one overlap. Sampling targets three frames per second, at most 96 frames overall. Sparse checks more than half a second apart give no placement suggestions. At most 128 issue intervals are returned. A true `summary.truncated` indicates more findings.

A missed detection is possible if a title already hides a face, a subject is small, or a shot is shorter than the sampling interval. OCR can confuse patterns with text. Projected title bounds may overestimate a rotated or masked word. Scrub around the reported times and check fast cuts and faces by eye.
