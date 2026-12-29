"""One-shot Day-1 real-robot calibration & sim-candidate identification pipeline.

Modules:
  - rolling_resistance: Side-push ball rolling deceleration, initial speed & stop distribution.
  - suction_envelope: Anisotropic elliptical capture tolerance & safe-margin boundary.
  - gyro_scale: 180-deg round-trip gyro scale factor, bias & directional asymmetry.
  - hand_eye_check: Multi-(theta, R, Z) camera-origin-nozzle least-squares alignment.

This package NEVER overwrites config/robot_constants.json or config/camera_calibration.json;
it always emits candidate parameter JSON patches and a self-contained comparison HTML report.
"""

__all__ = [
    "SCHEMA_VERSION",
]

SCHEMA_VERSION = 1
