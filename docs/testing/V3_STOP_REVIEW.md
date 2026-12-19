# V3 通信欠落と停止経路のレビュー（2026-12-20）

**レビュー後の実装**　2026-12-20、[往復ホスト](V3_CROSS_CYCLE.md)に判定の分離と初回停止理由の保存を実装。Jazzyで専用メッセージあり・なしの両構成で各27件合格。mini PC未反映。以下は変更前の調査記録。

**最初に見直すのはROS往復の収録判定。** 比較用の画像・LiDAR・十字結果の配信が止まると、走行に使う値が正常でもホストがSTOPを送る。手動・校正はこの判定を通らない。今回の実機中断の原因は未確定。制御期限、実機、運転コードは変更していない。

## 何が止めたか

| 観測 | 読み方 |
|---|---|
| ホストの `feedback, recording or boot changed` | 同じ例外に中央・駆動・IMUの鮮度、状態、記録、boot変更が集約される。メッセージだけでCAN断とは判定できない。 |
| 駆動の `V2_MISSING` | 舵角、電流送信、処理周期、モーター応答、COMMITをまとめた減速表示。中央がAPPLIEDの減速扱いにしても指令欠落とは限らない。 |
| 停止理由9 | 停止処理に入った後の静止確認期限。過去の浮上試験にはR1解放が先の例がある。 |
| DEV6・駆動DEV3での逆旋回検証不成立 | 2回目はID1、2が最低16.16 rpmに対して8.99、13.26 rpm。通信断の証拠にはならない。 |

対象は `claude/dev1-20261220` の `ede0053` に作業中の差分を含む。配備記録は中央DEV7、駆動DEV4、測位DEV2。中央・駆動のmanifest記載の上書きソースはSHA-256一致。配備記録の無励磁4秒の結果と走行時の負荷は区別する。実機の生ログは今回再解析していない。

## ROS往復で再現した経路

対象ファイルは `ros2_ws/src/dsd_ros2/dsd_ros2/` の `trial_recorder_node.py`（SHA-256先頭 32bb07d8）と `roundtrip_node.py`（f4594ee4）。記録側は100 msごとに7トピックすべての最終受信が450 ms未満か確認する。往復側は最後の正常通知から600 msで中止する。十字が写らなくても新しい判定が届いていれば配信途絶には当たらない。

既存の `test_roundtrip_ros.py` のTestTrialを使い、ROS入出力をスタブに置換。実コードの両healthとtickを使い、開始後20 ms刻み、記録通知100 ms刻みで、4秒時点を最後に1系統だけ更新を止めた。正常対照は約7秒間STOPなし。画像、scan、cross、trial/sampleはそれぞれ最終更新から1.00秒でSTOP送信。位相固定の結果であり、実機の停止時間ではない。

**最小変更案（メモリ上で比較、未適用）**　開始前は既存の全項目と十字確認を維持。開始後は同一試験IDの記録通知で odom、imu/data_raw、state/drive、trial/sample の4系統を確認する。比較専用3系統の欠測区間は採点に残す。通知に新しい判定がないときは従来判定を使う。制御値の直接監視、R1、非常停止、再始動条件は維持する。

- 同じ模擬で比較専用3系統を個別に落とすと観測終了までSTOPなし。4系統の各欠測では1.00秒、記録通知自体の途絶では0.60秒でSTOP。実際のDDS・MCAP・モーター応答は対象外。
- 独立レビューで、起動時と走行中の判定の混同、launchの全体終了、通常モードとDEV_HOSTの差を再点検した。プロセス終了・scan形式異常は別経路。障害物監視に使うセンサーにはこの案を適用しない。
- 適用前にJazzyで開始前欠測、途中欠測と復帰、記録プロセス終了、制御途絶、停止後の復帰で自動再始動しないことを確認する。過去の中断は、最初のSTOP送信と中央状態遷移の前後で各受信齢・起動番号・適用番号を突き合わせる。

## 中央・駆動の欠落試験

[既存の試験](../../central_firmware/tests/comm_loss_study.cpp)を再実行した。中央5 ms、駆動1 ms、0.3 / 0.8 / 2.0 m/s、固定位相の連続欠落は各条件12例。判定は一度でもRunningを離れたか。減速の有無や物理的な停止距離は示さない。

- 片輪軌道、COMMIT、測位、操作、全駆動返信の各経路で、5・10・20・30・40 msの離脱は計0/300。50 msでは片輪軌道・COMMIT・全駆動返信が各12/12離脱。STATEの期限150 msより先に適用確認の期限50 msが効き得る。
- 測位・操作は100 msで各0/12、150 msで各12/12離脱。独立欠落0.01〜5%は0/240、重複・逆順・送信失敗は0/36。全876ケースで離脱228件。
- 模擬は通常のHELLO。実機往復はDEV_HOSTで中央のlocal_manual経路を使い、中央の測位監視が異なる。ホストの測位監視は残す。実機CANの調停、USB負荷、床走行は再現していない。

リポジトリ直下での再現手順。ホストCTestは22/22、C・C++・Pythonの期限境界比較も合格。

```bash
cmake -S central_firmware -B firmware/build/host
cmake --build firmware/build/host -j4
ctest --test-dir firmware/build/host --output-on-failure
python3 -m unittest tools.test_comm_loss
python3 - <<'PY'
from collections import defaultdict
from pathlib import Path
from central_firmware.tests.comm_loss_study import run
rows = run(Path('.'), Path('firmware/build/host'))
groups = defaultdict(list)
for r in rows:
    groups[r['path'], r['width'], r['p']].append(int(r['stop']))
print(len(rows), sum(int(r['stop']) for r in rows))
for key, flags in groups.items():
    print(key, sum(flags), len(flags))
PY
```

## 外部実装から採った考え方

[ros2_control Jazzy](https://github.com/ros-controls/ros2_controllers/blob/jazzy/diff_drive_controller/src/diff_drive_controller.cpp#L108-L116)は指令時刻を使い、[Nav2 Jazzy](https://github.com/ros-navigation/navigation2/blob/jazzy/nav2_collision_monitor/src/collision_monitor_node.cpp#L397-L413)は衝突監視に使うセンサーの失効を扱う。[ODrive](https://docs.odriverobotics.com/v/latest/manual/can-protocol.html#watchdog)も監視期限を更新する指令を限定する。V3では監視対象を用途で分ける。各実装の期限値は流用しない。[DavisらのCAN送信キュー研究](https://www.cs.york.ac.uk/rts/static/papers/R%3ADavis%3A2011.pdf)を踏まえ、ログ負荷は平均帯域に加え制御送信待ちと連続欠落で比較する。
