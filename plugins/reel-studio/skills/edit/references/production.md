# Preproduction and media

## Script and shot list

Start from the user’s goal, verified facts and the material available. For a new concept, anchor the opening in one observable moment. Pair each spoken beat with a shot that proves or clarifies it. Give the viewer time to read product details and captions. End on a payoff or a single appropriate next action. Time a natural read before promising a duration. For an existing recording, preserve the speaker’s meaning and flag missing shots.

Write to `marketing/reels/<slug>/script.md`. Include time, spoken line, picture, text on screen and the asset or recording needed. Use a different filename when a transcript already exists.

## Collect assets

For fetch-media, use provided local files and authorized connected libraries. Check each candidate with `ffprobe`. Record duration, dimensions, provenance and use in `marketing/reels/<slug>/assets.md`. Keep originals in place and use absolute local paths in the edit plan. For a permitted direct video URL, verify the source and usage rights, save to a new path under `marketing/assets/` using the available download tool, and check its actual media streams. Do not fetch protected music from external links, including embedded music. Use user-provided or authorized library tracks, or the available Sound plugin for new original music when requested. A reference link can inform a shot brief without copying the footage.

For fetch-image, look up the primary source and verify reuse terms. These helper commands write to fresh names under `marketing/assets/` and support `--subject`. Keep attribution with the asset. A catalog search result alone does not grant permission to use a mark or photo.

```sh
python3 "$SKILL_DIR/scripts/fetch-image.py" stock "urban cycling" --n 2
python3 "$SKILL_DIR/scripts/fetch-image.py" logo python
python3 "$SKILL_DIR/scripts/fetch-image.py" url "$APPROVED_IMAGE_URL" --subject product
```

Review saved assets before use. The local renderer accepts raster images as inserts. Keep other formats as references or use an appropriate authorized conversion tool first.
