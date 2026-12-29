# Search stock video

Videos provided by [Pexels](https://www.pexels.com/). Configure `PEXELS_API_KEY` in the local process environment using your own [API account](https://www.pexels.com/api/). Keep the key out of prompts, files and Git. Search sends the query, orientation and result count to Pexels. Avoid private information in the query.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/stock.py" search "fog above a lake" --orientation portrait --limit 6
```

Search returns metadata only. Show the creator and the Pexels page when presenting options. Review visual fit and [usage terms](https://www.pexels.com/license/) before importing. When a download is requested, replace the example ID with the chosen result. Keep the credit beside the local clip.

```sh
python3 -B "$S/stock.py" download 2499611 --out "assets/lake" --max-side 1920
python3 -B "$S/studio.py" project.json --asset "assets/lake/clip.mp4" --open
```

The importer selects the largest available MP4 at or below the longest-edge limit. Choose a new directory. It accepts a single file up to 256 MiB from supported Pexels or Vimeo delivery hosts. It excludes playlists, removes any non-video streams, and stores the clip ID, source page, credit and import time in `credit.json`. Inspect the clip before placing it in the edit. The service requires network access and has [API rate limits](https://www.pexels.com/api/documentation/).
