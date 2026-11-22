"""Rack layout: devices at real 19-inch proportions, their ports, labels and cable exit directions.

All coordinates are image pixels (origin top-left, y down). 1U = 100 px, so a 19-inch faceplate
(482.6 mm, 10.86 U) is about 1086 px wide, the same ratio as real equipment.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from ...geometry import r2

W, H = 1600, 1152
U = 100                     # pixels per rack unit
RACK_TOP = 70               # y of the first visible U
RAIL_L = (60, 100)          # left rail x-range
RAIL_R = (1196, 1236)       # right rail x-range
FACE = (96, 1240)           # faceplate x-range (ears overlap the rails)
INNER = (122, 1214)         # usable faceplate area (inside the ears)
CARD_X = (1268, 1584)       # right-hand info card area
VISIBLE_U = 10

PORT_W, PORT_H = 26, 20     # RJ45 jack opening
BOOT_LEN = 34               # plug + strain-relief boot, measured from the port centre
LABEL_FONT = 14             # px, port numbers
NAME_FONT = 16              # px, device labels

EXIT = {"down": (0.0, 1.0), "up": (0.0, -1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0)}


@dataclass
class Port:
    device: str
    name: str                    # as printed: "7", "eth0", "WAN"
    number: int | None           # numeric port id when the label is a number
    x: float
    y: float
    exit: str                    # direction a plugged cable leaves the port
    label_box: tuple[float, float, float, float]   # x0, y0, x1, y1 of the printed label
    kind: str = "rj45"

    @property
    def key(self) -> str:
        return f"{self.device}:{self.name}"


@dataclass
class Device:
    id: str                      # e.g. "PP-A"
    kind: str                    # patch24, switch48, switch24, ot_switch, appliance, server, manager, blank, shelf
    u: int                       # first rack unit (1 = top of the visible window)
    height_u: int
    x0: float
    x1: float
    name: str                    # printed on the label tape
    subtitle: str = ""
    zone: str | None = None      # "IT" / "OT" zone tag, when shown
    ports: list[Port] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def y0(self) -> float:
        return RACK_TOP + (self.u - 1) * U

    @property
    def y1(self) -> float:
        return self.y0 + self.height_u * U

    def port(self, name: str) -> Port:
        for p in self.ports:
            if p.name == name:
                return p
        raise KeyError(f"{self.id} has no port {name}")


def _label_box(cx: float, cy: float, text: str, font: float, where: str, gap: float) -> tuple:
    w = 0.62 * font * max(1, len(text)) + 2
    h = font * 1.05
    if where == "above":
        y1 = cy - PORT_H / 2 - gap
        return (r2(cx - w / 2), r2(y1 - h), r2(cx + w / 2), r2(y1))
    if where == "below":
        y0 = cy + PORT_H / 2 + gap
        return (r2(cx - w / 2), r2(y0), r2(cx + w / 2), r2(y0 + h))
    if where == "left":
        x1 = cx - PORT_W / 2 - gap
        return (r2(x1 - w), r2(cy - h / 2), r2(x1), r2(cy + h / 2))
    raise ValueError(where)


# ---- device builders ---------------------------------------------------------------------------------------------
def patch_panel(dev_id: str, u: int, exit: str, name: str, subtitle: str = "") -> Device:
    """24-port Cat6 panel, four modules of six keystone jacks, numbers printed opposite the cable side."""
    d = Device(dev_id, "patch24", u, 1, FACE[0], FACE[1], name, subtitle)
    cy = d.y0 + U * 0.56 if exit == "down" else d.y0 + U * 0.44
    label_side = "above" if exit == "down" else "below"
    pitch, gap = 35.0, 24.0
    x = 300.0
    for i in range(24):
        if i and i % 6 == 0:
            x += gap
        cx = x + i * pitch
        lb = _label_box(cx, cy, str(i + 1), LABEL_FONT, label_side, 4)
        d.ports.append(Port(dev_id, str(i + 1), i + 1, r2(cx), r2(cy), exit, lb))
    return d


def switch48(dev_id: str, u: int, name: str, subtitle: str = "") -> Device:
    """48-port access switch: odd ports on the top row (cables leave upwards), even ports on the bottom
    row (cables leave downwards), numbers printed between the rows, four SFP uplinks on the right."""
    d = Device(dev_id, "switch48", u, 1, FACE[0], FACE[1], name, subtitle)
    top, bot = d.y0 + 18, d.y0 + U - 18
    pitch, group_gap = 32.0, 22.0
    x = 300.0
    for col in range(24):
        if col and col % 6 == 0:
            x += group_gap
        cx = x + col * pitch
        n_top, n_bot = 2 * col + 1, 2 * col + 2
        d.ports.append(Port(dev_id, str(n_top), n_top, r2(cx), r2(top), "up",
                            _label_box(cx, top, str(n_top), LABEL_FONT - 1, "below", 4)))
        d.ports.append(Port(dev_id, str(n_bot), n_bot, r2(cx), r2(bot), "down",
                            _label_box(cx, bot, str(n_bot), LABEL_FONT - 1, "above", 4)))
    d.meta["sfp_x"] = r2(x + 24 * pitch + 2)
    return d


def switch24(dev_id: str, u: int, exit: str, name: str, subtitle: str = "", x0: float = FACE[0],
             x1: float = FACE[1], n_ports: int = 24, first_x: float | None = None, pitch: float = 35.0,
             kind: str = "switch24", zone: str | None = None) -> Device:
    d = Device(dev_id, kind, u, 1, x0, x1, name, subtitle, zone=zone)
    cy = d.y0 + U * 0.56 if exit == "down" else d.y0 + U * 0.44
    label_side = "above" if exit == "down" else "below"
    x = first_x if first_x is not None else x0 + 200
    group = 6 if n_ports > 12 else 4
    for i in range(n_ports):
        if i and i % group == 0:
            x += 18
        cx = x + i * pitch
        d.ports.append(Port(dev_id, str(i + 1), i + 1, r2(cx), r2(cy), exit,
                            _label_box(cx, cy, str(i + 1), LABEL_FONT, label_side, 4)))
    return d


def appliance(dev_id: str, u: int, x0: float, x1: float, name: str, port_names: list[str], exit: str,
              zone: str | None = None, subtitle: str = "", kind: str = "appliance") -> Device:
    """A half-width box on a shelf (PLC gateway, HMI, NAS, recorder ...) with a short row of ports."""
    d = Device(dev_id, kind, u, 1, x0, x1, name, subtitle, zone=zone)
    cy = d.y0 + 32 if exit == "up" else d.y0 + U - 32
    label_side = "below" if exit == "up" else "above"
    n = len(port_names)
    pitch = 44.0
    span = (n - 1) * pitch
    cx0 = (x0 + x1) / 2 - span / 2 + 18
    for i, pn in enumerate(port_names):
        cx = cx0 + i * pitch
        num = int(pn) if pn.isdigit() else None
        d.ports.append(Port(dev_id, pn, num, r2(cx), r2(cy), exit,
                            _label_box(cx, cy, pn, LABEL_FONT - 2, label_side, 3)))
    return d


def server(dev_id: str, u: int, name: str, nic_x: float, exits: tuple[str, str] = ("up", "down"),
           subtitle: str = "") -> Device:
    """1U server seen from the rear: two power supplies on the right, a NIC pair (eth0, eth1) whose position
    depends on the model, names printed left of each port. A cable leaves up or down towards its switch."""
    d = Device(dev_id, "server", u, 1, FACE[0], FACE[1], name, subtitle)
    cy = d.y0 + U / 2
    for i, pn in enumerate(("eth0", "eth1")):
        cx = nic_x + i * 92.0
        d.ports.append(Port(dev_id, pn, None, r2(cx), r2(cy), exits[i],
                            _label_box(cx, cy, pn, LABEL_FONT - 1, "left", 4)))
    d.meta["nic_x"] = r2(nic_x)
    return d


def filler(dev_id: str, kind: str, u: int, height_u: int = 1, name: str = "") -> Device:
    return Device(dev_id, kind, u, height_u, FACE[0], FACE[1], name)


def device_dict(d: Device) -> dict:
    out = asdict(d)
    out["y0"], out["y1"] = r2(d.y0), r2(d.y1)
    return out


def port_from_dict(p: dict) -> Port:
    return Port(p["device"], p["name"], p["number"], p["x"], p["y"], p["exit"], tuple(p["label_box"]),
                p.get("kind", "rj45"))
