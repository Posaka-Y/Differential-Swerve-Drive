"""Offline G474 reset, CAN interrupts and journal rollover with strict ARM alignment."""
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import unicorn as uc
from unicorn import arm_const as arm

FW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FW.parent))
from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as wire

CENTRAL = FW / "build/canonical-relay/central_v3_g474"
FLASH, RCC, CTRL, DWT = 0x08000000, 0x40021000, 0x40022000, 0xe0001000
ALT, PRIMARY, CALIB = 0x7e800, 0x7f000, 0x7f800
EMPTY = b"\xff" * 2048


def drive_tag():
    if "--candidate" in sys.argv:
        if CENTRAL.with_suffix(".build_id").read_text().strip()[:8] in ("5d8efb4a", "7f64ec67"):
            from tools.firmware_v3 import images
            return images.read_image(images.DRIVE_R6).tag
        data = (FW / "build/canonical-can/drive_v3_can_g474.bin").read_bytes()
        return struct.unpack_from("<I", data, 0x21c)[0]
    return 0xc4144fb8


def scan(stem):
    directory = os.environ.get("ARM_TOOLCHAIN_BIN")
    if not directory:
        installed = shutil.which("arm-none-eabi-objdump")
        if installed:
            directory = Path(installed).parent
        else:
            common = subprocess.check_output(
                ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=FW, text=True)
            directory = Path(common.strip()).parent / "tmp/arm-toolchain/usr/bin"
    elf = stem.with_suffix(".elf")
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "image.bin"
        subprocess.run([Path(directory) / "arm-none-eabi-objcopy", "-O", "binary", elf, raw], check=True)
        assert raw.read_bytes() == stem.with_suffix(".bin").read_bytes(), "stale ELF or BIN"
    dump = subprocess.check_output([Path(directory) / "arm-none-eabi-objdump",
                                    "-d", "-M", "reg-names-std", elf], text=True)
    accesses, offsets = {}, {}
    counts = Counter()
    for line in dump.splitlines():
        fields = line.split("\t")
        if len(fields) < 4 or not fields[0].endswith(":"):
            offsets.clear()
            continue
        pc = int(fields[0][:-1], 16)
        op, args = fields[2].strip().split(".")[0], fields[3].strip()
        match = re.fullmatch(r"(vldr|vstr|ldrd|strd)(?:eq|ne|cs|cc|mi|pl|vs|vc|hi|ls|ge|lt|gt|le|lo|hs)?", op)
        if match:
            mem = re.search(r"\[(\w+)(?:, #(-?\d+))?\]", args)
            assert mem, line
            base, imm = mem.groups()
            assert int(imm or 0) % 4 == 0 and base not in offsets, (line, offsets.get(base))
            accesses[pc] = getattr(arm, "UC_ARM_REG_" + base.upper())
            counts[match[1]] += 1
        # Track immediate base formation across intervening instructions.
        dest = args.split(",")[0]
        if not op.startswith(("str", "vstr", "cmp", "tst")):
            offsets.pop(dest, None)
        if op in ("add", "adds", "addw", "sub", "subs", "subw") and ", #" in args:
            if int(args.split("#")[1].split(",")[0], 0) % 4:
                offsets[dest] = line
        if op in ("b", "bl", "bx", "blx"):
            offsets.clear()
    assert len(accesses) == len(re.findall(r"\t(?:vldr|vstr|ldrd|strd)\w*(?:\.\w+)?\t", dump)) > 0
    print(stem.name, len(accesses), dict(counts), "unaligned=0")
    return accesses


def record(k):
    return struct.pack("<QQ", k, k ^ 0xffffffffffffffff)


def boot(image, number, accesses):
    u = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB | uc.UC_MODE_MCLASS)
    u.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M4)
    for addr, size in [(FLASH, 0x80000), (0x20000000, 0x18000), (0x40000000, 0x30000),
                       (0x48000000, 0x2000), (DWT, 4096), (0xe000e000, 8192)]:
        u.mem_map(addr, size)
    u.mem_write(FLASH, image)
    symbols = {s[2]: int(s[0], 16) for line in CENTRAL.with_suffix(".symbols").read_text().splitlines()
               if len(s := line.split()) == 3}

    def word(a, value=None):
        if value is None:
            return int.from_bytes(u.mem_read(a, 4), "little")
        u.mem_write(a, value.to_bytes(4, "little"))

    def sym(part):
        addr, = [v for k, v in symbols.items() if part in k]
        return addr

    ms = symbols["milliseconds"]
    word(CTRL+32, 1 << 22)
    word(RCC, 0x300)
    word(RCC+8, 5)
    word(RCC+0x98, 2)
    word(0x40007000, 0x200)
    word(0x48000810, 4)
    word(0x400068d8, 7)
    feeds, ticks, erased, coil = [], [], [], []
    checked = 0
    clock_test = False

    def read(cpu, kind, a, size, value, user):
        nonlocal clock_test
        if a == RCC:
            word(a, word(a) | (word(a) & 0x1010000) << 1)
        elif a == RCC+8:
            word(a, (word(a) & ~12) | (word(a) & 3) << 2)
        elif a == CTRL+16:
            word(a, 0)  # W1C
        elif a == CTRL+20:
            word(a, word(a) & ~(1 << 16))
        elif a == 0xe000e018:
            word(a, 15999)
        elif a == ms and word(DWT) & 1 and not clock_test:
            word(ms, word(ms)+1)
        elif a == DWT+4:
            word(a, word(a)+512000)
            clock_test = word(a) == 1024000

    def write(cpu, kind, a, size, value, user):
        if a == CTRL+20 and value & (1 << 16):
            assert value & 0x802 == 0x802
            page = 0x40000 + ((value >> 3) & 127)*2048
            assert page in (PRIMARY, ALT)
            erased.append(page)
            u.mem_write(FLASH+page, EMPTY)
        elif FLASH <= a < FLASH+0x80000:
            assert FLASH+ALT <= a < FLASH+CALIB and word(CTRL+20) & 1
            assert size == 4 and word(a) == 0xffffffff
        elif a == 0x48000818:
            coil.append(value)
            assert not value & 2, "coil energized"
        elif a == 0x40003000 and value == 0xaaaa:
            feeds.append(word(ms))
            if ticks:
                word(ms, word(ms)+5)
                if len(ticks) == 21:
                    u.emu_stop()

    for a in (RCC, RCC+8, CTRL+16, CTRL+20, ms, DWT+4, 0xe000e018):
        u.hook_add(uc.UC_HOOK_MEM_READ, read, begin=a, end=a)
    for a in (CTRL+20, 0x48000818, 0x40003000):
        u.hook_add(uc.UC_HOOK_MEM_WRITE, write, begin=a, end=a)
    u.hook_add(uc.UC_HOOK_MEM_WRITE, write, begin=FLASH, end=FLASH+0x7ffff)

    fault = {word(FLASH+4*i) & ~1 for i in (2, 3, 4, 5, 6)} | {symbols["Default_Handler"]}
    required = ["Reset_Handler", "SystemInit", "drive_jig_next_boot", "fdcan_init", "fdcan_rx_start",
                "dsd_usb_init", "CentralAppC1", "ina4poll", "ina8snapshot"]
    watched = {sym(k): k for k in required}
    seen = Counter()
    can1, can3, tick, encode = map(sym, ("7can1_rx", "7can3_rx", "4tickEy", "host6encode"))
    received, emitted = set(), set()
    hello = wire.encode(wire.HELLO, 1, wire.LAYOUT[wire.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
    reg = u.reg_read

    def code(cpu, pc, size, user):
        nonlocal checked, hello
        assert pc not in fault, hex(pc)
        if pc in accesses:
            base = accesses[pc]
            # Literal loads use Align(PC+4,4). All encoded displacements are scaled by four.
            assert base == arm.UC_ARM_REG_PC or reg(base) % 4 == 0, (hex(pc), hex(reg(base)))
            checked += 1
        if pc in watched:
            seen[watched[pc]] += 1
        if pc == symbols["usb_read"] and hello:
            u.mem_write(reg(arm.UC_ARM_REG_R0), bytes(hello))
            u.reg_write(arm.UC_ARM_REG_R0, len(hello))
            u.reg_write(arm.UC_ARM_REG_PC, reg(arm.UC_ARM_REG_LR))
            hello = None
        elif pc == tick:
            ticks.append(reg(arm.UC_ARM_REG_R2))
        elif pc in (can1, can3):
            received.add((pc, word(reg(arm.UC_ARM_REG_SP)) & 0xffff))
        elif pc == encode:
            emitted.add(reg(arm.UC_ARM_REG_R0))

    u.hook_add(uc.UC_HOOK_CODE, code)

    def run(start, stop):
        u.emu_start(start | 1, stop, count=1500000)
        assert reg(arm.UC_ARM_REG_PC) == stop or len(ticks) == 21, (hex(reg(arm.UC_ARM_REG_PC)), seen, ticks)

    u.reg_write(arm.UC_ARM_REG_SP, word(FLASH))
    loop = sym("10poll_estop")
    run(word(FLASH+4), loop)
    assert clock_test and u.mem_read(sym("hse_clock"), 1) == b"\1"
    # Deliver IRQs between constructor and first loop, restoring interrupted registers.
    def irq(bus, frames):
        can = 0x40006000 + bus*0x400
        fifo = 0x4000a400 + 44*4 + (bus-1)*0x350
        for slot, (ident, payload) in enumerate(frames):
            flags = {8: 8, 16: 10, 32: 13, 64: 15}[len(payload)] << 16
            u.mem_write(fifo+72*slot, struct.pack("<II", ident << 18, flags | (0x300000 if bus == 2 else 0)) + payload)
        word(can+0x90, len(frames))

        def ack(cpu, kind, addr, size, index, user):
            word(can+0x90, (index+1) << 8 | (len(frames)-index-1))

        hook = u.hook_add(uc.UC_HOOK_MEM_WRITE, ack, begin=can+0x94, end=can+0x94)
        ctx = u.context_save()
        u.reg_write(arm.UC_ARM_REG_LR, FLASH+5)
        run(symbols[f"FDCAN{bus}_IT0_IRQHandler"], FLASH+4)
        u.context_restore(ctx)
        u.hook_del(hook)
        assert word(can+0x90) & 127 == 0

    irq(2, [(0x2b1, bytes(16)+struct.pack("<QI", 1, 1)+bytes(36)), (0x2d1, bytes(16)),
            (0x401, struct.pack("<QIIIBBHII", 1, drive_tag(), 3, CONSTANTS_HASH, 1, 7, 0, 0, 0))])
    ids = [0x300, 0x301, 0x302, 0x303, 0x374, 0x686]
    for group in (ids[:3], ids[3:]):
        irq(3, [(i, bytes(8)) for i in group])
    run(loop, FLASH+4)
    assert received == {(can1, i) for i in ids} | {(can3, i) for i in (0x2b1, 0x2d1, 0x401)}, received
    assert {wire.POWER_DIAG, wire.LED_DIAG, wire.PEER_DIAG} <= emitted, emitted
    assert ticks == list(range(0, 100001, 5000)) and feeds[1:] == list(range(feeds[1], feeds[1]+105, 5))
    assert all(seen[k] for k in required) and seen["fdcan_init"] == 2 and seen["ina8snapshot"] == 2, seen
    assert 2 << 16 in coil and word(0x40003000) == 0xaaaa
    assert checked and erased == ([PRIMARY] if number == 257 else [])
    pos = {129: ALT, 130: ALT+16, 257: PRIMARY}[number]
    expected = bytearray(image)
    if erased:
        expected[PRIMARY:CALIB] = EMPTY
    expected[pos:pos+16] = record(number)
    assert u.mem_read(FLASH, len(image)) == expected
    print(f"boot={number} at {FLASH+pos:#x} ticks=21 feeds=21 HSE=1 coil=off checked={checked} faults=0")
    return bytes(expected)


def main():
    assert uc.__version__.startswith("2.")
    accesses = scan(CENTRAL)
    for stem in ("drive_v3_can_g474", "odom_v3_can_f405"):
        scan(FW / "build/canonical-can" / stem)
    data = CENTRAL.with_suffix(".bin").read_bytes()
    assert b"DSD Central V3" in data and all(struct.pack("<I", t) in data for t in (drive_tag(), 0xe081dc9c))
    if "--candidate" not in sys.argv:
        release = FW / "releases/central-v3-can-relay-20261221-r11/artifacts/central_v3_g474.bin"
        assert data == release.read_bytes()
    image = data.ljust(PRIMARY, b"\xff") + b"".join(map(record, range(1, 129))) + b"\xa5"*2048
    # Execute only the offline backup check from the DFU script.
    script = (FW / "canonical/flash_central_dfu.sh").read_text()
    check = script.split('python3 - "$work/before.bin"')[1].split("\n", 1)[1].split("\nEOF")[0]
    output = subprocess.check_output([sys.executable, "-c", check, "/dev/stdin"], input=image).decode()
    assert "highest=128" in output
    print(output, end="")
    image = boot(image, 129, accesses)
    image = boot(image, 130, accesses)
    image = image[:ALT] + b"".join(map(record, range(129, 257))) + image[PRIMARY:]
    boot(image, 257, accesses)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    main()
