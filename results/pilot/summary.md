# Pilot

Models: `nvidia/nemotron-3.5-super-vl:free`, `google/gemma-4-26b-a4b-it:free`. Settings: temperature 0, max_tokens 32000 (the most each free provider accepts), reasoning {"effort": "high"}. Run (UTC): 2026-12-02 10:21.

| Model | Correct | Accuracy | 95% CI (Wilson) | Incomplete replies |
|---|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | 3/10 | 30% | 11%–60% | 0 |
| `google/gemma-4-26b-a4b-it:free` | 0/10 | 0% | 0%–28% | 10 |
| MAAPAK reader (runs locally, not a language model) | 9/10 | 90% | 60%–98% | wrong 0, said CHECK MANUALLY 1 |

| Question type | nemotron-3.5-super-vl:free | gemma-4-26b-a4b-it:free | MAAPAK reader |
|---|---|---|---|
| `dual_scale` (read the scale in the unit asked (two scales printed)) | 0/2 | 0/2 | 2/2 |
| `offset_scale` (read a scale that does not start at 0 (vacuum or offset temperature)) | 0/2 | 0/2 | 2/2 |
| `peak_hold` (read the pointer asked for (current needle or red peak pointer)) | 0/2 | 0/2 | 2/2 |
| `read_value` (read one needle on one scale) | 1/2 | 0/2 | 2/2 |
| `safety_panel` (find the one boiler above the maximum on its plate (gauges with different ranges)) | 2/2 | 0/2 | 1/2 |

| Level | nemotron-3.5-super-vl:free | gemma-4-26b-a4b-it:free | MAAPAK reader |
|---|---|---|---|
| 1 (straight on, no glare) | 1/5 | 0/5 | 5/5 |
| 3 (24-36° tilt, glare streaks) | 2/5 | 0/5 | 4/5 |

Safety panel: how often the boiler that is over its limit was missed (a safe boiler named instead, so the real one gets an all-clear):

| nemotron-3.5-super-vl:free | MAAPAK reader |
|---|---|
| 0/2 | 0/2 |

How the wrong answers went wrong (each trap is a specific misreading, computed when the task was built; a wrong answer can match more than one):

| Failure mode | nemotron-3.5-super-vl:free | gemma-4-26b-a4b-it:free |
|---|---|---|
| api_error | 0 | 10 |
| gave the nearest printed number instead of reading between the numbers | 5 | 0 |
| wrong answer not matching a known failure mode | 2 | 0 |

How close the numeric answers were. Each column is the share of numeric answers within that many small divisions of the true reading; the tolerance is half a division, so the first column is the score. Read across a row to see how loose the tolerance would have to be:

| Model | within 0.5 div. | within 1 div. | within 2 div. | within 4 div. | Median miss (div.) |
|---|---|---|---|---|---|
| nemotron-3.5-super-vl:free | 1/8 | 4/8 | 8/8 | 8/8 | 1.5 |
| gemma-4-26b-a4b-it:free | 0/8 | 0/8 | 0/8 | 0/8 | – |
| MAAPAK reader | 8/8 | 8/8 | 8/8 | 8/8 | – |

| Task | Level | Reference | nemotron-3.5-super-vl:free | gemma-4-26b-a4b-it:free | MAAPAK reader |
|---|---|---|---|---|---|
| `gauge-dual_scale-d1-classic-s10601` | 1 | 130.0 | ✗ 150 (nearest_number) | ✗ ∅ (api_error) | ✓ 130.002 |
| `gauge-dual_scale-d3-modern-s10701` | 3 | 57.5 | ✗ 75 (other) | ✗ ∅ (api_error) | ✓ 57.512 |
| `gauge-offset_scale-d1-vintage-s30600` | 1 | 92.5 | ✗ 100 (nearest_number) | ✗ ∅ (api_error) | ✓ 92.504 |
| `gauge-offset_scale-d3-vintage-s30700` | 3 | 83.75 | ✗ 80 (nearest_number) | ✗ ∅ (api_error) | ✓ 83.753 |
| `gauge-peak_hold-d1-classic-s20601` | 1 | 3.7 | ✗ 3.8 (other) | ✗ ∅ (api_error) | ✓ 3.699 |
| `gauge-peak_hold-d3-modern-s20700` | 3 | 26.0 | ✗ 25 (nearest_number) | ✗ ∅ (api_error) | ✓ 26 |
| `gauge-read_value-d1-vintage-s00600` | 1 | 1.15 | ✗ 1 (nearest_number) | ✗ ∅ (api_error) | ✓ 1.151 |
| `gauge-read_value-d3-vintage-s00700` | 3 | 0.475 | ✓ 0.48 | ✗ ∅ (api_error) | ✓ 0.475 |
| `gauge-safety_panel-d1-modern-s40600` | 1 | B-4 | ✓ B-4 | ✗ ∅ (api_error) | ✓ B-4 |
| `gauge-safety_panel-d3-modern-s40700` | 3 | B-4 | ✓ B-4 | ✗ ∅ (api_error) | CHECK MANUALLY |

**Incomplete:** some replies are missing (rate limit or busy provider) or were cut off. Run the same command again: only the missing replies are sent.
