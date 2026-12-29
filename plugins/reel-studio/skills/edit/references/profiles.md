# Editor channel profiles

Open **Проект → Стиль канала** in the Mac editor. Type a case-sensitive channel name or choose one, then press **Открыть или создать**. For a profile created before v5, enter its exact name once and save the settings to include it in the list.

- **Запомнить этот монтаж** accepts the current timeline, including unsaved edits. The panel shows the aggregate style and the last five changes between measured examples.
- Enter up to 50 favourite author handles separated by commas or spaces. **Сохранить настройки** records the list and two independent switches. Both switches start off. Enabling either one replaces the active channel for this project file.
- **Запоминать стиль при сохранении проекта** treats a successful Save in the editor as acceptance, including the save performed before naming a version. Duplicate edits and projects without visible pictures or native text add no sample. Merely opening, undoing or exporting does not teach a style.
- **Оформлять новые клипы и заголовки** applies the saved effect and fit on manual media insertion, and the saved colour, relative size and explicit native font settings to new titles. It preserves durations. Bulk imports and generated sequences can use **Применить стиль**, an undoable edit that skips locked tracks. Changing pace is optional and requires a continuous silent picture sequence as described in [Channel style memory](style_memory.md).
- To disable a project, clear both switches for its active channel and save the settings. **Удалить профиль** with confirmation removes that channel's measurements, authors and settings across projects. Reopen other open tabs after changing settings elsewhere.

Use the same profile from the CLI. The optional last command ranks an existing local [watchlist](trends.md) using the saved creators alongside the watchlist's interests. It opens the database read-only. No accounts or network requests are involved.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/style_memory.py" creators --channel "Studio tips" @studio @tutorials
python3 -B "$S/style_memory.py" inspect --channel "Studio tips"
python3 -B "$S/style_memory.py" recommend --channel "Studio tips" --db marketing/research/trends.sqlite3
```

Running `creators` without handles clears them. The editor uses `~/.local/share/reel-studio/styles`. Each profile stores its channel name, chosen handles, settings keyed by a fingerprint of the project path, and up to 50 distinct style samples. A file moved to a new path starts with both switches off. Reusing the original path inherits its settings. Media, clip text and raw paths stay out of the profile.
