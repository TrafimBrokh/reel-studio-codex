# Add a sound cue

For a built-in effect, try [the local library](sfx.md). For a specific new effect or ambience requested in Codex, follow the Sound skill `audiogen:generate-audio` and use `generate_audio` with a description of the sound and its duration. Keep spoken dialogue and music separate. Use only the requested sound description, without media uploads. Preserve the WAV and its matching continuation file. If Sound is unavailable, state that generation is pending.

Place the resulting WAV or an approved local recording at a named marker or at an output time. A marker name must occur once. The helper chooses an unoccupied track. The recording can extend the edit.

```sh
python3 -B "$S/sound_cue.py" edit/project.json effects/door.wav --marker "Door closes" --gain -10 -o mix/project.json
python3 -B "$S/sound_cue.py" mix/project.json effects/room.wav --at 0 --gain -20 -o mix/with-room.json
```

Keep the source files in place. Review alignment, audibility and the duration in the new project.
