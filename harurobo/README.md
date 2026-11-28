# 春ロボ2027 Ubuntu引き継ぎ

開幕4球の制御案、衝突・展開リミット、試算の入力と結果、Windowsから移したURDF一式を収録。

## Ubuntuで開く

リポジトリのルートで実行する。

```bash
bash harurobo/restore-urdf.sh
cd harurobo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install numpy scipy
python tools/arm_collision_map.py --model URDF/v2-agent-model/agent_model.py --phase start --pose -210 0 125
```

Python 3.10以上を使用する。復元スクリプトは分割ファイルのSHA256を照合し、`harurobo/URDF` に展開する。既存の`URDF`がある場合は停止する。ROS 2で表示する場合は、復元した説明パッケージ内のREADMEを参照する。

## 作業の入口

- [制御シーケンス草案](specs/harurobo2027_control_sequence_draft.md)
- [上半身の干渉・展開制限データ](maps/arm-collision-map.json)
- [機体の外形を枠に重ねる俯瞰図](maps/harurobo-arm-fit-view.html)
- [上半身の制御範囲](maps/harurobo-arm-deployment-limit.html)
- [4球の走行・発進と昇降の比較](maps/harurobo-four-ball-lift-drive.html)

前の試算では、26.25秒の4球経路を808姿勢で照合すると水平展開枠の超過は0、自己干渉候補は298姿勢だった。1球目の候補は車体XY (1089.5, 2427.0) mm、θ −90°、R 245 mm。2〜4球目を含め、取り直した停車候補から保持物・残球・木枠・カゴを含めた経路を再計算する。スタート脱出と実機タイムは未確認。

## 過去のタイム試算を再現

```bash
python planning/harurobo-four-ball-timing.py planning/plan.json
python planning/harurobo-four-ball-curves.py planning/plan.json
python planning/harurobo-four-ball-lift-drive.py planning/plan.json
```

これらは新しい上半身の干渉判定を入れる前の比較用スクリプト。実行すると`planning/`内の対応する結果JSONを再生成する。吸着・搬送を実機で実行するコマンドは含まない。
