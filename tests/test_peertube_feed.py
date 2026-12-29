"""Simulated PeerTube public listings, no network or private media."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

EDIT = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit"
sys.path.insert(0, str(EDIT / "scripts"))
import tool_peertube as peer

ROW = dict(uuid="12345678-1000-4000-abcd-000000000001", name="Field notes", duration=45, views=10,
           channel={"displayName": "Synthetic"}, publishedAt="2026-03-19T15:00:00.000Z",
           category={"label": "Science & Technology"}, licence={"id": 2, "label": "Attribution - Share Alike"},
           nsfw=False, isLive=False, privacy={"id": 1}, url="https://invalid.example/watch",
           thumbnailPath="/private", description="Do not copy")
HOST = "tilvids.com"


@patch.object(peer, "read_json")
class PublicVideoFeed(unittest.TestCase):
    def test_preview_offline_and_single_read(self, get):
        buf = io.StringIO()
        with redirect_stdout(buf):
            peer.main(["--seconds", "60", "--niche", "tech"])
        self.assertTrue(json.loads(buf.getvalue())["preview"])
        get.assert_not_called()
        get.return_value = {"data": [ROW]}
        buf = io.StringIO()
        with redirect_stdout(buf):
            peer.main(["--seconds", "60", "--niche", "tech", "--execute"])
        video, = json.loads(buf.getvalue())["videos"]
        self.assertEqual(video["url"], "https://" + HOST + "/videos/watch/" + ROW["uuid"])
        self.assertEqual(video["licence"], ROW["licence"]["label"])
        self.assertNotIn("thumbnailPath", video)
        self.assertNotIn("description", video)
        get.assert_called_once()
        server, path = get.call_args.args
        self.assertEqual(server, HOST)
        self.assertEqual(urlsplit(path).path, "/api/v1/videos")
        params = parse_qs(urlsplit(path).query)
        self.assertEqual(params["sort"], ["-trending"])
        self.assertEqual(params["nsfw"], ["false"])
        self.assertNotIn("tech", path)

    def test_strict_metadata_and_preserve_order(self, get):
        bad = [dict(ROW, **changes) for changes in [
            dict(nsfw=True), dict(isLive=True), dict(blacklisted=True), dict(duration=-1), dict(duration=181),
            dict(views=False), dict(views=None), dict(privacy={"id": 2}), dict(licence=None), dict(licence={"id": 8}),
            dict(uuid="../"), dict(publishedAt="yesterday"), dict(name=""), dict(channel=None)]]
        good = dict(ROW, views=900, uuid=ROW["uuid"][:-1] + "2")
        get.return_value = {"data": [*bad, ROW, ROW, good]}
        rows = peer.fetch(HOST)
        self.assertEqual([r["views"] for r in rows], [10, 900])
        self.assertEqual([r["source_position"] for r in rows], [len(bad)+1, len(bad)+3])

    def test_session_cache_duration_niche_and_expiry(self, get):
        session = SimpleNamespace()
        def run(**args):
            return peer.handle(session, args)
        get.side_effect = [{"data": [dict(ROW, duration=70)]}, OSError("down"), {"data": []}]
        self.assertEqual(run()["videos"], [])
        get.assert_not_called()
        with patch.object(peer.time, "time", return_value=12345):
            data = run(mode="auto", duration=90, niche="tech")
            self.assertEqual(len(data["videos"]), 1)
            self.assertEqual(run(mode="auto", duration=60)["videos"], [])
            self.assertEqual(run(niche="food")["videos"], [])
            self.assertEqual(run(source="framatube.org")["videos"], [])
            get.assert_called_once()
        with patch.object(peer.time, "time", return_value=12345 + peer.MAX_AGE):
            stale = run(mode="auto")
            self.assertEqual(stale["updated_utc"], data["updated_utc"])
            self.assertEqual(stale["videos"], data["videos"])
            self.assertTrue(stale["warning"])
            self.assertEqual(run(mode="refresh")["videos"], [])
        self.assertEqual(peer.handle(SimpleNamespace(), {})["videos"], [])

    def test_reject_untrusted_hosts_or_invalid_response(self, get):
        for args in [dict(source="localhost"), dict(source="tilvids.com/path"), dict(niche="private"),
                     dict(duration=360), dict(duration=True), dict(mode="write")]:
            with self.assertRaises(ValueError):
                peer.handle(SimpleNamespace(), args)
        get.assert_not_called()
        get.return_value = {"items": []}
        with self.assertRaises(ValueError):
            peer.handle(SimpleNamespace(), {"mode": "refresh"})

    @unittest.skipUnless(shutil.which("node"), "Requires Node.js")
    def test_editor_only_refreshes_after_consent(self, get):
        code = r"""
const assert = require("node:assert/strict");
const controls={}, calls=[];
function node() {
  return {children:[],options:[],style:{},append(n){this.children.push(n)},replaceChildren(){this.children=[]},
    add(option){this.options.push(option)}, value:"views"};
}
const dom = {open:true,querySelector:key=>controls[key] ||= node(),querySelectorAll:()=>[]};
const get = key => controls["[data-"+key+"]"];
let tool;
const context = {project:{},document:{createElement:node},registerTool:t=>tool=t,toolDialog:()=>dom,
  request:async(path,data)=>{
    if(path==="tool/trends")return {niche:"all",interests:[],ideas:[],public:[],recommendations:[]};
    assert.equal(path,"tool/peertube");
    calls.push(data);
    return {source:data.source,updated_utc:"2026-02-01T10:00:00Z",videos:[{
      title:"<script>",url:"https://tilvids.com/videos/watch/123",published_utc:"2026-02-01T10:00:00Z",
      channel:"Studio",seconds:20,views:10,licence:"Attribution"}]};
  }};
require("node:vm").runInNewContext(require("node:fs").readFileSync(process.argv[1],"utf8"),context);
(async()=>{
  await tool.run();
  assert.equal(calls.length,0);
  await get("peer").onclick();
  const link=get("shorts").children[0].children[0];
  assert.equal(link.textContent,"<script>");
  assert.equal(link.rel,"noopener noreferrer");
  await get("duration").onchange({target:{value:"60"}});
  assert.equal(calls[1].duration,60);
  await get("peer-auto").onchange({target:{checked:true}});
  await tool.run();
  await get("instance").onchange({target:{value:"framatube.org"}});
  assert.equal(get("peer-auto").checked,false);
  await tool.run();
  assert.deepEqual(calls.map(x=>x.mode),["refresh","read","auto","auto"]);
})().catch(err=>{console.error(err);process.exit(1)});
"""
        subprocess.run(["node", "-e", code, str(EDIT / "assets/editor/tools/trends.js")], check=True, timeout=10)
