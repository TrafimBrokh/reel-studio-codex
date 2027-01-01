---
name: screenplay
description: "Write or revise a complete Reel, Short or TikTok script from an idea or brief. Use for recording-ready dialogue, timed narration, camera directions, on-screen text and a shot list before filming. Для сценария короткого видео, текста диктора и плана съёмки."
---

# Write a short video script

For the first seconds alone, use [Opening](../opening/SKILL.md). For a finished video, use [Producer](../producer/SKILL.md) and carry forward any approved script.

## Write for the camera

1. Read the brief, local `brand.md` and supplied material as sources. Keep them private. Use the [channel workflow](../edit/references/channel-workflow.md) to check series, voice, goal, evidence and authorised lessons from that channel. Identify the viewer, intended feeling, length and shot that will deliver the promise. Preserve approved wording.
2. For an English or Russian production sheet, write the [JSON brief](../edit/references/screenplay.md) yourself. Use the [example](../edit/assets/screenplay-example.json) for structure. Link each factual beat to its one-based `fact` index in `facts`. Keep source names and timecodes in production notes. Omit unsupported claims and flag missing proof.
3. Use the [creative handbook](../edit/references/creative-handbook.md) and `hook_library.py` to choose five distinct approaches. For wording ideas search [bilingual openings](../edit/references/hook-examples.md) with `hook_examples.py`. For [Meta Ads](../edit/references/hook-examples.md#seven-hooks-for-meta-ads), consider Curiosity, POV and Challenge when the body can deliver the promised result. Adapt each to the available evidence. These are original examples without performance data. Pair each line with a first frame that works on mute. Record why the creator can film the selected one and honour their pick.
4. Write each spoken line exactly as the presenter should say it. Keep directions separate. Specify framing, action and the detail to hold on. For “Watch the seam disappear,” show the seam close up, pull the thread and hold the same angle on the result. Propose concise screen text in `super` for every hook and beat. During editing, show only the text that helps. Deliver the opening promise before asking the viewer to act.

For a new detailed brief, follow the [lamp experiment](../edit/assets/screenplay-arc.json). Give each opening a distinct `archetype`, `reason` and one-based `proof_beat`. Track intended `emotion` through each shot. Add `--require-arc` to the command below to check these references and changes of emotion. Compare the selected promise with the actual proof shot before recording the final voiceover. Ordinary briefs can omit this metadata.

When the creator has authorised use of a [channel notebook](../edit/references/creator_library.md), search the topic before choosing a first line. Compare finalists with [measured openings](../edit/references/creator_results.md) from the same platform. Keep text similarity separate from above-median performance. Tell the producer which record informed the choice, what you changed and which shot will prove it. With no comparable data, describe the choice as an experiment.

## Time and check the read

Set `SKILL_DIR` to the absolute path of the sibling `../edit` directory relative to this file. From the project, save your brief as `brief.json` in a fresh private work folder. Run [screenplay.py](../edit/scripts/screenplay.py) there with an unused output path. This example selects the second opening.

```sh
S="$SKILL_DIR/scripts"
python3 "${S}/screenplay.py" --brief brief.json --out take-01 --pick 2
```

Inspect `script.md`, `script.json`, `spoken.txt` and `narration.srt`. If the creator supplied a structured `reel-brand` block, check the selected read with [screenplay_brand.py](../edit/scripts/screenplay_brand.py). Review claims, context and voice manually. Keep `spoken.txt` for line-by-line [film review](../film-review/SKILL.md) and `script.json` for [post drafts](../publish-kit/SKILL.md) when requested. Check the chosen opening, shot order, setup and final cue. Allow breaths and time for visible actions. Trim crowded lines and rerun in a new directory. Deliver the script and shot list with any pickups clearly marked. Label cue times as estimates until checked against an actual read.

## After recording

- For repeated takes, pass the intended [delivery](../edit/references/take-voice.md) to `takes.py`, `auto_edit.py` or `producer.py draft` (for example, `--delivery calm`). Listen to the suggested take before choosing.
- To [animate a selected line](../edit/references/line-motion.md), check `take-01/spoken.txt` against the edited recording’s timed words. For the example’s second opening, run `python3 -B "$S/line_motion.py" --words words.json --line "Does your hand transition jump?" --offline --out motion-01`. If the line repeats, specify the one-based `--occurrence`.
