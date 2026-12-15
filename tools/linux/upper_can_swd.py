#!/usr/bin/env python3
"""First install or offline recovery of a J301 can_f405 board only."""

from odom_can_swd import ODOM, Layout, swd_cli
from upper_can_update import load_release

# Original 1752-byte can_f405 diagnostic, pre-FPU startup. No nonblank
# sectors outside sector 0 on this board. UID supplied from the SWD backup.
UPPER = Layout(
    "upper",
    "stm32f4x",
    1024 * 1024,
    16384,
    0x1FFF7A10,
    ODOM.checks,
    1752,
    "550a0f0d442f544fc8b4d3852488e84dda8e9508ce604509ccf768a7ca6f909e",
    1024 * 1024,
    ((0x4000, 0xC000), (0x20000, 0x100000)),
)

if __name__ == "__main__":
    swd_cli(__doc__, UPPER, load_release)
