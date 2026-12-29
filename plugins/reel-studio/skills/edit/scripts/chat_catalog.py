"""One-based references for a single editor snapshot. Paths stay outside the model."""
import re
from contextlib import nullcontext

import scenes
from project import frames, integer, number
from tracks import clean_states


def _text(value):
    return value if isinstance(value, str) else ""


def _scene(row, asset, index):
    start = number(row["start"], 0, 86400, "scene start")
    end = number(row["end"], start, 172800, "scene end")
    labels = row.get("labels", [])
    item = dict(scene=index, asset=asset, start=start, end=end,
                labels=[s for s in labels if isinstance(s, str)] if isinstance(labels, list) else [])
    for field in ("description", "speech", "ocr"):
        item[field] = _text(row.get(field))
    if isinstance(row.get("actions"), list):
        item["labels"].extend(a for a in row["actions"] if isinstance(a, str) and a not in item["labels"])
    if item["description"] and item["description"] not in item["labels"]:
        item["labels"].append(item["description"])
    if isinstance(row.get("words"), list):
        item["words"] = [dict(start=w["start"], end=w["end"], text=w["text"])
                         for w in row["words"] if isinstance(w, dict) and isinstance(w.get("text"), str)
                         and type(w.get("start")) in (int, float) and type(w.get("end")) in (int, float)
                         and 0 <= w["start"] <= w["end"] <= 172800]
    return item


class Catalog:
    def __init__(self, session, data, fields):
        # Imports append entries in the background. Never hold the session lock during inference.
        with getattr(session, "lock", nullcontext()):
            self.assets = dict(getattr(session, "assets", {}))
            rows = list(getattr(session, "scenes", []))
        self.paths = list(self.assets)
        lookup = {name: n for n, name in enumerate(self.paths, 1)}
        self.assets_info = [dict(asset=n, kind=a["kind"], duration=a["duration"], audio=a.get("audio", True))
                            for n, a in enumerate(self.assets.values(), 1)]
        self.scenes = []
        for n, row in enumerate(rows, 1):
            if row.get("path") in lookup:
                try:
                    self.scenes.append(_scene(row, lookup[row["path"]], n))
                except (KeyError, ValueError):
                    continue
        self.scene_map = {s["scene"]: s for s in self.scenes}
        project = data["project"]
        self.timeline = []
        self.selection = []
        for n, c in enumerate(project["clips"], 1):
            record = {k: c[k] for k in ("kind", "at", "duration", "offset", *fields)
                      if k in c and (k != "text" or c["kind"] == "text")}
            record.update(clip=n, track=c["track"] + 1)
            if c["kind"] != "text":
                record["asset"] = lookup.get(c.get("path"))
            if c["kind"] in ("audio", "video"):
                record["audio"] = self.assets.get(c.get("path"), {}).get("audio", True)
            if c["kind"] == "text":
                record["caption"] = c.get("caption") is True
            if data.get("selected") == c["id"]:
                self.selection.append(n)
            self.timeline.append(record)
        if "selection" in data:
            self.selection = self.refs(data["selection"], allow_empty=True)
        self.markers = [dict(at=m["at"], label=m["label"]) for m in project.get("markers", [])]
        self.tracks = {str(int(k)+1): v for k, v in clean_states(project).items()}

    def refs(self, refs, allow_empty=False):
        if not isinstance(refs, list) or not refs and not allow_empty:
            raise ValueError("Select one or more clips")
        for value in refs:
            integer(value, 1, len(self.timeline), "clip")
        if len(set(refs)) != len(refs):
            raise ValueError("Duplicate clip")
        return refs

    def context(self):
        return dict(timeline=self.timeline, selection=self.selection, tracks=self.tracks,
                    assets=self.assets_info, scenes=self.scenes, markers=self.markers)

    def media(self, source, index, fps):
        integer(index, 1, 2**31, "source")
        if source == "scene" and index in self.scene_map:
            row = self.scene_map[index]
            asset, offset, duration = row["asset"], row["start"], row["end"] - row["start"]
        elif source == "asset" and index <= len(self.paths):
            asset, offset, duration = index, 0, self.assets_info[index-1]["duration"]
        else:
            raise ValueError("Unknown source")
        item = self.assets_info[asset-1]
        if (duration <= 0 or duration > 86400 or offset >= item["duration"]
                or offset + duration > item["duration"] + 1/fps):
            raise ValueError("Scene outside source")
        return dict(path=self.paths[asset-1], kind=item["kind"], offset=offset,
                    duration=max(1/fps, frames(duration, fps)))

    def search(self, query, speech, en):
        """Search the complete snapshot, including captions and off-timeline footage."""
        terms = set(scenes.words(query))
        if not terms:
            raise ValueError("Empty search")
        rows = []
        for c in self.timeline:
            if c["kind"] == "text" and (not speech or c["caption"]) and terms <= set(scenes.words(c["text"])):
                rows.append(f"#{c['clip']} · {c['at']:g} s · {c['text'][:160]}")
        if not speech:
            for m in self.markers:
                if terms <= set(scenes.words(m["label"])):
                    rows.append(f"⚑ {m['at']:g} s · {m['label']}")
        hits = []
        if speech and hasattr(scenes, "quotes"):
            # Numeric source aliases preserve grouping without exposing filenames.
            hits = scenes.quotes([dict(s, path=str(s["asset"]), id=str(s["scene"])) for s in self.scenes], query)
        if not hits:
            hits = scenes.rank(self.scenes, query, field="speech" if speech else "all")
        for hit in hits:
            start, end = hit["start"], hit["end"]
            places = []
            for clip in self.timeline:
                if clip.get("asset") != hit["asset"]:
                    continue
                speed, offset = clip.get("speed", 1), clip.get("offset", 0)
                if start < offset + clip["duration"] * speed and end > offset:
                    t = clip["at"] + max(0, start - offset) / speed
                    places.append(f"#{clip['clip']} @ {t:.3f} s")
            snippet = " · ".join(filter(None, (hit.get("speech"), hit.get("ocr"),
                                                hit.get("description") or ", ".join(hit.get("labels", [])))))
            label = ("Сцена", "Scene")[en]
            ids = ", ".join(map(str, hit.get("scene_ids", [hit["scene"]])))
            rows.append(f"{label} {ids} · {start:g}–{end:g} s · {snippet[:180]} " + " ".join(places[:12]))
            if len(rows) >= 50:
                break
        if not rows:
            return ("Ничего не найдено. Проверьте индекс сцен и речи.",
                    "No matches. Check the scene and speech index.")[en]
        return "\n".join(rows[:50])


IDS = r"\d+(?:\s*,\s*\d+)*"
TARGET = rf"(?:(?:клип[ыа]?|clips?) )?({IDS})"
TIME = r"([+-]?\d+(?:[.,]\d+)?)\s*(?:с|сек|секунд[уы]?|s|seconds?)?"
TRACK = r"(?:на дорожку|to track|on track) (\d+)"


def _time(value):
    return float(value.replace(",", "."))


def command(prompt, catalog, context, en):
    """Match complete commands. Numbers refer to this snapshot, never to filenames."""
    p = " ".join(prompt.lower().replace("ё", "е").rstrip(".!").split())

    def reply(message, **extra):
        return dict(message=message, actions=[], **extra)

    def refs(raw):
        return catalog.refs([int(n) for n in raw.split(",")] if raw else catalog.selection)

    match = re.fullmatch(r"(?:найди|поиск|find|search) (?:(в речи|речь|speech) )?(.+)", p)
    if match:
        return reply(catalog.search(match[2], bool(match[1]), en))
    if p in ("таймлайн", "монтаж", "список клипов", "timeline", "list clips"):
        return reply("\n".join(f"#{c['clip']} · {c['kind']} · {c['at']:g}–{c['at']+c['duration']:g} s · "
                               + ("дорожка ", "track ")[en] + str(c["track"])
                               for c in catalog.timeline) or ("Пусто.", "Empty.")[en])
    if p in ("медиатека", "исходники", "library", "list assets"):
        return reply("\n".join(f"#{a['asset']} · {a['kind']} · {a['duration']:g} s" for a in catalog.assets_info)
                     or ("Пусто.", "Empty.")[en])
    match = re.fullmatch(rf"(?:выбери|выдели|select) (?:{TARGET}|(?:дорожку|track) (\d+)|(все|all))", p)
    if match:
        selected = refs(match[1]) if match[1] else catalog.refs([
            c["clip"] for c in catalog.timeline if match[3] or c["track"] == int(match[2])])
        return reply(("Выбраны клипы ", "Selected clips ")[en] + ", ".join(map(str, selected)), selection=selected)
    match = re.fullmatch(rf"(?:сдвинь|shift)(?: {TARGET})? (?:на |by )?{TIME}", p)
    if match:
        return dict(op="shift", clips=refs(match[1]), by=_time(match[2]))
    match = re.fullmatch(rf"(?:перемести|move)(?: {TARGET})? {TRACK}", p)
    if match:
        return dict(op="track", clips=refs(match[1]), track=int(match[2]))
    match = re.fullmatch(rf"(?:перемести|move)(?: {TARGET})? (?:на|к|to) {TIME}", p)
    if match:
        return dict(op="move", clips=refs(match[1]), at=_time(match[2]))
    match = re.fullmatch(rf"(?:подрежь|обрежь|trim)(?: {TARGET})? (?:с|from) {TIME} (?:до|to) {TIME}", p)
    if match:
        return dict(op="trim", clips=refs(match[1]), start=_time(match[2]), end=_time(match[3]))
    match = re.fullmatch(rf"(?:порядок|переставь|reorder) {TARGET}", p)
    if match:
        return dict(op="reorder", clips=refs(match[1]))
    match = re.fullmatch(r"(?:поменяй дорожки|swap tracks) (\d+)(?: и | and |,\s*)(\d+)", p)
    if match:
        return dict(op="swap", first=int(match[1]), second=int(match[2]))
    match = re.fullmatch(rf"(?:добавь|add) (сцену|файл|scene|asset) (\d+)(?: (?:на|at) {TIME})?(?: {TRACK})?", p)
    if match:
        source = "scene" if match[1] in ("сцену", "scene") else "asset"
        edit = dict(op="add", source=source, index=int(match[2]),
                    at=_time(match[3]) if match[3] else context["position"])
        if match[4]:
            edit["track"] = int(match[4])
        return edit
