"""Inject CAN3 register transitions into the linked central loop. No devices."""
from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R2
from test_rotation_arm import (BUILD, CAN, CONSTANTS_HASH, FLASH, GPIOC, MSGRAM, RAM, Central,
                               UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, link, power_trial)
from tools.current_size import records

BASE = CAN + 0x400
FQS, BRP, BAR, BCR, BTO, BCF = range(BASE+0xc4, BASE+0xdc, 4)


def stage(c, ident):
    # Call the same CentralIO enqueue function used by drive() between ticks.
    u = c.u
    saved = u.context_save()
    u.reg_write(UC_ARM_REG_LR, FLASH+5)
    u.reg_write(UC_ARM_REG_R0, ident)
    u.reg_write(UC_ARM_REG_R1, RAM+0x12000)
    u.reg_write(UC_ARM_REG_R2, {0x10: 8, 0x21: 24}.get(ident, 32 if ident >= 0x431 else 48))
    c.word(RAM+0x12010, 42)
    u.emu_start(c.sym["_ZL4can3tPKvh"] | 1, FLASH+4, count=10000)
    assert u.reg_read(UC_ARM_REG_PC) == FLASH+4 and u.reg_read(UC_ARM_REG_R0)
    u.context_restore(saved)


def board():
    c = Central(BUILD)
    c.rx.extend(link.encode(link.HELLO, 1, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0)))
    c.rx.extend(link.encode(link.TRACE_ENABLE, 2, (9).to_bytes(8, "little")))
    c.poll()
    c.set_time(1)
    c.poll()
    return c


def event(c):
    c.set_time(6)
    for _ in range(4):
        c.poll()
    events = [link.LAYOUT[k].unpack(b) for p in c.usb for k, b in records(p) if k == link.TRACE_TX]
    assert len(events) == 1, events
    return events[0]


def main():
    ids = [0x231, 0x232, 0x233, 0x21, 0x431, 0x432, 0x433]
    for first in range(3):
        c = board()
        c.word(FQS, 3 | first << 16)
        for ident in ids:
            stage(c, ident)
        c.delay_add = True
        c.poll()
        assert c.adds == [7]
        c.word(BAR, 2)  # scan outstanding, stale BTO from previous use
        c.poll()
        c.word(BAR, 0)
        c.word(BRP, 4)
        c.word(BTO, 3)
        c.poll()
        assert c.adds == [7]
        c.word(BRP, 0)
        c.word(BTO, 7)
        c.poll()
        assert c.adds == [7, 1 << first]
        c.poll()
        assert len(c.tx) == 4  # COMMIT add still pending
        c.delay_add = False
        c.poll()
        assert c.adds == [7, 1 << first, 7] and [i for i, _ in c.tx] == ids

    c = board()
    for ident in ids[:4]:
        stage(c, ident)
    c.delay_add = True
    c.poll()
    c.word(BAR, 0)
    c.word(BTO, 5)
    c.word(BCF, 2)
    c.poll()
    assert c.adds == [7]
    row = event(c)
    assert row[1] == 42 and row[5:13] == (0x232, 2, 2, 4, 7, 0, 5, 2), row

    # Interrupt the copy of element 2. No partial TXBAR even if the pin
    # changes back before the following poll.
    for reg, value, reason in ((GPIOC+16, 5, 4), (BASE+0x44, 128, 5), (0xe000e018, 15999, 3)):
        c = board()
        for ident in ids[:4]:
            stage(c, ident)
        def interrupt(*args):
            if reason == 3:
                c.set_time(4)
            c.word(reg, value)
        addr = MSGRAM + 0x350 + 158*4 + 72
        c.u.hook_add(UC_HOOK_MEM_WRITE, interrupt, begin=addr, end=addr)
        c.poll()
        c.word(reg, 4 if reason == 4 else 0)
        assert not c.adds and event(c)[6] == reason

    # Cancellation while BAR is delayed, then BRP appears. Even a late
    # successful transmission (BCF+BTO) must never release the old COMMIT.
    for size in (3, 4):
        c = board()
        for ident in ids[:4]:
            stage(c, ident)
        c.delay_add = True
        c.poll()
        if size == 4:
            c.word(BAR, 0)
            c.poll()
        mask = c.adds[-1]
        c.word(GPIOC+16, 5)
        c.poll()
        assert c.word(BCR) == mask
        c.word(BCR, 0)
        c.word(BAR, 0)
        c.word(BRP, mask)
        stage(c, 0x10)
        c.poll()
        assert c.word(BCR) == mask and len(c.tx) == size
        c.word(BRP, 0)
        c.word(BCF, mask)
        c.poll()
        assert len(c.tx) == size
        c.word(BCR, 0)
        c.delay_add = False
        c.poll()
        assert [i for i, _ in c.tx] == ids[:size] + [0x10]

    for elapsed, pending, reason in ((2999, 0, 0), (3000, 0, 6), (3000, 1, 1)):
        c = board()
        stage(c, 0x231)
        c.delay_add = True
        c.poll()
        c.delay_add = False
        c.word(BRP, pending)
        c.word(BTO, 1-pending)
        c.set_time(1+elapsed//1000)
        c.word(0xe000e018, 15999-16*(elapsed % 1000))
        c.poll()
        assert c.word(BCR) == pending
        row = event(c)
        assert row[2:7] == (elapsed, elapsed, 0 if reason else elapsed, 0x231, reason), row

    for elapsed, reason in ((2999, 0), (3000, 6)):
        c = board()
        for ident in ids:
            stage(c, ident)
        c.delay_add = True
        for _ in range(3):
            c.word(BAR, 0)
            c.poll()
        assert c.adds == [7, 1, 7]
        c.delay_add = False
        c.set_time(1+elapsed//1000)
        c.word(0xe000e018, 15999-16*(elapsed % 1000))
        c.poll()
        row = event(c)
        assert row[5:10] == (0x433, reason, 7, 7, 7), row

    for register, value, reason in ((FQS, 1 << 21, 3), (GPIOC+16, 5, 4), (BASE+0x44, 128, 5)):
        c = board()
        stage(c, 0x231)
        c.delay_add = True
        c.word(register, value)
        c.poll()
        c.set_time(4)
        c.poll()
        c.word(register, 4 if register == GPIOC+16 else 0)
        assert not c.tx and event(c)[6] == reason
    for register, value in ((FQS, 2), (BASE+0xc0, 1 << 24)):
        c = board()
        for ident in ids[:4]:
            stage(c, ident)
        c.word(register, value)
        c.poll()
        assert not c.adds

    # Real tick and coil logic, held in Ready. Refuse every FIFO group
    # for three successive control periods, then restore free space.
    rig = power_trial(release=None)
    c = rig.central
    c.word(FQS, 1 << 21)
    for miss in range(3):
        for ident in ids[:4]:
            stage(c, ident)
        rig.advance(5)
        assert c.coil == (miss < 2), (rig.ms, miss, c.coil)
    c.word(FQS, 3)
    rig.advance(20)
    assert not c.coil
    print("CAN3 delayed add, pending, partial cancel, boundary, FIFO, estop and bus-off OK")


if __name__ == "__main__":
    main()
