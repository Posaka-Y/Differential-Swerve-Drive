#!/usr/bin/env python3
"""Install the LED F303K8 loader once, or restore pages 0..3. Default is backup only."""
from led_can_update import load_release
from odom_can_swd import Layout, swd_cli

LED = Layout('led', 'stm32f3x', 65536, 8192, 0x1ffff7ac, (
    'if {([mrw 0xe0042000] & 0xfff) != 0x438 || [mrh 0x1ffff7cc] != 64} {error "wrong chip"}',
    'if {([mrw 0x4002201c] & 0x107) != 0x100 || [mrw 0x40022020] != 0xffffffff} {error "wrong Flash options"}'),
    4592, '29eaed67f74b66cfdff9dcacc75673b8c144a09afcf4ddd24e46cfaf949e453a',
    65536, ((0x4000,0xf800),))


if __name__ == '__main__':
    swd_cli(__doc__, LED, load_release)
