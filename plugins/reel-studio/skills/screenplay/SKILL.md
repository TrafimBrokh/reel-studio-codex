---
name: screenplay
description: "Write or revise a complete Reel, Short or TikTok script from an idea or brief. Use for recording-ready dialogue, timed narration, camera directions, on-screen text and a shot list before filming. Для сценария короткого видео, текста диктора и плана съёмки."
---

# Write a short video script

For the first seconds alone, use [Opening](../opening/SKILL.md). For a finished video, use [Producer](../producer/SKILL.md) and carry forward any approved script.

## Write for the camera

1. Read the brief, local `brand.md` and supplied material as sources. Keep them private. Identify the viewer, what they should learn or feel, the target length and the shot that will deliver the promise. Match the creator’s language and voice. Preserve approved wording.
2. For an English or Russian production sheet, write the [JSON brief](../edit/references/screenplay.md) yourself. Use the [example](../edit/assets/screenplay-example.json) for structure. Link each factual beat to its one-based `fact` index in `facts`. Keep source names and timecodes in production notes. Omit unsupported claims and flag missing proof.
3. Draft five distinct openings. Pair each first line with a first frame that works on mute. Choose the strongest one the creator can film and explain why. Honour their pick.
4. Write each spoken line exactly as the presenter should say it. Keep directions separate. Specify framing, action and the detail to hold on. For “Watch the seam disappear,” show the seam close up, pull the thread and hold the same angle on the result. Propose concise screen text in `super` for every hook and beat. During editing, show only the text that helps. Deliver the opening promise before asking the viewer to act.

## Time and check the read

Set `SKILL_DIR` to the absolute path of the sibling `../edit` directory relative to this file. From the project, save your brief as `brief.json` in a fresh private work folder. Run [screenplay.py](../edit/scripts/screenplay.py) there with an unused output path. This example selects the second opening.

```sh
S="$SKILL_DIR/scripts"
python3 "${S}/screenplay.py" --brief brief.json --out take-01 --pick 2
```

Inspect `script.md`, `script.json`, `spoken.txt` and `narration.srt`. Keep `spoken.txt` for line-by-line [film review](../film-review/SKILL.md) and `script.json` for [post drafts](../publish-kit/SKILL.md) when requested. Check the chosen opening, shot order, setup and final cue. Allow breaths and time for visible actions. Trim crowded lines and rerun in a new directory. Deliver the script and shot list with any pickups clearly marked. Label cue times as estimates until checked against an actual read.
