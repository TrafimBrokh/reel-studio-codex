import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import youtube_stats


@patch("youtube_stats.yt.api")
class YouTubeStats(unittest.TestCase):
    def test_preview_and_validation(self, api):
        args = Mock(ids=["abcdefghijk", "abcdefghijk"], fetch=False)
        self.assertEqual(youtube_stats.report(args)["videoIds"], ["abcdefghijk"])
        args.ids = ["bad"]
        with self.assertRaises(ValueError):
            youtube_stats.report(args)
        api.assert_not_called()

    def test_report_and_missing(self, api):
        ids = ["abcdefghijk", "1234567890a", "1234567890b", "1234567890c"]
        api.return_value = {"items": [
            {"id": ids[0], "statistics": {"viewCount": "11", "likeCount": "0"}},
            {"id": ids[1], "statistics": {"viewCount": "100", "likeCount": "5", "commentCount": "3"}},
            {"id": ids[2], "statistics": {"viewCount": "0", "likeCount": "0", "commentCount": "0"}}]}
        with tempfile.TemporaryDirectory() as tmp:
            args = Mock(ids=ids, fetch=True, out=Path(tmp)/"new dir"/"video stats.json")
            result = youtube_stats.report(args)
            self.assertEqual(json.loads(args.out.read_text()), result)
            self.assertEqual(result["missingIds"], ids[3:])
            self.assertEqual([r["likesPlusCommentsPer100Views"] for r in result["videos"]],
                             [8.0, None, None])
            self.assertEqual(api.call_args.args[1]["id"], ",".join(ids))
            with self.assertRaisesRegex(ValueError, "fresh"):
                youtube_stats.report(args)
            api.assert_called_once()
