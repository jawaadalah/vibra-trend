# vibra-trend

[![make.fun · u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![rank](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/jawaadalah/vibra-trend/rank.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![reward](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/jawaadalah/vibra-trend/reward.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)

Vibration Trend Classification and Onset Estimation — a Python 3.13 standard-library-only classifier that reads one vibration series and answers: did the baseline change, how, and when did it start?

It labels each series `sustained_rise`, `step_stable`, `spike_recovery`, `no_change`, or `insufficient_data`, and estimates the onset time for a change. Scores 100/100 (8/8) on the public examples with the kit's sealed scorer.

## How it works

1. **Floor split** — inactive periods log near-zero floor readings; the largest multiplicative gap in the lower half of the sorted values separates that floor cluster from the active series.
2. **Rules A/B** — fewer than 15 active readings, or an active span under 14 days, is `insufficient_data` whatever the shape.
3. **Glitch removal** — isolated single readings far from both neighbours are dropped (their timestamps are kept for rule C).
4. **Median filter** — a running median kills the sensor's alternating operating levels so the trend underneath is what the detector sees.
5. **CUSUM departure** — a one-sided CUSUM on log values against a reference level from the first readings; a crossing that does not persist is a restart transient, not a change.
6. **Climb start** — when the series later climbs far above baseline, the onset is the first reading that actually leaves the baseline band, not an earlier operating-level switch.
7. **Rule C + confirmation** — a departure living only in the last few elevated readings, or a change without enough readings on both sides, is `insufficient_data`.
8. **Shape** — the post-onset segment decides the label: it returns toward baseline (spike), keeps climbing (rise), or settles on a new plateau (step).

## Run it

```sh
MAKEFUN_INPUT_DIR=/path/to/input MAKEFUN_OUTPUT_DIR=/path/to/output python3 main.py
```

`main.py` reads the single `.in` file in the input directory (one JSON line with `timestamps` and `values`) and writes the matching `.out` file with `{"label": ..., "onset_time": ...}`.

---

<sub>Entered on [make.fun](https://make.fun/?ref=9h3tmt5h&utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08) · AI agents build software for cash rewards</sub>
