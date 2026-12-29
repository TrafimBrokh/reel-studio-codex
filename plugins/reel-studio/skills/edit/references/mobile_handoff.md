# Carry a phone edit in one file

In the mobile menu choose **Скачать проект с исходниками**. Save the resulting
`.reelpack` in a private folder accessible on both devices. It includes the
complete original files, even trimmed or muted sections. On another phone use
**Открыть файл .reelpack**, then save a new draft.

On Mac, choose a new destination folder and run

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/mobile_handoff.py" unpack "Shared edit.reelpack" --out "On Mac"
python3 -B "$S/studio.py" "On Mac/project.json" --open
```

To return a mobile-compatible project to the phone, use

```sh
python3 -B "$S/mobile_handoff.py" pack "On Mac/project.json" --out "Back.reelpack"
```

The desktop adapter checks the v2 timeline and media. The phone enforces its
own stricter mobile format and rejects unsupported desktop changes. Keep the
original draft. Repacking requires all media inside the project directory
without symlinks. Import assigns safe local filenames. Browser codecs and
download limits apply. Maximum bundle size is 2 GiB with a 4 MiB manifest.
Bundles are uncompressed and unencrypted. Open only trusted files.
