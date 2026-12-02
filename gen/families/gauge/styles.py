"""Visual styles. Every colour and font a task uses is copied into its data JSON, so a stored task always
renders the same even if this table changes later.

The reader (Step 2) is tuned only on the TUNING styles. HELD_OUT styles are never used while tuning it,
so its accuracy on them shows how well it carries over to dials it has not seen.
"""
from __future__ import annotations

STYLES = {
    "classic": {"face": "#fbfbf7", "ink": "#151515", "ink2": "#c3242c", "font": "DejaVuSans-Bold.ttf",
                "font_small": "DejaVuSans.ttf", "case": "chrome", "needle_shape": "lance",
                "needle_color": "#141414", "hub": "#1c1c1c", "zone_color": "#d4232b", "plate": "#f4f4f0"},
    "modern": {"face": "#ffffff", "ink": "#1d2533", "ink2": "#c42a2a", "font": "DejaVuSans.ttf",
               "font_small": "DejaVuSans.ttf", "case": "black", "needle_shape": "arrow",
               "needle_color": "#1a1f29", "hub": "#2a2f38", "zone_color": "#d9302f", "plate": "#e9edf2"},
    "vintage": {"face": "#f1e8cf", "ink": "#2b2118", "ink2": "#b3261e", "font": "DejaVuSerif-Bold.ttf",
                "font_small": "DejaVuSerif.ttf", "case": "brass", "needle_shape": "spade",
                "needle_color": "#231a12", "hub": "#3a2c1c", "zone_color": "#c2281f", "plate": "#efe3c4"},
    # held out: never used to tune the reader
    "stix": {"face": "#f5f7fb", "ink": "#0f1a2c", "ink2": "#b8202b", "font": "STIXGeneralBol.ttf",
             "font_small": "STIXGeneral.ttf", "case": "chrome", "needle_shape": "bar",
             "needle_color": "#0e1626", "hub": "#162238", "zone_color": "#cf2630", "plate": "#f7f3e6"},
}
TUNING = ("classic", "modern", "vintage")
HELD_OUT = ("stix",)

CASES = {
    "chrome": [(1.16, "#5f646b"), (1.12, "#d8dce1"), (1.07, "#a3a9b1"), (1.025, "#4b5057")],
    "black": [(1.16, "#1b1c1f"), (1.11, "#3a3c41"), (1.05, "#232428"), (1.02, "#0f1012")],
    "brass": [(1.16, "#5e4a1f"), (1.12, "#c9a65c"), (1.07, "#a5843f"), (1.025, "#5a4519")],
}

BACKGROUNDS = {
    "steel": {"wall": "#8d969f", "pipe": ["#5d646b", "#8b939b", "#b9c0c6", "#8b939b", "#5d646b"],
              "rivet": "#6d757d"},
    "paint": {"wall": "#b9b29a", "pipe": ["#4e5a3e", "#6f7d58", "#92a07a", "#6f7d58", "#4e5a3e"],
              "rivet": "#9a937c"},
    "dark": {"wall": "#3f454c", "pipe": ["#2a2e33", "#4d535a", "#6f767e", "#4d535a", "#2a2e33"],
             "rivet": "#30353a"},
    "panel": {"wall": "#c9ccc6", "pipe": ["#9da19b", "#b5b9b2", "#d0d3cd", "#b5b9b2", "#9da19b"],
              "rivet": "#a7aba4"},
}

BRANDS = ("ANVAYA", "SURYA GAUGES", "VIRAJ INSTRUMENTS", "KAVERI", "NIRMAN", "TARANG")
EQUIPMENT_P = ("boiler feed line", "compressed-air receiver", "steam header", "hydraulic press line",
               "cooling-water pump discharge", "nitrogen manifold", "fire-water main", "process reactor inlet")
EQUIPMENT_C = ("vacuum pump suction", "condenser line", "vacuum dryer", "suction header")
EQUIPMENT_T = ("hot-water return line", "heat-exchanger outlet", "lube-oil cooler", "steam trap station",
               "chiller supply line", "process tank")
