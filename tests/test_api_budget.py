"""Test generation spending controls with local fixtures and mock callbacks."""
import json
import secrets
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
import api_budget
import api_ops


class VideoBudget(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="generation tests ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = secrets.token_hex(16)
        self.quote = {"reservation": "image.1", "cents": 30}

    def test_strict_limits_and_default_deny(self):
        for limit in [True, -1, 1.0, "35", 1_000_001]:
            with self.assertRaises(ValueError):
                api_ops.ApiOps(self.root, max_spend_cents=limit)
        budget = api_ops.ApiOps(self.root).budget
        generate = Mock()
        self.assertEqual(budget.status(), dict(maxSpendCents=0, reservedCents=0, remainingCents=0))
        with self.assertRaises(api_ops.Conflict):
            budget.run(self.job, self.quote, generate)
        generate.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_reservations_cannot_increase_cap_or_claim_credits(self):
        budget = api_ops.ApiOps(self.root, max_spend_cents=100).budget
        for data in [None, [], {}, dict(self.quote, cap=1000), dict(self.quote, reservation=" "),
                     dict(self.quote, reservation="x" * 129), dict(self.quote, reservation=1)]:
            with self.assertRaises(ValueError):
                budget.reserve(self.job, data)
        for bad in [0, -1, True, 1.5, "12", 1_000_001]:
            with self.assertRaises(ValueError):
                budget.reserve(self.job, dict(self.quote, cents=bad))
        with self.assertRaises(ValueError):
            budget.reserve("bad-id", self.quote)
        self.assertEqual(budget.status()["reservedCents"], 0)

    def test_replay_conflict_cross_job_and_read_only_audit(self):
        budget = api_ops.ApiOps(self.root, max_spend_cents=60).budget
        receipt = budget.reserve(self.job, self.quote)
        self.assertEqual(receipt, dict(self.quote, id=self.job, created=True, maxSpendCents=60,
                                       reservedCents=30, remainingCents=30))
        self.assertEqual(budget.reserve(self.job, self.quote), dict(receipt, created=False))
        with self.assertRaises(api_ops.Conflict):
            budget.reserve(self.job, dict(self.quote, cents=20))
        other = secrets.token_hex(16)
        self.assertEqual(budget.reserve(other, self.quote)["remainingCents"], 0)
        with self.assertRaises(api_ops.Conflict):
            budget.reserve(self.job, {"reservation": "extra", "cents": 1})
        out = subprocess.check_output([sys.executable, "-B", api_budget.__file__, self.root])
        self.assertEqual(json.loads(out), dict(budget.status(), jobs={self.job: 30, other: 30}))

    def test_concurrent_users_share_one_limit(self):
        budget = api_ops.ApiOps(self.root, max_spend_cents=30).budget

        def reserve(i):
            try:
                return budget.reserve(self.job, dict(self.quote, reservation=str(i)))["created"]
            except api_ops.Conflict:
                return False

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(reserve, range(8))), 1)
        self.assertEqual(budget.status()["remainingCents"], 0)

    def test_ambiguous_provider_failure_is_never_retried_or_refunded(self):
        budget = api_ops.ApiOps(self.root, max_spend_cents=31).budget
        adapter = Mock(side_effect=TimeoutError())
        with self.assertRaises(TimeoutError):
            budget.run(self.job, self.quote, adapter)
        with self.assertRaises(api_ops.Conflict):
            budget.run(self.job, self.quote, adapter)
        adapter.assert_called_once_with(max_cents=30)
        success = Mock(return_value=b"synthetic")
        result = budget.run(self.job, dict(reservation="next", cents=1), success)
        self.assertEqual(result, b"synthetic")
        success.assert_called_once_with(max_cents=1)
        self.assertEqual(budget.status()["remainingCents"], 0)
