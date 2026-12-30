# Publication kit

Start with the approved cut and its spoken lines. Read the creator's brand guide if present. Confirm the audience, objective, product claims, launch conditions, tag pool and location policy. If a launch milestone is unresolved, leave dates out. Nothing here contacts a platform, reads credentials, publishes or schedules a post.

## From script to three drafts

From the edit skill directory, use a fresh destination every time.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/screenplay.py" --brief "$SKILL_DIR/assets/screenplay-example.json" --out work/shoot
python3 -B "$S/publish_kit.py" --script work/shoot/script.json --out work/first-kit
```

Open `kit.md`. Check the first frame and read the first line aloud. Does a viewer know what the video shows? Check that the topic is visible, spoken and correctly captioned. Verify claims, rights, disclosures and the closing request against the export.

- Supply up to 31 repeated `--script` inputs in publication order. Use UTF-8 spoken-only `.txt` with one complete thought per line, or `screenplay.py` output. Only the selected shots supply speech. A screenplay keyword can lead the search terms when the speech contains it.
- Use `--project edit/project.json` alone for a draft from visible timeline caption clips. Pair with one `--script` to use that script and flag a text mismatch. The comparison ignores punctuation, case and line breaks. It cannot verify audio, baked-in captions, karaoke plates or the selected export range. For a trimmed export use the actual final spoken lines.
- Alternatively use `--plan work/week/plan.json` from `content_plan.py`. Each day's caption becomes one source, preserving quoted attribution. The plan's dates are ignored unless you separately supply the intended calendar options.
- Choose `--language ru` or `--language en` for the review sheet. Default language comes from the source metadata or the opening line. Text is never translated. Keep one language per kit.

## Write original copy

Ask Codex to compose the copy from what the final video actually shows, in the creator's voice. Put the main search phrase near the opening, give a concrete reason to watch and end with one relevant action. For TikTok make a brief conversational invitation. For Shorts write a searchable title and add detail in the description. Keep the approved location separate. Save editable UTF-8 JSON, for example `work/copy.json` for the sample script above.

```json
{
  "posts": [{
    "audience": "People filming their first outfit change on a phone",
    "goal": "Help viewers hide the edit between two takes",
    "keywords": ["hand transition", "outfit change", "phone filming"],
    "hashtags": ["HandTransition", "OutfitChange", "PhoneFilming", "CameraTricks", "SoloCreator"],
    "instagram": {
      "description": "Hand transition for an outfit change in one cut.\n\nKeep the phone still. Cover the whole lens with your palm, change shirts and start the second clip with the lens covered. Cut where both frames are dark.\n\nSave this for your next shoot."
    },
    "tiktok": {
      "description": "Does your hand transition jump? Look for a sliver of shirt beside your palm. Try cutting where both frames go dark.",
      "keywords": ["hand transition", "shirt swap"]
    },
    "youtube": {
      "title": "Hand transition for a phone outfit change",
      "description": "Keep the phone on a tripod. Match two fully dark frames under your palm to hide the cut. Try the same move with a jacket."
    }
  }]
}
```

```sh
python3 -B "$S/publish_kit.py" --script work/shoot/script.json --copy work/copy.json \
  --start 2027-03-27T18:30 --timezone Europe/London --interval-days 2 \
  --not-before 2027-03-26 --rotation 1 --out work/review-kit
```

Use exactly one record per source, including `{}` where defaults suffice. Audience and goal are private review notes. Supply 1–10 distinct keywords and 3–30 distinct bare hashtags. Each platform can override either list. Put tags only in the array. The kit chooses three, advancing the start position by source and platform. Use at least four to change the set. Advance `--rotation` between batches. These are editorial defaults, with no promise about reach. For a venue approved for **every** Instagram draft, add `--approved-geotag "Venue name"`. Leave it out otherwise. No location is inferred.

Without custom copy, the tool extracts lines and ranks words from the source. It may omit middle lines of long scripts, shorten a title or find too few useful tags. Treat these as starting points. Check each description for lost context, repeated phrases and sensitive details. Replace weak terms and rerun into a new folder. The CLI checks the final text including tags against the existing local upload tools' length and character limits.

## Review and handoff

- `kit.md` lists drafts, search terms, suggested times when provided, and review flags. `kit.json` records each platform's description, tags, combined caption, file, optional slot and geotag. An Instagram or TikTok title labels the draft internally.
- Each numbered `.txt` contains only the paste-ready caption with tags. Use the YouTube title from the sheet separately.
- A calendar requires both `--start YYYY-MM-DDTHH:MM` and an IANA `--timezone`. The time is shared by the three platforms for that source, every 1–365 local days (default 1). The tool rejects skipped and repeated wall times and dates before `--not-before`. No posting time is inferred from analytics.
- `calendar.ics` contains private, tentative 15-minute reminders in UTC. Titles can sync if you import it. Keep the folder private, review dates and get explicit permission separately before any external action.
