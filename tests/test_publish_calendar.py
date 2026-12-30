"""Offline tests for local posting times and private calendar reminders."""
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"))
from publish_calendar import calendar_text, slots


class PublishCalendar(unittest.TestCase):
    def test_interval_preserves_local_time_across_dst(self):
        zone = "Europe/London"
        self.assertEqual(slots("2027-03-26T18:45", zone, 2, 2), [
            {"local": "2027-03-26T18:45:00+00:00", "utc": "2027-03-26T18:45:00Z", "timezone": zone},
            {"local": "2027-03-28T18:45:00+01:00", "utc": "2027-03-28T17:45:00Z", "timezone": zone},
        ])

    def test_gap_and_overlap_even_in_later_slots(self):
        for start in ("2027-03-27T01:30", "2027-10-30T01:30"):
            with self.subTest(start=start), self.assertRaises(ValueError):
                slots(start, "Europe/London", 2, 1)

    def test_invalid_inputs(self):
        start = "2027-01-01T10:00"
        for bad in ("2027-02-29T10:00", "2027-01-01", start + "Z", start + ":30", start + "+01:00"):
            with self.subTest(start=bad), self.assertRaises(ValueError):
                slots(bad, "UTC", 1, 1)
        for zone in ("Mars/Unknown", "../UTC", ""):
            with self.subTest(zone=zone), self.assertRaises(ValueError):
                slots(start, zone, 1, 1)
        for bad in (0, -1, True, 1.5, "1", 100_000):
            for args in ((bad, 1), (1, bad)):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    slots(start, "UTC", *args)
        with self.assertRaises(ValueError):
            slots("9999-12-31T12:00", "UTC", 2, 1)

    def test_calendar_rejects_property_in_utc(self):
        slot = slots("2027-01-01T10:00", "UTC", 1, 1)[0]
        slot["utc"] += "\r\nMETHOD:REQUEST"
        with self.assertRaises(ValueError):
            calendar_text([dict(id="1", title="A", platform="youtube", slot=slot)])

    def test_calendar_utc_folding_and_injection(self):
        slot = slots("2027-01-01T05:35", "Asia/Kathmandu", 1, 1)[0]
        title = "A,B;C\\D\r\nATTENDEE:bad " + "🎬" * 30
        posts = [dict(id=str(i), title=title, platform=name, slot=slot)
                 for i, name in enumerate(("instagram", "youtube"), 1)]
        raw = calendar_text(posts)
        self.assertTrue(raw.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(raw.endswith("END:VCALENDAR\r\n"))
        self.assertNotRegex(raw, r"(?<!\r)\n|\r(?!\n)")
        self.assertTrue(all(len(line.encode()) <= 75 for line in raw.split("\r\n")))
        unfolded = raw.replace("\r\n ", "")
        self.assertNotIn("\r\nATTENDEE:", unfolded)
        self.assertIn(r"A\,B\;C\\D\nATTENDEE:bad " + "🎬" * 30, unfolded)
        lines = unfolded.split("\r\n")
        for line in ("BEGIN:VEVENT", "END:VEVENT", "STATUS:TENTATIVE", "CLASS:PRIVATE",
                     "DTSTART:20261231T235000Z", "DURATION:PT15M"):
            self.assertEqual(lines.count(line), 2, line)
        self.assertEqual(len(re.findall(r"\r\nDTSTAMP:\d{8}T\d{6}Z\r\n", unfolded)), 2)
        uids = re.findall(r"\r\nUID:([^\r]+)", unfolded)
        self.assertEqual(len(set(uids)), 2)
        again = calendar_text(posts).replace("\r\n ", "")
        self.assertEqual(uids, re.findall(r"\r\nUID:([^\r]+)", again))
        revised = calendar_text([dict(posts[0], caption="Another cut")])
        self.assertNotIn(uids[0], revised.replace("\r\n ", ""))


if __name__ == "__main__":
    unittest.main()
