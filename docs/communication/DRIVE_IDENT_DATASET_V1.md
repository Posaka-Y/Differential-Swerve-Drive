# Isaac Sim向け駆動同定ログ v1

2026-11-04ユーザー指定。実機の入力と応答を、同一ソフトウェアsnapshotとして保存する。
今後の駆動benchログは通常のSTATE/DIAGに加え、このIDENTを収集し、CSV/metadata/hashへ書き出す。
個体の生ログ・原点情報は`.local/firmware/`配下に保存し、公開用FW成果物と混在させない。

## DRIVE_IDENT_BENCH_V1

駆動CAN3の0x2F0+unit（unit1〜3）、標準FD/BRS64byte、200Hz。
IDENTはboot時計の5ms周期・位相2msで送信。STATEはlease受理時刻から別周期なので、
両者の相対位相が2msに固定される保証はない。各snapshot時刻で扱い、同時送信時のdropは連番で検出する。
codecとbyte幅/IDは`schemas/protocol-v2.json`の`drive_ident_bench`。
本番HELLO capabilityや運転許可の追加ではなく、benchの記録専用。

| offset | 型 | 内容 |
|---:|---|---|
| 0/8/12 | u64/u32/u32 | node boot / sample sequence / snapshot_time_us |
| 16/20/24 | i32各 | 連続steer参照mdeg / rate FF mdeg/s / accel FF mdeg/s² |
| 28/32 | i32各 | wheel参照rpm×1000 / 実steer mdeg |
| 36/38 | i16各 | C620 rotor rpm1/2（減速前） |
| 40/42 | i16各 | 最後に出したmotor電流指令raw1/2 |
| 44/46 | i16各 | C620 feedback電流raw1/2 |
| 48/50/52 | u16各 | rotor encoder1/2（0〜8191）/ AMT（0〜4095） |
| 54/55 | u8各 | motor温度℃1/2 |
| 56/57/58/59 | u8各 | 制御周期ms / flags / feedback age ms1/2 |
| 60 | i32 | wheel参照加速度rpm/s×1000 |

flags bit0 active、1AMTfresh、2motor1fresh、3motor2fresh、4calibrated、5reference valid、6angle initialized、7予約0。
invalidはi32=INT32_MIN、i16=INT16_MIN、u16=65535、温度/age/周期u8=255。
inactive時の参照はinvalid、実際のゼロ電流指令は0として保存する。
node時刻は1ms時計をus表示したもので、1us精度とは主張しない。C620の物理サンプルは非同期なのでageも記録する。
IDENTは記録用でありFIFO満杯ならdropを数える。連番とtime gapを後処理で検査し、制御許可は既存のSTATE/期限側で扱う。

## 出力物

`firmware/scripts/export-drive-dataset.py`はハードを開かず、保存ログから次を生成。

収集tool `test-drive-closed.py`もnative IDENTを受信した正常終了時に自動exportする。
`--dataset-output`省略時はrawログ名`.dataset`、対応releaseは確認したbuild tagの一意一致から選ぶ。
中断/例外ではrawを保持し、必要に応じてexport toolで「未完了」として取り出す。

- `samples.csv`: 秒/rad/rad-s/rad-s²/K、native同一snapshotの参照・実測・電流・encoder・age・有効性。
- `controller_diagnostics.csv`: 50Hzのmode電流/I項/age。200Hz nativeと別レートのまま保存。
- `accepted_goals.csv`/`program.json`: 受理済み目標と時刻。offsetはrun開始角からの絶対差。
- `metadata.json`/`data_dictionary.json`: source/単位/減速比/機構条件/欠測/サンプル品質/FW・設定hash。
- `control_core/`: そのFWに対応したportable C core。Sim用に別PIDを再実装しない。
- `manifest.json`: 全ファイルSHA-256。

CSVの空欄は欠測/未定義で、0へ置換しない。rawも保存し、後から換算を変更できる。
同じ個体でも修理前/修理後を分ける。legacy STATE200Hz＋DIAG50Hzは明示的に別sourceとし、
参照traceを推定で埋めない。legacyの再構成電流には最大1raw丸めと最大25ms sample-holdを明記。

## モデルとの対応

- motor速度はrotor。制御で使う内蔵減速は19.0、steer共通mode8/11、wheel差動mode32/11。
  減速比は現行制御の公称換算で、改めて実測した比ではない。
- joint位置rad、速度rad/s。wheel位置は独立計測していないので実測位置として作らない。
- rotor angleはwrapped値。高回転や欠落時に単純な半周unwrapをすると誤るため、rawと速度/ageを保つ。
- C620電流指令は公式の16384raw=20Aを使う公称換算で、電源電流やトルクNmではない。
  feedback電流の絶対校正とmotorKtがないためNmや実測Aを捏造しない。
- 慣性、wheel半径、接地荷重、DC bus電圧は未提供ならnull。空走データで接地モデルを合格扱いしない。
- core再計算は1ms、観測は5ms。描画fpsから制御時間を作らない。

単位の一次資料: [NVIDIA joint state](https://docs.isaacsim.omniverse.nvidia.com/6.0.1/py/source/extensions/isaacsim.sensors.physics.nodes/docs/ogn/OgnIsaacReadJointState.html)。
電流指令・encoder範囲の一次資料: [DJI C620説明書 p14/p17](https://rm-static.djicdn.com/tem/17348/RoboMaster%20C620%20Brushless%20DC%20Motor%20Speed%20Controller%20V1.01.pdf)。
