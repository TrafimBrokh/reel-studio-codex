"""Generate the original Wild North sample project locally with Pillow and FFmpeg."""
import argparse
import json
import math
import random
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw

W, H, FPS = 720, 1280, 30
PAD = 96
FF = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
SHOTS = [
    ("Dawn", 4, "WILD NORTH", "T H E   L A K E"),
    ("Summit", 3, "ASCENT", "T H E   R I D G E"),
    ("Dusk", 3, "NIGHTFALL", "T H E   C O A S T"),
]


def mix(a, b, t):
    return tuple(round(x + (y-x)*t) for x, y in zip(ImageColor.getrgb(a), ImageColor.getrgb(b)))


def gradient(stops):
    sky = Image.new("RGB", (W, H))
    pen = ImageDraw.Draw(sky)
    for (lo, color), (hi, other) in zip(stops, stops[1:]):
        for y in range(lo, hi):
            pen.line((0, y, W, y), mix(color, other, (y-lo)/(hi-lo)))
    return ImageChops.add(sky, Image.effect_noise(sky.size, 3).convert("RGB"), offset=-128)


class Plate:
    """Overscan the scenery and cache just the painted bounds of each layer."""
    def __init__(self, shift):
        self.shift = shift
        self.sheet = Image.new("RGBA", (W+2*PAD, H))
        self.pen = ImageDraw.Draw(self.sheet)

    def poly(self, points, color):
        self.pen.polygon([(x+PAD, y) for x, y in points], fill=color)

    def disc(self, x, y, radius, color):
        self.pen.ellipse((x+PAD-radius, y-radius, x+PAD+radius, y+radius), fill=color)

    def cache(self):
        bounds = self.sheet.getbbox()
        self.tile = self.sheet.crop(bounds)
        self.x, self.y = bounds[0]-PAD, bounds[1]
        del self.sheet, self.pen

    def paste(self, frame, t):
        frame.paste(self.tile, (self.x+round(self.shift*(t-.5)), self.y), self.tile)


def pine(layer, x, y, h, color, rng):
    layer.poly([(x-h*.009, y), (x, y-h), (x+h*.009, y)], color)
    for side in (-1, 1):
        for i in range(19):
            u = .05+i*.042
            width = (u+.12)*h*rng.uniform(.10, .20)*side
            top = y-h*(1-u)
            layer.poly([(x, top-.05*h), (x+width*.52, top+.012*h), (x+width, top+.08*h),
                        (x+width*.4, top+.06*h), (x+width*.6, top+.11*h), (x, top+.07*h)], color)


def ridge(layer, knots, color, rng, roughness=1, trees=0, floor=H):
    """Add successively smaller ridgeline details between hand-placed peaks."""
    def divide(a, b):
        x, y = a
        u, v = b
        if u-x <= 3:
            return [a]
        jitter = rng.uniform(-.7, .7)*(u-x)**.6*roughness
        m = ((x+u)/2, (y+v)/2+jitter)
        return divide(a, m) + divide(m, b)
    top = []
    for a, b in zip(knots, knots[1:]):
        top.extend(divide(a, b))
    top.append(knots[-1])
    layer.poly(top+[(top[-1][0], floor), (top[0][0], floor)], color)
    if trees:
        for x, y in top[::max(1, trees//12)]:
            pine(layer, x, y+4, rng.uniform(.26, 1.15)*trees, color, rng)


def water(sky, horizon, x, colors, rng):
    high, low, light = colors
    pen = ImageDraw.Draw(sky)
    for y in range(horizon, H):
        depth = (y-horizon)/(H-horizon)
        color = mix(high, low, depth**.8)
        pen.line((0, y, W, y), color)
    for _ in range(3600):
        y = rng.randrange(horizon, H)
        depth = (y-horizon)/(H-horizon)
        start = rng.randrange(W)
        width = rng.uniform(2, 45)*(.2+depth)
        glint = abs(start-x) < rng.random()*(80+depth*94)
        color = light if glint and rng.random() > depth else rng.choice([high, low])
        pen.line((start, y, start+width, y), color, width=1+int(depth*2))


def scene(index, rng):
    layers = []

    def layer(dx):
        result = Plate(dx)
        layers.append(result)
        return result

    if index == 0:
        sky = gradient([(0, "#52234d"), (315, "#e94850"), (520, "#ff9060"), (740, "#ffdf8c")])
        sun = layer(0)
        sun.disc(391, 505, 183, "#ffb565")
        sun.disc(391, 505, 169, "#ffeb99")
        cloud = layer(68)
        for x, y, width in [(85, 461, 192), (586, 357, 151), (505, 565, 170), (165, 312, 102)]:
            for _ in range(10):
                h = y + rng.randrange(-18, 19)
                w = width*rng.uniform(.25, 1)
                cloud.poly([(x-w, h), (x+w, h-2), (x-w*.2, h-6)], "#ffc17f")
        ridge(layer(-16), [(-96, 495), (106, 427), (298, 596), (382, 534),
                            (483, 619), (656, 478), (816, 516)], "#e35e4e", rng, 1.85, floor=742)
        ridge(layer(-32), [(-96, 615), (166, 564), (400, 688), (532, 599),
                            (713, 505), (816, 592)], "#ab394e", rng, floor=742)
        ridge(layer(-48), [(-96, 553), (94, 600), (375, 723), (579, 653),
                            (816, 613)], "#642445", rng, trees=18, floor=743)
        water(sky, 740, 391, ("#ffae65", "#371c54", "#ffedaa"), rng)
        banks = layer(-74)
        for points, floor in [([(-96, 578), (92, 705), (270, 763)], 766),
                              ([(524, 783), (703, 660), (816, 621)], 786)]:
            ridge(banks, points, "#352041", rng, trees=49, floor=floor)
        canoe = layer(132)
        canoe.poly([(275, 886), (350, 903), (448, 888), (422, 908), (311, 908)], "#1c152e")
        canoe.disc(354, 852, 8, "#1c152e")
        canoe.poly([(342, 897), (346, 865), (356, 860), (371, 898)], "#1c152e")
        canoe.poly([(355, 863), (379, 872), (385, 870), (377, 878), (355, 873)], "#1c152e")
        canoe.poly([(384, 863), (389, 863), (359, 926), (350, 926)], "#1c152e")
        for _ in range(26):
            x, y = rng.randrange(244, 415), rng.randrange(911, 943)
            canoe.poly([(x, y), (x+rng.randrange(6, 39), y), (x, y+2)], "#ffcf83")
    elif index == 1:
        sky = gradient([(0, "#072f54"), (424, "#4ebabe"), (683, "#ffdaac"), (H, "#c59494")])
        layer(8).disc(531, 430, 101, "#fff5d9")
        ridge(layer(-19), [(-96, 590), (66, 436), (220, 698), (506, 562),
                           (661, 475), (816, 679)], "#48768d", rng, 2.4)
        peak = layer(-31)
        ridge(peak, [(-96, 816), (165, 599), (290, 371), (445, 601), (482, 568),
                     (719, 805), (816, 682)], "#20416a", rng, 1.4)
        peak.poly([(115, 654), (290, 364), (301, 502), (271, 478), (279, 527),
                   (214, 631), (243, 539), (190, 583)], "#ffdab4")
        peak.poly([(290, 364), (390, 537), (330, 485), (356, 566), (294, 493)], "#a2d4d7")
        peak.poly([(477, 562), (523, 612), (483, 590), (399, 669)], "#ffdab4")
        ridge(layer(-64), [(-96, 612), (113, 707), (278, 900), (704, 664),
                           (816, 684)], "#126077", rng, trees=29)
        balloon = layer(130)
        balloon.poly([(474, 760), (493, 811), (516, 811), (534, 760)], "#743742")
        balloon.poly([(480, 760), (495, 806), (513, 806), (530, 760)], "#126077")
        balloon.poly([(490, 806), (518, 806), (516, 823), (493, 823)], "#532c3c")
        for radius, color in [(103, "#ab3140"), (87, "#f94d42"),
                              (58, "#ffad53"), (29, "#fb623e")]:
            balloon.pen.ellipse((504+PAD-radius, 548, 504+PAD+radius, 736), fill=color)
            balloon.poly([(504-radius, 642), (504+radius, 642),
                          (504+radius*.24, 777), (504-radius*.24, 777)], color)
    else:
        sky = gradient([(0, "#090f34"), (470, "#244690"), (820, "#eb84a1")])
        space = layer(0)
        for _ in range(500):
            x, y = rng.randrange(W), rng.randrange(758)
            space.disc(x, y, rng.choice([.35, .5, .75, 1.2]), rng.choice(["#ffeabd", "#788fd4"]))
        space.disc(221, 464, 121, "#abb8ec")
        space.disc(221, 464, 113, "#fff5d8")
        ridge(layer(-22), [(-96, 659), (63, 746), (193, 783), (364, 808), (605, 652),
                           (816, 709)], "#343471", rng, floor=820)
        water(sky, 820, 221, ("#7777c3", "#0c163a", "#ffe4da"), rng)
        bluff = layer(-72)
        ridge(bluff, [(302, 917), (385, 866), (452, 728), (592, 695),
                       (816, 631)], "#151b40", rng, 1.7, floor=918)
        bluff.poly([(477, 729), (494, 525), (531, 525), (554, 723)], "#ffd1b6")
        bluff.poly([(531, 525), (554, 723), (528, 726), (517, 525)], "#e29c99")
        for y in (588, 663):
            d = (y-525)*.1
            bluff.poly([(494-d, y), (531+d, y), (535+d, y+29), (491-d, y+29)], "#bc3954")
        bluff.poly([(479, 536), (548, 536), (545, 550), (481, 550)], "#181637")
        bluff.poly([(489, 490), (536, 490), (536, 536), (489, 536)], "#181637")
        bluff.poly([(478, 492), (513, 458), (546, 492)], "#e34454")
        bluff.poly([(494, 499), (530, 499), (530, 529), (494, 529)], "#fff1bd")
        bluff.disc(508, 515, 12, "#fff9db")
    forest = layer(-151)
    ridge(forest, [(-96, 895), (220, 1131), (377, 1196), (612, 1070), (816, 914)],
          "#10172c", rng, 1.8, trees=64)
    for x, h in [(-23, 479), (47, 343), (124, 234), (175, 116), (578, 216), (677, 424), (749, 557)]:
        pine(forest, x, 1145, h, "#10172c", rng)
    for item in layers:
        item.cache()
    return sky, layers


def render(index, target):
    _, seconds, _, _ = SHOTS[index]
    sky, layers = scene(index, random.Random(index))
    command = FF + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                    "-i", "pipe:0", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-preset", "veryfast", "-crf", "17", "-movflags", "+faststart", str(target)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for n in range(seconds*FPS):
            t = n/(seconds*FPS-1)
            frame = sky.copy()
            for item in layers:
                item.paste(frame, t)
            draw = ImageDraw.Draw(frame, "RGBA")
            if index in (0, 2):
                cx, horizon = (391, 740) if index == 0 else (221, 820)
                for k in range(90):
                    x = cx + 62 * math.cos(k*10.4) + 10 * math.sin(k+t*8)
                    y = horizon + 16 + (k*43 % 130)
                    sparkle = round(110 * (1+math.sin(11*t+k)))
                    draw.line((x, y, x+3+k%12, y), fill=(255, 242, 210, sparkle), width=2)
            if index == 2:
                # Sweep a soft beam in sync with the moving headland.
                x = 499 + round(-72*(t-.5))
                y = 515 + 148*math.sin(4*t+2.25)
                for k in range(x):
                    u = k/640
                    top = 508 + (y-561)*u
                    bottom = 520 + (y-456)*u
                    draw.line((x-k, top, x-k, bottom),
                              fill=(255, 231, 173, round(114*(1-u)**1.5)))
            else:
                for k, (x, y, r) in enumerate([(168, 408, 11), (218, 371, 17), (272, 418, 9)]):
                    x += 220*t
                    y -= 57*t
                    lift = math.sin(11*t+3*k)*r*.4
                    draw.polygon([(x-r, y-lift), (x-r*.36, y-2), (x, y), (x+r*.3, y-4),
                                  (x+r, y-lift-3), (x+r*.35, y), (x, y+4)], "#111c35")
            encoder.stdin.write(frame.tobytes())
    if encoder.returncode:
        raise RuntimeError(f"Encoding failed for {target.name}")


def build(directory):
    clips, start = [], 0
    for i, (name, seconds, title, caption) in enumerate(SHOTS):
        path = f"{name}.mp4"
        render(i, directory/path)
        timing = dict(at=start, duration=seconds)
        clips.append(dict(id=name, track=1, kind="video", path=path, **timing))
        clips.append(dict(id=f"title-{i}", track=2, kind="text", text=title,
                          fontSize=127, y=.155, color="#FFF4D8", fadeOut=.32,
                          keyframes=[dict(t=seconds, scale=1.07, y=.145)], **timing))
        clips.append(dict(id=f"label-{i}", track=3, kind="text", text=f"0{i+1}     /     {caption}",
                          fontSize=38, y=.215, color="#FFFFFF", fadeOut=.32, **timing))
        start += seconds
    # Long, filtered swells of noise. No recordings or samples are needed.
    source = f"anoisesrc=color=pink:amplitude=0.5:seed=977:d={start}:r=48000"
    filters = ("highpass=f=90,lowpass=f=4200,tremolo=f=0.23:d=0.86,"
               f"afade=t=in:d=0.6,afade=t=out:st={start-1}:d=1")
    subprocess.run(FF+["-f", "lavfi", "-i", source, "-af", filters, str(directory/"Waves.wav")],
                   check=True)
    clips.append(dict(id="waves", track=0, kind="audio", path="Waves.wav", volume=.50,
                      at=0, duration=start))
    project = dict(version=2, name="Wild North", width=1080, height=1920, fps=FPS,
                   background="#10172C", clips=clips)
    (directory/"project.json").write_text(json.dumps(project, indent=2)+"\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New folder for all sample media")
    args = parser.parse_args()
    target = args.out.expanduser().absolute()
    if target.exists() or target.is_symlink():
        parser.error("Choose a new directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        folder = Path(tmp)/"project"
        folder.mkdir()
        build(folder)
        folder.rename(target)
    print(target/"project.json")


if __name__ == "__main__":
    main()
