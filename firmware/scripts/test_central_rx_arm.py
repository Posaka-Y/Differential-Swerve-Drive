"""Run the linked G474 sensor interrupt and main-loop queue on Unicorn. No device access."""

import struct
from collections import deque
from pathlib import Path

from unicorn import UC_ARCH_ARM, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP,
    UC_CPU_ARM_CORTEX_M4,
)

BUILD = Path(__file__).resolve().parents[1] / "build/canonical-relay"
FLASH, RAM, FDCAN2, FDCAN3 = 0x08000000, 0x20000000, 0x40006800, 0x40006C00
FIFO = 0x4000A400 + 44 * 4
SAMPLE = RAM + 0x12000


def main():
    u = Uc(UC_ARCH_ARM, UC_MODE_MCLASS | UC_MODE_THUMB)
    u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
    for addr, size in [(FLASH, 0x80000), (RAM, 0x18000), (0x40000000, 0x10000), (0xE000E000, 0x2000)]:
        u.mem_map(addr, size)
    u.mem_write(FLASH, (BUILD / "central_v3_g474.bin").read_bytes())
    symbols = {}
    for line in (BUILD / "central_v3_g474.symbols").read_text().splitlines():
        words = line.split()
        if len(words) == 3:
            symbols[words[2]] = int(words[0], 16)

    def word(addr, value=None):
        if value is None:
            return struct.unpack("<I", u.mem_read(addr, 4))[0]
        u.mem_write(addr, struct.pack("<I", value))

    for irq, name in [(19, "USB_HP"), (20, "USB_LP"), (42, "USBWakeUp"),
                      (86, "FDCAN2_IT0"), (88, "FDCAN3_IT0")]:
        entry = word(FLASH + 4 * (16 + irq))
        assert entry == symbols[name + "_IRQHandler"] | 1 and entry != symbols["Default_Handler"] | 1
    for irq in (85, 87, 89):
        assert word(FLASH + 4 * (16 + irq)) == symbols["Default_Handler"] | 1
    u.reg_write(UC_ARM_REG_SP, word(FLASH))
    word(0xE000E014, 15999)
    fifo = deque()
    slot = 0
    can = FDCAN3
    enabled = []

    def read_fifo(_cpu, _kind, addr, *_):
        assert addr == can + 0x90
        word(addr, len(fifo) | slot << 8)
        if fifo:
            block = 2 if can == FDCAN3 else 1
            u.mem_write(FIFO + block * 0x350 + 72 * slot, fifo[0])

    def acknowledge(_cpu, _kind, _addr, _size, index, _):
        nonlocal slot
        assert fifo and index == slot and _addr == can + 0x94
        fifo.popleft()
        slot = (slot + 1) % 3

    for base in (FDCAN2, FDCAN3):
        u.hook_add(UC_HOOK_MEM_READ, read_fifo, begin=base+0x90, end=base+0x90)
        u.hook_add(UC_HOOK_MEM_WRITE, acknowledge, begin=base+0x94, end=base+0x94)
    u.hook_add(UC_HOOK_MEM_WRITE, lambda u, t, a, n, value, _: enabled.append(value),
               begin=0xE000E108, end=0xE000E108)

    def call(name, a=0, b=0, c=0):
        u.reg_write(UC_ARM_REG_LR, FLASH + 5)
        u.reg_write(UC_ARM_REG_R0, a)
        u.reg_write(UC_ARM_REG_R1, b)
        u.reg_write(UC_ARM_REG_R2, c)
        u.emu_start(symbols[name] | 1, FLASH + 4, count=8000)
        assert u.reg_read(UC_ARM_REG_PC) == FLASH + 4
        return u.reg_read(UC_ARM_REG_R0)

    def receive(us, frames, flags=1, bus=3):
        nonlocal can
        can = FDCAN3 if bus == 3 else FDCAN2
        assert not fifo and len(frames) <= 3
        word(symbols["milliseconds"], us // 1000)
        word(0xE000E018, 15999 - (us % 1000) * 16)
        word(can + 0x50, flags)
        fifo.extend(frames)
        call(f"FDCAN{bus}_IT0_IRQHandler")
        assert not fifo
        # Register writes are W1C on silicon.
        assert word(can + 0x50) == flags & 5
        word(can + 0x50, flags & ~5)

    def frame(n, id_bits=0, dlc=8):
        return struct.pack("<IIQ", ((0x300 + n % 4) << 18) | id_bits, dlc << 16, n)

    def pop(now):
        if call("fdcan_rx_pop", 3, now & 0xFFFFFFFF, SAMPLE):
            stamp, ident, dlc, n = struct.unpack("<IHBQ", u.mem_read(SAMPLE, 15))
            assert dlc == 8
            return stamp, ident, n
        return None

    call("fdcan_rx_start")
    assert enabled == [1 << 22, 1 << 24]
    for base in (FDCAN2, FDCAN3):
        assert word(base + 0x54) == 5 and word(base + 0x58) & 1 == 0
        assert word(base + 0x5C) & 1
    assert not pop(0)
    receive(50, [frame(0, 1 << 30), frame(1, 1 << 29), frame(2, dlc=7)])
    assert not pop(200)
    # Simulate a blocked main loop. More than three packets arrive across IRQs.
    origin = (1 << 32) - 700
    for n in range(0, 15, 3):
        receive(origin + 100*n, [frame(n+j) for j in range(3)])
    receive(origin + 1500, [frame(15), frame(16)], flags=1 | 4 | 0x100)
    assert call("fdcan_rx_losses", 3) == 2  # one hardware event and one software drop
    # Sensor queue is full. The drive queue must still deliver all three
    # 64-byte states followed by three 32-byte HELLO frames and READY.
    receive(1100, [frame(1)], bus=2)  # reject Classic on the drive link
    for dlc, size, first_id in ((15, 64, 0x2B1), (13, 32, 0x401), (14, 48, 0x421)):
        frames = [struct.pack("<II", (first_id+i)<<18, (dlc<<16) | 0x300000)
                  + bytes(range(i, i+size)) for i in range(3)]
        receive(1200+dlc, frames, bus=2)
    for dlc, size, first_id in ((15, 64, 0x2B1), (13, 32, 0x401), (14, 48, 0x421)):
        for i in range(3):
            assert call("fdcan_rx_pop", 2, 1500, SAMPLE)
            assert struct.unpack("<IHB", u.mem_read(SAMPLE, 7)) == (1200+dlc, first_id+i, size)
            assert u.mem_read(SAMPLE+7, size) == bytes(range(i, i+size))
    assert not call("fdcan_rx_pop", 2, 1500, SAMPLE)
    assert call("fdcan_rx_losses", 2) == 0
    assert pop(origin-1) is None
    for n in range(16):
        stamp = (origin + 100*(n//3)*3) & 0xFFFFFFFF
        assert pop(origin + 2000) == (stamp, 0x300+n%4, n)
    assert pop(origin+2000) is None
    for n in range(80):
        receive(10000+n, [frame(n)])
        assert pop(10000+n) == (10000+n, 0x300+n%4, n)
    assert call("fdcan_rx_losses", 3) == 2
    print("ARM G474: IRQ 86/88, independent FD and Classic queues, order, timestamp wrap and loss accounting OK")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    main()
