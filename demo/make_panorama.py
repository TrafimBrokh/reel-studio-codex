"""Render a silent looping panorama from original procedural artwork.

Requires FFmpeg with libx264 and Pillow 9.1+. Choose an empty output folder.
    python3 -B demo/make_panorama.py --out work/panorama
"""
import argparse
import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter

W, H, FPS, SECONDS = 1920, 960, 24, 10
SUN, SKYLINE, RADIUS, LAKE = 1396, 365, 106, 604
SIZE = W, H
TAU = math.tau
LANCZOS = Image.Resampling.LANCZOS


def rgb(color):
    return ImageColor.getrgb(color) if isinstance(color, str) else color


def mix(a, b, t):
    return tuple(round(i + (j-i) * t) for i, j in zip(rgb(a), rgb(b)))


def smooth(t):
    x = max(0, min(1, t))
    return x*x*(3-2*x)


def field(fn):
    """Sample low-frequency light and atmospheric effects."""
    small = Image.new("L", (W//5, H//5))
    small.putdata([round(fn(x, y)*255) for y in range(0, H, 5) for x in range(0, W, 5)])
    return small.resize(SIZE, Image.Resampling.BICUBIC)


def sky():
    sky = Image.new("RGB", SIZE)
    draw = ImageDraw.Draw(sky)
    stops = [(0,"#262947"), (170,"#73426b"), (320,"#dd6572"),
             (438,"#ff8b57"), (564,"#ffce87"), (LAKE,"#ffdca4")]
    for (a, top), (b, bottom) in zip(stops, stops[1:]):
        for y in range(a,b):
            draw.line((0,y,W,y), mix(top,bottom,(y-a)/(b-a)))
    for radius, color, strength in ((570,"#ff612b",.45), (324,"#ffad38",.6),
                                    (186,"#ffcf60",.76), (120,"#ffeb8a",.9)):
        mask = field(lambda x,y: strength * smooth(1 - (math.hypot(x-SUN, y-SKYLINE) - 103) / (radius-103)))
        sky.paste(rgb(color), (0,0,W,H), mask)
    draw.ellipse((SUN-RADIUS, SKYLINE-RADIUS, SUN+RADIUS, SKYLINE+RADIUS), "#fff5b4")
    return sky


def rough(points, rng, roughness=.15, step=1):
    """Midpoint displacement, with smaller crevices at each step."""
    def segment(a, b):
        x1,y1 = a
        x2,y2 = b
        if x2-x1 <= step:
            yield a
        else:
            x = (x1+x2)//2
            y = round((y1+y2)/2 + rng.gauss(0, (x2-x1)**.79 * roughness))
            yield from segment(a,(x,y))
            yield from segment((x,y),b)
    result = []
    for a,b in zip(points, points[1:]):
        result.extend(segment(a,b))
    return result+[points[-1]]


def clouds(seed, groups, color, rim):
    """Paint long broken clouds, illuminated from their lower edges."""
    rng = random.Random(seed)
    layer = Image.new("RGBA", (W+64, LAKE))
    draw = ImageDraw.Draw(layer)
    for x,y,w,h in groups:
        x += 32
        for _ in range(25):
            k = rng.gauss(.48,.26)
            xx = round(x+w*k)
            yy = round(y+rng.gauss(0,h*.38)-k*h*.18)
            r = max(3,round(w*rng.uniform(.016,.14)))
            draw.line((xx-r,yy,xx+r,yy-1), rng.choice((color,rim)), rng.choice((1,1,1,2)))
        heights = [(x,y)]
        for i in range(1,14):
            k = i/14
            heights.append((x+round(w*k),round(y-h*math.sin(math.pi*k)**2*rng.uniform(.32,.92))))
        heights.append((x+w,y-2))
        top = rough(heights,rng,.11)
        base = rough([(x,y),(x+w//2,y+2),(x+w,y-2)],rng,.037)
        draw.polygon(top+base[::-1], color)
        draw.line(base,rim,1)
        for i in range(18):
            r = rng.randrange(3,max(4,w//7))
            xx = rng.randrange(x,x+w-r)
            yy = y+rng.randrange(-2,6)
            draw.line((xx,yy,xx+r,yy),rim if i%4==0 else color)
    layer = layer.filter(ImageFilter.GaussianBlur(.52))
    x0, y0, x1, y1 = layer.getbbox()
    tile = layer.crop((x0-1,y0,x1+1,y1))
    # Cross-fade neighbouring samples for slow, sub-pixel cloud motion.
    shifted = ImageChops.offset(tile,1,0)
    return x0-33, y0, tile, shifted


def pine(draw, x, bottom, height, ink, rng):
    """Narrow spruce silhouette with individually irregular branch whorls."""
    y = bottom-height
    lean = rng.uniform(-.046,.046)*height
    width = rng.uniform(.097,.168)*height
    for side in (-1,1):
        tree = [(x+lean,y)]
        k = .04
        while k<.98:
            reach = width*k**.74*rng.uniform(.64,1.19)*side
            mid = x+lean*(1-k)
            base = y+k*height
            tree += [(mid+reach*.57, base), (mid+reach*.93,base+height*.05),
                     (mid+reach*.67, base+height*.041), (mid+reach,base+height*.069),
                     (mid+reach*.29,base+height*.039)]
            k += rng.uniform(.028,.075)
        draw.polygon(tree+[(x,bottom)],ink)
    draw.polygon([(x+lean,y),(x-height*.012,bottom+height*.065),
                  (x+height*.012,bottom+height*.065)],ink)


def ridge(layer, knots, shade, sunlit, rng, trees=0, facets=False):
    """A rocky silhouette with slopes lit on the side facing the sun."""
    points = rough(knots,rng,.32 if facets else .19)
    draw = ImageDraw.Draw(layer)
    samples = [mix(shade,sunlit,math.exp(-((x-SUN)/279)**2)) for x,y in points]
    for (x,y), color in zip(points,samples):
        draw.line((x,y,x,H),color)
    if facets:
        bounds = layer.getchannel("A")
        for i,(x,y) in enumerate(knots[1:-1],1):
            if y>=min(knots[i-1][1],knots[i+1][1]):
                continue
            side = 1 if x<SUN else -1
            right = x+side*rng.randint(27,65)
            left = x+side*rng.randint(1,7)
            color = samples[x-knots[0][0]]
            for _ in range(11):
                start = rng.randint(min(left,right),max(left,right))
                k = start-knots[0][0]
                if not 0 <= k < len(points):
                    continue
                y0 = points[k][1]
                width = rng.randint(4,17)
                length = rng.randint(19,80)
                path = [(start,y0),(start+width*side,y0+width+4),
                        (start+side*(width+6),y0+13),(start+side*(length*.7),y0+length*.68),
                        (start+side*width,y0+length//3),(start-side*8,y0+length)]
                draw.polygon(path, mix(color,"#ffc395",rng.uniform(.09,.24)))
        layer.putalpha(bounds)
    if trees:
        i = 0
        while i<len(points):
            x,y = points[i]
            length = rng.uniform(.23,1)*trees*(.75+.23*math.sin(.043*x))
            if length<14:
                draw.polygon([(x-2,y+3),(x,y-length),(x+2,y+3)],samples[i])
            else:
                pine(draw,x,y+3,length,samples[i],rng)
            i += max(1,round(rng.random()*length*.10))
    return points


def mountains(rng):
    layer = Image.new("RGBA", SIZE)
    ridge(layer,[(0,380),(670,325),(980,405),(1070,365),(1217,461),(1272,433),
        (1326,476),(1384,464),(1415,483),(1485,443),(1540,464),(1631,365),
        (1714,395),(1809,335),(1920,322)], "#a94c67","#ffac63",rng,facets=True)
    ridge(layer,[(0,430),(680,250),(822,318),(938,363),(1010,346),(1150,480),
        (1182,454),(1208,476),(1240,472),(1365,516),(1432,509),(1495,470),
        (1520,479),(1597,438),(1697,338),(1712,352),(1775,315),(1833,350),
        (1920,230)],"#713961","#ed7d59",rng,facets=True)
    ridge(layer,[(0,421),(710,305),(888,332),(958,415),(1032,437),(1124,495),
        (1175,493),(1280,539),(1320,542),(1397,576),(1498,522),(1568,501),
        (1615,462),(1654,472),(1728,439),(1767,397),(1920,308)],
        "#4c2b54","#d06159",rng,trees=8)
    ridge(layer,[(0,500),(677,327),(802,370),(854,385),(973,454),(1065,480),
        (1151,551),(1248,545),(1323,576),(1397,593),(1438,575),(1511,568),
        (1654,490),(1703,469),(1758,479),(1920,400)],
        "#342349","#a84854",rng,trees=15)
    ridge(layer,[(0,540),(786,435),(932,454),(1100,550),(1147,547),
        (1246,596),(1357,604),(1413,603),(1582,560),(1714,507),(1920,476)],
        "#251e40","#803656",rng,trees=15)
    return layer.crop((0,0,W,LAKE))


def lookout(layer, x, y):
    """Timber fire lookout with an antenna, railings and climbing stairs."""
    scale = 3
    base = Image.new("RGBA",(210*scale,220*scale))
    draw = ImageDraw.Draw(base)
    ink = "#16182e"
    def pts(a):
        return [(int((105+i)*scale),int((205+j)*scale)) for i,j in a]

    def line(*points,w=2,fill=ink):
        draw.line(pts(points),fill,round(w*scale),joint="curve")

    def poly(*points,fill=ink):
        draw.polygon(pts(points),fill)

    for d in (-1,1):
        line((d*39,2),(d*29,-95),w=5)
        line((d*33,-10),(-d*31,-48),(d*30,-90),w=3)
        line((d*15,12),(d*13,-95),w=3)
    line((-34,-49),(34,-49),w=4)
    line((-34,-46),(34,-46),w=1)
    for a,b,c in ((-66,-34,1),(-32,-12,-45)):
        for jail in (0,-11):
            line((a,c+jail),(b+32,c-46+jail),w=2 if not jail else 1)
        for i in range(13):
            xx = a+(b+32-a)*i/12
            yy = c-i*46/12
            line((xx,yy),(xx+4,yy),w=2)
            if i%3==0:
                line((xx,yy),(xx,yy-11),w=1)
    line((-51,-93),(51,-93),w=6)
    line((-49,-108),(49,-108),w=1.6)
    line((-49,-102),(49,-102),w=1)
    for i in range(-48,49,8):
        line((i,-108),(i,-94),w=1.3)
    poly((-32,-94),(32,-94),(32,-132),(-32,-132))
    poly((-30,-110),(30,-110),(30,-127),(-30,-127),fill="#cc5128")
    for pos in (-29,-20,-11,-2,7,16):
        fill = "#ffd773" if pos<7 else "#ff8c43"
        poly((pos,-112),(pos+7,-112),(pos+7,-126),(pos,-126),fill=fill)
    line((-32,-121),(32,-121),w=1)
    poly((-43,-129),(43,-129),(10,-147),(-10,-147))
    line((-43,-129),(-9,-147),(10,-147),w=1.5,fill="#ec7041")
    line((16,-131),(16,-184),w=1.5)
    line((10,-173),(23,-173),w=1)
    line((-16,-136),(-16,-150),w=4)
    line((-23,-136),(-23,-159),w=1)
    line((-37,-94),(-29,-84),w=3)
    line((37,-94),(29,-84),w=3)
    layer.alpha_composite(base.resize((210,220),LANCZOS),(x-105,y-205))


def shoreline(layer, bank, x, y, slope):
    # Break the near edge of each promontory into horizontal reflections.
    strip = Image.new("RGBA", SIZE)
    draw = ImageDraw.Draw(strip)
    rng = random.Random(x)
    for row in range(y-3, H):
        cut = x + (row-y) / slope + rng.gauss(0,5)
        if slope > 0:
            bank.paste((0,0,0,0),(0,row,min(W,round(cut)),row+1))
        else:
            bank.paste((0,0,0,0),(max(0,round(cut)),row,W,row+1))
        if row-y < 145:
            color = bank.getpixel((x,y-5))
            draw.line((x+rng.randint(-6,6),row,cut,row),color[:3]+(round(85*(1-smooth((row-y)/140))),))
    layer.alpha_composite(strip)
    layer.alpha_composite(bank)


def shaded_shores(rng):
    layer = Image.new("RGBA", SIZE)
    bank = Image.new("RGBA",SIZE)
    ridge(bank,[(0,206),(429,315),(664,394),(758,430),(900,465),(1009,533),
                 (1094,542),(1185,611),(1316,642),(1341,668)],
          "#15203c","#823658",rng,trees=32)
    shoreline(layer,bank,1341,667,-0.18)
    bank = Image.new("RGBA",SIZE)
    ridge(bank,[(0,240),(350,250),(706,387),(854,490),(962,545),(1049,557),
                 (1108,611),(1202,652),(1251,698)],
          "#12182f","#502341",rng,trees=58)
    shoreline(layer,bank,1251,695,-0.34)
    bank = Image.new("RGBA",SIZE)
    ridge(bank,[(1475,653),(1564,589),(1668,539),(1761,463),(1858,404),(1920,406)],
          "#141c37","#682944",rng,trees=42)
    shoreline(layer,bank,1475,659,0.2)
    bank = Image.new("RGBA",SIZE)
    ridge(bank,[(1449,698),(1511,647),(1613,625),(1678,602),(1831,466),(1920,433)],
          "#15182e","#3d223e",rng,trees=60)
    shoreline(layer,bank,1449,714,.39)
    # Shorelines taper to fine points on the water.
    draw = ImageDraw.Draw(layer)
    for i,(xx,yy,side,color) in enumerate([(1341,653,-1,"#612a48"),(1251,681,-1,"#351e38"),
                                            (1475,644,1,"#58263e"),(1449,692,1,"#412440")]):
        for j in range(5):
            y = yy+3*j
            draw.line((xx-side*rng.randint(0,32),y,xx+side*rng.randint(35,125),y),color,j%3+1)
    return layer


def foreground(rng):
    layer = Image.new("RGBA",SIZE)
    ridge(layer,[(0,182),(316,266),(547,386),(682,459),(776,529),(876,585),
                 (912,599),(962,644),(1031,709),(1110,735),(1190,802),(1260,842)],
          "#0f1528","#271831",rng,trees=68)
    for row in range(830,H):
        layer.paste((0,0,0,0),(1260-3*(row-830),row,W,row+1))
    ridge(layer,[(0,300),(232,336),(543,461),(778,563),(969,674),(1074,795),(1220,865),
                 (1310,947),(1414,888),(1509,728),(1550,694),(1598,671),(1659,670),
                 (1711,640),(1784,569),(1844,528),(1920,485)],
          "#0b1020","#19152b",rng,trees=28)
    draw = ImageDraw.Draw(layer)
    for x,y,height in [(1137,824,166),(1110,818,222),(1153,845,138),(1209,875,103),
                       (1720,638,114),(1742,627,94),(1795,595,225),(1850,549,178),
                       (1894,570,307),(1914,530,334),(992,735,120),(1033,805,215),
                       (761,649,191),(858,652,166),(164,369,271),(17,272,216)]:
        pine(draw,x,y,height,"#0e1224",rng)
    lookout(layer,1610,664)
    draw.polygon([(1448,812),(1456,774),(1496,752),(1496,709),(1518,701),(1528,678),
                  (1546,677),(1554,661),(1644,651),(1692,699),(1667,795)],
                 "#121327")
    for i in range(21):
        x = rng.randint(1504,1578)
        y = int(793-.83*(x-1400)+rng.uniform(-13,15))
        draw.polygon([(x,y),(x+14,y-4),(x+4,y+4),(x-8,y+28)],
                     rng.choice(("#36203d","#40243e","#281b37")))
    for x,y,h in [(1596,686,32),(1688,694,83),(1657,685,66),(1531,690,41),
                  (1540,682,29),(1695,734,60),(1529,796,84),(1484,817,82),
                  (1500,866,142),(1599,850,122),(1644,831,152),(1186,929,127),
                  (1152,886,95),(1242,926,100)]:
        pine(draw,x,y,h,"#0b1120",rng)
    return layer


def water(mountain, rng):
    plane = Image.new("RGB",(W,H-LAKE))
    draw = ImageDraw.Draw(plane)
    for y in range(H-LAKE):
        amount = smooth(y/225)
        draw.line((0,y,W,y),mix("#e97a65","#231931",amount))
        for _ in range(13):
            xx = rng.randint(1140,1610)
            yy = y+rng.randint(-1,1)
            draw.line((xx,yy,xx+rng.randint(3,60),yy),mix("#c74f63","#211831",rng.random()*.38+amount*.62))
        row = mountain.crop((0,LAKE-y-1,W,LAKE-y))
        row.putalpha(row.getchannel("A").point(lambda x:x*.4))
        plane.paste(row,(rng.randint(-7,7),y),row)
    glow = field(lambda x,y: .85*math.exp(-((x-SUN)/102)**2)*smooth((874-y)/218))
    plane.paste((255,153,68), (0,0,W,H-LAKE),glow.crop((0,LAKE,W,H)))
    return plane


def birds(sky, t):
    # Each bird traces a closed figure eight with its own wing beat.
    scale = 3
    flock = Image.new("RGBA",(420*scale,220*scale))
    draw = ImageDraw.Draw(flock)
    for i,(cx,cy,r) in enumerate([(153,89,15),(89,79,9),(204,107,7),
                                  (266,93,12),(252,123,7),(309,116,8)]):
        a = t+i*.28
        x = cx+62*math.sin(a)
        y = cy+24*math.sin(2*a+.41*i)
        flaps = math.sin((4+i%3)*a)*.74+.10
        lift = math.sin(a)*.37
        heading = math.cos(a)
        def point(dx,dy):
            return ((x+r*dx)*scale,(y+r*(dy+lift*dx))*scale)
        for side in (-1,1):
            wing = [point(0,.10),point(side*.55,-.29-flaps*.52),point(side,-.19-flaps),
                    point(side*.42,-.07-flaps*.48),point(0,.20)]
            draw.polygon(wing,"#281832")
        draw.line((point(-.19*heading,.21),point(.22*heading,.10)),"#281832",width=4)
    flock = flock.resize((420,220),LANCZOS)
    sky.paste(flock,(1148,226),flock)


def build():
    rng = random.Random(48763)
    base = sky()
    layers = [
        clouds(122,[(411,71,713,76),(960,94,341,24),(1589,42,491,34),
                    (1507,98,396,48),(1146,152,196,10)],(85,57,99,180),(185,83,106,206)),
        clouds(341,[(672,237,411,61),(913,250,352,23),(1603,206,487,56),
                    (1499,247,396,28),(1688,296,207,20)],(234,91,74,201),(255,152,86,217)),
        clouds(991,[(820,326,383,30),(1094,340,248,9),(1530,322,318,24),
                    (1430,349,224,6),(1179,402,154,7)],(247,119,63,149),(255,176,77,215)),
    ]
    mountain = mountains(rng)
    surface = water(mountain,rng)
    shores = shaded_shores(rng)
    near = foreground(rng)
    # A violet haze on the ridge, then ink for the site's left and lower edge.
    dusk = field(lambda x,y: .90*smooth((1122-x)/775) + .13*smooth((790-x)/620))
    night = field(lambda x,y: max(smooth((y-716)/222),.65*smooth((196-y)/195)))
    stars = [(rng.uniform(510,1885),rng.uniform(8,225),rng.uniform(0,TAU)) for _ in range(185)]
    ripples = [(rng.gauss(0,1),rng.uniform(1,296),rng.random(),rng.uniform(0,TAU)) for _ in range(580)]
    grain = Image.new("L",SIZE)
    grain.putdata(rng.randbytes(W*H))
    grain = grain.point(lambda x: 125+x*6/255).convert("RGB")

    def frame(n):
        t = TAU*n/(SECONDS*FPS)
        img = base.copy()
        draw = ImageDraw.Draw(img,"RGBA")
        for x,y,p in stars:
            draw.point((x,y),(255,246,199,round((.68+.26*math.sin(t+p))*140)))
        for i,(left, top, tile, shifted) in enumerate(layers):
            shift = (23-6*i)*math.sin(t+2*i)
            dx = math.floor(shift)
            cloud = Image.blend(tile,shifted,shift-dx)
            img.paste(cloud,(left+dx,top),cloud)
        birds(img,t)
        img.paste(mountain,(0,0),mountain)
        img.paste(surface,(0,LAKE))
        for dx,y,u,p in ripples:
            depth = y/280
            wave = math.sin(t*(3+round(u*3))+p)
            xx = SUN+dx*(35+depth*61)+wave*(2+u*3)
            yy = y+LAKE+1.5*math.sin(3*t+p)
            width = (5+u*33)*(.83+.44*wave)*(.49+depth)
            strength = max(0,1-depth)*(.64+.36*math.cos(3*t+p))*(1-smooth(abs(dx)/2))
            draw.line((xx-width,yy,xx+width,yy),(255,238,141,round(244*strength)),1+int(u>.81))
        img.paste(shores,(0,0),shores)
        img.paste(near,(0,0),near)
        draw.ellipse((1625,478,1627,481),(255,149,74,round(226*max(0,math.cos(4*t))**12)))
        img.paste((13,17,34),(0,0,W,H),dusk)
        img = ImageChops.add(img,grain,offset=-128)
        img.paste((11,14,19),(0,0,W,H),night)
        return img
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--poster-only",action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    movie = args.out/"panorama.mp4"
    poster = args.out/"panorama.jpg"
    if poster.exists() or (not args.poster_only and movie.exists()):
        parser.error("Choose an empty output folder.")
    frame = build()
    frame(0).save(poster,quality=93,optimize=True)
    if args.poster_only:
        return
    command = ["ffmpeg","-v","error","-nostdin","-n","-f","rawvideo","-pix_fmt","rgb24",
               "-s",f"{W}x{H}","-r",str(FPS),"-i","pipe:0","-an","-c:v","libx264",
               "-threads","2","-crf","17","-pix_fmt","yuv420p","-movflags","+faststart",str(movie)]
    with subprocess.Popen(command,stdin=subprocess.PIPE) as encoder:
        for i in range(SECONDS*FPS):
            encoder.stdin.write(frame(i).tobytes())
    if encoder.returncode:
        raise RuntimeError("Panorama encoding failed")


if __name__ == "__main__":
    main()
