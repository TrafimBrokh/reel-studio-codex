"""Build the silent website walkthrough using two real Wild North exports.

On a Mac with the editor prerequisites, run this from the repository root:
    python3 -B demo/make_review_demo.py --out work/review-demo
The new directory contains editable projects, reports, both exports, the
comparison video and a poster extracted from that video. No downloads.
"""
import argparse
from contextlib import ExitStack
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageColor, ImageDraw, ImageFont

import make_demo

SCRIPTS = Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import film_review
import timeline
import visual_qa

FF = ["ffmpeg", "-nostdin", "-v", "error", "-filter_threads", "1", "-threads", "2", "-n"]
FPS, DURATION = 30, 12
WIDTH, HEIGHT = 1280, 720
W, H, Y = 306, 544, 86
LEFT, RIGHT = 548, 890
INK, WHITE, MINT, ALERT = "#0B0E13", "#FFFDF4", "#80EBC6", "#FF907F"
MUTED, LINE = "#AAAFBC", "#30363F"


def generate(folder):
    """Produce the two exports and retain all source media for inspection."""
    clips = []
    for i, (name, seconds, *_) in enumerate(make_demo.SHOTS):
        path = folder / (name+".mp4")
        make_demo.render(i, path)
        clips.append(dict(id=name, track=0, kind="video", path=path.name,
                          speed=seconds/4, at=4*i, duration=4))
    clips.append(dict(id="heading", track=1, kind="text", text="WILD NORTH",
                      x=.76, y=.88, fontSize=64, color=WHITE, at=0, duration=DURATION))
    project = dict(version=2, name="Wild North", width=540, height=960, fps=FPS, clips=clips)
    source = folder/"project.json"
    source.write_text(json.dumps(project, indent=2)+"\n")
    video = timeline.render(project, folder, folder/"original")
    report = film_review.review(video, folder/"review", project=source, faces=False, fix=True)
    if not (report.get("repair") or {}).get("video"):
        raise ValueError(f"No repaired video was rendered. Inspect {folder}/review/review.json")
    return video, folder/"review/repair"/report["repair"]["video"], report


def box(project):
    raw = json.loads(project.read_text())
    data = timeline.validate(raw, project.parent)
    title = next(c for c in data["clips"] if c["id"] == "heading")
    return visual_qa.title_bounds(title, data["width"], data["height"])


def evidence(folder, report):
    before, after = report["quality"], report["repair"]["after"]

    def clipped(item):
        return sum(i["code"] == "title_clipped" for i in item["issues"])

    a, b = clipped(before), clipped(after)
    if not (a == 1 and b == 0 and not after["summary"]["truncated"]):
        raise ValueError("This walkthrough requires a verified title repair")
    original, fixed = box(folder/"project.json"), box(folder/"review/repair/project.json")
    if original[2] <= 1 or fixed[2] > visual_qa.SAFE[2]:
        raise ValueError("Expected these title bounds to demonstrate right-edge clipping")
    return dict(counts=(a, b), bounds=(original, fixed), samples=after["samples"])


@lru_cache(maxsize=32)
def font(size, variant=0):
    return ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", size, index=variant)


def ease(t):
    x = max(0, min(1, t))
    return x*x*(3-2*x)


def blend(a, b, t):
    return tuple(round(p+(q-p)*t) for p, q in zip(ImageColor.getrgb(a), ImageColor.getrgb(b)))


def logotype(frame):
    # The same three silhouettes as the Reel Studio toolbar mark.
    mark = Image.new("RGBA", (144, 144))
    pen = ImageDraw.Draw(mark)
    for points in (((1, 22.5), (9.5, 5), (13.5, 5), (5, 22.5)),
                   ((9, 22.5), (17.5, 5), (21.5, 5), (13, 22.5)),
                   ((17, 22.5), (22.5, 11), (28, 16.8))):
        pen.polygon([(x*5, y*5) for x, y in points], MINT)
    mark = mark.resize((36, 36), Image.Resampling.LANCZOS)
    frame.paste(mark, (65, 36), mark)
    draw = ImageDraw.Draw(frame)
    draw.text((111, 54), "Reel Studio", WHITE, font(25, 1), anchor="lm")


def layout(data):
    frame = Image.new("RGB", (WIDTH, HEIGHT), INK)
    logotype(frame)
    draw = ImageDraw.Draw(frame)
    draw.text((63, 193), "Keep titles", WHITE, font(82, 1), anchor="ls")
    draw.text((63, 272), "in frame.", MINT, font(82, 1), anchor="ls")
    draw.line((68, 447, 480, 447), LINE, 1)
    for edge, label, color, count in zip((LEFT, RIGHT), ("Original", "Repaired copy"),
                                          (ALERT, MINT), data["counts"]):
        draw.ellipse((edge, 48, edge+11, 59), color)
        draw.text((edge+23, 54), label, WHITE, font(24, 10), anchor="lm")
        suffix = "title" if count == 1 else "titles"
        draw.text((edge+W//2, 666), f"{count} clipped {suffix}", color, font(22, 10), anchor="mm")
    return frame


def text(frame, t, data):
    n = min(2, int(t//4))
    phase = ease((t-4*n)/.36)
    exit_ = ease((4*n+4-t)/.28) if n < 2 else 1
    alpha = min(phase if n else 1, exit_)
    draw = ImageDraw.Draw(frame)
    lines = (("The title runs past the right", "edge of the exported video."),
             ("Reel Studio moves the title", "inside the safe area on a copy."),
             (f"All {data['samples']} frames checked again.", "The original stays untouched."))[n]
    for i, line in enumerate(lines):
        draw.text((68, round(341+36*i+(1-alpha)*8)), line, blend(INK, WHITE, alpha),
                  font(27), anchor="ls")
    for i, label in enumerate(("Check the export", "Reposition the title", "Verify the copy")):
        color = MINT if i == n else MUTED
        y = 494+51*i
        draw.text((69, y), f"0{i+1}", color, font(18, 1), anchor="lm")
        draw.line((105, y, 132, y), color if i <= n else LINE, 2)
        draw.text((148, y), label, WHITE if i == n else MUTED, font(24, 10), anchor="lm")
    draw.text((68, 667), f"00:{int(t):02d}", WHITE, font(18, 10), anchor="lm")
    draw.text((480, 667), f"00:{DURATION:02d}", MUTED, font(18, 10), anchor="rm")
    for i in range(3):
        x = 138+93*i
        draw.rounded_rectangle((x, 666, x+85, 669), 2, LINE)
        amount = max(0, min(1, (t-i*4)/4))
        if amount:
            draw.rounded_rectangle((x, 666, x+round(85*amount), 669), 2, MINT)


def annotate(image, bounds, t, side):
    # Brackets follow the measured title, not a second rendering of the text.
    pen = ImageDraw.Draw(image, "RGBA")
    color = ImageColor.getrgb((ALERT, MINT)[side])
    amount = ease((t-(.16 if not side else 4.12))/.40)
    a, b, c, d = (round(f*z) for f, z in zip(bounds, (W, H, W, H)))
    x1, y1, x2, y2 = a-8, b-6, min(W-3, c+8), d+6
    strong = color + (round(255*amount),)
    for x, sign in ((x1, 1), (x2, -1)):
        for y, v in ((y1, 1), (y2, -1)):
            pen.line([(x, y+v*9), (x, y), (x+sign*11, y)], fill=strong, width=2)
    if side == 0:
        pen.line((W-2, y1, W-2, y2), strong, 3)
    if 3.8 <= t <= 8.6:
        opacity = min(ease((t-3.8)/.45), ease((8.6-t)/.6))
        x = round(visual_qa.SAFE[2]*W)
        y = round(visual_qa.SAFE[3]*H)
        guide = ImageColor.getrgb(MINT)+(round(210*opacity),)
        for k in range(0, y-2, 10):
            pen.line((x, k, x, k+4), guide, 1)
        for k in range(0, x-2, 10):
            pen.line((k, y, k+4, y), guide, 1)


def comparison(before, after, data, folder):
    movie = folder/"review-demo.mp4"
    backing = layout(data)
    mask = Image.new("L", (W, H))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W-1, H-1), 14, 255)
    with ExitStack() as stack:
        inputs = []
        for source in (before, after):
            cmd = FF+["-i", str(source), "-an", "-vf", f"scale={W}:{H}:flags=lanczos",
                      "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "pipe:1"]
            inputs.append(stack.enter_context(subprocess.Popen(cmd, stdout=subprocess.PIPE)))
        cmd = FF+["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS),
                  "-i", "pipe:0", "-an", "-c:v", "libx264", "-threads", "2", "-crf", "17",
                  "-movflags", "+faststart", "-pix_fmt", "yuv420p", str(movie)]
        encoder = stack.enter_context(subprocess.Popen(cmd, stdin=subprocess.PIPE))
        for n in range(DURATION*FPS):
            canvas = backing.copy()
            text(canvas, n/FPS, data)
            for i, (x, decoder) in enumerate(zip((LEFT, RIGHT), inputs)):
                raw = decoder.stdout.read(W*H*3)
                if len(raw) != W*H*3:
                    raise ValueError(f"Export {i} stopped at frame {n}")
                picture = Image.frombytes("RGB", (W, H), raw)
                annotate(picture, data["bounds"][i], n/FPS, i)
                canvas.paste(picture, (x, Y), mask)
            encoder.stdin.write(canvas.tobytes())
    if encoder.returncode or any(d.returncode for d in inputs):
        raise RuntimeError("Comparison encoding failed")
    subprocess.run(FF+["-ss", "2", "-i", str(movie), "-frames:v", "1", "-q:v", "2",
                       str(movie.with_suffix(".jpg"))], check=True)
    return movie


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Fresh working directory")
    folder = parser.parse_args().out.expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=False)
    before, after, report = generate(folder)
    print(comparison(before, after, evidence(folder, report), folder))


if __name__ == "__main__":
    main()
