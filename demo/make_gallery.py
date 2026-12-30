"""Build the Orbit and Form motion posters with editable Reel Studio v2 timelines.

Run on macOS with Xcode Command Line Tools, FFmpeg and Pillow 9.1 or later:
    python3 -B demo/make_gallery.py --out work/gallery

The output folder contains the editable projects plus two site-ready MP4/JPEG
pairs. All art is generated locally. No downloads or soundtracks are involved.
"""
import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
W, H, FPS = 720, 1280, 30
FF = ["ffmpeg", "-nostdin", "-v", "error", "-n"]

# A small orthographic renderer. Keep the shading code together here so both
# samples can be generated with the same dependencies as the Mac editor.
SPACE = r"""
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace std;
using V = float __attribute__((ext_vector_type(3)));
constexpr float tau = 6.28318530718f;
constexpr V sun = {-.48f, -.84f, .2529822f};

float dot(V a, V b) { return a.x*b.x + a.y*b.y + a.z*b.z; }
float sat(float v) { return clamp(v, 0.f, 1.f); }
float mix(float a, float b, float t) { return a+(b-a)*t; }
V mix(V a, V b, float t) { return a+(b-a)*t; }
float smooth(float a, float b, float t) {
    t = sat((t-a)/(b-a));
    return t*t*(3-2*t);
}
float band(float r, float lo, float hi, float softness) {
    return smooth(lo-softness, lo+softness, r)*smooth(hi+softness, hi-softness, r);
}
float sample2D(int x, int y) {
    uint32_t n = 1597334677u*uint32_t(x) + 3812015801u*uint32_t(y);
    n = (n^(n>>16))*2246822519u;
    return float(n^(n>>13))*(1.f/4294967296.f);
}
float noise(float u, float v) {
    int x=floor(u), y=floor(v);
    float a=smooth(0,1,u-x), b=smooth(0,1,v-y);
    return mix(mix(sample2D(x,y),sample2D(x+1,y),a), mix(sample2D(x,y+1),sample2D(x+1,y+1),a),b);
}
float clouds(float u, float v) {
    float a=.55f, n=0;
    for (int i=0;i<5;i++,a*=.5f) {
        n += a*(noise(u,v)-.5f);
        float next = u*1.6f - v*1.3f;
        v = u*1.3f + v*1.6f;
        u = next;
    }
    return n;
}
V sky(int x, int y, int w, int h) {
    float u=float(x)/w, v=float(y)/h;
    float n=clouds(u*3+71,v*7);
    float d=abs(v+.42f*u-.74f+.22f*n);
    float haze=exp(-6.f*d)*sat(.55f+1.6f*clouds(u*7,v*14)+n);
    V rgb = V{4,8,24} + V{22,58,108}*haze + V{5,17,42}*exp(-7.f*abs(v-.58f));
    // Cell-local stars with subpixel centers and a soft diffraction halo.
    int a=x/16, b=y/16;
    float seed=sample2D(a,b);
    if(seed>.54f) {
        float dx=(x%16)-3-10*sample2D(a+746,b), dy=(y%16)-3-10*sample2D(a,b+77);
        float r2=dx*dx+dy*dy;
        float g=pow((seed-.54f)/.46f,4.f);
        rgb += mix(V{123,170,215},V{255,242,208},sample2D(a+85,b)) *
            (.1f+g)*(exp(-r2/(.5f+g))+.14f*g*exp(-.12f*r2));
    }
    return rgb + (sample2D(x,y)-.5f)*4;
}

// Particle density separated into C, B, A and a very narrow outer ring.
float dust(float r) {
    float n = noise(125*r,3)*.65f + noise(415*r,6)*.35f;
    float material = band(r,1.13f,1.46f,.02f)*(.05f+.34f*n)
        + band(r,1.46f,1.84f,.005f)*(.61f+.39f*n)
        + band(r,1.86f,1.91f,.01f)*.16f*n
        + band(r,1.93f,2.20f,.006f)*(.34f+.50f*n)
        + band(r,2.26f,2.267f,.004f)*.63f;
    return material * (1-.7f*band(r,2.104f,2.124f,.004f));
}
V gas(float lat, float meridian) {
    float turbulence=clouds(5*meridian,lat*19);
    float y=lat+.065f*turbulence;
    float striation = .75f*noise(48*y,2)+.25f*noise(182*y,4);
    float zone = .62f*noise(9*y+23,9)+.32f*striation+.12f*turbulence;
    V base = mix(V{82,122,166},V{250,218,162},smooth(.18f,.61f,zone));
    return mix(base,V{255,244,218},smooth(.5f,.77f,zone))*(.84f+.32f*striation);
}
struct Scene {
    float c, s, tilt, ct, st, r, cx, cy, phase;
    V moon;
    Scene(int w, int h, float t) {
        phase=t*tau;
        float angle=-.49f-.095f*sin(phase);
        c=cos(angle); s=sin(angle);
        tilt=.29f+.10f*cos(phase-.65f);
        ct=cos(tilt); st=sin(tilt);
        r=w*(.366f-.050f*cos(phase));
        cx=w*(.50f-.055f*sin(phase));
        cy=h*(.57f+.033f*cos(phase));
        float a=phase+.45f;
        moon=V{2.52f*cos(a),1.27f*sin(a),2.18f*sin(a)};
    }
    V ray(float x, float y, V color) const {
        float u=((x-cx)*c+(y-cy)*s)/r, v=((y-cy)*c-(x-cx)*s)/r;
        float d2=u*u+v*v;
        float d=sqrt(d2), z=sqrt(max(0.f,1.f-d2));
        if (d>=1) {
            float gain=sat(.26f-.64f*u-.83f*v);
            color += V{96,135,202}*(.45f*exp(-14*(d-1))+.7f*exp(-112*(d-1)))*gain;
        } else {
            V normal={u,v,z};
            float lat=z*st-v*ct;
            float meridian=u*cos(phase)+(v*st+z*ct)*sin(phase);
            float light=sat(dot(normal,sun));
            // Follow the light ray to the ring plane to project its shadow.
            float hit=-lat/(-ct*sun.y+st*sun.z);
            V q=normal+sun*hit;
            if(hit>0) light *= 1.f-.8f*dust(sqrt(dot(q,q)));
            V albedo=gas(lat,meridian);
            color=V{7,15,37}+albedo*(.025f+.90f*sqrt(light));
            float edge=exp(-z*6);
            color += V{62,123,200}*edge*(.55f+light);
            color += V{14,40,81}*sat(.28f+.47f*v+.52f*u)*(1-z);
        }
        // Front to back visibility of the ring plane. Occult the far side
        // of the rings wherever the planet occludes the sun.
        float depth=v*ct/st, ring=sqrt(u*u+v*v/(st*st));
        if(ring>1.10f && ring<2.28f && (d>=1 || depth>z)) {
            V p={u,v,depth};
            float towards=dot(p,sun);
            float shadow=towards<0 ? smooth(.94f,1.05f,dot(p,p)-towards*towards) : 1;
            float weave=.85f+.11f*noise(91*ring,0)+.10f*noise(220*ring,7);
            V sand=mix(V{244,224,190},V{193,218,242},noise(8*ring,3));
            color=mix(color,mix(V{22,37,62},sand*weave,shadow),dust(ring));
            z=depth;
        }
        float dx=(u-moon.x)/.122f,dy=(v-moon.y)/.122f;
        if(dx*dx+dy*dy<1 && (moon.z>z || (d>1 && ring>2.27f))) {
            V normal={dx,dy,sqrt(max(0.f,1.f-dx*dx-dy*dy))};
            float light=sqrt(sat(dot(normal,sun)));
            color=V{12,23,48}+V{225,207,172}*light*(1+clouds(dx*5,dy*5)*.8f);
        }
        return color;
    }
};
int main(int argc, char **argv) {
    if(argc!=4) return 1;
    int w=atoi(argv[1]), h=atoi(argv[2]), n=atoi(argv[3]);
    vector<V> stars(w*h);
    vector<unsigned char> frame(w*h*3);
    for(int y=0;y<h;y++) for(int x=0;x<w;x++) stars[x+y*w]=sky(x,y,w,h);
    for(int f=0;f<n;f++) {
        Scene scene(w,h,float(f)/n);
        for(int y=0;y<h;y++) for(int x=0;x<w;x++) {
            int k=x+y*w;
            V rgb={0,0,0};
            for(float sy : {.25f,.75f}) for(float sx : {.25f,.75f})
                rgb+=.25f*scene.ray(x+sx,y+sy,stars[k]);
            for(int j=0;j<3;j++) frame[k*3+j]=clamp(rgb[j]+.5f,0.f,255.f);
        }
        if(fwrite(frame.data(),1,frame.size(),stdout)!=frame.size()) return 2;
    }
}
"""


def encode(target):
    return FF + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                 "-r", str(FPS), "-i", "pipe:0", "-an", "-c:v", "libx264",
                 "-threads", "3", "-pix_fmt", "yuv420p", "-preset", "veryfast",
                 "-crf", "13", "-movflags", "+faststart", str(target)]


def planet(target, seconds):
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        binary = Path(temp)/"planet"
        subprocess.run(["clang++", "-std=c++17", "-O3", "-ffast-math",
                        "-x", "c++", "-", "-o", binary], input=SPACE.encode(), check=True)
        with subprocess.Popen([binary, str(W), str(H), str(FPS*seconds)],
                              stdout=subprocess.PIPE) as painter:
            subprocess.run(encode(target), stdin=painter.stdout, check=True)
        if painter.returncode:
            raise RuntimeError("The planet renderer stopped unexpectedly")


def spaced(image, word, y, size, gap, color, index=5):
    """Letterspaced Avenir Next, drawn into a double-resolution title layer."""
    font = ImageFont.truetype("/System/Library/Fonts/Avenir Next.ttc", 2*size, index=index)
    widths = [font.getlength(char) for char in word]
    x = W - (sum(widths) + 2*gap*(len(widths)-1))/2
    pen = ImageDraw.Draw(image)
    for char, width in zip(word, widths):
        pen.text((x, 2*y), char, font=font, fill=color, anchor="lm")
        x += width+2*gap


def layer(folder, key, image, track, duration, **motion):
    path = key+".png"
    image.resize((W, H), Image.Resampling.LANCZOS).save(folder/path)
    return dict(id=key, track=track, kind="image", path=path,
                at=0, duration=duration, **motion)


def orbit_titles(folder, seconds):
    title = Image.new("RGBA", (W*2, H*2))
    cream = "#fff2d6"
    spaced(title, "ORBIT", 220, 126, 28, cream, 7)
    caption = Image.new("RGBA", title.size)
    spaced(caption, "SATURN", 108, 23, 12, cream)
    pen = ImageDraw.Draw(caption)
    for x in (318, 946):
        pen.line((x, 216, x+176, 216), fill=cream, width=2)
    return [layer(folder, "orbit-title", title, 1, seconds,
                  keyframes=[dict(t=seconds/2, scale=1.065), dict(t=seconds, scale=1)]),
            layer(folder, "saturn", caption, 2, seconds,
                  opacity=.8, keyframes=[dict(t=seconds/2, opacity=1),
                                         dict(t=seconds, opacity=.8)])]


PAPER, INK, RED, BLUE, GOLD = "#F6EBCF", "#16181B", "#FF4524", "#284ED0", "#FFB816"
TILE = 316


def form_titles(folder, seconds):
    """Draw four original geometric letters. Each has its own motion track."""
    letters = []
    for i, char in enumerate("FORM"):
        title = Image.new("RGBA", (W*2, H*2))
        draw = ImageDraw.Draw(title)
        x = (44, 178, 352, 508)[i]*2
        y = 172

        def box(x0, y0, x1, y1):
            return (x+2*x0, y+2*y0, x+2*x1, y+2*y1)

        if char == "F":
            draw.rectangle(box(0, 0, 44, 154), INK)
            draw.rectangle(box(0, 0, 132, 38), INK)
            draw.rectangle(box(0, 60, 109, 96), INK)
        if char == "O":
            draw.ellipse(box(0, -4, 162, 158), INK)
            draw.ellipse(box(44, 40, 118, 114), (0, 0, 0, 0))
        if char == "R":
            draw.rectangle(box(0, 0, 44, 154), INK)
            draw.rectangle(box(0, 0, 88, 110), INK)
            draw.polygon([(x+2*a,y+2*b) for a,b in
                          [(46,88), (96,82), (150,154), (94,154)]], INK)
            draw.ellipse(box(32, 0, 142, 110), INK)
            draw.ellipse(box(58, 36, 96, 74), (0, 0, 0, 0))
            draw.rectangle(box(44, 36, 77, 74), (0, 0, 0, 0))
        if char == "M":
            draw.polygon([(x+2*a, y+2*b) for a,b in
                          [(0,154),(0,0),(44,0),(84,70),(124,0),(168,0),
                           (168,154),(124,154),(124,78),(84,145),(44,78),(44,154)]], INK)
        keys = []
        for burst in (0, 3):
            start = burst+.22+i*.14
            for dt, dy in [(0,0),(.20,-36),(.46,4),(.59,-8),(.76,0)]:
                keys.append(dict(t=round(start+dt,2), y=.5+dy/H))
        letters.append(layer(folder, char, title, i+1, seconds, keyframes=keys))
    return letters


def specimen(i, phase):
    """Six interlocking motifs with shared edges, drawn at twice output scale."""
    edge = 2*TILE
    tile = Image.new("RGB", (edge, edge), (RED, INK, BLUE, PAPER, GOLD, RED)[i])
    draw = ImageDraw.Draw(tile)
    r = TILE

    def disc(x, y, d, fill):
        draw.ellipse((x-d, y-d, x+d, y+d), fill=fill)

    if i == 0:
        # Eight overlapping petals and an orbiting pollen grain.
        s = 102 + 27*math.cos(3*phase)
        for k in range(8):
            a = k*math.pi/4+phase/2
            disc(r+172*math.cos(a),r+172*math.sin(a),s,PAPER)
        disc(r,r,152,PAPER)
        disc(r,r,90,INK)
        disc(r+33*math.sin(phase),r-33*math.cos(phase),26,GOLD)
    elif i == 1:
        # Concentric arcs ride a diagonal wave.
        shift = 59*math.sin(phase)
        for k in range(16,-1,-1):
            disc(edge,edge,k*49+shift+72,PAPER if k%2 else INK)
        disc(196+shift,196-shift,107,GOLD)
    elif i == 2:
        # The central pupil sits above the rotating fan.
        a = phase/3
        for k in range(12):
            draw.pieslice((-148,-148,edge+148,edge+148),
                          math.degrees(a)+30*k, math.degrees(a)+30*k+15, PAPER)
        disc(r,r,140,INK)
        disc(r+39*math.cos(phase),r+39*math.sin(phase),75,RED)
    elif i == 3:
        # Offset paper discs form a moving stack of crescents.
        for k in range(4):
            dx = 60*math.cos(phase-k*.9)
            x = r+dx
            y = 144+k*104
            draw.ellipse((x-241,y-119,x+241,y+119), fill=INK if k%2 else RED)
    elif i == 4:
        # Tiled checkerboard waves.
        cuts = [0]+[k*r/2+77*math.sin(phase*2+k) for k in range(1,4)]+[edge]
        for j in range(4):
            for k in range(4):
                if (j+k)%2:
                    draw.rectangle((cuts[k],cuts[j],cuts[k+1],cuts[j+1]),INK)
    else:
        # A rotating paper star with a breathing core.
        points = []
        for k in range(24):
            a = math.tau*k/24-phase/2
            s = (120+44*math.sin(phase*2)) if k%2 else 290
            points.append((r+s*math.cos(a),r+s*math.sin(a)))
        draw.polygon(points, PAPER)
        disc(r,r,69,BLUE)
    return tile.resize((TILE,TILE),Image.Resampling.LANCZOS)


def print_frame(t):
    sheet = Image.new("RGB", (W,H), PAPER)
    for i in range(6):
        tile = specimen(i, math.tau*t)
        sheet.paste(tile, (44+TILE*(i%2), 270+TILE*(i//2)))
    return sheet


def shapes(target, seconds):
    count = FPS*seconds
    with subprocess.Popen(encode(target), stdin=subprocess.PIPE) as encoder:
        for index in range(count):
            encoder.stdin.write(print_frame(index/count).tobytes())
    if encoder.returncode:
        raise RuntimeError("The geometric animation failed to encode")


def finish(root, name, duration, poster):
    folder = root/name
    clips = [dict(id="scene", kind="video", path="scene.mp4", at=0,
                  track=0, duration=duration)]
    titles = orbit_titles if name == "orbit" else form_titles
    clips.extend(titles(folder, duration))
    project = dict(version=2, name=name.upper(), width=W, height=H, fps=FPS, clips=clips)
    path = folder/"project.json"
    path.write_text(json.dumps(project, indent=2)+"\n", encoding="utf-8")
    timeline = [sys.executable, "-B", SCRIPTS/"timeline.py"]
    subprocess.run(timeline+["check", path], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(timeline+["render", path, "--video-kbps", "1960",
                             "--out", folder/"render"], check=True, stdout=subprocess.DEVNULL)
    video = root/(name+".mp4")
    shutil.copyfile(folder/"render"/"export.mp4", video)
    subprocess.run(FF+["-ss", str(poster), "-i", video, "-frames:v", "1",
                       "-q:v", "2", root/(name+".jpg")], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Fresh output directory")
    dest = parser.parse_args().out.expanduser().absolute()
    if dest.exists() or dest.is_symlink():
        parser.error("Choose an unused output path")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        root = Path(temp)/"gallery"
        for name, duration, poster, painter in (("orbit",8,2,planet), ("form",6,2,shapes)):
            (root/name).mkdir(parents=True)
            painter(root/name/"scene.mp4", duration)
            finish(root, name, duration, poster)
        root.rename(dest)
    print(dest)


if __name__ == "__main__":
    main()
