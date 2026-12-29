# Editable project templates

Use `S="$SKILL_DIR/scripts"`. List built-in designs and inspect slots before collecting clips. All three are editable 1080×1920 timelines, eight seconds long by default.

```sh
python3 -B "$S/templates.py" list
python3 -B "$S/templates.py" show interview
python3 -B "$S/templates.py" create interview --set speaker=interview.mov --set detail=demo.mp4 \
  --set "name=Alex Kim" --set "role=Designer" --fit -o edits/profile.json
python3 -B "$S/templates.py" create product --set hero=front.png --set demo=detail.mov \
  --set name=Orbit --set "benefit=One tap" --set "action=Try it" -o edits/product.json
python3 -B "$S/templates.py" create travel --set wide=lake.mp4 --set street=town.mp4 \
  --set vista=mountain.jpg --set "place=Lake district" --set season=AUTUMN \
  --set "closing=The last ferry" -o edits/travel.json
```

The interview keeps the speaker audible under a muted cutaway. Product uses muted visuals and reuses the hero for the closing card. Travel keeps ambient sound. A visual slot accepts a still or a video. Text slots retain their sample text when omitted. Review all labels and cropping before export. Media paths on the command line refer to your current directory.

`--fit` shortens the whole edit proportionally to fit the shortest available replacement while retaining source offsets and playback speeds. Very short clips can make titles unreadable. For longer edits, adjust timing in the [visual editor](studio.md).

## Save your own layout

```sh
python3 -B "$S/templates.py" save edits/profile.json --slot host=speaker --slot insert=cutaway \
  --slot guest=name --slot job=role -o designs/profile.json
python3 -B "$S/templates.py" list --library designs
python3 -B "$S/templates.py" show designs/profile.json
python3 -B "$S/templates.py" create designs/profile.json --set host=next.mov --set insert=next-detail.mp4 \
  --set "guest=Sam Lee" --set "job=Artist" -o edits/next.json
```

Use `--slot NAME=CLIP_ID` to name fields. Unnamed fields receive numbered slots. Repeated cuts from a single file share a slot. Saved designs retain media kinds, clip IDs, defaults, offsets and keyframes. Saving removes clip media paths and does not copy files. Check embedded text, captions and any custom metadata before sharing. Run [timeline checks](timeline.md) and review audio and subtitles for the new footage.
