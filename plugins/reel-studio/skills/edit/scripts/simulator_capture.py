"""Record a short, silent clip of one explicitly selected, booted iOS Simulator."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile


def _environment():
    # In particular, do not forward SIMCTL_CHILD_* into the launched application.
    return {key: os.environ[key] for key in ("PATH", "HOME", "TMPDIR", "DEVELOPER_DIR", "LANG")
            if key in os.environ}


def _run(command, failure):
    try:
        return subprocess.run(command, env=_environment(), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True, timeout=20, check=True).stdout.strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        # Tool diagnostics can disclose simulator identifiers and container paths.
        raise ValueError(failure) from None


def _launch(udid, bundle):
    simctl = ["xcrun", "simctl"]
    message = "Select the exact UDID of a booted Simulator and check Xcode."
    raw = _run(simctl + ["list", "devices", "booted", "--json"], message)
    try:
        groups = json.loads(raw)["devices"]
        matches = [device for runtime, group in groups.items()
                   if re.search(r"(?:^|\.)iOS(?:-|$)", runtime) for device in group
                   if device.get("udid", "").upper() == udid and device.get("state") == "Booted"
                   and device.get("isAvailable", True) is True]
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ValueError(message) from None
    if len(matches) != 1:
        raise ValueError(message)
    message = "Check that the requested app is installed on the selected Simulator."
    container = Path(_run(simctl + ["get_app_container", udid, bundle, "app"], message))
    if not container.is_absolute() or container.suffix != ".app":
        raise ValueError(message)
    message = "Could not launch the requested app on the selected Simulator."
    result = _run(simctl + ["launch", udid, bundle], message)
    if not re.fullmatch(re.escape(bundle) + r":\s*[1-9][0-9]*", result):
        raise ValueError(message)


def _stop(recorder):
    """Request a finalised file, then bound cleanup to this recording child."""
    try:
        recorder.send_signal(signal.SIGINT)
        return recorder.wait(timeout=15)
    except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
        recorder.terminate()
        try:
            recorder.wait(timeout=3)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait(timeout=3)
        if isinstance(error, KeyboardInterrupt):
            raise
        raise ValueError("Recorder did not stop in time. No capture was saved.") from None


def _record(udid, seconds, file):
    command = ["xcrun", "simctl", "io", udid, "recordVideo", "--codec=h264", str(file)]
    try:
        recorder = subprocess.Popen(command, env=_environment(), start_new_session=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        try:
            print(f"Recording the Simulator display for {seconds}s. Keep the requested app visible.",
                  file=sys.stderr, flush=True)
            recorder.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            if _stop(recorder) != 0:
                raise ValueError("Simulator failed to finalise the recording.")
        except BaseException:
            _stop(recorder)
            raise
        else:
            raise ValueError("Simulator recording ended early. Check the device and Xcode.")
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Could not control the Simulator recorder. Check Xcode.") from None


def _verify(file, bundle, seconds):
    message = "Expected a silent H.264 recording. Check the Simulator and ffprobe."
    if file.is_symlink() or not file.is_file() or file.stat().st_size == 0:
        raise ValueError(message)
    raw = _run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                "-format_whitelist", "mov", "-of", "json", "-show_entries",
                "stream=codec_type,codec_name,width,height,duration:format=duration",
                str(file)], message)
    try:
        probe = json.loads(raw)
        video, = probe["streams"]
        duration = float(video.get("duration") or probe["format"]["duration"])
        width, height = video["width"], video["height"]
        if (video["codec_type"] != "video" or video["codec_name"] != "h264"
                or any(type(n) is not int or n <= 0 for n in (width, height))
                or not math.isfinite(duration) or not 0 < duration <= seconds + 2):
            raise ValueError(message)
    except (AttributeError, KeyError, TypeError, OverflowError, ValueError):
        raise ValueError(message) from None
    return dict(file=file.name, bundle=bundle, requestedSeconds=seconds, duration=duration,
                width=width, height=height, codec="h264", audio=False)


def capture(udid, bundle, seconds, out):
    if not isinstance(udid, str) or not re.fullmatch(
            r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", udid):
        raise ValueError("Supply the full Simulator UDID in UUID format.")
    if not isinstance(bundle, str) or len(bundle) > 255 or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9-]*(?:\.[A-Za-z0-9][A-Za-z0-9-]*)+", bundle):
        raise ValueError("Supply a dotted app bundle identifier.")
    if type(seconds) is not int or not 1 <= seconds <= 60:
        raise ValueError("Use an integer capture length from 1 to 60 seconds.")
    out = Path(out).expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a fresh capture directory.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        movie = Path(tmp) / "capture.mp4"
        report = Path(tmp) / "capture.json"
        _launch(udid.upper(), bundle)
        _record(udid.upper(), seconds, movie)
        manifest = _verify(movie, bundle, seconds)
        report.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        for path in (movie, report):
            path.chmod(0o600)
        out.mkdir(mode=0o700)
        published = []
        try:
            for path in (movie, report):
                target = out / path.name
                os.link(path, target)
                published.append(target)
        except BaseException:
            for target in published:
                target.unlink(missing_ok=True)
            out.rmdir()
            raise
    return manifest


def _interrupt(signum, frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--udid", required=True, help="Full UUID of a booted Simulator")
    parser.add_argument("--bundle", required=True, help="Installed app bundle ID to launch")
    parser.add_argument("--seconds", type=int, required=True, help="Record the display for 1–60 seconds")
    parser.add_argument("--out", type=Path, required=True, help="New folder for capture.mp4 and capture.json")
    args = parser.parse_args()
    previous = signal.signal(signal.SIGTERM, _interrupt)
    try:
        result = capture(**vars(args))
    except ValueError as exc:
        parser.error(str(exc))
    except OSError:
        parser.error("Choose a writable, unused capture directory.")
    except KeyboardInterrupt:
        parser.exit(130, "Simulator capture cancelled.\n")
    finally:
        signal.signal(signal.SIGTERM, previous)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
