"""Stream upright video through a Pillow alpha transform into straight-alpha ProRes."""
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image

from project import media_info
from reel import FF, local


def render_alpha(video, output, transform, fps=30, require_alpha=False):
    """Call transform(alpha_image, seconds) once per output frame. Preserve source RGB."""
    video, output = local(video), Path(output).expanduser().absolute()
    if output.suffix.lower() != ".mov" or output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh .mov file")
    if type(fps) is not int or not 1 <= fps <= 120:
        raise ValueError("Expected integer fps between 1 and 120")
    info = media_info(video)
    if info["kind"] != "video" or (require_alpha and not info["alpha"]):
        raise ValueError("Expected a video with an alpha channel" if require_alpha else "Expected a video")
    w, h = info["width"], info["height"]
    if not (1 <= w <= 8192 and 1 <= h <= 8192 and w*h <= 16777216):
        raise ValueError("Use source footage up to 16 megapixels and 8192 pixels per side")
    count = max(1, round(info["duration"]*fps))
    source = ["-protocol_whitelist", "file", "-i", str(video)]
    decode = FF + ["-xerror"] + source + [
        "-map", "0:V:0", "-an", "-vf", f"fps={fps}:start_time=0,tpad=stop=1:stop_mode=clone",
        "-frames:v", str(count), "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1"]
    encode = FF + ["-f", "rawvideo", "-pixel_format", "rgba", "-video_size", f"{w}x{h}",
                   "-framerate", str(fps), "-i", "pipe:0"]
    if info["audio"]:
        samples = round(count * 48000 / fps)
        encode += source + ["-map", "0:v:0", "-map", "1:a:0", "-af",
                            "aresample=48000:async=1:first_pts=0,"
                            f"apad=whole_len={samples},atrim=end_sample={samples}",
                            "-c:a", "aac", "-b:a", "192k"]
    encode += ["-c:v", "prores_ks", "-profile:v", "4", "-alpha_bits", "16",
               "-pix_fmt", "yuva444p10le", "-map_metadata", "-1"]
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp, tempfile.TemporaryFile() as logs:
        result = Path(tmp)/"layer.mov"
        commands = ((decode, {"stdout": subprocess.PIPE}),
                    (encode + [str(result)], {"stdin": subprocess.PIPE}))
        jobs = []
        try:
            for cmd, opts in commands:
                jobs.append(subprocess.Popen(cmd, stderr=logs, **opts))
            reader, writer = jobs
            for index in range(count):
                frame = reader.stdout.read(w*h*4)
                if len(frame) != w*h*4:
                    raise ValueError(f"Incomplete source frame {index}")
                picture = Image.frombytes("RGBA", (w, h), frame)
                picture.putalpha(transform(picture.getchannel("A"), index / fps))
                writer.stdin.write(picture.tobytes())
            writer.stdin.close()
            if reader.wait() or writer.wait():
                raise ValueError("Video conversion failed")
        except (BrokenPipeError, ValueError) as err:
            logs.seek(0)
            raise ValueError(f"{err} {logs.read().decode(errors='replace')[-1400:]}") from err
        finally:
            for job in jobs:
                if job.poll() is None:
                    job.kill()
                job.wait()
                for pipe in (job.stdin, job.stdout):
                    if pipe and not pipe.closed:
                        try:
                            pipe.close()
                        except BrokenPipeError:
                            pass
        check = media_info(result)
        if (not check["alpha"] or (w, h) != (check["width"], check["height"])
                or check["audio"] != info["audio"] or abs(check["duration"]-count/fps) > .5/fps):
            raise ValueError("Unexpected output video streams")
        os.link(result, output)
    return output
