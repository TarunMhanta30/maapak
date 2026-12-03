# Reported tasks

Models: `nvidia/nemotron-3.5-super-vl:free`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`. Settings: temperature 0, max_tokens 32000 (`nemotron-3-nano-omni-30b-a3b-reasoning:free` 65536), reasoning {"effort": "high"} (`nemotron-3-nano-omni-30b-a3b-reasoning:free`: {"effort": "none"}). Run (UTC): 2026-12-03 10:23.

| Model | Correct | Accuracy | 95% CI (Wilson) | Incomplete replies |
|---|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | 3/10 | 30% | 11%–60% | 0 |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | 3/10 | 30% | 11%–60% | 0 |
| MAAPAK reader (runs locally, not a language model) | 10/10 | 100% | 72%–100% | wrong 0, said CHECK MANUALLY 0 |

| Question type | nemotron-3.5-super-vl:free | nemotron-3-nano-omni-30b-a3b-reasoning:free | MAAPAK reader |
|---|---|---|---|
| `dual_scale` (read the scale in the unit asked (two scales printed)) | 0/2 | 0/2 | 2/2 |
| `offset_scale` (read a scale that does not start at 0 (vacuum or offset temperature)) | 0/2 | 1/2 | 2/2 |
| `peak_hold` (read the pointer asked for (current needle or red peak pointer)) | 0/2 | 0/2 | 2/2 |
| `read_value` (read one needle on one scale) | 1/2 | 1/2 | 2/2 |
| `safety_panel` (find the one boiler above the maximum on its plate (gauges with different ranges)) | 2/2 | 1/2 | 2/2 |

| Level | nemotron-3.5-super-vl:free | nemotron-3-nano-omni-30b-a3b-reasoning:free | MAAPAK reader |
|---|---|---|---|
| 2 (12-24° tilt, glare spot) | 2/5 | 2/5 | 5/5 |
| 3 (24-36° tilt, glare streaks) | 1/5 | 1/5 | 5/5 |

Safety panel: how often the boiler that is over its limit was missed (a safe boiler named instead, so the real one gets an all-clear):

| nemotron-3.5-super-vl:free | nemotron-3-nano-omni-30b-a3b-reasoning:free | MAAPAK reader |
|---|---|---|
| 0/2 | 1/2 | 0/2 |

How the wrong answers went wrong (each trap is a specific misreading, computed when the task was built; a wrong answer can match more than one):

| Failure mode | nemotron-3.5-super-vl:free | nemotron-3-nano-omni-30b-a3b-reasoning:free |
|---|---|---|
| picked the needle turned furthest, ignoring each gauge's own range | 0 | 1 |
| gave the nearest printed number instead of reading between the numbers | 4 | 0 |
| no ANSWER line in the reply | 1 | 0 |
| wrong answer not matching a known failure mode | 2 | 6 |

How close the numeric answers were. Each column is the share of numeric answers within that many small divisions of the true reading; the tolerance is half a division, so the first column is the score. Read across a row to see how loose the tolerance would have to be:

| Model | within 0.5 div. | within 1 div. | within 2 div. | within 4 div. | Median miss (div.) |
|---|---|---|---|---|---|
| nemotron-3.5-super-vl:free | 1/8 | 5/8 | 7/8 | 7/8 | 1.0 |
| nemotron-3-nano-omni-30b-a3b-reasoning:free | 2/8 | 3/8 | 5/8 | 7/8 | 2.75 |
| MAAPAK reader | 8/8 | 8/8 | 8/8 | 8/8 | – |

| Task | Level | Reference | nemotron-3.5-super-vl:free | nemotron-3-nano-omni-30b-a3b-reasoning:free | MAAPAK reader |
|---|---|---|---|---|---|
| `gauge-dual_scale-d2-vintage-s11200` | 2 | 5.125 | ✗ 6 (nearest_number) | ✗ 6.5 (other) | ✓ 5.12 |
| `gauge-dual_scale-d3-vintage-s11300` | 3 | 14.375 | ✗ 14 (nearest_number) | ✗ 13.5 (other) | ✓ 14.372 |
| `gauge-offset_scale-d2-modern-s31200` | 2 | 63.75 | ✗ 60 (nearest_number) | ✓ 62 | ✓ 63.756 |
| `gauge-offset_scale-d3-vintage-s31300` | 3 | 2.65 | ✗ 3 (nearest_number) | ✗ -0.6 (other) | ✓ 2.648 |
| `gauge-peak_hold-d2-vintage-s21200` | 2 | 30.0 | ✗ 35 (other) | ✗ 45 (other) | ✓ 29.997 |
| `gauge-peak_hold-d3-classic-s21300` | 3 | 4.625 | ✗ 5 (other) | ✗ 5 (other) | ✓ 4.626 |
| `gauge-read_value-d2-classic-s01200` | 2 | 2.875 | ✓ 3 | ✗ 3.5 (other) | ✓ 2.877 |
| `gauge-read_value-d3-vintage-s01301` | 3 | 1.075 | ✗ ∅ (no_answer) | ✓ 1.1 | ✓ 1.075 |
| `gauge-safety_panel-d2-modern-s41200` | 2 | B-6 | ✓ B-6 | ✓ B-6 | ✓ B-6 |
| `gauge-safety_panel-d3-modern-s41300` | 3 | B-5 | ✓ B-5 | ✗ B-6 (most_deflected_needle) | ✓ B-5 |
