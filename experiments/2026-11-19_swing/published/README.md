# 選定実験データと再解析

実施日2026-11-18。元ログは上書きせずローカル保存し、有用な条件を選んで公開。
`selected-logs.zip`は672ファイル（センサー整数レコード/CSV、motorログ、試験条件、時刻対応）。
`can-evidence.zip`はconfig4/config5の試験区間に対応する実CAN復号値。

センサーrecords.binとsamples.csvは元データとbyte同一。JSONだけST-Link個体IDを除き、
ローカル絶対パスをrepo相対に変更。manifest.jsonに元/公開SHA256を両方記録する。
Flash退避、個体原点、認証情報、未接続/取付ミス条件、コマンド出力は同梱しない。
旧r90g3の固定biasドリフトと中断試験は原因比較用で、正常精度の合否には使わない。

## 復元（repo rootで、同名ファイルが存在しない新規checkoutに対して）

```powershell
python -m zipfile -e experiments/2026-11-19_swing/published/selected-logs.zip experiments/2026-11-19_swing
python -m zipfile -e experiments/2026-11-19_swing/published/can-evidence.zip experiments/2026-11-19_swing/published
```

ローカルの既存rawへ重ねて抽出しないこと。解析は原本を変更せず、新規output名を要求する。
Python依存: numpy, scipy, matplotlib（GUIはpython-can/pyserial/Tk、tools/odom/README参照）。

```powershell
python experiments/2026-11-19_swing/analysis/evaluate_live_fusion.py --tag r45c1 --can-log experiments/2026-11-19_swing/published/can/config5.jsonl --output experiments/2026-11-19_swing/processed/replayed-r45c1
python experiments/2026-11-19_swing/analysis/assess_high_speed_contact.py --tag r45c1 --speed-fraction .8 --output experiments/2026-11-19_swing/processed/replayed-contact
python tools/odom/can_viewer.py --replay experiments/2026-11-19_swing/published/can/config5.jsonl
```

## 結果の範囲

- config5/dev.8はF405内推定→CAN、raw配信、静止bias更新/保持を実験済み。
- ±45°連続90°横断、1.0/1.25rad/s各3セット。融合yaw RMS平均.538/.643deg、輪のみ1.190/1.059deg。
- 位置差RMS平均14.74/22.56mmは名目fixture geometryと信号合わせに依存。自由走行25mm精度を認定しない。
- 高速100ms窓計284で各輪の予測75%未満応答0。上下加速度変動は増加するが、50Hzで輪浮き/高周波振動を証明できない。
- RAM欠測0。CAN受信は一部組立失効/gapあり、結果JSONに明記。正常サンプルだけで無欠落とは言わない。
- 静止30s drift+.009deg。J6約+2%の尺度/取付差は未解明。治具限界として残し、バネ/輪補正は据え置く。
- 実車並進/長距離/位置制御は次段階。追加の600mm定規手動確認は`results/ruler-600mm-informal.json`。事後選定した停止区間で約610mmだったが、粗い単発測定であり、スイングの正式集計や校正には算入しない。

`results/`は選定集計。元の結果に含む私有パスは正規化済み。
再開状態は親HANDOFF.md、ファームはfirmware/releases/CURRENT.json。
