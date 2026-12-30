# A short video in Reel Studio 10

Start at the stage you need. From a new Codex chat, call `$reel-studio:producer` for a complete film. Use an individual skill for one deliverable. The examples below use a pour-over tutorial, but the workflow also accepts existing dialogue or an edited timeline.

## Editing quality

You can use these options separately. Begin with a word-timed recording, keep the edits in a new folder and listen to the original alongside the result.

1. [Compare retakes](../plugins/reel-studio/skills/edit/references/take-voice.md) with `--delivery expressive` on a Producer draft. Pitch, loudness, pauses and speed are clues to delivery. Listen back before deciding what the speaker meant.
2. [Adapt the first five seconds](../plugins/reel-studio/skills/edit/references/adaptive-opening.md) with `--talking-head --adaptive-opening`. Check the pace decision and the layered preview. A busy shot may work best without another insert.
3. [Index approved local music](../plugins/reel-studio/skills/edit/references/music-library.md) with `music_library.py index approved.json --analyze -o private/index-01`. Check permissions before marking each entry `licensed: true`. Estimates cover up to the first 90 seconds. Your own labels take precedence.
4. [Animate a line](../plugins/reel-studio/skills/edit/references/line-motion.md) with `line_motion.py`. Use the words from the selected cut. Check when each number, step or phrase appears against the voice.
5. [Choose review criteria](../plugins/reel-studio/skills/edit/references/gemini_review.md) on Producer finish with `--review-format tutorial` or another supported format. Each local checklist is available without an API key. A model review requires an explicit upload and may incur charges.
6. [Verify a recut](../plugins/reel-studio/skills/edit/references/verified-recut.md) on a copy with `verify_recut.py` after approving its plan. Read `verification.md` for measured fixes and unresolved issues. Judge subjective concerns, such as readability, by watching the new export.

## Choose a skill

| Skill | Example request | What to inspect |
| --- | --- | --- |
| [producer](../plugins/reel-studio/skills/producer/SKILL.md) | Show me the story first. Keep my explanation of the second pour. | Clean cut, version ID, layered timeline and final review |
| [library](../plugins/reel-studio/skills/library/SKILL.md) | Reuse the findings and measured results from my previous episode. | [Episode context](../plugins/reel-studio/skills/edit/references/production_library.md), matched sources and separate examples |
| [fetch-media](../plugins/reel-studio/skills/fetch-media/SKILL.md) | Catalogue my original silent clips and label the kettle close-up. | Footage IDs, sheets and permitted ranges |
| [fetch-image](../plugins/reel-studio/skills/fetch-image/SKILL.md) | Prepare the supplied logo and two approved product shots. | Image dimensions, credits and local candidates |
| [competitors](../plugins/reel-studio/skills/competitors/SKILL.md) | Compare stronger posts with ordinary posts from the same accounts using this CSV. | Matched pairs, evidence, uncertainty and an original filming experiment |
| [screenplay](../plugins/reel-studio/skills/screenplay/SKILL.md) | Write five opening lines. Show the difference in the cup before explaining the grind. | Five possible starts, one timed shooting plan, setup and spoken lines |
| [sourcing](../plugins/reel-studio/skills/sourcing/SKILL.md) | Find the close-up where the scale reads 15 g in my footage. | Actual source times, rights, crop and proof of what is visible |
| [edit](../plugins/reel-studio/skills/edit/SKILL.md) | Keep the explanation, shorten the pause, move the caption above the scale. | Editable clips, audio and captions on the timeline |
| [motion-graphics](../plugins/reel-studio/skills/motion-graphics/SKILL.md) | Reveal the quantities as I say them. | Reusable scene JSON, HTML preview and optional rendered insert |
| [opening](../plugins/reel-studio/skills/opening/SKILL.md) | Show when the viewer first sees the result. | Quarter-second samples, possible cuts and first sound |
| [film-review](../plugins/reel-studio/skills/film-review/SKILL.md) | Check the cut with sound. Flag anything that contradicts my explanation. | Timecoded notes and missing evidence for human review |
| [editor-memory](../plugins/reel-studio/skills/editor-memory/SKILL.md) | Remember to keep the scale visible in future coffee tutorials. | A proposed channel rule, its scope and an optional preset to approve |
| [covers](../plugins/reel-studio/skills/covers/SKILL.md) | Show three cover options using a clean frame from the pour. | Full portrait, profile and square crops for each design |
| [publish-kit](../plugins/reel-studio/skills/publish-kit/SKILL.md) | Write platform drafts in my voice. Leave scheduling to me. | Editable copy, search terms, tags and optional calendar reminders |

## Rehearse locally

Use Python with Pillow installed. From the repository root, choose a new work folder. The sample input is a finished writing example. In the actual workflow Codex writes the five opening options and shot directions from your material. The CLI validates the brief and calculates rehearsal timing. It makes no language model call.

```sh
E="$PWD/plugins/reel-studio/skills/edit"
S="$E/scripts"
D="$(mktemp -d)"
python3 -B "$S/screenplay.py" --brief "$E/assets/screenplay-example.json" --pick 2 --out "$D/plan"
python3 -B "$S/hyperframes.py" scene --spec "$E/assets/hyperframes/examples/chart.json" --html-only --out "$D/chart"
python3 -B "$S/publish_kit.py" --script "$D/plan/script.json" --out "$D/posts"
open "$D/plan/script.md" "$D/chart/index.html" "$D/posts/kit.md"
```

The chart is an independent example. Replace the illustrative quantities and timing before adding a scene to a film. Check recording length by reading the chosen script aloud. `spoken.txt` contains just the chosen speech. Keep `script.md` and the production notes private.

## Take a real recording to delivery

1. Prepare a [clean story cut](../plugins/reel-studio/skills/edit/references/producer.md) from recordings, or use `draft --project` on an existing edit. Review the picture lane and narration before adding inserts. If you move the media, create a fresh draft in its new home.
2. Use the actual recording for captions and reveal timing. Check each [HyperFrames scene](../plugins/reel-studio/skills/edit/references/hyperframes.md) under the captions. A stylised UI walkthrough explains steps. A screen recording is necessary to demonstrate the actual interface.
3. Run `finish` against the reviewed cut. Read `review.md` and open `review/review.html`. Check the first eight seconds, then watch the full movie with sound. The local worksheet takes four samples per second through the opening, then one per second up to 188 seconds total. Longer films use a wider interval. A sample can miss a flash or a clipped word.
4. To compare spoken lines using [Gemini](../plugins/reel-studio/skills/edit/references/gemini_review.md), review the selected lines and authorize the video and script separately. A model can be wrong or miss a line. No account is needed for the local pass. Keep costs and upload decisions separate from creative approval.
5. On revisions, use a fresh folder and `--compare` with the earlier delivery for the same cut. Verify every fix in playback. Keep sources, inserted clips and the project together.
6. Make covers from a clean take. Give the [publication kit](../plugins/reel-studio/skills/edit/references/publish_kit.md) the script and the final project. If a line is missing from captions, check the audio and any graphics before changing them. Calendar files contain tentative reminders. Posting requires a separate action.

## How this relates to Reel Studio for Claude Code

The reference is [Aiden Johnston’s published version](https://github.com/AidenJohnston/reel-studio/tree/c07939d43c32ed7559f3d85c7dd399b8f02b2ed7). Both workflows separate story decisions, graphics and review of the rendered file. Here the local timeline and renderer handle assembly. The Codex skills combine niche and outlier research, split the opening audit from whole-film review and make channel feedback explicit and reversible. A social reference can be paired with an authorised local original. It does not trigger a social media download.

The tools can measure timing, sample images and organise an edit. A creator still judges the hook, checks factual claims and decides whether a shot supports the narration. Audience retention requires measurements from the released video. The number of skills or tests cannot establish creative quality.
