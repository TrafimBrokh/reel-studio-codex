"""Offline checks for click selection, instance isolation and temporal tracking."""
import base64
import io
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SKILL = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(SKILL / "scripts"))
import smart_mask
import studio
import tool_smart_mask

SUPPORTED = (sys.platform == "darwin" and int(platform.mac_ver()[0].split(".")[0]) >= 14
             and all(shutil.which(x) for x in ("ffmpeg", "ffprobe", "xcrun")))


class SmartMask(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_bad_points_and_existing_output(self):
        output = self.root / "keep.png"
        for point in (None, [-1, 0], [1, 2], [True, 1], [float("nan"), 1]):
            with self.assertRaises(ValueError):
                smart_mask.render("unused.mp4", output, point)
        output.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            smart_mask.render("unused.mp4", output, [0.2, 0.1])
        self.assertEqual(output.read_bytes(), b"keep")

    @unittest.skipUnless(shutil.which("node"), "requires Node for the click test")
    def test_click_coordinates_and_apply(self):
        subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
const project = {clips:[{id:"test",kind:"video",track:0}]};
const locked = new Set(), current = () => project.clips[0], snapshot = () => JSON.stringify(project);
const frame = {getBoundingClientRect:()=>({left:140, top:200, width:400, height:300})};
const mask = {}, status = {}, button = {};
let tool, applied;
const registerTool = t => { tool = t; }, pause = () => {}, toast = () => {};
const toolDialog = () => ({open:true,close(){},querySelectorAll:()=>[frame,mask],
    querySelector:s=>s.includes("button") ? button : status});
const request = async (path, data) => {
    assert.equal(path, "tool/smart_mask");
    if (data.action !== "frame") assert.deepEqual(data.point, [0.25, 0.7]);
    return data.action === "apply" ? {project:"updated"} : {image:data.action};
};
const importResult = async p => { applied = p; };
eval(require("node:fs").readFileSync(process.argv[1],"utf8"));
(async () => {
    await tool.run();
    assert.equal(frame.src, "frame");
    await frame.onclick({clientX:240, clientY:410});
    assert.equal(mask.src, "preview");
    assert.equal(button.disabled, false);
    await button.onclick();
    assert.equal(applied, "updated");
})().catch(err=>{console.error(err); process.exitCode = 1;});
""", str(SKILL / "assets/editor/tools/smart_mask.js")], check=True)

    @unittest.skipUnless(SUPPORTED, "requires Apple Vision on macOS 14+, FFmpeg and Swift")
    def test_two_objects_moving_contour_and_editor(self):
        for i in range(10):
            image = Image.new("RGB", (512, 320), (227, 230, 232))
            draw = ImageDraw.Draw(image)
            # Two synthetic apples. The red apple travels farther than its radius.
            for x, y, colour in [(115+i*12, 105+i*8, (188, 31, 37)), (401, 215, (18, 155, 73))]:
                draw.ellipse((x-68, y+57, x+76, y+73), fill=(191, 194, 196))
                draw.polygon([(x-3, y-59), (x+3, y-59), (x+14, y-83), (x+7, y-86)], (53, 34, 10))
                draw.ellipse((x+10, y-86, x+41, y-72), fill=(33, 107, 48))
                draw.ellipse((x-68, y-66, x+68, y+66), fill=colour)
                draw.ellipse((x-42, y-41, x-14, y-24), fill=(246, 196, 169))
            image.save(self.root / f"sample{i:02}.png")
        src = "two objects.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-framerate", "25", "-i", "sample%02d.png",
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "0.4",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", src],
                       cwd=self.root, check=True)
        clip = dict(id="one", path=src, kind="video", offset=.04, duration=.32,
                    track=0, at=1, keyframes=[{"t": .04, "x": .4}])
        project = dict(version=2, fps=25, clips=[clip])
        path = self.root / "project.json"
        path.write_text(json.dumps(project))
        cache = self.root / "cache"
        cache.mkdir()
        session = studio.Project(path, cache)

        def call(action, point=(.25, .35)):
            return tool_smart_mask.handle(session, dict(action=action, point=point, id="one", project=project))

        def still(action):
            return Image.open(io.BytesIO(base64.b64decode(call(action)["image"].split(",")[1])))

        self.assertGreater(still("frame").getpixel((401, 215))[1], 100)
        with self.assertRaisesRegex(ValueError, "No foreground"):
            call("apply", (.01, .01))
        self.assertFalse(list(session.storage.glob("*.mov")))
        alpha = still("preview").getchannel("A")
        self.assertGreater(alpha.getpixel((127, 113)), 230)
        self.assertLess(alpha.getpixel((401, 215)), 25)
        self.assertLess(alpha.getpixel((67, 55)), 25)  # Inside bounding box, outside contour.
        result = call("apply")["project"]
        edited = result["clips"][0]
        self.assertEqual(clip["path"], src)
        self.assertEqual(edited, dict(clip, path=edited["path"], offset=0))
        meta = session.assets[edited["path"]]
        self.assertTrue(meta["alpha"] and meta["audio"])
        self.assertEqual(meta["codec"], "prores")
        self.assertAlmostEqual(meta["duration"], .32, places=3)
        frames = subprocess.check_output(["ffmpeg", "-v", "error", "-i", edited["path"],
                                         "-vf", "alphaextract", "-pix_fmt", "gray", "-f",
                                         "rawvideo", "pipe:1"], cwd=self.root)
        self.assertEqual(len(frames), 8*512*320)
        self.assertLess(frames[7*512*320 + 113*512+127], 25)
        for i in range(8):
            frame = frames[i*512*320:(i+1)*512*320]
            self.assertGreater(frame[(113+8*i)*512+127+12*i], 230)
            self.assertLess(frame[215*512+401], 25)

        # Removing the selected apple must not transfer its mask to the remaining one.
        missing = self.root / "occlusion.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-an", "-vf",
                        "drawbox=x=0:y=0:w=320:h=320:c=0xe3e6e8:t=fill:enable='gte(n,5)'",
                        str(missing)], cwd=self.root, check=True)
        aborted = self.root / "partial.mov"
        with self.assertRaisesRegex(ValueError, "Lost object|No foreground"):
            smart_mask.render(missing, aborted, [.225, .33], fps=25, cache=cache)
        self.assertFalse(aborted.exists())


if __name__ == "__main__":
    unittest.main()
