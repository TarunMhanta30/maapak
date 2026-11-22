# Pilot 0: the factory's own checks, before any model is run

Task folder: `tasks/pool`. Generator jaal-rack-1.0.0.

* Generated **90** tasks (0 seeds could not be laid out fairly at all); **71** passed every check (yield 79%).
* Rejected by check: legible_at_model_size 1, pixel_solver 10, shortcut_resistant 10.
* 10 generated tasks could have been answered by a non-tracing shortcut and were removed; 0 accepted tasks can be.
* Pixel solver (PNG only, no cable data): on the 90 generated tasks it gave 0 wrong answers, misread plugs 0 times and abstained on 10 tasks (removed, conservative); on every accepted task it recovers the reference answer from the image alone.
* A blind guess would be right on average 20% of the time.
* Mean OCR read share at model resolution: 99%.
* Mean crossings on a traced cord: 5.1.

| Template | Generated | Accepted | Rejected by |
|---|---|---|---|
| `count_vlan` | 18 | 15 | pixel_solver 3 |
| `ot_breach` | 18 | 11 | shortcut_resistant 3, pixel_solver 5 |
| `spof` | 18 | 18 | – |
| `trace_port` | 18 | 16 | legible_at_model_size 1, pixel_solver 1 |
| `trace_vlan` | 18 | 11 | shortcut_resistant 7, pixel_solver 1 |
