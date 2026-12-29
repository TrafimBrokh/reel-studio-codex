# Publish one Instagram Reel

This uses [Meta's Instagram API with Facebook Login](https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api?entity=request-23987686-dc3adfbc-7d2b-45b9-b764-a06d70f79b94). Use a professional Instagram account connected to a Facebook Page. The app needs the corresponding permissions including `instagram_basic`, `instagram_content_publish` and Page access, with Meta review where required. Supply a Page access token privately in `REEL_IG_PAGE_TOKEN` and a supported Graph version in `REEL_META_VERSION`, e.g. `v24.0`. Never commit or paste a token into chat.

Choose a *previously authorized* HTTPS video URL readable by Meta. This command does not host your export. Use `REEL_IG_VIDEO_URL` for signed links so they stay out of command history. Allow enough time for processing. Confirm the file is a supported video, such as a vertical H.264/AAC MP4.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/instagram.py" --account 123456789 --video-url https://cdn.example.org/clip.mp4 --caption "Snow day"
```

Replace the example ID with the Instagram professional **user ID**, not a Page ID. The default preview is offline. Check the target, actual video, caption and whether `--feed` should include the Reel in the feed too. Only on explicit approval for that publication, repeat the same command with `--confirm-publish 123456789` matching the account. This sends the URL and metadata to Meta and requests publication once processing finishes.

The command prints a container ID, checks readiness for up to five minutes and returns the media ID on publication. Query a container online with `python3 -B "$S/instagram.py" --status 456789`. A `FINISHED` container is ready for publication. Only `PUBLISHED` indicates publication. If the connection drops, verify the container and account before any retry to avoid a duplicate post.
