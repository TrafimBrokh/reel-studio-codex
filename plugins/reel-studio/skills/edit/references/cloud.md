# Detached rendering on a private Mac

Use a trusted always-on Mac, including a Mac already rented from a cloud provider. The worker needs the same Reel Studio version and dependencies as the local installation. Its noninteractive SSH session must find Python 3 with Pillow, FFmpeg and the Swift tools. Configure a named SSH Host, verified host key and working noninteractive authentication beforehand. This tool creates no infrastructure or subscriptions. Your provider may charge for compute and storage.

Run from the media project directory. Change the alias and absolute path below to match the selected remote machine.

```sh
S="$SKILL_DIR/scripts"
render_mac() {
    python3 -B "$S/cloud.py" --ssh studio --remote-script /opt/reel/plugins/reel-studio/skills/edit/scripts/timeline.py "$@"
}
render_mac submit cut/project.json --receipt render-01.json --dry-run
```

Preview works locally. Inspect the host, project text, file paths and byte counts. The transfer includes **entire** referenced media files with embedded metadata and unused sections. The remote timeline uses generic names. Only proceed with the user's authorization for this host and footage.

```sh
render_mac submit cut/project.json --receipt render-01.json --allow-upload
render_mac status render-01.json
render_mac retrieve render-01.json --out results/take-01
```

Optional submit flags include `--duck`, `--format webm` and `--size 1080x1920`. Keep preview and submission options identical. Choose a new receipt file per job. It contains the original timeline and local paths, so keep it private.

- Keep your computer online until submit reports `running` or `done`. Then you can disconnect or turn it off. The remote Mac must stay awake and allow detached processes after SSH logout. Jobs do not resume after worker restarts.
- If the connection drops during submission, check status using the receipt before retrying. An interrupted upload may have left no job or a partial workspace. Check the remote directory if there is no status file. The worker log is in `~/.reel-studio-cloud/<job-id>/worker.log` on the remote Mac.
- Retrieve only after `done`. Check the returned video, edit report and any captions. The local project uses the original media paths. Keep your sources in place. Retrieval can be repeated to a fresh folder.
- Remote source copies and results remain until cleanup. To permanently remove **one completed or failed remote job** after checking your local copy, substitute its exact ID from status. Active jobs are protected.

```sh
render_mac cleanup render-01.json --confirm EXACT_JOB_ID
```

For local batches and connected transfers with automatic cleanup see [render jobs](jobs.md).
