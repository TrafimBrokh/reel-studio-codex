# Editable speed curves and freeze frames

Open a local v2 project and select an unlocked video clip.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/studio.py" "edit/project.json" --open
```

Choose **Инструменты → Монтаж → Кривая скорости и стоп-кадры**. The source scrubber starts at the playhead. Times count from the selected source in point.

1. Click the graph to add a key, or scrub the source and choose **+ Точка**. Drag a key or enter its source time and speed. Use the key list to select nearby points. The vertical scale is logarithmic. Speed varies linearly between points from 0.25× to 20×.
2. Choose **+ Стоп-кадр** at the desired picture and set **Удержание** in seconds. Yellow points freeze the picture and insert silence. Set the hold to zero to resume continuous movement.
3. Edit **Итог** and choose **Подогнать скорость** to fit the result to a duration. All rates scale together while holds stay fixed. The result rounds to project frames. The tool rejects fits outside the speed limits.
4. **Просмотреть** encodes the entire selection for playback before timeline effects. **Применить** reuses a matching preview and replaces the selected clip in one undoable edit. Reopen the panel to adjust the original curve or choose **Вернуть исходник**. Save normally.

The clip's `speedCurve` stores its original path, source timing, registered source, editable points and rendered proxy. Keep the project's `.reel-studio` directory with the JSON. Studio retains a private copy of external footage and each applied MP4. After reopening, reset uses that copy if the original path is outside the library. Revisions read the source again. Allow space for both the original and the results.

- The tool scales transform and volume key times and fades proportionally. Other clips, captions and markers keep their timeline positions. Check overlaps and gaps.
- Trimming or splitting narrows the source interval on the next edit. A cut containing only a freeze has no moving interval to edit. Undo that cut to change the hold. Undo any later source replacement before editing the curve.
- Use up to 64 keys, up to 3600 seconds per hold and opaque SDR video. The first audio stream follows the curve with pitch preservation. Very short sounds can disappear at high speeds. See [ramp](ramp.md) for codec limits and the standalone CLI.
