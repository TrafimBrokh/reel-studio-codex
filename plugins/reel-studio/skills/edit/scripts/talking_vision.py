"""Batch face detection for locally sampled frames, with explicit missing evidence."""
import json
from pathlib import Path
import subprocess
import sys


def _observation(row):
    if not isinstance(row, dict) or not isinstance(row.get("faces"), list):
        raise ValueError("Invalid response")
    if "error" in row:
        if not isinstance(row["error"], str) or not row["error"] or row["faces"]:
            raise ValueError("Invalid status")
        return {"error": row["error"], "faces": []}
    faces = []
    for face in row["faces"]:
        keys = ("x", "y", "w", "h", "confidence")
        if not isinstance(face, dict) or not all(
                type(face.get(k)) in (int, float) and 0 <= face[k] <= 1 for k in keys):
            raise ValueError("Invalid face")
        if any(face[d] <= 0 or face[p] + face[d] > 1 + 1e-9 for p, d in (("x", "w"), ("y", "h"))):
            raise ValueError("Invalid bounds")
        faces.append({k: float(face[k]) for k in keys})
    return {"faces": faces}


def detect_faces(paths: list[Path]) -> list[dict]:
    """Return one row per frame, in order. A successful empty detection has no error.

    Rectangles use normalized x/y at the top left, width w, height h and confidence.
    No identity matching or tracking is performed.
    """
    if not paths:
        return []

    def failed(message):
        return [{"faces": [], "error": message} for _ in paths]

    if sys.platform != "darwin":
        return failed("Apple Vision requires macOS")
    worker = Path(__file__).resolve().with_suffix(".swift")
    try:
        payload = json.dumps([str(Path(p).absolute()) for p in paths]).encode()
        result = subprocess.run(["/usr/bin/swift", worker], input=payload, capture_output=True,
                                check=True, timeout=90)
        rows = json.loads(result.stdout)
        if not isinstance(rows, list) or len(rows) != len(paths):
            return failed("Incomplete Apple Vision response")
        return [_observation(row) for row in rows]
    except subprocess.TimeoutExpired:
        return failed("Apple Vision analysis timed out")
    except (OSError, subprocess.SubprocessError):
        return failed("Apple Vision worker failed. Check the Swift command line tools.")
    except ValueError:
        return failed("Invalid Apple Vision response")
