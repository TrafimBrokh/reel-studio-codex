# Search footage by what happens

Use a sentence to find moments even when the words never appear in the video. Build a [scene index](scenes.md) for user-selected clips, then add CLIP embeddings. Keep indexes and shot notes private. Only the explicit setup command downloads model files. It sends no project media.

## Setup

Set `S="$SKILL_DIR/scripts"`. Use Python with NumPy, ONNX Runtime and Hugging Face Tokenizers. The existing Reel Studio speech environment includes them and is detected automatically. For a separate environment install `python3 -m pip install numpy onnxruntime tokenizers` in a virtual environment. FFmpeg and curl are required.

```sh
python3 -B "$S/semantic.py" setup
```

This verifies about 156 MB of [quantized CLIP files](https://huggingface.co/Xenova/clip-vit-base-patch32/tree/6b7c523703ae26e39be4b03774966f8571c7f523) under `~/.local/share/reel-studio/models/clip-vit-base-patch32/`. The installer pins the model revision and checks each file by SHA-256. The weights and runtime have their own licenses.

## Find a shot

```sh
python3 -B "$S/scenes.py" index "kitchen.mov" "lunch.mp4" --max-span 1 --out shots
python3 -B "$S/semantic.py" index shots --out library
python3 -B "$S/semantic.py" search library "pouring coffee into a cup" --limit 4 --json --out selected
python3 -B "$S/studio.py" project.json --index selected --open
```

Use a fresh destination each time. The visual index uses the centered crop of one thumbnail per interval and works without speech, OCR or Vision. Prefer a short English description, translating a Russian visual query into English in Codex. For exact spoken or written phrases use the original language with `scenes.py search`.

For additional context, inspect the clips and write concise factual shot notes yourself or with Codex. Pass `--descriptions notes.json` to `semantic.py index`. Scene IDs must belong to the supplied index. Example notes file

```json
{"s00001":"The cook pours coffee into a cup.","s00003":"A hand picks up a phone."}
```

Ranking blends image similarity with matching descriptions and word overlap in labels, OCR and speech. The score is a ranking signal. The nearest frame can still be irrelevant. Check the original video around the returned start and end before cutting, especially for fast actions or events that differ only by direction. A still frame cannot establish their order.

The optional search output is an index of the selected hits in rank order. Open it in the editor's **Сцены** tab. Typing filters labels and notes. With CLIP installed, press Enter or **Найти по смыслу** for sentence search. English descriptions generally work best. Opening a plain scene index also works. The first search builds a temporary embedding cache in that session. For large libraries prepare it once using the CLI. The index contains thumbnails and references to original footage. It does not duplicate the video files.
