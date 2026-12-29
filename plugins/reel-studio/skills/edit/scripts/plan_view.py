"""Printable single-file plan and an optional static, fragment-based viewer."""
import base64
from datetime import date
import hashlib
from html import escape
import json
import re
import zlib

from plan_references import summary


STYLE = """
*{box-sizing:border-box}
:root{font:16px/1.5 system-ui,sans-serif;color:#142632;background:#edf2f2;--ink:#122a36;--teal:#086956}
body{margin:0;overflow-wrap:anywhere}main{max-width:70rem;margin:auto;padding:2rem 1rem 4rem}
header,article{border-radius:1.6rem;padding:clamp(1.2rem,4vw,2.5rem)}
header{background:linear-gradient(115deg,#102635,#124942);color:white}
h1,h2,h3,p,ol,blockquote{margin:0}h1,h2{line-height:1.12;letter-spacing:-.035em;text-wrap:balance}
h1{font-size:clamp(2rem,6vw,4rem);margin:.5rem 0 1rem}h2{font-size:clamp(1.6rem,4vw,2.4rem)}
h3,.label{font-size:.77rem;letter-spacing:.08em;text-transform:uppercase;font-weight:750;color:var(--teal)}
header .label{color:#92f2cf}header small{display:block;color:#ceeee5;margin-top:1rem}
nav{display:grid;grid-template-columns:repeat(7,1fr);gap:.5rem;margin:1rem 0}
.jump{background:white;color:var(--ink);border:0;border-radius:.9rem;cursor:pointer;padding:.8rem .25rem;
 font:inherit;text-decoration:none;text-align:center}.jump strong{display:block}.jump small{font-variant-numeric:tabular-nums}
.jump:hover,.jump:focus-visible{background:#b4efd9}a:focus-visible,button:focus-visible{outline:3px solid #006cbb}
article{background:white;box-shadow:0 .4rem 1.5rem #122a3607;margin-top:1rem;scroll-margin:1rem}
article:target{outline:2px solid #228369}.meta{display:flex;flex-wrap:wrap;gap:.45rem;margin-bottom:.9rem}
.meta span{font-size:.85rem;border-radius:2rem;padding:.25rem .75rem;background:#edf2f3}
.meta span:first-child{background:var(--ink);color:white}
blockquote{font-size:1.2rem;font-weight:600;margin:.7rem 0 .4rem}.alt,footer{color:#526570}
.columns{display:grid;grid-template-columns:1.2fr 1fr;gap:2rem;margin-top:1.6rem}
ol{list-style:none;padding:0}li{display:grid;grid-template-columns:5rem 1fr;gap:.4rem;padding:.75rem 0;
 border-bottom:1px solid #e1eaeb}li:last-child{border:0}
.stamp{color:var(--teal);font-size:.9rem;font-variant-numeric:tabular-nums}li strong{display:block;margin-top:.25rem}
aside{display:grid;align-content:start;gap:1rem}.panel{padding:1.1rem;border-radius:1rem;background:#f1f5f6}
.example{background:#e5f7ef}.panel>*+*{margin-top:.55rem}.caption{white-space:pre-line}
.panel a{display:block;color:#07584a;font-weight:650;text-underline-offset:.2rem}
.panel small{display:block;color:#354b55}footer{margin-top:1.5rem;font-size:.9rem}
@media(max-width:720px){main{padding:.75rem}.columns{grid-template-columns:1fr;gap:1rem}
 nav{gap:.22rem}.jump{font-size:.77rem;padding:.55rem .1rem;border-radius:.55rem}
 li{grid-template-columns:4.2rem 1fr}.stamp{font-size:.78rem}}
@media print{body,:root{background:white;color:black;font-size:10pt}main{max-width:none;padding:0}
 nav,header small{display:none}header,article{background:white;color:black;box-shadow:none;padding:.25cm}
 header .label{color:#086956}h1{font-size:18pt}h2{font-size:16pt}article+article{break-before:page}
 .columns{grid-template-columns:1.25fr 1fr;gap:1rem}.panel,li{break-inside:avoid}
 .panel a::after{content:" " attr(href);font-weight:400;font-size:8pt}}
"""


def tree(plan):
    ru = plan["language"] == "ru"
    days = plan["days"]
    names = ("Пн Вт Ср Чт Пт Сб Вс" if ru else "Mon Tue Wed Thu Fri Sat Sun").split()
    measured = sum("performance" in d for d in days)
    stats = f"{measured}/7 " + ("с примерами выше медианы" if ru else "with above-median examples")
    title = "План съёмки" if ru else "Shooting plan"
    alert = ("Черновик. Время ориентировочное. Публикаций нет." if ru
             else "Draft only. Times are suggestions. Nothing is scheduled.")
    header = ("header", ("p.label", f"Reel Studio  /  {title}  /  {plan['platform']}"),
              ("h1", plan["product"]),
              ("p", f"{days[0]['date']} – {days[-1]['date']}  ·  {plan['timezone']}  ·  {stats}"),
              ("small", alert))
    jumps, cards = [], []
    sec = "с" if ru else "s"
    for i, day in enumerate(days, 1):
        when = date.fromisoformat(day["date"])
        jumps.append(("jump", str(i), ("strong", names[when.weekday()]), ("small", when.strftime("%d.%m"))))
        shots = []
        for shot in day["shots"]:
            line = [("strong", shot["line"])] if shot["line"] else []
            shots.append(("li", ("span.stamp", f"{shot['start']}–{shot['end']} {sec}"),
                          ("div", shot["visual"], *line)))
        example = []
        if "inspiration" in day:
            ref = day["inspiration"]
            label = "Открыть видео" if ru else "Open video"
            example = [("link", ref["url"], f"{label} · #{ref['topic']} ↗"), ("p", day["reference_prompt"])]
        cards.append(("article", str(i),
                      ("div.meta", ("span", f"{i:02} / 07"), ("span", f"{day['date']} · {day['time']}"),
                       ("span", f"{day['duration']} {sec}"), ("span", day["metric"]), ("span", day["source_id"])),
                      ("h2", day["angle"]), ("blockquote", day["hook"]),
                      ("p.alt", ("Вариант Б — " if ru else "Alternate hook — ") + day["alternate_hook"]),
                      ("div.columns",
                       ("div", ("h3", "Кадры" if ru else "Shot list"), ("ol", *shots)),
                       ("aside", ("div.panel", ("h3", "Подпись" if ru else "Caption"), ("p.caption", day["caption"])),
                        ("div.panel.example", ("h3", "Референс" if ru else "Reference"), *example,
                         ("small", summary(day, ru)))))))
    note = ("Проверьте факты и права на материалы до съёмки. Сравнения основаны только на переданной выборке."
            if ru else "Verify claims and permissions before filming. Comparisons reflect only the supplied sample.")
    return ("main", header, ("nav", *jumps), *cards, ("footer", note))


def markup(node):
    if isinstance(node, str):
        return escape(node)
    name, *children = node
    tag, *classes = name.split(".")
    attrs = ""
    if tag == "jump":
        tag, attrs = "a", f' class="jump" href="#day-{children.pop(0)}"'
    elif tag == "article":
        attrs = f' id="day-{children.pop(0)}"'
    elif tag == "link":
        tag, attrs = "a", f' rel="noopener noreferrer" target="_blank" href="{escape(children.pop(0))}"'
    elif classes:
        attrs = f' class="{" ".join(classes)}"'
    return f"<{tag}{attrs}>" + "".join(map(markup, children)) + f"</{tag}>"


# The shared fragment is untrusted. Rebuild only text, layout tags and direct
# video links. Never pass decoded data to an HTML parser or script evaluator.
VIEWER = r"""
const tags = new Set("main header p h1 small nav strong article div span h2 blockquote h3 ol li aside footer".split(" "));
const video = /^https:\/\/www\.(?:instagram\.com\/reel\/[A-Za-z0-9_-]{1,64}\/|tiktok\.com\/@[a-z0-9._]{1,30}\/video\/[1-9][0-9]{0,20})$/;
function build(node, depth = 0) {
  if (typeof node === "string") return document.createTextNode(node);
  if (!Array.isArray(node) || depth > 12) throw Error();
  const [name, ...children] = node;
  const [tag, ...classes] = name.split(".");
  let el;
  if (tag === "jump" || tag === "article") {
    const n = children.shift();
    if (typeof n !== "string" || !/^[1-7]$/.test(n)) throw Error();
    el = document.createElement(tag === "jump" ? "button" : "article");
    if (tag === "jump") {
      el.className = "jump";
      el.addEventListener("click", () => document.getElementById("day-" + n)?.scrollIntoView());
    } else el.id = "day-" + n;
  } else if (tag === "link") {
    const url = children.shift();
    if (typeof url !== "string" || !video.test(url)) throw Error();
    el = document.createElement("a");
    el.href = url;
    el.target = "_blank";
    el.rel = "noopener noreferrer";
  } else {
    if (!tags.has(tag)) throw Error();
    el = document.createElement(tag);
    el.className = classes.join(" ");
  }
  for (const child of children) el.append(build(child, depth + 1));
  return el;
}
async function loadPlan(hash) {
  if (!/^#v1\.[a-zA-Z0-9_-]{1,32000}$/.test(hash)) throw Error();
  const raw = atob(hash.slice(4).replace(/-/g,"+").replace(/_/g,"/"));
  const zip = Uint8Array.from(raw, c => c.charCodeAt(0));
  const reader = new Blob([zip]).stream().pipeThrough(new DecompressionStream("deflate")).getReader();
  const bytes = new Uint8Array(160000);
  let length = 0;
  while (true) {
    const {value, done} = await reader.read();
    if (done) break;
    if (length + value.length > bytes.length) { await reader.cancel(); throw Error(); }
    bytes.set(value, length);
    length += value.length;
  }
  const [lang, data] = JSON.parse(new TextDecoder().decode(bytes.subarray(0, length)));
  if (!["ru","en"].includes(lang) || data[0] !== "main") throw Error();
  document.documentElement.lang = lang;
  document.body.replaceChildren(build(data));
}
loadPlan(location.hash).catch(() => {
  document.body.textContent = "Cannot open this plan. Ask for the full link or plan.html. / Запросите полную ссылку или plan.html.";
});
"""


def document(lang, title, body, script=""):
    policy = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    if script:
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        policy += f"; script-src 'sha256-{digest}'"
        body += "<script>" + script + "</script>"
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="referrer" content="no-referrer"><meta name="robots" content="noindex">'
            f'<title>{escape(title)} · Reel Studio</title><style>{STYLE}</style></head>'
            f'<body>{body}</body></html>\n')


def pages(plan, viewer_url=None):
    layout = tree(plan)
    result = {"plan.html": document(plan["language"], plan["product"], markup(layout))}
    if viewer_url is not None:
        if not re.fullmatch(r"https://(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,63}/(?:[A-Za-z0-9_-]+/)*viewer\.html",
                            viewer_url):
            raise ValueError("Use a trusted HTTPS viewer URL ending in /viewer.html without credentials or queries")
        payload = json.dumps([plan["language"], layout], ensure_ascii=False, separators=(",", ":")).encode()
        encoded = base64.urlsafe_b64encode(zlib.compress(payload, 9)).decode().rstrip("=")
        if len(payload) > 160000 or len(encoded) > 32000:
            raise ValueError("Plan too large for a link. Omit --viewer-url and share plan.html directly")
        result["viewer.html"] = document("en", "Weekly plan", "<main>Reel Studio · JavaScript required</main>", VIEWER)
        result["share-link.txt"] = f"{viewer_url}#v1.{encoded}\n"
    return result
