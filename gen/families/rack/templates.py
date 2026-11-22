"""Question templates for the rack family. Each one asks for a different kind of reasoning:

  trace_port   follow one cord through its crossings to the far port                    (path following)
  trace_vlan   follow one cord, then look the far port up on the printed port map      (trace + table lookup)
  count_vlan   follow every cord from a panel and count those landing on one VLAN      (trace all + aggregate)
  ot_breach    follow every cord from the OT switch, find the one reaching an IT device (search + zone policy)
  spof         follow both links of every server, find the one a switch failure isolates (pairs + counterfactual)

The reference answer is computed from the scene data. Each task also stores "traps": the wrong answers
that specific failure modes produce (a wrong turn at a crossing, matching by colour, reading straight
down, an adjacent port), so a model's wrong answer can be labelled with how it went wrong.
"""
from __future__ import annotations

import numpy as np

from ...geometry import find_crossings, sample_path, tangents
from ...rng import StableRNG, derive_seed
from . import vocab
from .scene import SceneRejected, dual_homed, knobs_for, ot_zone, patch_field, vlan_of

FAMILY = "rack"
GENERATOR_VERSION = "jaal-rack-1.0.0"
STYLES = ("field", "doc")
TEMPLATES = ("trace_port", "trace_vlan", "count_vlan", "ot_breach", "spof")
MAX_ATTEMPTS = 40
TOP_U = 42


class TaskRejected(Exception):
    def __init__(self, reasons):
        super().__init__("; ".join(reasons[-3:]))
        self.reasons = reasons


# ---- shared helpers -------------------------------------------------------------------------------------------------
def port_index(scene):
    out = {}
    for d in scene["devices"]:
        for p in d["ports"]:
            out[f"{p['device']}:{p['name']}"] = p
    return out


def cable_by_id(scene, cid):
    return next(c for c in scene["cables"] if c["id"] == cid)


def cable_at(scene, port_key):
    for c in scene["cables"]:
        if port_key in (c["a"], c["b"]):
            return c
    return None


def other_end(cable, key):
    return cable["b"] if cable["a"] == key else cable["a"]


def dev_of(key):
    return key.split(":", 1)[0]


def name_of(key):
    return key.split(":", 1)[1]


def polylines(scene):
    return {c["id"]: sample_path(c["ctrl"]) for c in scene["cables"]}


def wrong_turns(scene, cid, start_key, polys=None):
    """For each crossing along the cord (in the order met when tracing from start_key): the far end you reach
    if you leave the cord there and continue on the crossing cord in the most straight-ahead direction."""
    polys = polys or polylines(scene)
    c = cable_by_id(scene, cid)
    me = polys[cid] if c["a"] == start_key else polys[cid][::-1]
    t_me = tangents(me)
    found = []
    for o in scene["cables"]:
        if o["id"] == cid:
            continue
        op = polys[o["id"]]
        t_o = tangents(op)
        for cr in find_crossings(me, op):
            forward = float(np.dot(t_me[cr.i], t_o[cr.j])) >= 0
            found.append({"at": cr.i, "other": o["id"], "end": o["b"] if forward else o["a"],
                          "angle": round(cr.angle, 1), "point": [round(cr.point[0], 1), round(cr.point[1], 1)]})
    found.sort(key=lambda f: f["at"])
    for k, f in enumerate(found, 1):
        f["crossing"] = k
    return found


def _uniq(traps, answer):
    """Drop traps equal to the answer and repeat answers (keep the first, most specific kind)."""
    seen, out = set(), []
    for t in traps:
        key = str(t["answer"]).lower()
        if key == str(answer).lower() or key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def _site_and_style(rng: StableRNG, style):
    return rng.choice(vocab.SITES), (style or rng.choice(STYLES))


def _palette(style):
    return list(vocab.PALETTE_FIELD if style == "field" else vocab.PALETTE_DOC)


def _refs(style, extra):
    base = ["catalyst48", "panel24"] if style == "field" else ["netbox", "tia606"]
    return [vocab.REFERENCES[k] for k in (extra + base)[:2]]


# ---- trace_port / trace_vlan ------------------------------------------------------------------------------------
def _trace(rng: StableRNG, difficulty, style, knob_overrides, vlan: bool):
    site, style = _site_and_style(rng, style)
    k = knobs_for(difficulty, knob_overrides)
    focus = "A" if rng.chance(0.5) else "B"
    scene = patch_field(rng, k, site, _palette(style), focus=focus, vlan_map=vlan)
    cid = scene["focus_cables"][0]
    c = cable_by_id(scene, cid)
    panel_key = c["a"] if dev_of(c["a"]).startswith("PP") else c["b"]
    switch_key = other_end(c, panel_key)
    from_panel = vlan or rng.chance(0.6)            # the VLAN question always starts at the user's jack
    start, end = (panel_key, switch_key) if from_panel else (switch_key, panel_key)
    ports = port_index(scene)
    polys = polylines(scene)
    turns = wrong_turns(scene, cid, start, polys)
    target_dev = dev_of(end)
    true_port = int(name_of(end))
    traps = []
    for t in turns:
        if dev_of(t["end"]) == target_dev:
            traps.append({"kind": "wrong_turn", "answer": int(name_of(t["end"])), "crossing": t["crossing"],
                          "other_cable": t["other"]})
    # colour matching: same-coloured cords that end near the true end on the target device
    same = []
    for o in scene["cables"]:
        if o["id"] == cid or o["color"] != c["color"]:
            continue
        for key in (o["a"], o["b"]):
            if dev_of(key) == target_dev:
                same.append((abs(ports[key]["x"] - ports[end]["x"]), int(name_of(key))))
    for _, pn in sorted(same)[:2]:
        traps.append({"kind": "same_colour_nearby", "answer": pn})
    # straight down/up: the occupied port on the target row closest to the start port's x
    occ_rows = [ports[key] for o in scene["cables"] for key in (o["a"], o["b"])
                if dev_of(key) == target_dev and ports[key]["exit"] == ports[end]["exit"]]
    plumb = min(occ_rows, key=lambda p: abs(p["x"] - ports[start]["x"]))
    traps.append({"kind": "straight_across", "answer": int(plumb["name"])})
    step = 2 if target_dev.startswith("SW") else 1
    for d_ in (-step, step):
        traps.append({"kind": "adjacent_port", "answer": true_port + d_})
    traps.append({"kind": "echo_start", "answer": int(name_of(start))})
    traps = _uniq(traps, true_port)
    if not any(t["kind"] == "wrong_turn" for t in traps):
        raise SceneRejected("the traced cord has no crossing that leads to another port on the target device")

    rack = scene["card"]["title"].split("· ")[-1] if "PORT MAP" not in scene["card"]["title"] else "R02"
    start_dev, start_port = dev_of(start), name_of(start)
    if not vlan:
        if from_panel:
            q = (f"This is the front of network rack {site} {rack}. Follow the patch cord plugged into port "
                 f"{start_port} of patch panel {start_dev}. Into which port of switch {target_dev} is the other end "
                 f"of that same cord plugged? Answer with the switch port number.")
        else:
            q = (f"This is the front of network rack {site} {rack}. Follow the patch cord plugged into port "
                 f"{start_port} of switch {start_dev} to its other end on patch panel {target_dev}. Which "
                 f"{target_dev} port is it plugged into? Answer with the patch panel port number.")
        answer, atype, qparams = true_port, "integer", {}
    else:
        vmap = scene["vlan_map"]
        answer = vlan_of(vmap, true_port)
        vtraps = []
        for t in traps:
            if t["kind"] == "echo_start":
                continue
            if 1 <= t["answer"] <= 48 and target_dev.startswith("SW"):
                vtraps.append({**t, "port": t["answer"], "answer": vlan_of(vmap, t["answer"])})
        vtraps.append({"kind": "lookup_panel_number", "answer": vlan_of(vmap, int(start_port)),
                       "port": int(start_port)})
        traps = _uniq(vtraps, answer)
        if len({t["answer"] for t in traps if t["kind"] in ("wrong_turn", "same_colour_nearby")}) < 1:
            raise SceneRejected("every likely mis-trace lands on the same VLAN as the answer")
        q = (f"A user's wall jack is wired to port {start_port} of patch panel {start_dev} in rack {site}. "
             f"Follow the patch cord in that panel port to switch {target_dev}, then use the "
             f"{target_dev} PORT MAP card on the right. Which VLAN is the user's jack on? Answer with the VLAN ID "
             f"number.")
        atype, qparams = "integer", {"switch_port": true_port}
    scene["caption"] = f"{site} · front · " + ("photo-illustration" if style == "field" else "DCIM export")
    question = {"text": q, "answer": answer, "answer_type": atype, "start": start, "end": end,
                "focus_cables": [cid], "params": qparams}
    stats = {"crossings_on_path": len(turns), "same_colour_crossings":
             sum(1 for t in turns if cable_by_id(scene, t["other"])["color"] == c["color"])}
    return scene, style, site, question, traps, stats, _refs(style, [])


# ---- count_vlan -------------------------------------------------------------------------------------------------------
def _count_vlan(rng: StableRNG, difficulty, style, knob_overrides):
    site, style = _site_and_style(rng, style)
    k = knobs_for(difficulty, knob_overrides)
    # fewer cords than a trace task: every one of them has to be followed
    k.n_main = max(6, int(k.n_main * 0.75))
    focus = "A" if rng.chance(0.5) else "B"
    scene = patch_field(rng, k, site, _palette(style), focus=focus, vlan_map=True, n_focus=1)
    vmap = scene["vlan_map"]
    panel = "PP-A" if focus == "A" else "PP-B"
    links = [c for c in scene["cables"] if dev_of(c["a"]) == panel or dev_of(c["b"]) == panel]
    sw_ports = []
    for c in links:
        pk = c["a"] if dev_of(c["a"]) == panel else c["b"]
        sw_ports.append((int(name_of(pk)), int(name_of(other_end(c, pk)))))
    counts = {}
    for _, sp in sw_ports:
        v = vlan_of(vmap, sp)
        counts[v] = counts.get(v, 0) + 1
    names = {r["vlan"]: r["name"] for r in vmap}
    cands = []
    for v, n in sorted(counts.items()):
        lookup_wrong = sum(1 for pp, _ in sw_ports if vlan_of(vmap, pp) == v)   # numbers read off the panel
        if 2 <= n <= 6 and n != lookup_wrong and n != len(links):
            cands.append((v, n, lookup_wrong))
    if not cands:
        raise SceneRejected("no VLAN gives a count that separates tracing from shortcuts")
    v, n, lookup_wrong = rng.choice(cands)
    traps = _uniq([{"kind": "lookup_panel_number", "answer": lookup_wrong},
                   {"kind": "count_all_cords", "answer": len(links)},
                   {"kind": "off_by_one", "answer": n - 1}, {"kind": "off_by_one", "answer": n + 1}], n)
    q = (f"Audit question for rack {site}: how many of the patch cords plugged into patch panel {panel} end in a "
         f"switch port that the SW-ACC-01 PORT MAP card assigns to VLAN {v} ({names[v]})? Follow each cord to the "
         f"switch to find out. Answer with a whole number.")
    scene["caption"] = f"{site} · front · " + ("photo-illustration" if style == "field" else "DCIM export")
    question = {"text": q, "answer": n, "answer_type": "integer", "focus_cables": [c["id"] for c in links],
                "params": {"panel": panel, "vlan": v}}
    stats = {"cords_to_follow": len(links)}
    return scene, style, site, question, traps, stats, _refs(style, [])


# ---- ot_breach ----------------------------------------------------------------------------------------------------
def _ot_breach(rng: StableRNG, difficulty, style, knob_overrides):
    site, style = _site_and_style(rng, style)
    k = knobs_for(difficulty, knob_overrides)
    scene = ot_zone(rng, k, site, _palette(style))
    zones = {d["id"]: d.get("zone") for d in scene["devices"]}
    breach = cable_by_id(scene, scene["breach_cable"])
    ot_key = breach["a"] if dev_of(breach["a"]) == "SW-OT-01" else breach["b"]
    answer = int(name_of(ot_key))
    # check: exactly one OT-switch cord reaches an IT device
    bad = [c for c in scene["cables"] if "SW-OT-01" in (dev_of(c["a"]), dev_of(c["b"]))
           and zones.get(dev_of(other_end(c, c["a"] if dev_of(c["a"]) == "SW-OT-01" else c["b"]))) == "IT"]
    if len(bad) != 1:
        raise SceneRejected("breach is not unique")
    polys = polylines(scene)
    it_key = other_end(breach, ot_key)
    traps = []
    # tracing upward from the IT device: a wrong turn reaches another switch port
    for t in wrong_turns(scene, breach["id"], it_key, polys):
        if dev_of(t["end"]) == "SW-OT-01":
            traps.append({"kind": "wrong_turn", "answer": int(name_of(t["end"])), "crossing": t["crossing"],
                          "other_cable": t["other"]})
    ports = port_index(scene)
    ot_used = [c for c in scene["cables"] if "SW-OT-01" in (dev_of(c["a"]), dev_of(c["b"]))]
    used_keys = [c["a"] if dev_of(c["a"]) == "SW-OT-01" else c["b"] for c in ot_used]
    plumb = min(used_keys, key=lambda kk: abs(ports[kk]["x"] - ports[it_key]["x"]))
    traps.append({"kind": "straight_across", "answer": int(name_of(plumb))})
    for kk in used_keys:
        traps.append({"kind": "other_ot_port", "answer": int(name_of(kk))})
    traps = _uniq(traps, answer)
    q = (f"Zone policy for rack {site}: switch SW-OT-01 (red OT tag) may only be cabled to devices with a red OT "
         f"tag. Exactly one cord plugged into SW-OT-01 leads to a device with a blue IT tag. Into which SW-OT-01 "
         f"port is that cord plugged? Answer with the port number.")
    scene["caption"] = f"{site} · front · " + ("photo-illustration" if style == "field" else "DCIM export")
    question = {"text": q, "answer": answer, "answer_type": "integer", "focus_cables": [c["id"] for c in ot_used],
                "params": {"breach_cable": breach["id"]}}
    stats = {"cords_to_follow": len(ot_used)}
    return scene, style, site, question, traps, stats, [vocab.REFERENCES["iec62443"],
                                                         vocab.REFERENCES["netbox" if style == "doc" else "tia606"]]


# ---- spof ---------------------------------------------------------------------------------------------------------
def _spof(rng: StableRNG, difficulty, style, knob_overrides):
    site, style = _site_and_style(rng, style)
    k = knobs_for(difficulty, knob_overrides)
    scene = dual_homed(rng, k, site, _palette(style))
    failed = scene["spof_switch"]
    servers = [d["id"] for d in scene["devices"] if d["kind"] == "server"]
    lost = []
    for s in servers:
        dests = [dev_of(other_end(c, c["a"] if dev_of(c["a"]) == s else c["b"])) for c in scene["cables"]
                 if s in (dev_of(c["a"]), dev_of(c["b"]))]
        if dests and all(d == failed for d in dests):
            lost.append(s)
    if lost != [scene["spof_server"]]:
        raise SceneRejected("single point of failure is not unique")
    answer = lost[0]
    polys = polylines(scene)
    traps = []
    for c in scene["cables"]:
        if answer not in (dev_of(c["a"]), dev_of(c["b"])):
            continue
        srv_key = c["a"] if dev_of(c["a"]) == answer else c["b"]
        for t in wrong_turns(scene, c["id"], other_end(c, srv_key), polys):
            if dev_of(t["end"]) in servers:
                traps.append({"kind": "wrong_turn", "answer": dev_of(t["end"]), "crossing": t["crossing"],
                              "other_cable": t["other"]})
    for s in servers:
        traps.append({"kind": "other_server", "answer": s})
    traps = _uniq(traps, answer)
    q = (f"Rear view of rack {site} R04. Design rule: each server's two network ports (eth0 and eth1) must be "
         f"cabled to two different switches. If switch {failed} fails, exactly one server loses all of its "
         f"network links. Which server is it? Answer with the server name exactly as printed on its label.")
    scene["caption"] = f"{site} · rear · " + ("photo-illustration" if style == "field" else "DCIM export")
    question = {"text": q, "answer": answer, "answer_type": "label",
                "focus_cables": [c["id"] for c in scene["cables"]], "params": {"failed_switch": failed}}
    stats = {"cords_to_follow": len(scene["cables"])}
    return scene, style, site, question, traps, stats, [vocab.REFERENCES["dual_homing"],
                                                         vocab.REFERENCES["netbox" if style == "doc" else "tia606"]]


BUILDERS = {
    "trace_port": lambda r, d, s, o: _trace(r, d, s, o, vlan=False),
    "trace_vlan": lambda r, d, s, o: _trace(r, d, s, o, vlan=True),
    "count_vlan": _count_vlan,
    "ot_breach": _ot_breach,
    "spof": _spof,
}


def make_task_data(template: str, seed: int, difficulty: int, style: str | None = None,
                   knob_overrides: dict | None = None) -> dict:
    """The full structured data of one task: scene, question, reference answer, traps. Deterministic in
    (template, seed, difficulty, style, knob_overrides)."""
    if template not in BUILDERS:
        raise KeyError(f"unknown template {template!r}; choose from {', '.join(TEMPLATES)}")
    base = StableRNG(derive_seed("jaal", FAMILY, template, int(difficulty), int(seed), style or "auto",
                                 sorted((knob_overrides or {}).items())))
    reasons = []
    for attempt in range(MAX_ATTEMPTS):
        rng = base.child("attempt", attempt)
        try:
            scene, style_, site, question, traps, stats, refs = BUILDERS[template](rng, int(difficulty), style,
                                                                                    knob_overrides)
        except SceneRejected as e:
            reasons.append(f"attempt {attempt}: {e}")
            continue
        scene["top_u"] = TOP_U
        return {
            "family": FAMILY, "template": template, "difficulty": int(difficulty), "seed": int(seed),
            "style": style_, "site": site, "generator_version": GENERATOR_VERSION,
            "knobs": dict(knobs_for(difficulty, knob_overrides).__dict__),
            "attempt": attempt, "rejected_attempts": reasons,
            "scene": scene, "question": question, "traps": traps, "stats": stats, "references": refs,
        }
    raise TaskRejected(reasons)


def solution_cables(data: dict) -> list[str]:
    """The cords that carry the answer, for the solution overlay (hand check and demo)."""
    t, q, scene = data["template"], data["question"], data["scene"]
    if t in ("trace_port", "trace_vlan"):
        return list(q["focus_cables"])
    if t == "ot_breach":
        return [q["params"]["breach_cable"]]
    if t == "spof":
        return [c["id"] for c in scene["cables"] if q["answer"] in (dev_of(c["a"]), dev_of(c["b"]))]
    if t == "count_vlan":
        panel, v = q["params"]["panel"], int(q["params"]["vlan"])
        out = []
        for c in scene["cables"]:
            if panel in (dev_of(c["a"]), dev_of(c["b"])):
                sw = c["b"] if dev_of(c["a"]) == panel else c["a"]
                if vlan_of(scene["card"]["vlan_rows"], int(name_of(sw))) == v:
                    out.append(c["id"])
        return out
    return []
