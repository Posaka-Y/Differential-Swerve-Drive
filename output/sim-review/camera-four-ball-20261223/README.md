# 手先カメラで位置を直す開幕4球投入（2026-12-23）

[再生動画](camera-four-ball.mp4)（等倍、赤側）。補正量が最大だった試行32を再生。[高速化した4球投入](../fast-four-ball-20261223/README.md)に、球ごとのカメラ補正を加えた。

## 結果

車体の停止誤差（半径15 mm以内・±1°）、球の置き誤差（半径5 mm以内）、画像の時刻誤差（±15 ms）を乱数で与えた40通り。**誤差の幅は仮定**。

| | カメラなし | カメラあり |
|---|---:|---:|
| 4球とも吸着位置5 mm以内 | 0/40 | **40/40** |
| 球ごと | 20/160 | 160/160 |
| 吸着位置のずれ（中央・最大） | 11.0・23.3 mm | 0.7・2.9 mm |
| 4球目の投入 | 22.8秒 | 22.8〜22.9秒 |

カメラを使わない高速版は22.0秒なので、増加は0.8秒。5 mmは既存シムの判定値で、実機の吸着許容ではない。[数値](trials.json)

PhysXは試行0〜15と32の17通り。17通りとも4球を収納し、機体の接触なし。うち1と13は、かごが約25 mm跳ねて5〜6 mm動いたため不合格（15/17）。機体は触れておらず、かごが床に約5 mm沈んで跳ね返るPhysXの接触計算が原因とみている。未解決。

## 1球ごとの流れ

1. 腕が予定位置の上へ着く直前（最大0.04秒前）から、最初の30 fps画像を撮る。画像はCADの場面を12/16の実機レンズ校正で変換したもの。
2. 見えている球の縁から中心を求め、θ・Rを直す。撮影から指令まで80 msと仮定。Zはその間も下げ続ける。
3. もう1枚撮り、5 mm以内で一致すれば最後の75 mmを真下に降りる。球が見つからない、補正が30 mmを超える、腕が届かない、2枚目が合わない場合は「停止」と判定する。停止後の撮り直しは未実装。
4. 投入は従来どおりフィールド座標で行う。カメラを車体の測位には使わない（確定事項のまま）。

## 分かったこと

- **腕が球の真上に来ると、吸着口が球を隠す。** 円全体を探す従来の検出では見つからない場面がある。球の大きさとレンズ高さから、縁の40%以上が見えれば中心を出す `perception/occluded_ball.py` を追加した。
- **高速版の停車位置では補正できない。** Rの残りが7 mmしかなかった。どの向きにも32 mm動かせる位置へ変更し、Red04だけは持ち上げながら車体を80 mm動かして投入する。
- **カメラの取付位置の誤差は、そのまま吸着のずれになる。** 2枚とも同じだけずれるので、2枚目の確認では見つからない。

| 崩した条件（各12通り） | 4球とも5 mm以内 | 最大ずれ |
|---|---:|---:|
| レンズの前後位置が5 mm違う | 0/12 | 6.6 mm |
| 画像の時刻誤差 ±40 ms | 9/12（残り3は停止判定） | 7.7 mm |
| レンズ高さが8 mm違う | 12/12 | 3.1 mm |
| 明るさ35% | 12/12 | 2.8 mm |

## 実機の前に直すこと

- **ROSのレンズ位置がCADと合わない。** `camera_detector_node.py` の `camera_pose_in_base` は画像の上をθの向きとしているが、CADと、吸着口が画像の上端に写る実画像用の処理（`held_ball.py`）では180°反対。レンズまでの固定距離（CADで126 mm＋R）も入っていない。`r_offset_verified=false` で未確認扱いの部分。このままでは球の位置を腕の目標に使えない。今回は変更していない。
- レンズの前後位置を実測する（[確認表](../../../docs/software/V3_HARDWARE_BRINGUP_CHECKLIST.md)のRオフセット）。CADのレンズ高さは12/16の実測より約8 mm高い。
- 撮影から指令までの時間、画像の時刻誤差を実測する。

## 含まないもの

車体と腕の追従誤差・滑り・振動、吸着の成否、ブレ、実際の照明と反射。画像の作成時、球は静止しているものとした。青側は未実行。正本の上半身ファームはZ・R 35 mm/s上限のため、この速度では動かせない。

## 再実行

```bash
PY=~/isaacsim-env/bin/python; L=tmp/upper-path/host/libupper_arm_path.so; S=simulation/isaac_sim; W=tmp/camera-four-ball
$PY $S/fast_four_ball.py run --library $L --output tmp/fast-run          # 押した球の位置を得る
$PY $S/blender_replay/cad_export.py $W                                   # W/meshes
$PY $S/camera_four_ball.py plan --library $L --balls tmp/fast-run/summary.json
$PY $S/camera_four_ball.py trials --library $L --balls tmp/fast-run/summary.json --work $W --count 40
$PY $S/camera_four_ball.py run --library $L --work $W --trial 32 --output tmp/camera-physx-32
$PY $S/test_camera_four_ball.py $L
```

崩した条件は `--lens-bias-mm`・`--stamp-ms`・`--gain`。動画は `fast_opening.py` の prepare・render の後、`blender_replay/camera_opening.py` の eye・encode。
