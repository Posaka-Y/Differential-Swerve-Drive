"""Exercise the sender against the actual drive wire state machine, with fake Flash and USB."""
import collections
import ctypes as ct
from pathlib import Path
import struct
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from can import Message
import drive_can_update as host
from central_v2_rc import wait_for_idle, records

U8 = ct.c_ubyte
INSTALL = ct.CFUNCTYPE(ct.c_bool, ct.POINTER(U8), ct.c_uint32, ct.c_uint32)
UID = bytes(range(12))


class CentralPeer:
    status = dict(port='both', motor_en=0, can_ready=1, usb_fault_n=1)
    status_at = property(lambda self: time.monotonic())

    def __init__(self, lib):
        self.lib = lib
        self.pending = collections.deque()
        self.flash = []
        self.loader = False
        self.drop_once = True
        self.state = ct.create_string_buffer(66000)
        self.callback = INSTALL(self.write)
        self.tag = 0x1234

    def write(self, ptr, size, crc):
        self.flash.append(bytes(ptr[:size]))
        return True

    def send(self, msg):
        assert msg.arbitration_id == 0x412 and msg.is_fd and msg.bitrate_switch
        packet = bytes(msg.data)
        op = packet[:4]
        if not self.loader:
            self.loader = bool(self.lib.update_boot_request(packet, UID))
            return
        reply = ct.create_string_buffer(32)
        action = self.lib.update_request(self.state, packet, UID, True, self.callback, reply)
        if action == 1:
            if self.drop_once and op == b'DATA':
                self.drop_once = False
                return
            self.queue(0x5d2, reply.raw)
        elif action == 2:
            self.loader = False
            self.queue(0x402, struct.pack('<QIIIB11x', 5, self.tag, 2, 1, 2))

    def queue(self, ident, data):
        self.pending.append(Message(arbitration_id=ident, data=data, is_extended_id=False,
                                    is_fd=True, bitrate_switch=True))

    def recv(self, timeout):
        if self.pending:
            return self.pending.popleft()
        time.sleep(timeout)


class StartupTest(unittest.TestCase):
    def test_only_resync_before_monitor_start(self):
        link = Mock(in_waiting=64)
        stale = b'\x00' + b'\xff'*15
        link.read.side_effect = [
            stale + b'\n{"monitor":2,"port":"both","motor_en":0}\n',
            b'{"monitor":2,"port":"idle","motor_en":1}\n',
            b'{"monitor":2,"port":"id', b'le","motor_en":0}\n']
        wait_for_idle(link)
        self.assertEqual(link.read.call_count, 4)
        with self.assertRaises(ValueError):
            list(records(bytearray(stale)))

    def test_no_idle_fails_closed(self):
        link = Mock(in_waiting=1)
        link.read.return_value = b'\n'
        with patch('central_v2_rc.time.monotonic', side_effect=[0, .1, 1.3]):
            with self.assertRaisesRegex(RuntimeError, 'idle'):
                wait_for_idle(link)


class UpdateLinkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        so = Path(tmp.name)/'drive_update.so'
        fw = host.ROOT/'firmware'
        subprocess.run(['cc','-std=c11','-shared','-fPIC','-I',str(fw/'include'),
                        str(fw/'src/protocol/drive_update.c'),'-o',str(so)],check=True)
        cls.lib = ct.CDLL(str(so))
        cls.lib.update_request.argtypes = [ct.c_void_p,ct.c_char_p,ct.c_char_p,ct.c_bool,INSTALL,ct.c_void_p]
        cls.lib.update_boot_request.argtypes = [ct.c_char_p,ct.c_char_p]
        cls.lib.update_boot_request.restype = ct.c_bool

    def test_complete_after_lost_ack(self):
        peer = CentralPeer(self.lib)
        app = bytearray(b'X'*543)
        struct.pack_into('<II',app,0,0x20018000,0x08040211)
        app[0x200:0x210] = b'DSD-G474RE-RC-V1'
        phases = []
        updater = host.Maintenance(peer)
        updater.install(2, UID, app, peer.tag, lambda phase, **fields: phases.append(phase))
        self.assertEqual(updater.retries, {'DATA': 1})
        self.assertEqual(peer.flash,[app])
        self.assertEqual(phases,['identified','transferred','flash_verified','application_hello'])

    def test_burst_loss_then_recover_or_stop_before_flash(self):
        _, app, tag = host.load(host.ROOT/'firmware/releases/drive-can-maintenance-dev16')
        for loss in (4, len(host.DATA_WAITS_S)):
            peer = CentralPeer(self.lib)
            peer.loader = True
            peer.drop_once = False
            peer.tag = tag
            remaining = loss
            original = peer.queue

            def drop(ident, data):
                nonlocal remaining
                if data[8:12] == b'DATA' and remaining:
                    remaining -= 1
                    return
                original(ident, data)

            updater = host.Maintenance(peer)
            with patch.object(peer, 'queue', drop):
                if loss == 4:
                    updater.install(2, UID, app, tag, lambda *a, **kw: None)
                    self.assertEqual(peer.flash, [app])
                    self.assertEqual(updater.retries, {'DATA': 4})
                else:
                    with self.assertRaisesRegex(TimeoutError, 'arg=0'):
                        updater.install(2, UID, app, tag, lambda *a, **kw: None)
                    self.assertFalse(peer.flash)

    def test_quiet_reset_and_full_candidate_twice(self):
        peer = CentralPeer(self.lib)
        _, app, tag = host.load(host.ROOT/'firmware/releases/drive-can-maintenance-dev16')
        peer.tag = tag
        blocked_until = 0
        original = peer.send

        def on_bus(msg):
            nonlocal blocked_until
            self.assertGreaterEqual(time.monotonic(), blocked_until)
            original(msg)
            if bytes(msg.data[:4]) == b'BOOT':
                blocked_until = time.monotonic() + .18

        with patch.object(peer, 'send', on_bus):
            for _ in range(2):
                host.Maintenance(peer).install(2, UID, app, tag, lambda *a, **kw: None)
        self.assertEqual(peer.flash, [app, app])

    def test_monitor_loss_during_reset_stops_transmission(self):
        peer = CentralPeer(self.lib)
        original = peer.send

        def on_bus(msg):
            original(msg)
            if peer.loader:
                peer.status = dict(peer.status, port='idle')

        with patch.object(peer, 'send', on_bus), self.assertRaisesRegex(RuntimeError,'both'):
            host.Maintenance(peer).install(2,UID,b'',0,None)
        self.assertFalse(peer.flash)

    def test_wrong_uid_never_begins(self):
        peer = CentralPeer(self.lib)
        peer.loader = True
        with self.assertRaisesRegex(RuntimeError, 'UID mismatch'):
            host.Maintenance(peer).install(2,b'0'*12,b'',0,None)
        self.assertEqual(peer.flash,[])

    def test_no_send_if_power_enabled(self):
        peer = CentralPeer(self.lib)
        peer.status = dict(peer.status,motor_en=1)
        with patch.object(peer,'send') as send, self.assertRaisesRegex(RuntimeError,'motor_en'):
            host.Maintenance(peer).install(2,UID,b'',0,None)
        send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
