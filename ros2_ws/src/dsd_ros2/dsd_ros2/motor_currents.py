"""Separate, timestamped C620 diagnostics. DriveState remains ABI-compatible."""
import json
import math

from std_msgs.msg import String
try:
    from dsd_msgs.msg import MotorCurrents
except ImportError:
    MotorCurrents = String


class MotorSamples:
    def __init__(self):
        self.units = [None]*3

    def add(self, row):
        self.units[row["unit"]-1] = row

    def fields(self, us):
        out = {k: [] for k in ("unit_rx_us","unit_ms","applied_seq","command_raw","feedback_raw",
                                "command_a","feedback_a","feedback_age_ms","feedback_valid",
                                "unit_fresh","output_permitted")}
        for sample in self.units:
            row = sample or {}
            age = us-row.get("us", 0)
            fresh = sample is not None and 0 <= age < 50000
            out["unit_fresh"].append(fresh)
            out["unit_rx_us"].append(row.get("us",0))
            out["unit_ms"].append(row.get("ms",0))
            out["applied_seq"].append(row.get("applied",0))
            out["output_permitted"].append(fresh and bool(row["flags"] & 1))
            for motor in ("1","2"):
                raw = row.get("feedback"+motor,0)
                cmd = row.get("command"+motor,0)
                delay = min(255, row.get("age"+motor,255) + max(0,age)//1000)
                valid = fresh and delay < 20 and bool(row["flags"] & 2)
                out["feedback_age_ms"].append(delay)
                out["feedback_valid"].append(valid)
                out["feedback_raw"].append(raw)
                out["command_raw"].append(cmd)
                out["feedback_a"].append(raw * 20./16384 if valid else math.nan)
                out["command_a"].append(cmd * 20./16384 if fresh else math.nan)
        return out

    def message(self, us, stamp):
        fields = self.fields(us)
        if MotorCurrents is String:
            data={k:[None if not math.isfinite(v) else v for v in a] for k,a in fields.items()}
            return String(data=json.dumps(dict(central_time_us=us, **data),allow_nan=False))
        msg = MotorCurrents(central_time_us=us, **fields)
        msg.header.stamp = stamp
        msg.header.frame_id = "base_link"
        return msg
