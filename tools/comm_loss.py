"""Shared V3 deadlines. Match control/comm_loss.h, including equality."""
from dataclasses import dataclass
from pathlib import Path
import re

_TABLE = Path(__file__).resolve().parents[1] / "firmware/include/control/loss_routes.def"
LIMITS = {k: (int(a), int(b)) for k, a, b in re.findall(
    r"^LOSS_ROUTE\((\w+), (\d+), (\d+)\)$", _TABLE.read_text(), re.M)}
OK, BRAKE, STOP = range(3)


def stage(route, age_ms):
    brake, stop = LIMITS[route]
    return STOP if age_ms >= stop else BRAKE if age_ms >= brake else OK


@dataclass
class Watch:
    route: str
    good_ms: int = 0
    failures: int = 0

    def sample(self, now_ms, ok):
        if ok:
            self.good_ms = now_ms
        else:
            self.failures += 1
        return stage(self.route, (now_ms - self.good_ms) & 0xffffffff)
