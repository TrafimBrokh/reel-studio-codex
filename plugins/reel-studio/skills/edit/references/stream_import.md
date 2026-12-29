# Stream approved media links

Import only material you are authorized to use. Each invocation requires an exact source hostname. No account is needed for a direct, public HTTPS media file. Use a URL with a file extension, percent-encode spaces and keep signed URLs out of shared logs and shell history.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/stream_import.py" 'https://files.example.org/edit/take%201.mp4' \
  --allow-host files.example.org --out 'work/approved media' --max-mib 512
python3 -B "$S/stream_import.py" 'https://drive.google.com/drive/folders/FOLDER_ID' \
  --allow-host drive.google.com --out work/drive --max-files 20
python3 -B "$S/stream_import.py" 'https://www.dropbox.com/scl/fi/KEY/take.mov?rlkey=KEY' \
  --allow-host www.dropbox.com --out work/dropbox
```

- Drive folder and `/file/d/ID/view` links use `REEL_GOOGLE_DRIVE_TOKEN` with read access. The [Drive API](https://developers.google.com/workspace/drive/api/guides/manage-downloads) checks download permissions. Folders include direct media children only, ordered by natural filename, up to 20 listing pages. Subfolders, shortcuts, native documents and unrelated extensions are skipped. A blocked or oversized selected file fails the batch.
- Dropbox single-file shares use `REEL_DROPBOX_TOKEN` with `sharing.read` and [get_shared_link_file](https://www.dropbox.com/developers/documentation/http/documentation#sharing-get_shared_link_file). Password-protected links and folders are unsupported.
- Only public IPs, verified TLS on port 443 and exact hosts are accepted. There are no redirects, proxies, wildcard names or social video downloads. OAuth tokens go only to fixed service APIs. A host grant covers all paths on that host. Enable only trusted origins.
- MP4, MOV, WebM, JPG/JPEG, PNG, WAV, MP3 and M4A are supported. Each file streams to temporary storage in chunks of at most 1 MiB. The defaults and ceilings are 200 files and 10 GiB per file. Set smaller limits to fit available disk space. After probing the batch, the command prints fresh local paths in JSON. Keep the originals until you verify playback.
