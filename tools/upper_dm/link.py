"""Direct upper J301 link over DaMiao DM-USB2FDCAN (app 1005, Linux x86-64 SDK 1.1.0).

Copied from tools/linux/upper_dm_bus.py of the 12/17 upper runs (upper-z-encoder-watch /
can-maintenance) with its maintenance-packet helpers, so the V3 tree needs no V2 tooling.
"""

import ctypes as ct
import hashlib
import queue
import struct
import time
from pathlib import Path

import json
import zlib

# Maintenance request: op, nonce, arg, uid(12)+"RZ01", "UPD1" (drive_can_update.REQUEST).
REQUEST = struct.Struct("<4sII16s4s")


def wrap(packet):
    return packet + struct.pack("<I", zlib.crc32(packet))[:3]


class Fragments:
    """One outstanding J301 reply. SDK callbacks may arrive out of CAN order."""

    def __init__(self):
        self.reordered = 0
        self.reset()

    def reset(self):
        self.parts = {}
        self.start = None
        self.reject = ""

    def feed(self, data, now):
        if len(data) != 8 or not 0xE0 <= data[0] <= 0xE4:
            return None
        part = data[0] - 0xE0
        if self.start is None:
            self.start = now
        if part in self.parts or not 0 <= now - self.start <= 0.1:
            self.reject = "duplicate" if part in self.parts else "expired"
            self.parts.clear()
            self.start = None
            return None
        self.parts[part] = data[1:]
        if len(self.parts) != 5:
            return None
        packet = b"".join(self.parts[i] for i in range(5))
        reordered = tuple(self.parts) != (0, 1, 2, 3, 4)
        self.reset()
        if wrap(packet[:32]) != packet:
            self.reject = "CRC"
            return None
        self.reordered += int(reordered)
        return packet[:32]


def load_uid(folder):
    """Upper F405 UID from the Git-external SWD enrollment record (uid.bin + record.json)."""
    folder = Path(folder)
    record = json.loads((folder / "record.json").read_text())
    uid = (folder / "uid.bin").read_bytes()
    if (len(uid) != 12 or uid in (bytes(12), b"\xff" * 12) or record.get("uid") != uid.hex()
            or record.get("phase") != "install_verified"):
        raise ValueError("wrong upper enrollment record or UID (needs a verified installation)")
    return uid

SDK_HASH = "bec4ca4421f5366c90fa11cc34f2f683ed71a6372e15c265e7e4b17e720607dd"
PTR = ct.c_void_p
CB = ct.CFUNCTYPE(None, PTR, PTR)


class Direct:
    """Only sends 5-fragment packets to node 5, never raw motor traffic."""

    def __init__(self, library):
        if hashlib.sha256(library.read_bytes()).hexdigest() != SDK_HASH:
            raise ValueError("unexpected SDK, use the tested Linux x86-64 library")
        self.lib = ct.CDLL(str(library.resolve()))
        self.ctx = PTR()
        self.dev = PTR()
        self.opened = False
        self.frames = queue.Queue()
        self.cb = CB(self.receive)
        self.err = CB(lambda *_: self.frames.put(None))
        self.fragments = Fragments()

    def receive(self, _, ptr):
        if not ptr:
            self.frames.put(None)
            return
        data = ct.string_at(ptr, 24)
        # Packed SDK header. Exclude TX echoes, extended, RTR, CAN FD and non-DLC8.
        if int.from_bytes(data[:4], "little") == 0x6D5 and not data[12] and data[13] & 0xF7 == 0x80:
            self.frames.put(data[16:])

    def __enter__(self):
        adapters = [
            p for p in Path("/sys/bus/usb/devices").glob("*/idVendor") if p.read_text().strip() == "34b7"
        ]
        if len(adapters) != 1 or adapters[0].with_name("idProduct").read_text().strip() != "6877":
            raise RuntimeError("expected exactly one DM-USB2FDCAN 34b7:6877")
        dev = adapters[0].parent
        self.restore_cdc = (dev.with_name(dev.name + ":1.3") / "driver").exists()
        lib = self.lib
        for name in (
            "get",
            "open",
            "get_channel_baudrate",
            "enable_channel",
            "disable_channel",
            "send_can",
        ):
            getattr(lib, "dmcan_device_" + name).restype = ct.c_bool
        try:
            lib.dmcan_context_create(ct.byref(self.ctx))
            if (
                not self.ctx
                or lib.dmcan_find_devices(self.ctx) != 1
                or not lib.dmcan_device_get(self.ctx, ct.byref(self.dev), 0)
                or not self.dev
                or not lib.dmcan_device_open(self.dev)
            ):
                raise RuntimeError("DM device unavailable")
            info = ct.create_string_buffer(128)
            lib.dmcan_device_get_version(self.dev, info, ct.c_size_t(len(info)))
            if info.value != b"app v1.0.0.5":
                raise RuntimeError("unverified adapter firmware")
            buf = ct.create_string_buffer(18)
            if not lib.dmcan_device_get_channel_baudrate(self.dev, 0, buf):
                raise RuntimeError("cannot read CAN configuration")
            channel, fd, rate, _, sp, _ = struct.unpack("<BBIIff", buf.raw)
            if channel or fd or rate != 1000000 or abs(sp - 0.75) > 0.001:
                raise RuntimeError("expected channel 0, classic CAN 1 Mbps, sample point 75%")
            lib.dmcan_device_hook_recv_callback(self.dev, self.cb)
            lib.dmcan_device_hook_err_callback(self.dev, self.err)
            self.opened = lib.dmcan_device_enable_channel(self.dev, 0)
            if not self.opened:
                raise RuntimeError("channel open failed")
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        closed = not self.opened or self.lib.dmcan_device_disable_channel(self.dev, 0)
        if self.ctx:
            self.lib.dmcan_context_destroy(self.ctx)
        # SDK release order can leave the CDC pair unbound on Linux.
        if self.restore_cdc:
            self.attach_cdc()
        if not closed:
            raise RuntimeError("channel close failed")

    @staticmethod
    def attach_cdc():
        usb = ct.CDLL("libusb-1.0.so.0")
        ctx = PTR()
        if usb.libusb_init(ct.byref(ctx)) == 0:
            usb.libusb_open_device_with_vid_pid.restype = PTR
            d = PTR(usb.libusb_open_device_with_vid_pid(ctx, 0x34B7, 0x6877))
            if d:
                if usb.libusb_kernel_driver_active(d, 3) == 0:
                    usb.libusb_attach_kernel_driver(d, 3)
                usb.libusb_close(d)
            usb.libusb_exit(ctx)

    def send(self, packet):
        if len(packet) != 32 or packet[-4:] != b"UPD1":
            raise ValueError("invalid maintenance request")
        data = wrap(packet)
        for i in range(5):
            payload = bytes([0xE0 + i]) + data[7 * i : 7 * i + 7]
            if not self.lib.dmcan_device_send_can(self.dev, 0, 0x6B5, 0, 0, 0, 0, 8, payload):
                raise RuntimeError("USB transfer failed")

    def poll(self):
        try:
            data = self.frames.get(timeout=0.02)
        except queue.Empty:
            return None
        if data is None:
            raise RuntimeError("adapter error")
        return self.fragments.feed(data, time.monotonic())
