# Audit a cut against a brief

Run the offline audit before delivery. Pass the original inputs in their original order to check selection. Add the finished file to measure the export separately.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/brief_report.py" "edit/project.json" \
  --brief '12 seconds, 9:16, 25 fps, order 2,1, title "Arrival", no music' \
  --media "first shot.mov" second.mov --size 1080x1920 --format mp4 \
  --export "edit/render/export.mp4" > "edit/delivery-report.json"
```

Python callers can pass a project path or v2 dictionary with absolute paths to `build_report(brief, project, output_path=None, *, media=None, size=None, format=None)`. The report lists each check with evidence, scope, expected and actual values. Read `unmet`, `unknown`, `assumptions` and `visualGaps` even after a successful command. Exit status indicates whether the audit ran. The report's `status` describes the checks.

The [director vocabulary](director.md) covers Russian and English. `manualReview` records zero-based, end-exclusive character spans requiring judgment without copying the brief. Free text, negation, complex instructions and competing values can be misread. Review the original brief too. Order uses the first appearance on the lowest visible visual track. Audio checks use stream presence, clip gain, keyframes and track settings. Text checks use editable layers. FFprobe verifies stream metadata including duration within one frame. It cannot establish authorship, intelligibility, content, visual fit or the identity of the rendered timeline.

## Optional stock for missing footage

Only with explicit approval and an existing [Pexels API key](stock.md), send a public query. The command checks for an uncovered interval or duration shortfall first. Review the returned creator, source page and terms. Replace the ID below with an approved result. The brief and local media stay on the machine.

```sh
python3 -B "$S/brief_report.py" edit/project.json --brief '12s' \
  --allow-pexels --pexels-query 'fog above a lake'
python3 -B "$S/brief_report.py" edit/project.json --brief '12s' \
  --allow-pexels --pexels-id 2499611 --copy "edit/lake cut"
```

The new directory contains `project.json`, `report.json`, `stock/clip.mp4` and `stock/credit.json`. The silent insert sits behind text on track zero. Each run fills at most the first gap, trimmed to whole frames without looping. Review remaining gaps, intentional backgrounds and the new ending before exporting. A gap means no enabled image or video covers the interval. The audit cannot identify missing subjects inside an existing shot.
