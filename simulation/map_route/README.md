# 地図からの経路計画

[経路シミュレーター](../../output/sim-review/map-route.html) をブラウザで開く。HTML単体で動き、ネットワーク接続・実機指令・自動復帰の処理はない。

1. 「実測地図」か「大会モデル」を選ぶ。切り替えると、その地図の初期条件に戻る。
2. 「始点」「目標」を選び、地図をクリックする。方位は地図座標で車体 +X 軸が向く角度を反時計回りの度数で指定する。大会モデルはCAD方位。白矢印は車体 +X を示す。低位置LiDARの光軸は車体 −Y。
3. 「障害物」で円を追加する。橙の円をクリックすると削除できる。大会のかごと球も同様。木枠と実測地図の占有セルは固定。
4. 再生またはスライダーで確認する。実線の円は機体、破線は余裕込みの判定円。緑の帯は機体が通る範囲。「ここを始点に」で表示中の姿勢から停止発進として再計算できる。編集すると再生は停止する。
5. 「JSON 保存」で選択した経路、障害物、設定、地図ハッシュ、比較候補の指標を保存する。経路がないときは再生・保存不可。

## 新しい地図とmini PCでの利用

リポジトリ直下で実行する。変換にはPython 3、Pillow、PyYAML、大会USDの読込みには追加で usd-core を使う。CLIは Node.js 18 以上で追加パッケージ不要。シムとCLIが同じ [planner.js](planner.js) を読む。

```bash
mkdir -p tmp/map-route
python3 simulation/map_route/build.py path/to/map.yaml tmp/map-route/local.html \
  --start 0 0 0 --goal 3 0 0
python3 simulation/map_route/build.py path/to/map.yaml tmp/map-route/local.json \
  --start 0 0 0 --goal 3 0 0 --obstacle 1.5 0 0.15
node simulation/map_route/plan.js tmp/map-route/local.json > tmp/map-route/result.json
```

入力はROS trinary YAMLとグレースケール画像。地図外・未観測・占有はすべて通行不可。origin は x, y [m], yaw [rad]。画像を上下反転して左下から列方向 +X、行方向 +Y に並べ、0 占有、1 未観測、2 空きの連長で保存する。点群のみの場合は、観測できた空き領域を含む占有格子を先に生成する。

CLIの第2引数に設定JSONを渡すと指定キーだけ上書きできる。例は `{"start":[0,0,0],"goal":[3,0,90],"obstacles":[],"radius":0.4,"margin":0.05,"speed":0.45,"motorRpm":60}`。姿勢は [x m, y m, yaw deg]、障害物は [x m, y m, 半径 m] の配列。失敗時は非ゼロ終了し、標準エラーに理由を出す。古い成功結果を再利用しない。

出力の `samples` は [時刻 s, x m, y m, 連続方位 deg, 並進速さ m/s]。純旋回の `spinRates` は rad/s。地図ハッシュは固定格子と座標の識別用。可動物は `options.obstacles` で別管理する。既存実機ランナーの指令形式とは異なる。mini PCには本フォルダと上記HTMLを渡せばオフラインで比較できる。実機の起動設定やファームの変更は不要。

## 探索と限界

- 静的障害物までのユークリッド距離変換を行い、セルの半対角分を引いて占有セル全体を覆う。円形障害物は中心距離から半径を引く。判定点がセル中心から離れた分も引く。
- 直線が通れば直行する。遮断時は8近傍A*で探索する。基本の必要半径に 0、40、100 mm を追加した条件と、初回経路付近に追加コストを置いた別経路を試す。斜めの角抜けを禁止する。
- 見通せる部分を短絡し、角の前後を短い側の48%、25%、0%ずつ使って二次ベジェで丸める。衝突時は丸め幅を半減する。再生する折れ線の各線分を半セル以下の間隔で検査し、サンプル間の最大移動分も余裕から引く。保守的な判定なので狭路の通過を見送る場合がある。
- 最短角で方位を弧長比例に変える。約12 mm以下に分け、[開幕経路](../isaac_sim/diamond_planner.py) と [駆動モデル](../isaac_sim/drive.py) のCAD輪位置、車輪半径34 mm、駆動比 4×40/55、操舵比 40/55 を使用。3輪の走行・操舵の合成回転数を離散近似し、曲率と横加速度、並進・旋回上限、前後の加減速から速度を配分する。初期値は並進0.45 m/s、加減速と横加速度各0.60 m/s²、旋回1.5 rad/s、角加速度3 rad/s²、減速後軸60 rpm。
- 候補内で推定時間が最短のものを採用する。大域最適性・連続時間での駆動制約・実機の追従性は未保証。初期操舵、タイヤの滑り、停止誤差、アームや荷物の変形、動的障害物は未評価。円は全姿勢を覆う実測外形と測位・制動余裕に合わせる必要がある。実機接続前に既存の運転許可・位置鮮度・障害物再検査・異常停止と合わせて別途検証する。

## 2026-12-13 の再現

[実測例](lidar-20261204.json) は `output/localization/2026-12-04-map/map.yaml` の15 mm格子を変換したもの。生ログは含まない。大会モデルは [フィールドUSD](../isaac_sim/fields/README.md) の木枠を10 mm格子に外側丸めし、かご6個と球30個を円で近似した。初期姿勢は比較用で、開幕手順は変更しない。

```bash
python3 simulation/map_route/build.py simulation/map_route/lidar-20261204.json \
  output/sim-review/map-route.html --competition
python3 simulation/map_route/build.py competition tmp/map-route/field.json
node simulation/map_route/plan.js tmp/map-route/field.json
node --test simulation/map_route/planner.test.js
python3 -m unittest simulation.map_route.test_review tools.localization.test_point_goal
```

Python試験には NumPy と SciPy も必要。機体半径0.40 m、余裕0.05 mは暫定。独立検査は格子への距離をKD木と2 mm以下のサンプリングで下から評価し、円には線分の最近点を使用した。

| 条件 | 候補数 | 距離 | 推定時間 | 外周余裕下限 | 独立検査下限 |
|---|---:|---:|---:|---:|---:|
| 実測 (0,0) → (3,0) m、(1.5,0) に半径0.15 m円 | 11 | 3.294 m | 8.23 s | 91 mm | 102 mm |
| 大会 (0.68,0.65,0°) → (2.78,2.481,270°) | 5 | 3.140 m | 7.95 s | 54 mm | 65 mm |

実測例で円を削除すると3 mの直線に戻る。大会例では (2.02,2.48) m に半径0.15 mの円を追加すると入口閉塞で不成立。削除後は逆向きでも成立した。走行時間はモデル上の見積もりで、PhysX・実機の走行結果は含まない。
