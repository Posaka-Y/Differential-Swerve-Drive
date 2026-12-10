# Drive RC steering feedforward candidate

Based on the previously deployed `73b11c18` image. Steering acceleration and deceleration feedforward changed from 0.5 to 1.0. The existing steering feedback gains, drive Coulomb feedforward, current limits, calibration format and CAN protocol were retained. The deployment was tested with the existing Central V2 operator-hold runner and fresh Options presses.

The rollback image is `firmware/releases/drive-rc-simsync-steer-2/artifacts/drive_rc_g474.bin`. Use the guarded per-unit Linux writer on the mini PC with propulsion power physically off. Keep the unreleased per-unit backups and verify the boot and calibration pages before re-arming.
