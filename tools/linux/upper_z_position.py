"""Passive Z diagnostics. Model contact coordinates are not a physical home."""
import math

# First contact estimates from simulation/isaac_sim/upper_limits_2026-11-28.json.
CAD_CONTACT_MM = {4: -157.242, 8: 201.508}
CONNECTOR = {4: "J503", 8: "J504"}
# DM ID 2, PMAX 12.5 rad, positive output shaft rotation lowers Z.
REDUCTION = 3591 / 187
NOMINAL_MM_PER_COUNT = (2 * 12.5 / 65535) * (32 * 3 / math.tau) / REDUCTION
# 2026-12-16, hand-supported ascent and descent, separate power cycles.
TRAVEL_COUNTS = (1202188 + 1200120) / 2
MM_PER_COUNT = (CAD_CONTACT_MM[8] - CAD_CONTACT_MM[4]) / TRAVEL_COUNTS


class ManualZ:
    """Low-rate, supported hand travel only. Create a new tracker on each power cycle."""

    def __init__(self):
        self.samples = []
        self.anchor = None
        self.previous = None

    def update(self, stamp, total, contact):
        if self.previous is not None:
            previous_ms, previous_total = self.previous
            if not 0 < stamp - previous_ms <= 300 or abs(total - previous_total) >= 28000:
                self.anchor = None
                self.samples.clear()
        self.previous = stamp, total
        if contact == 12:
            self.anchor = None
        if contact not in CONNECTOR:
            self.samples.clear()
        else:
            if self.samples and self.samples[-1][0] != contact:
                self.samples.clear()
            self.samples.append((contact, total))
            self.samples = self.samples[-3:]
            positions = sorted(value for _, value in self.samples)
            if len(positions) == 3 and positions[-1] - positions[0] <= 0.001 * TRAVEL_COUNTS:
                self.anchor = contact, positions[1]
        if self.anchor is None:
            return None
        pin, origin = self.anchor
        return CAD_CONTACT_MM[pin] - (total - origin) * MM_PER_COUNT


def contact_info(raw, stable):
    contact = stable & 12
    if (raw ^ stable) & 12:
        return dict(contact="transition", cad_contact_mm=None)
    if contact == 12:
        return dict(contact="conflict", cad_contact_mm=None)
    return dict(contact=CONNECTOR.get(contact), cad_contact_mm=CAD_CONTACT_MM.get(contact))


def decode_position(words):
    ms, stamp, positions, edge_stamp, flags = words
    contact = contact_info(flags, flags >> 4)
    edge = (flags >> 8) & 12
    reference = (flags >> 12) & 12
    position = positions & 65535
    anchor = positions >> 16
    age = (ms - stamp) & 0xffffffff
    fresh = bool(flags & (1 << 16)) and age <= 10
    relative = model = None
    if (fresh and reference in CONNECTOR and reference == edge
            and contact["contact"] not in ("transition", "conflict")):
        relative = (anchor - position) * MM_PER_COUNT
        model = CAD_CONTACT_MM[reference] + relative
    return dict(ms=ms, **contact, feedback_fresh=fresh,
                encoder_raw=position if fresh else None, encoder_age_ms=age if fresh else None,
                edge_count=flags >> 17, edge_connector=CONNECTOR.get(edge),
                edge_encoder_raw=anchor if edge else None, edge_encoder_ms=edge_stamp if edge else None,
                z_from_edge_mm=relative, z_model_mm=model)
