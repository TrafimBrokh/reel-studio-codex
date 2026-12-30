# Run a recurring series

Each channel owns a profile, a private notebook, a separate footage catalogue, approved editing rules and a folder per episode. The [library skill](../../library/SKILL.md) routes these through [production.py](../scripts/production.py). The episode context is a snapshot. All commands here run locally. Agents run when Codex delegates work during a session.

## Set up once

Run these examples from the repository root. In an installed plugin, use the absolute path to the edit skill's scripts directory. Choose a new directory outside the public source tree. No API key is required.

```sh
S="$PWD/plugins/reel-studio/skills/edit/scripts"
H="$HOME/North"
M="$H/marketing"
python3 -B "$S/production.py" init --home "$H" --channel North --agents
```

Complete `brand.md` with your audience, promise, voice, sources and visual style. Pass `--brand brief.md` at initialization to copy an existing profile. The optional [project roles](channel_workspace.md) come with a local `AGENTS.md`. Open the channel directory as a trusted Codex project to use them. A single agent can run the same stages.

| Role | Inputs and handoff |
| --- | --- |
| `reel_producer` | Read the profile and episode context, choose a line with proof, preserve the approved cut and report the resulting files. |
| `reel_researcher` | Use permitted research sources. Record the baseline, observation, hypothesis and original test in `research/brief.md`. |
| `reel_librarian` | Check material, rights, timecodes and tags. Archive selected findings, verify IDs and locate reusable footage. |
| `reel_reviewer` | Inspect the actual export. Cite timecodes, identify the priority fix and keep uncertain checks open. |

## File the inputs

For creator-owned **silent** videos, place a selection in `marketing/drop` and run the first command. For the creator's own speech or ambience without music, substitute `--confirm-original-audio`. A mixed folder should be split by provenance. Add `--vision` for local Apple Vision sampling on a supported Mac. Rerunning skips indexed originals. [Footage search](media_library.md) uses labels, tags and scene descriptions. Inspect the sheet and add an annotation when a label is too general.

```sh
python3 -B "$S/production.py" ingest --home "$H" --confirm-silent
python3 -B "$S/media_library.py" --library "$M/assets" find --kind video mountains
```

Use [competitive research](../../competitors/SKILL.md) to compare a strong post to an ordinary one. Save a concise finding with the original public source and date. Never import another account's results as your own.

To file measurements from an authorised CSV or JSON dataset, give the researcher one platform and observation window per file. Use the actual snapshot date. The example uses an illustrative date. Add `--episode sunrise` only after starting that episode.

```sh
python3 -B "$S/production.py" collect --home "$H" --dataset comparisons.csv --topic mountains --observed 2026-02-01 --metric views
```

This creates one research card per selected pair. Each card keeps the account, counts, median, dataset digest, row numbers and available canonical post URLs. It omits captions and raw files. Samples under three scored posts carry a warning. Repeating the same inputs reuses the IDs. The researcher should check the evidence and file a separate creative hypothesis. Use `--winners 2` to keep up to two above-median comparisons per account, across up to 30 accounts.

If you have [your own comparable posts](creator_results.md), import the checked CSV before creating the episode. Columns are `post,hook,topic,views` with optional `retention3,archetype`. Specify a real exposure window. Omit this step without data.

```sh
python3 -B "$S/creator_results.py" import posts.csv --channel North --library "$M/library" --platform instagram --window "April, first 7 days"
```

For optional local music suggestions, build the [cleared catalogue](music-library.md) under `"$M/assets/music/index"`. Suggestions are metadata matches. Inspect permission, duration and fit before choosing any recording.

## Create and edit

```sh
python3 -B "$S/production.py" start --home "$H" --episode sunrise --topic "A crossing in the mountains" --query mountains --platform instagram --language en
E="$M/reels/sunrise"
```

Read `$E/context.md` and `$E/context.json`. Use `--language ru` for Russian opening ideas, `--proposed TEXT` to compare a particular opening or `--metric retention3` for measured three-second retention. The five prompts come from [original examples](hook-examples.md) with no performance claims. The profile, approved checks, past work and same-platform results have separate sections. Text matching uses terms shared with the topic. Use a short `--query` for footage. Empty results mean no recorded match. Leave the episode context intact and use [notebook search](creator_library.md) again after agents submit new work.

For a spoken recording, substitute the ID of an inspected video and the paths of your original and word timings. Omit `--use-clip` for a clean story without added footage. Leave captions until a later pass if the creator wants an unstyled draft. The selection identifies a candidate. If the librarian annotated one or more intervals, the planner restricts that clip to those intervals and records their IDs in `draft/assembly/review.json` under `reviewedMoments`. Local annotations are descriptive evidence. Check each resulting shot. Unannotated candidates still use scene analysis. Check the assembly report for actual insertions.

```sh
python3 -B "$S/production.py" draft --home "$H" --episode sunrise --media take.mov --use-clip "$CLIP_ID" --talking-head --words take.words.json --short-captions
```

Follow [Producer](producer.md) for cut approval, graphics, `finish` and delivery in `$E/delivery`. Check the [edit ledger](build-book.md) and [verdict](review_loop.md). A local export does not imply publication approval.

## Keep selected outcomes

The producer or each delegated writer can file finished items. Archive only the approved scope. One missing or malformed input cancels the batch. Identical retries reuse the same IDs. The notebook keeps changed records separately.

| Selection | Source relative to the episode | Stored material |
| --- | --- | --- |
| `research`, `reference` | `research/brief.md`, `research/references.md` | Original summaries and source notes |
| `script` | `script/script.json` | Spoken lines and a separate first spoken line |
| `shot`, `animation` | `shots.md`, `motion.md` | Selected time ranges and production notes |
| `review`, `lesson` | `delivery/verdict.md`, `lesson.md` | Review status and human-checked observations |
| `idea`, `copy` | `idea.md`, `publish/kit.md` | Original idea and selected draft copy |

Except for the script extraction the full text of each selected file is saved, up to 256 KiB. Read it first. To keep only a short observation, use [a single named card](creator_library.md). The following assumes all three files exist.

```sh
python3 -B "$S/production.py" archive --home "$H" --episode sunrise --include research script lesson --tag mountains
python3 -B "$S/creator_library.py" search mountains --channel North --library "$M/library"
python3 -B "$S/production.py" start --home "$H" --episode second-trip --topic mountains
```

Look for `sunrise` and the matching IDs in the next context. A notebook entry is separate from its source and earlier context snapshots. Deleting a source does not clear the notebook. Use the channel's `forget` action for a specific card. Keep working folders and backups private.
