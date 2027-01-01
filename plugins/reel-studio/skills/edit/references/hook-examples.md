# Search 261 bilingual openings

Use the [local example bank](../assets/hook_examples.json) when you need wording, a camera test or an alternative to your first idea. Each original example includes a short English line, a Russian adaptation and a specific shot or source to check. The examples are fictional. No retention, reach or conversion data is attached.

Set `S` to the edit skill's absolute `scripts` directory. For example, look up hidden captions, compare nearby approaches and inspect a single opening.

```sh
python3 -B "$S/hook_examples.py" --query "субтитр" --limit 5
python3 -B "$S/hook_examples.py" --archetype familiar-friction --language ru --limit 3
python3 -B "$S/hook_examples.py" --max-seconds 1.7 --language en --limit 5
python3 -B "$S/hook_examples.py" --id visible-delta-05
python3 -B "$S/hook_library.py" --id visible-delta
```

The [example search](../scripts/hook_examples.py) matches literal text in either language, the evidence cue or the IDs, ignoring case. Spaces can stand in for hyphens in IDs. `--language` keeps one spoken language after search. The `proof` direction stays in English. `total` counts matches before `--limit`. Use `--out ideas.json` for a fresh local copy. An empty `matches` list means no example contained that wording. Try a related physical detail or use the broader [creative handbook](creative-handbook.md).

## Seven hooks for Meta Ads

For a meal tracker, pick a hook that the footage can answer. The first four approaches use existing cards. Search for the last three with `--query "Meta Ads"` or by ID.

| Hook | Card ID | Opening line and first frame | What to show before the call to action |
| --- | --- | --- | --- |
| Transformation | `visible-delta` | “Six searches to one photo.” Split the screen between two ways to log the same lunch. | Compare both paths to a saved entry. Keep the count only if the recording supports it. |
| Promise | `constraint-clock` | “Log lunch before your first bite.” Start a timer beside the plate. | Show the whole attempt at normal speed and the actual elapsed time. |
| Negative | `familiar-friction` | “I love this bowl. I hate logging it.” Show the long list of ingredients to type. | Demonstrate which entries the scan handled and which still needed work. |
| Visual | `prediction-pause` | “Which breakfast has more calories?” Show two similar plates labelled A and B. | Reveal the ingredient that changed the estimate and show the portion sizes. |
| Curiosity | `meta-ads-curiosity` | “What happens when AI tracks everything I eat for a day?” Show breakfast and an empty daily log. | Follow every upload to the final diary and show any corrections. |
| POV | `meta-ads-pov` | “POV: You finally deleted your calorie spreadsheet.” Show a sample sheet from the diner’s seat. | Stay in the same perspective through saving lunch and returning to the plate. |
| Challenge | `meta-ads-challenge` | “Can AI guess the calories in this meal?” Frame one plate with two empty result boxes. | Compare the original AI estimate with an independent calculation for that serving. Show both values and the difference in kcal, even on a miss. |

For Curiosity, split the full question across two shots as on-screen text. The shorter spoken line in `meta-ads-curiosity-01` fits the four-second read. For an opening-only test, keep the body and call to action fixed. Compare only hooks that the same demonstration can resolve.

```sh
python3 -B "$S/hook_library.py" --query "Meta Ads" --topic "Meal logging"
python3 -B "$S/hook_examples.py" --query "Meta Ads" --max-seconds 1.7
python3 -B "$S/hook_examples.py" --archetype meta-ads-challenge --language ru
```

## Turn one example into an episode

For `visible-delta-05`, the sample clip shows a knot behind captions. On a woodworking channel, the same opening might be “Lift the captions. There's the pencil mark.” Check the raw shot first. Does a caption really obscure the mark at phone size? Keep the source, crop and moment identical across both previews and change only the caption position. If the mark is still hidden, investigate the camera angle before promising a fix.

For five alternatives, choose examples from five different archetypes and adapt them to the same available evidence. Keep the creator's actual voice, experience and constraints. Use first-person memories only when the speaker confirms them. A sample viewer question can inspire a test. Attribute a question to a viewer only with a real, authorised source. Record the example ID, what changed, the planned proof and any measured result separately in the episode notes. Keep the bank unchanged.

Every sample line fits the [screenplay](screenplay.md) four-second estimate at 150 words per minute. For a fast first cut, use `--max-seconds 1.7` to find shorter lines. It applies to each language shown. Try “Find the star” over the drawing, then compare it with a longer opening on the same footage. Time your own rewrite aloud. Inspect the shot on mute, then listen for a natural handoff to the body.
