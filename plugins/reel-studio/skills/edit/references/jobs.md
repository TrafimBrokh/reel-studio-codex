# Background rendering and batches

Use timeline v2 projects. Set `S="$SKILL_DIR/scripts"` in the project directory. A single submission starts a detached worker. It renders one project at a time in the listed order. An error on one project leaves the rest of the batch runnable.

```sh
python3 -B "$S/jobs.py" submit edit-a.json edit-b.json --out renders/batch-01 --size 1080x1920 --format mp4
python3 -B "$S/jobs.py" status renders/batch-01
```

Choose a fresh output directory. Omit `--size` to respect each canvas. Use `--format webm` for WebM. To reduce a separate audio bed under dialogue use `--duck`. A project can appear more than once. Start separate batches for different output settings.

The submission receipt contains a worker PID and a status path. Read `status.json` or run `status` to check for `done`, `error` or `interrupted`. Look in `001/`, `002/` and later folders for exports. Check `worker.log` for diagnostics. Review the rendered files before reporting success. Retry failed inputs in a fresh directory.

The worker starts a separate session, so closing the submitting terminal does not stop it. Keep the Mac awake, signed in and connected to its source drives. Files in `inputs/` snapshot the timeline and refer to original media by absolute path. Keep that media unchanged until rendering completes. The batch directory contains local paths and project content.

## Optional render Mac over SSH

Only use a trusted Mac the user has selected and authorized for this footage. It needs the same plugin version, Python with Pillow, FFmpeg and the Swift tools available in a noninteractive shell. Use an existing explicit `Host` alias in `~/.ssh/config`, with a known host key and working noninteractive authentication. The receiver runs the copy of `jobs.py` next to the specified `timeline.py`. No provider is provisioned or subscribed automatically.

Preview the exact file list, total bytes per file and the filtered project before transfer. Replace the sample alias and absolute path with the configured values.

```sh
python3 -B "$S/jobs.py" submit edit-a.json --out renders/remote-01 \
  --ssh studio --remote-script /opt/Reel-Studio-Codex/plugins/reel-studio/skills/edit/scripts/timeline.py \
  --dry-run
```

Preview runs locally without creating a job, connecting or verifying the remote installation. If transfer is authorized, replace `--dry-run` with `--allow-upload`. Any referenced media file is sent in full, including embedded metadata and unused sections. The remote timeline contains displayed text, edit parameters and renamed assets. Duplicate references share one upload per project. Unrelated project files are excluded.

The render Mac works in a temporary directory, returns the export and available edit report and subtitles, then cleans up on normal exit. The returned edit report uses anonymous clip numbers. The local project JSON keeps original clip IDs, title and media references. Keep both machines and the connection available until results arrive. A disconnected transfer has no automatic retry or resume. An abrupt shutdown may leave remote temporary files. This is a private render worker, with no hosted storage or hosted rendering account.
