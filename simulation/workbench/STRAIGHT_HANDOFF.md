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
