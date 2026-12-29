"""End-to-end 3-wheel PhysX simulation for post-trench-entry displaced basket recovery.

Covers:
- Low-position LiDAR re-measurement (mixed-pixel mesh basket model + occlusion/opponent guards)
- Oblique grasp planning & safety abort guards
- 3-wheel physical drive (FirmwareControl + SwervePlant + RollerContact) + upper body Z/R/theta
- Dynamic cargo balls inside the carried basket, placement in far head, and trench exit
"""
