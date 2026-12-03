# mini PC で直動を比較する

既存の運転用チェックアウトとは別に、次の作業場所を作る。初回のみ実行する。

```sh
git fetch origin handoff/simsync-straight
git worktree add --detach ../simsync-straight FETCH_HEAD
cd ../simsync-straight
xdg-open simulation/workbench/straight/index.html
```

次回はこの作業場所で `git fetch origin handoff/simsync-straight`、続けて `git merge --ff-only FETCH_HEAD`。比較画面はブラウザだけで動く。Ubuntu のデスクトップ版は SimSync の上部にある「右壁基準の直動比較」から開く。

## 測定結果を読む

「実機の評価 JSON」には、mini PC の既存の `tools/linux/trajectory_evaluate.py` が出した schema_version 2 の JSON を選ぶ。普段の評価で壁の取付位置や保存原点を指定している場合は同じ引数を使う。往復の生ログから評価する例は次のとおり。出力名は未使用のものを指定する。

```sh
python3 tools/linux/trajectory_evaluate.py "$RUN/roundtrip.jsonl" --lidar "$RUN/lidar.jsonl" --output "$RUN/straight-evaluation.json"
```

実機試行とシム試行を選ぶ。初期シムは20 rpm、35 cm往復、45 cm往路で右壁1走査欠測、45 cm折返しで連続欠測停止、35 cm前方障害物停止の4件。距離・往路rpmの一致で差を表示する。復路速度、制御版、欠測の位置、壁・荷重条件は各試験計画で照合する。表は区間の完了状態を示し、欠測値は「—」。静止は評価器が決める末尾最大0.5秒の窓を使う。シムのF405位置はPhysX姿勢を量子化した観測で、車輪滑りによる推定誤差は含まない。

既存の Ubuntu シム環境で新しい走行を評価するには、`right_wall_straight.py` の1ケースのディレクトリを次の変換器へ渡す。親に `summary.json`、ケース内に `events.json`、`timeline.jsonl`、`lidar.jsonl` が必要。出力を「別のシム評価 JSON を追加」で選ぶ。

```sh
python3 simulation/workbench/evaluate_straight_sim.py "$CASE" --output "$CASE/evaluation.json"
```

## Ubuntu から SSH で終了済みログを回収する

mini PC で SSH サーバーを使い、Ubuntu 側の転送用公開鍵を mini PC のログインユーザーに登録する。Ubuntu 側で接続先を確認して初回登録し、以降は同じホスト名で回収する。

```sh
ssh-copy-id -i ~/.ssh/id_ed25519_simsync.pub "$MINIPC"
ssh -i ~/.ssh/id_ed25519_simsync -o BatchMode=yes "$MINIPC" hostname
python3 simulation/workbench/pull_straight.py "$MINIPC" "$REMOTE_RUN"
```

`MINIPC` はユーザー名@ホスト名またはSSH設定の別名。`REMOTE_RUN` は現地の終了済み試験フォルダの絶対パス。コマンドは SFTP で2件の生ログを取得し、終了イベントを確認して同じ直動評価器を実行する。表示された `evaluation.json` を実機欄で開く。保存先は Git 管理外の `.local/sim-real-lab/straight/`。同じ2ファイルの再取得は同じ保存先になる。現地で特殊な評価引数を使った場合は、現地で生成済みの評価 JSON を SFTP でそのまま回収する。

## シムの制御変更を実機に渡す

試験・レビューの一区切りごとに、改善した共通制御ソース、設定、ベースラインとの比較条件と成績を同じ引継ぎブランチへ commit・push する。夜間試験は集計して採用候補が変わった時点を一区切りとする。機体の書込み版は従来どおりリリース台帳で管理し、現地では試した build ID、基準版、同条件の評価結果を追記する。生ログは各端末の Git 外に保存する。

最初の候補は駆動ユニット G474RE 用 RC bench のステア応答設定。12月1日の Isaac Lab 集計で、50 Hz・前進300 rpmの平均ピーク横ずれは標準12.11 cm、候補2.48 cm。平均ピーク方位偏差は6.24°、1.23°。100 Hz・後退900/1200 rpmで平均横ずれが増え、エンジン間で順位が異なる条件もある。今回の35 cm・20 rpmの同梱シム記録は基準制御で取得した。候補の実機評価は、同じ低速計画を使う標準版との比較から始める。

```sh
cmake -S firmware -B firmware/build/simsync -DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi-gcc.cmake -DSIMSYNC_STEER_CANDIDATE=ON
cmake --build firmware/build/simsync --target drive_rc_g474.elf
```

候補設定はシムとビルドが同じ `steer_tune_response_2026-11-29.json` を読む。RCの準備時に舵の角度P、速度PI、制動FF・制動P、速度別のPを適用する。実機への引継ぎは `firmware/releases/drive-rc-simsync-steer-1/` の候補成果物とmanifestを使う。現地で対象基板、現在版、個体原点の退避を照合してから既存の基板別手順で検証する。書込み後の読戻し・駆動・採用は現地の試験記録で管理する。

デスクトップ版では「mini PC の終了済み試験フォルダ」にパスを入力し、「SSHで取得して比較」を押すと回収・評価・表示が続けて実行される。OpenSSH の接続名は既定で `simsync-minipc`。別の接続名や評価器の場所を使う端末は `.local/sim-real-lab/straight-ssh.json` に `{"host":"接続別名","evaluator_dir":"/評価器のチェックアウト/tools/linux"}` を保存する。ブラウザから直接 HTML を開いた場合は、保存済み評価 JSON を選ぶ。

Ubuntu シム機で基準記録を再生成する例（既設の Isaac 環境と接地 USD を使用）。

```sh
git fetch origin claude/drive-control-2026-11-16
cmake -S simulation/isaac_sim -B tmp/isaac-sim-control-build
cmake --build tmp/isaac-sim-control-build --target dsd_sim_control
"$HOME/isaacsim-env/bin/python" simulation/isaac_sim/right_wall_straight.py --case roundtrip_35cm --usd "$GROUNDED_USD" --output tmp/straight-baseline
python3 simulation/workbench/evaluate_straight_sim.py tmp/straight-baseline/roundtrip_35cm --output tmp/straight-baseline/35cm.json
```

実機で確認したフォルダ形式は `straight-drive.jsonl` と `straight-lidar.jsonl` の組。`roundtrip.jsonl` と `lidar.jsonl` の組も自動判別する。35 cm・20 rpmの実ログの帰着静止は前後 −1.52 mm、右壁からの横ずれ +0.20 mm。基準シムと現地では壁形状・静止待ち・横補正ゲインが異なる。

### 実測した右壁に合わせた往復

11月24日の35 cm往復に合わせるには、同じ試験の `plan.json` 、`straight-lidar.jsonl`、`straight-drive.jsonl` を用意する。Ubuntu シム機で、接地モデルと `dsd_sim_control` を使い、2回とも同じ引数で実行する。前方距離と停止条件は実ログを読む。現地の整列完了時に各輪が前方1度以内だったことを確認し、シムの舵を前向きで初期化する。

```bash
runner=simulation/isaac_sim/surveyed_straight.py
common=(--plan "$RUN/plan.json" --lidar-log "$RUN/straight-lidar.jsonl" --drive-log "$RUN/straight-drive.jsonl" --usd "$GROUNDED_USD")
"$HOME/isaacsim-env/bin/python" "$runner" "${common[@]}" --output tmp/straight-survey-stock
"$HOME/isaacsim-env/bin/python" "$runner" "${common[@]}" --profile simulation/isaac_sim/steer_tune_response_2026-11-29.json --output tmp/straight-survey-candidate
python3 simulation/workbench/evaluate_straight_sim.py tmp/straight-survey-stock/surveyed_stock --output tmp/straight-survey-stock/evaluation.json
python3 simulation/workbench/evaluate_straight_sim.py tmp/straight-survey-candidate/surveyed_candidate --output tmp/straight-survey-candidate/evaluation.json
```

位置ごとの右壁距離・法線角を補間し、その局所平面への光線交差を模擬スキャンにする。開始時の角度・ビーム数は実測メタデータから読む。基準・候補ともに同一の測量値と開始座標を使い、姿勢を量子化した模擬F405と壁フィットで共通評価器に通す。現地のセンサー雑音、取付の並進オフセット、床の滑りによるオドメトリ誤差は未同定。[4地点と走行中の比較](../../output/sim-review/surveyed-straight-35cm.html)

11月29日の低位置・反転CADは両方の試行に `--lowered-lidar` を追加し、新設計の接地USDを指定する。既設のUbuntu機では `--usd` を省くと各設計の既定USDを選ぶ。前方オフセット275 mm、反転したビーム順、前方180°、CAD−Y向きの走行に切り替わる。ケース名の末尾に `_lowered` が付く。壁と前方境界は水平面内のモデル。設計変更後に実測した走行は別の実機試行として比較する。

### 基板での適用範囲

| 対象 | この候補での作業 |
| --- | --- |
| 駆動 G474RE ID1・2・3 | 11/24往復ログの各 HELLO（0x401〜0x403）で3枚とも `dffe3202`。mini PC の `output/firmware/releases/drive-rc-0.1.0-dev.14` の build ID、BIN/HEX等の SHA256SUMS を照合済み。比較候補は `e24689a1`。mini PC に取得した候補のmanifestとBIN/HEXも照合済み。 |
| 中央基板・オドメトリ F405・LED | このステア変更の対象は駆動の局所制御。現在動いているビルド・設定を試験条件として記録する。 |
| mini PC・LiDAR | 取付TFと走査角の向きはセンサーを読む側で管理。低位置反転版の実測値は現地で確定する。 |

次の実機試験ではまず無励磁の HELLO で3枚の現在タグを確認。旧版の読戻しと個体別の原点・識別Flashを各基板に対応付け、実際に候補を採用する試験では3枚とも対象を個別確認して同じ候補版にそろえる。中央ホストの期待駆動タグも試験版に合わせる。書込み後の読戻し・無励磁の3枚同時通信・低速往復を順に記録する。11/24時点の実行タグと今回の成果物照合は、現在接続中の基板の読戻しとは別の記録である。

12月1日の判定では標準・候補の静止前後位置は旧条件でともに+3 mm、低位置反転版でともに+44 mm。低位置版は復路終端の+4 mmから静止まで約40 mm移動した。今回の低速条件から実機の候補版への更新は保留。次は制動中の輪速・電流と接地の照合を優先する。

### 12月1日の接地ログとSimを照合

どの試行も設定は20 rpm・片道0.35 m。11月24日の実機と対応するSimは同じ右壁プロファイルと横補正ゲインを使用。12月1日の実機はLiDAR低位置反転搭載後の測量が済んでいないため、プロファイルなしで発進した。

| 試行 | 結果 | F405またはSim姿勢由来の前後位置 | 相対方位 |
| --- | --- | ---: | ---: |
| 11/24 実機・標準 | 往復完走、帰着静止 | −1.52 mm | +0.087° |
| 11/24測量条件のSim・標準／ステア候補 | 両方完走、帰着静止 | +3／+3 mm | −0.020／0.000° |
| 低位置反転CADのSim・標準／ステア候補 | 両方完走、帰着静止 | +44／+44 mm | +0.061／+0.051° |
| 12/01 実機・標準 | 発進約1.5秒で方位ガード停止 | +53 mm（往路中断時） | −5.050°（右壁LiDARも−4.984°） |

12/01実機の帰着値は欠測。Simの標準・候補では低位置反転版の帰着が同じで、復路終了時+4 mmから静止まで両方とも約40 mm前方へ動いた。

実機は `straight_motion_requested` から0.5〜1.5秒の絶対値平均。ログに記録された駆動モード電流指令の単位はC620 raw。

| 駆動ID | 11/24 指令／実測 rpm | 12/01 指令／実測 rpm | 電流指令 11/24 → 12/01 |
| --- | ---: | ---: | ---: |
| 1 | 17.53／21.37 | 16.27／20.21 | 534 → 1267 |
| 2 | 18.83／21.74 | 20.18／8.76 | 479 → 2221 |
| 3 | 18.20／21.21 | 18.35／18.39 | 465 → 1423 |

Simの `timeline.jsonl` に `drive_mode_current_raw` を追加した。実機RC DIAGと同じく、各ユニットのモーター指令差を2で割って整数化した値。配列の順序は `wheel_rpm` および `module_targets` のユニット順。Simでは往路で最初に `command[0] > 0` になった時刻を基準にし、同じ0.5〜1.5秒窓で比較する。接地・制動を照合するときはゼロ速度指令に切り替わった時刻から静止までの位置、輪速、同電流指令も確認する。保存済みSimには輪別の電流指令がなく、新しい再実行が必要。

次の接地比較は標準版で3輪の追従と方位を確認し、同じ床・荷重・始点・計画で候補版を評価する。先にID2の輪速低下と全輪電流増加を切り分ける。候補版 `e24689a1` は成果物のチェックサム確認済み。実機書込み・検証は未実施。

## 12月2日以降の現地開始とログの受け渡し

mini PC の運転checkoutはそのまま使い、SimSync は別worktreeに取得する。初回は運転checkoutから次を実行する。

```bash
git fetch origin codex/simsync-straight-session
git worktree add --detach ../simsync-session FETCH_HEAD
```

開始前に現地の Codex が駆動3枚・F405の現在タグ、中央の無励磁と受信オーバーラン、LiDARの実受信と右壁位置を確認する。12月2日未明の駆動は 73b11c18、F405 は 6cdf7b4e。旧 .local/simsync/run.sh の期待タグ dffe3202 はこの駆動版と異なる。現地で計画・タグ照合を現在の構成に合わせ、20 rpm・35 cm条件と停止ガードを確認してから使う。

運転checkoutの端末で、PLAN は今回の計画、WALL_M と NORMAL_DEG は現地で測り直した値、LOG_ROOT はログ専用worktree内の試行保存先に設定する。ブラウザを閉じても実機は運転端末と手元の停止操作で管理する。

```bash
SESSION=../simsync-session/simulation/workbench/straight_session.py
python3 "$SESSION" start straight35 "$PLAN" "$WALL_M" "$NORMAL_DEG" --log-root "$LOG_ROOT"
```

開始は既設の現地ランナーによる無励磁チェック・LiDAR監視を経て、監視者が Options を操作する。○は遠隔停止、非常停止は本体で操作。終了後は現地で中央 idle・motor_en=0 を読戻す。ログの straight_end はランナーの終了理由を示す。無励磁の読戻しとは別に扱う。実機でのゲインや取付条件を変えた場合は試行メモに残す。

start は現地ランナーを1回呼び、保存された試行から生ログ・計画・起動条件を取り出し、圧縮保存と評価を行う。圧縮保存先にはログがそろえばガード停止の試行も残る。終了イベントが欠ける場合は評価を中断する。収集だけやり直すには運転checkoutから次を実行する。

```bash
python3 "$SESSION" finish "$RUN" --log-root "$LOG_ROOT" --evaluator-dir tools/linux
```

**Git**　ログ用worktreeで表示された新規試行ディレクトリだけを確認して add・commit・push。シム機で `git fetch origin` 後、SimSync の「右壁基準の直動比較」で参照（例 `origin/logs/2026-12-02-straight`）とコミット内の試行ディレクトリを指定する。走行ログ用ブランチを運転checkoutへマージする必要はない。

**SSH**　同じ画面の「SSHで取得して比較」に mini PC の終了済み試行ディレクトリを指定する。元の JSONL と圧縮アーカイブ両方に対応する。ブラウザの再読込みでも取得済みの評価を開ける。コマンドの場合は以下を使用する。

```bash
python3 simulation/workbench/pull_straight.py "$MINIPC" "$REMOTE_RUN"
python3 simulation/workbench/pull_straight.py --git "$LOG_REF" "$RUN_IN_COMMIT"
```

両経路は同一の評価器・既定引数を使う。取付TFや保存原点などの専用引数で現地評価した場合は、その評価 JSON を実機欄から開く。完走時は往路・折返し・復路・静止、ガード停止時は終了理由と取得できた区間を確認する。

本番前の回転方向確認と、12月2日に発生したID2逆回転の切り分けは[実機レビューの未解決懸念](../../docs/checklists/REVIEW_CHECKLIST.md)を参照。

### 足回り試験と反復比較（2026-12-03）

SimSync の「足回り試験」から、時間指定の8方向並進、左右その場旋回、右壁基準の前進往復を選ぶ。最初に「接続・機体の設定」で運転チェックアウト、機体構成、現在の駆動タグを登録する。mini PC 上で使う場合は SSH 接続名を空欄にする。設定・結果・個体識別情報はこの端末の Git 管理外の `.local/sim-real-lab/` に保存する。

- 時間指定は接地プロファイルを使用する。LiDARは記録用。現地で試験方向の空きを確認する。時間・速度・方向から移動量を検査し、現地のODOM監視と停止条件を通す。旋回は実測方位の120°ガードで指定時間より先に停止する場合がある。
- 距離指定は現地の監視付き `.local/simsync/run.sh` を使用する。実測の右壁距離・法線角、確認済みランナーの SHA-256（運転チェックアウトで `sha256sum .local/simsync/run.sh`）、ランナーが照合する駆動タグを登録する。現地のランナーは無励磁確認と Options 待ちを含む現行運転版を用いる。
- 走行ごとに画面から条件を送信し、現地で Options を操作する。○または非常停止で停止する。履歴から条件を読み戻すと、同条件の反復や1項目だけ変えた比較ができる。再起動や接続復旧で試験を再送しない。
- 時間指定で測輪生カウントを購読する mini PC 側の追加は `codex/simsync-ground-counts` の `4487cd9`。対応ランナーでは SimSync が有効にする。受信件数は「予測・ばらつき比較」で確認する。
- 走行前に Sim の出典と予測終端を入力すると、同じ出典の実測−予測を集計する。Xは開始時の前方、Yは左、方位は反時計回りが正。端末側の姿勢基準はF405。センサー件数と指令・応答の時刻も試行ごとに読める。
- 比較画面は、同じ計画・構成の完走試行から、終端変位、DIAG電流指令の3輪分担率、STATE受信間隔の散らばり、横ずれを集計する。シード付きJSONは一緒に観測した量を組にして再標本化する。物理モデルの摩擦係数やRL方策への適用には別途同定・検証が必要。
- 過去の接地試験は `python3 simulation/workbench/import_ground_history.py <取得済みGit参照> <走行ID> ...` で閲覧用に取り込める。取り込みは実機操作を行わず、元ログと観測の不足を保存する。複合プロファイルは再走行ボタンの対象外。

GUI、模擬ランナー、保存済み実機ログで検証。新しいGUIからの実機走行と測輪生カウントの現地受信は未確認。

### 開いたら「動きを予測する」から始める（2026-12-03）

1. 「前に進む」「その場で左に回る」など、試したい動きを選ぶ。速さや時間を変えるときだけ詳細を開く。「動きを予測する」で軌跡を確認する。
2. 初めて実機につなぐときは「接続設定へ進む」→「設定を探す」で、mini PCと記録済みの機体構成を確認して保存する。
3. 「実機で3回試す」を1回押す。毎回同じ場所・向きに機体を戻し、手元のOPTIONSを押して走行を開始する。前の走行の完了と無励磁が確認できた場合だけ、次の回の準備に進む。中止・切断・アプリ再起動後は自動再開しない。
4. 3回が終わると、予測と比べて長かったか短かったかなどを文章で表示する。往復は出発点へ戻ったときの位置を比較する。停止した試行は完走回数から除き、欠測した項目は比較可能な件数を示す。

このUbuntu機ではIsaac Sim／PhysXでCAD車体と車輪制御を使い、予測と実機に同じ試験計画を渡す。現地の床・LiDAR壁・通信の揺らぎには差がある。Isaac環境を持たない端末では簡易予測と明示する。過去の比較はその画面のURLから再表示できる。個別試験と履歴は「ほかの試験」または「詳しい試験履歴」から開く。

### 地図取りの試験版

現地試験用の `tools/linux/map_capture_session.sh` は、確認済みのLiDAR取付プロファイルと駆動ファームタグを受け取り、既存のCentral V2手動運転で収録する。Optionsで開始、○で終了。輪速上限は30 rpm。正面で静止したあと、左右に10〜15°ずつ向いて各1秒止まり、正面に戻して約50 cm進む。前方や側方に角や壁の端が見える地点を含める。収録中の旋回・並進は操作者が行う。終了時に無励磁を読戻し、○による正常終了が揃うと完了マーカーを保存する。

取付プロファイルは収録ディレクトリに複製する。項目は `id`、`mount_inverted`、`translation_xy_m`、`leveled_yaw_deg`。取付変更後は新しい版を記録する。この収録入口は水平化後のヨー0°用。ログは `.local/map-capture/` に置く。

`simulation/workbench/mapping_run.py` はデスクトップ側で1収録から候補点群を作る。F405で静止区間を選び、各視点で複数走査の中央値を使う。視点間の照合に使える形状と重なりがあれば姿勢を補正し、照合できなかった視点は候補地図への追加を保留する。過去の往復ログを再生する場合は、同じ走行について確認した取付プロファイルを指定する。候補は固定した上で別走行の床基準と照合してから評価に使う。

現在は収録スクリプトとオフライン処理まで。SimSyncの画面への接続、mini PCへの適用、実機の地図取得は未確認。
