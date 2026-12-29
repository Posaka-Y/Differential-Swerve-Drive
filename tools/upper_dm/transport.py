"""One dedicated process per verified Linux DM adapter. Default to observation."""

import hashlib
import os
import queue
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from .link import SDK_HASH, Direct, Fragments, load_uid, wrap

HEADER_HASH = "05941f0b792cdb706b45dd03b36e7b000feb45d533866bfab89ae14db60d1bb0"
SOURCE = Path(__file__).with_name("j301_transport.cpp")
QUERIES = {b"PING", b"STAT", b"DIAG", b"ZSTA", b"RSTA"}


def paths(robot):
    root = Path(robot).expanduser() / ".local/firmware"
    sdks = [
        p
        for p in (root / "tests").glob("*upper-j301*/**/libdm_device.so")
        if hashlib.sha256(p.read_bytes()).hexdigest() == SDK_HASH
    ]
    records = [p for p in (root / "deployments").glob("upper-swd-*") if (p / "uid.bin").is_file()]
    if len(sdks) != 1 or len(records) != 1:
        raise RuntimeError("expected one verified DM SDK and one upper SWD enrollment")
    load_uid(records[0])
    return sdks[0], records[0]


def build_helper(library, build=None):
    sdk = Path(library).resolve()
    if hashlib.sha256(sdk.read_bytes()).hexdigest() != SDK_HASH:
        raise ValueError("unverified DM SDK")
    if hashlib.sha256(sdk.with_name("dmcan.h").read_bytes()).hexdigest() != HEADER_HASH:
        raise ValueError("unverified dmcan.h")
    folder = Path(build) if build else SOURCE.parents[2] / "firmware/build/ob-j301"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "j301_transport"
    tmp = folder / f"j301_transport.{os.getpid()}"
    subprocess.run(
        [
            "g++",
            "-O2",
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            str(sdk.parent),
            str(SOURCE),
            str(sdk),
            "-pthread",
            "-ldl",
            f"-Wl,-rpath,{sdk.parent}",
            "-Wl,--export-dynamic-symbol=nanosleep",
            "-Wl,--export-dynamic-symbol=libusb_bulk_transfer",
            "-o",
            str(tmp),
        ],
        check=True,
    )
    tmp.replace(target)
    return target


class Rx:
    def __init__(self, sock):
        self.sock = sock

    def get_nowait(self):
        try:
            data = self.sock.recv(16, socket.MSG_DONTWAIT)
        except BlockingIOError as exc:
            raise queue.Empty from exc
        if len(data) != 8:
            raise RuntimeError("J301 transport closed or adapter error")
        return data


class J301:
    def __init__(self, library, uid, *, control=False, build=None):
        self.uid, self.control = uid, control
        self.helper = build_helper(library, build)
        self.fragments = Fragments()

    def __enter__(self):
        adapters = [
            p.parent
            for p in Path("/sys/bus/usb/devices").glob("*/idVendor")
            if p.read_text().strip() == "34b7"
        ]
        if len(adapters) != 1 or (adapters[0] / "idProduct").read_text().strip() != "6877":
            raise RuntimeError("need one DM-USB2FDCAN")
        dev = adapters[0]
        self.restore_cdc = (dev.with_name(dev.name + ":1.3") / "driver").exists()
        port = (
            Path("/dev/bus/usb")
            / f"{int((dev / 'busnum').read_text()):03d}"
            / f"{int((dev / 'devnum').read_text()):03d}"
        )
        for path in (port, *[Path("/dev") / p.name for p in dev.glob("*/tty/ttyACM*")]):
            if subprocess.run(["fuser", str(path)], capture_output=True, check=False).returncode != 1:
                raise RuntimeError("DM adapter is in use")
        self.sock, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.frames = Rx(self.sock)
        self.proc = None
        try:
            with child:
                self.proc = subprocess.Popen(
                    [str(self.helper), str(child.fileno()), "control" if self.control else "observe"],
                    pass_fds=[child.fileno()],
                    stdout=subprocess.DEVNULL,
                )
            self.sock.settimeout(3)
            if self.sock.recv(16) != b"READY":
                raise RuntimeError("DM adapter version, bitrate or channel check failed")
            self.sock.setblocking(False)
            return self
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise

    def send(self, packet):
        if len(packet) != 32 or packet[12:24] != self.uid or packet[24:] != b"RZ01UPD1":
            raise ValueError("invalid J301 envelope")
        if not self.control and (packet[:4] not in QUERIES or packet[8:12] != bytes(4)):
            raise ValueError("read-only J301 session")
        try:
            if self.sock.send(struct.pack("<q", time.monotonic_ns()) + wrap(packet)) != 43:
                raise RuntimeError("short J301 write")
        except OSError as exc:
            raise RuntimeError("DM adapter disconnected") from exc

    def __exit__(self, kind, *_):
        self.sock.close()
        rc = 0
        try:
            if self.proc is not None:
                try:
                    rc = self.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
                    raise RuntimeError("DM channel did not close")
        finally:
            if self.restore_cdc:
                Direct.attach_cdc()
        if kind is None and rc:
            raise RuntimeError(f"J301 transport exited with status {rc}")
