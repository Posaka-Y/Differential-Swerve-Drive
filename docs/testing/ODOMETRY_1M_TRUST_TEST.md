# オドメトリ1m信用度テスト（ラジコン走行）

作成2026-11-20。状態: **手順とツールは準備済み、実施は未着手**（中央V2のUSBをCodexが使用中のため、記録はその作業の区切り後）。

## 目的

F405（config5/dev.8）が配信する自己位置 `0x304` を、床の物理的な距離と比べる。今回の走行での信頼度（距離誤差、繰り返し性、直進中のyaw変化、往復後の原点誤差）を出す。
2026-11-18の600mm確認は、停止区間をデータを見たあとで選んでおり、測り方も粗かった。今回は判定規則を先に固定し、複数回の往復で評価する。
**校正ではない。** 結果から補正係数を作ったり適用したりしない。25mmの暫定目標と比べた値は報告するが、合否の認定には使わない。

## 準備

- 平らな床に1.5m以上の直線（壁、まっすぐな板、テープ）を用意し、0mと1000mmの位置に印を付ける。
- 機体側の基準点を1つ決める（例: 機体前面の中央）。距離は毎回この点で測る。
- F405は電源投入後に静止させ、bias確定（poseがvalidになるまで）を待つ。**試験中にF405を再起動しない**（世代が変わったログは解析で拒否する）。
- 速度上限は20〜30%で、舵角は0（前進）。ヘディング保持の有無を比べる場合は、`--odom-feedback` の有無で別の記録にする。

## 記録

どちらでも同じ `odom_rec` 行がJSONLに残る。

- RC runnerを `--odom-feedback` 付きで使う場合: runnerのログにそのまま入る。
- 駆動が別経路の場合: `python3 tools/linux/odom_capture.py --output .local/odom-tests/<日付>/1m-r01.jsonl`（受信専用。ODOMの配信開始/停止以外は送らない）。

## 手順（1回の記録で5往復＝10区間）

1. 0mの印に基準点を合わせ、**3秒以上完全に止まる**。
2. 1000mmの印までラジコンで走り、止まる。印の手前/奥で止まってもよい。
3. 微調整してよい（300mm未満の移動は直前の区間に統合される）。最後に**3秒以上止まる**。
4. 0mの印から基準点までの実距離をメジャーで測り、区間ごとにメモする（例: 1004）。
5. 0mの印へ戻り、同様に止まって測る。これを5往復繰り返す。

## 解析

```
python3 tools/linux/odom_leg_analysis.py <log.jsonl> --measured-mm 1004 998 ... \
    --output .local/odom-tests/<日付>/1m-r01-summary.json
```

固定した判定規則（`tools/linux/odom_leg_analysis.py` 冒頭）:

- 停止区間 = 全輪のcountが区間先頭から±2count以内で2秒以上続いた区間（count 50Hz）。両端0.2秒を除いた有効poseの中央値を端点とする。
- 区間 = 連続する停止区間の間の移動。300mm未満は直前の区間へ統合する。
- 変位は区間始点の機体座標（+X前、+Y左）で出す。

出力:

- 区間ごと: 推定距離と誤差（mm/%）、dx/dy、yaw変化、走行中に直線から最大何mm外れたか
- 全体: 平均誤差、標準偏差、最大誤差、往復後の原点誤差
- 比較: 生countから設計寸法で計算した輪だけの推定（ジャイロ融合版と比べる）

## 結果の扱い

生ログと個体結果は `.local/` に置く。公開する場合は要約JSONだけにし、条件（床、速度、基準の測り方）と限界を添える。
床の滑り、メジャーの読み取り、止め位置の測り方による誤差は、ここでは分けられない。

## 中央V2の直進制御つき往復

中央V2の `CENTRAL_V2_RC_BENCH=ON` と `CENTRAL_V2_RC_POWER_HOLD=ON` を使う。mini PCのランナーを次のように起動する。

```bash
.venv/bin/python tools/linux/canable_rc.py --central-v2 --run \
    --units 1 2 3 --tag 4b498a81 --central-v2-wheel-rpm 20 \
    --odom-yaw-sign -1 --central-v2-straight-leg roundtrip \
    --output .local/odom-tests/straight-roundtrip.jsonl
```

停止した状態で、Optionsを押して離すとコンタクタが入る。約3秒中立を保ち、R1を押してから右スティックの縦で前進・後退する。1 mの印と原点でR1を離し、各地点で姿勢と基準点を測る。○でコンタクタをOFFにするとログが閉じる。固定の通算タイマーはなく、通信喪失と非常停止では遮断する。

この経路のログは融合位置・方位の `0x304` を記録する。床の印からの前後・横ずれと、ODOMの出発前・折返し・帰着後の静止区間を比較する。上の生カウントを使う解析には `0x344` を含む別の記録が必要。

## ROS 2 Jazzyで既存の接地ログを再生

受信済みのCentral V2 JSONLから、F405の `ODOM_STATE (0x304)` を
`nav_msgs/msg/Odometry` としてMCAPに変換する。変換と再生にロボットへの接続は不要。
mini PCの[Jazzy環境](../software/HOKUYO_LIDAR_SETUP.md#現行mini-pcのros-2-jazzy環境)を使う場合はリポジトリのルートで実行する。

```bash
.local/ros2/run python3 tools/linux/odom_rosbag.py <入力JSONL> <新規bagディレクトリ>
.local/ros2/run ros2 bag info <bagディレクトリ>
.local/ros2/run ros2 bag play <bagディレクトリ>
```

再生トピックは `/odom/replay`。位置は `odom_replay` 座標のm、速度は
`base_link_replay` 座標のm/sとrad/s。時刻はF405の取得時刻差を保存し、
先頭を1秒に揃える。boot、frame epoch、config revisionが変わるログは分割してから変換する。
6項目のvalidityがそろったサンプルを使う。共分散の対角値は再生表示用の仮値であり、推定精度の実測値ではない。
このbagはオフライン確認用。ライブのLiDARと時刻を合わせるには中央/ODOMとROSクロックの対応が必要。
