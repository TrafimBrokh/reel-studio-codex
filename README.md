# Reel Studio for Codex

[Русская версия](README.ru.md) · [Timeline format](plugins/reel-studio/skills/edit/references/timeline.md) · [Editor controls](plugins/reel-studio/skills/edit/references/studio.md) · [MIT](LICENSE)

Turn a folder of clips into an editable short video on macOS. Ask Codex to make the first cut, adjust the layers in a browser and export the same project from the command line. The editor and renderer run locally. You can also use them without Codex.

![Three frames from Wild North showing a lake at dawn, a balloon crossing the mountains and a lighthouse at night](docs/wild-north.jpg)

*Wild North* is a ten-second, four-track sample. The [generator](demo/make_demo.py) draws the scenes and creates the sound of waves on your Mac. Titles, motion and timing remain editable.

## Try it on a Mac

For the desktop editor and renderer, use macOS 14 or newer, Xcode Command Line Tools with Swift, Python 3.9+ and FFmpeg with ffprobe, libx264 and AAC. WebM and transparent browser previews also use libvpx-vp9 and libopus. Development and testing took place on Apple silicon.

If needed, install the command line tools with `xcode-select --install` and FFmpeg with `brew install ffmpeg`. Once those are available, run the following in Terminal.

```sh
git clone https://github.com/TrafimBrokh/reel-studio-codex.git
cd reel-studio-codex
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install 'Pillow>=9.1'
./Reel-Studio.command
```

The launcher builds the sample once in `work/wild-north/`. You can then double-click `Reel-Studio.command` in Finder. Use `./Reel-Studio.command --new` for an empty project or pass the path to an existing `project.json`. Keep the terminal running while you edit.

Run `./Reel-Studio.command --showcase` for a [second project](demo/make_showcase.py) with two moving transitions, markers, mixer groups and a timed sound effect at 25 fps. The film burn includes a bright flash.

The interface is in Russian. Drop files into **Медиа** (Media), drag them onto tracks and press Space to preview. **Сохранить** (Cmd+S) saves your changes. **Экспорт** renders the current timeline to a fresh folder under `exports/` beside the project. Check the exported MP4 for final color, text, transparency and audio levels.

## Install the Codex plugin

Use a Codex CLI with plugin support. From the repository root, register the local marketplace and install the skill.

```sh
codex plugin marketplace add "$PWD"
codex plugin add reel-studio@reel-studio-local
```

Open a new Codex thread in your footage folder. Make sure the Python interpreter used there has Pillow installed. If you followed the setup above, you can tell Codex to use the checkout’s `.venv/bin/python3`.

> $reel-studio:edit Cut long pauses from interview.mov and retime my transcript.srt. Find close-ups of the phone in demo.mp4, mute those inserts and open the 9:16 timeline for review.

For offline transcription, run `sh plugins/reel-studio/skills/edit/scripts/setup-speech.sh` once. It uses a separate Python 3.10+ environment and downloads the multilingual Whisper base model. Set `PYTHON` to select an interpreter, preferably Python 3.12. Skip this step when using existing subtitles.

## Version 3 workflows

Use the browser for timeline edits. For automated work, describe the result in Codex or follow the linked command-line guides. Version 3 still reads and writes version 2 project JSON.

> $reel-studio:edit Use reference.mp4 to set the pacing of my clips in shots/. Try two different opening shots. Keep both projects and open the first one for review.

| Goal | Tools |
| --- | --- |
| Make a first cut | Match [reference pacing, color, text placement and dynamics](plugins/reel-studio/skills/edit/references/stylematch.md), [cut on beats](plugins/reel-studio/skills/edit/references/beats.md), [rank retakes](plugins/reel-studio/skills/edit/references/takes.md), [align camera transcripts](plugins/reel-studio/skills/edit/references/multicam.md) and [compare alternate edits](plugins/reel-studio/skills/edit/references/variations.md). Check repeats, lip sync and camera drift. |
| Find and follow subjects | Use [local CLIP search](plugins/reel-studio/skills/edit/references/semantic.md) on sampled frames, [portrait reframing](plugins/reel-studio/skills/edit/references/reframe.md) and [object tracking](plugins/reel-studio/skills/edit/references/track.md). After CLIP setup, try `lighthouse at night` in **Сцены** and press Enter. |
| Reuse a look | Fill [interview, product and travel templates](plugins/reel-studio/skills/edit/references/templates.md), save custom layouts and apply [colors and a logo](plugins/reel-studio/skills/edit/references/brandkit.md). |
| Shape motion | Use [continuous speed ramps](plugins/reel-studio/skills/edit/references/ramp.md) and [zoom in, zoom out, swipe, light leak and film burn](plugins/reel-studio/skills/edit/references/transitions.md). |
| Composite and grade | Animate [custom masks](plugins/reel-studio/skills/edit/references/paths.md), [feather or invert edges](plugins/reel-studio/skills/edit/references/alpha.md), [grade with curves and LUTs](plugins/reel-studio/skills/edit/references/grade.md) and [apply adjustments to lower tracks](plugins/reel-studio/skills/edit/references/adjust.md). Regenerate rendered layers when the underlying media or timing changes. |
| Add captions and graphics | [Highlight words](plugins/reel-studio/skills/edit/references/karaoke.md), [group cues by voice](plugins/reel-studio/skills/edit/references/speakers.md), [save caption styles](plugins/reel-studio/skills/edit/references/caption_presets.md) and [animate lists and callouts in React and Remotion](plugins/reel-studio/skills/edit/references/motion.md). Specify speaker count and review ambiguous segments. |
| Mix sound | [Reduce dialogue noise](plugins/reel-studio/skills/edit/references/voice_clean.md), [narrate a script](plugins/reel-studio/skills/edit/references/voiceover.md), [choose from eight built-in effects](plugins/reel-studio/skills/edit/references/sfx.md) and [align cues to markers](plugins/reel-studio/skills/edit/references/sound_cue.md). |
| Revise the timeline | Open **Микшер** to group, mute, solo and adjust tracks. Press **M** for markers, open **Звуки** for effects and use [version history](plugins/reel-studio/skills/edit/references/versions.md) to review earlier cuts. Snapshots reference original media. |

### Optional setup

Install only the components you need. The first run downloads dependencies. CLIP needs the speech environment or the packages in its guide. Remotion requires Node.js and npm.

```sh
S="$PWD/plugins/reel-studio/skills/edit/scripts"
python3 -B "$S/semantic.py" setup
python3 -B "$S/voice_clean.py" --setup
python3 -B "$S/motion.py" setup
```

With access to the relevant Codex tools, generate [artwork through ImageGen](plugins/reel-studio/skills/edit/references/artwork.md) or [an original soundtrack](plugins/reel-studio/skills/edit/references/score.md), speech and effects through Sound. The scripts prepare a brief and place the returned assets in the edit. [Pexels video search](plugins/reel-studio/skills/edit/references/stock.md) requires an API key and imports silent footage.

### Other devices and services

- The [mobile web app](plugins/reel-studio/skills/edit/references/mobile.md) trims and rearranges clips, adds titles and saves drafts on the device. Host `mobile/` over HTTPS to install it on a phone. Transfer the JSON and matching media to a Mac to render.
- A [detached job](plugins/reel-studio/skills/edit/references/cloud.md) can continue on your always-on Mac or rented Mac after the client disconnects. Wait for worker confirmation before closing the laptop.
- The [render API](plugins/reel-studio/skills/edit/references/render_api.md) runs on loopback with a bearer token. Use the [OpenAPI contract](plugins/reel-studio/skills/edit/references/render.openapi.json) and opt into [signed webhooks](plugins/reel-studio/skills/edit/references/hooks.md). Operators configure their own gateway for remote clients.
- Transfer approved files with [Google Drive](plugins/reel-studio/skills/edit/references/gdrive.md) or [Dropbox](plugins/reel-studio/skills/edit/references/dropbox_media.md). Deliver exports to [YouTube](plugins/reel-studio/skills/edit/references/youtube_publish.md), [Instagram](plugins/reel-studio/skills/edit/references/instagram.md) or the [TikTok draft inbox](plugins/reel-studio/skills/edit/references/tiktok.md). [TikTok Direct Post](plugins/reel-studio/skills/edit/references/tiktok_publish.md) includes creator review.
- Read [YouTube](plugins/reel-studio/skills/edit/references/youtube_stats.md), [Instagram](plugins/reel-studio/skills/edit/references/ig_insights.md) and [TikTok](plugins/reel-studio/skills/edit/references/tiktok_stats.md) statistics. Review comments on [YouTube](plugins/reel-studio/skills/edit/references/youtube_comments.md), [Instagram](plugins/reel-studio/skills/edit/references/ig_comments.md) and [TikTok Business](plugins/reel-studio/skills/edit/references/tiktok_comments.md).

Connected workflows require your own credentials and platform permissions. Some actions need a professional account or approved app. Review the offline preview before explicitly requesting any transfer, publication or reply.

## Basic editing

| Task | How it works |
| --- | --- |
| [Find a shot](plugins/reel-studio/skills/edit/references/scenes.md) | Search sampled frames by visual labels, Russian or English screen text, speech or visual similarity. |
| [Edit speech](plugins/reel-studio/skills/edit/references/edit.md) | Cut pauses, revise the cut list, retime subtitles and extract a cover. |
| [Build a timeline](plugins/reel-studio/skills/edit/references/timeline.md) | Stack video, images, text and audio on up to 32 tracks. Animate position, scale, rotation and opacity. Use masks, fades, speed changes and dialogue ducking. |
| [Remove a background](plugins/reel-studio/skills/edit/references/matte.md) | Extract people or foreground subjects with Apple Vision and save a transparent ProRes 4444 layer or a solid-background MP4. |
| [Export a batch](plugins/reel-studio/skills/edit/references/jobs.md) | Render locally in the background or explicitly use your own second Mac over SSH. For this connected mode keep both machines online. For disconnected operation see the detached job above. |

Additional guides cover [animated titles](plugins/reel-studio/skills/edit/references/animation.md), [planning and sourcing footage](plugins/reel-studio/skills/edit/references/production.md) and [comparing post performance](plugins/reel-studio/skills/edit/references/research.md).

## Render without the browser

After building the demo, run these commands from the checkout with the Python environment active. Pick a fresh output directory for each export.

```sh
S="$PWD/plugins/reel-studio/skills/edit/scripts"
D="work/wild-north"
python3 -B "$S/timeline.py" check "$D/project.json"
python3 -B "$S/timeline.py" render "$D/project.json" --out "$D/take-01"
python3 -B "$S/reel.py" review "$D/take-01/export.mp4" --plan "$D/take-01/project.json" -o "$D/take-01/check"
```

Use `--format webm` for VP9, `--duck` to lower a separate audio bed under video sound or `--size 2160x3840` for a larger canvas. Output is SDR at 24, 25, 30, 50 or 60 fps. The default is 30. Deselect clips to change the project rate. A project JSON references media files. Keep those files and imported assets with your project.

## Privacy and development

The editor listens on loopback. Keep the session URL private. Scene indexes can contain thumbnails, transcripts and absolute paths. Keep personal footage, indexes, working projects and credentials out of Git. The local tools need no video service subscription. Codex, model downloads, optional online research and a user-configured SSH worker have their own network requirements. No hosted render service is included.

Run `python3 -B -m unittest discover -s tests -v` from the repository root. Tests create temporary media. Please use a separate branch and pull request for each feature. Include a small reproducible test and describe any new dependencies.

## Credits and license

Maintained by [TrafimBrokh](https://github.com/TrafimBrokh). This independent adaptation builds on the MIT-licensed scripts and skills in [Aiden Johnston’s Reel Studio](https://github.com/AidenJohnston/reel-studio/tree/c07939d43c32ed7559f3d85c7dd399b8f02b2ed7). It excludes the restricted course materials. The [MIT license](LICENSE) covers this project. External programs and model weights keep their respective licenses.
