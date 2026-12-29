# Ripple edits in the local editor

Open a [v2 project](studio.md) with an optional extra library file.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/studio.py" "My reel/project.json" --asset "Extra shot.mov" --open
```

In **Монтаж**, choose an operation.

- **Вставить со сдвигом** opens time at the playhead. Choose a library file and its destination track, or **Пустой интервал** for a blank gap. Set the duration in seconds. Video and audio start at the beginning of the file. A blank gap needs unlocked material extending beyond the playhead because project length follows the last clip.
- **Удалить со сдвигом** removes the marked range or the full time span of the selected clip. Check which interval is selected before confirming. Markers in the cut disappear. A marker exactly at the end moves to the start.

Both commands affect **every unlocked track**, including hidden and muted tracks. Lock any layer that must stay put. Markers belong to the whole project and move independently of locks. Times snap to project frames. Crossing clips split or shorten, retaining playback speed, source offsets and interpolated transform keys. Fades stay on original outer edges and are shortened to fit.

An edit clears the marked range. Cmd+Z undoes the project change in one step. Review sync against locked tracks before saving with Cmd+S.
