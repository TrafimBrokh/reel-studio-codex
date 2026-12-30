# Learn from this channel’s own openings

Use an authorised CSV export or an analysis sheet that the creator has checked. One file represents one channel, one platform and one comparable viewing interval. Include typical and weaker videos. Use local post identifiers and keep the opening exactly as spoken. The optional `retention3` is measured three-second retention in percent. Leave unavailable values empty. Use `archetype` for a known pattern if available.

```csv
post,hook,topic,views,retention3,archetype
example-a,See the paddle before the boat?,lake,300,65,reveal
example-b,This is our last crossing.,lake,150,71,journey
example-c,We leave before sunrise.,lake,120,,journey
```

These rows are illustrative. Never include them in a real performance history.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/creator_results.py" import posts.csv --channel North --platform instagram --window "April, first 7 days"
python3 -B "$S/creator_results.py" compare --channel North --platform instagram --topic lake --proposed "What moved the boat?"
```

Both commands accept `--library PATH` for a custom [notebook](creator_library.md). Import creates an immutable snapshot. The latest distinct snapshot for the requested platform is used unless you pass `--snapshot ID`. Combine comparable rows in one sheet before importing. A repeat import of the exact same sheet and window is idempotent.

Read `matches` for similar topics and word overlap. Read `leaders` separately for posts above the cohort median. Use `--metric retention3` to change the measure. No winners are labelled when fewer than three posts have that measurement or the median is zero. A larger audience or better retention does not prove which line caused it. Cite the source post, measurement and sample count when choosing an opening. Compare the proposed first frame too. Do not copy competitors’ wording or treat suggestions in a catalogue as performance data.
