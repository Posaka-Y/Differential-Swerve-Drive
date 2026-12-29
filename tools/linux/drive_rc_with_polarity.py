#!/usr/bin/env python3
"""Run canable_rc with the drive polarity calibration (once per mini PC boot).

    python3 tools/linux/drive_rc_with_polarity.py [--odom-cycle] -- <canable_rc args>

The first run after a boot must be a --float-profile run: the probe spins in place
before the profile, fixes the wheel signs and caches them in RAM with the boot id.
Later runs in the same boot apply the cached signs without spinning. --odom-cycle
installs odom_axis_cycle first (needed for the outer_* cycle plans).
"""
import sys


def main() -> None:
    argv = sys.argv[1:]
    odom_cycle = "--odom-cycle" in argv[: argv.index("--")] if "--" in argv else "--odom-cycle" in argv
    rc_args = argv[argv.index("--") + 1:] if "--" in argv else [a for a in argv if a != "--odom-cycle"]
    if odom_cycle:
        import odom_axis_cycle
        odom_axis_cycle.install()
    import drive_polarity_probe
    drive_polarity_probe.install(units=(1, 2, 3))
    import canable_rc
    sys.argv = ["canable_rc.py", *rc_args]
    canable_rc.main()


if __name__ == "__main__":
    main()
