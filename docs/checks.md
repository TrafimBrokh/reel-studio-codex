# Automated checks

[Reel Studio checks](../.github/workflows/checks.yml) runs for pull requests into `main`, every push to `main`, and manual runs from the Actions tab. New commits supersede earlier runs for the same event and ref. Both jobs use standard GitHub-hosted runners, read-only repository access and a checkout without persisted Git credentials.

## Check the plugin and source files

From the repository root, use Python 3.12, Node.js 22 and a POSIX shell.

```sh
python3 -B tests/ci_support/check_source.py
```

The Linux job checks the marketplace entry, plugin metadata, skill header and local Markdown file links. It parses Python using 3.9 grammar, compiles it in memory and checks JSON, JavaScript and shell syntax. External URLs and anchor names are outside this check.

## Run the offline suite

The macOS job uses macOS 15, Xcode with the iPhone SDK, Swift, Python 3.12, Node.js 22, JDK 17, FFmpeg 8 and Pillow 12. On a Mac with those tools and the Python environment activated, use the following commands. Install the dependencies only if needed.

```sh
brew install ffmpeg@8
export PATH="$(brew --prefix ffmpeg@8)/bin:$PATH"
python3 -m pip install --only-binary=:all: "Pillow>=12,<13"
HF_HUB_OFFLINE=1 REEL_CHAT_MODEL="" REEL_DIRECTOR_MODEL="" python3 -B tests/ci_support/run_offline.py
```

Setup downloads dependencies. The suite uses local fixtures, temporary projects, loopback servers and simulated provider responses. It exercises the renderer and mobile logic without signing applications, publishing videos or requiring provider credentials.

The job fails on errors, failed tests, empty discovery or unexpected skips. A missing optional neural cleanup model or system Penguin test image may skip its specific test. The step summary lists any skipped cases and the verbose log includes reasons. To run a narrower check during development, use a discovery pattern such as `python3 -B -m unittest discover -s tests -p test_editor.py -v`.
