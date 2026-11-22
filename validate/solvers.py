"""Independent re-computation of reference answers.

Written separately from the generator (gen/families/rack/templates.py) and sharing none of its code.
``answer_from_links`` takes a plain list of connections (port key pairs) plus the printed layout facts
(devices, zones, the port-map card) and computes the answer. It is called twice per task:
  1. with the connections stored in the data JSON  -> must equal the reference answer
  2. with the connections a pixel tracer recovered from the PNG alone -> must equal it as well
"""
from __future__ import annotations

from collections import defaultdict


class Unsolvable(Exception):
    pass


def _dev(key: str) -> str:
    return key.split(":", 1)[0]


def _port(key: str) -> str:
    return key.split(":")[-1]


def links_from_data(data: dict) -> list[tuple[str, str]]:
    return [(c["a"], c["b"]) for c in data["scene"]["cables"]]


def _far(links, key):
    hits = [b if a == key else a for a, b in links if key in (a, b)]
    if len(hits) != 1:
        raise Unsolvable(f"{key} has {len(hits)} cords")
    return hits[0]


def _vlan(rows, port_no: int) -> int:
    hits = [r["vlan"] for r in rows if r["ports"][0] <= port_no <= r["ports"][1]]
    if len(hits) != 1:
        raise Unsolvable(f"port {port_no} is in {len(hits)} port-map rows")
    return int(hits[0])


def answer_from_links(data: dict, links: list[tuple[str, str]]):
    q = data["question"]
    t = data["template"]
    scene = data["scene"]
    if t == "trace_port":
        return int(_port(_far(links, q["start"])))
    if t == "trace_vlan":
        far = _far(links, q["start"])
        if _dev(far) != "SW-ACC-01":
            raise Unsolvable("trace did not reach the switch")
        return _vlan(scene["card"]["vlan_rows"], int(_port(far)))
    if t == "count_vlan":
        panel, vlan = q["params"]["panel"], int(q["params"]["vlan"])
        n = 0
        for a, b in links:
            if _dev(a) == panel or _dev(b) == panel:
                sw = b if _dev(a) == panel else a
                if _dev(sw) == "SW-ACC-01" and _vlan(scene["card"]["vlan_rows"], int(_port(sw))) == vlan:
                    n += 1
        return n
    if t == "ot_breach":
        zone = {d["id"]: d.get("zone") for d in scene["devices"]}
        bad = []
        for a, b in links:
            for mine, other in ((a, b), (b, a)):
                if _dev(mine) == "SW-OT-01" and zone.get(_dev(other)) == "IT":
                    bad.append(int(_port(mine)))
        if len(bad) != 1:
            raise Unsolvable(f"{len(bad)} OT-to-IT cords")
        return bad[0]
    if t == "spof":
        failed = q["params"]["failed_switch"]
        servers = [d["id"] for d in scene["devices"] if d["kind"] == "server"]
        reach = defaultdict(set)
        for a, b in links:
            for mine, other in ((a, b), (b, a)):
                if _dev(mine) in servers:
                    reach[_dev(mine)].add(_dev(other))
        lost = [s for s in servers if reach[s] and reach[s] <= {failed}]
        if len(lost) != 1:
            raise Unsolvable(f"{len(lost)} servers lose every link")
        return lost[0]
    raise Unsolvable(f"unknown template {t}")


def uniqueness(data: dict) -> tuple[bool, str]:
    """Is the answer unique under the question's own wording?"""
    t = data["template"]
    links = links_from_data(data)
    try:
        if t in ("trace_port", "trace_vlan"):
            n = sum(1 for a, b in links if data["question"]["start"] in (a, b))
            return n == 1, f"{n} cord(s) in the start port"
        answer_from_links(data, links)   # raises when ot_breach/spof are not unique
        return True, "unique by construction and re-checked"
    except Unsolvable as e:
        return False, str(e)


def shortcut_predictions(data: dict) -> dict:
    """Answers that simple non-tracing strategies would give; none may equal the reference answer."""
    t, q, scene = data["template"], data["question"], data["scene"]
    ports = {f"{p['device']}:{p['name']}": p for d in scene["devices"] for p in d["ports"]}
    links = links_from_data(data)
    used = {k for ab in links for k in ab}
    out = {}
    if t in ("trace_port", "trace_vlan"):
        start = ports[q["start"]]
        end_dev = _dev(_far(links, q["start"]))
        end_exit = ports[_far(links, q["start"])]["exit"]
        row = [p for k, p in ports.items() if k in used and p["device"] == end_dev and p["exit"] == end_exit]
        plumb = min(row, key=lambda p: abs(p["x"] - start["x"]))
        guess = int(plumb["name"])
        out["straight_across"] = guess if t == "trace_port" else _vlan(scene["card"]["vlan_rows"], guess)
        if t == "trace_vlan":
            out["lookup_panel_number"] = _vlan(scene["card"]["vlan_rows"], int(start["name"]))
    if t == "count_vlan":
        panel, vlan = q["params"]["panel"], int(q["params"]["vlan"])
        rows = scene["card"]["vlan_rows"]
        mine = [a if _dev(a) == panel else b for a, b in links if panel in (_dev(a), _dev(b))]
        out["count_all_cords"] = len(mine)
        out["lookup_panel_number"] = sum(1 for k in mine if _vlan(rows, int(_port(k))) == vlan)
    if t == "ot_breach":
        # "the OT cord that hangs straight down into an IT box": OT port closest in x to an IT appliance
        it_boxes = [d for d in scene["devices"] if d["kind"] == "appliance" and d.get("zone") == "IT"]
        ot_ports = [ports[k] for k in used if _dev(k) == "SW-OT-01"]
        if it_boxes and ot_ports:
            best = min(((abs(p["x"] - (b["x0"] + b["x1"]) / 2), int(p["name"])) for p in ot_ports for b in it_boxes))
            out["straight_across"] = best[1]
    return out


def _zone(scene, dev):
    for d in scene["devices"]:
        if d["id"] == dev:
            return d.get("zone")
    return None
