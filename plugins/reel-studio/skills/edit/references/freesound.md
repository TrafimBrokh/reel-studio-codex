# Freesound effects

Try an original offline click first. The demo needs no API key or network.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/tool_freesound.py" demo --out "assets/test click.wav"
afplay "assets/test click.wav"
```

For Freesound, set `FREESOUND_API_KEY` privately in the environment before launching the CLI or editor. [Request an API key](https://freesound.org/apiv2/apply) and review the [API terms](https://freesound.org/help/tos_api/). API use is free for non-commercial applications. Check commercial licensing separately from each sound's licence. Never paste the key in chat or store it in a project.

In **Звук → Эффекты Freesound**, search, inspect the source and confirm a non-musical effect before requesting its preview. Play the local WAV, then choose **Добавить WAV в медиа** to keep it. The imported asset and `.credit.json` live in the project's media storage. Add the clip from the library when ready.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/tool_freesound.py" search "door slam" --limit 8 --page 1
```

[Search](https://freesound.org/docs/api/resources_apiv2.html) sends your words to Freesound and returns metadata only. Avoid sensitive queries. Review the source link, uploader, duration and [CC0 licence](https://creativecommons.org/publicdomain/zero/1.0/). Use only a user-selected, confirmed non-musical effect. Set `SOUND_ID` to its numeric result ID before running the next commands.

```sh
python3 -B "$S/tool_freesound.py" download "$SOUND_ID" --confirm-sfx --out "assets/door slam.wav"
afplay "assets/door slam.wav"
python3 -B "$S/sound_cue.py" project.json "assets/door slam.wav" --at 2.5 -o "with effect.json"
```

The importer rechecks metadata and decodes one [HQ MP3 preview](https://freesound.org/docs/api/overview.html) with FFmpeg to stereo 48 kHz WAV. Keep the adjacent credit file. Choose fresh paths. Maximum transfer is 2 MiB per response. No original files, packs, music or bulk transfers. Filters restrict results to selected [sound effects categories](https://freesound.org/help/broad-sound-taxonomy/) and 0.05–10 seconds. Filtering may leave a page empty. Metadata can be wrong, so check the recording before using it.
