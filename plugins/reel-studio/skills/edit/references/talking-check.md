# Check a talking-head opening

Use this optional local check when the presenter should be visible from the start. Choose a pace from the brief before measuring. A rapid demonstration might cut from a presenter to several steps. An intimate account might stay on one face through a pause. For an opening built around a product or a delayed reveal, use the [opening worksheet](opening_review.md) on its own.

## Run on the selected export

Set `SKILL_DIR` to the absolute path of the `edit` skill and run from the project directory. Use Python 3, Pillow, FFmpeg and ffprobe. The face check uses Apple Vision on macOS with Xcode Command Line Tools. Choose a new private report filename for each cut.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/talking_check.py" "cut.mp4" --style intimate --out "talking-01.json"
```

For a fast-paced opening, use `--style rapid`. The [checker](../scripts/talking_check.py) samples up to eight seconds at four frames per second. It removes its temporary stills and leaves the video untouched. To keep a contact sheet for inspection, run the [opening sampler](opening_review.md) separately on the same file.

## Read the two results

The command prints the overall `status`. Read `visibility.status` and `pace.status` separately in the JSON file. Compare `samples` and `notes` with playback. An `ok` means the samples met the selected criteria. A `review` points to a moment to inspect. An `unknown` leaves the question open and takes priority in the overall result.

| Check | What prompts review |
| --- | --- |
| Face visibility | A missing face at the start, a face in fewer than 75% of samples in the first three seconds, or a framing warning there. Check faces occupying less than 2% of the picture or within 2% of an edge. |
| Rapid pace | A gap longer than two seconds between apparent picture changes, including the opening and closing holds. |
| Intimate delivery | A face in fewer than 80% of samples across the opening, or more than one apparent cut per two seconds on average. |

An opening shorter than one second or an incomplete sample sequence leaves both checks `unknown`. Multiple faces, confidence below 0.5 or unavailable Vision leave visibility `unknown` even when the pace is measurable. A `missing` sample means Vision detected no face. Check for a profile, a dark shot or a caption hiding the subject. Detection cannot establish who is speaking or whether the expression is readable. For possible caption overlap use the [face and title check](face_review.md).

Replay both sides of each `pace.cut_candidates_s` time. The [picture change threshold](opening_review.md) can miss a jump cut against a similar background. Flashes and camera movement can mimic cuts. Changes on adjacent samples make the pace `unknown`. The final hold includes the time after the last sample until the opening ends. For an eight-second still, `pace.longest_hold_s` is 8 even though the last frame in the worksheet is at 7.75 seconds. Listen to the line before trimming a pause.

## Hand off a decision

Name the cut, time, observed problem and proposed edit. For example, “At 00:01.25 the price card covers the speaker’s reaction. Move it above the face until 00:02.00 and check the revised shot on mute.” For an intentional pause, explain what it lets the viewer see. Keep any unverified point open.

For the matching full project, link the report from [`build.md`](build-book.md) by adding `--evidence "talking-01.json"` to the build command when both files are in the working directory. Recheck a revised export with a fresh report.
