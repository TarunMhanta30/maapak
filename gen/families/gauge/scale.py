"""Gauge scales: value <-> needle angle, tick marks and printed labels.

Angles are degrees, counter-clockwise from the +x axis (the maths convention). A dial's scale runs
clockwise from start_deg through sweep_deg, so a larger value has a smaller angle. Every scale is
linear: the angle is a straight-line function of the value.

A gauge has one primary ring (the scale the needle was set on) and may have a secondary ring printed
in another unit (psi under bar, degrees F under degrees C). A secondary value r relates to the
primary value p by r = a * p + b.
"""
from __future__ import annotations

import math

PSI_PER_BAR = 14.503773773
PSI_PER_KGCM2 = 14.223343307

# (a, b) for secondary rings: secondary = a * primary + b
CONVERSIONS = {
    ("bar", "psi"): (PSI_PER_BAR, 0.0),
    ("kg/cm²", "psi"): (PSI_PER_KGCM2, 0.0),
    ("°C", "°F"): (1.8, 32.0),
}

# label step mantissas and how many minor divisions each gets (normal, fine)
_MANTISSAS = ((1, 5, 10), (2, 4, 4), (5, 5, 5), (2.5, 5, 5))


def fmt(v: float) -> str:
    """Printed form of a value: no trailing zeros, ASCII minus."""
    if abs(v) < 1e-12:
        v = 0.0
    r = round(v)
    if abs(v - r) < 1e-9:
        return str(int(r))
    return f"{v:.4f}".rstrip("0").rstrip(".")


def label_text(v: float) -> str:
    """How a value is printed on a dial: a true minus sign (U+2212), as on printed scales."""
    return fmt(v).replace("-", "\u2212")


def clean(v: float) -> float:
    """Round away binary noise (1.2000000000000002 -> 1.2)."""
    return float(f"{v:.10g}")


def _is_mult(x: float, step: float) -> bool:
    q = x / step
    return abs(q - round(q)) < 1e-7


def nice_steps(vmin: float, vmax: float, exact: bool = True, fine: bool = False, sweep: float = 270.0,
               lo: int = 4, hi: int = 10) -> tuple[float, int]:
    """(label step, minor divisions) for a scale.

    exact: the step must divide the span and vmin, so both ends are labelled (primary rings).
    The minor tick spacing is kept at 2.2 degrees or more so the ticks stay countable.
    """
    span = vmax - vmin
    best = None
    for e in range(-3, 5):
        for rank, (m, div, div_fine) in enumerate(_MANTISSAS):
            step = clean(m * 10 ** e)
            n = span / step
            if exact and not (_is_mult(span, step) and _is_mult(vmin, step)):
                continue
            n_lab = math.floor(n + 1e-9) if not exact else round(n)
            if not lo <= n_lab <= hi:
                continue
            d = div_fine if fine else div
            while d > 2 and sweep / (n * d) < 2.2:
                d = {10: 5, 5: 4, 4: 2}.get(d, 2)
            score = abs(n_lab - 7) + (3.0 if m == 2.5 else rank * 0.6)
            if best is None or score < best[0]:
                best = (score, step, d)
    if best is None:
        raise ValueError(f"no tidy scale for {vmin}..{vmax}")
    return best[1], best[2]


def angle_of(sweep: dict, pmin: float, pmax: float, p: float) -> float:
    """Needle angle of a primary value p."""
    return sweep["start_deg"] - sweep["sweep_deg"] * (p - pmin) / (pmax - pmin)


def value_of(sweep: dict, pmin: float, pmax: float, angle: float) -> float:
    """Primary value at a needle angle (inverse of angle_of)."""
    return pmin + (sweep["start_deg"] - angle) / sweep["sweep_deg"] * (pmax - pmin)


def make_ring(unit: str, pmin: float, pmax: float, sweep: dict, a: float = 1.0, b: float = 0.0,
              exact: bool = True, fine: bool = False, step: float | None = None, div: int | None = None) -> dict:
    """A ring in its own unit. Ticks and labels are at round values of that unit; their angles come
    from the primary scale through r = a * p + b."""
    rmin, rmax = sorted((a * pmin + b, a * pmax + b))
    if step is None:
        step, div = nice_steps(rmin, rmax, exact=exact, fine=fine, sweep=sweep["sweep_deg"])
    minor = clean(step / div)
    first = math.ceil(rmin / minor - 1e-7)
    last = math.floor(rmax / minor + 1e-7)
    ticks, labels = [], []
    for i in range(first, last + 1):
        v = clean(i * minor)
        p = (v - b) / a
        ang = angle_of(sweep, pmin, pmax, p)
        major = _is_mult(v, step)
        half = (not major) and div % 2 == 0 and _is_mult(v, step / 2)
        ticks.append({"value": v, "angle": ang, "kind": "major" if major else ("half" if half else "minor")})
        if major:
            labels.append({"value": v, "text": label_text(v), "angle": ang})
    return {"unit": unit, "a": a, "b": b, "rmin": clean(rmin), "rmax": clean(rmax), "step": step, "div": div,
            "minor": minor, "ticks": ticks, "labels": labels}


def ring_value(ring: dict, sweep: dict, pmin: float, pmax: float, angle: float) -> float:
    """What a ring reads at a needle angle."""
    return ring["a"] * value_of(sweep, pmin, pmax, angle) + ring["b"]
