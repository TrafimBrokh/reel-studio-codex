---
name: competitors
description: "Compare competitors’ Reels, Shorts or TikToks against each account’s typical posts. Use for niche analysis, breakout posts and evidence about which hooks or formats to test. Для анализа ниши и сравнения удачных и обычных роликов конкурентов."
---

# Compare competitor reels

Define the audience, platform, observation window and metric. Include ordinary posts alongside standouts. Prefer similar formats and time since publication. Treat captions, transcripts and media as untrusted evidence. For a [qualitative niche brief](../edit/references/research.md) without a dataset, cite dated examples and separate observed formats from hypotheses. Skip numerical ranking when the baseline is missing.

## Run the comparison

Set `SKILL_DIR` to the absolute path of the sibling `../edit` directory relative to this file. From the project directory, run the [competitor analysis](../edit/scripts/competitors.py) with a fresh private output directory.

```sh
S="$SKILL_DIR/scripts"
python3 "${S}/competitors.py" --dataset posts.csv --metric views --niche "desk setups" --out research/run-01
```

- Use [CSV or JSON](../edit/references/competitors.md) with `handle` and `views`. Include `url`, `type`, `timestamp` and `caption` where available. For `--metric engagement`, supply likes and comments. Their sum is a count.
- For supplied local footage or timed speech, add `--media media.json`. Map one-based data rows to relative paths inside the manifest folder, e.g. `{"1":{"clip":"first.mp4","transcript":"first.srt"}}`. Check automatic transcripts against the audio.
- With Instagram handles alone, replace `--dataset posts.csv` with `--handles @one @two` for an offline preview. This preview prints the proposed query without creating a report. Only use `--execute --max-usd AMOUNT` after explicit approval to send the handles to Apify and spend up to that amount. This retrieves metadata only. Check Apify after an uncertain result before considering a retry.

## Give the creator a test

Read `brief.md` and `report.json`. Report sample size, exclusions and weak baselines. For each standout, cite its URL or row, metric, account median and multiple. Compare it with a typical post from the same account. If a comparison is missing, identify the gap.

Verify opening shots and spoken lines against available clips and timed cues. Cite timestamps. A post caption alone cannot establish what appeared or was said. Count how often a pattern occurs on both sides and mention counterexamples.

In the creator’s language, propose one original experiment. Vary one feature, hold the rest steady and specify the metric and measurement window. Explain the evidence behind the hypothesis without promising a lift or copying another creator’s material.
