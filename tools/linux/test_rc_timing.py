import errno
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from rc_timing import TimingTrace, TimedLog, AsyncWriter


class TimingTest(unittest.TestCase):
    def test_delayed_io_preserves_result_and_records_wall_and_cpu(self):
        trace = TimingTrace()
        with patch('rc_timing.time.monotonic', side_effect=[10.0, 10.057]), \
             patch('rc_timing.time.thread_time', side_effect=[1.0, 1.001]):
            self.assertEqual(trace.wrap('read', lambda: b'frame')(), b'frame')
        self.assertAlmostEqual(trace.events[0]['ms'], 57)
        self.assertAlmostEqual(trace.events[0]['cpu_ms'], 1)

    def test_exception_propagates_and_event_buffer_is_bounded(self):
        trace = TimingTrace(threshold_s=0, capacity=2)
        def failed():
            raise OSError('disk')
        for _ in range(3):
            with self.assertRaisesRegex(OSError, 'disk'):
                trace.wrap('write', failed)()
        self.assertEqual(len(trace.events), 2)
        self.assertEqual(trace.dropped, 1)
        self.assertEqual(trace.stats['write']['count'], 3)

    def test_log_bytes_and_export_preserve_evidence(self):
        trace = TimingTrace(threshold_s=0)
        output = io.StringIO()
        log = TimedLog(output, trace)
        self.assertEqual(log.write('{"id":1}\n'), 9)
        self.assertEqual(output.getvalue(), '{"id":1}\n')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'trace.json'
            trace.save(path)
            self.assertEqual(json.loads(path.read_text())['stats']['jsonl_write']['count'], 1)
            with self.assertRaises(FileExistsError):
                trace.save(path)


class AsyncWriterTest(unittest.TestCase):
    def test_write_does_not_wait_for_slow_output_and_close_drains_in_order(self):
        gate = threading.Event()
        class Slow(io.StringIO):
            def write(self, text):
                gate.wait(2)
                return super().write(text)
        out = Slow()
        w = AsyncWriter(out)
        start = time.monotonic()
        for i in range(1000):
            w.write(f"{i}\n")
        self.assertLess(time.monotonic() - start, 0.05)  # never blocks on the stalled sink
        gate.set()
        w.close()
        self.assertEqual(out.getvalue().splitlines(), [str(i) for i in range(1000)])

    def test_disk_full_is_reported_by_subsequent_write_and_close(self):
        out = io.StringIO()
        with patch.object(out, "write", side_effect=OSError(errno.ENOSPC, "disk full")):
            writer = AsyncWriter(out)
            writer.write("first\n")
            writer._thread.join(1)
            self.assertFalse(writer._thread.is_alive())
            for action in (lambda: writer.write("later\n"), writer.close):
                with self.assertRaises(OSError) as error:
                    action()
                self.assertEqual(error.exception.errno, errno.ENOSPC)

    def test_final_flush_failure_is_reported(self):
        out = io.StringIO()
        with patch.object(out, "flush", side_effect=OSError(errno.EIO, "I/O error")):
            writer = AsyncWriter(out)
            writer.write("record\n")
            with self.assertRaises(OSError) as error:
                writer.close()
        self.assertEqual(error.exception.errno, errno.EIO)

    def test_short_sink_write_is_reported(self):
        out = io.StringIO()
        with patch.object(out, "write", return_value=1):
            writer = AsyncWriter(out)
            writer.write("record\n")
            with self.assertRaisesRegex(OSError, "incomplete"):
                writer.close()

    def test_console_broken_pipe_can_be_ignored(self):
        out = io.StringIO()
        with patch.object(out, "flush", side_effect=BrokenPipeError) as flush:
            writer = AsyncWriter(out, flush_each=True, ignore_broken_pipe=True)
            writer.write("first\n")
            writer._thread.join(1)
            self.assertFalse(writer._thread.is_alive())
            writer.write("discarded\n")
            writer.close()
        flush.assert_called_once()
        self.assertEqual(out.getvalue(), "first\n")

    def test_broken_pipe_is_reported_for_required_sink(self):
        out = io.StringIO()
        with patch.object(out, "write", side_effect=BrokenPipeError):
            writer = AsyncWriter(out)
            writer.write("record\n")
            with self.assertRaises(BrokenPipeError):
                writer.close()

    def test_close_cannot_claim_success_while_flush_is_blocked(self):
        gate = threading.Event()
        out = io.StringIO()
        with patch.object(out, "flush", side_effect=lambda: gate.wait(2)) as flush:
            writer = AsyncWriter(out)
            try:
                writer.write("record\n")
                with self.assertRaises(TimeoutError):
                    writer.close(timeout=0)
            finally:
                gate.set()
                writer.close()
        flush.assert_called_once()


if __name__ == '__main__':
    unittest.main()
