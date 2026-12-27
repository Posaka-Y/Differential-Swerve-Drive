# Isaac Sim 足回り制御とROS 2

接地調整済みの上半身付きUSDを水平床に置き、Gitの足回り制御を実行する。LinuxのC/C++コンパイラ、CMake、Isaac Sim 6.1のPhysXを使う。

## 高速開幕と180秒の作戦比較

[再現手順](../match_strategy/README.md)と[赤青の比較結果](../../output/sim-review/match-20261226/README.md)。`fast_four_ball.py` は並進・旋回と上半身を並行に計画し、`camera_four_ball.py run` は記録した補正を再生する。既定の赤・箱床に対して `--blue` はフィールドを180°回転した側、`--plane` は床面接触の対照。実機の制御器・書込み設定は変更しない。

## 転がる球の追尾とピックアップ

[走行回収の残差 PPO](rolling_rl/README.md)・[未使用条件と3輪駆動での比較](../../output/sim-review/ppo-pickup-20261227/README.md)。腕の速度補正と、回収後の車体経路の学習を分けた。シム専用でどちらも既定では無効。

[開幕に押した球を走行中に回収する](rolling/RUNNING.md)・[3輪駆動の結果と動画](../../output/sim-review/run-pickup-20261227/README.md)。4球収納の直後に LiDAR で戻り球を探し、旋回・並進と腕を協調させて手先 RGB で保持を確認し、トレンチまで運ぶ。走行回収はオフライン専用。

[再現手順](rolling/README.md)・[速度別の結果と2視点の再生](../../output/sim-review/rolling-20261227/README.md)。車体を止め、手先カメラの自色球を露光時刻の odom で追う。Z/R は 12/17 の実機同定と共通 C 制御を使用。吸着は仮想拘束で、保持判定には試し上げ後の画像を使う。実機には接続しない。

## ビルドとヘッドレス走行

リポジトリのルートから実行する。中央側は2026-12-07から実機接地で使っているランナー `claude/pose-feedback` の `72640db`（中央RCブリッジの操舵480°/s）を使用する。旧版と比べる場合は `-DDSD_CONTROL_REVISION=<コミット>` を付けて別のビルド先に作る。[実機との操舵ステップ照合](../../output/sim-review/sim-steer-step-20261207.png)

ユニット側は `-DDSD_DRIVE_PROFILE` で実機の駆動ファームと同じ版を選ぶ。実機RC版は `SIMSYNC_STEER_CANDIDATE` と `RC_DRIVE_COULOMB_FF=450` 付きでビルドされているので、Simも書込み版のソースコミットから同じコンパイル定義で組む（2026-12-11追加）。

| `DSD_DRIVE_PROFILE` | 実機タグ | ソース | 内容 |
|---|---|---|---|
| `a9ee42c4`（既定） | 2026-12-10書込み | `26e8303` | 角度P 5.5・移動中4.9、角速度P 92（60 rpm以上×1.4）、ステア加減速FF 1.0、制動P×1.35、駆動クーロンFF 450 |
| `73b11c18` | 12-03〜12-10、ロールバック版 | `acd6d7b` | 上と同じでステア加減速FF 0.5 |
| `source` | なし | `DSD_CONTROL_REVISION` | ソース既定値（角度P 4.0・移動中1.0、角速度P 120、クーロンFF 600）。2026-12-10までのSim既定 |

12月10日までのSim既定は `source` 相当で、実機と操舵ゲインと駆動クーロンFFが違っていた。12月7日の操舵ステップ照合と夜間Simの結果はこの条件で取ったもの。ライブラリの `dsd_sim_drive_profile()` が組み込んだ版名を返す。

```bash
git fetch origin claude/pose-feedback codex/drive-rc-steer-ff-20261210
cmake -S simulation/isaac_sim -B tmp/isaac-sim-control-build -DCMAKE_BUILD_TYPE=Release
cmake --build tmp/isaac-sim-control-build
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/drive.py --twist 0.10 0 0 --seconds 3
```

`--twist VX VY OMEGA` は車体座標の m/s、m/s、rad/s。横移動は `--twist 0 0.10 0`、正方向のその場旋回は `--twist 0 0 0.4`。停止、指定指令、停止の順で実行し、移動量・姿勢・速度・電流指令のピークを表示する。

足回り単体ベンチと夜間直進試験の既定モデルは `output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda`。キーボード操作と上半身ベンチは11月29日の反転LiDARモデルを使う。足回り単体で新モデルを指定する例は次の通り。

```bash
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/drive.py \
  --usd output/isaac-sim-2026-11-29-lidar/differential_swerve_grounded_physx.usda \
  --twist 0 -0.10 0 --seconds 3
```

USD入口と同じディレクトリに参照USD一式が必要。ROS 2のフレーム名と親子関係は `exports/urdf/URDF_description/urdf/URDF.urdf` から読む。新旧モデルの全29関節は一致する。上半身のリミット設定はURDFとUSDメッシュのハッシュを組み合わせて照合する。

### 反転LiDARの取付と視野（2026-11-29）

新モデルの投光中心はCADの `base_link` でおよそ (0, −275, +6.0) mm。正面は−Y。UTM-30LX外形図の取付面から光窓下端まで41 mm、窓高さ28 mm、受光中心52 mm、投受光中心差8.5 mmから求めた。反転後の投光中心は窓の低い側の端から8.5 mm、窓中央より5.5 mm低い。円筒タイヤの平床PhysXで静置したときの床上高は39.8 mm。実機の荷重・光軸誤差を含む値は未測定。[北陽取扱説明書](../../docs/UTM-30LX/Manual_MRS0039A_utm-30lx.pdf)

車体リンク139の表示メッシュを水平な投光面で切り、Hokuyo自身の面を除いて0.25°刻みで最初に当たる部品を調べた。正面を0°、左を正として−98.25°～+95.50°が通る。正面±90°は固定部品で遮られない。上半身の動作による遮蔽と実機ハーネスはこの断面評価の対象外。[車体断面図](../../output/isaac-sim-2026-11-29-lidar/lidar-chassis-section.png)

大会フィールドの赤・青の開始位置で、正面180°を1°刻みで走査。各側181本のうち木枠に当たった本数は次の通り。比較する高さ以外は同条件。ピッチの正は正面上向き。

| 投光面の床上高 | −1° | −0.5° | 水平 | +0.5° | +1° |
|---|---:|---:|---:|---:|---:|
| 旧試験条件 80.5 mm | 150 | 157 | 160 | 114 | 77 |
| 新CADの接地姿勢 39.8 mm | 144 | 150 | 157 | 160 | 148 |

円筒タイヤ・既存制御の平床試験は、各指令を3秒、続けてゼロ指令を2.5秒与えた。各モデル・条件1回。表は終了時の指令方向の変位で、前進はLiDAR正面（CAD −Y）、横移動はCAD +X。

| 指令 | 11月28日モデル | 11月29日モデル |
|---|---:|---:|
| 前進 0.10 m/s | 333.7 mm | 330.3 mm |
| 横移動 0.10 m/s | 411.2 mm | 412.4 mm |
| 旋回 0.35 rad/s | 58.15° | 58.98° |

3モジュールの旋回軸位置・タイヤ半径は一致。新モデルの前進試験では横ずれ58.9 mm、終了時の平面速度2.26 mm/s。横移動試験では直交方向にも89.9 mm移動した。記録は `tmp/lidar-cad-1129/bench.json`、静止視野は同ディレクトリの `field.json` と `shadow.json`。

### 収納から伸展する間のLiDARとのすき間（2026-11-29）

11月29日のURDF表示メッシュから、Hokuyo本体・取付台 `lidar_base_10mm_offset`・6 mmアルミ支柱を抜き出し、上半身4リンクとの三角形間距離をFCLで測定した。R = +305 mmが収納端、−65 mmが伸展端。以下は指令どおりの姿勢での幾何評価。

- θ = −270°、Z = −156 mmでは、収納端に87.1 mm、伸展端に38.1 mmのすき間がある。途中のR ≈ +161.4 mmで、ファンブラケットと10×10 mm角パイプがLiDAR取付台に接触し始める。R = +135 mmではHokuyo本体との接触も確認。最後はファンブラケットと支柱で、R ≈ −16.0 mmで離れる。収納端からの伸びでは約144～321 mmに相当する。
- 同じθでZ = −60 mm、グリッパー変位0 mmの全伸展経路は、2 mm刻みでLiDAR周辺との最小距離32.25 mm。Rだけが動き、隣接サンプルまで最大1 mmなので、区間全体で31.25 mm以上。さらに既存Cプランナーの直通経路を詳細車体メッシュで照合し、5 mmのすき間と既存の15 mm下方追従ずれ条件を通過した。Z下限では車体全体のガードは両端の姿勢も拒否する。
- Z = −156 mm・グリッパー変位0 mmでθ約2°刻み、R 5 mm刻みの10,125姿勢を調べた。対象部品まで5 mm未満は623姿勢（うち接触539）。ホスト上の既存Cコアは623姿勢をすべて拒否した。離散姿勢での照合で、荷物・配線・実機変形は含まない。
- 計算と生データは `tmp/lidar-arm-sweep/`。 `sweep.py` が部品別の距離、`detail.py` が接触端の細分化、`map.py` が角度別サンプル、`paths.py` が経路検証。結果図は[旋回角・伸び・すき間](../../output/isaac-sim-2026-11-29-lidar/arm-clearance.png)。

### Vortex Catcherの取付を3 mm上げたモデル（2026-11-30）

`r_link_3` に対する固定フレーム `vortex_catcher` は樹脂ハウジング上端を原点とし、取付後の位置は `(0.093, 0, 0.00925)` m。ローカル+Xは吸着方向の下向き。ハウジングとEDFを3 mm上げ、既存アルミ支持部とカメラの配置を使う。保持球底との距離はユーザー実測の約109 mm。接地原点高33.8 mmでは球底がZ下限で床面下0.6 mm、上限で床上355.4 mmとなる。350 mmの縁に対する上限の余裕は名目5.4 mm。

Fusion由来のUSDに `export_catcher_mount.py` で補正レイヤーを生成する。URDFの表示メッシュと衝突originは同じオフセットを含む。Cプランナーのモデル再生成は `export_arm_proxy.py`。

### 低位置LiDARに対応する衝突メッシュと進入禁止領域

車体リンク139にLiDAR筐体・取付台・左右支柱の4箱、Rリンクにファン・ブラケット・角パイプの3箱を追加した。各STLはCAD表示メッシュの該当部品を0.1 mm単位で外側へ丸めて包む。部品位置を変更した場合は `export_lidar_collision.py` でSTLを再生成し、URDFをUSDへ再インポートして形状を照合した後、`export_arm_proxy.py` でCコアのモデルを再生成する。

URDFの経路ガードは新しい箱を区間全体で検査する。F405用Cコアは新車体の詳細形状と固定4箱を20 mm角の高さマップに反映し、可動部を既存の42個の細分化箱で照合する。更新前に簡略URDFが通したθ = −270°、Z = −156 mmの全伸展を、更新後はURDF・詳細メッシュ・Cコアすべてが拒否。Z = −60 mmの同じ伸展は3方式すべてで通過した。対象は空荷の機構。実機の追従・停止距離は未測定。

## キーボードで手動操作

上の制御ブリッジをビルドし、Ubuntuのデスクトップで起動する。

```bash
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/keyboard_drive.py
```

Isaac SimのウィンドウでSpaceを押しながら、W/Sで前後、A/Dで左右、Q/E単独でその場旋回する。W＋Q/Eで前進しながら左/右に曲がり、W＋A/Dで機体の向きを保って斜めに移動する。Spaceを離すと停止指令になる。ウィンドウのフォーカスが外れた場合も停止し、戻った後はSpaceを押し直す。UbuntuのX11では日本語入力の変換を介さずにキーの状態を読む。追従カメラと1 m間隔の床目盛りで位置の変化を表示する。

画面の `Wheel RPM limit` で車輪指令の上限を0〜1200 rpmに変更できる。初期値は200 rpmで、起動時に `--wheel-rpm` でも指定できる。カーブでは旋回分を混ぜたあと、最速の車輪指令が設定値以内になるように3輪を同じ比率で縮める。操作用の床は160 m四方。Rで始点へ戻り、再発進はSpaceを押し直す。

並進では実機用の並行操舵を使い、3輪すべてが目標角の±5°以内に入ってから駆動を始める。Wは画面の緑矢印で示すLiDAR正面へ走る。11月28日版のCADではこの向きが−Y（−90°）。手動走行では、駆動タイヤのコライダーを元の中心・半径に揃えた球で近似する。

Q/Eを使わずに並進すると、既存RCランナーと共通の方位保持で、入力した時点の車体の向きを保つ。手動シムではPhysXのヨー角と角速度を観測に使う。Q/Eによる旋回や停止で方位を解放し、次の並進で取り直す。画面に `Holding heading` が表示されている間は補正が有効。

アームもSpaceを押しながら操作する。U/Jで上下、I/Kで伸縮、O/Lでアーム旋回、Gでグリッパーを0 mmと+60 mmの間で切り替える。足回りと同時に操作でき、Rでアームも初期姿勢へ戻る。手動アームはCAD由来の関節範囲と既存の干渉チェックを使い、速度・力を制限したPhysXの位置ドライブで動かす。別のUSDでアームを無効にする場合は `--drive-only`。

車体と昇降板・Rレール・グリッパーの間は、箱に加えてUSDの詳細メッシュを `python-fcl` で照合する。指令までの経路を5 mmの最小間隔でチェックし、Zの自重による追従差は15 mm低い位置も検査する。拒否中は `Clearance` を表示する。

描画と操作の応答を優先する手動走行用の設定では、接地計算は10 ms周期。各接地周期に駆動基板コアを1 ms刻みで10回実行し、共通の角度・速度観測に対する平均電流をトルクに換算する。画面にシム時間と実時間の進行比を表示する。

標準車体の手動走行では、球が触れる高さの車体枠にCADのパイプ・板・ラッチ等を部品別に凸包化した48形状を使う。形状は `export_ball_frame.py` で再生成できる。[単球を押したときの方向比較](../../output/sim-review/ball-contact-direction.html)。

### 大会フィールドで手動走行

```bash
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/keyboard_drive.py --field red
```

`--field blue` で青側に切り替わる。各スタートゾーンの中央から、LiDARをフィールド中央側に向けて始まる。操作は平床モードと同じ。木枠・ボール・かごは既存のフィールドUSDの衝突形状を使う。Rは機体だけをスタートに戻す。移動したボールやかごを初期配置へ戻すには、ウィンドウを閉じて起動し直す。

自己位置推定も同時に表示する場合は、F405のホスト用ライブラリをビルドして `--localization` を追加する。

```bash
cmake --build tmp/isaac-sim-control-build --target dsd_sim_f405
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/keyboard_drive.py --field red --localization
```

模擬J4/J5/J6のカウントと50 HzのジャイロをF405コアに渡し、10 Hzの模擬LiDARをフィールドの木枠地図と照合する。画面には地図座標での推定位置・機体方位、照合の採否、シム真値との位置差を表示する。走査は180°の瞬時スキャンで、マップ上の初期位置は選択したスタート位置から設定する。Rで推定も初期化する。推定結果は表示に使い、運転指令はキーボードから受ける。

### 高速直動の方位保持を比較

```bash
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/heading_hold_trials.py \
  --output "tmp/heading-hold-$(date +%Y%m%d-%H%M%S)"
```

600/1200 rpmの前後進を、試験用の摩擦2条件で比較する。方位保持なし、現行、ヨー角速度フィードバックや出力フィルターを加えた候補を同じ入力で走らせる。走行中の最大ヨー偏差・最大横ずれ、発進中の3輪の速度差、進んだ距離を保存する。候補選出に使った摩擦とは別の3条件で現行と選出候補を再試験する。結果と候補は出力先の `summary.json` に保存する。`--smoke` は600 rpmの1条件だけを比較する。

### F405と駆動基板の直進試行をCodexで監視

上記のCMakeビルド後に起動する。Codex CLIのログイン状態は `codex login status` で確認できる。

```bash
python3 simulation/isaac_sim/monitor_straight_trials.py \
  --output "tmp/straight-f405-$(date +%Y%m%d-%H%M%S)"
```

F405のネイティブ方位積分へ、想定ノイズとバイアスを加えた模擬ジャイロを入力する。50 Hz、50 Hz＋時定数20 msのフィルター、100 Hzを比較。駆動基板は現行、ステアゲイン変更、車輪PI・定常FF・飽和時の積分戻しの変更を組み合わせる。中央の方位保持ゲインは現行値で固定する。F405は手元のソースからビルドし、補正済みジャイロ入力を前提とする。実機のバイアス推定、オドメトリ並進、IMU設定変更に必要な実機検証はこの試行の範囲外。

600/1200 rpm、前後進、摩擦0.35/0.65の8条件を18通りで比較する。走行距離が各条件で基準の90%以上、車輪指令が上限内、最悪横ずれが基準以下の候補から、最悪ヨー偏差が小さいものを選ぶ。別の3条件で基準と選出候補を再測定する。`--smoke` は600/1200 rpm前進で動作を確認する。


監視の認証には `OPENAI_API_KEY` またはユーザー専用ファイル `~/.config/dsd-night-monitor/api-key`（キー1行、権限600）を使う。モデルは `gpt-6.3-astra` で、`DSD_MONITOR_MODEL` で変更できる。監視はOpenAI Responses API（`POST /v1/responses`、`store=false`）に試行の集計値を渡す。2分ごと、10分進捗が止まった時点、終了時に日本語の要約を `monitor.jsonl` に追記する。最新の要約は `monitor-latest.txt` で読める。試行の候補選定はPythonで行う。APIの接続エラーも記録し、シムを継続する。元の判定は `trials/summary.json`、実行ログは `simulation.log`。既存の出力を再集計するには同じ `--output` と `--report-only` を指定する。

## 右壁基準の直動試験

上のPhysXブリッジをビルドしてから実行する。

```bash
git fetch origin codex/straight-fusion-feedback
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/right_wall_straight.py \
  --output "tmp/right-wall-straight/run-$(date +%Y%m%d-%H%M%S)"
```

既定では実機ランナーの共有版 `ad76bab` の試験状態機械、LiDARの右壁フィット、ヨー制御、並行操舵を使う。実機側のソースで比較するときは `--source <checkout>` を指定する。接地した機体に20 rpmの試験計画で指令し、舵合わせ・静止待ち・往復・停止を試す。前方障害物、往路終盤で右壁1欠測、さらに折返し待機で連続2欠測をそれぞれ注入する。全ケースの合否は `summary.json`、根拠は各ディレクトリの `events.json`、姿勢・指令は `timeline.jsonl`、生の模擬レンジは `lidar.jsonl` に保存する。失敗したケースがあれば終了コード1。再実行時は新しい出力先を指定する。

壁形状は平面、目標壁間隔は1.3034 m、模擬LiDARは車体中心。模擬F405はPhysX姿勢をmm・0.01°に量子化し、速度は直近50 msの変位から作る。欠測は該当スキャンから右壁の反射を除いて作る。計画JSONはシムの壁形状用。実機へ移す際は `codex/straight-fusion-feedback` の `docs/testing/AUTO_STRAIGHT_LOOP.md` で現地測量プロファイル・無励磁確認・Options始動の手順を参照する。USB/CAN、励磁OFFの読戻し、実壁で欠測する原因は現地ログで照合する。

### 実機の地図で直動試験を再現

Mini PCで使った `course-map.yaml` と参照先のPGMを一緒に置く。既存の地図生成ツールの形式（原点yaw 0のROS地図、占有0・未観測205・空き254のP5 PGM）に対応する。

```bash
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/right_wall_straight.py \
  --map "$MAP_YAML" --map-export-only --output "$NEW_OUTPUT_DIR"
```

`course.usda` は地図の原点・縮尺を保ったZ-up・メートル単位のUSD。占有セルを高さ0.60 mの衝突形状にし、地図範囲に床を置く。模擬LiDARは同じ占有セルまでレイをたどる。未観測領域に入ったレイは反射なしとして扱う。占有地図は平面のため、壁の高さ・材質・反射強度はこのデータからは分からない。

試験前の静止照合では、地図上の床印に対応する**機体中心**の姿勢と、機体中心に対するLiDARの取付を指定する。角度は度、+X前・+Y左・+yaw左回り。実機の試験計画JSONは、右壁距離・法線プロファイルを含む1試行を指定する。

```bash
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/right_wall_straight.py \
  --map "$MAP_YAML" --plan "$PLAN_JSON" \
  --start "$START_X_M" "$START_Y_M" "$START_YAW_DEG" \
  --laser-pose "$LASER_X_M" "$LASER_Y_M" "$LASER_YAW_DEG" \
  --map-check-only --output "$NEW_OUTPUT_DIR"
```

`map-check.json` には始点から折返しまで約25 cm刻みの右壁距離・法線、計画プロファイルとの差、前方空き距離が出る。`--scan-geometry MIN_DEG STEP_DEG BEAMS` で実ログの走査角・角度刻み・ビーム数を合わせられる。静止照合のあと、`--map-check-only` を外して新しい出力先で実行すると、同じ地図USDを床・衝突形状として使って走る。3 mと4.5 mは、それぞれの試験計画と出力先を指定する。

### LiDARとF405の自己位置推定を比較

既知地図を指定した上の直動試験の出力ディレクトリを再生する。NumPyとSciPyを含むPythonで、リポジトリ直下から実行する。

```bash
"$HOME/isaacsim-env/bin/python" -m simulation.isaac_sim.localization_replay "$RUN_DIR"
```

走査はログのレンジを60 ms遅らせて入力する。F405の代用にはPhysX姿勢に尺度誤差・並進ドリフト・yawドリフトを加えた値を使い、元のPhysX姿勢を比較基準にする。出力はF405代用のみ・LiDAR補正ありの位置RMSE、最大位置誤差、yaw RMSE、スキャン採否の内訳。地図を移した場合は `--map "$MAP_YAML"` で上書きできる。地図とスキャン生成に同じ占有グリッドを使う試験なので、実測精度は別に評価する。

共通coreと境界条件は [自己位置推定の試作](../../docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md#lidarとf405を使う自己位置推定の試作2026-11-29)。遅着・走査中の動き・平行壁・再起動・F405の実codec経由の回帰確認は `python -m unittest tools.localization.test_localization`。

平行壁に沿って前進・後退する3秒間の自己位置推定試験は、リポジトリ直下で `"$HOME/isaacsim-env/bin/python" -m simulation.isaac_sim.localization_corridor_trials`。同じ4乱数種で3自由度の照合のみを採用する基準版と壁法線・yawの部分補正版を比較する。各走行で距離ノイズ12 mm、ランダム欠測20%、連続欠測0.5秒を与え、軸別RMSEと採否件数を表示する。横・yawの改善と壁沿いRMSEの増加1 mm以内を全条件で満たせば終了コード0。

同コマンドの `--gain-sweep` で部分補正ゲイン0.5・0.75・1.0を比較する。独立ノイズ4種に加え、距離に走査単位の相関誤差（25 mm標準偏差×ビーム角のsin）を加える別乱数種2条件を実行する。

## ROS 2 Jazzy

実機mini PC用のローカル起動手順は `6a7fdfa` の `docs/software/HOKUYO_LIDAR_SETUP.md`。Isaac側は同梱Jazzyを使う。このランナーの既定はDDSドメイン96、同じPC内のみ。IsaacのPythonが別の場所なら `ISAAC_SIM_PYTHON` を指定する。ROS 2 CLIも同梱環境から呼べる。CLIの補助パッケージが不足する環境では、Isaac用Pythonに `argcomplete` と `netifaces` を入れる。

```bash
simulation/isaac_sim/run_ros2.sh
```

別の端末から、20 Hzで前進を指令する。送信を止めると、最新指令から250 ms後にゼロ速度指令へ戻る。

```bash
simulation/isaac_sim/run_ros2.sh --cli topic pub -r 20 \
  /dsd_sim/cmd_vel geometry_msgs/msg/Twist '{linear: {x: 0.10}}'
```

| トピック | 型と内容 |
|---|---|
| `/dsd_sim/cmd_vel` | `geometry_msgs/msg/Twist`。車体座標のXYとZ軸まわりの指令 |
| `/dsd_sim/odom` | `nav_msgs/msg/Odometry`。シミュレーターの車体姿勢と速度。高さ・ロール・ピッチを含む |
| `/dsd_sim/clock` | `rosgraph_msgs/msg/Clock`。シミュレーション時刻。ROSノードで使う場合は `/clock` をリマップ |
| `/tf` | `dsd_sim/odom` から `dsd_sim/base_link` への変換と、PhysXの可動リンク28本の実姿勢 |
| `/tf_static` | URDFの固定リンク `dsd_sim/base_link → dsd_sim/139` |

TFのルートは機体中心。以前のCADルート用の補正は不要。URDFに単独リンクがない `laser` と `imu_link` のTFは保留している。

## 使っている制御

- 最新RCの `rc_targets` を200 Hzで実行する。操舵軌道、操舵の追従誤差による共通の駆動抑制、車輪加速制限を含む。車輪指令は600 rpm上限で共通縮小する。
- `yaw_feedback` にPhysXの連続ヨーとヨー速度を渡す。並進時は方位保持、並進のない旋回時は旋回速度補正を使う。実機ではこの観測をF405から取得する。
- 1 kHzで `drive_rc_configure` の接地向け設定、`drive_rc_alignment_scale`、`unit_controller.c` を使う。RCの速度別PIゲイン補間も適用する。C620電流を40:55と60:15の伝達比で軸トルクに換算する。
- USDの幾何・タイヤ半径・軸符号を使う。モーター定数、伝達効率、反映慣性はシミュレーションの仮定。上半身は試験中に保持する。F405・LiDAR融合は右壁基準の直動試験で扱う。

## Optunaと強化学習の比較ベンチ

このベンチはIsaac SimのPhysXを直接使用する。実機由来の制御の手前で、Q学習が速度指令の倍率を50 msごとに選ぶ。倍率は0.55〜1.25の離散値で、停止指令はゼロのまま通す。Optunaは学習率・割引率・探索率を探索する。

```bash
"$HOME/isaacsim-env/bin/python" -m pip install 'optuna>=4.5,<6'
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/rl_optuna.py \
  --quick --trials 1 --episodes 2 --duration 1.2 --stop 0.5 \
  --output tmp/isaac-rl-smoke
```

`--quick` を外すと前進・横移動・旋回を評価する。試行数と学習エピソード数は `--trials` と `--episodes`。1エピソードごとに同じUSDを初期状態から立ち上げるので、多数試行には時間がかかる。

`study.sqlite3` に試行を保存する。再開時はUSD・制御ライブラリ・コード・学習条件の一致を確認し、`--trials` 件を追加する。検証の目的関数は正規化された指令追従誤差と停止後の残留速度。候補を選んだ後に、未使用の指令で倍率1.0と比較する。`report.json` が比較結果、`best-policy.json` が選ばれたQテーブル。学習結果はROS 2ランナーや実機ファームへ自動適用しない。

### 接地摩擦に幅を持たせる

```bash
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/rl_optuna.py \
  --friction 0.25 0.55 0.85 --holdout-friction 0.40 0.70 \
  --output tmp/isaac-rl-friction
```

この係数は感度を見るための仮値。エピソードごとに床と駆動3輪の接触材を設定し、静摩擦係数と動摩擦係数に同じ値を使う。学習時は各指令を全学習係数で実行する。Optunaは検証指令の平均スコアを係数ごとに計算し、そのうち最も悪い値を最小化する。別に指定した `--holdout-friction` と未使用指令は最終比較に使う。係数を省略すると従来の接触設定で走る。

実機同定では [IDENTデータセット](../../docs/communication/DRIVE_IDENT_DATASET_V1.md) の指令・車輪速度・電流・操舵角に、床種、機体構成、独立に測った車体速度を合わせる。浮かせた試験は駆動系の応答を詰めるのに使い、接地では低速前後進、停止、横移動または旋回を記録して車輪速度と車体速度の差を見る。タイヤが滑る点の前後を含む測定で接地モデルを絞り、別の走行ログで再現性を確認してから探索範囲を更新する。

## Codexで次の比較試験を選ぶ

摩擦を振ったOptuna試験の出力ディレクトリを渡す。このPCでChatGPTにログイン済みのCodex CLIを使う。

```bash
OMNI_KIT_ACCEPT_EULA=YES "$HOME/isaacsim-env/bin/python" simulation/isaac_sim/codex_loop.py \
  --study tmp/isaac-rl-friction-smoke --output tmp/isaac-codex-loop
```

既存ポリシーを固定し、元の検証条件から摩擦だけ、または指令方向だけを変えた候補を作る。Codexには条件別スコアと最近のOptuna試行最大20件を渡し、候補名と選んだ理由をJSONで受け取る。ランナーは同じ初期条件から倍率1.0と保存済みポリシーを走らせ、`proposal-1.json` と `results.json` に記録する。`--rounds 2` では最初の試験結果を次の呼び出しへ含めて両方を調べる。出力には新しいディレクトリを指定する。

元レポートの未使用条件は、このループでは次の試験を考えるために使う。運用時の採否には、ループに渡していない評価条件を確保する。

## Isaac Labのローカル環境

Isaac Sim 6.1用のIsaac Lab 3.0 Early Accessを `~/projects/IsaacLab-6.1` に導入済み。既存の `~/isaacsim-env` と別に、Isaac Labの `.venv` へRSL-RLとOptunaを入れている。

標準タスクの起動・学習試験は次のコマンド。上の差動スワーブ用OptunaベンチはIsaac Sim直結で、Isaac Labへのタスク登録はまだ行っていない。

```bash
cd "$HOME/projects/IsaacLab-6.1"
uv run --no-sync isaaclab train --rl_library rsl_rl --task Isaac-Cartpole \
  --num_envs 8 --max_iterations 1 --viz none physics=isaacsim_physx
```

### 差動スワーブの並列ベンチ

リポジトリのルートから、実機由来の制御ライブラリをバッチ用のビルド先へ作る。

```bash
cmake -S simulation/isaac_sim -B tmp/isaac-lab-control-build -DCMAKE_BUILD_TYPE=Release
cmake --build tmp/isaac-lab-control-build --parallel
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y \
  "$HOME/projects/IsaacLab-6.1/.venv/bin/python" simulation/isaac_sim/lab_batch.py \
  --visualizer none --device cuda:0 --num-envs 32 \
  --friction 0.85 0.40 --output tmp/isaac-lab-batch/cuda-32.json
```

同じUSDを一つのPhysXシーンに並べ、環境ごとに制御状態を保持する。床と駆動輪に仮の摩擦係数を設定し、前進・後退・横移動・旋回を同時に評価する。中央制御は200 Hz、ユニット制御と物理は1 kHz。既存のC制御関数を環境ごとに呼び、Pythonとの境界は全環境で1周期に1回を共用する。

`--device cpu` でも実行できる。直結ベンチとの前進条件の比較には `--num-envs 1 --forward-only --friction 0.85` を使う。出力には条件別の追従・停止スコア、停止距離、ピーク電流、失敗フラグ、起動時間と駆動計測区間の総環境ステップ数/秒が入る。現段階の並列ベンチは固定制御の計測用。

### ドメインランダム化

```bash
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y \
  "$HOME/projects/IsaacLab-6.1/.venv/bin/python" simulation/isaac_sim/lab_batch.py \
  --visualizer none --device cpu --num-envs 24 --randomize --seed 42 \
  --friction-range 0.25 0.85 --torque-scale-range 0.90 1.10 \
  --output tmp/isaac-lab-randomized.json
```

環境ごとに床と駆動輪の接触摩擦、およびC620電流から操舵・車輪トルクへの換算倍率を一様分布から引く。摩擦の静動係数は同じ値。両範囲は実測同定前の仮値で、範囲の両端を同じ値にすると一方を固定して比較できる。指令は前後進・左右移動・左右旋回を均等に割り当て、各方向で大きさも振る。

JSONにはシードと範囲に加え、環境番号ごとの実際の係数・換算倍率・指令が入る。候補同士の比較は同じシード、環境数、バックエンドで実施する。別シードなら新しい条件を生成する。

### 駆動基板のステア角・角速度制御の比較

速度指令倍率の夜間探索とは別に、駆動基板の1 kHzの `unit_controller` をIsaac Labのユニット試験で回す。上位の速度指令を通さず、同一の操舵角・角速度・角加速度の軌道を基準と候補に入力する。ファームの五次プロファイルを使い、全体車体モデルの床接触と、操舵・車輪の差動トルクを含める。評価対象モジュールには停止または一定車輪rpm指令を与え、他の2モジュールは停止・初期角保持とする。AMTの12 bit角度量子化と、整数のローターrpmをモデル化する。

Ubuntuのリポジトリルートから実行する。

```bash
cmake -S simulation/isaac_sim -B tmp/isaac-steer-control-build -DCMAKE_BUILD_TYPE=Release
cmake --build tmp/isaac-steer-control-build -j4
export OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y
lab_python="$HOME/projects/IsaacLab-6.1/.venv/bin/python"
runner="simulation/isaac_sim/steer_tune.py"
cases="simulation/isaac_sim/steer_tune_cases_2026-11-29.json"
profile="simulation/isaac_sim/steer_tune_candidate_2026-11-29.json"
"$lab_python" "$runner" --visualizer none --device cpu --trace \
  --cases "$cases" --output tmp/isaac-steer-tune/baseline.json
"$lab_python" "$runner" --visualizer none --device cpu --trace \
  --cases "$cases" --gain-profile "$profile" --output tmp/isaac-steer-tune/candidate.json
```

16候補を6条件で試し、別の10条件で候補を評価。選んだ候補は外側の角度P 4.0→5.5、動作中の角度P 1.0→3.5、内側の角速度PI 120/50→180/50、制動時P倍率 1.0→1.5。比較基準はシムで使用中のRCコミット `6a7fdfaa`。現行の実機配備値は個体記録を参照。

| 独立10条件 | 基準 | 候補 |
|---|---:|---:|
| 操舵中の角度追従RMSの平均 | 1.411° | 0.338° |
| ±0.5°に入りそのまま維持するまでの時間の平均 | 0.578 s | 0.483 s |
| 同整定時間の最悪値 | 0.788 s | 0.608 s |
| 最悪オーバーシュート | 0.172° | 0.099° |
| 最大モーター電流指令 | 4000 raw | 4000 raw |
| 電流上限に達した時間の平均 | 0.448 s | 0.449 s |

走行・保持を通じて、3つの条件で車輪回転中に電流上限に達した。車体レベルの24条件では速度指令倍率1.0で総合スコア0.581→0.574、走行中の車体速度追従RMSは0.574→0.574（丸め後）。機体性能の評価には、実機に合わせた摩擦・慣性・センサー遅れと実機A/Bが必要。候補はシミュレーション用。

#### センサー遅延を含む追従・応答

前回候補を基準に、加速・制動フィードフォワードと速度帯別の角速度Pを評価した。高い角速度Pを全速度帯に適用すると、両センサーの値を3 ms遅らせた一部のシム条件で操舵終了後も振動が残った。候補では角速度Pを0 rpmで92、60 rpm以上で128.8にし、間はファームウェアの既存スケジュールで連続補間する。動作中の角度Pを4.9、制動フィードフォワードを0.50、制動時のP倍率を1.35とした。

上の試験コマンドで、条件を `steer_tune_delay_cases_2026-11-29.json` に置き換え、基準に `steer_tune_candidate_2026-11-29.json`、候補に `steer_tune_response_2026-11-29.json` を指定する。条件ごとの `feedback_delay_ms` は、量子化した角度と回転数に1 kHz刻みの一定遅延を適用する。

選定に使わなかった12条件（0〜3 ms）で、平均追従RMSは0.453→0.360°、整定は9/12→12/12。同じ9条件での平均整定時間は0.410→0.401 s。平均電流飽和時間は0.603→0.352 s、最大電流指令は両方とも4000 raw。最悪オーバーシュートは0.759→0.848°。遅延は仮定値で、実基板の角度・回転数のサンプル時刻や遅れは未計測。

#### 車輪・ステア同時指令の回転数包絡

`drive_envelope.py` は車体を固定し、3ユニットすべてに車輪速度・ステア速度の同時指令を与える。各モーターの減速後軸回転数を `wheel/2.909 + steer/0.7273` と `-wheel/2.909 + steer/0.7273` で計算する。モーターA/B座標の7×7点を取ると、車輪・ステア座標のひし形の4象限、各辺、頂点を含む。1.8秒の余弦ランプで各点に入り、0.8秒の定速後、同じランプで減速して1秒停止指令を保持する。

`--steer-cap 90` は現行RC駆動設定、`--steer-cap full` はシム専用で局所の操舵上限を純操舵頂点の341.1 rpmに広げる。通常計画包絡のモーター422.1 rpmと、保護包絡の469 rpmを別々に評価する。電流上限4000 rawは共通。固定治具では接触の代わりに軸ごとの抵抗トルクを与え、接地走行や軸の連続回転許容範囲は実機で別途確認する。

```bash
"$lab_python" simulation/isaac_sim/drive_envelope.py --visualizer none --device cpu \
  --steer-cap full --grid 7 --motor-budget 469 --delay-ms 3 \
  --steer-load .12 --wheel-load .07 --ramp-seconds 1.8 --cruise-seconds .8 \
  --gain-profile simulation/isaac_sim/steer_tune_envelope_2026-11-29.json \
  --wheel-tuning .75 1.5 .10 8 --output tmp/isaac-envelope-high-rpm/diamond-469.json
```

`--wheel-tuning` は車輪PIのP倍率、I倍率、定常摩擦FF倍率、共有電流飽和を使う積分戻しゲインの順。本設定は固定治具の候補。計測は定速RMS（目標の5%、最小許容ステア3/車輪10 rpm）、最後の200 msの操舵角±0.5°と各軸残留速度2/5 rpm、モーター実測ピーク469.5 rpm以下を、全3ユニットで判定する。

インポートされた車輪剛体にはPhysX既定の角速度上限約5729.6°/sがあり、ブラシレスモーターの定格から求めた車輪目標1364 rpm（8186°/s）より低かった。車輪の回転と親の操舵を合成した速度に対し、固定治具ではソルバー側の上限を約10548°/sに設定する。関節速度の数値上限にも余裕を設け、実測モーター速度の合否を別に判定する。`--use-imported-body-limit` で旧条件を再現できる。[PhysXの剛体角速度設定](https://docs.omniverse.nvidia.com/kit/docs/omni_physics/107.3/dev_guide/schemas/physxschema.html)

| 7×7点の固定治具試験 | 全判定を通過 | ピークモーター回転数 |
|---|---:|---:|
| 旧剛体上限、保護包絡469 rpm、3 ms遅延 | 43/49 | 468.7 rpm |
| 修正後、通常計画包絡422.1 rpm、ステア90 rpm制限、3 ms遅延 | 49/49 | 422.2 rpm |
| 修正後、通常計画包絡422.1 rpm、3 ms遅延 | 49/49 | 422.6 rpm |
| 修正後、保護包絡469 rpm、3 ms遅延 | 49/49 | 468.8 rpm |
| 469 rpm、遅延なし、車輪抵抗0.035 N·m | 49/49 | 468.9 rpm |
| 469 rpm、2 ms、ステア抵抗0.16 N·m・車輪抵抗0.10 N·m | 49/49 | 468.8 rpm |
| 469 rpm、3 ms、加減速ランプを1.2秒に短縮 | 49/49 | 468.6 rpm |

純駆動の無負荷A/Bは同一ゲイン・電流上限で、剛体上限の変更だけで定速約±1145→±1365 rpm、定速の飽和率100→0%。7月7日の空走ログは正転・逆転とも約1363 rpmまで実測済み。試験ログの回転数には `driveMode` の計測側を使い、電流は `i1/i2` の差動モード指令rawを使う。500〜約1363 rpmの7点では、車輪軸に0.04 N·mの等価抵抗を加えた固定治具モデルで定速電流指令の差が約20 raw RMS。これはモデル内の等価抵抗で、実トルクや接地負荷は別途同定する。`--wheel-sweep` に任意の符号付き車輪rpmを指定して再比較できる。

### 夜間探索、昼の実機試験、Real-to-Sim

差動スワーブの制御ライブラリを上の手順で用意し、リポジトリのルートから実行する。

```bash
export OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y
lab_python="$HOME/projects/IsaacLab-6.1/.venv/bin/python"
"$lab_python" simulation/isaac_sim/campaign.py night tmp/campaign-01 \
  --hours 8 --trials 1000 --envs 24 --batch-size 2 --monitor-every 10
```

端末を閉じて回す場合は、上の呼び出しの先頭に `nohup`、末尾に `> tmp/campaign-01.log 2>&1 &` を付ける。

- 夜間は速度指令の倍率をOptunaで探索し、同一個数のランダム条件で複数候補を同時実行する。スコアは平均と悪い側25%の平均を等しく重み付けする。試行はSQLiteに残り、同じ設定と出力先で再開できる。試行数または時間の上限で探索を終え、別シードで基準と最良候補を同一配置で再試験する。最終比較には探索時間とは別にシム実行1組分の時間がかかる。
- Codexには初回、指定波数ごと、最終、およびシム実行エラー時に要約を渡す。直近の試行の改善幅が小さければ頭打ちの疑いを付ける。結果は `status.json` と `monitor-*.json`。既存のCodex CLIログインを使い、Codexから返る判断は監視レポートとして残る。
- 昼は `day-tests.json` にある指令を実機で試し、`day-measured-template.json` をコピーして床・機体構成・試験結果を記入する。候補の実入力は `setpoint × command_scale`。追従の評価目標は元の `setpoint`。独立した車体観測から機体座標系の `[vx, vy, yaw_rate]` を指令開始から50 ms刻みで求める。

実測入力の各 `case_id` には `tracking_rms`、`stop_rms`、`post_release_distance_m` を記入する。追従時は車体速度と元の指令との差、停止時は車体速度そのものを使う。前後・左右・ヨーの差をそれぞれ 0.15 m/s、0.15 m/s、0.45 rad/s で正規化し、指令を与えた軸だけ分母を指令の絶対値にする。毎サンプルで3軸の二乗和を取り、指定区間の平均の平方根をRMSとする。停止距離は指令解放時から停止計測終了時までのXY直線距離。昼の候補を試さなかった場合は、その候補の行を入力から外す。

同期済みの車体ログがあれば、CSVから実測入力を生成できる。列名は `case_id,t_s,x_m,y_m,vx_mps,vy_mps,yaw_rate_rad_s`。`t_s=0` は各試験の実際の指令開始時刻。XYは同じ座標系で連続した車体中心位置、速度は機体座標系。指令開始から停止計測の終了まで記録し、同じ試験を繰り返す場合は `repeat` 列で区別する。50 ms刻みに補間し、既定で75 msを超える欠測区間があれば入力エラーになる。

```bash
"$lab_python" simulation/isaac_sim/summarize_real.py tmp/campaign-01 \
  --motion tmp/campaign-01/motion.csv --floor "試験床の識別子" \
  --hardware-config "機体構成と制御版の識別子" \
  --output tmp/campaign-01/day-measured.json

"$lab_python" simulation/isaac_sim/campaign.py real-to-sim tmp/campaign-01 \
  --measured tmp/campaign-01/day-measured.json

"$lab_python" simulation/isaac_sim/campaign.py night tmp/campaign-02 \
  --calibration tmp/campaign-01/fit-XXXXXXXXXXXX-3/calibration.json
```

Real-to-Simでは基準制御で取った前進・横移動・旋回を使い、摩擦とトルク換算倍率の組み合わせを比較する。独立に取った後退で旧レンジの中央値と比較し、改善を確認した場合に新しい探索範囲を出す。実機の操作と、車体ログを指令時刻に同期してCSVへ出す作業は手動。

## 上半身の動作と干渉のプレビュー

```bash
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/upper_motion.py \
  --config simulation/isaac_sim/upper_motion_example.json --grid 9 \
  --output tmp/isaac-upper-motion/reconciled.usda \
  --physics-output tmp/isaac-upper-motion/reconciled_physx.usda
```

Isaac Simで生成したプレビューUSDを開き、タイムラインを再生する。設定の `start` と `targets` はURDF座標の `[θの度, Zのm, Rのm]`。上半身のθ・Z・Rを直線補間した経路について、関節上下限と指定のクリアランスを確認してから指令を反映する。干渉が疑われる指令では直前の姿勢を保持する。付属設定では仮の禁止エリアを横切る旋回と更新後の上下限を越える指令を拒否する。Zを100 mm上げてからの旋回と、RのURDF座標を−60 mmまで動かす指令は通る。

- `keepouts` は `base_link` 座標の箱。各要素に `name`、`center_m`、`size_m` を指定する。`demo_fixture` は動作確認用の仮の障害物。
- 照合対象は車体と上半身4リンクのURDFコリジョン箱。自然に重なる隣接リンクの組み合わせは対象外とし、追加の禁止箱は上半身4リンクすべてに対して調べる。部品単位の干渉評価には細分化した形状が必要。
- `cad_profile` に11月28日版の照合データを指定すると、CADのプランジャ表面中心に `limit_J501`〜`limit_J506` を追加する。各フレームの+Zはプランジャ外向き。実測で差し替える場合は `switch_frames` に `parent`、`xyz_m`、`rpy_rad` を設定する。
- 出力のJSONに拒否理由、検出ペア、判定時の関節位置を記録する。`--grid` は各軸の指定点数で可否をサンプリングする。動作確認は剛体の位置を時間指定する運動学プレビューで行う。

| 軸 | CAD上でプランジャに最初に触れるURDF座標 | シムのガード範囲 |
|---|---|---|
| θ | J501時計回り −359.6°、J502反時計回り −90.4°（推定） | −358.6〜−91.4° |
| Z | J503下端 −157.242 mm、J504上端 +201.508 mm | −156〜+200 mm |
| R | J505収納 +306.336 mm、J506伸展 −66.690 mm | −65〜+305 mm |

Z上端では昇降板側のCAD部品 `12` が先に触れ、名付きの `z_striker` は +306.508 mm で接触する。シムは先に触れる方を採る。RはURDF座標が減ると伸びる。θは旋回台側の部品 `8` との接触でJ501/J502を対応付けた。連続角でJ501側は約−359.6°、J502側は約−90.4°。モデルのθ運転域は両接点から1°内側とし、実機の電気的作動位置は未測定。CADの最初の接触とスイッチの電気的作動は別の計測値として扱う。出力したPhysXオーバーレイにもθ/Z/Rの範囲と6フレームを反映する。

### モーター出力を使った上半身の動力学試験

```bash
OMNI_KIT_ACCEPT_EULA=YES "$HOME/isaacsim-env/bin/python" simulation/isaac_sim/upper_actuator.py \
  --config simulation/isaac_sim/upper_actuator_demo.json \
  --output tmp/isaac-upper-actuator/dynamics.json
```

| 軸 | CADで照合した駆動 | モーター出力軸の定格 | 軸の定格速度相当と連続力のモデル値 |
|---|---|---|---|
| θ | DM-S3519-1EC、32歯→90歯 | 395 rpm、3.5 N·m | 140.4 rpm、8.86 N·m |
| Z | DM-S3519-1EC、32歯、3 mmピッチの固定ベルトによる直動として扱う | 395 rpm、3.5 N·m | 0.632 m/s、206 N |
| R | M2006 P36＋C610、モジュール1・36歯とラック | 416 rpm、1.0 N·m | 0.784 m/s、50 N |

モーター資料の回転数とトルクは内蔵減速後の値。CAD由来の外部伝達だけを追加し、外部伝達効率を0.90と仮定する。連続力を上限とし、モーター出力軸の回転数が定格から無負荷速度に近づくと、駆動方向のトルク上限を線形に落とす。制御は5 ms、物理は1 ms。固定した車体を土台にURDFの質量・慣性とPhysXの重力を使い、Z/Rの補正範囲、禁止箱、経路のクリアランスも評価する。

`--speed-fraction` は定格速度相当に対する指令上限で、既定0.20。仮の位置・速度ゲイン、粘性抵抗、外部伝達効率は `upper_actuators.json` で変更できる。JSONに関節位置、速度、換算後のモーター出力軸rpm・トルクを保存し、同名USDで計算した軌跡を再生できる。実機との照合には負荷を含む走行ログが必要。

グリッパーはDS3225の180°版。動力学試験の姿勢指定は `[θ_deg, Z_m, R_m, gripper]`。11月28日版のシム用プロファイルでは、`gripper=0` は0 mm、`1` は+60 mm。第4要素を省略すると0。速度上限0.15 m/sの位置ドライブで両端へ切り替え、経路判定には実際のスライダー位置も入れる。

### Rスライダーのカメラ

上半身設定の `"camera": true` で `r_link_3` に `OV4689_rgb` を取り付ける。機種はWaveshare OV4689 4MP USB Camera (A)。CADレンズ面直前の親座標は約 `(34.5, 0, −55) mm`、光軸は親の+Xで、機体では下向き。公称92°を対角画角として扱う。プレビューはピンホールモデルで、実機の画角と画像の上下は校正時に確認する。 [Waveshare仕様](https://www.waveshare.com/product/ai/cameras/ai-usb-cameras/ov4689-4mp-usb-camera-a.htm)

Isaac Simのビューポートで `OV4689_rgb` を選べる。MP4の書き出しは同じUSDをBlenderの別プロセスで読み、カメラからレンダリングする。

```bash
uv pip install --python "$HOME/isaacsim-env/bin/python" imageio-ffmpeg
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/upper_camera.py \
  tmp/isaac-upper-actuator/dynamics.usda --test-floor \
  --output tmp/isaac-upper-actuator/ov4689.mp4
```

`--test-floor` でレンダリング時に照明と目印付きの床を追加する。既定の録画解像度は672×380、フレームレートは12 fps。`--divisor 1 --fps 30` でメーカー公称モードの2688×1520・30 fpsに合わせられる。

## フィールドと画像認識

[ボールとかごのカメラ試験](perception/README.md) に、フィールドの設定とRGB映像の円検出手順をまとめた。

### 赤側の開幕4球を同じPhysXステージで確認

全15球を置いた赤側の初期配置から、01〜03と05〜07を押し退け、04の南側を回り込む。続けて04→09→10→11をかごに投入する。押し出しの球配置・かご姿勢を引き継ぎ、後半は実際の球位置に対してCAD包絡で足回りとアームの計画軌道を照合する。吸着保持中は球中心をアーム先端から与え、解放後はPhysXで自由落下・反発・静止を求める。かごへ入れた球が次の投入で出ないことも確認する。

```bash
cmake -S simulation/isaac_sim -B tmp/upper-path/host
cmake --build tmp/upper-path/host --target upper_arm_path
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/opening_four_ball.py \
  --library tmp/upper-path/host/libupper_arm_path.so --output tmp/opening-four-ball-run
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/opening_four_ball_video.py \
  tmp/opening-four-ball-run/trace.jsonl output/sim-review/opening-four-ball-physx.mp4
```

試験ディレクトリには新規パスを指定する。`summary.json` に収納の判定とCAD照合数、`trace.jsonl` に球・かご・計画姿勢の20 msごとの記録を保存する。上面図の映像はログ再生。走行・アームの追従誤差、車輪の接地、吸着力の余裕は別の試験で測る。

### 上半身F405と共有する先端経路生成

車体の `base_link` 座標でグリッパーリンク原点の XYZ [m] を指定する。現在の開度を保持し、直接経路、次いで Z 上限を経由する経路を調べる。退避経路は関節空間で上昇・旋回と伸縮・下降の3区間になる。区間は全軸が同じ割合で補間される前提。C API の `arm_segment_duration` と `arm_segment_sample` で、軸速度・加速度上限から各区間の時間と時刻ごとの指令を求める。各経由点で指令速度はゼロになる。

リポジトリ直下から実行する例。

```bash
cmake -S simulation/isaac_sim -B tmp/upper-path/host
cmake --build tmp/upper-path/host --target upper_arm_path
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/plan_arm_tip.py \
  --library tmp/upper-path/host/libupper_arm_path.so \
  --start -252 -.04 .278 .06 --xyz .37833753 .01832635 .26609181
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/test_arm_path.py \
  --library tmp/upper-path/host/libupper_arm_path.so
```

`export_arm_proxy.py` が現行のURDF/USDから `firmware/upper_body/arm_model.inc` を再生成する。車体の各20 mm角セルに三角形の上端を切り上げて記録し、可動部は三角形群を包む42箱で覆う。非隣接可動リンク間にはURDFの衝突箱を使う。外部障害物付きのAPIでは旋回柱の包絡箱と吸着部の追加3箱も判定する。隣接リンクの摺動面・把持物は別途扱う。グリッパー開度・関節位置は原点既知の実測値を入力する。5 mmの離隔と15 mmのZ追従余裕はシム用の値。実機寸法、制動・追従誤差、実際の工具中心のオフセットは機体で照合する。

ファームの明示ビルド対象 `upper_path_bench.elf` は出力ピンを操作せず、初期HSI 16 MHzで5例を計算する。3例の直接・退避・拒否に加え、外部8箱で通過する退避経路と、両端が安全で最後の下降中に拒否する例を含む。SWDで `diagnostic.magic == 0x50415448`、`waypoints == {2,4,0,4,0}` を確認し、各 `cycles / 16000` をmsに換算する。1 msのSysTickを同時に動かし、`ticks >= 2` の場合は `max_tick_interval_cycles` が割込み開始間隔の最大値。実モーター制御・CAN負荷との同時試験および最悪実行時間の測定は別途必要。

### 上半身3軸の原点出し・モーターCAN閉ループ試験

`upper_homing_test` は上半身F405と同じC実装で、仮想エンコーダーからの8バイト受信、速度PI、DAMIAOのMITトルク指令とC610の電流指令、慣性とZ重力を持つ簡易プラントを1 ms刻みで一周させる。初期位置がスイッチ押下中／解放中の2条件を試す。

```bash
cmake -S simulation/isaac_sim -B tmp/upper-path/host
cmake --build tmp/upper-path/host --target upper_homing_test
tmp/upper-path/host/upper_homing_test
```

- 試験順は Z上端 J504 → R収納 J505 → θ時計回り J501。未原点では接触までの距離が分からないため最初から低速。初回の生接触で押し込み側の指令を切り、10 ms安定後に退避する。再接近は初回接触位置への残距離から減速し、再接触時のエンコーダーを基準にする。最後に離脱・静止し、3軸完了後に現在座標を公開。押していない軸も速度帰還で保持する。試験の接点位置、極性、速度、加速度、保持トルク・電流上限は模擬値。
- `home_drive_init` へ3台の実設定を渡し、新規操作で `arm_home_begin` を呼ぶ。入力は機械的押下に正規化したJ501〜J506と、実受信時刻を付けたClassic CAN標準データフレーム。C610は既定1 kHzで使用し、最大ローター速度でも回転数が一意にならない受信間隔は拒否する。DAMIAOは実設定のPMAX/VMAX/TMAX、MITモード、出力側の角度マッピング範囲を照合する。ドライブ再起動・連続性喪失後はエンコーダーと原点を再初期化する。
- `home_drive_tick` が返すフレームの宛先はθ/Zの個別MIT IDとRのグループID。C610の同グループ内の他スロットはゼロ。このグループの送信元は一つにする。戻り値falseでは旧フレームを廃棄し、上位が停止／Z荷重保持を担当する。原点完了後の新しいXYZ要求には `home_drive_plan_tip` を使い、更新済みの3軸位置から経路を求める。カメラ試験のプレビューでは車体を180°向き替えて以前の画角を維持する。
- 原点完了後は `arm_home_position` で関節位置、`arm_home_limit_velocity` でソフト端手前の減速と押下後の退避速度を得る。
- F405向けビルド対象は `upper_homing_f405`（静的ライブラリ）。J401の実I/O、Z保持・停止処理、原点未知時の通過領域を保証する運転許可は呼び出し側の統合項目。起動時の実姿勢が不明な間、通常の絶対座標プランナーに仮原点を入力しない。
- DAMIAOの駆動装置取扱説明書V1.1（§CAN通信）、DJIのC610 User Guide（pp. 8–9）、LinuxCNCのsearch/latch手順を参照しCで独自実装した。 [DAMIAO](https://github.com/dmBots/DM-S3519-1EC/tree/372bd0b5c4db577c7766c8c0ba1b7d371a9cac85/manual)・[DJI](https://rm-static.djicdn.com/tem/17348/RoboMaster%20C610%20Brushless%20DC%20Motor%20Speed%20Controller%20User%20Guide.pdf)・[LinuxCNC](https://linuxcnc.org/docs/stable/html/config/ini-homing.html)

#### CADの接点で止めるPhysX試験

`homing_physx.py` は固定台上の実機形状USDを1 ms刻みで動かす。実関節の変位・速度をDM/C610の受信値へ量子化し、F405と共有する原点出し・速度PIの送信バイトをモーター出力のトルクへ戻す。Rの出力軸トルク定数は0.18 Nm/A。[DJI M2006 P36マニュアル](https://rm-static.djicdn.com/tem/17348/RM%20M2006%20P36%E7%9B%B4%E6%B5%81%E6%97%A0%E5%88%B7%E5%87%8F%E9%80%9F%E7%94%B5%E6%9C%BA%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.pdf)

```bash
cmake -S simulation/isaac_sim -B tmp/upper-path/host
cmake --build tmp/upper-path/host --target upper_homing_physx
OPENBLAS_NUM_THREADS=1 "$HOME/isaacsim-env/bin/python" simulation/isaac_sim/homing_physx.py \
  --library tmp/upper-path/host/libupper_homing_physx.so --output tmp/upper-homing/verified.json
```

接点は `upper_limits_2026-11-28.json` の形状照合位置で仮想作動する。θはモデル上の連続角 J501 −359.6°／J502 −90.4°。試験専用に機械端を接触から0.25°／1 mm先、接点ヒステリシスを0.08°／0.2 mmと仮定した。通常運転は両接点から1°内側の−358.6〜−91.4°。原点出しの退避後も同じ連続角を使う。Z保持バイアスは開始姿勢でのPhysX重力補償力から算出する。相互貫通の判定はシムが知っている関節の絶対位置と詳細車体メッシュ・非隣接URDF衝突箱を使う。これは各開始条件の検査であり、未原点の実機が同じ絶対位置を観測できるという仮定には使わない。

空転試験の電流指令と速度を実測に合わせるGUIは [SimSync](../workbench/README.md)。正転で次の車輪抵抗候補を計画し、逆転の実測で比較できる。

### 接地した3測定輪からF405の運動成分を検証する

`f405_ground_motion.py` は低位置版の接地USDと既存の並進・旋回コントローラーで、前進、後退、左移動（各0.20 m/s）、その場旋回（0.35 rad/s）を各3秒指令し、続く0.6秒のゼロ指令区間も記録する。エンコーダ入力は駆動輪とは独立した受動測定輪の実関節角を8192 count/revに量子化したもの。J4/J5/J6の順はUSD関節2/3/1、関節角から生カウントへの符号は −/−/+。車体のyaw角速度を50 Hzで標本化し、模擬のバイアス補正済みジャイロとしてF405の融合Cコアに与える。位置真値は車体原点から別途取得する。開始時の走行前方をコースに対して左2°と定義し、同じ基準で分解する。

```bash
cmake -S simulation/isaac_sim -B tmp/f405-ground-motion/build
cmake --build tmp/f405-ground-motion/build --target dsd_sim_f405
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/f405_ground_motion.py \
  --f405-library tmp/f405-ground-motion/build/libdsd_sim_f405.so \
  --output tmp/f405-ground-motion/result.json
```

物理・エンコーダは既定1 ms。オドメトリ3輪に継承された速度1 rad/sは半径29 mmで周速0.029 m/sに相当し、この試験の速度域では飽和する。試験でのみ、F405のカウント妥当性検査で用いる7500 rpmをシム上の上限にする。比較は `--exported-limit`。簡易物理の `--physics-dt .010` はジャイロの標本化や接地挙動への感度確認用。駆動ブリッジは既存のビルドを使用する。実機では実測輪カウント、IMUの振動・バイアス、設置したコース方位での確認が必要。

2026-11-29の物理1 ms、各3秒の比較。前進時は真値708.2／F405推定721.0 mm、後退は−710.9／−721.3 mm、左移動は594.3／595.1 mm。前進時のコース左ずれは真値25.32／推定25.31 mmで、機体横移動の寄与は0.48／0.29 mm。コース終点が合っても前進距離や回頭の内訳は別に照合する。

その場旋回では67.39／67.43°と角度が合う一方、機体横移動は−0.40／−224.0 mm。3秒指令中のJ4/J5/J6の期待転動距離は+234.8／+93.1／−95.0 mmに対し、受動関節での測定は+11.4／+1.0／−124.2 mm。期待値は車体真値とFWの名目配置から算出。J4が拾わない回転分がジャイロの横輪オフセット補正で偽の右移動になる。接触形状・摩擦・荷重別の原因は未分離。ログは tmp/f405-ground-motion/free-1ms.json、旋回再試験と3輪内訳は spin-verified.json。

#### 低位置版のオムニ測定輪の接触（2026-11-29）

低位置版USDを `drive.open_bench` で開くと、J4/J5/J6それぞれの測定輪に同じ中心・半径の球形接触を配置する。鉛直荷重はPhysXが解く。床との等方摩擦を無効にし、各物理ステップで接触点速度を「車軸×床法線」の方向に投影する。その滑りを減らす力を床接触点に加え、上限を前ステップの床反力×摩擦係数にする。横ローラー方向の摩擦力はゼロとする。車輪はこの力のモーメントで受動回転し、F405への入力は従来どおり関節角を量子化したカウント。ローラーの個別形状、軸受抵抗、段差・斜面での接触はこの平床モデルの評価範囲外。摩擦係数は試験の設定を使い、無指定時の0.45はシムの仮値。

上記のF405試験コマンドで修正版が動く。比較には `--legacy-contact` を付ける。古い接地USDの再現試験は従来の凸包を既定とし、明示する場合は `open_bench(..., odom_rollers=True/False)` で選択できる。

### F405直進比較の夜間並列実行

このUbuntu機ではユーザーsystemdの `dsd-f405-nightly.timer` が毎日0時（日本時間）に起動し、当日6時で試験を締める。`dsd-f405-nightly-review.timer` は0:05〜6:05の10分ごと（1晩37回）、新しい測定を GPT-6.2 Sol がレビューする。同じ確定結果の再要約は省く。監視用の OPENAI_API_KEY はGit外の `~/.config/dsd-f405-review.env`（0600）から読み込む。再起動後も同じ保存先を使う。

横ずれの観測・フィードバック試験では、完了後にAPIが許容値を満たした条件とゲイン（0.25/0.50/0.70）を選び、予測を記録して補正OFF/ONを比較する。最大3組を順番に走らせ、次の選定に前の結果を渡す。波形は当夜の `api-probes/round-*/`。確定済みの比較は再起動時に再利用する。

通常のCPU並列試験では `MAX_WORKERS` を指定すると動的調整が有効になる。このPCは初期2・最大4、Kit各2スレッド。APIが10分ごとに直近の走数/時とCPU・GPU・空きRAM/VRAM・ディスクを見て並列数を提案し、指定した速度・方向で同じ組の標準/候補の差を摩擦・初期舵角ごとに照合する。監督プロセスは5秒ごとにホスト余力と照合して反映し、減員時は4走の保存後にワーカーを終了する。各ワーカーのDBとseed系列は再参加時に継続する。

試験終了後または06:05の最終チェック時に `output/sim-review/nightly/YYYY-MM-DD/` へ短い図表付きHTMLと詳細Markdownを自動出力する。本文はAPI、数表と差分は保存済みの実測値から生成する。API停止時も実測表を保存する。比較が途中の場合は試験状態を表示する。

実行数とKitのスレッド上限は `~/.config/dsd-f405-nightly.conf` の `WORKERS`・`KIT_THREADS` で指定する。ユニットの定義は `simulation/isaac_sim/systemd/` にある。次回時刻は `systemctl --user list-timers 'dsd-f405-nightly*'` で確認できる。起動時は `dsd-f405-synchronized.path` が systemd-timesyncd の初回同期完了を検知してから両タイマーを起動する。導入時は4種類（service・timer・path・target）の定義をユーザーsystemdへ配置し、両timerをenableしてからpathをenable --nowする。予約を休止するには `systemctl --user disable --now dsd-f405-nightly.timer dsd-f405-nightly-review.timer` を使う。

出力先は `tmp/straight-f405-YYYYMMDD-night/`。各workerが異なるseed系列で96条件を巡回し、各条件で同じseedの4設定を比較する。個々の波形と測定値は `worker-*/runs.sqlite3` に保存。共通の `summary.json` は設定・方向・RPM別に走数を重みとして平均し、最大値と最小値も全workerで集計する。各workerは4走を単位に確定し、途中の組は再起動時にやり直す。夜ごとの処理速度とDB容量は `runs_per_hour` と `database_mib`、レビューは `monitor.jsonl` に記録する。実行数を見積もるときは直近の同一モデル・同一並列数の実測走数/時に実行時間を掛ける。

### GPU並列数と既存Isaac Sim波形の比較

`lab_gpu_sweep.py` は、参照DBの摩擦係数0.65の記録から、方向×300/600/900/1200 rpmごとに最初の比較組を選ぶ。8組×4設定の同じ32走を1/4/8/16/32環境で実行し、2巡目は順序を反転する。F405・駆動制御は個別の状態を持ち、CUDA側の観測テンソルとトルク指令を全車分まとめて転送する。すべての並列数で各走のワールド座標を固定し、最後に全車を原点で1台ずつ再実行する。

このPCでの実行例（出力先は新しいディレクトリを指定）。

```bash
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y \
  "$HOME/projects/IsaacLab-6.1/.venv/bin/python" simulation/isaac_sim/lab_gpu_sweep.py \
  tmp/lab-f405/reference-current/runs.sqlite3 tmp/lab-gpu-repeat \
  --device cuda:0 --visualizer none
```

各 `rep*-env*.json.gz` は32走の所要秒数、入力・配置、360時刻の波形、Sim参照との差を含む。`peaks` の2値は走行指令中3秒間の絶対ピーク（参照、Labの順）、`diffs` は停止指令を含む3.6秒間の誤差。`origin.json.gz` が原点対照、`gpu32-poses.npz` が計測とは別に取得した32環境のリンク姿勢。中断時は同じ引数に `--resume` を追加する。

### 12月2日〜4日未明の3夜計画（2026年、JST）

同期後の既存タイマーで各日00:00に実行する。保存先は各日の `tmp/straight-f405-YYYYMMDD-night/`。12月5日から通常の日次試験に戻る。

- 2日：前進300 rpm・50 Hz・摩擦0.65。Sim標準の発進直前の車体姿勢・速度・全関節角・関節速度をSimとLabの標準／候補に適用し、読戻しと先頭からの差を `matched-departure/` に保存する。接触ソルバー内部の履歴は各エンジン固有。続けて従来の2ワーカー比較を06:00まで行う。
- 3日：Isaac Simで標準ステア、50 Hz模擬ジャイロ、1 ms物理。3輪の実関節角からF405推定位置を生成。前後0.20／0.70 m/s、基準線に対する初期方位±2°の8条件で、3秒指令＋2秒停止を記録する。走行中は横位置補正OFF。横ずれの真値・推定の時系列を保存する。
- 4日：前夜の完了集計を読み、3秒時点の真の横ずれが10 mm以上で推定の符号が一致し、停止区間を含む最大推定誤差25 mm以下の条件を再現。各条件で横位置補正OFF／ON（比例ゲイン0.7/s、横速度上限0.15 m/s）を比較する。ゲートは今回のシム比較用。最大横ずれ・停止後の終点ずれ・走行距離・基準線横断数・横方向移動の累計を保存する。両日とも全対象を処理したら終了する。

2026-12-04の0時枠は、接地100 rpmの保存ログc186470の発進照合を先行する。1・2走目を別々の応答条件として同定し、3走目で比較する。結果は当夜の `ground-launch/`、要点は日報に含む。横ずれ補正はIsaac LabのCUDA上で8条件を並列化し、同じ条件・レーン配置でOFFとONを順に実行する。日付指定のfeedback経路とAI追加試験は `DSD_LAB_PYTHON` を使う。元のSim観測ログは条件の選別に使う。補正の比較値は両方ともLabで取得する。

12月4日枠にはLabの追加掃引を設定。速度の大きさ0.20/0.30/0.45/0.55/0.70 m/s、正逆、初期角±2/±4°、シムの摩擦係数0.35/0.40/0.45/0.55/0.65を組み合わせる。200条件に対しOFFとゲイン0.25/0.50/0.70の最大800走。各OFF結果が従来の横変位・符号・推定誤差条件を満たしたときだけONを走らせる。各波形とゲインごとの確定指標を当夜の `sweep/` に保存。元の16走およびAPI追加比較は別枠。

12月4日の予約経路は、固定条件の800枠を摩擦ごとの40レーンで実行後、時間枠に合わせて新しい乱数seedを継続投入する。各seedで床・駆動輪の接触摩擦と受動輪の転動方向の摩擦係数を独立に0.35〜0.65から抽出する。速度の大きさ0.20〜0.70 m/sと角度の大きさ2〜4°を抽出し、正逆・角度符号を均等に配置する。同じseed・レーンのOFFと3ゲインを照合する。範囲はシムの感度試験用で、実機の発生確率は未同定。抽出条件は当夜の `randomized/seed-*/domain.json` に保存する。

並列構成・開始時の空き資源・終了予定は `randomized/capacity.json`、進捗は当夜の `summary.json` に記録。2プロセス時は偶数・奇数seedを別々に実行する。各ゲインの計測・波形保存を完了してから件数を加算し、再起動時は確定済みの結果を読み戻す。05:40に間に合うバッチまで投入し、残り時間をAI追加比較・日報に割り当てる。未実行・観測判定で除外・実行済みを区別する。

このPCの夜間ランダム比較は標準2プロセス×128レーン。開始時に空き資源を読んでプロセス数・幅を選ぶ。異なる2 seed・256走の夜間経路の短時間実測は89.1秒、10,348走/時、GPU全体の使用メモリ最大6,345 MiB。これは補正OFF時の測定。[条件別の処理量](../../output/sim-review/lab-lateral-capacity-20261203.md)。
