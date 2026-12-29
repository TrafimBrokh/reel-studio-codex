# Generate a still for the timeline

Use this workflow when the user asks for an original generated shot or transparent graphic. For a supplied still, skip generation. The CLI prepares a brief and places artwork locally. Codex calls ImageGen.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/artwork.py" brief edit/project.json --prompt "Overhead view of an open notebook in morning light" --at 2 --duration 1.8 --zoom 1.06 --out brief
```

1. Read `brief/imagegen.json`. Check the prompt and requested background. Send just these arguments to the Codex `image_gen` tool. Keep `placement.json`, project files and private footage local. Do not send project data as a reference. If the tool is unavailable, report the pending generation step.
2. Use the tool's saved image path as `ART`. If it returns an inline image, save the original image bytes under a fresh filename in the project workspace. Inspect the result. Use the tool again for visual corrections.
3. Insert the result and render a new version.

```sh
python3 -B "$S/artwork.py" apply edit/project.json brief "$ART" -o new-edit
python3 -B "$S/timeline.py" render new-edit/project.json -o new-render
```

Full-frame artwork is center cropped. For a cutout, add `--overlay --scale 0.32 --x 0.75 --y 0.3` to the brief. The image must have visible and transparent pixels. Use PNG, JPEG or still WebP. The aspect ratio is a composition hint. Inspect the result after cropping. Zoom is the final scale multiplier. Artwork uses the next higher track by default. Choose `--track N` to keep captions above it. Placement uses output seconds and may extend the timeline. Original media remains linked. Keep the generated still beside the new JSON. Generation depends on access to ImageGen and may consume its allowance.
