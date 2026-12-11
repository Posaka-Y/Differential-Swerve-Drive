"""Opt-in host timing evidence; accumulate in memory, export after CAN stops."""
from collections import deque
from functools import wraps
import json
from pathlib import Path
import time


class TimingTrace:
    def __init__(self, *, threshold_s=0.005, capacity=2048):
        self.threshold_s = threshold_s
        self.events = deque(maxlen=capacity)
        self.stats = {}
        self.dropped = 0

    def wrap(self, name, function):
        @wraps(function)
        def measured(*args, **kwargs):
            start = time.monotonic()
            cpu = time.thread_time()
            try:
                return function(*args, **kwargs)
            finally:
                elapsed = time.monotonic() - start
                cpu_elapsed = time.thread_time() - cpu
                stat = self.stats.setdefault(name, {"count": 0, "max_ms": 0.0})
                stat["count"] += 1
                stat["max_ms"] = max(stat["max_ms"], elapsed * 1000)
                if elapsed >= self.threshold_s:
                    if len(self.events) == self.events.maxlen:
                        self.dropped += 1
                    self.events.append(dict(phase=name, start=start,
                                            ms=elapsed * 1000,
                                            cpu_ms=cpu_elapsed * 1000))
        return measured

    def instrument_link(self, link):
        for name in ("send", "poll", "cycle", "prepare"):
            setattr(link, name, self.wrap("link_" + name, getattr(link, name)))
        for name in ("read", "write", "flush"):
            serial = link.bus.serialPortOrig
            setattr(serial, name, self.wrap("serial_" + name, getattr(serial, name)))

    def save(self, path):
        # Caller must stop CAN first. Never flush timing evidence in the loop.
        with Path(path).open("x") as output:
            json.dump(dict(schema_version=1, clock="host_monotonic_seconds",
                           threshold_ms=self.threshold_s * 1000,
                           dropped_events=self.dropped, stats=self.stats,
                           slow=list(self.events)), output, indent=2)
            output.write("\n")


class TimedLog:
    def __init__(self, output, trace):
        self.write = trace.wrap("jsonl_write", output.write)


class AsyncWriter:
    """Moves file/stdout I/O off the control loop.

    write() only enqueues; a daemon thread writes in batches. A disk or
    terminal stall (dev11 ground r01: jsonl_write blocked 48ms, cpu 0.09ms)
    can then no longer delay COMMIT past the node's 50ms lease. close() drains
    everything, so no log line is lost on a normal or SIGTERM exit.
    """

    def __init__(self, output, flush_each=False):
        import queue
        import threading
        self.output = output
        self.flush_each = flush_each
        self._queue = queue.SimpleQueue()
        self._empty = queue.Empty
        self._thread = threading.Thread(target=self._run, name="async-writer", daemon=True)
        self._thread.start()

    def write(self, text):
        self._queue.put(text)

    def _run(self):
        while True:
            item = self._queue.get()
            batch = []
            stop = False
            while True:
                if item is None:
                    stop = True
                    break
                batch.append(item)
                if len(batch) >= 512:
                    break
                try:
                    item = self._queue.get_nowait()
                except self._empty:
                    break
            if batch:
                self.output.write("".join(batch))
                # Compressed logs (logio) bound crash loss with a rate-limited block flush.
                if self.flush_each or getattr(self.output, "periodic_flush", False):
                    self.output.flush()
            if stop:
                return

    def close(self, timeout=10.0):
        self._queue.put(None)
        self._thread.join(timeout)
        self.output.flush()

