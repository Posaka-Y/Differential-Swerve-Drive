# 4　V3指令再生と比較（2026-12-20）

## 実装前に固定

30f3076、cross-cycle-20261220-034034 暫定版。浮上3軸対のまま、床上の速度は剛体最小二乗。往路と復路を別採点し、係数は変えない。開ループを基準とし閉ループも併記。各脚の実機時刻で比較し、時間ずらし最適化なし。

|指標（各脚）|予測|棄却（どれか一つでも超過、欠測は判定不能）|
|---|---|---|
|全輪速度RMSE|3–5 rpm|4 rpm|
|測定輪vx RMSE|4–10 mm/s|10 mm/s|
|指令と測定輪の50%初回通過遅れの実シム差の絶対値|50 ms以内|60 ms|
|脚終了から1秒間の進行方向移動距離の差の絶対値|5 mm以内|5 mm|
|全体の測定輪帰着x差の絶対値|10–20 mm|10 mm|

閾値は巡航約1割、3指令周期、約50/100 ms分の距離を目安とするモデル比較専用。定速時の輪速変動は浮上で過小と予想。測定輪の一定倍率は往復で相殺し、方向差2%で約16 mmの位置差を生むが、有限時間・速度飽和で補正は不完全と予想。反証は慣性倍率増大、測定輪方向差。合成で一致・既知遅れ・順位逆転を検査。

[Kadianら §V](https://arxiv.org/pdf/1912.06321) のSRCCは実機とシムの対応条件ごとの成績 R,S を中心化した内積 / 両ノルム積。[Liら 式1](https://jiajunwu.com/papers/simpler_corl.pdf) のMMRVは mean_i max_j |Ri−Rj| [(Si<Sj) XOR (Ri<Rj)]。成績は成功率から指令追従RMSEの負値（rpm）へ。2条件で相関は±1か未定義、3条件も1外れ値に弱い。方向は同一試行内で初期状態・飽和が異なり反復ではない。順位は参考値のみ。同条件反復の差以下なら区別できないとする。

## 実装と再現

Kadianの定義箇所は正確には§IV.E、§Vは実験。HaPyの共通入口とLi §4.1の同じ操作列を採用。Li付録F.2のように順位と絶対ずれを分ける。付録Gの接触に関する留保が本機でも重要。実機との対応は中央 CentralRtCore の local_manual と drive_v3_app の drive_tick まで。V2 benchmarkは使わない。SIL内だけで起動手順を模擬し、実機の校正や通信を実行しない。

```sh
cmake -S central_firmware -B tmp/host
cmake --build tmp/host -j4
ctest --test-dir tmp/host
python -m unittest simulation.twin.test_replay
# R は入力run.npz、D は出力ディレクトリ
python -m simulation.twin.replay "$R" -o "$D"
python -m simulation.twin.score "$R" "$D/run.npz" -o "$D/score.json" --html "$D/report.html"
```

- 再生は50 Hzの全指令を順に20 msへ整列、中央5 ms、駆動1 ms。直進専用で未収録の横・旋回指令は経路定義からゼロ。閉ループは `--closed`、実機の脚開始時刻で台形目標と2/sの補正を再計算。静止確認・経路切替の再判定は対象外。接地力なし。3輪の速度ベクトルから [vx−ωyᵢ,vy+ωxᵢ] を最小二乗で解き、床上の仮想姿勢を積分。
- `--params params.json` の parameters 内で例 `"drive1_inertia":{"value":1.9,"status":"prior"}`。steer/drive + 1〜3 + _inertia, _viscosity, _friction, _lag_ticks はモードrpm基準の raw/(rpm/s), raw/rpm, raw, ms。cross_inertia1〜3 は raw/(rpm/s)。inertia_scale と friction_scale は全軸倍率。浮上JSONを既存Axisと同じ丸めで使用し、Axis直接実行と開ループ全配列一致。
- 実機時刻と欠落を踏襲し、出発前2.5〜0.1秒の標本を復元抽出（seed 4）。舵4096分割、ローター整数rpm、測定輪10 ms窓、IMU 0.01°/s。受信時刻があれば閉ループに反映。静止から物理遅延は決まらず追加遅延0 ms。隣の sensors.json または `--sensors` から同定済みgyro_bias、gyro_scale、odom_scale_x/y、gyro/drive/odom_delay（秒）等を読む。out_odom_over_lidar は倍率と断定できず不使用。scan/cross は地図と視野モデルが無いためNaN。電流実測もNaN、指令は current_cmd_raw。mcap 1.7.0 と mcap-ros2-support 0.7.0 があれば `--mcap 元bag.mcap` で型定義だけを借り、同名4トピックをrun.mcapに出力。
- 採点は `--pair 実機2.npz シム2.npz` を追加するごとに走行間順位も計算（脚ごとの追従RMSEの二乗平均平方根を負にする）。`--repeat-rpm` は別の同条件反復で得た成績の差。JSONの順位添字は0始まり。欠落を跨ぐ長い補間なし。スペクトルは両端1秒を除く最長連続区間のHann窓FFT、帯域上端はNyquistまで。

## 実機ログ再生の結果

実機の往復各413指令、各408駆動時刻×3輪、測定輪816/815点。担当1の出力と担当2のセンサー係数でも開ループ採点一致。単位は上表順、最後に帰着を別記。

|条件|輪速RMSE rpm|vx RMSE mm/s|遅れ差 ms|停止距離差 mm|
|---|---:|---:|---:|---:|
|開・往|4.98|18.77|253|3.62|
|開・復|7.26|24.15|529|6.22|
|閉・往|4.99|18.97|253|3.60|
|閉・復|8.23|28.02|499|7.62|

開の最悪輪速差30.88/32.74 rpm、vx差97.5/102 mm/s。元MCAPで指令→測定輪の半速通過349/658 msを再確認（指令は受信、測定輪は打刻）。シム96/130 ms。予想以上の立ち上がり差。巡航2–10 Hzは実機2.71/2.34 rpm、シム0.077/0.069 rpm（各309点）。方向SRCC=1、MMRV=0でも絶対誤差で両モード棄却。反復が無く順位の予測力は未検証。

測定輪帰着は実機+14.80 mm、開−18.50、閉−13.25。閉の床は−13.29、両方向の測定輪倍率1.02で−14.68、往路のみ1.02で−29.31 mm（測定輪表示−13.20）。方向差で約16 mm動くが符号が逆で、実機のLiDARと測定輪の帰着差約1.3 mmとも整合しない。慣性5倍の反証で開の輪速RMSEは4.24/6.13 rpmへ減るが遅れ差162/427 msで棄却。係数は採用せず、床負荷・滑り・入力タイミング等の寄与は分離できない。
