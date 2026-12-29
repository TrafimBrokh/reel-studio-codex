# Pick a style from the editor

Open an edit with a local video available in the media library.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/studio.py" edit.json --open
```

Choose **Монтаж → Стиль фрагмента** and a video. A star indicates a file already associated with a saved reference link. Scrub or enter seconds. The step buttons use the project's frame rate. Enter an optional end time to analyze around the interval midpoint.

Select a title, an incoming picture clip or all eligible targets. You can also inspect without choosing a target. Click **Распознать**, review the estimate, then **Применить**. Undo with ⌘Z. The tool skips locked tracks. Original media and timeline duration stay unchanged.

In the desktop editing chat try `Возьми стиль файла 1 с 2 до 4` or `Возьми переход файла 1 на 3,5 с`. The number refers to the position in the full media library. Chat prefers the selected eligible clip and otherwise the nearest eligible start. Review the proposal before applying it.

Text analysis needs macOS, Swift and a legible line. Transition recognition works best with one isolated change between touching clips. See [measurements and limitations](reference_moment.md) before export.
