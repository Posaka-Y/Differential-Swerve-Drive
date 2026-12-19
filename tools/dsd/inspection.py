"""Per-inspection state. A cached diagnostic is never a second observation."""
from statistics import median
from tools.comm_loss import stage, STOP, BRAKE


def sync_window(exchanges):
    """Pairs of (RTT, absolute pre-fit residual), in microseconds."""
    window = list(exchanges)[-10:]
    selected = sorted(window, key=lambda pair: pair[0])[:5]
    return dict(sync_us=median(error for _, error in selected), sync_count=len(selected),
                sync_rtt_max_us=selected[-1][0],
                sync_excluded=len(window)-len(selected),
                sync_max_us=max(error for _, error in window),
                sync_outliers=sum(error > 1000 for _, error in window))


def sync_ok(fields, age):
    return (int(fields.get("sync_count", 0)) >= 5 and
            0 <= float(fields.get("sync_us", -1)) <= 1000 and
            0 <= int(fields.get("sync_age_ms", -1)) < 2000-age)


LINKS = {
    "drive": ("DRIVE_DIAG", ("can3_rx_loss_events",)),
    "odom": ("ODOM_DIAG", ("odom_tx_drops", "can1_rx_loss_events")),
}


class Inspection:
    def __init__(self):
        self.boots = {}
        self.first = {}
        self.latest = {}
        self.errors = {}
        self.sync_ready = False

    def sample(self, snapshot):
        diag = snapshot["diagnostics"]
        fields = next((d["values"] for d in diag.get("status", []) if d["name"] == "Central"), {})
        return self.observe(snapshot["central"], fields if diag["fresh"] else {}, diag["age_ms"])

    def observe(self, central, fields, age):
        # During initial enumeration, capture each available counter and
        # boot independently. Never replace a baseline after reconnect.
        for key in ("central", "drive1", "drive2", "drive3", "odom"):
            boot = int((central.get("boot_id") if key == "central" else fields.get(key+"_boot")) or 0)
            if boot:
                self.boots.setdefault(key, boot)
            if boot and key in self.boots and self.boots[key] != boot:
                for name in LINKS:
                    self.errors.setdefault(name, key+" boot changed")
        return {name: self._check(name, fields, age) for name in LINKS}

    def _check(self, name, fields, age):
        route, keys = LINKS[name]
        values = tuple(int(fields.get(k, -1)) for k in keys)
        detail = ", ".join(f"{k}={v}" for k, v in zip(keys, values))
        stamp = int(fields.get(name+"_link_us", -1))
        elapsed = int(fields.get(name+"_link_age_ms", -1))
        if age is None or age < 0 or elapsed < 0 or min(values) < 0:
            return False, detail + ", diagnostic unavailable"
        phase = stage(route, elapsed+age)
        if phase == STOP:
            self.errors.setdefault(name, "diagnostic stale")
        if any(v in (65535, 0xffffffff) for v in values):
            self.errors.setdefault(name, "counter saturated")
        start, baseline = self.first.setdefault(name, (stamp, values))
        previous = self.latest.get(name, stamp)
        if stamp < previous or stage(route, (stamp-previous)//1000) == STOP:
            self.errors.setdefault(name, "diagnostic discontinuity")
        self.latest[name] = stamp
        delta = tuple(v-b for v, b in zip(values, baseline))
        if min(delta) < 0:
            self.errors.setdefault(name, "counter decreased")
        if phase == BRAKE and name not in self.errors:
            return None, f"{detail}, delta={delta}, diagnostic delayed"
        if name in self.errors:
            return False, f"{detail}, delta={delta}, {self.errors[name]}"
        if stamp <= start or start < 0:
            return None, detail + ", no second diagnostic for comparison"
        if len(self.boots) != 5:
            return False, detail + ", missing boot IDs"
        return True, f"{detail}, delta={delta}"
