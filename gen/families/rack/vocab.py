"""Fixed vocabulary: real-looking names, colours and labels (no "Node A" or "Series 1")."""

# Cat6 patch-cord colours as sold (body, outline, highlight). Two style families.
PALETTE_FIELD = {
    "blue":   ("#2f6fd8", "#163b7a", "#7fa8ee"),
    "yellow": ("#e9bf22", "#7d6408", "#f7de7c"),
    "red":    ("#d43a3f", "#6e1418", "#f08589"),
    "green":  ("#2f9a47", "#13521f", "#7fd092"),
    "orange": ("#ef7b22", "#7f3a07", "#f8b37a"),
    "white":  ("#e4e6e8", "#7d8288", "#ffffff"),
    "purple": ("#8a59d1", "#432374", "#bfa0ee"),
    "gray":   ("#8f969e", "#40454b", "#c3c8cd"),
}
PALETTE_DOC = {
    "blue":   ("#1f63d6", "#0e2f66", "#1f63d6"),
    "red":    ("#d0262d", "#5c0b0e", "#d0262d"),
    "green":  ("#1f8f3c", "#0b4318", "#1f8f3c"),
    "orange": ("#e8730f", "#6b3304", "#e8730f"),
    "purple": ("#7a45c8", "#371a63", "#7a45c8"),
    "gray":   ("#7b838c", "#30353a", "#7b838c"),
    "pink":   ("#e0529c", "#6e1645", "#e0529c"),
    "teal":   ("#118a8a", "#064141", "#118a8a"),
}

SITES = ["BLR-IDF-2F", "PUN-IDF-1F", "HYD-MDF-G", "DEL-IDF-3F", "MUM-IDF-4F", "CHN-IDF-2F", "SOL-PLANT-IDF"]
WINGS = ["EAST", "WEST", "NORTH", "SOUTH"]
VLANS = [
    (10, "STAFF"), (20, "VOICE"), (30, "CCTV"), (40, "GUEST"), (50, "PRINT"), (60, "IOT"), (99, "MGMT"),
]
SERVER_NAMES = ["srv-web-01", "srv-web-02", "srv-db-01", "srv-db-02", "srv-app-01", "srv-app-02", "srv-file-01",
                "srv-ad-01", "srv-log-01", "srv-bkp-01"]
OT_DEVICES = [("PLC-GW-01", "PLC gateway"), ("HMI-02", "operator HMI"), ("HIST-01", "historian"),
              ("RTU-03", "remote terminal unit"), ("ENG-WS-01", "engineering workstation"),
              ("SCADA-01", "SCADA server"), ("VFD-CTL-04", "drive controller")]
IT_DEVICES = [("NAS-02", "file storage"), ("NVR-01", "CCTV recorder"), ("PRN-SRV-01", "print server"),
              ("AP-CTRL-01", "Wi-Fi controller"), ("MINI-PC-07", "office PC"), ("VOIP-GW-01", "voice gateway")]

REFERENCES = {
    "netbox": "NetBox DCIM rack elevation view (netbox.dev documentation, 'Racks' and 'Cables' pages)",
    "tia606": "ANSI/TIA-606-C Administration Standard for Telecommunications Infrastructure (port and panel labeling)",
    "catalyst48": "48-port access switch front panel, odd ports on the top row and even ports below "
                  "(e.g. Cisco Catalyst 9300-48P hardware installation guide, front-panel figure)",
    "panel24": "24-port Cat6 modular patch panel, four 6-port modules (e.g. Panduit DP24688TGY product drawing)",
    "iec62443": "IEC 62443-3-2 zones and conduits (OT/IT segmentation of a plant network)",
    "pci": "PCI DSS v4.0 requirement 1 network segmentation, as checked in a rack audit",
    "dual_homing": "Dual-homed server NIC teaming across two access switches (e.g. Dell PowerEdge rack server "
                   "rear-panel NIC layout and switch-independent teaming guide)",
}
