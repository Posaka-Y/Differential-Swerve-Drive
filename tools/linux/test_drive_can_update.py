"""Exercise the sender against the actual drive wire state machine, with fake Flash and USB."""
import collections
import ctypes as ct
from pathlib import Path
import struct
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from can import Message
import drive_can_update as host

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
        host.Maintenance(peer).install(2, UID, app, peer.tag,
                                       lambda phase, **fields: phases.append(phase))
        self.assertEqual(peer.flash,[app])
        self.assertEqual(phases,['identified','transferred','flash_verified','application_hello'])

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
