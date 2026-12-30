# Hand off an edit with build.md

Trace a spoken line to the source take and the cutaway above it. Run from the workspace with a trusted [v2 project](timeline.md), its local media, Python with Pillow and ffprobe. The command validates the media and writes a private Markdown file without changing the edit or export.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/build_book.py" work/v1/project.json --out work/v1/build.md
```

Choose a fresh filename for each run. The report covers the **full timeline**. Keep the renderer’s `export/build.md` for the frame boundaries of a [range export](export-range.md).

## Add speech and evidence

For a [producer delivery](producer.md), include the files available for this cut. The example uses track 1 for the main picture.

```sh
python3 -B "$S/build_book.py" work/v1/project.json --out work/v1/build-detail.md \
  --track 1 --words work/v1/words.json --assembly work/story/assembly/review.json \
  --evidence work/v1/review/frames/review.md
```

- `--track` selects the zero-based story track. The default is the lowest visible video or image track, excluding karaoke plates.
- `--words` accepts [timed words](karaoke.md) in **edited seconds**, for example `[{"start":0.2,"end":0.6,"text":"Lake"}]`. Sort by start time and keep timings within the cut. Whisper tokens with identical start and end times mark a point and never count as overlapping an insert. Refresh timings after recutting. Without words, captions or matching assembly passages can supply phrase-level timing.
- `--assembly` accepts [auto edit](auto_edit.md) `review.json` or [cutaway matching](broll.md) `matches.json`. Compare earlier decisions with the current track stack to see which inserts survived.
- Repeat `--evidence` for existing files under the output directory. Use absolute paths or paths relative to the working directory. Symlinks are excluded. The report also links the matching adjacent `project.json` and available delivery files such as `review.md`, `review/review.html` and `export/export.mp4`. Preserve the directory layout and check names, transcripts and links before sharing.

## Read the cut

1. Compare the first three seconds with the rest of the [opening](opening_review.md), up to eight seconds. Play the first spoken claim and check when the viewer sees its evidence.
2. Read source and timeline ranges separately. A shot starting at 12 seconds in the take and playing for 1.5 seconds at 2× uses source seconds 12–15. End times are exclusive. A word beginning as an insert ends belongs to the next interval.
3. Coverage counts time with video or stills above the story, excluding hidden tracks and karaoke plates. Overlaps count once. A gap can be a deliberate hold on the speaker. Consider an authorized still or [animation](hyperframes.md) to explain a line. Flag missing footage when the claim needs proof.
4. Follow overlapping layers in the chronological stack. Track gains describe mix settings. Play the [export](film_review.md) to check for obscured details, readable captions, balanced sound and a clean ending.
