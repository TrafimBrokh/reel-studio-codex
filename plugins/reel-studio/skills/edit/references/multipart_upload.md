# Resumable media uploads

Start the [local Video API](video_api.md) with the upload routes enabled in your installed version. Keep that process running and use the same shell with `REEL_API_TOKEN` set. Send a trusted file to the loopback server.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/multipart_upload.py" "Camera A/take 01.mov" --port 8766
```

The client fingerprints the source, prints an upload ID to stderr and sends each part in order. On success use the returned JSON `id` in the video request's `media` array. The upload ID only identifies an unfinished transfer.

After an interruption, set `UPLOAD_ID` to the printed value and choose one command.

```sh
python3 -B "$S/multipart_upload.py" "Camera A/take 01.mov" --resume "$UPLOAD_ID"
python3 -B "$S/multipart_upload.py" --abort "$UPLOAD_ID"
```

Resume verifies the same filename, length and SHA-256 digest before sending any remaining parts. Abort removes an unfinished file. Restarting the server expires upload IDs. Incomplete files left by a stopped server remain in its private `parts/` directory.

## Protocol

All routes require the Video API bearer token. Use JSON with a fixed length for POST requests except raw parts.

| Request | Action |
| --- | --- |
| POST `/v1/uploads` | Start with `{"filename":"take.mov","size":12345}`. Optionally add a hexadecimal `sha256`. |
| GET `/v1/uploads/{upload_id}` | Read `part_size`, accepted bytes in `received` and the one-based `next_part`. |
| POST `/v1/uploads/{upload_id}/parts/{number}` | Send raw `application/octet-stream` bytes with exact Content-Length. Optional `X-Part-SHA256` checks the part. Retrying accepted bytes is safe. |
| POST `/v1/uploads/{upload_id}/complete` | Send `{}` to verify the staged bytes and register the inspected media. |
| POST `/v1/uploads/{upload_id}/abort` | Send `{}` to discard the pending transfer. |

Each file can be up to 10 GiB. SRT files have a 1 MiB limit. Supported extensions are MP4, MOV, WebM, JPG, JPEG, PNG, WAV, MP3, M4A and SRT. The server allows 16 pending transfers and one writer per ID. Parts are 16 MiB except for a shorter final part. Reads use at most 1 MiB per block. Keep enough disk space for the staged file and at least 64 MiB free. Content validation and session limits still apply on completion. If validation rejects a finished transfer, correct the source and start a new upload.
