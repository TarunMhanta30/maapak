"""Scene recipes: which devices sit in the rack and which ports are cabled to which.

A recipe returns a complete scene dict (devices, cables with their exact paths and colours, and the
facts a question needs). Everything is drawn from one StableRNG, so the same seed gives the same scene.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ...geometry import find_crossings
from ...rng import StableRNG
from . import vocab
from .layout import (CARD_X, FACE, INNER, NAME_FONT, RACK_TOP, U, Device, appliance, device_dict, filler,
                     patch_panel, server, switch24, switch48)
from .router import RouteRules, Router, label_obstacles


class SceneRejected(Exception):
    """The seed could not produce a fair scene; the reason is logged and the next attempt is tried."""


@dataclass
class Knobs:
    """Difficulty knobs. Each is a number you can sweep; levels 1-3 are presets."""
    n_main: int            # cables in the band the question is about
    n_other: int           # cables in the other band(s): distractors
    n_colors: int          # distinct cable colours in the scene (fewer = colour cannot identify a cable)
    same_color: float      # share of cables near the traced one that get its colour
    slack: float           # extra cable length (bigger = wider S-bends)
    wander: float          # sideways bulge of the bends
    via_prob: float        # chance of an extra bend (S-loop) in a cable
    min_dx: float          # minimum sideways distance travelled by the traced cable(s)
    tries: int = 60


LEVELS = {
    1: Knobs(n_main=8, n_other=6, n_colors=5, same_color=0.25, slack=0.25, wander=0.10, via_prob=0.0, min_dx=180),
    2: Knobs(n_main=12, n_other=9, n_colors=4, same_color=0.5, slack=0.45, wander=0.18, via_prob=0.25, min_dx=300),
    3: Knobs(n_main=16, n_other=11, n_colors=3, same_color=0.75, slack=0.65, wander=0.26, via_prob=0.45,
             min_dx=420),
}


def knobs_for(difficulty: int, overrides: dict | None = None) -> Knobs:
    k = Knobs(**LEVELS[int(difficulty)].__dict__)
    for key, val in (overrides or {}).items():
        setattr(k, key, type(getattr(k, key))(val))
    return k


# ---- helpers -----------------------------------------------------------------------------------------------------
def _name_box(d: Device):
    """Where the label-maker tape with the device name sits (an obstacle for cables)."""
    w = 0.70 * NAME_FONT * max(len(d.name), 6) + 20
    cy = (d.y0 + d.y1) / 2 if d.height_u == 1 else d.y0 + U / 2
    x0 = d.x0 + 30 if d.kind not in ("appliance", "ot_switch_half", "switch_half") else d.x0 + 8
    d.meta["name_box"] = [round(x0, 2), round(cy - 13, 2), round(x0 + w, 2), round(cy + 13, 2)]
    return d


def _route_pairs(router: Router, pairs, rng: StableRNG, knobs: Knobs, prefix: str, start_idx: int,
                 dest_pool=None, max_dest_tries: int = 5):
    """Route (a, b) pairs; when a pair cannot be routed fairly, try other free destinations."""
    placed = []
    idx = start_idx
    pool = list(dest_pool) if dest_pool else []
    for a, b in pairs:
        cand = [b] + ([p for p in pool if p.key != b.key] if pool else [])
        ok = None
        for bb in cand[:max_dest_tries]:
            cid = f"{prefix}{idx:02d}"
            ok = router.place(cid, a, bb, rng, knobs.tries, knobs.slack, knobs.wander, knobs.via_prob)
            if ok is not None:
                if pool:
                    pool = [p for p in pool if p.key != bb.key]
                break
        if ok is not None:
            placed.append(ok)
            idx += 1
    return placed, idx


def _assign_colors(rng: StableRNG, placed, focus_ids, palette_names, knobs: Knobs):
    """Colours: the cables near the focus cable(s) are biased to the focus colour, so colour alone never
    identifies a cable at the hard levels."""
    names = rng.sample(palette_names, knobs.n_colors)
    colors = {}
    focus_color = names[0]
    focus_polys = [p.poly for p in placed if p.cid in focus_ids]
    for p in placed:
        if p.cid in focus_ids:
            colors[p.cid] = focus_color
            continue
        near = False
        for fp in focus_polys:
            if find_crossings(p.poly, fp):
                near = True
                break
        if near and rng.chance(knobs.same_color):
            colors[p.cid] = focus_color
        else:
            colors[p.cid] = rng.choice(names)
    return colors, focus_color


def _cables_out(placed, colors, rng: StableRNG):
    """Cable dicts in a random drawing order (z): later cables are drawn on top."""
    order = list(range(len(placed)))
    rng.shuffle(order)
    out = []
    for z, i in enumerate(order):
        p = placed[i]
        out.append({"id": p.cid, "a": p.a.key, "b": p.b.key, "color": colors[p.cid], "z": z, "ctrl": p.ctrl})
    out.sort(key=lambda c: c["id"])
    return out


def _scene(devices, cables, extra, router: Router, card: dict):
    return {
        "devices": [device_dict(d) for d in devices],
        "cables": cables,
        "card": card,
        "router": {"rules": router.rules.__dict__, "rejections": dict(sorted(router.rejections.items()))},
        **extra,
    }


# ---- recipe 1: patch field (patch panel above, 48-port switch, patch panel below) ---------------------------------
def patch_field(rng: StableRNG, knobs: Knobs, site: str, palette_names, *, focus: str = "A", n_focus: int = 1,
                min_dx: float | None = None, vlan_map: bool = False):
    """PP-A (U1) cables down into the switch's top row (odd ports); the switch's bottom row (even ports)
    cables down into PP-B (U7). One band is the question's band, the other holds distractors."""
    wing_a, wing_b = rng.sample(vocab.WINGS, 2)
    floor = site.split("-")[-1]
    pp_a = _name_box(patch_panel("PP-A", 1, "down", "PP-A", f"{floor} {wing_a} WING\nJACKS {floor[0]}{wing_a[0]}-101–124"))
    mgr1 = filler("HCM-1", "manager", 2)
    sw = _name_box(switch48("SW-ACC-01", 4, "SW-ACC-01", "48×1G PoE+\n4×10G SFP+"))
    mgr2 = filler("HCM-2", "manager", 6)
    pp_b = _name_box(patch_panel("PP-B", 7, "up", "PP-B", f"{floor} {wing_b} WING\nJACKS {floor[0]}{wing_b[0]}-101–124"))
    tail = [filler("FW-EDGE-01", "firewall", 8, 1, "FW-EDGE-01"), filler("UPS-01", "ups", 9, 2, "UPS-01")]
    for t in tail:
        _name_box(t)
    devices = [pp_a, mgr1, sw, mgr2, pp_b] + tail

    odd = [p for p in sw.ports if p.number % 2 == 1]
    even = [p for p in sw.ports if p.number % 2 == 0]
    bands = {"A": (pp_a.ports, odd), "B": (pp_b.ports, even)}
    main_src, main_dst = bands[focus]
    other_src, other_dst = bands["B" if focus == "A" else "A"]

    n_main, n_other = knobs.n_main, knobs.n_other
    srcs = rng.sample(main_src, n_main)
    dsts = rng.sample(main_dst, n_main)
    o_srcs = rng.sample(other_src, n_other)
    o_dsts = rng.sample(other_dst, n_other)
    occupied = srcs + dsts + o_srcs + o_dsts
    router = Router(RouteRules(), occupied, label_obstacles(devices) + [_card_box()])

    # focus cable(s) first: long sideways runs, so they cross many others
    need_dx = knobs.min_dx if min_dx is None else min_dx
    focus_pairs = []
    free_dst = list(dsts)
    for k in range(n_focus):
        a = srcs[k]
        far = [d for d in free_dst if abs(d.x - a.x) >= need_dx]
        if not far:
            raise SceneRejected("no far destination for the focus cable")
        b = rng.choice(far)
        free_dst.remove(b)
        focus_pairs.append((a, b))
    placed, idx = _route_pairs(router, focus_pairs, rng, knobs, "C", 1)
    if len(placed) < n_focus:
        raise SceneRejected("focus cable could not be routed fairly")
    focus_ids = [p.cid for p in placed]

    rest_src = srcs[n_focus:]
    rng.shuffle(free_dst)
    more, idx = _route_pairs(router, list(zip(rest_src, free_dst)), rng, knobs, "C", idx, dest_pool=free_dst)
    placed += more
    other, idx = _route_pairs(router, list(zip(o_srcs, o_dsts)), rng, knobs, "C", idx, dest_pool=o_dsts)
    placed += other
    if len(placed) < max(4, int(0.7 * (n_main + n_other))):
        raise SceneRejected(f"only {len(placed)} of {n_main + n_other} cables could be routed fairly")

    colors, focus_color = _assign_colors(rng, placed, focus_ids, palette_names, knobs)
    cables = _cables_out(placed, colors, rng)
    card = {"title": f"RACK {site} · R02", "lines": ["Patch field audit", "Cables: unlabeled (2019 move)"]}
    extra = {"recipe": "patch_field", "focus_band": focus, "focus_cables": focus_ids}
    if vlan_map:
        card, extra["vlan_map"] = _vlan_card(rng, site)
    return _scene(devices, cables, extra, router, card)


def _card_box():
    return (CARD_X[0], RACK_TOP, CARD_X[1], RACK_TOP + 10 * U)


def _vlan_card(rng: StableRNG, site: str):
    """Port map card: switch ports in blocks of four, each block assigned a VLAN (as printed)."""
    vl = rng.sample(vocab.VLANS, 5)
    blocks = []
    for b in range(12):
        lo, hi = 4 * b + 1, 4 * b + 4
        v = rng.choice(vl)
        blocks.append({"ports": [lo, hi], "vlan": v[0], "name": v[1]})
    # merge equal neighbours so the card reads like a real port map
    merged = []
    for blk in blocks:
        if merged and merged[-1]["vlan"] == blk["vlan"]:
            merged[-1]["ports"][1] = blk["ports"][1]
        else:
            merged.append({"ports": list(blk["ports"]), "vlan": blk["vlan"], "name": blk["name"]})
    card = {"title": "SW-ACC-01 PORT MAP", "lines": [], "vlan_rows": merged,
            "footer": f"{site} · access VLANs · rev 7"}
    return card, merged


def vlan_of(vlan_map, port_number: int) -> int:
    for row in vlan_map:
        if row["ports"][0] <= port_number <= row["ports"][1]:
            return int(row["vlan"])
    raise KeyError(port_number)


# ---- recipe 2: OT/IT zone rack ---------------------------------------------------------------------------------
def ot_zone(rng: StableRNG, knobs: Knobs, site: str, palette_names):
    """An OT switch and an IT switch side by side; a shelf of OT and IT appliances below. Exactly one
    cable from the OT switch reaches an IT appliance (the segmentation breach)."""
    left, right = (FACE[0], 668.0), (672.0, FACE[1])
    ot = _name_box(switch24("SW-OT-01", 2, "down", "SW-OT-01", "OT · PLANT FLOOR", x0=left[0], x1=left[1],
                            n_ports=12, first_x=252.0, pitch=31.0, kind="switch_half", zone="OT"))
    it = _name_box(switch24("SW-IT-03", 2, "down", "SW-IT-03", "IT · OFFICE", x0=right[0], x1=right[1],
                            n_ports=12, first_x=822.0, pitch=30.0, kind="switch_half", zone="IT"))
    fw = _name_box(filler("FW-OT-01", "firewall", 1, 1, "FW-OT-01"))
    mgr = filler("HCM-1", "manager", 3)
    # shelf of six half-width-ish appliances (three per side, mixed zones)
    n_ot = 3 + (1 if knobs.n_main >= 12 else 0)
    ot_names = rng.sample(vocab.OT_DEVICES, n_ot)
    it_names = rng.sample(vocab.IT_DEVICES, 6 - n_ot)
    boxes = [(n, d, "OT") for n, d in ot_names] + [(n, d, "IT") for n, d in it_names]
    rng.shuffle(boxes)
    # make sure the OT and IT boxes are interleaved, not grouped (the breach must need tracing)
    shelf = []
    xw = (INNER[1] - INNER[0] - 5 * 8) / 6
    for i, (nm, desc, zone) in enumerate(boxes):
        x0 = INNER[0] + i * (xw + 8)
        n_ports = 3
        ports = [str(k + 1) for k in range(n_ports)]
        dv = appliance(nm, 7, x0, x0 + xw, nm, ports, "up", zone=zone)
        shelf.append(_name_box_app(dv))
    devices = [fw, ot, it, mgr] + shelf + [filler("SHELF-1", "shelf", 8), filler("UPS-01", "ups", 9, 2, "UPS-01")]
    _name_box(devices[-1])

    ot_dev = [d for d in shelf if d.zone == "OT"]
    it_dev = [d for d in shelf if d.zone == "IT"]
    n_ot_links = min(len(ot.ports), max(4, knobs.n_main // 2))
    ot_ports = rng.sample(ot.ports, n_ot_links)
    it_ports = rng.sample(it.ports, min(len(it.ports), max(3, knobs.n_other // 2)))
    ot_targets = [p for d in ot_dev for p in d.ports]
    it_targets = [p for d in it_dev for p in d.ports]
    rng.shuffle(ot_targets)
    rng.shuffle(it_targets)
    breach_dst = it_targets.pop()
    breach_src = ot_ports[0]
    if abs(breach_dst.x - breach_src.x) < 0.5 * knobs.min_dx:
        raise SceneRejected("breach cable too short")
    pairs_ot = [(p, ot_targets.pop()) for p in ot_ports[1:]] if len(ot_targets) >= len(ot_ports) - 1 else None
    if pairs_ot is None:
        raise SceneRejected("not enough OT ports")
    n_it = min(len(it_ports), len(it_targets))
    pairs_it = list(zip(it_ports[:n_it], it_targets[:n_it]))
    occupied = [breach_src, breach_dst] + [p for pr in pairs_ot + pairs_it for p in pr]
    router = Router(RouteRules(), occupied, label_obstacles(devices) + [_card_box()] + _zone_tag_boxes(devices))
    placed, idx = _route_pairs(router, [(breach_src, breach_dst)], rng, knobs, "C", 1)
    if not placed:
        raise SceneRejected("breach cable could not be routed fairly")
    rest = pairs_ot + pairs_it
    order = list(range(len(rest)))
    rng.shuffle(order)
    more, idx = _route_pairs(router, [rest[i] for i in order], rng, knobs, "C", idx)
    placed += more
    ot_links = [p for p in placed if p.a.device == "SW-OT-01"]
    if len(ot_links) < 4:
        raise SceneRejected("too few OT links")
    colors, _ = _assign_colors(rng, placed, [placed[0].cid], palette_names, knobs)
    cables = _cables_out(placed, colors, rng)
    card = {"title": f"RACK {site} · R01", "lines": ["Zone policy (IEC 62443):", "OT switch → OT devices only",
                                                    "Red tag = OT · Blue tag = IT"]}
    return _scene(devices, cables, {"recipe": "ot_zone", "breach_cable": placed[0].cid}, router, card)


def _name_box_app(d: Device):
    w = 0.70 * (NAME_FONT - 2) * max(len(d.name), 6) + 14
    x0 = d.x0 + 8
    y = d.y0 + 77
    d.meta["name_box"] = [round(x0, 2), round(y - 11, 2), round(x0 + w, 2), round(y + 11, 2)]
    return d


def _zone_tag_boxes(devices):
    """Zone tags: top-right on a switch (its port numbers are below the tag), bottom-right on a shelf box."""
    out = []
    for d in devices:
        if d.zone:
            if d.kind == "appliance":
                box = (d.x1 - 50, d.y0 + 67, d.x1 - 8, d.y0 + 87)
            else:
                box = (d.x1 - 50, d.y0 + 6, d.x1 - 8, d.y0 + 26)
            out.append(box)
            d.meta["zone_box"] = [round(v, 2) for v in box]
    return out


# ---- recipe 3: dual-homed servers (rear view) -------------------------------------------------------------------
def dual_homed(rng: StableRNG, knobs: Knobs, site: str, palette_names):
    """Rear view: switch A on top, a stack of servers (different models, so the NICs sit in different places),
    switch B at the bottom. Each server's eth0/eth1 should go to different switches; exactly one server has
    both NICs on the same switch (the single point of failure)."""
    n_srv = 3 if knobs.n_main < 12 else 4
    names = rng.sample(vocab.SERVER_NAMES, n_srv)
    slots = rng.sample([330.0, 470.0, 610.0, 750.0, 890.0], n_srv)
    spof_i = rng.randint(0, n_srv - 1)
    spof_switch = rng.choice(["SW-ACC-01", "SW-ACC-02"])
    plan = []      # per server: destination switch of eth0, eth1
    for i in range(n_srv):
        if i == spof_i:
            plan.append((spof_switch, spof_switch))
        else:
            plan.append(("SW-ACC-01", "SW-ACC-02") if rng.chance(0.5) else ("SW-ACC-02", "SW-ACC-01"))
    sw_a = _name_box(switch24("SW-ACC-01", 1, "down", "SW-ACC-01", "24×1G · A-side", n_ports=24))
    mgr_a = filler("HCM-1", "manager", 2)
    servers = []
    for i, nm in enumerate(names):
        ex = tuple("up" if dst == "SW-ACC-01" else "down" for dst in plan[i])
        servers.append(_name_box(server(nm, 3 + i, nm, nic_x=slots[i], exits=ex)))
    u_b = 3 + n_srv + 1
    mgr_b = filler("HCM-2", "manager", u_b - 1)
    sw_b = _name_box(switch24("SW-ACC-02", u_b, "up", "SW-ACC-02", "24×1G · B-side", n_ports=24))
    devices = [sw_a, mgr_a] + servers + [mgr_b, sw_b]
    if u_b < 10:
        devices.append(_name_box(filler("UPS-01", "ups", u_b + 1, 10 - u_b, "UPS-01")))
    # each NIC goes to a free switch port within a plausible sideways reach (a cord dropping 1-4 U does
    # not cross the whole rack); if a fair route cannot be found, the next port in reach is tried
    free = {"SW-ACC-01": list(sw_a.ports), "SW-ACC-02": list(sw_b.ports)}
    nics = []
    for s_, (d0, d1) in zip(servers, plan):
        nics += [(s_.port("eth0"), d0), (s_.port("eth1"), d1)]
    occupied = [src for src, _ in nics]
    router = Router(RouteRules(), occupied, label_obstacles(devices) + [_card_box()])
    soft = Knobs(**{**knobs.__dict__, "slack": max(knobs.slack, 0.8), "wander": min(knobs.wander, 0.08),
                    "via_prob": 0.0, "tries": 60})
    order = list(range(len(nics)))
    rng.shuffle(order)
    placed = []
    for n_i, i in enumerate(order):
        src, dst = nics[i]
        dy = abs(free[dst][0].y - src.y)
        reach = [p for p in free[dst] if 40 <= abs(p.x - src.x) <= 0.55 * dy + 160]
        rng.shuffle(reach)
        got = None
        for cand in reach[:8]:
            router.occupied = occupied + [cand] + [pp.b for pp in placed]
            got = router.place(f"C{n_i + 1:02d}", src, cand, rng, soft.tries, soft.slack, soft.wander, 0.0)
            if got is not None:
                free[dst].remove(cand)
                break
        if got is None:
            raise SceneRejected("a server link could not be routed fairly")
        placed.append(got)
    placed.sort(key=lambda p: p.cid)
    spof = servers[spof_i]
    spof_ids = [p.cid for p in placed if p.a.device == spof.id]
    colors, _ = _assign_colors(rng, placed, spof_ids, palette_names, knobs)
    cables = _cables_out(placed, colors, rng)
    card = {"title": f"RACK {site} · R04 REAR", "lines": ["Design rule:", "eth0 and eth1 of each server",
                                                         "go to different switches"]}
    return _scene(devices, cables, {"recipe": "dual_homed", "spof_server": spof.id, "spof_switch": spof_switch},
                  router, card)


def crossings_of(scene: dict, cid: str):
    """All crossings of one cable with the others (index along the cable, point, angle, other cable)."""
    from ...geometry import sample_path  # local import keeps module import light
    polys = {c["id"]: sample_path(c["ctrl"]) for c in scene["cables"]}
    me = polys[cid]
    out = []
    for oid, op in polys.items():
        if oid == cid:
            continue
        for cr in find_crossings(me, op):
            out.append({"other": oid, "i": cr.i, "j": cr.j, "point": cr.point, "angle": cr.angle})
    out.sort(key=lambda d: d["i"])
    return out, polys


def np_point(p):
    return np.asarray(p, float)
