# Transformation Matrices - URDF

Homogeneous transformation matrices between consecutive frames.
Convention: URDF RPY (XYZ extrinsic / ZYX intrinsic).

## Notation

### Frames

| Index | Link |
|-------|------|
| $L_{0}$ | base_link |
| $L_{1}$ | 139 |
| $L_{2}$ | steering_link_steering_link |
| $L_{3}$ | steering_link_steering_link_2 |
| $L_{4}$ | steering_link_steering_link_3 |
| $L_{5}$ | top_gear_link_1 |
| $L_{6}$ | top_gear_link_1_2 |
| $L_{7}$ | top_gear_link_1_3 |
| $L_{8}$ | bottom_gear_link_7 |
| $L_{9}$ | bottom_gear_link_7_2 |
| $L_{10}$ | bottom_gear_link_7_3 |
| $L_{11}$ | omni_suspension_link_2_3 |
| $L_{12}$ | omni_suspension_link_2 |
| $L_{13}$ | omni_suspension_link_2_2 |
| $L_{14}$ | z_frame_3 |
| $L_{15}$ | 1_wheel_link |
| $L_{16}$ | URDF_bevel_1_link |
| $L_{17}$ | URDF_bevel_2_link_3 |
| $L_{18}$ | 1_wheel_link_2 |
| $L_{19}$ | URDF_bevel_1_link_2 |
| $L_{20}$ | URDF_bevel_2_link_2 |
| $L_{21}$ | 1_wheel_link_3 |
| $L_{22}$ | URDF_bevel_1_link_3 |
| $L_{23}$ | URDF_bevel_2_link |
| $L_{24}$ | omni_wheel_link_omni_wheel_link |
| $L_{25}$ | omni_wheel_link_omni_wheel_link_2 |
| $L_{26}$ | omni_wheel_link_omni_wheel_link_3 |
| $L_{27}$ | aluminium_plate_2_1 |
| $L_{28}$ | r_link_3 |
| $L_{29}$ | SXEBSZ13_95_assembly_LAYOUT_1 |

### Joint Variables

| Variable | Joint | Type | From | To |
|----------|-------|------|------|----|
| $q_{1}$ | steering_link_1 | continuous (rad) | $L_{1}$ | $L_{2}$ |
| $q_{2}$ | steering_link_2 | continuous (rad) | $L_{1}$ | $L_{3}$ |
| $q_{3}$ | steering_link_3 | continuous (rad) | $L_{1}$ | $L_{4}$ |
| $q_{4}$ | top_gear_link_2 | continuous (rad) | $L_{1}$ | $L_{5}$ |
| $q_{5}$ | top_gear_link_1 | continuous (rad) | $L_{1}$ | $L_{6}$ |
| $q_{6}$ | top_gear_link_3 | continuous (rad) | $L_{1}$ | $L_{7}$ |
| $q_{7}$ | bottom_gear_link_1 | continuous (rad) | $L_{1}$ | $L_{8}$ |
| $q_{8}$ | bottom_gear_link_2 | continuous (rad) | $L_{1}$ | $L_{9}$ |
| $q_{9}$ | bottom_gear_link_3 | continuous (rad) | $L_{1}$ | $L_{10}$ |
| $q_{10}$ | oddom_slide_link_1 | prismatic (m) | $L_{1}$ | $L_{11}$ |
| $q_{11}$ | oddom_slide_link_2 | prismatic (m) | $L_{1}$ | $L_{12}$ |
| $q_{12}$ | oddom_slide_link_3 | prismatic (m) | $L_{1}$ | $L_{13}$ |
| $q_{13}$ | link | revolute (rad) | $L_{1}$ | $L_{14}$ |
| $q_{14}$ | wheel_link_1 | continuous (rad) | $L_{2}$ | $L_{15}$ |
| $q_{15}$ | bevel_top_link_1 | continuous (rad) | $L_{2}$ | $L_{16}$ |
| $q_{16}$ | bevel_bottom_link_1 | continuous (rad) | $L_{2}$ | $L_{17}$ |
| $q_{17}$ | wheel_link_2 | continuous (rad) | $L_{3}$ | $L_{18}$ |
| $q_{18}$ | bevel_top_link_2 | continuous (rad) | $L_{3}$ | $L_{19}$ |
| $q_{19}$ | bevel_bottom_link_2 | continuous (rad) | $L_{3}$ | $L_{20}$ |
| $q_{20}$ | wheel_link_3 | continuous (rad) | $L_{4}$ | $L_{21}$ |
| $q_{21}$ | bevel_top_link_3 | continuous (rad) | $L_{4}$ | $L_{22}$ |
| $q_{22}$ | bevel_bottom_link_3 | continuous (rad) | $L_{4}$ | $L_{23}$ |
| $q_{23}$ | oddom_wheel_limk_1 | continuous (rad) | $L_{11}$ | $L_{24}$ |
| $q_{24}$ | oddom_wheel_link_2 | continuous (rad) | $L_{12}$ | $L_{25}$ |
| $q_{25}$ | oddom_wheel_link_3 | continuous (rad) | $L_{13}$ | $L_{26}$ |
| $q_{26}$ | z_link | prismatic (m) | $L_{14}$ | $L_{27}$ |
| $q_{27}$ | r_link | prismatic (m) | $L_{27}$ | $L_{28}$ |
| $q_{28}$ | gripper_link | prismatic (m) | $L_{28}$ | $L_{29}$ |

Shorthand: $c_i = \cos(q_i)$, $s_i = \sin(q_i)$

### Kinematic Tree

```
L0: base_link
  +-- [fixed] _29
      L1: 139
        |-- [continuous] steering_link_1 (q1)
        |   L2: steering_link_steering_link
        |     |-- [continuous] wheel_link_1 (q14)
        |     |   L15: 1_wheel_link
        |     |-- [continuous] bevel_top_link_1 (q15)
        |     |   L16: URDF_bevel_1_link
        |     +-- [continuous] bevel_bottom_link_1 (q16)
        |         L17: URDF_bevel_2_link_3
        |-- [continuous] steering_link_2 (q2)
        |   L3: steering_link_steering_link_2
        |     |-- [continuous] wheel_link_2 (q17)
        |     |   L18: 1_wheel_link_2
        |     |-- [continuous] bevel_top_link_2 (q18)
        |     |   L19: URDF_bevel_1_link_2
        |     +-- [continuous] bevel_bottom_link_2 (q19)
        |         L20: URDF_bevel_2_link_2
        |-- [continuous] steering_link_3 (q3)
        |   L4: steering_link_steering_link_3
        |     |-- [continuous] wheel_link_3 (q20)
        |     |   L21: 1_wheel_link_3
        |     |-- [continuous] bevel_top_link_3 (q21)
        |     |   L22: URDF_bevel_1_link_3
        |     +-- [continuous] bevel_bottom_link_3 (q22)
        |         L23: URDF_bevel_2_link
        |-- [continuous] top_gear_link_2 (q4)
        |   L5: top_gear_link_1
        |-- [continuous] top_gear_link_1 (q5)
        |   L6: top_gear_link_1_2
        |-- [continuous] top_gear_link_3 (q6)
        |   L7: top_gear_link_1_3
        |-- [continuous] bottom_gear_link_1 (q7)
        |   L8: bottom_gear_link_7
        |-- [continuous] bottom_gear_link_2 (q8)
        |   L9: bottom_gear_link_7_2
        |-- [continuous] bottom_gear_link_3 (q9)
        |   L10: bottom_gear_link_7_3
        |-- [prismatic] oddom_slide_link_1 (q10)
        |   L11: omni_suspension_link_2_3
        |     +-- [continuous] oddom_wheel_limk_1 (q23)
        |         L24: omni_wheel_link_omni_wheel_link
        |-- [prismatic] oddom_slide_link_2 (q11)
        |   L12: omni_suspension_link_2
        |     +-- [continuous] oddom_wheel_link_2 (q24)
        |         L25: omni_wheel_link_omni_wheel_link_2
        |-- [prismatic] oddom_slide_link_3 (q12)
        |   L13: omni_suspension_link_2_2
        |     +-- [continuous] oddom_wheel_link_3 (q25)
        |         L26: omni_wheel_link_omni_wheel_link_3
        +-- [revolute] link (q13)
            L14: z_frame_3
              +-- [prismatic] z_link (q26)
                  L27: aluminium_plate_2_1
                    +-- [prismatic] r_link (q27)
                        L28: r_link_3
                          +-- [prismatic] gripper_link (q28)
                              L29: SXEBSZ13_95_assembly_LAYOUT_1
```

## Transforms

## _29

$L_{0}$ **base_link** -> $L_{1}$ **139** (fixed)

- **origin xyz**: (0.162025, 0.093545, 0.055) m
- **origin rpy**: (1.570796, 0, 2.094395) rad

### Local Transform

$$
T^{0}_{1} = \begin{bmatrix}
-0.5 & 0 & 0.866025 & 0.162025 \\
0.866025 & 0 & 0.5 & 0.093545 \\
0 & 1 & 0 & 0.055 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## steering_link_1

$L_{1}$ **139** -> $L_{2}$ **steering_link_steering_link** (continuous)
  Variable: $q_{1}$

- **origin xyz**: (0, -0.054772, -0.457062) m
- **origin rpy**: (-1.570796, -1.047198, -3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{2}(q_{1}) = T_{fixed} \cdot R_{axis}(q_{1})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & -0.866025 & 0 & 0 \\
0 & 0 & -1 & -0.054772 \\
0.866025 & -0.5 & 0 & -0.457062 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{1}) = \begin{bmatrix}
c_{1} & -s_{1} & 0 & 0 \\
s_{1} & c_{1} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## steering_link_2

$L_{1}$ **139** -> $L_{3}$ **steering_link_steering_link_2** (continuous)
  Variable: $q_{2}$

- **origin xyz**: (-0.233802, -0.054772, -0.052104) m
- **origin rpy**: (-1.570796, -1.047198, -3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{3}(q_{2}) = T_{fixed} \cdot R_{axis}(q_{2})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & -0.866025 & 0 & -0.233802 \\
0 & 0 & -1 & -0.054772 \\
0.866025 & -0.5 & 0 & -0.052104 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{2}) = \begin{bmatrix}
c_{2} & -s_{2} & 0 & 0 \\
s_{2} & c_{2} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## steering_link_3

$L_{1}$ **139** -> $L_{4}$ **steering_link_steering_link_3** (continuous)
  Variable: $q_{3}$

- **origin xyz**: (0.233802, -0.054772, -0.052104) m
- **origin rpy**: (-1.570796, -1.047198, -3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{4}(q_{3}) = T_{fixed} \cdot R_{axis}(q_{3})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & -0.866025 & 0 & 0.233802 \\
0 & 0 & -1 & -0.054772 \\
0.866025 & -0.5 & 0 & -0.052104 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{3}) = \begin{bmatrix}
c_{3} & -s_{3} & 0 & 0 \\
s_{3} & c_{3} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## top_gear_link_2

$L_{1}$ **139** -> $L_{5}$ **top_gear_link_1** (continuous)
  Variable: $q_{4}$

- **origin xyz**: (-0.178257, -0.04661, -0.113041) m
- **origin rpy**: (1.570796, -1.047198, -3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{5}(q_{4}) = T_{fixed} \cdot R_{axis}(q_{4})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & 0.866025 & 0 & -0.178257 \\
0 & 0 & 1 & -0.04661 \\
0.866025 & 0.5 & 0 & -0.113041 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{4}) = \begin{bmatrix}
c_{4} & -s_{4} & 0 & 0 \\
s_{4} & c_{4} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## top_gear_link_1

$L_{1}$ **139** -> $L_{6}$ **top_gear_link_1_2** (continuous)
  Variable: $q_{5}$

- **origin xyz**: (0.025, -0.04661, -0.378489) m
- **origin rpy**: (1.570796, -1.047198, -3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{6}(q_{5}) = T_{fixed} \cdot R_{axis}(q_{5})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & 0.866025 & 0 & 0.025 \\
0 & 0 & 1 & -0.04661 \\
0.866025 & 0.5 & 0 & -0.378489 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{5}) = \begin{bmatrix}
c_{5} & -s_{5} & 0 & 0 \\
s_{5} & c_{5} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## top_gear_link_3

$L_{1}$ **139** -> $L_{7}$ **top_gear_link_1_3** (continuous)
  Variable: $q_{6}$

- **origin xyz**: (0.153257, -0.04661, -0.06974) m
- **origin rpy**: (1.570796, -1.047198, -3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{7}(q_{6}) = T_{fixed} \cdot R_{axis}(q_{6})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & 0.866025 & 0 & 0.153257 \\
0 & 0 & 1 & -0.04661 \\
0.866025 & 0.5 & 0 & -0.06974 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{6}) = \begin{bmatrix}
c_{6} & -s_{6} & 0 & 0 \\
s_{6} & c_{6} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bottom_gear_link_1

$L_{1}$ **139** -> $L_{8}$ **bottom_gear_link_7** (continuous)
  Variable: $q_{7}$

- **origin xyz**: (-0.025, -0.03411, -0.378489) m
- **origin rpy**: (0, -0.71372, 0) rad
- **axis**: (0, -1, 0)

### Local Transform

$T^{1}_{8}(q_{7}) = T_{fixed} \cdot R_{axis}(q_{7})$ where:

$$
T_{fixed} = \begin{bmatrix}
0.755932 & 0 & -0.65465 & -0.025 \\
0 & 1 & 0 & -0.03411 \\
0.65465 & 0 & 0.755932 & -0.378489 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{7}) = \begin{bmatrix}
c_{7} & 0 & -s_{7} & 0 \\
0 & 1 & 0 & 0 \\
s_{7} & 0 & c_{7} & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bottom_gear_link_2

$L_{1}$ **139** -> $L_{9}$ **bottom_gear_link_7_2** (continuous)
  Variable: $q_{8}$

- **origin xyz**: (-0.153257, -0.03461, -0.06974) m
- **origin rpy**: (1.570796, -1.047198, -3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{9}(q_{8}) = T_{fixed} \cdot R_{axis}(q_{8})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & 0.866025 & 0 & -0.153257 \\
0 & 0 & 1 & -0.03461 \\
0.866025 & 0.5 & 0 & -0.06974 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{8}) = \begin{bmatrix}
c_{8} & -s_{8} & 0 & 0 \\
s_{8} & c_{8} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bottom_gear_link_3

$L_{1}$ **139** -> $L_{10}$ **bottom_gear_link_7_3** (continuous)
  Variable: $q_{9}$

- **origin xyz**: (0.178257, -0.03461, -0.113041) m
- **origin rpy**: (1.570796, -1.047198, -3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{1}_{10}(q_{9}) = T_{fixed} \cdot R_{axis}(q_{9})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & 0.866025 & 0 & 0.178257 \\
0 & 0 & 1 & -0.03461 \\
0.866025 & 0.5 & 0 & -0.113041 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{9}) = \begin{bmatrix}
c_{9} & -s_{9} & 0 & 0 \\
s_{9} & c_{9} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## oddom_slide_link_1

$L_{1}$ **139** -> $L_{11}$ **omni_suspension_link_2_3** (prismatic)
  Variable: $q_{10}$

- **origin xyz**: (-0.214414, -0.064209, -0.24518) m
- **origin rpy**: (0, -0.523599, 0) rad
- **axis**: (0, -1, 0)
- **limits**: [0.03, 0.0575] m

### Local Transform

$$
T^{1}_{11}(q_{10}) = \begin{bmatrix}
0.866025 & 0 & -0.5 & -0.214414 \\
0 & 1 & 0 & -0.064209 - q_{10} \\
0.5 & 0 & 0.866025 & -0.24518 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## oddom_slide_link_2

$L_{1}$ **139** -> $L_{12}$ **omni_suspension_link_2** (prismatic)
  Variable: $q_{11}$

- **origin xyz**: (-0.142256, -0.06812, -0.294496) m
- **origin rpy**: (3.141593, -1.047198, 3.141593) rad
- **axis**: (0, 1, 0)
- **limits**: [-0.0575, -0.03] m

### Local Transform

$$
T^{1}_{12}(q_{11}) = \begin{bmatrix}
-0.5 & 0 & -0.866025 & -0.142256 \\
0 & 1 & 0 & -0.06812 + q_{11} \\
0.866025 & 0 & -0.5 & -0.294496 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## oddom_slide_link_3

$L_{1}$ **139** -> $L_{13}$ **omni_suspension_link_2_2** (prismatic)
  Variable: $q_{12}$

- **origin xyz**: (-0.157514, -0.062106, -0.343734) m
- **origin rpy**: (3.141593, 0.523599, 3.141593) rad
- **axis**: (0, 1, 0)
- **limits**: [-0.0575, -0.03] m

### Local Transform

$$
T^{1}_{13}(q_{12}) = \begin{bmatrix}
-0.866025 & 0 & 0.5 & -0.157514 \\
0 & 1 & 0 & -0.062106 + q_{12} \\
-0.5 & 0 & -0.866025 & -0.343734 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## link

$L_{1}$ **139** -> $L_{14}$ **z_frame_3** (revolute)
  Variable: $q_{13}$

- **origin xyz**: (0, 0.0137, -0.187089) m
- **origin rpy**: (1.570796, -1.047198, 3.141593) rad
- **axis**: (0, 0, 1)
- **limits**: [-4.712389, 0] rad ([-270deg, 0deg])

### Local Transform

$T^{1}_{14}(q_{13}) = T_{fixed} \cdot R_{axis}(q_{13})$ where:

$$
T_{fixed} = \begin{bmatrix}
-0.5 & 0.866025 & 0 & 0 \\
0 & 0 & 1 & 0.0137 \\
0.866025 & 0.5 & 0 & -0.187089 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{13}) = \begin{bmatrix}
c_{13} & -s_{13} & 0 & 0 \\
s_{13} & c_{13} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## wheel_link_1

$L_{2}$ **steering_link_steering_link** -> $L_{15}$ **1_wheel_link** (continuous)
  Variable: $q_{14}$

- **origin xyz**: (-0.02629, 0.006256, 0.000035) m
- **origin rpy**: (-1.570796, 0, 1.336264) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{2}_{15}(q_{14}) = T_{fixed} \cdot R_{axis}(q_{14})$ where:

$$
T_{fixed} = \begin{bmatrix}
0.232388 & 0 & -0.972623 & -0.02629 \\
0.972623 & 0 & 0.232388 & 0.006256 \\
0 & -1 & 0 & 0.000035 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{14}) = \begin{bmatrix}
c_{14} & -s_{14} & 0 & 0 \\
s_{14} & c_{14} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_top_link_1

$L_{2}$ **steering_link_steering_link** -> $L_{16}$ **URDF_bevel_1_link** (continuous)
  Variable: $q_{15}$

- **origin xyz**: (-0.00003, -0.000018, -0.017394) m
- **origin rpy**: (3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{2}_{16}(q_{15}) = T_{fixed} \cdot R_{axis}(q_{15})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & -0.00003 \\
0 & -1 & 0 & -0.000018 \\
0 & 0 & -1 & -0.017394 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{15}) = \begin{bmatrix}
c_{15} & -s_{15} & 0 & 0 \\
s_{15} & c_{15} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_bottom_link_1

$L_{2}$ **steering_link_steering_link** -> $L_{17}$ **URDF_bevel_2_link_3** (continuous)
  Variable: $q_{16}$

- **origin xyz**: (-0.00003, -0.000018, 0.017464) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{2}_{17}(q_{16}) = \begin{bmatrix}
c_{16} & -s_{16} & 0 & -0.00003 \\
s_{16} & c_{16} & 0 & -0.000018 \\
0 & 0 & 1 & 0.017464 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## wheel_link_2

$L_{3}$ **steering_link_steering_link_2** -> $L_{18}$ **1_wheel_link_2** (continuous)
  Variable: $q_{17}$

- **origin xyz**: (0.01681, -0.02116, 0.000035) m
- **origin rpy**: (1.570796, 0, 0.670401) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{3}_{18}(q_{17}) = T_{fixed} \cdot R_{axis}(q_{17})$ where:

$$
T_{fixed} = \begin{bmatrix}
0.783573 & 0 & 0.6213 & 0.01681 \\
0.6213 & 0 & -0.783573 & -0.02116 \\
0 & 1 & 0 & 0.000035 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{17}) = \begin{bmatrix}
c_{17} & -s_{17} & 0 & 0 \\
s_{17} & c_{17} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_top_link_2

$L_{3}$ **steering_link_steering_link_2** -> $L_{19}$ **URDF_bevel_1_link_2** (continuous)
  Variable: $q_{18}$

- **origin xyz**: (0.000035, -0.000004, -0.017394) m
- **origin rpy**: (3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{3}_{19}(q_{18}) = T_{fixed} \cdot R_{axis}(q_{18})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & 0.000035 \\
0 & -1 & 0 & -0.000004 \\
0 & 0 & -1 & -0.017394 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{18}) = \begin{bmatrix}
c_{18} & -s_{18} & 0 & 0 \\
s_{18} & c_{18} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_bottom_link_2

$L_{3}$ **steering_link_steering_link_2** -> $L_{20}$ **URDF_bevel_2_link_2** (continuous)
  Variable: $q_{19}$

- **origin xyz**: (0.000035, -0.000004, 0.017464) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{3}_{20}(q_{19}) = \begin{bmatrix}
c_{19} & -s_{19} & 0 & 0.000035 \\
s_{19} & c_{19} & 0 & -0.000004 \\
0 & 0 & 1 & 0.017464 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## wheel_link_3

$L_{4}$ **steering_link_steering_link_3** -> $L_{21}$ **1_wheel_link_3** (continuous)
  Variable: $q_{20}$

- **origin xyz**: (-0.019092, -0.019127, 0.000035) m
- **origin rpy**: (1.570796, 0, -0.785398) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{4}_{21}(q_{20}) = T_{fixed} \cdot R_{axis}(q_{20})$ where:

$$
T_{fixed} = \begin{bmatrix}
0.707107 & 0 & -0.707107 & -0.019092 \\
-0.707107 & 0 & -0.707107 & -0.019127 \\
0 & 1 & 0 & 0.000035 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{20}) = \begin{bmatrix}
c_{20} & -s_{20} & 0 & 0 \\
s_{20} & c_{20} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_top_link_3

$L_{4}$ **steering_link_steering_link_3** -> $L_{22}$ **URDF_bevel_1_link_3** (continuous)
  Variable: $q_{21}$

- **origin xyz**: (0, -0.000035, -0.017394) m
- **origin rpy**: (3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{4}_{22}(q_{21}) = T_{fixed} \cdot R_{axis}(q_{21})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & 0 \\
0 & -1 & 0 & -0.000035 \\
0 & 0 & -1 & -0.017394 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{21}) = \begin{bmatrix}
c_{21} & -s_{21} & 0 & 0 \\
s_{21} & c_{21} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## bevel_bottom_link_3

$L_{4}$ **steering_link_steering_link_3** -> $L_{23}$ **URDF_bevel_2_link** (continuous)
  Variable: $q_{22}$

- **origin xyz**: (0, -0.000035, 0.017464) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{4}_{23}(q_{22}) = \begin{bmatrix}
c_{22} & -s_{22} & 0 & 0 \\
s_{22} & c_{22} & 0 & -0.000035 \\
0 & 0 & 1 & 0.017464 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## oddom_wheel_limk_1

$L_{11}$ **omni_suspension_link_2_3** -> $L_{24}$ **omni_wheel_link_omni_wheel_link** (continuous)
  Variable: $q_{23}$

- **origin xyz**: (0.021887, 0, 0.0387) m
- **origin rpy**: (0, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$$
T^{11}_{24}(q_{23}) = \begin{bmatrix}
c_{23} & -s_{23} & 0 & 0.021887 \\
s_{23} & c_{23} & 0 & 0 \\
0 & 0 & 1 & 0.0387 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## oddom_wheel_link_2

$L_{12}$ **omni_suspension_link_2** -> $L_{25}$ **omni_wheel_link_omni_wheel_link_2** (continuous)
  Variable: $q_{24}$

- **origin xyz**: (0.021887, 0, 0.0387) m
- **origin rpy**: (-3.141593, 0, 0) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{12}_{25}(q_{24}) = T_{fixed} \cdot R_{axis}(q_{24})$ where:

$$
T_{fixed} = \begin{bmatrix}
1 & 0 & 0 & 0.021887 \\
0 & -1 & 0 & 0 \\
0 & 0 & -1 & 0.0387 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{24}) = \begin{bmatrix}
c_{24} & -s_{24} & 0 & 0 \\
s_{24} & c_{24} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## oddom_wheel_link_3

$L_{13}$ **omni_suspension_link_2_2** -> $L_{26}$ **omni_wheel_link_omni_wheel_link_3** (continuous)
  Variable: $q_{25}$

- **origin xyz**: (-0.021887, 0, 0.0387) m
- **origin rpy**: (-3.141593, 0, 3.141593) rad
- **axis**: (0, 0, 1)

### Local Transform

$T^{13}_{26}(q_{25}) = T_{fixed} \cdot R_{axis}(q_{25})$ where:

$$
T_{fixed} = \begin{bmatrix}
-1 & 0 & 0 & -0.021887 \\
0 & 1 & 0 & 0 \\
0 & 0 & -1 & 0.0387 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

$$
R_{axis}(q_{25}) = \begin{bmatrix}
c_{25} & -s_{25} & 0 & 0 \\
s_{25} & c_{25} & 0 & 0 \\
0 & 0 & 1 & 0 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## z_link

$L_{14}$ **z_frame_3** -> $L_{27}$ **aluminium_plate_2_1** (prismatic)
  Variable: $q_{26}$

- **origin xyz**: (0, -0.018, 0.284642) m
- **origin rpy**: (-1.570796, 0, -3.141593) rad
- **axis**: (0, -1, 0)
- **limits**: [-0.1675, 0.195] m

### Local Transform

$$
T^{14}_{27}(q_{26}) = \begin{bmatrix}
-1 & 0 & 0 & 0 \\
0 & 0 & -1 & -0.018 - q_{26} \\
0 & -1 & 0 & 0.284642 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## r_link

$L_{27}$ **aluminium_plate_2_1** -> $L_{28}$ **r_link_3** (prismatic)
  Variable: $q_{27}$

- **origin xyz**: (0.180723, 0.02975, -0.0165) m
- **origin rpy**: (1.570796, 0, 1.570796) rad
- **axis**: (0, 0, 1)
- **limits**: [0.125, 0.505] m

### Local Transform

$$
T^{27}_{28}(q_{27}) = \begin{bmatrix}
0 & 0 & 1 & 0.180723 \\
1 & 0 & 0 & 0.02975 \\
0 & 1 & 0 & -0.0165 + q_{27} \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## gripper_link

$L_{28}$ **r_link_3** -> $L_{29}$ **SXEBSZ13_95_assembly_LAYOUT_1** (prismatic)
  Variable: $q_{28}$

- **origin xyz**: (0.0175, 0, -0.645) m
- **origin rpy**: (-1.570796, 0, -1.570796) rad
- **axis**: (0, -1, 0)
- **limits**: [-0.06, 0] m

### Local Transform

$$
T^{28}_{29}(q_{28}) = \begin{bmatrix}
0 & 0 & 1 & 0.0175 \\
-1 & 0 & 0 & -q_{28} \\
0 & -1 & 0 & -0.645 \\
0 & 0 & 0 & 1 \\
\end{bmatrix}
$$

---

## Global Transform Chains

Transform from root $L_0$ to any link, as product of local transforms along the kinematic chain.

$$T^{0}_{2} = T^{0}_{1} \cdot T^{1}_{2}(q_{1})\quad (L_0 \to L_{2}: \text{steering_link_steering_link})$$

$$T^{0}_{3} = T^{0}_{1} \cdot T^{1}_{3}(q_{2})\quad (L_0 \to L_{3}: \text{steering_link_steering_link_2})$$

$$T^{0}_{4} = T^{0}_{1} \cdot T^{1}_{4}(q_{3})\quad (L_0 \to L_{4}: \text{steering_link_steering_link_3})$$

$$T^{0}_{5} = T^{0}_{1} \cdot T^{1}_{5}(q_{4})\quad (L_0 \to L_{5}: \text{top_gear_link_1})$$

$$T^{0}_{6} = T^{0}_{1} \cdot T^{1}_{6}(q_{5})\quad (L_0 \to L_{6}: \text{top_gear_link_1_2})$$

$$T^{0}_{7} = T^{0}_{1} \cdot T^{1}_{7}(q_{6})\quad (L_0 \to L_{7}: \text{top_gear_link_1_3})$$

$$T^{0}_{8} = T^{0}_{1} \cdot T^{1}_{8}(q_{7})\quad (L_0 \to L_{8}: \text{bottom_gear_link_7})$$

$$T^{0}_{9} = T^{0}_{1} \cdot T^{1}_{9}(q_{8})\quad (L_0 \to L_{9}: \text{bottom_gear_link_7_2})$$

$$T^{0}_{10} = T^{0}_{1} \cdot T^{1}_{10}(q_{9})\quad (L_0 \to L_{10}: \text{bottom_gear_link_7_3})$$

$$T^{0}_{11} = T^{0}_{1} \cdot T^{1}_{11}(q_{10})\quad (L_0 \to L_{11}: \text{omni_suspension_link_2_3})$$

$$T^{0}_{12} = T^{0}_{1} \cdot T^{1}_{12}(q_{11})\quad (L_0 \to L_{12}: \text{omni_suspension_link_2})$$

$$T^{0}_{13} = T^{0}_{1} \cdot T^{1}_{13}(q_{12})\quad (L_0 \to L_{13}: \text{omni_suspension_link_2_2})$$

$$T^{0}_{14} = T^{0}_{1} \cdot T^{1}_{14}(q_{13})\quad (L_0 \to L_{14}: \text{z_frame_3})$$

$$T^{0}_{15} = T^{0}_{1} \cdot T^{1}_{2}(q_{1}) \cdot T^{2}_{15}(q_{14})\quad (L_0 \to L_{15}: \text{1_wheel_link})$$

$$T^{0}_{16} = T^{0}_{1} \cdot T^{1}_{2}(q_{1}) \cdot T^{2}_{16}(q_{15})\quad (L_0 \to L_{16}: \text{URDF_bevel_1_link})$$

$$T^{0}_{17} = T^{0}_{1} \cdot T^{1}_{2}(q_{1}) \cdot T^{2}_{17}(q_{16})\quad (L_0 \to L_{17}: \text{URDF_bevel_2_link_3})$$

$$T^{0}_{18} = T^{0}_{1} \cdot T^{1}_{3}(q_{2}) \cdot T^{3}_{18}(q_{17})\quad (L_0 \to L_{18}: \text{1_wheel_link_2})$$

$$T^{0}_{19} = T^{0}_{1} \cdot T^{1}_{3}(q_{2}) \cdot T^{3}_{19}(q_{18})\quad (L_0 \to L_{19}: \text{URDF_bevel_1_link_2})$$

$$T^{0}_{20} = T^{0}_{1} \cdot T^{1}_{3}(q_{2}) \cdot T^{3}_{20}(q_{19})\quad (L_0 \to L_{20}: \text{URDF_bevel_2_link_2})$$

$$T^{0}_{21} = T^{0}_{1} \cdot T^{1}_{4}(q_{3}) \cdot T^{4}_{21}(q_{20})\quad (L_0 \to L_{21}: \text{1_wheel_link_3})$$

$$T^{0}_{22} = T^{0}_{1} \cdot T^{1}_{4}(q_{3}) \cdot T^{4}_{22}(q_{21})\quad (L_0 \to L_{22}: \text{URDF_bevel_1_link_3})$$

$$T^{0}_{23} = T^{0}_{1} \cdot T^{1}_{4}(q_{3}) \cdot T^{4}_{23}(q_{22})\quad (L_0 \to L_{23}: \text{URDF_bevel_2_link})$$

$$T^{0}_{24} = T^{0}_{1} \cdot T^{1}_{11}(q_{10}) \cdot T^{11}_{24}(q_{23})\quad (L_0 \to L_{24}: \text{omni_wheel_link_omni_wheel_link})$$

$$T^{0}_{25} = T^{0}_{1} \cdot T^{1}_{12}(q_{11}) \cdot T^{12}_{25}(q_{24})\quad (L_0 \to L_{25}: \text{omni_wheel_link_omni_wheel_link_2})$$

$$T^{0}_{26} = T^{0}_{1} \cdot T^{1}_{13}(q_{12}) \cdot T^{13}_{26}(q_{25})\quad (L_0 \to L_{26}: \text{omni_wheel_link_omni_wheel_link_3})$$

$$T^{0}_{27} = T^{0}_{1} \cdot T^{1}_{14}(q_{13}) \cdot T^{14}_{27}(q_{26})\quad (L_0 \to L_{27}: \text{aluminium_plate_2_1})$$

$$T^{0}_{28} = T^{0}_{1} \cdot T^{1}_{14}(q_{13}) \cdot T^{14}_{27}(q_{26}) \cdot T^{27}_{28}(q_{27})\quad (L_0 \to L_{28}: \text{r_link_3})$$

$$T^{0}_{29} = T^{0}_{1} \cdot T^{1}_{14}(q_{13}) \cdot T^{14}_{27}(q_{26}) \cdot T^{27}_{28}(q_{27}) \cdot T^{28}_{29}(q_{28})\quad (L_0 \to L_{29}: \text{SXEBSZ13_95_assembly_LAYOUT_1})$$

