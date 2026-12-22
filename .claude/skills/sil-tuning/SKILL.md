---
name: sil-tuning
description: V3の制御調整・ゲイン調整・SIL比較をStage 1→2→3で反復する。
---

リポジトリ直下で docs/communication/CENTRAL_HOST_BOUNDARY_V3.md §6 に従う。
基準版と候補を同条件で測り、時刻・推定・配分・ユニット追従を分離。変更は毎回1パラメータ。
- firmware/canonical/drive_v3_app.c の drive_mode_kp、drive_mode_ki、drive_accel_ff_gain 等。発振時は即中止し変更分を直前の安定値に戻す。
- firmware/src/config/unit_control_defaults.c の current_limit 等の上限変更はユーザー判断。
- 各段の終了コードと短い集計のみ読む。失敗・未検証なら次段へ進まない。

1. ホスト回帰・異常注入とFBゼロの③④を確認。ベンチの駆動部は旧版固定。V3駆動変更は正本を使うテストでも効果を確認する。
```bash
set -eo pipefail
cmake -S central_firmware -B central_firmware/build/host >/dev/null
cmake --build central_firmware/build/host -j4 >/dev/null
ctest --test-dir central_firmware/build/host | tail -4
central_firmware/build/host/sil/swerve_sil | grep central_v3_openloop
```
2. 実ログ再生（NumPy・SciPy）。終了0でも検知数を照合。下記は12/18分。12/13・17も別途検証し、事故検知100%・正常誤検知0%を確認。
```bash
python3 tools/localization/replay_wp4_fusion.py | grep -E 'alerts|h2r|lead'
```
3. ROS 2のSIL結合を確認後、simulation/isaac_sim/v3_overnight.py の対象条件を確認し、Isaac Simで同一外乱の旧PC対V3中央＋ROS 2を比較。旧PCゲイン探索は禁止。
```bash
PYTHONPATH=.:ros2_ws/src/dsd_ros2 bash simulation/isaac_sim/run_ros2.sh --python -m unittest discover -s ros2_ws/src/dsd_ros2/test -p test_e2e_ros2_sil.py
```
対応ログは A=基準、B=候補の試験ディレクトリ。計画・機体・完走条件を揃え、差分表だけ報告。SIL固有出力は各ベンチの同一指標で比較。
```sh
python3 -m tools.runlog summary "$A" --out "$(mktemp -d)"
python3 -m tools.runlog summary "$B" --out "$(mktemp -d)"
python3 -m tools.runlog compare "$A" "$B"
```
実機反復・書込みは禁止。全段合格後、別途承認・無励磁点検・全経路確認を経た確認走行1回のみ。
現地Options 1回で始点・中間静止・帰着まで1サイクルを同一試験IDで収録。中止・異常後は自動再開しない。
