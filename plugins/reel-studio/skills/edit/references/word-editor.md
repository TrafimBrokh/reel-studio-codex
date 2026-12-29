# Edit highlighted captions in Studio

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/studio.py" project.json --open
```

Open **Инструменты → Графика → Субтитры по словам**. Select a highlighted clip first to jump to its word. Click any word to correct its text, start or end. Use the frame buttons for precise changes. Place the caret inside a word before splitting. Adding in a gap uses the free time. With no gap, the current word shares its duration with the new one.

- Start manually, import [timed words](karaoke.md) in timeline seconds, or use **Распознать речь** after installing local speech with `sh "$S/setup-speech.sh"`. Pick the mix or an audible track. Track mute, solo, offsets and speed affect recognition. Check estimated timestamps against the recording.
- Use **Новая фраза** for a break, **Акцент на слове** for one occurrence, or set colours, position, size, automatic emphasis and keywords under **Оформление и шрифт**. Turn off continuous highlighting to honour individual end times. Changes to the text source keep your current style.
- Apply once to refresh all highlighted clips as one undoable edit. Ordinary text captions stay in place. Manual changes to individual karaoke image clips are replaced. Editing the underlying cuts does not retime stored words automatically. Use **Сохранить** to persist the edit.
- The project stores the transcript. New plates and an SRT live in a fresh `.reel-studio/<project file>/captions-…` directory on each apply. Keep earlier directories while using undo or saved versions. Older exports can load the adjacent `words.json` and `style.json` files. Imported tokens on the same frame merge. Hand edits must not overlap.

## Custom caption fonts

Under **Оформление и шрифт**, choose **Загрузить шрифт** to copy a trusted local TTF or OTF up to 8 MiB into this project's private Studio folder. Use a font you can legally copy and share with the project. Studio leaves installed fonts unchanged. **Пример фразы** shows the first highlight frame of the selected word before applying. Check the actual characters you need, especially for non-Latin text.

The saved edit remembers the selected font. Keep the project's private folder when moving it. If the font is missing, existing images still render and the editor asks you to choose a font again. For a CLI export using the same face, supply the original trusted file explicitly.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/karaoke.py" project.json words.json --font "My Font.otf" --out highlighted-copy
```
