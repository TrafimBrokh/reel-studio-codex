"""Exercise retries without starting any media work or sending requests."""
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import api_ops


class ApiRequests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ops = api_ops.ApiOps(Path(temp.name))
        self.route = "/v1/videos"
        self.data = {"prompt": "Квадрат", "media": ["a", "b"]}
        self.create = Mock(return_value={"id": "123", "versions": [{"id": "456"}]})

    def test_exact_response_and_key_conflicts(self):
        job = self.ops.submit("job:1", self.route, self.data, self.create)
        job["versions"][0]["id"] = "changed"
        other_order = dict(reversed(list(self.data.items())))
        replay = self.ops.submit("job:1", self.route, other_order, self.create)
        self.assertEqual(replay["versions"][0]["id"], "456")
        with self.assertRaises(api_ops.Conflict):
            self.ops.submit("job:1", self.route, dict(self.data, media=["b", "a"]), self.create)
        with self.assertRaises(api_ops.Conflict):
            self.ops.submit("job:1", self.route + "/revisions", self.data, self.create)
        self.create.assert_called_once_with()

    def test_expiry_failed_and_unkeyed_requests(self):
        with patch.object(api_ops.time, "monotonic", return_value=100) as clock:
            with self.assertRaises(ValueError):
                self.ops.submit("key", self.route, {}, Mock(side_effect=ValueError()))
            self.ops.submit("key", self.route, self.data, self.create)
            clock.return_value += 86399
            self.ops.submit("key", self.route, self.data, self.create)
            self.assertEqual(self.create.call_count, 1)
            clock.return_value += 1
            self.ops.submit("key", self.route, {}, self.create)
        self.ops.submit(None, self.route, self.data, self.create)
        self.ops.submit(None, self.route, self.data, self.create)
        self.assertEqual(self.create.call_count, 4)

    def test_invalid_key_or_nonfinite_value(self):
        for key in ["", "a b", "a\n", "х", 34, "a" * 129]:
            with self.assertRaises(ValueError):
                self.ops.submit(key, self.route, self.data, self.create)
        with self.assertRaises(ValueError):
            self.ops.submit("1", self.route, {"n": float("nan")}, self.create)
        self.create.assert_not_called()

    def test_simultaneous_retries_and_independent_requests(self):
        started = threading.Event()
        release = threading.Event()

        def create():
            started.set()
            if not release.wait(5):
                raise TimeoutError()
            return self.create()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.ops.submit, "k", self.route, self.data, create)
            try:
                self.assertTrue(started.wait(5))
                retry = pool.submit(self.ops.submit, "k", self.route, self.data, create)
                with self.assertRaises(api_ops.Conflict):
                    self.ops.submit("k", self.route, {}, self.create)
                self.assertEqual(self.ops.submit("k2", self.route, {}, lambda: {"id": "2"}), {"id": "2"})
            finally:
                release.set()
            self.assertEqual(first.result(), retry.result())
        self.create.assert_called_once_with()
