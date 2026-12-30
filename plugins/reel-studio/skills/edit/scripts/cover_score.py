"""Rank cover frames locally at a common preview resolution."""
from PIL import ImageFilter, ImageStat


def _unit(value):
    return min(1.0, max(0.0, value))


def _sharpness(gray):
    if min(gray.size) < 3:
        return 0.0
    laplacian = ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0),
                                   scale=1, offset=128)
    # Pillow copies the outermost pixels without filtering.
    edges = gray.filter(laplacian).crop((1, 1, gray.width-1, gray.height-1))
    detail = ImageStat.Stat(edges).stddev[0]
    return detail / (detail + 10)


def score(image, face=None):
    """Return a 0–100 rank and 0–1 measurements. Face boxes use top-left xywh."""
    gray = image.convert("L")
    hist = gray.histogram()
    stats = ImageStat.Stat(hist)
    # Penalize one-sided clipping without favoring blur on black-and-white graphics.
    clipped = abs(sum(hist[:9]) - sum(hist[247:])) / sum(hist)
    balance = _unit((127.5 - abs(stats.mean[0] - 127.5)) / 90)
    exposure = balance * (1 - .6 * clipped)
    contrast = _unit(stats.stddev[0] / 55)
    focus = _sharpness(gray)
    metrics = dict(sharpness=focus, exposure=exposure, contrast=contrast)

    face = face or {}
    if face.get("box"):
        x, y, w, h = face["box"]
        left, right = (round(gray.width * _unit(n)) for n in (x, x+w))
        top, bottom = (round(gray.height * _unit(n)) for n in (y, y+h))
        if right-left >= 3 and bottom-top >= 3:
            region = gray.crop((left, top, right, bottom))
            metrics["faceSharpness"] = _sharpness(region)
            focus = .75 * metrics["faceSharpness"] + .25 * focus

    rank = 48 * focus + 24 * exposure + 18 * contrast
    if face.get("quality") is not None:
        metrics["faceQuality"] = _unit(face["quality"])
        rank += 20 * (metrics["faceQuality"] - .5)
    if face.get("eyes") is not None:
        metrics["eyes"] = _unit(face["eyes"])
        rank *= .5 + .5 * metrics["eyes"]
    # A flat fade can have perfect midtone exposure.
    metrics["score"] = max(0.0, rank) * _unit(stats.stddev[0] / 12)
    return {key: round(value, 4) for key, value in metrics.items()}
