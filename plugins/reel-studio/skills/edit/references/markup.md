# Revise a marked frame

Capture the whole video canvas at the review time. Crop away app controls and keep the canvas aspect ratio. Save an untouched PNG, duplicate it and draw one thick circle or rectangle on the copy. Use the same dimensions for both. The script compares the pixels and uses the bounding box of the stroke. It never imports the marked screenshot as a video layer.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/markup.py" project.json "marked frame.png" --clean "original frame.png" \
  --at 1.2 --duration 1.5 --prompt "Blur this area" -o revisions/blur.json
python3 -B "$S/markup.py" project.json destination.png --color '#ff00ff' \
  --at 1.2 --clip title --prompt "Перемести заголовок сюда" -o revisions/title.json
python3 -B "$S/markup.py" project.json red-circle.png --at 1.2 \
  --prompt 'Add text "Early access"' -o revisions/label.json
python3 -B "$S/timeline.py" render revisions/blur.json --out previews/blur
```

Each command creates a separate editable [timeline](timeline.md). Choose a fresh JSON path. Without `--clean`, select a marker color absent from the picture. The default is red (`#ff0000`). With both options, only changed pixels near the chosen color count. The time comes from `--at` in seconds, default 0. Check that the screenshot matches that time. The tool does not search for matching frames.

| English or Russian instruction | Result |
| --- | --- |
| `Blur this area` or `Размой выделенную область` | Adds a silent, masked blur copy just above the selected shot. The rectangular blur stays fixed and stops at the shot boundary. |
| `Move title here` or `Перемести заголовок сюда` | Moves the entire text clip so its center at the review time lands at the mark center. Existing motion shifts with it. |
| `Add text "Sale"` or `Добавь текст «Скидка»` | Adds an editable title at the mark center. Quote the text and keep it under 201 characters. |

Use `--clip` for the relevant image, video or title ID when multiple candidates are active. New layers default to two seconds, capped at the end of the timeline. Blur requires a static layer transform without masks, effects, fades or picture keyframes. Keep the whole mark inside the shot. Verify coverage and legibility in the render. Blur alone cannot guarantee anonymity.

## Calling from Python

With the scripts folder on the import path, pass a trusted project with resolved media paths and inline images. The function returns a copy and writes no files.

```python
import base64
import json
from pathlib import Path
import markup
from project import validate

path = Path("project.json").resolve()
data = validate(json.loads(path.read_text(encoding="utf-8")), path.parent)
image = base64.b64encode(Path("red-circle.png").read_bytes()).decode("ascii")
edited = markup.revise(data, [{"screenshot": image, "at": 1.2, "prompt": 'Add text "Sale"'}])
```

Send 1–8 notes in order. Each requires `screenshot` and `prompt` (up to 500 characters). Optional keys match the CLI flags `clean`, `color`, `clip`, `at` and `duration`. Supply raw base64 PNG or JPEG strings, 16–4096 pixels per side, up to 8 MiB of base64 combined. Use a separate note per mark. Unsupported instructions and ambiguous selections raise `ValueError`. This is a fixed set of commands with no language model or OCR.
