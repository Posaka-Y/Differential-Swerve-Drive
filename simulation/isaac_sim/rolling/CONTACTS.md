# 開幕で散った球を LiDAR と手元カメラで拾う

[検証結果](../../../output/sim-review/contact-20261228/README.md) ・ [従来の走行回収](RUNNING.md) ・ [回収の到達点](../../../docs/software/SUPPLY_PICKUP_MILESTONES.md)

## 実行する範囲

この処理はオフラインの比較用。出力先は作業ディレクトリ内の記録だけで、実機・ROS 2 の運転許可やファームには接続しない。旧経路のまま走らせる引数も残した。固定した開幕の 4 球がカゴに入った時点で走行回収に切り替える。この 4 球の取り方は今回の計画対象に含まない。

| 引数 | 動作 |
|---|---|
| `--impact FILE.json` | [接触条件](contacts/)を指定。動く側面の形状は [CAD 低部の凸部品 48 個](../ball_contact_frame.usdc)。横ずれ、向き、南下の速さ、横方向の速度成分、球の角減衰、反発係数を変更。指定を省くと従来の押し出し外形。 |
| `--adaptive` | 近距離の死角に入る前に旋回して探す。匿名の複数候補から、拾う球・進入方向・帰路を選ぶ。 |
| `--motion-prior` | 移動時の静止球ログを踏まえて、ばらつきの大きい観測の低速成分を抑える。遅く転がる球まで抑える場合もある。 |
| `--early-camera` | 1.2 秒早く手元カメラを開く。回収円弧だけで 300 mm 以上進む候補を要求して、手元からの経路補正に余裕を持たせる。 |
| `--wall-fit` | 自己位置と木枠の地図が一致する場合の、走査距離の倍率推定。実機校正値への書き戻しはしない。 |
| `--range-bias 0.02` | 模擬測距を一律に 2% 長くする。短くする場合は `--range-bias=-0.02`。数値試験側は `--bias`。 |
| `--recorded-motion DIR` | 既存ログの親フォルダから静止球の検出位置の揺れを読み込み、模擬 LiDAR が検出した中心に加算する。詳細は後述。 |
| `--plan-ahead-ms 300` | 使用可能な走査を 300 ms 手前で区切る。計算中の共通経路を走り続けた場合の感度試験。 |
| `--wheels --plane` | 開幕後の 3 輪、上半身、オムニの接地を物理モデルで駆動。 `rgb` は合成画像、`position` は位置観測モデル、`direct` は回収せず同じ入口を通る比較用。 |

## 観測から回収まで

1. [押し出し](contact.py)で南下区間に滑らかな位置・向きの変化を加える。横ずれと横方向の変化は時間伸縮前の軌道に対する値。移動後に元の 4 球回収姿勢へ戻す。初速・反発方向・停止点を球に設定しない。元の時刻列、球の配置、かご、4 球の解放・収納の判定は既存の開幕試験から引き継ぐ。
2. [距離観測](approach.py)は低位置の反転 LiDAR を想定。高さ 39.8 mm、正面 ±90°、角度間隔 0.25°、40 Hz。ビームごとに原点・方向と木枠、球、かごの最初の反射を計算し、移動補正と [既存の円弧検出器](../../../tools/localization/lidar_objects.py)を通す。350 mm 以下の自機除外は維持。`--wall-fit` は探索に先立つ 16 走査のうち、複数の角度区間と距離で倍率が整合する 8 走査以上を使う。条件未達時は等倍。
3. [追跡器](lidar_tracks.py)は 18 mm 未満に収まる輪郭の断片をまとめ、前の予測との対応が一対一の点だけ更新する。チーム座標で X 0.04〜1.95 m、Y 0.04〜2.58 m。直近 1 秒の点から位置と速度を再推定。選択には 9 観測以上、時間幅 320 ms 以上、最新 100 ms 以内、残差 RMS 7 mm 以下、速度 160 mm/s 以下などを要求する。符号や球番号は指定しない。見失った軌跡は障害物の予測にだけ短時間残す。単発の球らしい反射が近距離の死角に入った場合も、その点を横切る直行を許可しない。
4. 4 球目の確認を 0 秒として、0.75〜1.80 秒の 42 走査で選ぶ。[進路探索](search_route.py)では実際の低い部品の外形から方位別に必要な距離を求め、接近、旋回、保持後の帰路とトレンチ内までを確認する。元の球の置き場所もまだ塞がっている可能性を考慮する。接近、転回点を通る経路、小さな旋回、戻ってくる球を外側から回る経路の順に試す。各段階の最小コストを採用するので全経路の最短性は主張しない。
5. [引継ぎ](transfer.py)は接近中の 24 走査も取り込み、同じ追跡が継続していればカメラ開始時刻の予測誤差に応じて重み付けする。最初と次の観測窓は重なる。再観測でかえってずれる場合もある。補正は最大 65 mm、目標までの位置・速度・加速度を連続にし、補正後の離隔や操舵も確認する。
6. [手元画像](vision.py)は露光時刻の車体位置・関節位置と組み合わせて地面上の自色球を測る。着座位置から 145 mm 上で探す。最初の候補が一意で予測との差が 60 mm 以下かを照合する。最初の一致前のみ、新鮮な空画像が届いている間に限り最大 0.55 秒間探索する。早期撮影は、一貫した観測を 180 ms 以上得ると、旋回前に車体を寄せ直す。採用できない補正は縮小して再審査する。
7. [回収状態機械](sequence.py)で、新たな観測を 450 ms 以上取り、位置差 2.5 mm・相対速度 12.5 mm/s 以内で 100 ms 安定してから最終降下。実行中は水平差 5 mm、相対速度 25 mm/s、観測鮮度 100 ms、着座 200 ms、試し上げ 26 mm、保持 100 mm を確認。初回確定後の見失い、世代変更、別球との混同、腕の可動域超過はその試行を終了させる。異常後に自動で拾い直さない。
8. [採点](running_guard.py)には別にシムの真値を用いる。初期の予測位置から 30 mm 以内に一意に対応した球を固定し、別の球にすり替わっていないか、低部・腕・木枠の離隔、持ち上げ、保持したままの後端通過を確認する。追跡器や経路計画には真値の球番号を渡さない。仮想吸着は実際の位置・速度・高さの条件が着座中ずっと成立した場合のみ。通し試験では回収中の車体移動 300 mm 超も別に照合する。

## 再現

環境は [従来版](RUNNING.md) と同じ。リポジトリ直下で作業用ディレクトリを用意する。比較プログラムは同じ設定の出力を更新するので、別の版を試すときは作業先も分ける。

```bash
set -e
W=tmp/contact-study
D=simulation/isaac_sim
C="$D/rolling/contacts"
PY="$HOME/isaacsim-env/bin/python"
export PYTHONPATH="$PWD:$PWD/$D:$PWD/simulation/workbench${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1
cmake -S "$D" -B "$W/host" -DCMAKE_BUILD_TYPE=Release
cmake --build "$W/host" --target upper_arm_path dsd_sim_control -j4
export UPPER_ARM_PATH="$PWD/$W/host/libupper_arm_path.so"
"$PY" -m unittest test_contact_pickup test_driveby_pickup test_rolling_pickup test_rolling_rl
"$PY" "$D/blender_replay/cad_export.py" "$W/eye"

# 斜めに離れる例を、開幕から同一のステージで確認
"$PY" -m rolling.running_field "$W" rgb --adaptive --plane --wheels --impact "$C/diagonal.json"
```

全ての通し試験を再現するときは続けて以下を使う。Kit は 1 条件で終了する。直行や未達も記録する。比較用の未達とソフトウェア例外は終了コードだけでは区別できないため、集計時に記録を照合する。

```bash
field_case() {
  local mode=$1 shape=$2
  shift 2
  "$PY" -m rolling.running_field "$W" "$mode" --adaptive --plane --wheels --impact "$C/$shape.json" "$@"
}
field_case rgb diagonal --blue
field_case rgb inward
field_case rgb oblique
field_case rgb short
field_case direct short
field_case rgb edge --wall-fit --range-bias=.02 --early-camera

# 以下は意図的に比較に残した未達。終了コード 1 のときは summary.json を照合する。
field_case rgb edge --wall-fit --range-bias=.02 || test "$?" -eq 1
field_case position brake || test "$?" -eq 1
field_case position settled || test "$?" -eq 1

# 元の外形・元の転がりでの対照
"$PY" -m rolling.running_field "$W" position --plane
"$PY" -m rolling.running_field "$W" position --plane --adaptive
"$PY" -m rolling.running_field "$W" rgb --wheels --plane --adaptive
```

[物理軌跡の生成](impact_sweep.py)は南側の 3 球だけを動かす。1 ステージの 48 区画で同時に計算する。床・木枠を残して 2 ms ごとに積分し、10 ms ごとに軌跡を保存する。位置を平行移動した区画と単独ステージでは長時間後の反発まで一致するとは限らない。

```bash
make_rollouts() {
  local dest=$1 base=$2 id
  mkdir -p "$dest"
  for id in "$((base+1))" "$((base+2))"; do
    "$PY" -m rolling.impact_sweep "$dest" --seed "$id" --count 48
    "$PY" -m rolling.impact_sweep "$dest" --seed "$((id+2))" --count 48 --medium
    "$PY" -m rolling.impact_sweep "$dest" --seed "$((id+4))" --count 48 --drag
  done
}
make_rollouts "$W" 281300
for offset in 0 .02 -.02; do
  "$PY" -m rolling.contact_trials "$W" --workers 3 --bias="$offset"
  "$PY" -m rolling.contact_trials "$W" --workers 3 --bias="$offset" --wall-fit
done
"$PY" -m rolling.contact_trials "$W" --workers 3 --wall-fit --plan-ahead-ms 300
"$PY" -m rolling.contact_trials "$W" --workers 3 --early-camera --motion-prior

# 未使用の接触条件を別に試す
V="$W/independent"
mkdir -p "$V"
ln -sfn ../host "$V/host"
make_rollouts "$V" 281400
independent() {
  "$PY" -m rolling.contact_trials "$V" --workers 3 --seeds 281401 281402 281403 281404 281405 281406 "$@"
}
independent
```

## 実測誤差を重ねる場合

手元に 12/18 の 2 本の記録があるときだけ実行する。走行前の球中心の中央値を基準に、走行中の検出位置との差を前後・横方向とも時系列で使う。フォルダ名は `obj_back06` と `obj_fwd06`。[計算処理](recorded.py)は既存の `lidar_objects.moving` を使う。同じ走査で複数の球候補があれば誤差列から除く。走行中の 1.65 秒分を種ごとに取り出し、元の前方を模擬コートの南に向け、全候補に共通の位置ずれとして加える。これは位置誤差の時間相関を見るための感度試験。反射の欠落、実球の動力学、実機のカメラ性能は再現しない。

```bash
LOGS=.local/firmware/tests/2026-12-17_fig8
field_case rgb diagonal --motion-prior --early-camera --recorded-motion "$LOGS"
field_case rgb diagonal --motion-prior --early-camera --recorded-motion "$LOGS" --seed 43 || test "$?" -eq 1
for flags in "" "--motion-prior" "--early-camera" "--motion-prior --early-camera"; do
  "$PY" -m rolling.contact_trials "$W" --workers 3 --recorded-motion "$LOGS" $flags
done
independent --recorded-motion "$LOGS"
independent --recorded-motion "$LOGS" --early-camera --motion-prior
```

## 集計と動画

`--recorded-motion` は該当の数値試験とログがある場合に指定する。独立条件を省いたときは `--holdout` も省く。録画は同梱の機体 GLB と試験時に保存した関節・車体・球・カメラの記録から生成する。動画生成には Playwright、Chromium、Node.js、FFmpeg を使う。実行環境に応じて `CHROMIUM_PATH` と `FFMPEG` を指定する。

```bash
O="$W/review"
"$PY" -m rolling.contact_report "$W" "$O" --control "$W" --holdout "$V" --recorded-motion "$LOGS"
node "$D/rolling/render.cjs" "$W/adaptive-diagonal-wheels-rgb-red-plane" "$O/pickup.mp4" film
node "$D/rolling/render.cjs" "$W/early-prior-recorded-adaptive-diagonal-wheels-rgb-red-plane" "$O/reacquire.mp4" film
```

`trials.csv`、`holdout.csv` は 1 行が 1 接触条件。ラベルの列は各設定の最終結果、単位付き列は通常条件の値。実測揺れを重ねた併用時の列には `combined_` を付けた。 `results.json` の誤差配列は中央値・90 パーセンタイル・最大値の順。倍率だけは最小・中央値・最大。誤差は同じ設定で合格した球の条件付き集計で、方式間で成功した球の集合が異なる。

実機へは未配備。実機側の停止条件、世代照合、再始動条件は従来どおり。設定とログの引継ぎには生ログ、個体情報、認証情報を含めない。
