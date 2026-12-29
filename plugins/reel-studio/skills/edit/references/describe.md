# Automatic scene descriptions

## Editor

Import a video using the file picker or drag it into the editor. One local worker analyzes imported videos in the background. Continue editing while **Сцены** shows the analysis status. Open the tab to see descriptions, search by words or hover for the full text. When CLIP is installed, **Найти по смыслу** searches imported shots together with the library supplied via `studio.py --index`.

The private project folder `.reel-studio/<project filename>/scenes/` holds thumbnails, labels, OCR and descriptions. The first semantic search also saves CLIP vectors there for imported videos. Reopening the project reuses these files while the import name, size and modification time stay unchanged. Failed analysis leaves the video available for editing. This applies to editor imports, while existing timeline sources can be indexed separately below.

## Command line

Index the selected videos into a fresh folder. Each scene gets an English `description` in `index.json`. The same text is included in `labels` for the editor and [semantic search](semantic.md). Existing source clips stay untouched.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/scenes.py" index "kitchen demo.mov" "lunch.mp4" --out "new shots"
python3 -B "$S/scenes.py" search "new shots" "pouring" --field description --json
python3 -B "$S/scenes.py" search "new shots" "наливает" --field visual
```

The indexer samples the beginning, middle and end of each interval. It estimates color, brightness and movement, checks Apple Vision labels and uses the verified local CLIP model when available. It keeps the middle thumbnail and discards the extra frames. A short interval can have only one sample. Movement describes visible features and does not establish camera direction.

- `--describe auto` is the default. It falls back to basic descriptions with a warning if CLIP is unavailable. Indexing never installs weights or sends footage anywhere.
- `--describe basic` skips CLIP. Add `--no-vision` on systems without macOS and Swift. With both classifiers disabled the descriptions cover visual changes and color only.
- `--describe clip` requires the [local CLIP setup](semantic.md). A candidate action needs strong agreement from at least two sampled frames. The vocabulary is limited, so the model can miss actions or misread similar poses.
- `--describe off` restores single-thumbnail indexing without descriptions.

Search English description words directly, or use `--field visual` for a small set of Russian aliases. Check the original shot before cutting. For precise descriptions, supply reviewed notes to `semantic.py index --descriptions` as described in [semantic search](semantic.md).
