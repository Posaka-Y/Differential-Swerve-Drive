"""Actual F405/F303 transport and state machine with a fake Flash callback."""
import ctypes as ct
from itertools import count
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_drive_can_update import INSTALL, UID
import odom_can_update as host
import led_can_update as led

REL = host.ROOT/'firmware/releases/odom-can-dev10'
LED_REL = host.ROOT/'firmware/releases/led-can-dev5'


class ClassicPeer:
    mode = 'odom-update'
    config = 5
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
            self.decoder.ident = dict(build=self.tag, schema=2,config=self.config,who_am_i=0x47,selftest=0)
            self.decoder.last = {i:((113,0,self.config),1,1) for i in (0x304,0x314)}
        if self.frames: return self.frames.pop(0)


class TransportTests:
    target = 'ODOM'
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        fw = host.ROOT/'firmware'
        so = tmp.name+'/odom.so'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-shared','-fPIC',
                        f'-D{cls.target}_CAN_MAINTENANCE','-I',str(fw/'include'),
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


class OdomTests(TransportTests, unittest.TestCase):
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
        with patch('drive_can_update.time.monotonic', side_effect=count(10, .0005).__next__):
            updater.install(4,UID,image,tag,lambda *args,**fields:None)
        self.assertEqual(peer.images,[image])
        self.assertEqual(updater.retries,dict(DATA=1,DONE=1))
        self.assertEqual(updater.boots[4],(113,tag))

    def test_config6_application_is_certified(self):
        _,image,tag = host.load_release(REL)
        peer = ClassicPeer(self.lib)
        peer.tag = f'{tag:08x}'
        peer.config = 6
        updater = host.OdomUpdater(peer)
        with patch('drive_can_update.time.monotonic', side_effect=count(10, .0005).__next__):
            updater.install(4,UID,image,tag,lambda *args,**fields:None)
        self.assertEqual(updater.boots[4],(113,tag))


class LedPeer(ClassicPeer):
    mode = 'led-update'
    status = dict(ClassicPeer.status, port=mode)

    def poll(self):
        if self.running:
            self.decoder.feed(0x6a6, struct.pack('<I4B', self.tag,0,1,0,2),0)
            self.decoder.feed(0x686, struct.pack('<BBHHBB',1,15,8,self.decoder.seq+1,9,0),0)
        if self.frames:
            return self.frames.pop(0)


class LedTests(TransportTests, unittest.TestCase):
    target = 'LED'

    def test_real_image_and_ack_loss(self):
        _,image,tag = led.load_release(LED_REL)
        peer = LedPeer(self.lib)
        peer.tag = tag
        updater = led.LedUpdater(peer)
        events = []
        with patch('drive_can_update.time.monotonic', side_effect=count(10, .0005).__next__):
            updater.install(6,UID,image,tag,lambda phase,**fields:events.append((phase,fields)))
        self.assertEqual(peer.images,[image])
        self.assertEqual(updater.retries,dict(DATA=1,DONE=1))
        self.assertEqual(events[-1][0],'application_hello')
        self.assertEqual(events[-1][1]['display'],15)
        self.assertNotIn('boot',events[-1][1])

    def test_vectors_size_and_role(self):
        _,image,_ = led.load_release(LED_REL)
        self.assertTrue(self.lib.update_valid_image(image,len(image)))
        for pos,wrong in [(0,struct.pack('<I',0x20020000)),(4,struct.pack('<I',0x08000001)),
                          (512,b'DSD-F405-ODOM-V1')]:
            data = image[:pos]+wrong+image[pos+len(wrong):]
            self.assertFalse(self.lib.update_valid_image(data,len(data)))
        self.assertFalse(self.lib.update_valid_image(image.ljust(8193,b'\xff'),8193))
        with self.assertRaises(ValueError):
            led.load_release(REL)
        with self.assertRaises(ValueError):
            host.load_release(LED_REL)

    def test_wrong_uid_port_and_unit(self):
        peer = LedPeer(self.lib)
        updater = led.LedUpdater(peer)
        for status in (dict(port='odom-update'),dict(motor_en=1),dict(estop_n=1)):
            with patch.dict(peer.status,**status), self.assertRaises(RuntimeError):
                updater.install(6,UID,b'',0,None)
        with self.assertRaises(ValueError):
            updater.install(4,UID,b'',0,None)
        self.assertEqual(peer.count,0)
        with self.assertRaisesRegex(RuntimeError,'UID mismatch'):
            updater.install(6,bytes(12),b'',0,None)
        self.assertFalse(peer.images)

    def test_wave_fails_closed_on_resident_loader(self):
        peer = LedPeer(self.lib)
        updater = led.LedUpdater(peer, wave=True)
        with self.assertRaisesRegex(RuntimeError,'unexpected reply 1'):
            updater.install(6, UID, b'', 0, None)
        self.assertFalse(peer.images)
        self.assertEqual(peer.count, 500)

    def test_select_worker_from_running_version(self):
        peer = LedPeer(self.lib)
        updater = led.LedUpdater(peer)
        peer.decoder = led.LedDecoder()
        target = host.ROOT/'firmware/releases/led-can-tape-dev7'
        for running, incoming, expected in [(LED_REL, target, False), (target, LED_REL, True),
                                             (target, target, True)]:
            _, _, tag = led.load_release(running)
            peer.decoder.feed(0x6a6, struct.pack('<I4B', tag, 0,1,0,2),0)
            for seq in (1,2):
                peer.decoder.feed(0x686, struct.pack('<BBHHBB',1,15,7,seq,9,0),0)
            updater.select_mode(incoming, lambda phase, **fields: None)
            self.assertEqual(updater.wave, expected)
            self.assertEqual(peer.count, 0)

    def test_automatic_mode_will_not_mask_alerts(self):
        peer = LedPeer(self.lib)
        peer.decoder = led.LedDecoder()
        with patch.dict(peer.status, led_fresh=1, led_display=12), \
             patch('drive_can_update.time.monotonic', side_effect=count(0, .1).__next__), \
             self.assertRaisesRegex(RuntimeError, 'without healthy power-off'):
            led.LedUpdater(peer).select_mode(LED_REL, lambda *a, **kw: None)
        self.assertEqual(peer.count, 0)

    def test_wave_requires_uid_and_detail_two(self):
        self.run_wave_exchange(False)

    def test_wave_tape_telemetry(self):
        self.run_wave_exchange(True)

    def run_wave_exchange(self, tape):
        _,image,tag = led.load_release(LED_REL)
        peer = LedPeer(self.lib)
        peer.tag = tag
        updater = led.LedUpdater(peer, wave=True)
        state = []
        def receive(line):
            packet = bytes.fromhex(line[3:])[:32]
            if packet[:4]==b'WAVE':
                self.assertEqual(packet[8:28], bytes(4)+UID+b'WAV1')
                self.assertFalse(state)
                state.append(packet[4:8])
            elif packet[:4]==b'INFO':
                if state:
                    self.assertEqual(packet[4:8],state[0])
                    replies = {0: 2, 1: 0xafff if tape else 0x1fff}
                    if tape:
                        replies[2] = 0x3fff0061
                    detail = replies[packet[8]]
                    peer.frames.append(b'UPA1'+state[0]+b'INFO'+struct.pack('<II',0,detail)+UID)
            else:
                self.assertTrue(state)
                self.assertEqual(packet[4:8],state[0])
                self.assertNotEqual(packet[:4],b'BOOT')
                LedPeer.command(peer,line)
        events=[]
        peer.command = receive
        with patch('drive_can_update.time.monotonic', side_effect=count(10, .0005).__next__):
            updater.install(6,UID,image,tag,lambda phase,**fields:events.append((phase,fields)))
        self.assertEqual(peer.images,[image])
        self.assertEqual([phase for phase,_ in events],
                         ['identified','wave_worker','transferred','flash_verified','wave_pins']
                         + (['wave_tape'] if tape else []) + ['application_hello'])
        if tape:
            self.assertEqual(dict(events)['wave_tape'], dict(unit=6, completed=97, flow=True,
                             bar_lengths=list(range(1,13)), busy=True, dma_error=False))

    def test_led_heartbeat(self):
        d = led.LedDecoder()
        def feed(session,seq,flags=9,display=15):
            d.feed(0x686,struct.pack('<BBHHBB',1,display,session,seq,flags,0),0)
            return d.healthy()
        with patch('led_can_update.time.monotonic',return_value=3):
            d.feed(0x6a6,struct.pack('<I4B',234,0,1,0,2),0)
            self.assertFalse(feed(5,1))
            self.assertFalse(feed(5,1))
            self.assertFalse(feed(6,2))
            self.assertTrue(feed(6,3))
            self.assertFalse(feed(6,4,flags=8))
            self.assertFalse(feed(6,5,display=11))
            self.assertFalse(feed(6,6))
            self.assertTrue(feed(6,7))
        with patch('led_can_update.time.monotonic',return_value=5):
            self.assertFalse(d.healthy())


if __name__ == '__main__':
    unittest.main()
