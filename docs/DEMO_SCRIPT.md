# Demo video script (3½–4 minutes, screen and voiceover only)

Record the screen at 1080p with OBS. Generate the voiceover from the lines below with any text-to-speech tool and lay
it under the screen recording. Fill each [bracket] from `results/final/summary.md` after the evaluation.

| Time | On screen | Voiceover |
|---|---|---|
| 0:00 | The exemplar task image, full screen (`tasks/final/images/rack-trace_vlan-d3-doc-s01000.png`). Then the question as a caption. | "A user's wall jack is on port 6 of this patch panel. Which VLAN does it end up on? Follow the cord to the switch, then read the port map. Take five seconds." |
| 0:12 | Switch to the solution overlay. | "The teal cord crosses seven others, six of them the same colour, and lands in switch port 47. That is VLAN 60. [Haiku 5.5 said __, GPT-6 Luna said __.]" |
| 0:25 | README top, then the problem statement. | "This is JAAL, a task factory for network rack cabling. Technicians, auditors and AI assistants answer these questions every day: which port, which VLAN, is the plant network cabled into the office network, which server is a single point of failure. A confident wrong answer unplugs the wrong cable or passes a failed audit." |
| 0:50 | Terminal: `docker run … jaal fresh --seed 4242`. Let it print the question and the 10 checks. | "Everything starts from a seed. The generator lays out a rack at real 19-inch proportions and routes each cord. It accepts a cord only if a person could follow it: crossings are clean X's of at least 30 degrees, no cord hides a plug or a label, nothing kinks. The data is saved first, then the image is drawn from that file." |
| 1:20 | Scroll the check list in the terminal output. Open `tasks/final/checks/<id>.json` briefly. | "Every task must pass ten checks. Two matter most. A separately written solver recomputes the answer from the data. And a classical computer-vision tracer recovers the answer from the image alone, using no cable data. If a simple algorithm can follow every cord in the picture, the picture is fair." |
| 1:50 | README table of the five templates. | "Five templates ask for five kinds of reasoning: follow one cord; follow it and look up the port map; follow every cord and count; find the cord that breaks OT/IT segmentation; and find the server a switch failure would isolate." |
| 2:10 | The fresh task's model answers and scores (terminal), then `results/final/summary.md`. | "We evaluated Claude Haiku 5.5 and GPT-6 Luna at temperature zero, reasoning high. On the ten reported tasks Haiku got [__] and Luna got [__]." |
| 2:35 | The failure-mode table in the summary. | "Every wrong answer is matched to the mistake that produces it. [Most often the model left the cord at a crossing and followed the crossing cord. / It picked a nearby port with the same colour.] The failure is in following the cord, not in reading the picture: the labels pass OCR at the size the model sees, and the tracer reads the same pixels correctly." |
| 3:00 | Demo page `site/index.html`: pick a port, press Check, reveal. | "Anyone can try it: pick the port you think is right, then reveal the traced cord and what each model answered." |
| 3:20 | The Docker section of the README and the `reproduce` output showing IDENTICAL ×10. | "Judges can rebuild all ten tasks byte for byte from their seeds and score them again with two docker commands." |
| 3:35 | Limitations section. | "Limits: these are clean renders, not photos, and ten tasks give wide intervals. Next we will ask the models to list the crossings they pass, to separate misreading from mis-tracing, and add a second image family." |
| 3:50 | Title card: JAAL · github link. | "JAAL: can a frontier model follow one cable? Not yet." *(Only say "not yet" if the results show it.)* |
