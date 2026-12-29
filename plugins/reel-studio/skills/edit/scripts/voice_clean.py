"""Clean dialogue using local RNNoise or spectral denoising with loudness control."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

RATE = 48000
CACHE = Path.home()/".local/share/reel-studio/models/voice/std.rnnn"
MODEL_URL = ("https://raw.githubusercontent.com/richardpl/arnndn-models/"
             "0fda24c46d78f0207d820bb970fbe85c1971b39c/std.rnnn")
DIGEST = "6b8943dc4a9b6b24425873992a44f29c0577503276456af46a8854774faeb294"
INPUT = ["-protocol_whitelist", "file", "-format_whitelist",
         "mov,matroska,webm,avi,mpeg,mpegts,wav,aiff,flac,ogg,mp3,aac"]


def run(cmd, cwd=None):
    result = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, errors="replace")
    if result.returncode:
        raise ValueError(f"{cmd[0]} failed: {result.stderr[-1100:]}")
    return result


def verified(path):
    if path.stat().st_size != 302903 or hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError(f"Unexpected RNNoise model at {path}. Check the file before proceeding.")
    return path


def setup():
    if CACHE.exists():
        return verified(CACHE)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE.parent) as temp:
        path = Path(temp)/"download"
        run(["curl", "--proto", "=https", "-fsSL", "--retry", "2", "--max-time", "90",
             "--max-filesize", "302903", "-o", str(path), MODEL_URL])
        os.link(verified(path), CACHE)
    return CACHE


def info(path):
    payload = json.loads(run(["ffprobe", "-v", "error", *INPUT, "-show_streams", "-show_format",
                              "-of", "json", str(path)]).stdout)
    streams = payload["streams"]
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    if not audio:
        raise ValueError("No audio to clean")
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    clock = video or audio
    start = float(clock.get("start_time", 0))
    duration = float(clock.get("duration") or payload["format"].get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0 or not math.isfinite(start):
        raise ValueError("Unusable source timing")
    return audio, video, start, duration


def filters(engine, samples):
    if engine == "neural":
        denoise, latency = "arnndn=m=voice.rnnn:mix=0.88", 480
    else:
        denoise = ("afftdn=nr=15:nf=-35:tn=1:gs=5,"
                   "agate=threshold=0.016:ratio=2:attack=3:release=100:range=0.2:detection=rms")
        latency = 1200
    # Flush the final analysis window and remove the measured lookahead at 48 kHz.
    return ",".join(["aresample=48000:first_pts=0", "aformat=channel_layouts=mono",
                     "highpass=f=75:p=2", f"apad=whole_len={samples+latency}",
                     f"atrim=end_sample={samples+latency}", denoise,
                     f"atrim=start_sample={latency}", "asetpts=N/SR/TB",
                     "equalizer=f=2800:width_type=q:w=1:g=2",
                     "acompressor=threshold=0.125:ratio=2:attack=10:release=140"])


def clean(source, out, engine="auto", target=-16):
    source = Path(source).expanduser().resolve(strict=True)
    out = Path(out).expanduser().absolute()
    ext = out.suffix.lower()
    if not source.is_file() or ext not in (".wav", ".m4a", ".mp4", ".mov"):
        raise ValueError("Choose local media and an output ending in .wav, .m4a, .mp4 or .mov")
    if out.exists() or out.is_symlink():
        raise ValueError("Choose a fresh output name")
    if engine not in ("auto", "neural", "spectral") or not -30 <= target <= -10:
        raise ValueError("Use auto, neural or spectral and a target of -30 to -10 LUFS")
    if engine == "auto":
        neural = CACHE.is_file() and " arnndn " in run(["ffmpeg", "-v", "error", "-filters"]).stdout
        engine = "neural" if neural else "spectral"
    if engine == "neural" and not CACHE.is_file():
        raise ValueError("Run voice_clean.py --setup once for the RNNoise model")
    audio, video, start, duration = info(source)
    keep_video = ext in (".mp4", ".mov")
    if keep_video and not video:
        raise ValueError("Choose WAV or M4A for an audio-only input")
    samples = round(duration*RATE)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        folder = Path(temp)
        if engine == "neural":
            (folder/"voice.rnnn").write_bytes(verified(CACHE).read_bytes())
        result = folder/("out"+ext)
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-n", "-xerror", "-copyts",
               "-itsoffset", f"{-start:.9f}", *INPUT, "-i", str(source)]
        stream = ["-map", f"0:{audio['index']}"]
        chain = filters(engine, samples)
        stats = run(cmd+stream+["-af", chain+",loudnorm=print_format=json", "-f", "null", "-"], folder)
        reading = re.search(r'"input_i"\s*:\s*"([^"]+)"', stats.stderr)
        if not reading:
            raise ValueError("Could not measure loudness")
        loudness = float(reading[1])
        # Do not amplify silence, extremely quiet noise or clips too short for R128.
        gain = min(12, target-loudness) if -55 < loudness < 0 else 0
        if keep_video:
            cmd += ["-map", f"0:{video['index']}", "-c:v", "copy", "-movflags", "+faststart"]
        chain += (f",volume={gain:.3f}dB,alimiter=limit=0.84:level=0:latency=1,"
                  f"apad=whole_len={samples},atrim=end_sample={samples},asetpts=N/SR/TB")
        codec = ["-c:a", "pcm_s24le"] if ext == ".wav" else ["-c:a", "aac", "-b:a", "160k"]
        run(cmd+stream+["-af", chain, "-ar", str(RATE), "-map_metadata", "-1", "-map_chapters", "-1",
                        *codec, str(result)], folder)
        sound, picture, _, length = info(result)
        if (abs(length-duration) > .035 or abs(float(sound["duration"])-duration) > .035
                or (keep_video and (not picture or picture["codec_name"] != video["codec_name"]))):
            raise ValueError("Unexpected output timing or video stream")
        os.link(result, out)
    return dict(output=str(out), engine=engine, seconds=duration, gain_db=round(gain, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("-o", "--out", type=Path)
    parser.add_argument("--setup", action="store_true", help="Download and verify the standard RNNoise model")
    parser.add_argument("--engine", choices=["auto", "neural", "spectral"], default="auto")
    parser.add_argument("--target", type=float, default=-16, help="Integrated loudness target in LUFS")
    args = parser.parse_args()
    try:
        if args.setup:
            if args.source or args.out:
                parser.error("Use --setup separately")
            print(setup())
        elif args.source and args.out:
            print(json.dumps(clean(args.source, args.out, args.engine, args.target), ensure_ascii=False))
        else:
            parser.error("Specify source and --out, or --setup")
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
