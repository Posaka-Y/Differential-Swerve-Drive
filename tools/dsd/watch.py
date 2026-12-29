"""One monitor owner or one exclusive direct connection for the entire watch."""
import math
import sys
import time

from .source import LinkSession, acquire
from .diagnose import diagnose_live, render_diagnosis


def watch(api_port, port, interval=0.2, count=None, clear=True, stream=sys.stdout):
    if not math.isfinite(interval) or interval <= 0 or count is not None and count < 1:
        raise ValueError("positive interval/count required")
    with LinkSession(interval=interval) as session:
        source, frame = acquire(api_port, port, session=session)
        while True:
            start = time.monotonic()
            prefix = "\033[2J\033[H" if clear else ""
            print(prefix + render_diagnosis(diagnose_live(frame)), file=stream, flush=True)
            if count is not None:
                count -= 1
                if not count:
                    return
            if source == "direct":
                frame = session.poll()
            else:
                time.sleep(max(0, interval - (time.monotonic()-start)))
                previous = frame.copy()
                previous.pop("previous", None)
                _, frame = acquire(api_port, None)
                frame = dict(frame, previous=previous)
