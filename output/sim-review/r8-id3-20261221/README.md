# 旧低速PIでの台上再試験　2026-12-21

中央R8 `9be140b9`、駆動R3 `3b616b48`、ホスト `eaa409e`。3輪浮上、上半身隔離。専用旋回指令18.36 rpm、接線ローカル−90°/−90°/+90°。2回ともWheelErrorで中断、出力OFF。タイヤ方向未確定。

| 試験ID | Spinning中の最大絶対輪速 ID1/2/3 (rpm) | 最終回転標本 (rpm) | ID3の指令絶対値和のピーク (A) |
|---|---|---|---:|
| ob-turn-lift-cprbt9t_ | 20.07 / 13.03 / 1.21 | 20.07 / 13.03 / 0 | 1.383 |
| ob-turn-lift-qgiy7_9o | 22.19 / 22.65 / 1.29 | 20.00 / 20.60 / 0 | 1.392 |

ID3は目視でも回転せず。外部干渉なしとの現地確認。両回とも駆動異常コード0、CAN/USB窓内新規ドロップ0。最後の回転標本は判定そのものの瞬間ではない。ID1・2の改善は旧PIと中央の加速度送信の両方を変更した後の観測。

## 条件を広げた模擬

[再生コード](id3.cpp)はR3のdrive_tickを使用。ID1/2は標準模型、ID3だけ前回の非対称負荷の慣性・粘性・動摩擦を使い、静止摩擦を500〜950 rawまで10刻みで掃引。3輪とも初期角90°、ローカル正方向、操舵誤差ゼロ。静止から300 ms後に同じ速度ランプを開始する。

[集計](threshold.csv)ではID3が590 rawで355 ms時点11.51 rpm、600 raw以上で0 rpm。始動しない場合の320 ms時点の2モーター指令絶対値和は1.404 A相当。計測と似た結果を作れるが、実機の摩擦値を同定したものではない。前回の上限500 rawではこの挙動を予測できなかった。実機では角度や軸ごとの抵抗、実電流と指令の差も考えられる。次はV2_CURRENTの各ローター角・実電流と符号付き指令を同時記録して切り分ける。ゲインの追加増加や判定緩和は行っていない。

リポジトリ直下でホストをビルド後に再現できる。

```bash
D=output/sim-review/r8-id3-20261221
g++ -std=c++17 -Icentral_firmware/sil -Icentral_firmware/include -Ifirmware/include -Ifirmware/canonical "$D/id3.cpp" central_firmware/sil/drive_plant.cpp central_firmware/build/host/libcanonical_drive.a -o /tmp/r8id3
/tmp/r8id3 | awk -F, 'NR==1||$2==320||$2==355' | diff -u "$D/threshold.csv" -
```
