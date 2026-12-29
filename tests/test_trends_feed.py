"""Offline feed, private imports and chart handling without live accounts."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

EDIT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(EDIT / "scripts"))
import trends
import trend_sources as sources
import tool_trends

NOW = trends.seconds("2026-03-20T12:00:00Z")
TT = dict(id="1234", share_url="https://www.tiktok.com/@Studio/video/1234?lang=de",
          create_time=int(NOW - 300), view_count=8, like_count=2, comment_count=3,
          video_description="#coffee art")
WIKI = {"items": [dict(project="en.wikipedia", year="2026", month="03", day="19", articles=[
    dict(article="Main_Page", views=400, rank=1), dict(article="Special:Test", views=30, rank=2),
    dict(article="Field_sport", views=25, rank=3), dict(article="Coffee_bean", views=20, rank=4)])]}


class Feed(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="local ideas ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.session = SimpleNamespace(storage=self.root)
        self.path = self.root / "trends.sqlite3"
        self.db = trends.database(self.path)
        self.addCleanup(self.db.close)
        network = patch.object(sources, "read_json", side_effect=AssertionError("unexpected network"))
        self.get = network.start()
        self.addCleanup(network.stop)

    def cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(io.StringIO()):
            trends.main(["--db", str(self.path), *map(str, args)])
        return json.loads(buf.getvalue()) if buf.getvalue() else None

    def test_offline_start_without_fabricated_metrics(self):
        output = self.root / "new feed.json"
        self.cli("feed", "--niche", "food", "--out", output)
        data = json.loads(output.read_text())
        self.assertEqual(data["public"], [])
        self.assertEqual(data["recommendations"], [])
        self.assertEqual(len(data["ideas"]), 2)
        self.assertTrue(all("views" not in row and row["niche"] == "food" for row in data["ideas"]))
        with self.assertRaises(SystemExit):
            self.cli("feed", "--refresh", "wiki", "--out", output)
        self.get.assert_not_called()

    def test_tiktok_instagram_separate_identity_and_stats(self):
        rows = [TT, dict(TT, id="1235"), dict(TT, username="other"), dict(TT, share_url="https://bad/")]
        batch = trends.export_rows({"data": {"videos": rows}}, NOW - 60)
        stats = {"videos": [dict(videoId="1234", views=50, likes=3, comments=4)],
                 "fetchedAt": trends.utc(NOW)}
        instagram = [dict(shortCode="1234", handle="studio", type="reels",
                          timestamp=trends.utc(NOW - 600), caption="#coffee", views=9)]
        result = trends.ingest_batches(self.db, [batch, (instagram, NOW), trends.export_rows(stats, NOW)])
        self.assertEqual((result["added_snapshots"], result["reels"]), (3, 2))
        self.assertEqual(sum(result["skipped"].values()), 3)
        tt, ig = trends.recommend(self.db, NOW, per_handle=1)["recommendations"]
        self.assertEqual((tt["shortcode"], tt["value"], tt["topics"]), ("tiktok:1234", 50, ["coffee"]))
        self.assertEqual(tt["url"], "https://www.tiktok.com/@studio/video/1234")
        self.assertEqual(tt["baseline_count"], 0)
        self.assertEqual(ig["platform"], "instagram")
        self.assertEqual(trends.feed(self.db, NOW, "sport")["recommendations"], [])
        self.assertEqual(trends.feed(self.db, NOW, "food", metric="engagement")["recommendations"][0]["value"], 7)
        trends.feedback(self.db, tt["shortcode"], "hide")
        self.assertEqual(trends.recommend(self.db, NOW)["recommendations"][0]["platform"], "instagram")

    def test_wiki_topics_optin_cache_expiry_stale_and_authority(self):
        self.get.side_effect = [WIKI, ValueError("offline")]
        trends.profile(self.db, ["coffee"])
        data = trends.feed(self.db, NOW, lang="en", automatic=True)
        self.assertEqual([r["rank"] for r in data["public"]], [4, 3])
        self.assertEqual(data["public"][0]["url"], "https://en.wikipedia.org/wiki/Coffee_bean")
        item, = trends.feed(self.db, NOW + 100, lang="en", niche="food", automatic=True)["public"]
        self.assertEqual(item["views"], 20)
        self.get.assert_called_once_with("wikimedia.org", "/api/rest_v1/metrics/pageviews/top/en.wikipedia.org/all-access/2026/03/19")
        self.assertEqual(trends.feed(self.db, NOW, lang="ru")["public"], [])
        stale = trends.feed(self.db, NOW + 23000, lang="en", automatic=True)
        self.assertEqual(stale["warning"], "offline")
        self.assertEqual(stale["public"], data["public"])
        self.assertEqual(stale["recommendations"], [])

    def test_wiki_late_publication_and_malformed_response(self):
        self.get.side_effect = [FileNotFoundError(), WIKI, {}, WIKI]
        self.assertEqual(sources.wiki_top("en", NOW + trends.DAY)[0]["date"], "2026-03-19")
        for _ in range(2):
            with self.assertRaises(ValueError):
                sources.wiki_top("ru", NOW)

    def test_operator_dataset_only_and_idempotent(self):
        with patch.dict(os.environ, {"REEL_TRENDS_DATASET_URL": "https://host.example?a=secret"}):
            with self.assertRaises(ValueError):
                sources.dataset()
        self.get.assert_not_called()
        self.get.side_effect = [dict(fetched_utc=trends.utc(NOW), videos=[TT])] * 2
        with patch.dict(os.environ, {"REEL_TRENDS_DATASET_URL": "https://feed.example/latest.json"}):
            for expected in [1, 0]:
                result = self.cli("feed", "--refresh", "dataset")
                self.assertEqual(result["imported"]["added_snapshots"], expected)
                self.get.assert_called_with("feed.example", "/latest.json")

    def test_youtube_offline_preview_and_key_in_header_only(self):
        self.assertTrue(self.cli("youtube")["preview"])
        self.get.assert_not_called()
        self.get.side_effect = [dict(items=[
            dict(id="A_123456789", snippet=dict(title="Test"), statistics={"viewCount": "0"}),
            dict(id="unsafe/skip"), dict(id="B_123456789", snippet=dict(title="Hidden"))])]
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "fixture"}):
            data = self.cli("youtube", "--region", "GB", "--execute")
        self.assertEqual([r["views"] for r in data["videos"]], [0, None])
        host, path, headers = self.get.call_args.args
        self.assertEqual(host, "youtube.googleapis.com")
        self.assertEqual(headers["X-Goog-Api-Key"], "fixture")
        self.assertIn("chart=mostPopular", path)
        self.assertNotIn("fixture", path + json.dumps(data))

    @patch.object(tool_trends.time, "time", return_value=NOW)
    def test_editor_import_vote_preferences_and_isolation(self, clock):
        handle = lambda **kw: tool_trends.handle(self.session, kw)
        with self.assertRaises(ValueError):
            handle(action="import", path="/other")
        data = handle(action="import", text=json.dumps([TT]), observed=NOW)
        self.assertEqual(data["imported"]["added_snapshots"], 1)
        self.assertEqual(handle(action="prefer", terms="#coffee")["interests"], ["coffee"])
        self.assertEqual(handle(action="vote", code="tiktok:1234", vote="like")["recommendations"], [])
        self.assertEqual(len(handle(action="vote", code="tiktok:1234", vote="clear")["recommendations"]), 1)
        self.assertEqual(tool_trends.handle(SimpleNamespace(storage=self.root / "other"), {})["reels"], 0)
        with self.assertRaises(ValueError):
            handle(action="vote", code="tiktok:1234", vote="invalid")
        with self.assertRaises(ValueError):
            handle(action="read", lang="../")

    @unittest.skipUnless(shutil.which("node"), "Requires Node.js")
    def test_editor_consent_and_vote_controls(self):
        code = r"""
const assert = require("node:assert/strict");
const controls={}, calls=[];
function node() {
  return {children:[],options:[],style:{},append(n){this.children.push(n)},replaceChildren(){this.children=[]},
    add(option){this.options.push(option)}, value:"views"};
}
const dom = {open:true,querySelector:key=>controls[key] ||= node(),querySelectorAll:()=>[]};
const get = key => controls["[data-"+key+"]"];
const project = {clips:[]};
let tool;
const context = {project,document:{createElement:node},registerTool:t=>tool=t,toolDialog:()=>dom,
  request:async(path,data)=>{
    assert.equal(path,"tool/trends");
    calls.push(data);
    return {niche:"all",interests:[],ideas:[],public:[],recommendations:[{
      platform:"tiktok",handle:"test",caption:"<img>",url:"javascript:alert()",value:1,metric:"views",
      shortcode:"tiktok:1234",observed_utc:"now"}]};
  }};
require("node:vm").runInNewContext(require("node:fs").readFileSync(process.argv[1],"utf8"),context);
(async()=>{
  await tool.run();
  assert.equal(calls[0].action,"read");
  const post = get("posts").children[1];
  assert.equal(post.children[0].href,undefined);
  assert.equal(post.children[1].textContent,"<img>");
  await post.children[3].onclick();
  assert.equal(calls[1].vote,"like");
  await get("undo").onclick();
  assert.equal(calls[2].vote,"clear");
  await get("auto").onchange({target:{checked:true}});
  await tool.run();
  assert.deepEqual(calls.map(x=>x.action),["read","vote","vote","auto","auto"]);
})().catch(err=>{console.error(err);process.exit(1)});
"""
        subprocess.run(["node", "-e", code, str(EDIT / "assets/editor/tools/trends.js")], check=True, timeout=10)


class Transport(unittest.TestCase):
    @patch("http.client.HTTPSConnection")
    def test_refuse_redirect_and_oversize_response(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 302
        with self.assertRaisesRegex(ValueError, "302"):
            sources.read_json("wikimedia.org", "/path")
        self.assertEqual(connect.call_count, 1)
        response.status = 200
        response.read.return_value = b"[] "
        with patch.object(sources, "LIMIT", 2), self.assertRaises(ValueError):
            sources.read_json("wikimedia.org", "/path")
        connect.return_value.close.assert_called()
