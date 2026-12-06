# 浮上ベンチの実機ログ再生

対象は3輪を台上に浮かせたときの輪速と舵角。12月2日の正逆20 rpm、舵±45°の記録を使う。入力はホストに記録された各IDの指令、出力は各輪の輪速・舵角。センサーの実測値は採点にだけ使う。姿勢制御や中央が次の指令を生成する部分はこの実験の外にある。

## 係数を固定して再生

リポジトリのルートで次を実行する。NumPy・SciPyの入ったPython、Git、GCCが必要。固定したGitリビジョンから制御コードとログを展開し、手元の一時ディレクトリに結果を作る。

```bash
export SIM_PYTHON=/home/posaka/isaacsim-env/bin/python
export FLOAT_BENCH_WORK="$PWD/tmp/float-sync-20261202"
bash simulation/isaac_sim/float_calibration/run.sh replay
```

`full.csv` に全5走・3輪・66区間の集計、`full-<ID>-<run>.npz` に1 ms刻みの指令と応答を保存する。`run.sh fit` は同じデータ分割とシードで係数を同定し直す。各輪の係数は [parameters.json](parameters.json) にある。

## 実機制御コードとモデル

実機と共通の `drive_rc_configure` と `unit_controller_update` をホスト向けにビルドする。入力のタイムスタンプは受信時刻を使い、各区間の角度・速度は記録した加速度と有効時間から補間する。ステップ間の積分状態を維持する。候補版はリリースの舵ゲインをビルド時に適用し、摩擦補償を記録に応じて600または450 rawに設定する。

- 駆動の実効慣性はモーターモード速度1 rpm/sあたりのC620指令rawで表す。正逆の動摩擦、静止摩擦、粘性、実効的な電流応答遅れを同定した。各係数は閉ループログからの等価値。
- 操舵は両モーターの和、駆動は差で扱う。操舵中の回転抵抗の左右差と軸間の加速度の影響を輪ごとに推定する。角度・輪速を比較するときは、同定した一定の観測遅れを適用する。
- 最初のdev.14の2走で駆動、3走目の舵区間で操舵を同定。3走目の駆動区間で同一版を確認し、後の2走を丸ごと残して別ファームでも照合する。過去の実機記録を使った検証である。
- `repeatability.csv` は同じ指令のdev.14実機3走をイベント開始時刻で揃えた発進0.5秒間の差。`peak-intervals.csv` は学習側で採った短い残差列を再サンプリングした探索的なピーク分布。特に操舵時は精度保証の幅に使えない。

## Isaac Simでの照合

同じ作業ディレクトリで、上の再生の後に実行する。ローカルのビルド済み `tmp/isaac-sim-control-build` と標準CADアセットを使う。台上を模したワールド固定ジョイントで機体を床上0.5 mに支持する。輪の運動はCADの関節とPhysXで計算し、校正値は関節慣性および駆動・操舵の力として与える。夜間の接地試験とは別プロセスで実行する。

```bash
s=simulation/isaac_sim/float_calibration
bash "$s/physx_variant.sh"
"$SIM_PYTHON" "$s/physx_replay.py" --module
"$SIM_PYTHON" "$s/physx_replay.py" --module --ff450
"$SIM_PYTHON" "$s/physx_metrics.py"
"$SIM_PYTHON" "$s/plot_validation.py" output/sim-review/float-sync-20261202.png
```

`--module` は標準版の00:07走、`--module --ff450` は摩擦補償450の00:27走を再生する。CADの慣性に加算したアーマチュア、実効摩擦の実装、記録時刻とCAN適用時刻の差により、軽量モデルとPhysXの出力には差が出る。浮上の結果から床との摩擦や実機での直進距離は決まらない。

counterfactual-450.csv は舵候補の00:18走で記録した指令を固定し、駆動摩擦補償だけを600から450に変更した予測。実機00:18走と00:27走の差に対して照合できる。
