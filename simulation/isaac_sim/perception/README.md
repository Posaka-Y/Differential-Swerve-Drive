# OV4689のカメラ認識試験

## 関東春ロボコン2027の円検出

[競技フィールドUSD](../fields/README.md) とカメラ付き動作USDを合成する。赤青ボールには従来の軌跡を使い、かごは同じカメラ取付位置で、Z=195 mm、R=295 mmの姿勢から旋回する。フィールド全体の相対位置を変え、図面上の物体間の位置関係を保つ。合成時に全収録姿勢で機体のCAD境界箱と全かごの外径円柱を照合し、5 mm未満なら出力を拒否する。かごと両色のボールは同じRGB検出器に通す。

```bash
sim_python="$HOME/isaacsim-env/bin/python"
trajectory="tmp/isaac-upper-camera/dynamics.usda"
work="tmp/isaac-competition-perception-clearance"
OMNI_KIT_ACCEPT_EULA=YES "$sim_python" simulation/isaac_sim/upper_actuator.py \
  --config simulation/isaac_sim/perception/layouts/competition_basket_motion.json \
  --output "$work/upper-basket-motion.json"
for view in basket red blue; do
  view_trajectory="$trajectory"
  if [ "$view" = basket ]; then view_trajectory="$work/upper-basket-motion.usda"; fi
  "$sim_python" -m simulation.isaac_sim.perception.competition_view \
    "$view_trajectory" --view "$view" --output "$work/$view.usda"
  "$sim_python" simulation/isaac_sim/upper_camera.py \
    "$work/$view.usda" --output "$work/$view.mp4" --fps 8
  "$sim_python" -m simulation.isaac_sim.perception.circle_detector \
    "$work/$view.mp4" --output "$work/$view-detection"
done
```

ボールは赤青それぞれのHSVマスクを作り、輪郭の円形度と充填率で選ぶ。かごは輪郭のうち銀色の長い弧に円を当てはめる。カメラの真下に向いた光軸を前提にしており、かごの中心は画面外の座標も返す。JSONには対象の種類、中心と半径、かごは観測した弧の広がりと当てはめ残差を保存する。検出にはRGBのみを使い、USD上の投影は評価に使う。

672 × 380 pxの試験で赤ボール38件／23フレーム（全46）、青ボール38件／23フレーム（全46）、第2フロントの開口縁8件／8フレーム（全20）。対応するUSD投影との最大中心差は赤4.25 px、青4.66 px、かご20.09 px。機体とかごの保守的な最小隙間はかご視点18.8 mm、赤青視点は各317.8 mm。遮蔽による見え方も含むため、全フレーム数から認識率は求めていない。実機の照明やカメラ歪みを含む性能は未評価。

## 旧レイアウトの橙色ボール試験

Rスライダー上のOV4689カメラから、床に置いた橙色のφ65 mmボールを検出する。かごは内寸150×150 mm、高さ75 mmの仮形状。位置と寸法は [レイアウト](layouts/ball_basket.json) で変更できる。フィールドの座標はメートル、Z軸は上向き。

### 実行

リポジトリのルートから実行する。まず [上半身シム](../README.md#モーター出力を使った上半身の動力学試験) でカメラ付きの動作USDを生成する。

```bash
sim_python="$HOME/isaacsim-env/bin/python"
"$sim_python" -m simulation.isaac_sim.perception.field \
  tmp/isaac-upper-actuator/dynamics.usda --output tmp/isaac-perception/field.usda
"$sim_python" simulation/isaac_sim/upper_camera.py \
  tmp/isaac-perception/field.usda --output tmp/isaac-perception/field-rgb.mp4 --fps 8
"$sim_python" -m simulation.isaac_sim.perception.ball_detector \
  tmp/isaac-perception/field-rgb.mp4 --output tmp/isaac-perception/detection
```

フィールドUSDは動作USDを参照する。RGB映像の書き出しにはBlenderと `imageio-ffmpeg` を使う。検出はOpenCVで色領域を絞り、輪郭の円形度と外接円への充填率を確認する。出力は中心座標・半径を含む `detections.json`、注釈付きPNGとMP4。単独のPNGやJPEGにも同じ検出処理を使える。

`--hsv-low` と `--hsv-high` はOpenCVのHSV範囲を指定する。橙色は試験用の設定。かごはフィールドの配置物で、円検出の対象はボール。将来ROS 2からRGBを受ける場合は `detect_balls(rgb)` を呼び、同じ処理を再利用できる。

## 低位置LiDARで床球を検出する

`simulation/isaac_sim/field_ball_survey.py --output /tmp/field-balls.json` をIsaac SimのPythonで実行する。赤青の球置場で各4地点×3方向、正面180°を走査する。床上39.8 mmで直径65 mmの球を水平に切った断面の直径は約63.3 mm。検出器は隣接ビームをまとめ、3本以上の反射の幅と、既知半径の円の手前側に当てはめた残差から球中心候補を返す。色や物体IDは入力に使わない。

PhysXの最前面ヒットに12 mm標準偏差の測距ノイズを加えた静止試験。真値は球に1本以上ビームが当たった延べ観測で、中心50 mm以内で1対1対応を取った。0.25°刻みでは211/315件検出、誤検出10件。検出分の中心誤差中央値3.0 mm、95パーセンタイル9.5 mm。距離別では1 m未満101/122、1〜2 m未満95/148、2 m以上15/45。光軸から左右60°以上では69/113。1°に間引いた同じスキャンでは160/294件、誤検出2件。旧高さ80.5 mmでは球への反射0件。完全に遮蔽された球は分母に含めない。

同じ24走査で木枠照合も評価した。初期ずれは (+30 mm, −20 mm, +1°)。0.25°では球候補ビームを除くと完全補正採用13→21件、位置RMSE 30.2→33.8 mm、方位RMSE 0.81→0.62°。1°では14→18件、28.4→25.8 mm、0.80→0.65°。一律除外は評価用で、走行ランナーの既定は元のスキャンを使う。動体、反射強度、実機の測距欠落は今回の試験外。

### 球による木枠の遮蔽（2026-11-29）

`simulation/isaac_sim/timber_occlusion_survey.py --output /tmp/timber-shadows.json` で再現する。前節と同じ24視点、床上39.8 mm、正面180°、0.25°刻み。静止した同一PhysXシーンで球へのヒットだけを無視し、そのビームの次の衝突を球なし対照とした。その他の物体、初期ずれ、各反復のビームごとのノイズは共通。地図上の木枠を結合した輪郭の凸角・凹角から50 mm以内を角付近とした。

球なしで木枠に届く延べ16,220本のうち球が3,695本を遮った（22.8%）。角付近830本中140本（16.9%）、それ以外15,390本中3,555本（23.1%）。以下は各視点8種類の測距ノイズで独立に1走査補正した192試行。補正保留も位置RMSEに含む。

| 推定器に渡す走査 | 完全補正採用 | 位置RMSE | 方位RMSE |
|---|---:|---:|---:|
| 球なし | 180 | 21.0 mm | 0.56° |
| 球あり | 107 | 29.3 mm | 0.82° |
| 球あり・全ての球反射を真値で欠測に置換 | 156 | 23.7 mm | 0.63° |
| 球なしから、球で隠れる角付近の木枠だけ欠測 | 179 | 21.0 mm | 0.56° |
| 球なしから、球で隠れる角付近以外の木枠だけ欠測 | 164 | 23.4 mm | 0.62° |

欠測の置換は原因切り分けのための真値操作。角と面で失った点数は異なる。結果はこの配置での総影響を示し、1点あたりの価値や他経路での優劣は未評価。

### 球列でF405を使って横移動・後退をつなぐ

`f405_ball_row_trials.py --library <libdsd_sim_f405.so> --output /tmp/ball-row.json` は、Isaac Sim用CMakeの `dsd_sim_f405` を再ビルドしてから実行する。指定軌跡で0.60 m横移動、0.45 m後退、2 s停止。赤青鏡像・既知初期姿勢で、実装通りのF405融合Cコアに模擬J4/J5/J6カウントを1 kHz、残留バイアス+0.05°/sのジャイロを50 Hzで入力する。正面275 mmのシムTFで0.25°刻みのPhysX測距を10 Hzで取得。全輪の尺度を一律+1%、+3%とした感度試験で、接地すべり、動力学、実機の時刻ずれは再現しない。

位置RMSE（赤／青）は尺度+1%でF405のみ5.0／7.2 mm、通常の木枠融合12.6／14.0 mm。+3%では16.6／18.8 mmから12.9／14.3 mmへ改善。2〜4秒のLiDAR補正を保留した場合、区間中の絶対位置誤差の最大は+1%で10.3／16.4 mm、+3%で14.9／21.4 mm。全4条件で4.0 sの最初の走査を採用した。補正候補が25 mmまたは1°を超えると保留する比較でも+1%のRMSEは12.6／13.5 mm。小さい誤照合の累積は単発の上限で防げない。各側単一の測距ノイズ系列。

### 高いZで探索し、床球を1個回収するシーケンス

リポジトリのルートで以下を実行する。

```bash
cc -shared -fPIC -O2 firmware/upper_body/arm_path.c -lm -o /tmp/dsd-pickup-arm.so
~/isaacsim-env/bin/python simulation/isaac_sim/ball_pickup_bench.py --library /tmp/dsd-pickup-arm.so
PYTHONPATH=simulation/isaac_sim ~/isaacsim-env/bin/python -m unittest test_ball_pickup
```

試験ではZ軸の移動量を195 mm（上限200 mm）に保持する。対象色の円が全て画面に入ると、撮影時のカメラ姿勢から中心画素の視線と床上32.5 mmの平面の交点を求める。停止後に同じ位置の25 mm以内で候補が1個のときだけ再取得し、車体座標へ変換する。既存のVortex Catcherの球中心オフセット、URDFと上半身のC経路計算で到達性を判定する。届かない場合は試験用の捕球姿勢（R=290 mm）に球が来るよう車体を平行移動し、停止・再観測する。吸着指令後に保持確認を受けて終了する。

ベンチは障害物のない平床、定方位、既知のカメラ取付、合成RGBと運動学を使う。保持観測は吸着指令と実球位置に対する先端誤差5 mm未満で模擬する。実際の負圧・保持センサー、走行中のブレ・振動・制動、フィールド障害物を含む経路実行は未検証。

#### 捕球経路で照合する禁止領域

探索走行・捕球位置への接近・アームの上昇から吸着までの各区間で、機体が通過する全範囲をチェックする。走行中は高いZで張り出した上半身も車体外形に含める。停止後は周囲の木枠・かごなどに対して、旋回中のレールと吸着口を含む可動部全体を照合する。水平位置が同じでも障害物とアームの高さによって通過可否が変わる。対象球との意図した接触は吸着口だけに許す。候補経路が干渉する場合は別の接近位置・経路を選び、有効な経路を得られなければ停止する。

捕球ベンチでは、静止障害物をフィールド座標の箱で表し、走行姿勢にある機体の高さ別の張り出しと離隔で障害物を拡張する。定方位平行移動の全区間を照合し、直線が塞がれていれば拡張矩形の角を経由する。候補停車位置で視野と吸着経路を事前確認し、到着後に再観測する。停止中は近傍の障害物を車体座標に変換し、8箱を超える場合は保守的な外接箱へ統合する。F405とホストで共有するCコアがリンク全体の掃引をチェックする。

上のベンチに `--competition` を付けると競技USDの木枠・かご・対象外の球を含む54箱を使い、Blue08を合成RGBで検出する。固定方位の運動学による検証。対象球は接近時に車体経路から除外領域として扱い、アーム側の外部箱からは外す。吸着口以外と対象球の接触、複数球を含む実映像、走行中の動的地図・制動距離は未検証。

### 同色2球を走行中に検出して止まるPhysX試験

平床のPhysX車体・スワーブ制御コアを1 msで進め、上半身をθ=−270°、Z=195 mm、R=260 mm指令で保持する。初期の水平車体座標で、床球は (0, −1.40) m と (+0.165, −1.43) m。2球とも赤で、後者の手前に高さ125 mmの木枠を置く。Y=−1.49 m以遠を進入禁止とする。木枠と球は画像と干渉採点に使う静止形状で、場外に出る試験も最後まで計測できるよう車体への接触反力を加えていない。

- RGBは走行中のカメラリンク実姿勢、ピンホール投影、球と木枠の奥行きから生成する。検出器へ渡すのはRGB。20 Hz、撮影から制動判断まで50 ms。撮影位相0/25 msを試す。
- 最初の有効な画像で車体に近い候補を選び、ゼロ速度を指令する。車体並進速度が10 mm/s未満で150 ms連続したら再撮影し、撮影時姿勢で求めたフィールド座標の25 mm以内に候補が1個ある場合に限り同じ球とみなす。
- 制動距離は、制動指令後の累積移動量、指令位置からの最大変位、停止点までの正味変位を別々に保存する。モーター制御で車体が戻ると3値は異なる。
- 各1 msで物理リンクごとのCAD外接箱と追加の禁止形状を実姿勢へ変換し、禁止境界と木枠の最小すき間を測る。木枠は3軸の分離量の最大を用いる。負値は保守的な箱同士の重なり。制動時に一度でも重なれば停止後のアーム動作を許可しない。
- `--fine` は、余裕5 mmを残して停止・再検出できたがアームが届かないケースの追加試験。候補停車位置までの掃引と候補位置からのアーム経路を確認して低速で寄せ、停止後に再度観測する。`--execute-arm` は最初の停止から届いたケースの実行試験。どちらも計画が通った場合の吸着口の位置を測り、球中心までの誤差5 mm以内が100 ms続くかを評価する。
- 画像の歪み・露光ブレや自己位置誤差は加えていない。球の真値は描画・採点に使う。吸着の負圧、保持した球の持ち上げ・収納は別試験。

```bash
cmake --build tmp/upper-path/host --target upper_arm_path
mkdir -p output/pickup-braking
sim_python="$HOME/isaacsim-env/bin/python"
runner=simulation/isaac_sim/pickup_braking_trials.py
lib=tmp/upper-path/host/libupper_arm_path.so
OPENBLAS_NUM_THREADS=1 OMNI_KIT_ACCEPT_EULA=YES "$sim_python" "$runner" --library "$lib" \
  --speeds .2 .4 .5 .55 .6 .8 1 --phases 0 25 --output output/pickup-braking/trials.json
OPENBLAS_NUM_THREADS=1 OMNI_KIT_ACCEPT_EULA=YES "$sim_python" "$runner" --library "$lib" \
  --speeds .4 --phases 0 25 --fine --execute-arm --output output/pickup-braking/fine.json
"$sim_python" simulation/isaac_sim/plot_pickup_braking.py \
  output/pickup-braking/trials.json output/pickup-braking/braking.png
```

2026-11-29の7速度×2位相では14条件すべてで停車し、12条件で同じ球を再検出、取り違え0件。再検出できた球中心の最大誤差は0.95 mm。Zは195 mm指令に対して実姿勢約186.2 mm。0.2 m/sでは制動後の戻りで両位相とも画面端の球を再検出できなかった。0.4 m/sでは同じ球を再検出し、木枠との最小すき間は位相0/25 msで31.7/20.5 mm。最初の停止位置から直接届いた条件はなかった。0.5 m/s以上は全試験で木枠の保守的な箱判定、または禁止境界に掛かった。0.6 m/sでは禁止境界だけを見ても位相変更で+7.7 mmから−9.6 mmに変化した。各セル1回の決定論的試験で、実機速度上限の判定には使用しない。

0.4 m/sから寄せ直す試験では、微速指令のまま静止を判定してアームへ移った初版で、先端の最終ずれが21.5/19.6 mm。位相0ではアーム動作中に車体が22.0 mm戻った。修正版は車体の戻り22 mmを試験用の仮定として、その前後の両方でアーム経路が通る停車位置を選ぶ。微速補正からゼロ指令へ切り替えた後、並進速度1.5 mm/s未満が300 ms続くまで待ち、新規画像で再確認する。位相0/25 msで寄せの正味移動95.7/84.9 mm、寄せ中の木枠・境界との最小すき間8.97/8.85 mm。アームを実際に駆動して、球中心誤差5 mm以内を100 ms連続で満たした時点の誤差は0.36/0.30 mm。アーム下降中の木枠・境界との最小すき間16.1/16.2 mm。戻り量はこの駆動モデル・条件の観測値。実機用の固定補正値にはしていない。

### 次のシム試験　制動中に吸着口を球の真上に保つ

全軸協調の最初の試験ではZを探索高さに保持する。既存の同色2球・木枠の配置、0.4 m/s指令、撮影位相0/25 msを使い、同じ制動指令でθ・Rを保持する場合と、球の真上を追従する場合を比較する。

mini PC側は撮影時刻のカメラ姿勢で求めた球中心をodom座標に保持する。制御時刻ごとに最新の車体姿勢でbase_link座標へ戻し、そのXYを吸着口目標とする。上半身F405側は追従経路の関節限界と干渉を確認する。制動開始から再静止まで、球に対する吸着口の水平誤差の最大値、水平相対速度、木枠・禁止境界との最小すき間を記録する。過去に観測した車体の戻り約22 mmは比較の背景であり、補償は車体姿勢の更新から求める。この試験結果を使って、Z下降を重ねる条件を決める。

## AK-Cameraで床の赤球・青球を測る（2026-12-15）

mini PCから既存のSSH配信で受信した2688×1520のJPEGを使う。受信PCでNumPyとOpenCVを用意し、リポジトリ直下から実行する。カメラや駆動の設定は変更しない。

```bash
cd simulation/isaac_sim
python -m perception.floor_balls /tmp/dsd-ak --frames 30
python -m unittest perception.test_floor_balls
```

番号付きJPEGが更新されるディレクトリ、または単一画像を渡す。JSONを1フレーム1行出力。ballsが空なら未検出。カメラ直下を原点に画像上向きがimage_up_mm正、画像左向きがimage_left_mm正。高さは床からの距離で --height-mm に指定する。既定は上限のCAD推定524.4 mm、鉛直下向き、平床、直径65 mm。[横定規による暫定補正](../../../output/camera/2026-12-15-upper/fit_ruler.py)と焦点距離1469 pxを使用。画像のリサイズ・切り出しは不可。

--pose X_MM Y_MM YAW_DEG は固定姿勢の検算用。機体からカメラまでの前・左と画像上方向の反時計回り角度を与えると、機体原点から球中心へのdx_mm（前正）、dy_mm（左正）を追加。可動中は撮影時の姿勢を別途同期する必要がある。

赤青の色相範囲から輪郭を抽出し、高彩度領域の比率、球の接線方向、見かけの半径、輪郭の角度分布で選別。片色が欠けたときは各チャンネルの96パーセンタイルから白色を推定して再検出する。全体が有色の床、同色の円形印刷、接触球、隠れ、白飛びでは誤認・欠落があり得る。

上限静止時の実写30サンプルで各色30件。実写1枚の明度・色変更7条件と合成床4色×照明5条件で両色を確認。会場実写、画面端の絶対位置、アーム姿勢との同期は未評価。

## かご上縁の中心（2026-12-15）

同じ受信環境で simulation/isaac_sim から `python -m perception.basket_center frame.jpg` を実行する。単一の2688×1520画像を入力し、カメラ直下からの画像上・左方向のmmと、内外の縁が対応した角度の合計paired_arc_degを出力する。未検出はnull。既定は鉛直下向き、床上524.4 mm、水平な上縁の高さ350 mm、外径295 mm。実寸に合わせて --height-mm、--rim-height-mm、--diameter-mm を指定する。

明度・色を正規化し、輪郭を上縁の高さに逆投影。外半径を固定して中心を推定し、内側4〜10 mmに対応する縁が合計40度以上ある候補から選ぶ。縁の断面、傾き、別のかご、遮蔽、照明の影響で欠落や誤認が起こり得る。実写では右側の静止30回で右217.7・上77.5 mm。上側の別配置では暖色を模した画像で未検出。真値との比較は未実施。再試験は `python -m unittest perception.test_basket_center perception.test_floor_balls`。

## ライブ表示

SSH受信側で番号付きJPEGが更新されている間、simulation/isaac_sim から `python -m perception.live_targets /tmp/dsd-ak` を実行する。NumPy、OpenCV、GStreamerのrawvideoparse・videoconvert・ximagesinkを使用。表示窓を閉じると検出を終了する。元の受信窓を閉じると入力が止まる。

最新の書込み済みフレームで両検出器を順に実行。球の色領域と中心十字、かごの内外の縁が対応した角度だけを幅6 mmと仮定した黄色の帯で表示する。画面外中心は方向矢印。R/Lが画像右/左、U/Dが上/下の距離。検出を失ったら表示を消す。かご内の球と床球の区別はなく、球は床上を仮定。表示のFPSは送信側の撮影時刻や遅延を表さない。mini PC側は撮影・転送だけ。

## mini PC直接処理（2026-12-15）

mini PCの専用環境でNumPy 2.5.5、opencv-python-headless 5.1.0.95を使用。perceptionディレクトリの親から実行する。受信PCでの処理とは別モード。カメラを開くプロセスは1つだけにする。

```bash
mkdir -m 700 -p /dev/shm/ak-1215
sudo -g video gst-launch-1.0 -q v4l2src device=/dev/video0 ! image/jpeg,width=2688,height=1520 ! multifilesink location=/dev/shm/ak-1215/%09d.jpg max-files=10 sync=false
```

別の端末で次を実行。標準エラーは10秒ごとの統計。--previewは標準出力がMJPEGなのでSSH経由で受信PCのGStreamerへ渡す。検出のみは --seconds 20 で終了。撮影は別プロセスなので計測終了時に撮影側もCtrl+Cで停止する。

```bash
.venv/bin/python -m perception.mini_live /dev/shm/ak-1215 --seconds 20
.venv/bin/python -m perception.mini_live /dev/shm/ak-1215 --fast --preview | gst-launch-1.0 -q fdsrc ! jpegparse ! jpegdec ! videoconvert ! ximagesink sync=false
```

--fast は縁の探索を672×380に縮小。中心は同じ上縁面と歪み補正で推定。通常版の1344×760と比べ、細い縁の欠落に注意。機体制御に未接続。[実測](../../../output/camera/2026-12-15-upper/mini-load.jsonl)のhost_pctは全CPUの稼働率、process_pctは検出プロセスの全CPU換算。処理時間はJPEG読込から出力までで、露光からの遅延は含まない。

## 2026-12-15 軽量処理、保持の表示とシム

mini PCの ~/ak-vision-1215 で撮影中に次を実行する。SSH表示ではパイプの左側のみmini PCで実行し、受信PCでMJPEGを再生する。

```bash
.venv/bin/python -m perception.mini_live /dev/shm/ak-1215 --fast --reduced --preview --preview-hz 10 | gst-launch-1.0 -q fdsrc ! jpegparse ! jpegdec ! videoconvert ! ximagesink sync=false
```

--reduced でJPEGを1344×760に直接展開し、球の輪郭を元の画素座標系へ戻して補正する。--fast でかごの縁を672×380で探索する。OpenCVは既定1スレッド。球・かご・保持は毎フレーム、描画とJPEG送信は既定10 Hz。表示上のFPSは検出頻度。SSHの送信が詰まる場合は処理も遅れる。

左上のGRIPは上端中央の黒い吸着部下縁と赤青の帯を照合する。RED・BLUEは保持らしい外観、EMPTYは下縁が見えて色帯なし、UNKNOWNは不確実。3フレーム連続で確定し、変化・250 ms以上の中断で保留に戻る。吸着部が画角外のときは判別できない。真空や保持力を保証せず、動作許可には使わない。床球候補にはかご内の球も入り得る。

[同じ5画像の比較](../../../output/camera/2026-12-15-upper/replay.json)は球2色、横かごと赤、上側かご、支持金具、保持中の赤とかごを15周。各回でJPEG展開・検出・描画・再圧縮。4スレッド原寸と1スレッド半寸で検出数・色が一致。かごの中心差は最大約4 mm。これは真値誤差ではない。[ライブ結果](../../../output/camera/2026-12-15-upper/mini-grip.jsonl)は青球保持中の連続20秒。

実機とシムは ak_camera.py の1469 px・中心(1343.5,759.5)・半径1344 px基準の逆補正2係数を共有。USDは焦点距離相当のピンホールで、upper_cameraのBlender出力と拾球ベンチ・制動試験のRGBに歪みを追加。USD単体の外部ビューアは追加歪みなし。上限固定時の暫定値であり、Z別の校正、光学中心、傾き、持ち球の実写とシムの外観照合は未実施。
