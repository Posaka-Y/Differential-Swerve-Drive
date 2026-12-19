"""Exercise the compiled helper with a synthetic SDK and a local socket pair."""

import hashlib
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.upper_dm import transport
from tools.upper_dm.link import REQUEST, wrap


@unittest.skipUnless(sys.platform == "linux" and shutil.which("g++"), "Linux helper needs g++")
class TransportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        fixture = Path(__file__).with_name("testdata")
        header = folder / "dmcan.h"
        sdk = folder / "fake_dmcan.so"
        shutil.copyfile(fixture / "dmcan.h", header)
        subprocess.run(
            ["g++", "-std=c++17", "-pthread", "-fPIC", "-shared",
             str(fixture / "fake_dmcan.cpp"), "-o", str(sdk)],
            check=True,
        )
        with patch.multiple(
            transport,
            SDK_HASH=hashlib.sha256(sdk.read_bytes()).hexdigest(),
            HEADER_HASH=hashlib.sha256(header.read_bytes()).hexdigest(),
        ):
            cls.helper = transport.build_helper(sdk, folder)

    def exchange(self, scenario, op=b"RSTA"):
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with parent, child, subprocess.Popen(
            [self.helper, str(child.fileno()), "observe"],
            pass_fds=(child.fileno(),),
            stdout=subprocess.PIPE,
            env=dict(os.environ, J301_TEST=scenario),
        ) as proc:
            child.close()
            parent.settimeout(2)
            try:
                ready = parent.recv(16)
                if scenario == "no_heartbeat":
                    self.assertEqual(ready, b"")
                else:
                    self.assertEqual(ready, b"READY")
                    packet = REQUEST.pack(op, 1, 0, bytes(12) + b"RZ01", b"UPD1")
                    parent.sendall(struct.pack("<q", time.monotonic_ns()) + wrap(packet))
                parent.shutdown(socket.SHUT_WR)
                result, _ = proc.communicate(timeout=2)
                return proc.returncode, result
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_heartbeat_and_fragments_do_not_overlap(self):
        self.assertEqual(self.exchange("overlap"), (0, bytes(range(0xE0, 0xE5))))

    def test_expired_request_cannot_escape_after_heartbeat(self):
        self.assertEqual(self.exchange("stalled"), (4, b""))

    def test_short_write_stops_without_retry(self):
        self.assertEqual(self.exchange("short"), (4, b"\xe0"))

    def test_no_heartbeat_prevents_ready(self):
        self.assertEqual(self.exchange("no_heartbeat"), (4, b""))

    def test_observe_cannot_send_enable(self):
        self.assertEqual(self.exchange("observe", b"RENA"), (4, b""))
