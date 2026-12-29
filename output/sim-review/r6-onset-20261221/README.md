# 中央R6候補の低速発進と停止保持　2026-12-21

実機はR5と駆動R2のまま。[台上での停止](../r5-onset-20261221/README.md)を起点に、中央の5 ms区間に速度の始点と傾きを設定した。中央候補 `2fa8eca1` は未配備。**加速度修正だけでは32条件中18条件。次の候補は低速PIだけを旧式に戻す構成**。駆動の設定変更は比較用の実行ファイル内に限定した。

## 比較

[全288件の数値](sweep.csv)・[試験コード](../../../central_firmware/sil/drive_onset_sweep.cpp)・[モーター模型](../../../central_firmware/sil/drive_plant.cpp)

駆動R2の1 kHz処理に、静止摩擦350〜500 raw（10刻み）×正逆2方向を入力した。3局のモデルは同一で集計は代表1局。角度90°固定、300 ms静止、18.36 rpmへ200 rpm/sで加速、発進開始800 ms後から減速。R5は段階的な目標更新のみ。ramp以降は5 msごとに区間の傾きを設定し、端数区間も速度上限で打ち切る。

| 条件 | 速度条件を満たす数 / 32 | 420 rawで5 rpm到達 (ms) | 全条件の最大輪速 (rpm) | 静止判定後の最大絶対輪速 (rpm) |
|---|---:|---:|---:|---:|
| R5相当 | 4 | 555 | 18.69 | 0.88 |
| R6 ramp | 18 | 140 | 18.38 | 0.95 |
| ramp＋旧P | 32 | 80 | 13.04 | 0.00 |
| ramp＋旧I | 22 | 125 | 20.55 | 0.65 |
| ramp＋旧PI | 32 | 80 | 18.87 | 0.00 |
| ramp＋クーロン摩擦補償 | 32 | 60 | 37.68 | 0.78 |
| ramp＋粘性補償 | 26 | 110 | 21.45 | 1.15 |
| ramp＋固着時積分8倍 | 32 | 120 | 23.41 | 2.80 |
| ramp＋旧PI・両摩擦項・積分増幅 | 32 | 50 | 33.11 | 0.01 |

- 速度条件は355〜795 msに5 msごとの駆動返信が指令方向5 rpm以上、パルス中の模型ピーク40 rpm未満。遅延6 ms、電流遅延2 ms。前回報告の簡易計算から、今回はV2_STATEに丸めた返信に変更した。370 rawのR5では355 ms時点で4.999 rpm。420 rawの555 msは判定を越えて観測を続けた反実仮想で、実機は途中停止する。
- ゼロ目標到達後、絶対輪速3 rpm未満が100標本連続した時点から再回転を調査。ゼロ到達の1〜2秒後に5 rpmを超えた例は0件。旧P単独は立上がるが定速不足。旧PIで420 rawのピークは17.48 rpm。摩擦補償は速度超過の余裕が小さい。
- これらは発進比較。対称負荷、外力なし、固着値は仮定であり実機の成功率ではない。負荷の非対称性、実測された保持中の片側再回転、温度、床との滑りを保証しない。実機での採用前に停止後の再回転を実測する。
- [WPILibのフィードフォワード式](https://docs.wpilib.org/en/stable/docs/software/advanced-controls/introduction/introduction-to-feedforward.html)を参考に、加速と摩擦項を分けた。電圧係数は転用していない。[Beerensの摩擦と位置決めに関する研究](https://research.tue.nl/files/146206961/20200302_Beerens.pdf#page=64)を参考に、始動以外に停止後の挙動も評価した。

## 結合確認と未解決事項

- ROS 2のsil_bridge_cliは駆動R2と同じdrive_rx/drive_tickを呼ぶ。旧dev16はswerve_silに残した。実際の中央アプリと駆動3局を使う動的試験では、前回の舵角から420 rawで低速回転完了、500 rawでWheelError・出力停止を確認。極性プローブは最初の正方向観測を250 msから逆方向と同じ350 msへ変更。復帰時に微小な逆向き発進を要したケースが解消し、実時間DDSとステップSILで全8符号の判定に成功。上限・停止期限は維持。
- 5枚のARM模擬は理想輪速を使う。給電、台上、床上、解放時停止、再始動なしを確認。異常注入は非常停止1 ms、測位送信破棄21 ms、入力断181 ms。**SPI新着停止は36 msで35 msの基準を超過し、全体は不合格**。保存BINと一致するR5でも同じ注入位相で36 ms。初回無効標本の記録と連続3回無効時の推定異常を区別し、コイル遮断と50 Hzの停止通知を個別に確認した。R6の配備は保留。
- 配布候補は[マニフェスト](../../../firmware/releases/central-v3-can-relay-20261221-r6/manifest.json)に記載。BINはGit外。ARMビルド後に `python3 firmware/scripts/package_v3_can.py` でハッシュ照合。動作試験の結果で実機台帳を更新していない。

## 再現（リポジトリ直下）

```bash
cmake -S central_firmware -B central_firmware/build/host
cmake --build central_firmware/build/host -j4
ctest --test-dir central_firmware/build/host --output-on-failure
central_firmware/build/host/sil/drive_onset_sweep > /tmp/onset.csv
diff -u output/sim-review/r6-onset-20261221/sweep.csv /tmp/onset.csv
```
