# Save a reference from a shared link

In the desktop editor, paste an Instagram, TikTok or YouTube HTTPS post link into the editing chat and choose **Сохранить референс**. Alternatively open **Проект → Ссылки на референсы**. Add a note and optionally pair the post with a video already in your media library. Save the project. Use **Изменить** to attach an original later. Removing a reference keeps the original file.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/reference_import.py" 'https://www.instagram.com/reel/POST_ID/' \
  --local 'source/my take.mov' --note 'Compare opening pace' --out work/references.json
python3 -B "$S/reference_import.py" 'https://youtu.be/abcdefghijk' \
  --project work/references.json --out work/paired.json \
  --video-url 'https://files.example.org/owned.mp4' --allow-host files.example.org
python3 -B "$S/studio.py" work/references.json --asset 'source/my take.mov' --open
```

Replace the example IDs and file names. Omit both video options to save only a link. The CLI writes a fresh v2 project with up to 200 entries in `referenceLinks`. An existing project's clips and reference paths are rebased to the new JSON location. Use `--replace` to replace the note and video pairing for a saved link in a new copy. Linked originals stay off the timeline. Use `--asset` when opening a project to make a CLI-linked video available to tools such as [style matching](stylematch.md).

The social URL is parsed locally and tracking parameters are discarded. Full video links can include a derived [YouTube](https://developers.google.com/youtube/player_parameters) or [TikTok](https://developers.tiktok.com/doc/embed-player/) player URL. Short TikTok links are stored without resolving redirects. Instagram stores only the link and its shortcode plus your own information. No social page, embed HTML, video or soundtrack is fetched. Post availability and permissions are not checked. Opening a saved link visits the public site.

Only use originals you are authorized to analyze. The optional CLI `--video-url` accepts a separate approved video source via [stream import](stream_import.md). It requires an exact host grant and permits one video up to 2 GiB by default. The project keeps its relative file path, excluding the transfer URL. Share the corresponding original separately when moving a project.
