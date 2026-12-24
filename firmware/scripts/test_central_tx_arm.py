"""Inject CAN3 register transitions into the linked central loop. No devices."""
from unicorn.arm_const import UC_ARM_REG_R2
from test_rotation_arm import (BUILD, CAN, CONSTANTS_HASH, FLASH, GPIOC, RAM, Central,
                               UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, link)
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
    u.reg_write(UC_ARM_REG_R2, 24 if ident == 0x21 else 48)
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
    c = board()
    stage(c, 0x231)
    stage(c, 0x232)
    stage(c, 0x233)
    stage(c, 0x21)
    c.delay_add = True
    c.poll()
    c.word(BAR, 1)  # scan outstanding, stale BTO from previous use
    c.poll()
    assert len(c.tx) == 1, "advanced on stale completion"
    c.delay_add = False
    c.word(BAR, 0)
    c.word(BRP, 1)
    c.poll()
    assert len(c.tx) == 1
    c.delay_add = True
    c.word(BRP, 0)
    c.poll()
    c.delay_add = False
    c.word(BTO, 0)
    c.word(BCF, 1)
    c.poll()
    assert [i for i, _ in c.tx] == [0x231, 0x232]
    row = event(c)
    assert row[1] == 42 and row[5:13] == (0x232, 2, 2, 4, 1, 0, 0, 1), row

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
    print("CAN3 delayed add, pending, partial cancel, boundary, FIFO, estop and bus-off OK")


if __name__ == "__main__":
    main()
