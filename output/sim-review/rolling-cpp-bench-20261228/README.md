# 走行回収 経路選択の C++17 高速化 & 1 ms 非同期 SIL 検証

2026-12-28 ・ 対象: `simulation/isaac_sim/rolling/search_route.py` → `simulation/isaac_sim/rolling/cpp/` + `fast_route.py`

[比較グラフ HTML](comparison.html) ・ [集計 JSON](bench_results.json) ・ [288条件明細 CSV](bench_trials.csv)

## 概要

散った球の LiDAR 追跡＋手元カメラ走行回収（`941c78d8` / `85b553c4`）における経路選択 `search_route.choose()` のホットパスを C++17（ゼロヒープ・固定長スタックバッファ・事前計算 Bernstein 基底）で実装し、`ctypes` ラッパー（`fast_route.py`）および 1 ms 制御ループ非同期ワーカー（`RollingAsyncPlanner` / `AsyncRouteWorker`）を構築した。

- **計算時間（288条件）**: Python 中央値 **47.15 ms** / P95 **206.70 ms** / 最大 **310.25 ms** → C++17 コア中央値 **0.76 ms**（**62.4×**） / P95 **2.96 ms**（**69.8×**） / 最大 **5.33 ms**（**58.2×**）。Python `ctypes` 経由の E2E でも中央値 **0.88 ms** / 最大 **5.49 ms** と目標（10 ms 未満）を大幅に達成した。
- **出力一致（288条件）**: 可否判定・選択トラック・経路パラメータ（`angle`, `spin`, `focus`, `exit`, `gate`, `end`, `via` 有無）が **288 / 288 完全一致**。全区間（`order = 0, 1, 2`）の最大軌跡誤差は **3.03e-15**（倍精度丸め誤差のみ）。
- **1 ms 制御ループ非同期 SIL（2000 ticks @ 1 kHz）**: 別スレッド非同期実行時に 200 回の経路探索を連続処理しながら、1 ms 制御ループの処理時間は中央値 **0.60 µs**・最大 **8.75 µs**、**1 ms 超過 0 回**、周期ジッタ中央値 **0.39 µs**（ベースライン 0.42 µs と同等）を確認した。

## 1. Python ボトルネック解析

`cProfile` で `search_route.choose()` を計測した結果、処理時間の約 95% が `Rendezvous.evaluate()` に集中していた。

| 処理 | 主なコスト要因 | C++17 での対策 |
|---|---|---|
| `quality()`（約 42%） | 18〜27 シフトを一括ベクトル評価（早期失敗しても全シフト計算）、`np.linalg.norm` / `np.arctan2` / `wheel_vectors` の繰り返し | 1 シフトずつ早期リターン、`-fno-math-errno`、外接半径による `atan2` スキップ、`sqrt` 回数削減、ゼロヒープ |
| `best_blend()`（約 27%） | `BPoly.__call__`（SciPy Python 層）の大量呼び出し | 71 点固定グリッドの 6 次 Bernstein 基底 `B0/B1/B2`・`BUMP` を起動時に 1 回だけ事前計算 |
| `_connect()` / `blend()`（約 16%） | 候補ごとの `BPoly.from_derivatives` 構築 | 5 次 Hermite → 6 次 Bernstein 昇次を閉形式の配列演算で直接計算 |
| `Footprint(robot)` | `choose()` 呼び出しごとの `ConvexHull` 再計算 | `robot` インスタンスごとに 1440 分割 LUT（`support`, `radius`）をキャッシュ |
| 角度・旋回非依存チェック | `target` 境界・他球離隔・`trench` 干渉を全 `(angle, spin)` で再実行 | `(turn, track)` ごとに 1 回だけ事前判定 |

## 2. 288条件 計算時間・出力一致ベンチマーク

多様な 288 条件（単球・2〜3 球密集・壁際・外側回り込み・ロスト障害物・`reserve_motion=True/False`、うち実行可能 171 件・実行不可 117 件・`via` 旋回 8 件・`outside` 回り込み 6 件）で Python 版と C++ 版を対照計測した。

| 実装 | Median (ms) | P90 (ms) | P95 (ms) | P99 (ms) | Max (ms) | Mean (ms) | 高速化倍率 (Median / P95 / Max) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Python (`search_route.choose`) | 47.149 | 180.653 | 206.702 | 262.321 | 310.246 | 77.287 | 1.0× / 1.0× / 1.0× |
| C++17 Core (`rolling_route_choose`) | **0.756** | **2.536** | **2.959** | **3.446** | **5.334** | **1.019** | **62.4× / 69.8× / 58.2×** |
| Python ctypes E2E (`choose_fast`) | **0.881** | **2.691** | **3.081** | **3.591** | **5.486** | **1.144** | **53.5× / 67.1× / 56.6×** |

- 可否判定一致: **288 / 288**
- 選択トラック一致: **288 / 288**
- 経路パラメータ完全一致: **288 / 288**
- 軌跡最大絶対誤差（位置・速度・加速度）: **3.03 × 10⁻¹⁵**
- `Rendezvous.update()` 補正後の軌跡一致および `driveby.run` 通し試験での同一結果も単体テストで確認済み。

## 3. 1 ms 制御ループ 非同期 SIL 検証

`rolling_route_sil_bench`（C++17）により、1 kHz（1 ms 周期）のリアルタイム制御ループを 2000 ticks（2.0 s）走らせ、以下の 3 条件を比較した。非同期ワーカー（`RollingAsyncPlanner`）はロックフリーな atomic スロット経由でリクエスト／結果を受け渡し、RT スレッド側ではミューテックス待機を行わない。

| モード | 1 ms 超過回数 | 完了計画数 | 制御 Tick 処理時間 Median / P95 / Max (µs) | 周期ジッタ Median / P95 / Max (µs) | 探索時間 Median / Max (µs) |
|---|---:|---:|---:|---:|---:|
| Baseline（経路探索なし） | 0 | 0 | 0.55 / 0.66 / 3.96 | 0.42 / 18.63 / 23.76* | — |
| **Async Worker（別スレッド非同期）** | **0** | **200** | **0.60 / 1.48 / 8.75** | **0.39 / 26.99 / 42.68** | 517.5 / 931.7 |
| Sync Inline（1 ms ループ内同期） | 0（上限近接） | 40 | 0.58 / 0.78 / 999.18 | 0.42 / 3.13 / 47.88 | 514.1 / 997.5 |

\* Baseline の最大ジッタには Linux 非 RT カーネルの単発 OS スケジューラ遅延（934.5 µs）が含まれる。制御 Tick の処理時間自体は全 2000 ticks で 10 µs 未満。また Sync Inline はこの 3 球合成負荷でも 999.18 µs に達しており、288 条件のワーストケース（5.33 ms）を同期実行すれば 1 ms 周期を確実に超過するため、非同期ワーカー構成が必須である。

## 4. ビルド・テスト実行手順

```bash
# 1. C++17 共有ライブラリおよび 1 ms 非同期 SIL ベンチのビルド
cmake -S simulation/isaac_sim/rolling/cpp -B simulation/isaac_sim/rolling/cpp/build -DCMAKE_BUILD_TYPE=Release
cmake --build simulation/isaac_sim/rolling/cpp/build -j4

# 2. C++ 1 ms 非同期 SIL ベンチ単体実行
./simulation/isaac_sim/rolling/cpp/build/rolling_route_sil_bench

# 3. 出力一致・非同期ワーカー・driveby 通しテスト（5件）
D=simulation/isaac_sim
PY="$HOME/isaacsim-env/bin/python"
PYTHONPATH="$PWD:$PWD/$D:$PWD/simulation/workbench${PYTHONPATH:+:$PYTHONPATH}" \
OPENBLAS_NUM_THREADS=1 \
"$PY" -m unittest -v simulation/isaac_sim/rolling/cpp/test_fast_route.py

# 4. 288条件ベンチマーク再実行（JSON / CSV / HTML 再生成）
PYTHONPATH="$PWD:$PWD/$D:$PWD/simulation/workbench${PYTHONPATH:+:$PYTHONPATH}" \
OPENBLAS_NUM_THREADS=1 \
"$PY" simulation/isaac_sim/rolling/cpp/run_benchmark.py --out output/sim-review/rolling-cpp-bench-20261228
```

## 5. 残課題

- `Rendezvous.update()`（接近中の再観測・手元カメラ補正時の `quality` 再評価）の C++ 化は本タスク対象外（現状 1 回あたり数 ms 未満だが、ROS 2 C++ プランナーノード直結時には共通化するとさらに一貫性が高まる）。
- mini PC 実機（RT 優先度 `SCHED_FIFO`・CPU コア分離環境）での 1 ms ジッタ実測および ROS 2 ハイブリッド層への組込みは次フェーズで検証する。
