# Export a timeline range

In the editor highlight a range and choose **Проект → Экспорт с настройками**.
You can also enter the two times manually or export the whole project.

```sh
S="$SKILL_DIR/scripts"
python3 "$S/timeline.py" render "my edit.json" --start 2.4 --end 6.8 --out "selected take"
```

Times are in project seconds and snap to the nearest output frame. The start is included
and the end excluded. Omit either boundary to use the start or end of the project.
The renderer rejects empty or out-of-bounds frame selections.

The compositor and mixer process the full timeline before FFmpeg trims by frame
and by 48 kHz sample. This keeps animations, fades, speed changes and ducking in
context. A short selection still needs full render time and scratch space plus
a final video encode. The SRT and build log use local times within the selection.
The exported project.json retains the full editable timeline, including material
outside the selection. Reapply the same options to reproduce the excerpt. Share
only the video and intended captions when the remaining material is private.
