import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"plugins/reel-studio/skills/edit/scripts"))
import youtube_comments as comments


@patch("youtube_comments.yt.api")
class YouTubeComments(unittest.TestCase):
    def test_preview(self, api):
        args = Mock(video="abcdefghijk", comment="parent", text="Thank you", status="published",
                    fetch=False, send=False, limit=10, page=None)
        for action in ("list", "reply", "moderate"):
            args.action = action
            self.assertTrue(comments.comments(args)["dryRun"])
        api.assert_not_called()

    def test_list_and_reply(self, api):
        parent = {"id": "parent_id", "snippet": {"textDisplay": "My comment"}}
        api.return_value = {"items": [{"id": "thread_id", "snippet": {"topLevelComment": parent}}],
                            "nextPageToken": "more"}
        args = Mock(video="abcdefghijk", action="list", fetch=True, status="published",
                    limit=10, page="page")
        result = comments.comments(args)
        self.assertEqual(result["nextPage"], "more")
        self.assertEqual(result["comments"][0]["commentId"], "parent_id")
        self.assertEqual(api.call_args.args[1]["pageToken"], "page")
        self.assertEqual(api.call_args.args[1]["textFormat"], "plainText")
        args = Mock(comment="parent_id", text="Спасибо!", action="reply", send=True)
        api.return_value = {"id": "reply_id"}
        self.assertEqual(comments.comments(args)["replyId"], "reply_id")
        api.assert_called_with("comments", {"part": "snippet"},
                               {"snippet": {"parentId": "parent_id", "textOriginal": "Спасибо!"}})

    def test_empty_reply_and_hold(self, api):
        args = Mock(comment="parent", action="reply", send=True, text="   ")
        with self.assertRaises(ValueError):
            comments.comments(args)
        api.assert_not_called()
        args.action = "moderate"
        args.status = "heldForReview"
        self.assertTrue(comments.comments(args)["accepted"])
        api.assert_called_once_with("comments/setModerationStatus",
                                    {"id": "parent", "moderationStatus": "heldForReview"}, b"")
