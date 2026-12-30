# Publication kit

Start with the approved cut and its spoken lines. Read the creator's brand guide if present. Confirm the audience, objective, product claims, launch conditions, tag pool and location policy. If a launch milestone is unresolved, leave dates out. Nothing here contacts a platform, reads credentials, publishes or schedules a post.

## From script to three drafts

Set `SKILL_DIR` to the absolute path of the edit skill. Run from a private work folder and use a fresh destination every time.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/screenplay.py" --brief "$SKILL_DIR/assets/screenplay-example.json" --out work/shoot
python3 -B "$S/publish_kit.py" --script work/shoot/script.json --out work/first-kit
```

Open `kit.md`. Check the first frame and read the first line aloud. Does a viewer know what the video shows? Check that the topic is visible, spoken and correctly captioned. Verify claims, rights, disclosures and the closing request against the export.

- Supply up to 31 repeated `--script` inputs in publication order. Use UTF-8 spoken-only `.txt` with one complete thought per line, or `screenplay.py` output. Only the selected shots supply speech. A screenplay keyword can lead the search terms when the speech contains it.
- Use `--project edit/project.json` alone for a draft from visible timeline caption clips. Pair with one `--script` to use that script and flag a text mismatch. The comparison ignores punctuation, case and line breaks. It cannot verify audio, baked-in captions, karaoke plates or the selected export range. For a trimmed export use the actual final spoken lines.
- Alternatively use `--plan work/week/plan.json` from `content_plan.py`. Each day's caption becomes one source, preserving quoted attribution. The plan's dates are ignored unless you separately supply the intended calendar options.
- Choose `--language ru` or `--language en` for review sheets and generated closing prompts. Default language comes from the source metadata or the opening line. Source text is never translated. Keep one language per kit.

## Write original copy

Ask Codex to compose the copy from what the final video actually shows, in the creator's voice. Put the main search phrase near the opening, give a concrete reason to watch and end with one relevant action. For TikTok make a brief conversational invitation. For Shorts write a searchable title and add detail in the description. Keep the approved location separate. Save editable UTF-8 JSON, for example `work/copy.json` for the sample script above.

```json
{
  "posts": [{
    "audience": "People filming their first outfit change on a phone",
    "goal": "Help viewers hide the edit between two takes",
    "market": "UK",
    "phase": "evergreen",
    "tag_count": 4,
    "approved_geotag": null,
    "keywords": ["hand transition", "outfit change", "phone filming"],
    "hashtags": ["HandTransition", "OutfitChange", "PhoneFilming", "CameraTricks", "SoloCreator"],
    "instagram": {
      "description": "Hand transition for an outfit change in one cut.\n\nKeep the phone still. Cover the whole lens with your palm, change shirts and start the second clip with the lens covered. Cut where both frames are dark.\n\nSave this for your next shoot."
    },
    "tiktok": {
      "description": "Does your hand transition jump? Look for a sliver of shirt beside your palm. Try cutting where both frames go dark.",
      "tag_count": 3,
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

Use one record per source in order, including `{}` where defaults suffice. Audience and goal are private review notes. Each record can override the following batch options.

| Batch option | Field in `posts[]` | How to use it |
|---|---|---|
| `--market UK` | `market` | Describe the audience market in up to 80 characters. Write the localized copy yourself. |
| `--phase launch` | `phase` | Choose `prelaunch`, `launch` or `evergreen` for the date checks below. |
| `--cta-keyword CUT` | `cta_keyword` | Use one word of 1–40 letters, digits or underscores with at least one letter. Generated drafts prompt for a comment. Custom descriptions must include the word to clear review. |
| `--tag-count 4` | `tag_count` | Select 3–5 tags (default 3). A platform can also override this count. |
| `--approved-geotag "Venue name"` | `approved_geotag` | Instagram only. Supply only explicitly approved venues. Set the field to `null` to suppress the batch location. |

Supply 1–10 distinct keywords and 3–30 distinct bare hashtags. Each platform can override either list. Keep tags in the array. Each supplied pool must cover the requested count. Include extra tags so the set can change as the starting position advances by source and platform. Advance `--rotation` between batches. No location is inferred and no reach is guaranteed.

Without custom copy, the tool selects lines from the source, favoring a detail less common in the batch. It may omit middle lines, shorten a title or add a closing prompt. Check the original meaning, tags and call to action. Replace weak drafts and rerun into a new folder. The CLI checks the final text including tags against the local upload tools' length and character limits.

## Check launch dates

For a confirmed milestone, use a local calendar date. This example proposes a teaser the day before launch. The `--cover` option takes a [selection folder](covers.md#record-a-choice) for **one source**. Replace `selected` with the selection for this video. Omit the option for batches or if no cover has been chosen.

```sh
python3 -B "$S/publish_kit.py" --script work/shoot/script.json --cover selected \
  --phase prelaunch --launch-date 2027-03-28 --market UK --cta-keyword CUT \
  --start 2027-03-27T18:30 --timezone Europe/London --out work/teaser-kit
```

- A calendar needs both `--start YYYY-MM-DDTHH:MM` and an IANA `--timezone`. All three platforms share a slot per source, every 1–365 local days (default 1). Check local and UTC times in `kit.json`. The tool rejects skipped and repeated wall times. No time is inferred from analytics.
- With `--launch-date`, `prelaunch` slots must fall before launch. All other slots, including those with no phase, must fall on or after launch. `--not-before` sets a separate lower bound for every slot, including teasers.
- Leave dates out while the launch is unresolved. A launch or prelaunch phase without a milestone and a milestone without a slot are flagged for review. Review flags allow local drafts. Conflicting dates stop the build.

## Review and handoff

- `kit.md` lists drafts, search terms, suggested times when provided, and review flags. `kit.json` records each platform's description, tags, combined caption, file, optional slot and geotag. An Instagram or TikTok title labels the draft internally.
- Each numbered `.txt` contains only the paste-ready caption with tags. Use the YouTube title from the sheet separately.
- Read `publications.md` alongside `kit.json` → `review.issues`. Resolve missing launch details, duplicate descriptions, repeated tag sets on the same platform, too few tags and missing CTA words in descriptions. A true `ready_for_review` still requires human approval.
- With `--cover`, check the copied `cover.png` against the actual cut. Keep the matching `decision.json` private.
- `calendar.ics` contains private, tentative 15-minute reminders in UTC. Titles can sync if you import it. Keep the folder private, review dates and get explicit permission separately before any external action.
