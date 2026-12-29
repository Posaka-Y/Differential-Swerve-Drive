"""Scenario configurations and shared constants for trench-basket recovery benchmarks."""

from __future__ import annotations

from dataclasses import asdict, dataclass

# Standard cargo load presets inside the basket (local XY offsets in mm)
CARGO_EMPTY: tuple[tuple[float, float], ...] = ()
CARGO_ONE_CENTER: tuple[tuple[float, float], ...] = ((0.0, 0.0),)
CARGO_ONE_EDGE: tuple[tuple[float, float], ...] = ((-70.0, 0.0),)
CARGO_TWO: tuple[tuple[float, float], ...] = ((-42.0, 0.0), (42.0, 0.0))
CARGO_THREE: tuple[tuple[float, float], ...] = ((-45.0, -33.0), (45.0, -33.0), (0.0, 45.0))


@dataclass(frozen=True)
class OpponentObstacle:
    """Cylindrical opponent robot obstacle in field coordinates (red/west frame)."""

    x_m: float
    y_m: float
    radius_m: float = 0.36
    label: str = "opponent"


@dataclass(frozen=True)
class TrialConfig:
    """Single reproducible trial configuration for post-trench-entry basket recovery."""

    name: str
    description: str
    lane_index: int = 0  # 0=T1, 1=T2, 2=T3, 3=T4
    dx_mm: float = 0.0  # Basket X offset from own-head center (positive = toward far head)
    dy_mm: float = 0.0  # Basket Y offset from lane center (positive = toward T1/+Y)
    yaw_deg: float = 0.0  # Basket orientation perturbation (deg)
    cargo_balls: tuple[tuple[float, float], ...] = CARGO_ONE_CENTER
    occluder_ball_rel_m: tuple[float, float] | None = None  # Floor ball relative to basket along view ray
    opponent: OpponentObstacle | None = None
    basket_moving_mm: float = 0.0  # Displacement injected on scan 3 to test stale-fix rejection
    range_bias: float = 0.02  # +2% LiDAR range bias (matching 12/26 offset_scan)
    uncertainty_m: float = 0.005  # Safety uncertainty bound added on top of 5 mm geometric clearance
    seed: int = 26122801
    expected_outcome: str = "success"  # "success" or "safe_abort"
    record_video: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def build_benchmark_scenarios() -> list[TrialConfig]:
    """Curated, reproducible quantitative benchmark suite (16 trials).

    Covers:
    - Nominal centered cases (empty, 1 ball, 3 balls)
    - Displaced & rotated baskets across T1 and T2 with 1-3 cargo balls
    - Challenging corner case (representative video case)
    - Safety abort guards: floor-ball occlusion, moving basket, out-of-margin corner,
      and opponent robot blocking the trench corridor
    """
    return [
        # 1. Nominal centered baselines
        TrialConfig(
            name="t1_nominal_empty",
            description="T1 中央配置・空かご（基準）",
            lane_index=0,
            dx_mm=0.0,
            dy_mm=0.0,
            yaw_deg=0.0,
            cargo_balls=CARGO_EMPTY,
            seed=26122801,
            expected_outcome="success",
        ),
        TrialConfig(
            name="t1_nominal_3balls",
            description="T1 中央配置・3球入り（基準）",
            lane_index=0,
            dx_mm=0.0,
            dy_mm=0.0,
            yaw_deg=12.0,
            cargo_balls=CARGO_THREE,
            seed=26122802,
            expected_outcome="success",
        ),
        # 2. Moderate & large lateral/longitudinal offsets + yaw perturbations + cargo
        TrialConfig(
            name="t1_offset_dy150_1ball",
            description="T1 横ずれ+150 mm・角度+15°・1球（偏り）",
            lane_index=0,
            dx_mm=-20.0,
            dy_mm=150.0,
            yaw_deg=15.0,
            cargo_balls=CARGO_ONE_EDGE,
            seed=26122803,
            expected_outcome="success",
        ),
        TrialConfig(
            name="t1_offset_dy_neg200_2balls",
            description="T1 横ずれ-200 mm・前後+25 mm・角度-20°・2球",
            lane_index=0,
            dx_mm=25.0,
            dy_mm=-200.0,
            yaw_deg=-20.0,
            cargo_balls=CARGO_TWO,
            seed=26122804,
            expected_outcome="success",
        ),
        TrialConfig(
            name="t1_offset_dy260_yaw35_3balls",
            description="T1 横ずれ+260 mm・前後-30 mm・角度+35°・3球（代表動画ケース）",
            lane_index=0,
            dx_mm=-30.0,
            dy_mm=260.0,
            yaw_deg=35.0,
            cargo_balls=CARGO_THREE,
            seed=26122805,
            expected_outcome="success",
            record_video=True,
        ),
        TrialConfig(
            name="t1_offset_dy_neg280_3balls",
            description="T1 横ずれ-280 mm・前後+30 mm・角度-30°・3球",
            lane_index=0,
            dx_mm=30.0,
            dy_mm=-280.0,
            yaw_deg=-30.0,
            cargo_balls=CARGO_THREE,
            seed=26122806,
            expected_outcome="success",
        ),
        TrialConfig(
            name="t1_offset_dy300_2balls",
            description="T1 横ずれ+300 mm・前後0 mm・角度+25°・2球",
            lane_index=0,
            dx_mm=0.0,
            dy_mm=300.0,
            yaw_deg=25.0,
            cargo_balls=CARGO_TWO,
            seed=26122807,
            expected_outcome="success",
        ),
        TrialConfig(
            name="t1_offset_dy_neg300_1ball",
            description="T1 横ずれ-300 mm・前後-25 mm・角度-40°・1球",
            lane_index=0,
            dx_mm=-25.0,
            dy_mm=-300.0,
            yaw_deg=-40.0,
            cargo_balls=CARGO_ONE_CENTER,
            seed=26122808,
            expected_outcome="success",
        ),
        # 3. Different lane (T2) + zero range bias sensitivity
        TrialConfig(
            name="t2_offset_dy220_2balls",
            description="T2 横ずれ+220 mm・前後-20 mm・角度+18°・2球",
            lane_index=1,
            dx_mm=-20.0,
            dy_mm=220.0,
            yaw_deg=18.0,
            cargo_balls=CARGO_TWO,
            seed=26122809,
            expected_outcome="success",
        ),
        TrialConfig(
            name="t2_offset_dy_neg240_zero_bias",
            description="T2 横ずれ-240 mm・倍率誤差0%・3球",
            lane_index=1,
            dx_mm=15.0,
            dy_mm=-240.0,
            yaw_deg=-15.0,
            cargo_balls=CARGO_THREE,
            range_bias=0.0,
            seed=26122810,
            expected_outcome="success",
        ),
        # 4. Partial opponent presence outside corridor (adjacent lane / far side) -> should still succeed
        TrialConfig(
            name="t1_opponent_adjacent_lane",
            description="T1 横ずれ+180 mm・相手機は隣列T2側（非干渉）",
            lane_index=0,
            dx_mm=-15.0,
            dy_mm=180.0,
            yaw_deg=10.0,
            cargo_balls=CARGO_TWO,
            opponent=OpponentObstacle(x_m=3.40, y_m=4.443, radius_m=0.36, label="opponent_t2"),
            seed=26122811,
            expected_outcome="success",
        ),
        # 5. Safety abort / guard cases (MUST NOT grasp blindly)
        TrialConfig(
            name="guard_occluder_floor_ball",
            description="安全中止: かご手前の床球によるLiDAR遮蔽（+180 mm）",
            lane_index=0,
            dx_mm=-20.0,
            dy_mm=180.0,
            yaw_deg=20.0,
            cargo_balls=CARGO_THREE,
            occluder_ball_rel_m=(-0.205, -0.045),
            seed=26122812,
            expected_outcome="safe_abort",
        ),
        TrialConfig(
            name="guard_moving_basket_stale_fix",
            description="安全中止: 3走査目にかごが20 mm移動（静止不一致検出）",
            lane_index=0,
            dx_mm=0.0,
            dy_mm=150.0,
            yaw_deg=0.0,
            cargo_balls=CARGO_ONE_CENTER,
            basket_moving_mm=20.0,
            seed=26122813,
            expected_outcome="safe_abort",
        ),
        TrialConfig(
            name="guard_margin_exceeded_corner",
            description="安全中止: 極端な角配置（手前45 mm・横+325 mm、余裕不足）",
            lane_index=0,
            dx_mm=-45.0,
            dy_mm=325.0,
            yaw_deg=0.0,
            cargo_balls=CARGO_ONE_CENTER,
            uncertainty_m=0.010,
            seed=26122814,
            expected_outcome="safe_abort",
        ),
        TrialConfig(
            name="guard_opponent_blocking_corridor",
            description="安全中止: 相手機がトレンチ通路中央を阻害（X=3.20 m）",
            lane_index=0,
            dx_mm=0.0,
            dy_mm=120.0,
            yaw_deg=5.0,
            cargo_balls=CARGO_TWO,
            opponent=OpponentObstacle(x_m=3.20, y_m=6.405, radius_m=0.36, label="opponent_blocking"),
            seed=26122815,
            expected_outcome="safe_abort",
        ),
        TrialConfig(
            name="guard_opponent_near_basket",
            description="安全中止: 相手機がかご直近の通路側を阻害（X=2.75 m, Y偏り）",
            lane_index=0,
            dx_mm=-10.0,
            dy_mm=-140.0,
            yaw_deg=-10.0,
            cargo_balls=CARGO_ONE_CENTER,
            opponent=OpponentObstacle(x_m=2.75, y_m=6.28, radius_m=0.36, label="opponent_near"),
            seed=26122816,
            expected_outcome="safe_abort",
        ),
    ]
