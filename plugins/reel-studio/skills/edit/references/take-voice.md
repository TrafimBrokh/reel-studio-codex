# Compare vocal delivery across takes

Use `--delivery` with [take selection](takes.md) when the same speaker recorded several versions of a line. It adds a local preference within each group of retakes. It leaves the voice, playback speed and script order intact.

| Mode | What it favours | Example |
| --- | --- | --- |
| `off` (default) | Usual take selection without a delivery adjustment | Baseline for comparison |
| `auto` | Moderate variation and a conversational pace | An introduction to a workshop |
| `calm` | Steadier pitch and levels, slower speech and room for pauses | Guiding someone through a delicate repair |
| `energetic` | Brisk speech, fewer pauses and more variation | Starting a timed drawing challenge |
| `expressive` | Wider pitch and level changes, with room for a pause | Revealing what went wrong in a story |

## Make an A/B comparison

Pair each video with its own timed transcript. Keep the other settings identical and choose fresh output paths. Here both runs skip picture scoring to isolate the effect of the delivery preference.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/takes.py" first.mov first.srt --alternate second.mov second.srt \
  --visual off --delivery off -o edit/baseline.json
python3 -B "$S/takes.py" first.mov first.srt --alternate second.mov second.srt \
  --visual off --delivery expressive -o edit/story.json
```

Open `edit/story.json` and look for `takeReview[].delivery.changed`. For a changed choice, use each candidate's `file`, `start` and `end` to audition the source passages at comparable listening levels. Listen once with the neighbouring lines. For “I ordered the **blue** one”, check where the emphasis lands. A wide pitch swing on “ordered” could change the intended contrast. Keep the take that conveys the meaning.

## Read the decision

`takeDeliveryMode` records the enabled preference. Each group's `delivery` gives its `target`, `status`, `reason` and whether the winning take `changed`. Only `ranked` groups get a delivery adjustment. A `single` has no alternative. An `uncertain` group keeps the ordinary ranking if a sample is unreliable or the takes sound too similar by these measures.

In `takeReview[].candidates[].delivery`, inspect `reason` first. The `confidence` value (0–1) describes signal quality for this comparison. The `fit` value (0–1, or null when unavailable) estimates how closely a take matches the preference. Neither is a probability. The `adjustment` adds up to eight points to the score. Audio quality, completeness and any enabled visual scoring still count.

When available, `pitchHz` is median pitch. `pitchRangeSt` and `energyRangeDb` span the 10th to 90th percentiles of voiced pitch in semitones and active sound level in decibels. `pauseFraction` and `voicedFraction` describe the share of frames with sustained quiet and detectable voicing respectively. `wordsPerSecond` depends on transcript wording and timing.

## When a preference affects the edit

- Only groups of alternatives are sampled. Each passage needs at least two spoken tokens and 0.6–30 seconds between the first and last source cue boundaries. Measurements exclude edit padding and precede any silence trimming. With a delivery mode enabled, changes in digits, signs, percentages or currency symbols prevent matching those passages as equivalent.
- FFmpeg decodes mono audio at 8 kHz. A normalised autocorrelation estimate looks for pitch between 70 and 400 Hz in 50 ms windows every 25 ms. Pitch movement is relative to the reading. A naturally higher voice gets no automatic advantage.
- Pause estimates count at least four consecutive quiet windows. Window alignment can miss gaps around 0.1–0.13 seconds. These estimates are separate from the `--tight` edit settings.
- Clipping, unreliable pitch, insufficient voiced speech or a failed decode can disable adjustments for the whole group. Each candidate needs confidence of at least 0.60 and the group needs at least 0.05 between its best and worst fit. The bonus is eight times the group's lowest confidence times the candidate's fit above the lowest fit. A take with better baseline sound or picture can still win.

## Know when to listen manually

Use a clean, isolated voice. Overlapping speakers, music and background noise can distort pitch and pause estimates. Changes in microphone distance, gain, clipping or compression can alter levels and the apparent dynamics. Check cue boundaries and use `off` if the recordings are hard to compare. These cues can help an editor judge how a reading might sound to a listener. They cannot establish the speaker's feelings or intent.
