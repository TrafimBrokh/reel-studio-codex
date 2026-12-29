# Color adjustment layers

Place a color correction over several lower tracks for part of the edit, while retaining the original clips, their audio and the upper tracks. The helper generates a new editable project with silent video caches that work in the existing editor and renderer.

Save this example as `layers.json` for a project at least four seconds long. Track numbers are zero-based. The bottom two tracks receive a warm look for three seconds. Titles on track 2 or higher keep their original colors.

```json
[
  {
    "above": 1, "at": 1, "duration": 3, "opacity": 0.65,
    "fadeIn": 0.2, "fadeOut": 0.2,
    "grade": {"preset": "amber", "contrast": 1.05, "shadows": 0.12}
  }
]
```

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/adjust.py" project.json --layers layers.json -o warm
python3 -B "$S/studio.py" warm/project.json --open
python3 -B "$S/timeline.py" render warm/project.json -o exports/warm
```

- Each entry affects visual layers from track 0 through `above` inclusive. Higher adjustments include earlier ones. For equal track numbers, list entries in application order.
- Use seconds on the output timeline. Omit timing to affect the whole project. Opacity ranges from 0 to 1. Fade durations use seconds. See [grade controls](grade.md) for all settings. Local LUT paths resolve relative to the recipe.
- Hidden tracks are excluded when the cache is built. Refresh the adjustment after changing track visibility, a lower clip, the canvas or the frame rate. After saving edits, close the editor, update `warm/layers.json` and run the following command. The new project preserves edits to source clips, removes any clips marked `adjustmentCache` and regenerates them from the recipe. Use an empty list to strip all adjustments.

```sh
python3 -B "$S/adjust.py" warm/project.json --layers warm/layers.json -o warm-revised
```

Keep the working JSON and recipe. The export sidecar may omit cache markers. Avoid moving the generated clips or changing their source offset. The lower composite is encoded to SDR H.264 before grading, so cache creation costs rendering time and an extra encode. Always inspect the final export.
