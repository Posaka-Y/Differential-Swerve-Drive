"""Opt-in host timing evidence; accumulate in memory, export after CAN stops."""
from collections import deque
from functools import wraps
import json
from pathlib import Path
import queue
import threading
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
        serial = link.bus.link if link.central_v2 else link.bus.serialPortOrig
        for name in ("read", "write", "flush"):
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
    """Batch output on a worker and surface sink failures to the caller."""

    def __init__(self, output, flush_each=False, *, ignore_broken_pipe=False):
        self.output = output
        self.flush_each = flush_each
        self.ignore_broken_pipe = ignore_broken_pipe
        self._queue = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._closed = False
        self._discard = False
        self._error = None
        self._thread = threading.Thread(target=self._run, name="async-writer", daemon=True)
        self._thread.start()

    def write(self, text):
        with self._lock:
            self._raise_error()
            if self._closed:
                raise ValueError("AsyncWriter is closed")
            if not self._discard:
                self._queue.put(text)

    def _raise_error(self):
        if self._error is not None:
            raise self._error.with_traceback(None)

    def _run(self):
        try:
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
                    except queue.Empty:
                        break
                if batch:
                    text = "".join(batch)
                    if self.output.write(text) != len(text):
                        raise OSError("incomplete asynchronous log write")
                if stop or (batch and self.flush_each):
                    self.output.flush()
                if stop:
                    return
        except Exception as error:
            with self._lock:
                if self.ignore_broken_pipe and isinstance(error, BrokenPipeError):
                    self._discard = True
                else:
                    self._error = error.with_traceback(None)

    def close(self, timeout=10.0):
        with self._lock:
            if not self._closed:
                self._closed = True
                self._queue.put(None)
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise TimeoutError("asynchronous log flush timed out")
        self._raise_error()
