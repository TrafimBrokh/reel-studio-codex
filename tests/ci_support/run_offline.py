"""Run every discovered test, with a short explicit allowlist for optional fixtures."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
OPTIONAL = {
    "test_voice_clean.VoiceClean.test_neural_keeps_time_and_limits_peaks":
        "Run voice_clean.py --setup to test the neural path",
    "test_matte.VisionMatte.test_object_alpha_and_sound":
        "needs the standard macOS Penguin account picture",
}


def main():
    os.chdir(ROOT)
    suite = unittest.defaultTestLoader.discover("tests")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    unexpected = [test.id() for test, reason in result.skipped if OPTIONAL.get(test.id()) != reason]
    if unexpected:
        print("Unexpected skipped tests:", ", ".join(unexpected), file=sys.stderr)
    if not result.testsRun:
        print("Test discovery returned an empty suite", file=sys.stderr)
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print("### Offline test results", file=summary)
            print(f"{result.testsRun} discovered · {len(result.failures)} failed · "
                  f"{len(result.errors)} errors · {len(result.skipped)} skipped", file=summary)
            for test, _ in result.skipped:
                label = "Unexpected" if test.id() in unexpected else "Optional"
                print(f"- {label} skip `{test.id()}`", file=summary)
    return 0 if result.testsRun and result.wasSuccessful() and not unexpected else 1


if __name__ == "__main__":
    sys.exit(main())
