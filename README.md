# Reel Studio for Codex

A local video editor for Reels, Shorts and TikTok. Cut pauses, sync captions to the new timeline, overlay footage and export an MP4. Keep your source files and edit decisions on your own machine.

## Quick start

With Python 3, Pillow, FFmpeg and ffprobe on your Mac, install the plugin from a checkout.

```sh
git clone https://github.com/TrafimBrokh/reel-studio-codex.git
cd reel-studio-codex
codex plugin marketplace add "$PWD"
codex plugin add reel-studio@reel-studio-local
```

Open a new Codex thread in your video folder and try this prompt.

> $reel-studio:edit Trim long pauses in interview.mov, use my transcript.srt, keep the full picture and save a new export with a cover.

The [editing guide](plugins/reel-studio/skills/edit/references/edit.md) covers the command-line workflow. For offline transcription, run `sh plugins/reel-studio/skills/edit/scripts/setup-speech.sh` once. The installer uses a separate Python environment and downloads the multilingual Whisper base model. Skip it when working with an existing SRT.

## Development

Run `python3 -B -m unittest discover -s tests -v` from the repository root. Tests generate their own media. Keep private recordings, access keys and rendered projects outside the repository.

## Credits

Maintained by [TrafimBrokh](https://github.com/TrafimBrokh). This independent adaptation builds on the MIT-licensed scripts and skills in [Aiden Johnston’s Reel Studio](https://github.com/AidenJohnston/reel-studio/tree/c07939d43c32ed7559f3d85c7dd399b8f02b2ed7). It excludes the restricted course materials. The [MIT license](LICENSE) covers this project. External programs and model weights keep their respective licenses.
