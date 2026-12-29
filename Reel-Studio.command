#!/bin/sh
# Double-click to open the demo, or pass --new or an existing project file.
set -eu
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
scripts="$root/plugins/reel-studio/skills/edit/scripts"
if [ -x "$root/.venv/bin/python3" ]; then
    python="$root/.venv/bin/python3"
else
    python=python3
fi
if ! "$python" -c 'from PIL import Image, ImageFont' 2>/dev/null; then
    echo "Install Python 3 and Pillow first. See README.md in $root." >&2
    exit 1
fi
for tool in ffmpeg ffprobe swiftc; do
    command -v "$tool" >/dev/null || { echo "Missing $tool. See README.md in $root." >&2; exit 1; }
done
case "${1:-}" in
    "")
        dir="$root/work/wild-north"
        if [ ! -f "$dir/project.json" ]; then
            echo "Building Wild North on this Mac…"
            "$python" -B "$root/demo/make_demo.py" --out "$dir"
        fi
        if [ ! -e "$dir/index" ]; then
            "$python" -B "$scripts/scenes.py" index "$dir/Dawn.mp4" "$dir/Summit.mp4" "$dir/Dusk.mp4" --out "$dir/index" ||
                echo "Scene search unavailable. Opening the editor without it." >&2
        fi
        set -- "$dir/project.json"
        if [ -f "$dir/index/index.json" ]; then
            set -- "$@" --index "$dir/index"
        fi
        ;;
    --showcase)
        dir="$root/work/showcase"
        if [ ! -f "$dir/project.json" ]; then
            echo "Building Wild North with motion transitions and a sound cue…"
            "$python" -B "$root/demo/make_showcase.py" --out "$dir"
        fi
        shift
        set -- "$dir/project.json" "$@"
        ;;
    --new)
        mkdir -p "$root/work"
        dir=$(mktemp -d "$root/work/edit.XXXXXXXX")
        "$python" -B "$scripts/project.py" -o "$dir/project.json"
        shift
        set -- "$dir/project.json" "$@"
        ;;
esac
echo "Keep this window open while editing. Save with Cmd+S. Stop with Ctrl+C."
exec "$python" -B "$scripts/studio.py" "$@" --open
