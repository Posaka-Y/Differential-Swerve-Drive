"""Timing tests with a local socket pair. No device, ROS executor or motion."""

import socket
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from dsd_ros2 import central_bridge_node as bridge
from tools.dsd.telemetry import Telemetry
from tools.link import dsd_link as link


class BridgeTiming(unittest.TestCase):
    def setUp(self):
        reader, self.peer = socket.socketpair()
        self.addCleanup(reader.close)
        self.addCleanup(self.peer.close)
        self.ns = 2_000_000_000
        self.elapsed_ns = 200_000
        self.n = SimpleNamespace(
            stepped=False, valid=True, reader=reader, decoder=link.Decoder(),
            sync=link.TimeSyncEstimator(), telemetry=Telemetry("serial"),
            ob_mode="inspect", ob_ready=False, send=self.send,
            publish_frame=self.publish, get_clock=lambda: self,
        )
        self.n.read_frames = lambda: bridge.CentralBridge.read_frames(self.n)
        self.n._read_batch = lambda: bridge.CentralBridge._read_batch(self.n)
        self.n._publish_batch = lambda *args: bridge.CentralBridge._publish_batch(self.n, *args)
        self.n.telemetry.synchronize(self.n.sync, 1_000_000_000, 1_000_100, 1_000_100, 1_000_200_000)
        self.enterContext(patch.object(bridge, "time", SimpleNamespace(monotonic_ns=lambda: self.ns)))

    def now(self):
        return SimpleNamespace(nanoseconds=self.ns+1000)

    def publish(self, *_):
        self.ns += 6_000_000  # preceding packet takes 6 ms to publish

    def send(self, kind, request):
        self.assertEqual(kind, link.TIME_SYNC)
        (tx,) = link.SYNC_REQ.unpack(request)
        self.ns += self.elapsed_ns
        frame = link.encode(link.DRIVE_STATE, 3, bytes(link.LAYOUT[link.DRIVE_STATE].size))
        reply = link.SYNC_RESP.pack(tx, 2_000_100, 2_000_100)
        self.peer.sendall(frame + link.encode(link.TIME_SYNC, 4, reply))

    def test_receive_timestamp_precedes_decoding_and_publication(self):
        bridge.CentralBridge.synchronize(self.n)
        self.assertEqual(self.n.telemetry.residual, 0)
        self.assertEqual(self.n.sync.samples[-1][0], 200)
        self.assertEqual(self.n.ros_offset, 1000)

    def test_slow_transport_still_exceeds_the_limit(self):
        self.elapsed_ns = 3_000_000
        bridge.CentralBridge.synchronize(self.n)
        self.assertEqual(self.n.telemetry.residual, 1400)
        self.assertEqual(self.n.sync.samples[-1][0], 3000)

    def test_split_reads_do_not_wait_for_publication(self):
        first_size = len(link.encode(link.DRIVE_STATE, 3, bytes(link.LAYOUT[link.DRIVE_STATE].size)))
        self.n._read_batch = self.read_split
        self.first_size = first_size
        bridge.CentralBridge.synchronize(self.n)
        self.assertEqual(self.n.telemetry.residual, 0)
        self.assertEqual(self.n.sync.samples[-1][0], 200)

    def read_split(self):
        data = self.n.reader.recv(self.first_size)
        return self.ns, self.n.decoder.feed(data)

    def test_late_reply_still_processed_by_timer(self):
        self.elapsed_ns = 6_000_000
        bridge.CentralBridge.synchronize(self.n)
        self.assertEqual(len(self.n.sync.samples), 1)
        self.assertTrue(self.n.read_frames())
        self.assertEqual(self.n.telemetry.residual, 2900)
        self.assertEqual(self.n.sync.samples[-1][0], 6000)

    def test_active_control_does_not_wait(self):
        self.n.ob_mode, self.n.ob_ready = "rotation", True
        with patch.object(bridge.select, "select", side_effect=AssertionError("blocking control")):
            bridge.CentralBridge.synchronize(self.n)
        self.assertTrue(self.n.read_frames())
        self.assertEqual(self.n.telemetry.residual, 0)
