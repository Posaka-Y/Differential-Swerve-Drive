# 青側4トレンチ補給往復の再生動画（12/23）

**[動画（1分19秒、フルHD、無音）](supply-cycle-1p2.mp4)**

[補給往復](../trench-supply-20261223/README.md)のIsaac Lab選別（tmp/supply-1223/screen、referenceケース、公称木枠、修正後の連続舵角、LiDAR地図補正あり）を等倍で再生。3Dはトレンチ内上限1.20 m/s（レーン6）、右の平面図は緑が1.20 m/s、橙が現行1.00 m/s（レーン0）。加速0.95・減速0.65 m/s²は共通。整定まで72.43秒と73.71秒。各1走の例で、1.20 m/sの独立評価は未完了。実機の走行ではない。

- 車体位置・方位・舵角・輪速は10 ms間隔の記録から復元した。車高と傾きは固定。上半身は計算に含まれないため表示しない。
- 「木枠との隙間」は半径400 mmの円で計算した値で、CAD外形との距離ではない。最小値は保存済みの採点と1 mm以内で一致を確認。
- **球・かごはシムに含まれない。** 経路から0.46 m以内の球と、トレンチ中央のかごFront1〜4（X=3.500 m）を非表示にした。車体の停止目標も同じX=3.500 mなので、かごを置く場合は停止位置か経路の見直しが必要。

## 再生成

CAD書き出しは[Blender再生の手順](../../../simulation/isaac_sim/blender_replay/README.md)と共通。リポジトリ直下で実行する。描画済みの連番は飛ばすので、条件変更時は新しい作業フォルダーを使う。

```sh
W=tmp/trench-video; PY=~/isaacsim-env/bin/python; S=simulation/isaac_sim/blender_replay
$PY $S/cad_export.py $W
$PY $S/trench_video.py prepare $W tmp/supply-1223/screen
blender --background --factory-startup --python-exit-code 1 --python $S/trench_scene.py -- $W
$PY $S/trench_video.py encode $W output/sim-review/trench-video-20261223/supply-cycle-1p2.mp4
```
