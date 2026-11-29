# URDF — Robot Description

![URDF](images/robot.png)

## Overview

| Property | Value |
|----------|-------|
| Total mass | 18.767 kg |
| Links | 30 |
| Joints | 29 (28 movable) |
| Assemblies | 158 |
| Root link | `base_link` |

## Table of Contents

- [Kinematic Tree](#kinematic-tree)
- [Link Properties](#link-properties)
- [Joint Properties](#joint-properties)
- [Assembly Breakdown](#assembly-breakdown)
- [Quick Start (ROS 2)](#quick-start-ros-2)
- [Files](#files)

## Kinematic Tree

```
base_link [EMPTY]
  └─ _29 [fixed]
    139
      └─ steering_link_1 [continuous]
        steering_link_steering_link [BAKE]
          └─ wheel_link_1 [continuous]
            1_wheel_link [BAKE]
          └─ bevel_top_link_1 [continuous]
            URDF_bevel_1_link [BAKE]
          └─ bevel_bottom_link_1 [continuous]
            URDF_bevel_2_link_3 [BAKE]
      └─ steering_link_2 [continuous]
        steering_link_steering_link_2 [BAKE]
          └─ wheel_link_2 [continuous]
            1_wheel_link_2 [BAKE]
          └─ bevel_top_link_2 [continuous]
            URDF_bevel_1_link_2 [BAKE]
          └─ bevel_bottom_link_2 [continuous]
            URDF_bevel_2_link_2 [BAKE]
      └─ steering_link_3 [continuous]
        steering_link_steering_link_3 [BAKE]
          └─ wheel_link_3 [continuous]
            1_wheel_link_3 [BAKE]
          └─ bevel_top_link_3 [continuous]
            URDF_bevel_1_link_3 [BAKE]
          └─ bevel_bottom_link_3 [continuous]
            URDF_bevel_2_link [BAKE]
      └─ top_gear_link_2 [continuous]
        top_gear_link_1 [BAKE]
      └─ top_gear_link_1 [continuous]
        top_gear_link_1_2 [BAKE]
      └─ top_gear_link_3 [continuous]
        top_gear_link_1_3 [BAKE]
      └─ bottom_gear_link_1 [continuous]
        bottom_gear_link_7 [BAKE]
      └─ bottom_gear_link_2 [continuous]
        bottom_gear_link_7_2 [BAKE]
      └─ bottom_gear_link_3 [continuous]
        bottom_gear_link_7_3 [BAKE]
      └─ oddom_slide_link_1 [prismatic]
        omni_suspension_link_2_3 [BAKE]
          └─ oddom_wheel_limk_1 [continuous]
            omni_wheel_link_omni_wheel_link [BAKE]
      └─ oddom_slide_link_2 [prismatic]
        omni_suspension_link_2 [BAKE]
          └─ oddom_wheel_link_2 [continuous]
            omni_wheel_link_omni_wheel_link_2 [BAKE]
      └─ oddom_slide_link_3 [prismatic]
        omni_suspension_link_2_2 [BAKE]
          └─ oddom_wheel_link_3 [continuous]
            omni_wheel_link_omni_wheel_link_3 [BAKE]
      └─ link [revolute]
        z_frame_3 [BAKE]
          └─ z_link [prismatic]
            aluminium_plate_2_1
              └─ r_link [prismatic]
                r_link_3 [BAKE]
                  └─ gripper_link [prismatic]
                    SXEBSZ13_95_assembly_LAYOUT_1 [BAKE]
```

## Link Properties

| Link | Mass (kg) | Material | Collision | Bodies |
|------|-----------|----------|-----------|--------|
| `139` | 10.2354 | lipo_battery_900g | box | 1 |
| `1_wheel_link` | 0.1142 | Printed_PLA_Plastic | cylinder | 1 |
| `1_wheel_link_2` | 0.1142 | Printed_PLA_Plastic | cylinder | 1 |
| `1_wheel_link_3` | 0.1142 | Printed_PLA_Plastic | cylinder | 1 |
| `SXEBSZ13_95_assembly_LAYOUT_1` | 0.1321 | material | box | 1 |
| `URDF_bevel_1_link` | 0.0260 | bevel_26g | box | 1 |
| `URDF_bevel_1_link_2` | 0.0260 | bevel_26g | box | 1 |
| `URDF_bevel_1_link_3` | 0.0260 | bevel_26g | box | 1 |
| `URDF_bevel_2_link` | 0.0260 | bevel_26g | box | 1 |
| `URDF_bevel_2_link_2` | 0.0260 | bevel_26g | box | 1 |
| `URDF_bevel_2_link_3` | 0.0260 | bevel_26g | box | 1 |
| `aluminium_plate_2_1` | 1.7538 | material | box | 1 |
| `base_link` | 0.0000 | — | empty | 0 |
| `bottom_gear_link_7` | 0.0839 | Printed_PLA_Plastic | box | 1 |
| `bottom_gear_link_7_2` | 0.0839 | Printed_PLA_Plastic | box | 1 |
| `bottom_gear_link_7_3` | 0.0839 | Printed_PLA_Plastic | box | 1 |
| `omni_suspension_link_2` | 0.0798 | odom_bracket | box | 1 |
| `omni_suspension_link_2_2` | 0.0798 | odom_bracket | box | 1 |
| `omni_suspension_link_2_3` | 0.0798 | odom_bracket | box | 1 |
| `omni_wheel_link_omni_wheel_link` | 0.0705 | omni_58mm_65g | box | 54 |
| `omni_wheel_link_omni_wheel_link_2` | 0.0705 | omni_58mm_65g | box | 54 |
| `omni_wheel_link_omni_wheel_link_3` | 0.0705 | omni_58mm_65g | box | 54 |
| `r_link_3` | 1.8660 | material | box | 1 |
| `steering_link_steering_link` | 0.2565 | material | box | 1 |
| `steering_link_steering_link_2` | 0.2565 | material | box | 1 |
| `steering_link_steering_link_3` | 0.2565 | material | box | 1 |
| `top_gear_link_1` | 0.0527 | Printed_PLA_Plastic | cylinder | 1 |
| `top_gear_link_1_2` | 0.0527 | Printed_PLA_Plastic | cylinder | 1 |
| `top_gear_link_1_3` | 0.0527 | Printed_PLA_Plastic | cylinder | 1 |
| `z_frame_3` | 2.6505 | material | box | 1 |

## Joint Properties

| Joint | Type | Parent → Child | Axis | Limits |
|-------|------|---------------|------|--------|
| `_29` | fixed | `base_link` → `139` | (0,0,1) | — |
| `bevel_bottom_link_1` | continuous | `steering_link_steering_link` → `URDF_bevel_2_link_3` | (0,0,1) | — |
| `bevel_bottom_link_2` | continuous | `steering_link_steering_link_2` → `URDF_bevel_2_link_2` | (0,0,1) | — |
| `bevel_bottom_link_3` | continuous | `steering_link_steering_link_3` → `URDF_bevel_2_link` | (0,0,1) | — |
| `bevel_top_link_1` | continuous | `steering_link_steering_link` → `URDF_bevel_1_link` | (0,0,1) | — |
| `bevel_top_link_2` | continuous | `steering_link_steering_link_2` → `URDF_bevel_1_link_2` | (0,0,1) | — |
| `bevel_top_link_3` | continuous | `steering_link_steering_link_3` → `URDF_bevel_1_link_3` | (0,0,1) | — |
| `bottom_gear_link_1` | continuous | `139` → `bottom_gear_link_7` | (0,-1,0) | — |
| `bottom_gear_link_2` | continuous | `139` → `bottom_gear_link_7_2` | (0,0,1) | — |
| `bottom_gear_link_3` | continuous | `139` → `bottom_gear_link_7_3` | (0,0,1) | — |
| `gripper_link` | prismatic | `r_link_3` → `SXEBSZ13_95_assembly_LAYOUT_1` | (0,-1,0) | [-60.0, 0.0] mm |
| `link` | revolute | `139` → `z_frame_3` | (0,0,1) | [-270.0°, 0.0°] |
| `oddom_slide_link_1` | prismatic | `139` → `omni_suspension_link_2_3` | (0,-1,0) | [30.0, 57.5] mm |
| `oddom_slide_link_2` | prismatic | `139` → `omni_suspension_link_2` | (0,1,0) | [-57.5, -30.0] mm |
| `oddom_slide_link_3` | prismatic | `139` → `omni_suspension_link_2_2` | (0,1,0) | [-57.5, -30.0] mm |
| `oddom_wheel_limk_1` | continuous | `omni_suspension_link_2_3` → `omni_wheel_link_omni_wheel_link` | (0,0,1) | — |
| `oddom_wheel_link_2` | continuous | `omni_suspension_link_2` → `omni_wheel_link_omni_wheel_link_2` | (0,0,1) | — |
| `oddom_wheel_link_3` | continuous | `omni_suspension_link_2_2` → `omni_wheel_link_omni_wheel_link_3` | (0,0,1) | — |
| `r_link` | prismatic | `aluminium_plate_2_1` → `r_link_3` | (0,0,1) | [125.0, 505.0] mm |
| `steering_link_1` | continuous | `139` → `steering_link_steering_link` | (0,0,1) | — |
| `steering_link_2` | continuous | `139` → `steering_link_steering_link_2` | (0,0,1) | — |
| `steering_link_3` | continuous | `139` → `steering_link_steering_link_3` | (0,0,1) | — |
| `top_gear_link_1` | continuous | `139` → `top_gear_link_1_2` | (0,0,1) | — |
| `top_gear_link_2` | continuous | `139` → `top_gear_link_1` | (0,0,1) | — |
| `top_gear_link_3` | continuous | `139` → `top_gear_link_1_3` | (0,0,1) | — |
| `wheel_link_1` | continuous | `steering_link_steering_link` → `1_wheel_link` | (0,0,1) | — |
| `wheel_link_2` | continuous | `steering_link_steering_link_2` → `1_wheel_link_2` | (0,0,1) | — |
| `wheel_link_3` | continuous | `steering_link_steering_link_3` → `1_wheel_link_3` | (0,0,1) | — |
| `z_link` | prismatic | `z_frame_3` → `aluminium_plate_2_1` | (0,-1,0) | [-167.5, 195.0] mm |

## Assembly Breakdown

### 02_AH74505_OP_NOMINAL_LAYOUT

- **Links**: 
- **Total mass**: 0.000 kg

### 02_AH74505_OP_NOMINAL_LAYOUT_1

- **Links**: 
- **Total mass**: 0.000 kg

### 0451_125MRL

- **Links**: 
- **Total mass**: 0.000 kg

### 0451_250MRL

- **Links**: 
- **Total mass**: 0.000 kg

### 1

- **Links**: 1_wheel_link, 1_wheel_link_2, 1_wheel_link_3
- **Total mass**: 0.343 kg

### 10x15A_R18_U180_3holes_P16_H52_PROVISIONAL

- **Links**: 
- **Total mass**: 0.000 kg

### 139mm_assy

- **Links**: 
- **Total mass**: 0.000 kg

### 139mm_assy_oddom

- **Links**: 
- **Total mass**: 0.000 kg

### 2

- **Links**: 
- **Total mass**: 0.000 kg

### 2100_2_1_1

- **Links**: 
- **Total mass**: 0.000 kg

### 26_ASM

- **Links**: 
- **Total mass**: 0.000 kg

### 26_ASM_1

- **Links**: 
- **Total mass**: 0.000 kg

### 2_ASM

- **Links**: 
- **Total mass**: 0.000 kg

### 3mm_base_plate

- **Links**: 
- **Total mass**: 0.000 kg

### 430mm_assy

- **Links**: 
- **Total mass**: 0.000 kg

### 430mm_assy_oddom

- **Links**: 
- **Total mass**: 0.000 kg

### 4_ASM

- **Links**: 
- **Total mass**: 0.000 kg

### ASSEMBLY

- **Links**: 
- **Total mass**: 0.000 kg

### ASSEMBLY_1

- **Links**: 
- **Total mass**: 0.000 kg

### ASSEMBLY_2

- **Links**: 
- **Total mass**: 0.000 kg

### B3F_1002

- **Links**: 
- **Total mass**: 0.000 kg

### B3F_1002_G

- **Links**: 
- **Total mass**: 0.000 kg

### Basket_Gripper

- **Links**: 
- **Total mass**: 0.000 kg

### C_0603_1608Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### C_0805_2012Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### C_1210_3225Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### Crystal_SMD_3225_4Pin_3_2x2_5mm_1

- **Links**: 
- **Total mass**: 0.000 kg

### DM3520_1EC_V1_1_260522_OFFICIAL

- **Links**: 
- **Total mass**: 0.000 kg

### DM_3510_3D_1_20001_1

- **Links**: 
- **Total mass**: 0.000 kg

### DM_S3519_1EC_3d_250509

- **Links**: 
- **Total mass**: 0.000 kg

### DS3225_with_single_arm_horn_LAYOUT

- **Links**: 
- **Total mass**: 0.000 kg

### D_SMB_1

- **Links**: 
- **Total mass**: 0.000 kg

### D_SOD_123F

- **Links**: 
- **Total mass**: 0.000 kg

### D_SOD_123_1

- **Links**: 
- **Total mass**: 0.000 kg

### D_SOD_323_1

- **Links**: 
- **Total mass**: 0.000 kg

### EEUFR1A101

- **Links**: 
- **Total mass**: 0.000 kg

### EEUFR1A471

- **Links**: 
- **Total mass**: 0.000 kg

### FTSH10501LDVKP_envelope_1

- **Links**: 
- **Total mass**: 0.000 kg

### Fuse_1206_3216Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### ICM42688P

- **Links**: 
- **Total mass**: 0.000 kg

### JS102011SAQN

- **Links**: 
- **Total mass**: 0.000 kg

### JS102011SCQN_envelope_1

- **Links**: 
- **Total mass**: 0.000 kg

### JST_GH_BM02B_GHS_TBT_1x02_1MP_P1_25mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### JST_GH_BM03B_GHS_TBT_1x03_1MP_P1_25mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### JST_GH_BM04B_GHS_TBT_1x04_1MP_P1_25mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### JST_GH_BM07B_GHS_TBT_1x07_1MP_P1_25mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### JST_GH_SM02B_GHS_TB_1x02_1MP_P1_25mm_Horizontal

- **Links**: 
- **Total mass**: 0.000 kg

### JST_GH_SM03B_GHS_TB_1x03_1MP_P1_25mm_Horizontal

- **Links**: 
- **Total mass**: 0.000 kg

### JST_GH_SM04B_GHS_TB_1x04_1MP_P1_25mm_Horizontal

- **Links**: 
- **Total mass**: 0.000 kg

### JST_XH_B2B_XH_A_1x02_P2_50mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### JST_XH_B4B_XH_A_1x04_P2_50mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### JST_XH_S2B_XH_A_1x02_P2_50mm_Horizontal

- **Links**: 
- **Total mass**: 0.000 kg

### JST_XH_S3B_XH_A_1x03_P2_50mm_Horizontal

- **Links**: 
- **Total mass**: 0.000 kg

### LED_0603_1608Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### LED_0805_2012Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### LQFP_32_7x7mm_P0_8mm_1

- **Links**: 
- **Total mass**: 0.000 kg

### LQFP_64_10x10mm_P0_5mm_1

- **Links**: 
- **Total mass**: 0.000 kg

### L_0603_1608Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### L_Bourns_SRN6045TA_1

- **Links**: 
- **Total mass**: 0.000 kg

### Littelfuse_451_family

- **Links**: 
- **Total mass**: 0.000 kg

### Oddom_board

- **Links**: 
- **Total mass**: 0.000 kg

### PinHeader_1x02_P2_54mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### PinHeader_1x03_P2_54mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### PinHeader_1x24_P2_54mm_Vertical

- **Links**: 
- **Total mass**: 0.000 kg

### PinSocket_1x24_P2_54mm_Vertical_1

- **Links**: 
- **Total mass**: 0.000 kg

### R_0603_1608Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### R_0805_2012Metric_1

- **Links**: 
- **Total mass**: 0.000 kg

### RoboMaster_C620_Brushless_DC_Motor_Speed_Controller

- **Links**: 
- **Total mass**: 0.000 kg

### RoboMaster_C620_Brushless_DC_Motor_Speed_Controller_2

- **Links**: 
- **Total mass**: 0.000 kg

### RoboMaster_M3508_P19_Brushless_DC_Gear_Motor

- **Links**: 
- **Total mass**: 0.000 kg

### RoboMaster_M3508_P19_Brushless_DC_Gear_Motor_2

- **Links**: 
- **Total mass**: 0.000 kg

### SMDIP_4_W9_53mm

- **Links**: 
- **Total mass**: 0.000 kg

### SOIC_8_3_9x4_9mm_P1_27mm_1

- **Links**: 
- **Total mass**: 0.000 kg

### SOT_223_1

- **Links**: 
- **Total mass**: 0.000 kg

### SOT_23_1

- **Links**: 
- **Total mass**: 0.000 kg

### SOT_23_5_1

- **Links**: 
- **Total mass**: 0.000 kg

### SOT_23_6_1

- **Links**: 
- **Total mass**: 0.000 kg

### SOT_353_SC_70_5_1

- **Links**: 
- **Total mass**: 0.000 kg

### SOT_363_SC_70_6_1

- **Links**: 
- **Total mass**: 0.000 kg

### SW_DIP_SPSTx03_Slide_Omron_A6S_310x_W8_9mm_P2_54mm

- **Links**: 
- **Total mass**: 0.000 kg

### SXEBSZ13_95_assembly_LAYOUT

- **Links**: SXEBSZ13_95_assembly_LAYOUT_1
- **Total mass**: 0.132 kg

### TPS259470LRPWR_1

- **Links**: 
- **Total mass**: 0.000 kg

### Teensy_4_1_Assembly

- **Links**: 
- **Total mass**: 0.000 kg

### URDF

- **Links**: URDF_bevel_1_link, URDF_bevel_1_link_2, URDF_bevel_1_link_3, URDF_bevel_2_link, URDF_bevel_2_link_2, URDF_bevel_2_link_3, base_link
- **Total mass**: 0.156 kg

### Vortex_Catcher

- **Links**: 
- **Total mass**: 0.000 kg

### Vwheel_2020_23_9_Bore5_assembly

- **Links**: 
- **Total mass**: 0.000 kg

### Vwheel_2020_23_9_Bore5_assembly_1

- **Links**: 
- **Total mass**: 0.000 kg

### Vwheel_2020_23_9_Bore5_assembly_2

- **Links**: 
- **Total mass**: 0.000 kg

### Vwheel_2020_23_9_Bore5_assembly_3

- **Links**: 
- **Total mass**: 0.000 kg

### Vwheel_2020_23_9_Bore5_assembly_4

- **Links**: 
- **Total mass**: 0.000 kg

### Vwheel_2020_23_9_Bore5_assembly_5

- **Links**: 
- **Total mass**: 0.000 kg

### Vwheel_2020_23_9_Bore5_assembly_6

- **Links**: 
- **Total mass**: 0.000 kg

### Vwheel_2020_23_9_Bore5_assembly_7

- **Links**: 
- **Total mass**: 0.000 kg

### Waveshare_OV4689_4MP_USB_Camera_A

- **Links**: 
- **Total mass**: 0.000 kg

### XT30PW_M_1

- **Links**: 
- **Total mass**: 0.000 kg

### aluminium_plate_2

- **Links**: aluminium_plate_2_1
- **Total mass**: 1.754 kg

### amt102_v

- **Links**: 
- **Total mass**: 0.000 kg

### arm_base

- **Links**: 
- **Total mass**: 0.000 kg

### base_link

- **Links**: 
- **Total mass**: 0.000 kg

### base_plate

- **Links**: 
- **Total mass**: 0.000 kg

### battery_assy

- **Links**: 139
- **Total mass**: 10.235 kg

### board_esc_mount

- **Links**: 
- **Total mass**: 0.000 kg

### bottom_gear_link

- **Links**: bottom_gear_link_7, bottom_gear_link_7_2, bottom_gear_link_7_3
- **Total mass**: 0.252 kg

### brake_module_assy

- **Links**: 
- **Total mass**: 0.000 kg

### busbar

- **Links**: 
- **Total mass**: 0.000 kg

### busbar_bracket_1

- **Links**: 
- **Total mass**: 0.000 kg

### c620

- **Links**: 
- **Total mass**: 0.000 kg

### central_board

- **Links**: 
- **Total mass**: 0.000 kg

### cross_axis_arm

- **Links**: 
- **Total mass**: 0.000 kg

### cupper_strip_bar_GND

- **Links**: 
- **Total mass**: 0.000 kg

### cupper_strip_bar_control

- **Links**: 
- **Total mass**: 0.000 kg

### cupper_strip_bar_drivel

- **Links**: 
- **Total mass**: 0.000 kg

### e_stop_assy

- **Links**: 
- **Total mass**: 0.000 kg

### emcorder_assy

- **Links**: 
- **Total mass**: 0.000 kg

### encorder_coupling

- **Links**: 
- **Total mass**: 0.000 kg

### fan_mount_assy

- **Links**: 
- **Total mass**: 0.000 kg

### fixed_base_assembly

- **Links**: 
- **Total mass**: 0.000 kg

### frame_base

- **Links**: 
- **Total mass**: 0.000 kg

### interface_plate_assy

- **Links**: 
- **Total mass**: 0.000 kg

### latcht

- **Links**: 
- **Total mass**: 0.000 kg

### led_board_cover

- **Links**: 
- **Total mass**: 0.000 kg

### led_can_node_with_models

- **Links**: 
- **Total mass**: 0.000 kg

### lidar_base

- **Links**: 
- **Total mass**: 0.000 kg

### limit

- **Links**: 
- **Total mass**: 0.000 kg

### limit_2

- **Links**: 
- **Total mass**: 0.000 kg

### limit_assy

- **Links**: 
- **Total mass**: 0.000 kg

### limit_assy_1

- **Links**: 
- **Total mass**: 0.000 kg

### limit_switch_housing

- **Links**: 
- **Total mass**: 0.000 kg

### linear_guide

- **Links**: 
- **Total mass**: 0.000 kg

### link

- **Links**: 
- **Total mass**: 0.000 kg

### matek_bm

- **Links**: 
- **Total mass**: 0.000 kg

### motor_assy

- **Links**: 
- **Total mass**: 0.000 kg

### motor_plate

- **Links**: 
- **Total mass**: 0.000 kg

### omni_suspension_link

- **Links**: omni_suspension_link_2, omni_suspension_link_2_2, omni_suspension_link_2_3
- **Total mass**: 0.240 kg

### omni_wheel_link

- **Links**: omni_wheel_link_omni_wheel_link, omni_wheel_link_omni_wheel_link_2, omni_wheel_link_omni_wheel_link_3
- **Total mass**: 0.211 kg

### pully

- **Links**: 
- **Total mass**: 0.000 kg

### pusher

- **Links**: 
- **Total mass**: 0.000 kg

### pusher_link

- **Links**: 
- **Total mass**: 0.000 kg

### quick_relese

- **Links**: 
- **Total mass**: 0.000 kg

### r_link

- **Links**: r_link_3
- **Total mass**: 1.866 kg

### r_motor_assy

- **Links**: 
- **Total mass**: 0.000 kg

### screw_aliment

- **Links**: 
- **Total mass**: 0.000 kg

### screw_aliment_1

- **Links**: 
- **Total mass**: 0.000 kg

### steering_link

- **Links**: steering_link_steering_link, steering_link_steering_link_2, steering_link_steering_link_3
- **Total mass**: 0.770 kg

### stopper

- **Links**: 
- **Total mass**: 0.000 kg

### suspension

- **Links**: 
- **Total mass**: 0.000 kg

### top_cover

- **Links**: 
- **Total mass**: 0.000 kg

### top_gear_link

- **Links**: top_gear_link_1, top_gear_link_1_2, top_gear_link_1_3
- **Total mass**: 0.158 kg

### torque_hinge

- **Links**: 
- **Total mass**: 0.000 kg

### turn_table

- **Links**: 
- **Total mass**: 0.000 kg

### turntable

- **Links**: 
- **Total mass**: 0.000 kg

### unit_board

- **Links**: 
- **Total mass**: 0.000 kg

### upper_body_board

- **Links**: 
- **Total mass**: 0.000 kg

### wheel_link

- **Links**: 
- **Total mass**: 0.000 kg

### xt90_connector_assy

- **Links**: 
- **Total mass**: 0.000 kg

### z_frame

- **Links**: z_frame_3
- **Total mass**: 2.651 kg

### z_limit

- **Links**: 
- **Total mass**: 0.000 kg

### z_link

- **Links**: 
- **Total mass**: 0.000 kg

## Quick Start (ROS 2)

```bash
# 1. Copy package to your ROS 2 workspace
cp -r URDF_description ~/ros2_ws/src/

# 2. Build
cd ~/ros2_ws
colcon build --packages-select URDF_description
source install/setup.bash

# 3. Visualize in RViz2
ros2 launch URDF_description display.launch.py

# 4. Validate URDF structure
check_urdf install/URDF_description/share/URDF_description/urdf/URDF.urdf

# 5. Print kinematic tree
urdf_to_graphviz install/URDF_description/share/URDF_description/urdf/URDF.urdf
```

**Joint control**: The launch file includes `joint_state_publisher_gui` —
use the sliders to move revolute/prismatic joints in RViz2.

**Topic inspection**:
```bash
# See published joint states
ros2 topic echo /joint_states

# See robot description parameter
ros2 param get /robot_state_publisher robot_description
```

## Files

| Path | Description |
|------|-------------|
| `urdf/URDF.urdf.xacro` | Top-level xacro (entry point) |
| `urdf/URDF.urdf` | Flat URDF (for validation) |
| `urdf/assemblies/` | Per-assembly xacro macros |
| `meshes/` | Visual (OBJ) and collision (STL) meshes |
| `launch/display.launch.py` | Launch robot_state_publisher, RViz, and generated controllers |
| `config/joint_state.yaml` | Joint state publisher config |
| `config/ros2_controllers.yaml` | Generated ros2_control controller manager config |
| `robot_data.yaml` | Supplementary data (beyond URDF) |
| `docs/transforms.md` | Transformation matrices (KaTeX) |

## Customizing

Assemblies tagged `!dummy_` are designed to be swapped out. To replace one:

1. Create your replacement as a xacro macro with the same interface
2. Place it in `urdf/assemblies/`
3. Update the `<xacro:include>` in `urdf/URDF.urdf.xacro`
4. Update meshes in `meshes/<your_assembly>/`

The xacro prefix system (`${prefix}`) ensures link names stay unique
when multiple instances of the same assembly are used.

---
*Generated by Fusion URDF/XACRO Exporter v3.1.1*