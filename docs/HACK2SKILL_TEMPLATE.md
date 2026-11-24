# Ready-to-paste text for the Hack2skill submission template

Hack2skill templates usually ask for the fields below. Check the Submission tab for the exact ones and paste
what fits. Every number in [brackets] comes from `results/final/summary.md` after the evaluation.

**Team name:** Anonymous hackers · **Project:** JAAL · **Team leader:** Tarun Mhanta · **Members:** Atharv Nimbargi, Shivprasad Dornal · **Track:** Visual Task Factory

**Problem statement.** Which visual capabilities matter most in real-world applications, and how can we reliably test
whether frontier models have them? We test one that network and security work depends on: following a cable
through a tangle of others to the port it ends in, then using that answer.
- Remote hands unplugging the wrong cord take a service down.
- An audit that misses one cord from the OT switch to an IT device reports a plant network as segmented when it is
  not.
- Assistants are already being asked to read these images, and a confident wrong answer gets acted on.

**Brief about the idea.** JAAL is a task factory. From a seed it lays out a realistic network rack (patch panels, a
48-port switch, OT/IT appliances or dual-homed servers) and routes the patch cords so that every crossing is fair
to a human. It saves the data, draws the image from that data, and asks a question whose answer is computed from
the data. It then proves the task is valid with ten automatic checks, one of which re-solves the task from the
pixels alone. Finally it evaluates Claude Haiku 5.5 and GPT-6 Luna and labels every wrong answer with the mistake
that produced it.

**How is it different from existing ideas?**
- Chart and VQA benchmarks are fixed datasets and test reading. JAAL makes unlimited fresh tasks that test
  following a path, a capability models are known to lack.
- Validity is proven without any model: an independent solver from the data, plus a computer-vision tracer that
  recovers the answer from the image.
- Wrong answers are explained, not just counted: wrong turn at crossing k, same-colour confusion, straight-across
  guess.

**How does it solve the problem?** It gives a measurable, reproducible answer to "can this model read a cabling
photo well enough to act on it?" per reasoning type (trace, trace + lookup, count, policy search, failure
analysis) and per difficulty level. Every image rebuilds byte for byte from its seed.

**USP.**
1. A pixel-only solver: if a simple algorithm can follow every cord, the image is fair; if a frontier model can't,
   the failure is real.
2. Fairness rules built into the generator: clean ≥ 30° crossings, plugs and labels never covered, OCR-legible at
   the model's input size.
3. Failure-mode fingerprints for every wrong answer.
4. Security relevance: OT/IT segmentation (IEC 62443) and single points of failure.

**Features.**
- One-command fresh task (`fresh --seed N`).
- Byte-identical `reproduce`.
- 5 templates and 2 visual styles (photo-illustration and DCIM drawing).
- Difficulty knobs.
- Ten checks with a rejection funnel.
- An OpenRouter evaluation with cache and retries.
- Automatic reports, README tables and slides.
- A "Beat the AI" demo page.
- Docker.
- 23 tests.

**Process flow.** Seed → scene data → data JSON (first) → PNG drawn from the JSON → question, reference answer and
traps → 10 checks (invalid tasks dropped with their reasons) → evaluate both models → parse the `ANSWER:` line →
score → label failure modes → report.

**Architecture.**
- `gen/` generator: layout, router, scene recipes, templates, renderer.
- `validate/` checks: solvers, pixel tracer, render check, geometry, OCR.
- `eval/` evaluation: OpenRouter client, prompt, scoring, report.
- `factory/` command line: build, select, reproduce, fresh, pilot, audit, README.
- `site/` demo page.

**Technologies.** Python 3.13, matplotlib (Agg), NumPy, SciPy, OpenCV, Pillow, Tesseract OCR, requests (OpenRouter
API), pytest, Docker, python-pptx, plain HTML/JS.

**Estimated cost.** Generation and validation run locally at no cost. The evaluation is about [USD __] for the
reported run (20 replies) plus the pilots.

**Snapshots.** `tasks/final/images/*.png` (tasks), `tasks/final/solutions/*.png` (answers highlighted),
`results/final/summary.md` (results), `site/index.html` (demo).

**Results.** [__] of [__] generated tasks passed every check. On the 10 hand-checked tasks, Haiku 5.5 answered
[__/10] and GPT-6 Luna [__/10]. Most frequent failure: [__].

**Future development.**
- Transcribe-then-answer runs, to separate misreading from mis-tracing.
- Photo-realistic rendering with depth and glare.
- A second family (CCTV coverage and blind spots on floor plans).
- An RL-environment export: one task plus an exact verifier per item.

**Links.** GitHub: [repository URL] · Demo video: [unlisted YouTube URL] · Demo page: [deployed site/ URL]
