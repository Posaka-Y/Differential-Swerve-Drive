# 上半身なし台車の接地再生　2026-12-02

ID2の駆動極性とID1のエンコーダ固定・原点を修正した後の3走を対象とした。r8・r9で指令から輪速・舵角までの応答と移動量を合わせ、r10の送信指令で検証した。前進20 rpmを4秒、後退20 rpmを4秒、その後に舵角を±45°へ動かす。同一日の同一条件での検証。[固定版の実機ログ](https://github.com/Posaka-Y/Differential-Swerve-Drive/tree/ad42fb612ffdc6ed41d9bd3f93619ae48f63c9ed/logs/2026-12-02-ground)

![r10の実測・同定モデル・CAD物理モデル](ground-r10.png)

| r10・各脚の開始から指令終了0.5秒後まで | 実機 F405 | 応答モデル | CAD PhysX |
|---|---:|---:|---:|
| 前進時の前後移動 mm | +308.4 | +313.0 | +294.7 |
| 前進時の横移動 mm | +5.2 | +4.6 | −1.3 |
| 後退時の前後移動 mm | −315.7 | −313.5 | −288.6 |
| 後退時の横移動 mm | −3.5 | −4.6 | +1.1 |

実機XYは20 msに補間しプロファイル開始時のF405方位を基準に回転した。実機と応答モデルは区間の最後のサンプル、CADは境界以降の最初の10 msサンプルを使用した。正が前・左。F405は機上オドメトリで、床上の独立測量値は今回の比較に含まない。元の集計にある前進時の横−13.5 mmには、固定座標に対する機首方位−3.47°が含まれる。

RTX 5070 Tiで各軸の二次応答・遅れを1,320通り探索し、r8・r9の平均二乗誤差で選んだ。予測輪速の積分からXYへの換算は前進・後退共通。r10全区間の輪速RMSEはID順3.14／2.83／3.07 rpm、舵角は0.36／0.41／0.42°。横移動の係数は観測に合わせた等価値で、ずれの物理原因や電流を同定したものではない。

別にIsaac Simで上半身の剛体ツリーと関節を除き、CADの車輪を床に接触させてr10を1 ms刻みで再生した。11月28日版の接地CAD、摩擦補償450の制御ライブラリ、浮上同定済みの軸負荷を使用。CADは前後移動の向きを再現し、移動量を約14／27 mm過小評価した。横移動は前後とも符号が異なる。次の接地モデルの比較項目は、発進・停止の移動量、車体基準の横移動、実測の駆動出力である。

## 再現

GPUとIsaac Sim環境のあるUbuntuで、リポジトリのルートから実行する。物理再生には上記CADと既存の摩擦補償450ビルドが必要。中間データは指定した出力先に保存する。

```bash
q="$PWD/tmp/ground-sync-20261202"
mkdir -p "$q"
git archive ad42fb6 logs/2026-12-02-ground/runs | tar -x -C "$q"
runs="$q/logs/2026-12-02-ground/runs"
src=simulation/isaac_sim
~/isaacsim-env/bin/python "$src/ground_physx_replay.py" "$runs"/20261202-232958-* output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda tmp/float-sync-20261202/physx450.so "$q/result"
~/projects/IsaacLab-6.1/.venv/bin/python "$src/ground_profile_replay.py" "$runs" "$q/result" --cad "$q/result/cad.npz"
```
