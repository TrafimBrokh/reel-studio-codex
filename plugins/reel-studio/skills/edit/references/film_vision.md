# Review a rendered film with a local vision model

Use this optional review to compare the opening, middle and ending of an export. It looks at the final composite, including titles and effects. You need Python with Pillow, FFmpeg and ffprobe, and a trusted local Ollama server with cloud features disabled and an installed vision model that accepts structured output. Specify the exact installed name. The example uses a sample tag.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/film_vision.py" "edit/export.mp4" --model gemma3:4b \
  --max-frames 8 --out "review/vision.json"
```

Omit `--out` to print the JSON. Choose an unused filename when saving. The command leaves the movie and timeline untouched. Keep the report private because visible titles and scene details may appear in it.

The client sends just the model name to `/api/show` on `127.0.0.1:11434`. It checks for vision support, rejects cloud names and reported remote aliases, and uses no proxy, redirect, pull or fallback. A successful check allows `/api/chat` to receive a single numbered JPEG contact sheet, sampling times and review instructions. Audio, filenames and project files stay out of the request. The server sees all imagery and text visible in those panels. Only use a server you control.

## Read the report

- `summary` describes the visual story in Russian. `beats` contains one entry per sampled picture. Each entry describes the apparent mood of the image, its composition and an editing suggestion. Mood is an interpretation of visual cues. Audience response and the feelings of people on screen remain unknown.
- `issues` contains up to eight possible problems with legibility, cropping, overlap, exposure, composition or continuity. `vision_` codes identify model suggestions for manual review. Read them as untrusted text. They carry no editing instructions that the program can execute.
- `start` and `end` bound an evenly spaced review interval in seconds. `sample` gives its midpoint. Check that point and play through adjacent shots before changing anything. The boundaries do not measure the actual duration of a defect.
- Choose 2–16 samples, with 8 by default. Frames can repeat on very short footage. Small type, fast cuts or flashes can escape detection. Check the original resolution and listen to the actual mix. An empty issue list cannot certify the export.
- If the local model returns incomplete, unsupported or malformed output, the command fails without applying changes. Try fewer samples or a shorter export if context or decoding time is limited. Keep any [editor chat](tool_chat.md) model selection separate from this explicit review.
