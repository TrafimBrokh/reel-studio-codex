"""Offline checks for the native iPhone sheet. No Photos permission is requested."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


APP = Path(__file__).resolve().parents[1] / "native/ios/ReelStudio"


@unittest.skipUnless(shutil.which("swiftc"), "requires Swift")
class PhotoSearchTests(unittest.TestCase):
    def test_query_on_synthetic_evidence(self):
        main = r'''
import Foundation

var calendar = Calendar(identifier: .gregorian)
calendar.firstWeekday = 2
calendar.timeZone = TimeZone(identifier: "Europe/London")!
func date(_ month: Int, _ day: Int, _ hour: Int = 0) -> Date {
    calendar.date(from: DateComponents(year: 2025, month: month, day: day, hour: hour))!
}
func parse(_ input: String) throws -> PhotoSearchQuery {
    try PhotoSearchQuery(input, now: date(3, 31, 10), calendar: calendar)
}

let q = try parse("Найди видео с собакой на пляже вчера")
precondition(q.dates == date(3, 30)..<date(3, 31))
precondition(q.dates!.upperBound.timeIntervalSince(q.dates!.lowerBound) == 23 * 3600)
precondition(!q.dates!.contains(date(3, 31)))
precondition(q.needsVision)
var labels = Set(PhotoSearchQuery.words("animal_dog"))
precondition(!q.matches(labels))
labels.formUnion(PhotoSearchQuery.words("BEACH, sand"))
precondition(q.matches(labels))
let sign = try parse("Ёлка Café last week")
precondition(sign.dates == date(3, 24)..<date(3, 31))
precondition(sign.matches(Set(PhotoSearchQuery.words("ЕЛКА · CAFÉ"))))
let printed = Set(PhotoSearchQuery.printedWords("OCTAHOBKA LIBRARY"))
let bilingual = try parse("остановка library")
precondition(bilingual.matches(printed))
let cat = try parse("cat")
precondition(cat.dates == nil && !cat.matches(["catch"]) && cat.matches(["kitten"]))
for text in ["2025-03-29", "позавчера", "day before yesterday"] {
    let day = try parse(text)
    precondition(!day.needsVision && day.dates == date(3, 29)..<date(3, 30))
}
for text in ["за прошлый месяц", "last month"] {
    let month = try parse(text)
    precondition(month.dates == date(2, 1)..<date(3, 1))
}
for invalid in ["", "  ", "2025-02-29", "today вчера", "сегодня 2025-01-03"] {
    precondition((try? parse(invalid)) == nil)
}
'''
        with tempfile.TemporaryDirectory() as work:
            Path(work, "main.swift").write_text(main, encoding="utf-8")
            subprocess.run(["swiftc", "-j", "1", "-swift-version", "5",
                            APP / "PhotoSearchQuery.swift", "main.swift", "-o", "check"],
                           cwd=work, check=True)
            subprocess.run([Path(work, "check")], cwd=work, check=True)

    @unittest.skipUnless(shutil.which("xcrun"), "requires Xcode")
    def test_ios_typecheck(self):
        sdk = subprocess.run(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"],
                             capture_output=True, text=True)
        if sdk.returncode:
            self.skipTest("iOS SDK unavailable")
        subprocess.run(["xcrun", "swiftc", "-j", "1", "-swift-version", "5",
                        "-sdk", sdk.stdout.strip(), "-target", "arm64-apple-ios18.0", "-whole-module-optimization",
                        "-typecheck", APP / "PhotoSearchQuery.swift", APP / "PhotoSearch.swift"],
                       check=True)


if __name__ == "__main__":
    unittest.main()
