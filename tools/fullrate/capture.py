"""Bounded, non-blocking USB capture for one boot/epoch. No serial owner here."""
import json
import queue
import threading
import time
from pathlib import Path

from .usb_mcap import INDEX


class Capture:
    def __init__(self, folder, mode="full", *, max_batches=256):
        if max_batches <= 0:
            raise ValueError("capture queue must be bounded")
        self.folder = Path(folder).expanduser()
        self.folder.mkdir(parents=True, exist_ok=True)
        if mode not in ("full","burst"):
            raise ValueError("unknown capture mode")
        self.mode = mode
        if any((self.folder/name).exists() for name in ("fullrate_capture.json","fullrate.index")):
            raise FileExistsError(self.folder)
        self.stream = (self.folder / "fullrate.usb").open("xb")
        try:
            self.index = (self.folder / "fullrate.index").open("xb")
        except OSError:
            self.stream.close()
            raise
        self.pending = queue.Queue(maxsize=max_batches)
        self.first_drop_ns = None
        self.max_queue_delay_ns = 0
        self.dropped = 0
        self.error = None
        self.binding = None
        self.central_tag = None
        self.thread = threading.Thread(target=self._write, name="fullrate-usb", daemon=True)
        self.thread.start()

    def feed(self, data, ns=None):
        if not data:
            return
        ns = time.monotonic_ns() if ns is None else ns
        try:
            self.pending.put_nowait((ns, data))
        except queue.Full:
            if not self.dropped:
                self.first_drop_ns = ns
            self.dropped += 1

    def _write(self):
        with self.stream, self.index:
            while (item := self.pending.get()) is not None:
                ns, data = item
                self.max_queue_delay_ns = max(self.max_queue_delay_ns, time.monotonic_ns() - ns)
                if self.error is None:
                    try:
                        self.stream.write(data)
                        self.index.write(INDEX.pack(ns,len(data)))
                    except OSError as exc:
                        self.error = str(exc)
            try:
                self.index.flush()
                self.stream.flush()
            except OSError as exc:
                self.error = str(exc)

    def close(self):
        self.pending.put(None)
        self.thread.join()
        result = dict(central_tag=self.central_tag, mode=self.mode, binding=self.binding, dropped_batches=self.dropped,
                      max_batches=self.pending.maxsize, first_drop_ns=self.first_drop_ns,
                      max_queue_delay_ns=self.max_queue_delay_ns, error=self.error)
        (self.folder / "fullrate_capture.json").write_text(json.dumps(result) + "\n")
        if self.error or self.dropped or not self.binding:
            raise RuntimeError(f"Full-rate capture incomplete: {result}")
