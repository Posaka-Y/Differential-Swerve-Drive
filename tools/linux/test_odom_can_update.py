"""Real F405 transport and state machine with a fake Flash callback."""
import ctypes as ct
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_drive_can_update import INSTALL, UID
import odom_can_update as host

REL = host.ROOT/'firmware/releases/odom-can-dev10'


class ClassicPeer:
    status = dict(port='odom-update',motor_en=0,can_ready=1,estop_n=0,usb_fault_n=1)
    status_at = property(lambda self: host.time.monotonic())
    check = host.OdomBus.check

    def __init__(self, lib):
        self.lib = lib
        self.state = ct.create_string_buffer(66000)
        self.packet = ct.create_string_buffer(64)
        self.callback = INSTALL(self.install)
        self.images = []
        self.decoder = host.Decoder()
        self.frames = []
        self.count = 0
        self.running = False
        self.drop = {b'DATA',b'DONE'}

    def install(self, src, size, crc):
        self.images.append(bytes(src[:size]))
        return True

    def command(self, line):
        assert line.startswith('ou ')
        raw = bytes.fromhex(line[3:])
        assert len(raw)==35
        for i in range(5):
            frame = bytes([0xe0+i])+raw[7*i:7*i+7]
            if self.lib.odom_fragment(self.packet,frame,self.count):
                reply = ct.create_string_buffer(35)
                action = self.lib.update_request(self.state,ct.byref(self.packet,9),UID,True,self.callback,reply)
                if action==2:
                    self.running = True
                elif action==1:
                    if raw[:4] in self.drop:
                        self.drop.remove(raw[:4])
                        return
                    self.lib.odom_wrap(reply)
                    assert reply.raw==host.wrap(reply.raw[:32])
                    frag = host.Fragments()
                    for j in range(5):
                        result = frag.feed(bytes([0xe0+j])+reply.raw[7*j:7*j+7],0)
                        if result: self.frames.append(result)
            self.count += 100

    def poll(self):
        if self.running:
            self.decoder.ident = dict(build=self.tag, schema=2,config=5,who_am_i=0x47,selftest=0)
            self.decoder.last = {i:((113,0,5),1,1) for i in (0x304,0x314)}
        if self.frames: return self.frames.pop(0)


class OdomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        fw = host.ROOT/'firmware'
        so = tmp.name+'/odom.so'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-shared','-fPIC',
                        '-DODOM_CAN_MAINTENANCE','-I',str(fw/'include'),
                        str(fw/'src/protocol/drive_update.c'),str(fw/'src/protocol/odom_update.c'),
                        '-o',so],check=True)
        cls.lib = ct.CDLL(so)
        cls.lib.update_request.argtypes = [ct.c_void_p,ct.c_void_p,ct.c_char_p,ct.c_bool,INSTALL,ct.c_void_p]
        cls.lib.odom_fragment.argtypes = [ct.c_void_p,ct.c_char_p,ct.c_uint64]
        cls.lib.odom_fragment.restype = ct.c_bool
        cls.lib.update_valid_image.argtypes = [ct.c_char_p,ct.c_uint32]
        cls.lib.update_valid_image.restype = ct.c_bool
        cls.lib.odom_wrap.argtypes = [ct.c_void_p]

    def test_fragments(self):
        raw = host.wrap(bytes(range(32)))
        pieces = [bytes([0xe0+i])+raw[7*i:7*i+7] for i in range(5)]
        bad = pieces[-1][:-1]+bytes([pieces[-1][-1]^1])
        for order,gap in [(pieces[:3]+pieces[4:],1),(pieces[::-1],1),(pieces[:-1]+[bad],1),
                          (pieces,10000),(pieces[:2]*2+pieces[3:],1)]:
            buf = ct.create_string_buffer(64)
            dec = host.Fragments()
            for i,frame in enumerate(order):
                self.assertFalse(self.lib.odom_fragment(buf,frame,i*gap))
                self.assertIsNone(dec.feed(frame,i*gap/1e6 if gap==1 else i*.1))
            for i,frame in enumerate(pieces):
                self.assertEqual(self.lib.odom_fragment(buf,frame,1000000+i),i==4)

    def test_foreign_or_bad_vectors(self):
        _,image,_ = host.load_release(REL)
        self.assertTrue(self.lib.update_valid_image(image,len(image)))
        for pos,wrong in [(0,struct.pack('<I',0x20018000)),(4,struct.pack('<I',0x08000001)),
                          (512,b'DSD-G474RE-RC-V1'),(512,b'DSD-F405-UPPR-V1')]:
            data = image[:pos]+wrong+image[pos+len(wrong):]
            self.assertFalse(self.lib.update_valid_image(data,len(data)))

    def test_power_and_uid(self):
        peer = ClassicPeer(self.lib)
        updater = host.OdomUpdater(peer)
        with patch.dict(peer.status,motor_en=1), self.assertRaises(RuntimeError):
            updater.install(4,UID,b'',0,None)
        self.assertEqual(peer.count,0)
        with self.assertRaisesRegex(RuntimeError,'UID mismatch'):
            updater.install(4,bytes(12),b'',0,None)
        self.assertFalse(peer.images)

    def test_real_image_and_ack_loss(self):
        _,image,tag = host.load_release(REL)
        peer = ClassicPeer(self.lib)
        peer.tag = f'{tag:08x}'
        updater = host.OdomUpdater(peer)
        real = host.time.monotonic
        with patch('drive_can_update.time.monotonic',side_effect=lambda:real()*100):
            updater.install(4,UID,image,tag,lambda *args,**fields:None)
        self.assertEqual(peer.images,[image])
        self.assertEqual(updater.retries,dict(DATA=1,DONE=1))
        self.assertEqual(updater.boots[4],(113,tag))


if __name__ == '__main__':
    unittest.main()
