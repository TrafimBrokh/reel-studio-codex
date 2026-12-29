# Local narration

Use an installed macOS voice with a UTF-8 plain text script or timed SRT. The system speech engine writes to a file. It needs no online account. Use a voice and text cleared for the intended use.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/voiceover.py" list --language ru
python3 -B "$S/voiceover.py" make script.txt --language ru --rate 170 --out narration
python3 -B "$S/voiceover.py" make cues.srt --voice Samantha --rate 165 \
    --project edit/project.json --at 0.5 --out narrated-edit
```

Choose a new output directory. With no voice or language option the default locale is en-US. Voice names vary across Macs. Use an exact name from `list`. Rate is in words per minute (80–400). The output is a mono 48 kHz `voiceover.wav`. Check pronunciation, timing and levels before delivery.

A text file creates one take. SRT times follow the output timeline. Use non-overlapping cues within one hour. Gaps remain silent and short lines are padded. Long lines may be accelerated up to 1.6× with pitch preservation. If a cue does not fit, shorten it, increase the rate or extend its slot.

With `--project`, the tool also creates a new `project.json` with one movable audio clip per cue on a free track. `--at` shifts these clips in seconds. Existing audio stays active and narration can extend the edit. Keep the WAV next to the new JSON. The generated clips use the voice role for dialogue ducking.
## Generated narration in Codex

For requested AI speech, follow the Sound skill `audiogen:generate-audio` and its speech guide. Respect the user's existing voice or provider selection. For a new open role, audition the available catalog voices before casting. Get approval before saving a voice. Use `extend_audio` with the selected voice ID and the exact spoken words. Keep dry narration separate from music, and save the WAV and continuation file privately. For a supplied voiceover, skip generation.

```sh
python3 -B "$S/sound_cue.py" edit/project.json narration.wav --role voice --at 0.5 --gain 0 -o narrated/project.json
python3 -B "$S/timeline.py" render narrated/project.json --duck --out narrated/export-01
```

Choose **Диктор** under **Сведение** in the editor to treat a recorded audio clip as narration. The role affects command-line exports with `--duck`. Verify timing and pronunciation, especially names and product terms.
