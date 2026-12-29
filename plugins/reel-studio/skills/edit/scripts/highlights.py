"""Turn a timed transcript into a short, editable selection of complete spoken passages."""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

from captions import FPS, read_srt
from project import FRAME_RATES, media_info, portable, validate
from reel import dimensions, local
from takes import FILLERS, NEGATIONS, words

STOP = FILLERS | set("""
a an and are as at be been but by do for from have i if in is it its of on or our so
that the their they this to was we were will with you your
а бы был были в вот вы да для его ее и из как мне мы на он она они по с то у что это я
""".split())
LINK = set("because but so therefore which that this поэтому потому значит но так это зато".split())
EVIDENCE = set("""
because example found learned measured proved result results solved takeaway
вывод выяснили измерили итог например потому причина результат решение оказалось
""".split())
ENDING = re.compile(r'[.!?…。！？]["»”’)]*$')
SOUND = re.compile(r"\[.*?\]|[♪♫\s]+")
QUESTION = re.compile(r'[?？]["»”’)]*$')


def phrase(text):
    tokens = words(text)
    if not tokens:
        raise ValueError("Supply words for each topic, opening or exclusion")
    return " " + " ".join(tokens) + " "


def timed_cues(path, fps):
    """Read source SRT or word/segment JSON such as transcribe.py --words."""
    if path.suffix.lower() != ".json":
        yield from read_srt(path, fps)
        return
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(rows, dict):
        rows = rows.get("segments", rows.get("words"))
    if not isinstance(rows, list):
        raise ValueError("Expected an array of timed words or segments")
    previous = 0
    pending = None
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Expected timed text objects")
        a, b = row.get("start"), row.get("end")
        text = row.get("text", row.get("word"))
        if (type(a) not in (int, float) or type(b) not in (int, float)
                or not previous <= a <= b <= 86400 or not isinstance(text, str) or not text.strip()):
            raise ValueError("Check JSON text and non-overlapping start/end seconds")
        previous = b
        start, end = round(a*fps), round(b*fps)
        # Some recognizers give a word zero frames. Keep it with adjoining speech.
        if pending and (start < pending[1] or start == end == pending[1]):
            pending = pending[0], max(end, pending[1]), pending[2] + " " + text.strip()
        else:
            if pending:
                yield pending
            pending = start, max(start+1, end), text.strip()
    if pending:
        yield pending


@dataclass
class Sentence:
    cues: list
    tokens: list
    terms: set
    protected: tuple
    allowed: bool

    @property
    def text(self):
        return " ".join(c[2] for c in self.cues)


def sentences(cues, limit, fps, exclude, cue_lines):
    forbidden = [phrase(item) for item in exclude]
    groups = []
    previous = 0
    for start, end, text in cues:
        if not text.strip() or not previous <= start < end <= limit:
            raise ValueError("Check transcript order, overlap and source duration")
        if (not groups or cue_lines or start-previous >= .8*fps
                or ENDING.search(groups[-1][-1][2]) or SOUND.fullmatch(text)
                or SOUND.fullmatch(groups[-1][-1][2])):
            groups.append([])
        groups[-1].append((start, end, text))
        previous = end
    for group in groups:
        tokens = words(" ".join(c[2] for c in group))
        line = " " + " ".join(tokens) + " "
        allowed = (bool(set(tokens) - FILLERS) and not any(p in line for p in forbidden)
                   and not SOUND.fullmatch(group[0][2]))
        protected = tuple(t for t in tokens if t in NEGATIONS or t.endswith(("n't", "n’t"))
                          or any(c.isdigit() for c in t))
        yield Sentence(group, tokens, set(tokens)-STOP, protected, allowed)


def passages(lines, fps):
    """Offer standalone lines and adjacent context. Keep questions with an answer."""
    for i, line in enumerate(lines):
        if not line.allowed:
            continue
        question = QUESTION.search(line.text)
        if not question:
            yield (line,)
        if i+1 == len(lines):
            continue
        following = lines[i+1]
        if (not following.allowed or QUESTION.search(following.text)
                or similarity(line, following) >= .8
                or following.cues[0][0]-line.cues[-1][1] > 1.5*fps):
            continue
        if question or following.tokens[0] in LINK or line.terms & following.terms:
            yield line, following


def similarity(a, b):
    # A changed figure or negation may reverse the meaning of a repeated sentence.
    if a.protected != b.protected:
        return 0
    if not a.terms or not b.terms:
        return int(a.tokens == b.tokens)
    return len(a.terms & b.terms)/len(a.terms | b.terms)


@dataclass
class Candidate:
    lines: tuple
    start: int
    end: int
    relevance: float
    matches: list
    opener: bool
    overlap: float = 0
    distance: float = math.inf

    @property
    def frames(self):
        return self.end-self.start


def choose(lines, budget, fps, topic="", opening=""):
    query = set(phrase(topic).split()) if topic else set()
    query = query-STOP or query
    hook = phrase(opening) if opening else ""
    # Count distinct sentences only, so retakes do not dominate the topic vocabulary.
    unique = {tuple(s.tokens): s.terms for s in lines if s.allowed}
    frequency = Counter(term for terms in unique.values() for term in terms)
    scale = math.log1p(len(unique)) or 1

    def score(line):
        terms = line.terms
        centrality = sum(math.log1p(frequency[t]) for t in sorted(terms))/max(1, len(terms))/scale
        detail = bool(terms & EVIDENCE or any(c.isdigit() for c in line.text))
        return centrality + min(10, len(terms))*.1 + .6*detail - .4*(line.tokens[0] in LINK)

    pool = []
    for group in passages(lines, fps):
        start, end = group[0].cues[0][0], group[-1].cues[-1][1]
        if end-start > budget:
            continue
        opener = bool(hook and hook in phrase(group[0].text))
        matches = sorted(query.intersection(t for line in group for t in line.tokens))
        if query and not matches and not opener:
            continue
        values = [score(line) for line in group]
        relevance = max(values) + 2*len(matches)/max(1, len(query))
        if len(group) == 2:
            relevance += .25*min(values) + .25
        pool.append(Candidate(group, start, end, relevance, matches, opener))

    def compatible(a, b):
        return a.end <= b.start or b.end <= a.start

    # A longer opening with optional context must leave room for the requested topic.
    picks = []
    while pool:
        options = pool
        if hook and not picks:
            options = [p for p in pool if p.opener]
            if not options:
                raise ValueError("No complete passage with that opening fits the target and exclusions")
            if query:
                options = [p for p in options if p.matches or any(
                    q.matches and p.frames+q.frames <= budget and compatible(p, q) for q in pool)]
                if not options:
                    break
        # For equally relevant material prefer a different part of the recording.
        best = max(options, key=lambda p: (p.relevance*(1-.65*p.overlap), p.distance))
        picks.append(best)
        budget -= best.frames
        # Incremental novelty against individual sentences, including paired answers.
        remaining = []
        for p in pool:
            if p.frames > budget or (query and not p.matches) or not compatible(p, best):
                continue
            p.distance = min(p.distance, abs(p.start-best.start))
            p.overlap = max(p.overlap, max(similarity(a, b) for a in p.lines for b in best.lines))
            if p.overlap < .8 or (query and not best.matches):
                remaining.append(p)
        pool = remaining
    if query and not any(p.matches for p in picks):
        raise ValueError("No topic match fits the target, opening and exclusions")
    if not picks:
        raise ValueError("No complete passage fits. Check timestamps, exclusions or target duration")
    first = int(bool(hook))
    return picks[:first] + sorted(picks[first:], key=lambda p: p.start)


def build(video, transcript, output, target=60, topic="", opening="", exclude=(),
          captions=False, fps=FPS, size="source", cue_lines=False):
    """Return a project with paths relative to output. Do not write either input."""
    if (type(fps) is not int or fps not in FRAME_RATES or type(target) not in (int, float)
            or not 1/fps <= target <= 86400):
        raise ValueError("Choose a supported frame rate and a target of one frame to 86400 seconds")
    source = local(video)
    info = media_info(source)
    if info["kind"] != "video" or not info["audio"]:
        raise ValueError("Use a local video with sound")
    width, height = dimensions(info, size)
    cues = timed_cues(local(transcript), fps)
    lines = list(sentences(cues, round(info["duration"]*fps), fps, exclude, cue_lines))
    # Compare on the output clock so e.g. 4.1 s can use all 123 frames at 30 fps.
    frames = math.ceil(target*fps)
    selected = choose(lines, frames - int(frames/fps > target), fps, topic, opening)
    cuts, clips, at = [], [], 0
    for index, pick in enumerate(selected, 1):
        key = f"highlight-{index}"
        clips.append(dict(id=key, track=0, kind="video", path=str(source), fit="contain",
                          offset=pick.start/fps, at=at/fps, duration=pick.frames/fps))
        cues = [c for line in pick.lines for c in line.cues]
        if captions:
            for j, (a, b, text) in enumerate(cues):
                clips.append(dict(id=f"{key}-cue-{j}", kind="text", track=1, caption=True,
                                  text=text, at=(at+a-pick.start)/fps, duration=(b-a)/fps, y=.7,
                                  fontSize=round(min(width*.07, height*.085))))
        cuts.append(dict(id=key, at=at/fps, sourceStart=pick.start/fps, sourceEnd=pick.end/fps,
                         text=" ".join(c[2] for c in cues), topicMatches=pick.matches,
                         relevance=round(pick.relevance, 3)))
        at += pick.frames
    review = dict(sourceSeconds=info["duration"], targetSeconds=target, seconds=at/fps,
                  sentences=len(lines), excluded=sum(not s.allowed for s in lines), cuts=cuts)
    project = dict(version=2, fps=fps, name="Highlights", width=width, height=height,
                   clips=clips, highlightReview=review)
    root = Path(output).parent.resolve()
    validate(project, root)
    return portable(project, root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("transcript", type=Path, help="Source SRT or timed JSON")
    parser.add_argument("--target", type=float, default=60, help="Maximum output seconds")
    parser.add_argument("--topic", default="", help="Keep passages mentioning topic terms")
    parser.add_argument("--opening", default="", help="Start with the sentence containing this phrase")
    parser.add_argument("--exclude", action="append", default=[], help="Skip a phrase, repeatable")
    parser.add_argument("--cue-lines", action="store_true", help="One complete sentence per input cue")
    parser.add_argument("--captions", action="store_true", help="Add editable captions")
    parser.add_argument("--fps", type=int, default=FPS, choices=FRAME_RATES)
    parser.add_argument("--size", default="source")
    parser.add_argument("--out", "-o", type=Path, required=True, help="New project JSON")
    parser.add_argument("--review", type=Path, help="Optional separate JSON cut list")
    args = parser.parse_args()
    written = []
    try:
        project = build(args.video, args.transcript, args.out, args.target, args.topic,
                        args.opening, args.exclude, args.captions, args.fps, args.size, args.cue_lines)
        review = project["highlightReview"]
        for path, data in [(args.out, project), (args.review, review)]:
            if path is None:
                continue
            if path.suffix.lower() != ".json":
                raise ValueError("Choose new .json files")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as file:
                written.append(path)
                json.dump(data, file, ensure_ascii=False, indent=2)
                file.write("\n")
        print(json.dumps(dict(project=str(args.out), seconds=review["seconds"], cuts=len(review["cuts"]))))
    except (OSError, ValueError, OverflowError) as error:
        for path in written:
            path.unlink(missing_ok=True)
        parser.error(str(error))


if __name__ == "__main__":
    main()
