"""Bounded, non-blocking USB capture for one boot/epoch. No serial owner here."""
import json
import queue
import threading
from pathlib import Path


class Capture:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.stream = (self.folder / "fullrate.usb").open("xb")
        self.pending = queue.Queue(maxsize=256)
        self.dropped = 0
        self.error = None
        self.binding = None
        self.thread = threading.Thread(target=self._write, name="fullrate-usb", daemon=True)
        self.thread.start()

    def feed(self, data):
        if not data:
            return
        try:
            self.pending.put_nowait(data)
        except queue.Full:
            self.dropped += 1

    def _write(self):
        with self.stream:
            while (data := self.pending.get()) is not None:
                if self.error is None:
                    try:
                        self.stream.write(data)
                    except OSError as exc:
                        self.error = str(exc)
            try:
                self.stream.flush()
            except OSError as exc:
                self.error = str(exc)

    def close(self):
        self.pending.put(None)
        self.thread.join()
        result = dict(binding=self.binding, dropped_batches=self.dropped, error=self.error)
        (self.folder / "fullrate_capture.json").write_text(json.dumps(result) + "\n")
        if self.error or self.dropped or not self.binding:
            raise RuntimeError(f"Full-rate capture incomplete: {result}")
