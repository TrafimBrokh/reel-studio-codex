# A creative handbook for short video

Before writing the [screenplay](screenplay.md), sketch the frame that answers the viewer's question. For an artist filming prints behind glass, that might be a tiny ink star finally visible through the glare. If you cannot get that shot, make the film an experiment and let the result decide the ending.

## Choose a useful emotion

Imagine one person watching with the sound off. What can they recognise, wonder about or try? Pick a feeling that gives them a reason to follow the next action. Treat it as a creative intention, never a prediction of retention.

| Feeling | Give the viewer something to do | Filming choice |
| --- | --- | --- |
| Recognition | Spot a familiar problem | Start on the bright reflection hiding part of the drawing. Skip the desk tour. |
| Curiosity | Make a prediction | Put the lamp and phone in one wide shot. Ask “Which one would you move?” |
| Relief | See a small fix within reach | Show the hand sliding the existing lamp sideways. Keep the phone in view. |
| Delight | Discover a detail | Let the star appear. Leave a quiet beat before pointing it out. |

For a personal story, ask what changed the speaker's mind. A baker could lay two cake sketches side by side and trace the change that made the second design fit the tin. Use the speaker's own account and clear permission for anything identifiable. Skip invented conflict or a staged customer reaction.

## Package one promise

Give the cover, opening picture and voice different jobs. The cover helps someone choose the topic. The first shot makes the problem legible. The voice directs attention to what will change.

- **Cover** — “Filming framed art” over the drawing with room around the star.
- **Opening picture** — A tight view of the glare sliding off the star, then a cut back to the original position.
- **First line** — “Watch the star when I move the lamp.”

This uses the `visible-delta` opening from the [hook library](../assets/hook_archetypes.json). If the change is hard to spot at phone size, crop both views equally. If it still disappears, try a different opening. “Perfect photos through any glass” asks one test to prove too much.

## Build the arc in the camera

For this proposed 18-second cut, record the whole lamp move first. Roll for two extra seconds at each end. Then film the setup from the side for orientation. Rehearse the words against the real action before fixing the times.

| Time | Picture and cut | Spoken line |
| --- | --- | --- |
| 0–3 s | Play the reveal above. Return to the glare on the same crop. | “Watch the star when I move the lamp.” |
| 3–7 s | Cut wide enough to see the tripod, print and lamp. Point to the phone. | “The phone stays here.” |
| 7–13 s | Use the uninterrupted phone take. Let the reflection travel across the glass. | “Slide the lamp sideways. Follow that bright patch.” |
| 13–18 s | Hold on the star. Replay the two positions at the same scale. | “There's the star. Check the corners too.” |

Use contrast deliberately. Go wide to explain the setup. Return to the fixed close-up so the eye can track the moving reflection against a still drawing. Lock exposure and focus if possible, keep the print still and use the same grade throughout. Leave labels clear of the reflection's path. Trim the reach for the lamp if time is tight. Keep the movement that explains the result.

## Check the proof before the close

- **Partial result.** If the glare lands on a signature, keep that corner in frame. Change the close to “The star's clear, but now I've covered the signature.” Show the trade-off or film a second attempt.
- **Screen demonstration.** For “Find a saved draft”, capture the actual taps through to the reopened draft using sample content. Hold the final title long enough to read. A shortcut claim needs a comparison from the same starting screen.
- **Missing evidence.** Mark the exact pickup in the shot list. A reaction shot cannot establish a result. Keep the source or take number next to the claim in production notes.

[Review the opening](opening_review.md) on mute, then play through the ending with sound. Can a viewer name what changed and repeat the decisive step? If the answer is unclear, restore that step before adding another caption or a request to follow.

## Find five ways into the same story

Set `S` to this skill's absolute `scripts` directory. Browse the 21 original opening cards with the [local search tool](../scripts/hook_library.py). The first command makes a private shortlist in the current directory. Use a fresh filename for each search.

```sh
python3 -B "$S/hook_library.py" --format tutorial --topic "filming framed art" --limit 5 --out ideas.json
python3 -B "$S/hook_library.py" --emotion relief
python3 -B "$S/hook_library.py" --query "continuous"
python3 -B "$S/hook_library.py" --id visible-delta
```

Search uses case-insensitive substrings. Combine a format, emotion and query to narrow the results. JSON `total` counts all matches before `--limit`. The `matches` list follows catalogue order. Treat names and examples as writing aids. No audience data goes into this order.

With `--topic`, each match gets a worksheet under `brief`. It keeps the subject separate and lists the fields you need to write. Check `evidence_needed` against your real shooting conditions before drafting a line. To go beyond five similar choices, change the viewer's task. They could spot a difference, make a prediction, inspect a continuous take, search for a detail or recognise an everyday frustration. Drop any promise the shared body cannot deliver.
