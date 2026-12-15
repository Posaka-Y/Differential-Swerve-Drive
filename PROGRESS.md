# Project progress

## 2026-12-15 Z軸の電源監視

mini PCで中央の動力OFFを確認し6秒間測定。電流表示の絶対値合計最大1.756 A。前回の異常値と報告断での停止要求は模擬確認のみ。[記録](firmware/PROGRESS.md#2026-12-15-z軸の電源監視と停止要求)

## 2026-12-15 Z軸の停止試験

試験版3b8a80c8とPC側の単発操作処理を無通電で検証。C模擬22件、PC関連22件。θ切離し後もZ・Rと足回りは共通給電。原因未特定の電流表示により実機は未操作。[試験条件と残件](firmware/PROGRESS.md#2026-12-15-z軸の無通電試験)

## 2026-12-15 Z軸の試験準備で作業中断

C610の周期通信中にZの受信2・返信18を再確認。Zの試験版はビルドのみ。実機は通常監視版のまま、励磁・回転・原点出しは未実施。PC終了前に中央のidle・motor_en=0を確認。外部給電の状態は中央から判定できない。[再開点](firmware/PROGRESS.md#2026-12-15-z軸試験版の作業中断)

## 2026-12-15 上半身のサーボとLED

θの動力試験は中断したまま。J601のサーボはリンクを外し、240パルスの小幅往復を2回実施。2回目に軸の往復と復帰を目視確認。J801は低輝度の信号を送ったがテープは発光せず。F405を監視版に戻した。[上半身試験記録](firmware/PROGRESS.md#2026-12-15-上半身j801の低輝度ledテープ試験)

## 2026-12-15 上半身のリミットとCANブート、動力試験中断

- 上半身のJ301とmini PC間は診断10/10一致。上半身のCANブートと監視版 `9010512e` を導入し、CAN再配信と全域一致を確認。リミット6点の押下High・解放Lowを確認し、θとRは設計上の端割当と逆だった。
- 当初はJ401のモーター応答0件。逆接修正後の全接続ではC610とDMに合う返信各545件。25.275 Aの表示で停止した。電流表示の異常とZ軸24 Vコネクタの発熱・短絡申告があり、再通電を保留。中央idle・motor_en=0を確認。走行と原点出しは未実施。後から独立電源でZのIDを受信2・返信18に設定し、再給電後も一致。Zを切るとθはLED消灯、J401にACKなし。θの設定は未変更。[実測値と次の確認](firmware/PROGRESS.md#2026-12-15-上半身f405のcan更新と動力試験中断)

## 2026-12-11 試験プロファイルの起動を短縮

- STATEと同じbootのHELLOで指定タグと一致する既知のPARAM非対応版は、上書きなしなら消去フレームを送らない。応答待ち中にHELLOが届けばその時点で再送を止める。未確認版は従来どおり消去応答とdigest照合が必要。現行タグ `a9ee42c4` の3基を模擬し、識別済みの条件でPARAM送信12→0件、模擬時刻976→1 msを確認。定常的な消去待ちは3基合計で約0.96秒短縮できる見込み。
- `run_profile.py manual_rc_600` のように同梱JSONを名前で指定できる。既存の同名ファイルと明示パスは従来どおり。ランナーは操舵原点設定を1回だけ読み、同じ内容から前進・旋回の姿勢を計算する。
- ホスト標準チェック、遅延HELLO・名前解決を含む対象68件、同梱3プロファイルの `--dry-run` が通過。実機接続・書込みなし。次はmini PCで既存駆動版を使った無励磁確認。

## 2026-12-11 試験プロファイルのレビュー修正

- 起動ログの `test_profile` でイベント識別子とプロファイル名の引数名が衝突していた。記録を修正し、モック接続のランナー起動で名前・SHA-256を確認。旧版のPARAM無応答は同じbootのHELLOで指定タグと一致する既知の版だけ許可し、対応版と未確認版では消去応答とdigest・上書き件数を必須にした。
- ランナー側の引数・モード組み合わせ検査とC++ブリッジの範囲検査を、通常起動の中央再起動前と `--dry-run` で共用。`--check` は設定で無励磁チェックが無効でも実行し、`--dry-run` との併用を拒否。復帰・始点整列の参照は `logio` で平文・zstd・gzipを読めるようにした。
- 駆動ホスト10件、中央ホスト9件、標準Python 187件、自己位置推定15件、Optuna 3件、レビュー対象30件が通過。Python全探索248件では250/300 rpmの姿勢フィードバック4サブケースが失敗し、修正前の `7eb6fea` で同じ誤差を再現した。実機接続・書込みは未実施。次はmini PCで既存駆動版を使った無励磁確認。

## 2026-12-11 試験プロファイル化（変数だけで実機試験を切替）とログのzstd圧縮

- **困ったこと:** 試験前の書換えに時間がかかっていた。駆動ゲインは`SIMSYNC_*`のビルド時定数で、1回変えるたびに再ビルド、リリース一式の作成、3基へのSWD書込み、記録が必要だった。C++ブリッジの制限（480 deg/s等）は`constexpr`、ランナーの値（手動ランプ400/800 rpm/s等）はコードに直書きで、パッチと起動`.sh`を試験ごとに作っていた。ログも大きく、u-frame 1走の`manual.jsonl`は7.75 MB・40k行。そのうち約半分はCANフレームのhex文字列だった。
- **やったこと:** `claude/trajectory-stack`と`codex/drive-rc-steer-ff-20261210`を作業ブランチ`claude/runtime-tuning-profiles`に統合し、12/11の手動速度ランプのパッチも取り込んだ。そのうえで次を追加した。
  - 試験プロファイル（`tools/linux/tuning.py`、`run_profile.py`、`profiles/`）。条件はJSON 1つで指定し、`--set`でその回だけ値を変えられる。
  - ブリッジの`rc_set_tuning()`。
  - 駆動G474の実行時PARAM（26項目、RAMのみ、セッション前だけ受理、digestで照合）。
  - zstdの直接書込み（`logio.py`）と、読み側9ツールの対応。
- **なぜこの方式か:** 中央V2はCAN IDを許可リストで中継する。新しいIDを使うと中央の書換えも必要になるため、PREPAREと同じID（0x410+id、32 byte）にflags語`PRM1`を入れて区別した。旧駆動イメージはこれを不正なPREPAREとして捨てるので、混在しても安全。値は範囲外なら丸めずに拒否する。運転開始ごとに全消去してから設定し直すため、古い値は持ち越されない。ログはJSON Linesのまま圧縮し、既存の解析と互換を保った。スキーマを変えるより影響が小さい。
- **どこまで確かめたか（実装・ホスト試験済み、ARMビルド・書込み・実機は未実施）:**
  - 駆動ファームのホスト試験10/10。配布中のSIMSYNC設定でビルドした`drive_rc_test`も通過した。
  - 中央とブリッジ9/9。Python 228件のうち落ちる4件（`test_pose_feedback`の320 rpm系）は、統合前の`claude/trajectory-stack`でも落ちる既存の失敗。
  - zstd圧縮は7.75 MB→0.75 MB、途中で切れたファイルも先頭から読めることを確認した。
- **次の作業:**
  1. mini PCでこのブランチを取得し、`pip install zstandard`、ブリッジ再ビルド、`scripts/check.sh`を行う。
  2. `run_profile.py profiles/manual_rc_600.json --check`で無励磁確認する（現行`a9ee42c4`のまま）。
  3. PARAM対応版（`0.1.0-dev.15-simsync.1`）をARMビルドし、リリースとして記録してから3基へ1回書き込む。
  4. `drive_gains_template.json`で無励磁のdigest照合を確認する。
  - 手順は[試験プロファイル](docs/software/TEST_PROFILES.md)。

## 2026-12-07 汎用・連続経路生成＆軌道追従の土台実装（オフラインシム・C++ `rc_targets` 検証済み）

- **やったこと:** `origin/claude/pose-feedback` をマージしてベースを揃えた上で、直線＋安全クランプ付き円弧フィレット・5次最小ジャーク方位補間・Forward-Backward 時間最適速度計画と 3 プリセット（`nonstop_box` / `box_spin` / `s_lane_change`）・C++ `rc_targets` 事前チェッカーを備えた `tools/linux/path_planner.py`、世界座標 FF＋P 補正・機体座標変換・終端収束ホールド・逸脱停止（`off` / `shadow` / `on`）を備えた `tools/linux/trajectory_follower.py` を新規実装し、`tools/linux/float_profile.py` と `tools/linux/canable_rc.py` にモンキーパッチなしで正規統合した（発着 `rest` 挟み込み・`--pose-fb` 連動・既存 `steps` のみプランの完全後方互換）。
- **現在の状態:** 単体試験・C++ `rc_targets` 結合試験（`test_path_planner.py` / `test_trajectory_follower.py` 計 11 件、`scripts/check.sh --no-arm`、C++ host CTest 9 件＋firmware host CTest 10 件、`test_float_profile.py`、`test_u_frame_routes.py`）が PASS。3 プリセットは `rc_targets` reject 0 で完走し、外乱あり運動学シムでは `mode='on'` が `mode='off'` に比べ帰着誤差を 51.9–65.7 mm → 4.8–4.9 mm へ改善。なお既存の `test_pose_feedback.py` の 250/300 rpm 高速4サブテストはマージ元 `origin/claude/pose-feedback`（`72640db`）時点から既存失敗（`BRAKE_STOP_LEAD_M=0.0015` / `BRAKE_CREEP_RPM=12.0` 調整に伴う既存シム誤差）。実機走行・mini PC 反映は未実施。
- **次の作業:** 生成プラン JSON を実機側（コの字枠の三面採点 `u_frame_score.py` 併用）で低速（`shadow` → `on`）から段階検証し、実測に応じて `kp_xy` / `kp_yaw` / 制約値を調整する。

## 2026-12-06 「一人ロボコン」の構想メモ

- ユーザー指定のタイトル「一人ロボコン」と、ハードはほぼ完成・上半身の実機動作はこれからという現在地を整理。英語副題案とシミュレーションの位置づけをGit対象外の `.local/articles/hitori-robocon.md` に残した。本文は構想段階。
- 大きなテーマの候補として、機構・加工・回路・制御の4つを構想メモに追加した。
- 国内外のロボット製作記を参考に、各テーマから代表例をひとつずつ選んで、機体全体と現在地を伝える公開前の初稿を同ファイルに作成した。加工はCADとNCデータを根拠に書き、加工時の経緯と掲載写真は次の推敲で確認する。
- 初回の下書き先にnoteを選び、本文貼り付け用のテキストをGit対象外の `.local/articles/hitori-robocon-note-body.txt` に用意した。ブラウザー接続を利用できず、note側での下書き保存は未実施。
- 公開先をnoteとHackaday.ioの2つに決めた。Hackaday.io向けに機体の概要、3輪差動ステア、自作基板、実機とSimの現在地を紹介する英語原稿 `.local/articles/hitori-robocon-hackaday.md` を用意した。ブラウザー接続を利用できず、両サービスでの投稿は未実施。

## 2026-12-06 開発の経緯を記事に向けて記録

- ユーザーの意向に合わせ、将来の技術記事に備えて節目ごとの試行錯誤・採用理由・検証範囲を残す方針を [開発ガイド](AGENTS.md) に追記した。
- 次の開発の節目から、通常の進捗記録に代表的な資料と試験条件を添える。記事の掲載先と構成は未定。

## 2026-12-04 実機不要の並列オフラインタスク統合（全5本完了: Track A〜D・SimSync斜行角）

- **SimSync 斜行角オフセット（`.ai/spec.md`）:** `motion_physx.py` / `motion_predict.py` / `motion/guided.js` 等に全輪共通の斜行角オフセット（`[-5.0, +5.0]°`）と往路横ずれ指標（`out_y_mm` / `out_max_abs_y_mm`）・相殺防止の採用判定を実装。モック単体テスト39件＋`guided.js` 構文チェック PASS（実 PhysX 走行・実機反映は未実施）。
- **Track A（上半身サプライ回収 04a/04b/05）:** `pickup_hold_trial.py` に `--speeds` スイープと単調性サマリー、`pickup_descent_gate.py`（新規）に 04b の同一世代線形内挿＋`predict_odom_pose` 結合と 05 の `DescentGate`（20 Hz カメラ × 100 Hz 制御の分離検査・LSQ 相対速度・10 種固定 reason・非ラッチ）を実装。`isaacsim-env` で単体テスト33件＋`py_compile` PASS（Isaac Sim 実スイープ・実機検証は未実施）。
- **Track B（第3トレンチ木枠直線照合）:** `tools/localization/timber_lines.py`・`test_timber_lines.py`・`eval_trench_lines.py` を新規追加し、`Localizer` 互換の 5 状態（`both`/`front_only`/`side_only`/`none`/`ambiguous`）直線照合を実装。単体テスト25件 PASS。合成208走査で「正面のみ」の X RMSE は 34.00→0.33 mm に改善、全条件では `GridMatcher` が3軸とも小（4ビーム間引き後の遠方点間隔 >30 mm が主因）。単一走査の合成評価まで、閉ループ・実測点群は未評価。
- **Track C（開幕4球余裕照合・Red11短縮・開幕→第3トレンチ接続）:** `simulation/isaac_sim/opening_to_trench_chain.py`・`test_opening_to_trench.py`・`fixtures/opening_complete_snapshot.json`・`opening_four_ball_plan_red11_short.json` を追加し、6テスト PASS。
  - 投入余裕の3指標分離で、Z垂れは高さ余裕 5.35〜5.39 mm に対し 5 mm パディング付き CAD 照合は 0.39〜0.43 mm で先に失敗、水平角度限界の最短は Red09 の −1.980° と判明。
  - Red11 短縮プランは往路 0.937 m・復路 0.836 m（計 185.8 mm 短縮）で128区間 CAD 通過（統合 PhysX は未実施）。
  - 開幕完了姿勢から第3トレンチ後ろ向き進入は起点 0 m / 0 rad 連続で `ready`・6.569 s・`approach_clear` 通過（初期舵角 `[-90]*3` 仮定、接触未検証）。
- **全周マップ収録用の「低速 1 回転旋回＋直進往復」複合プラン（`motion="map_sweep"`）:** `simulation/workbench/ground_session.py` / `motion_predict.py` / `motion_physx.py` / `motion_jobs.py` に 360° 固定 1 回転旋回（`spin_rpm` 既定 30・24〜40 rpm）→ `rest` → `steer(0°)` → 往路 `drive` → 折返し 360° 旋回 → `steer(0°)` → 復路 `drive` の 10 ステップ複合プランと、`motion_physx.timed()` の `spin`→`steer`/`drive` 切替修正（既存 `spin → rest` 挙動不変）を実装。`test_ground_session.py` 4件＋`test_motion_*.py` 42件 PASS。実機実行前の mini PC 側 `float_profile.py` 確認項目（`max_yaw_deg=180` 受理・展開前 yaw 判定有無・`spin`→`steer`→`drive` 切替等）を `.ai/map-sweep-result.md` へ整理（Isaac Sim 実走・実機走行は未実施）。
- **固定点群地図ツール（`tools/localization/scan_map.py` 1D＋2D 全周マッピング拡張）:** 確認済み取付 4 項目照合・独立 `roundtrip.jsonl` パーサ（`received_monotonic_s` 必須）・ビーム別 deskew（`off`/`forward`/`reverse`）・ICP キーフレーム補正・`.npz`+`.json` 保存に加え、2D 自由移動/旋回マッピング（`--mode free`, `schema_version: 2`）・複数 run 合体（`--extra-run`）・`--initial-pose`・PNG 可視化（`plot`）を実装。`isaacsim-env` で単体テスト40件（合成 4 m×3 m 部屋での 360° 旋回・180°/±90° 発進照合・2 run 合体・PNG 出力含む）全件 PASS。既存 12/03 120 rpm・3 m 実ログの Run 1→Run 2 照合では `free` 地図で 877/877 走査採用・残差中央値 6.906 mm（`linear` 10.951 mm・棄却15件）。旋回地点を含む実地図では `--tile-max-keyframes 24` 推奨。実機での 360° 旋回収録は未実施。
- **Codex ファイルキュー・ブリッジ（`tools/codex_bridge.py`）:** ホスト側ワーカーと `.ai/bridge/` キューで `codex exec`/`resume` を並列連携するツールと単体テスト3件（PASS）を追加。なおホスト Ubuntu 24.04 の `kernel.apparmor_restrict_unprivileged_userns = 1` により非対話 `codex exec` の `bwrap` が拒否される要因を確認（AppArmor 設定は保留）。
- **Track D（`host-usb/1` DualSense アダプター＋中央 `OperationController` テスト）:** `tools/usb/host_usb_v1.py`・`dualsense_adapter.py`・`test_host_usb_v1.py`（33テスト PASS）および `central_firmware/tests/operation_controller_test.cpp`（14関数・280チェック＋変異試験13種全検出）を実装。`operation_controller.cpp` に安全契約違反バグなし。既存 `firmware/src/protocol/drive_can.c:115,117` の `-Werror=sign-compare` に `(uint32_t)` キャストを追加し、`central_firmware` の host CMake ビルドと `ctest`（`swerve_coordinator_test` / `operation_controller_test` / `drive_can_test`）3/3 全件 PASS を確認。

## 2026-11-30 開幕4球のPhysX統合試験

- Red11の遠回りを再確認。現行の回収姿勢へ直行するとCAD包絡がRed11とRed12に重なり、保持後の直帰でもRed12に重なる。Red10投入姿勢からの直接回収は逆運動学上R約345 mmでシム上限305 mmを超える。現行は往復各0.980 m。同じ停車姿勢で既存の短縮候補は往路0.937 m・復路0.836 mが退避後の実ログ位置でCAD照合を通過。候補の11区間は統合PhysX未実施。
- 2 ms刻みの同一ステージでRed01〜03・05〜07を退避し、04の南側を回り込んで04→09→10→11を連続収納。Red08・12〜15の記録上の最大移動はすべて0 mm。足回り95区間とアーム24区間のCAD照合を通過し、最後のアーム退避時も4球を確認した。
- 退避は箱形車体の接触、後半は計画軌道・吸着中の球追従・解放後の物理接触で検証。曲線経路は09の静止判定が12秒以内に成立せず、通し試験には確認済みの区分直線経路を採用した。[動画・試験結果](output/sim-review/README.md#開幕4球のphysx統合試験2026-11-30)
- 区分直線の2回で全4球を収納し、位置ログのSHA-256が一致。既存のシム用Pythonテスト18件と上半身のホスト経路試験も通過した。
- 次は、足回りとアームの実機追従を入れて、かご縁で約5.4 mmだった投入の余裕を照合する。

## 2026-11-30 作業候補とオフライン検証

- Isaac Sim用のPython環境で自己位置推定・球検出14件とF405ログ解析32件がPASS。夜間直進試験とレビューの次回タイマーは12月1日00:00・00:05 JST。
- 開幕4球は、押し出し後の配置を使った足回り経路の幾何確認まで。次は同一PhysXステージで、確定順の回収・投入を接触込みで検証する。自己位置推定の実機側はLiDAR取付変換とF405との時刻対応の確認が次の作業。

## 2026-11-29 LiDAR＋F405の自己位置推定

- F405の連続オドメトリを予測に使い、LiDARと既知地図の照合で `map_T_odom` を更新する共通coreを追加。F405 CAN v2のデコード結果とROS LaserScanをSI入力へ変換するアダプターを作成。走査中の動き、平行壁、遅着・欠測・F405の世代変更をテストした。
- 既存PhysX往復ログ2,366姿勢で、模擬F405のドリフトとスキャンの60 ms遅延を入れて比較。944スキャン採用、位置RMSE 61.8→0.44 mm、yaw RMSE 1.91→0.014°。地図と走査生成が同一なので、実機精度とは区別する。
- 次は実機のLiDAR取付変換とF405–LiDARの時計対応を確認し、両センサーの同期ログで同じcoreを検証する。[入出力と暫定条件](docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md#lidarとf405を使う自己位置推定の試作2026-11-29)

## 2026-11-26 30 mm EDFのボール吸着確認

- 24 Vの6ステップで30,000 rpm指令時のボール吸着を確認した。35,000 rpm指令でも終盤の推定平均34,978 rpmに到達した。[吸着・高速6ステップ試験記録](docs/testing/QF1611_SUCTION_BENCH_2026-11-26.md)
- 30,000 rpmの再運転では基板過熱保護が作動した。残りはFOCでの吸着再現、CANファームの実機確認、繰り返し時の熱評価。
- 外部冷却を追加した6ステップ試験では40,000 rpm指令で終盤の推定平均40,117 rpm、基板最高41 ℃。再運転でも吸着は良好だった。ESC基板に風を当てる導風ガイドを検討する。

## 2026-11-23 機体中心とLiDARのTF資料

- 2026-10-28の全体URDFから操舵軸3点のXY平均を求め、機体中心と `base_link` の関係を[TF資料](docs/control/ROBOT_TRANSFORMS.md)に記録した。
- ユーザー確認のLiDAR下降量14 mmと筐体底面地上高25 mmを反映した。旧CAD原点を筐体底面とする設計値は地上約24.8 mm。
- 次は移設後のスキャンフレームのXYと向きを確認し、固定TFを設定する。

## 2026-11-18 600mm定規の簡易確認・治具評価の区切り（最新）

- 手動定規試験は配線長の都合で1m→600mmへ変更。ユーザー申告は「測定はかなり雑」。開始/到達のメッセージ時点をそのまま差し引くと到達後の動きが混在したため、移動前3〜6秒と移動後15〜21秒の低速/停止区間の中央値を事後比較した。到達後の具体的操作・物理基準との同時性は未確認で、正式校正に使わない。
- 暫定値: 左J6=610.04mm、右J5=609.74mm、推定前進609.64mm（600mmに対し+9.64mm/+1.61%）、横15.90mm、yaw変化+.968deg。左右輪差約.30mm。距離換算が概ね合う単発の簡易確認として保存し、+1.6%をセンサー固有尺度誤差と断定しない。公開要約`published/results/ruler-600mm-informal.json`、原本`raw/ruler-600mm-01/`（Git外）。以前の273mmはメッセージ時点までの後続動作を含む値で、600mm直進の評価値として採用しない。
- **今回の判断:** スイング治具と粗い定規確認で初期評価は区切る。現場での取付寸法探索・専用直線治具の新設を次工程の条件にしない。バネ/名目輪尺度は据え置き、測定に合わせた係数を焼き込まない。実験済み版dev.8/config5/4d284207を維持。
- **次のMVP:** URDF付きモニター（F405poseで機体、rawcountで輪回転、輪のみ/融合比較、時刻/validity/欠測表示、ログ再生）と中央G474の出力禁止受信。サス上下変位は未計測なので実際の跳ねの再現アニメとはしない。中央受信はboot/frame/config/連番/age/invalid処理まで確認してから位置制御へ接続。URDF/中央受信の実装は未着手。
- 正式な直進/斜行/旋回・繰返し・長距離ドリフトは実車が動く段階で走行試験と兼ねる。自由走行25mm目標は未検証。今回のドキュメント更新でファーム/実機操作なし。

## 2026-11-18 実験済みファーム・選定証跡をGit公開

- ユーザー依頼でF405 dev.8/config5/4d284207のソース・portable HEX/BIN・CAN仕様・受信表示・実験/解析ツールをコミット対象に選定。CURRENTのodometry参照を更新。画像は実験済み元バイトを保持しSHA256照合、ELF/MAP/Flash退避/個体原点は公開しない。
- 選定12系列の672ファイルをpublished/selected-logs.zipへ（約14.2MB）、実CAN区間をcan-evidence.zipへ（約4.9MB）。records.bin/CSVは元バイト同一、JSONから個体ST-Link IDを除き私有パスを相対化、元/公開hashをmanifestに記録。全元ログはローカルrawに保持。取付/未接続失敗系列は除外、r90g3固定bias driftは原因比較の診断として残す。
- 新規展開先でr45c1の実CAN比較を再実行し、全trial/static指標が公開集計と一致。ARM全build PASS、Python45test PASS。実機制御ツールはST-Link serialを--serial/環境変数入力へ変更し個体IDを固定しない。
- 治具での取り付け探索はここで区切り、バネ/尺度補正は据え置く。今後は中央G474受信・URDFモニター・実車並進評価へ進む。ユーザーが手動1m定規試験を開始予定、raw/ruler-1m-01/start.jsonに受信基準を保存済み。物理開始との同時性未確認、終点合図未受領で、本公開の精度結果には算入しない。モーター操作なし。

## 2026-11-18 0°通過の連続90°スイングr45c1完了（最新）

- user指定で原点停止を廃止し、低速で−45°へ→−45↔＋45を4横断→低速原点復帰。端で滑らかに減速反転、0°と端のdwellなし。profile continuous-sweep追加、旧profile維持。1.25rad/s/4rad/s²の定速区間は1横断約0.766s（約38点@50Hz）。native32tests PASS。manifest`config/experiment-conditions-continuous45-config5.json`。
- r45c1はS0(20s)、QC0.5rad/s1、C10 1rad/s3、C125 1.25rad/s3、S1(30s)すべて完了。RAM全missed0。F405はdev.8/4d284207/config5のまま、今回Flash変更なし。最終`raw/motor-home-r45c1final/stop-readback.json`原点誤差0deg、OFF/current0A/gain30/5/.02、回転ジョブ終了。
- 実配信融合pose対motor角のyawRMS平均:1rad/s融合.538deg/輪1.190deg、1.25rad/s融合.643deg/輪1.059deg。仮定治具軌跡に対する位置RMS平均14.74mm→22.56mm（1.25の各試行17.08..25.91mm）。時間合わせ/名目geometry条件付きで自由走行25mm目標達成の証明ではない。繰返し距離と時間が旧profileより長いので、前結果との差を速度だけの効果にしない。結果`processed/live-r45c1-final/`、集計`processed/continuous45-result-summary.json`。
- 高速域（gyro速度>指令80%）の100ms窓は1rad/s163窓/1.25rad/s121窓。全3輪とも予測の75%未満応答0。上下方向の11sampleSG差分RMS平均は約1.32→1.70m/s²（約28%増）。50Hzの帯域/alias/剛体加速度/tilt混在を明記し、浮きなしの証明にはしない。目視「目立つ跳ねなし」は直前r45h1でのuser回答、r45c1の直接観察報告とは混同しない。バネ交換を裏付ける証拠は現状不足。詳細`processed/contact-r45c1-fast-final/`。
- S1約30s yaw変化+.009deg、位置変化0/全輪count0。残りは輪尺度/配置/横輪応答と50Hzgyro位相の切分け。いきなりバネや輪係数を変更せず、定速/加減速/反転別残差、往復による系統誤差を評価する。GUIログ`.local/firmware/can-view/gyro-config5-live-01/`は稼働継続。
- ユーザーのURDF状態推定アニメ案を今後候補として記録: CANposeで機体、rawcountsで輪回転、wheel/gyro/RS02比較とvalidityを表示。サス上下は未計測なので実変位アニメとはしない。今回の実験評価を先行、URDF実装は未着手。

## 2026-11-18 高速試験範囲を±45°へ縮小（最新指定）

ユーザー「左右45°じゃたりん？ あんま配線に無理させたくない」により、次の高速試験は±45°を採用し、±60°高速案を撤回。1.25rad/s・4rad/s²は到達可能、定速約0.137s/約7点@50Hz。1.5rad/sは同じ加速度では到達不可（理想上限sqrt2 rad/s）。定常振動の十分な検証とはせず、反復してカウント不足/gyro・motor残差/目視を比較。計画processed/high-speed45-plan.json。今回モーター操作なし、前回clearance60終了時OFF0A。cascadeの新stage/guard実装と検証は未実施。

## 2026-11-18 r90g4全16動作完了・config5配備・±60°低速確認完了（最優先）

- **現F405: odom-swing-0.1.0-dev.8 / 4d284207 / config5。** 受理済みbias平均履歴を動作またぎで保持（未完了静止窓のみ破棄）。Kahan積算、HEALTH bit契約、atomic IMU反映、gyro飽和fault、静止yaw保持・窓bias更新・rawCANは維持。Flash16096B/16KiB、-Os/-flto。native自己test/遠方積算/100s静止温度ランプ後低速解除/長静止→動作→短停止のbias履歴/28ログreplay/ARM build PASS。実機boot56/selftest0/fusionfault0、画像一致・sector1..10不変。証拠`.local/firmware/tests/odom-gyro-config5-2026-11-18/`、個体現版`.local/firmware/deployments/odom-gyro-config5-2026-11-18/current.json`。CAN6stream受信、10秒smokeはqualitygap2/assembly2（MCUdrop0）ありstrict無欠落とはしない。portable CURRENT未変更。
- **config4/dev.7 r90g4は16動作＋S0/S1完了。** Q1、B0.2/F1 0.3/H05 0.5/H075 0.75/H10 1.0rad/s各3。RAM全missed0。実CAN pose対motor角の平均RMS(deg)は融合/wheel: .2=.461/.519、.3=.333/.683、.5=.183/.605、.75=.344/.406、1.0=.290/.385。条件付き位置RMSは速度別1.62..4.29mmで自由走行精度の証明ではない。信号時刻合わせ、50Hz ZOH/alias、少数CANgapが残る。最終解析`processed/live-r90g4-final/`、`yaw-comparison.png`。S0 drift−.003deg/60s、position0。config3旧値−.61deg/60sから改善。元bias履歴resetの弱点はconfig5で修正したため版間の結果を混同しない。
- Claude再確認でA1/A2/B3/B4/C3の修正を確認、C1追加指摘に基づきconfig5履歴保持。詳細`processed/claude-gyro-config3-review-20261118.md`とdisposition。実機/ARMbuildはClaudeに禁止、source/集計だけレビュー。A3=50Hz取得の遅れ/aliasは未解決。
- ユーザーが1rad/s超でのオムニ跳ねとバネ変更を検討。まず速度/加速度を切分ける方針。±25degでは1.25rad/sに約6rad/s2必要なので、±60degなら同じ4rad/s2で1.25rad/s定速約.347秒を確保できる。`processed/clearance60-speed-plan.json`は計画のみ。輪接地不良をカウント不足・motor/gyro残差・IMU振動・目視で比較し、ログだけで浮き断定/即バネ変更しない。50Hzで高周波接触振動を完全評価できない。
- **ユーザー明示「一旦低速でその範囲をみたい」→±60°低速確認を実行済み。** config5 r90g5はS0取得後STOPでQ1前に終了（残り未実施、全RAM回収）。`robstride_swing.py --clearance-scan`を追加し、savedzero/CSP/最大60deg/guard62deg/速度<=.1/加速度<=.1/current<=2A/最長180sに限定、通常30deg capは維持。今回は1.5A/.1rad/s、0→+60→0→−60→0、約86秒。CANとmotor記録、RAM単一captureの範囲外であることを明記。結果`raw/motor-clearance60-01/`と`processed/clearance60-result.json`。sequence完走、最終原点−.031187deg、OFF/current0A/gain30/5/.02確認。回転ジョブなし。
- **次の入力待ち:** user目視の接触/配線/接地確認をasync質問済み。回答前に高速±60degへ進まない。問題なしならまず1.25rad/s/4rad/s2の新stage/controller guard/manifestを設計・テストし、低速広角→1.0比較→1.25少数から段階取得。既存cascadeは25deg/1.0rad/sまでなので上限だけ無条件変更しない。現在GUIログ`.local/firmware/can-view/gyro-config5-live-01/`（通常整数raw10Hz）、STOPはclearance preflightへ退避済み、物理モーターOFF。腕/機体左右は既存記録、治具数値座標の符号不整合はconditionalのまま。

## 2026-11-18 config4/dev.7配備・段階試験r90g4実行中（最新）

- 現F405は**odom-swing-0.1.0-dev.7 / 48f546bc / config4**。静止輪情報でyaw保持＋bias更新、複数静止窓平均（最大15）、Kahan pose積算、HEALTH bit契約修正、IMU全値検証後反映、gyro raw飽和faultを追加。センサーtarget-Os/-flto、Flash16104B/16KiB。Cテスト（遠方積算・100s静止温度ランプ後低速解除含む）・28動作replay・ARM build PASS。現在buildを変更するとRAM fetch guardが変わるので**試験中にARMビルドしない**。
- 旧config3全Flash退避、新画像読戻し一致、sector1..10不変、boot55/selftest0/fusionready/fault0。証拠`.local/firmware/tests/odom-gyro-config4-2026-11-18/`、個体現版`.local/firmware/deployments/odom-gyro-config4-2026-11-18/current.json`。portable CURRENTは未変更。rawkind7を含む生値CAN保持。
- 静止60sで配信x/y/yaw全range0。通常raw10Hzの10sで6stream gap/CRC0。診断raw50Hz60sは組立失効7/posegap3があり無欠落とはしない。MCUdrop/fault/rejected0。動作GUIは通常raw10Hzで`.local/firmware/can-view/gyro-config4-live-01/`へ保存。
- ユーザー再開指示に基づきSTOPをpreflight-r90g4へ退避。manifest`config/experiment-conditions-angle90-gyro-config4-20261118.json`でS0/Q1/B3/F1(0.3)3/H05(0.5)3/H075(0.75)3/H10(1.0)3/S1を実行中。session50730。現時点S0/Q1/B3完了、F1に進行。S0全輪count0、yaw−0.003deg/60s、位置変化0。途中結果`processed/live-r90g4-baseline-01/`はF405実配信poseと実測motor比較（信号時刻合わせ、未校正geometry条件付き）。B融合yawRMS0.41..0.55deg、wheel0.48..0.55deg。CAN少数gapは記録し、RAM生ログ別保持。
- Claude指摘対応`processed/claude-review-disposition-20261118.md`。限定再レビューをTandem `local:swing-review-20261118`へ送信、cursor2387006（その後pollのcursorを優先）。READ-ONLY、実機/ARMbuild禁止。50Hz gyroのZOH遅れ/aliasは未解決として速度試験で評価。次は全試験完了→OFF/帰零確認→`analysis/evaluate_live_fusion.py`で最終比較→HANDOFF更新。処理中の停止指示が来たらraw/STOP_REQUESTEDを作り回収/OFF確認。

## 2026-11-18 F405融合config3実機化／静止ドリフト対策config4は書込み前（最優先）

- ユーザー確定: 機体状態推定はF405内→CAN、中央G474制御、miniPC表示/外部定位。生値配信を保持。左J6/右J5は機体を真上から前方に向いた定義。治具の元数値座標は符号不整合があり位置比較はconditional。
- **配備中は odom-swing-0.1.0-dev.5 / e734a566 / config3。** gyro yaw causal ZOH＋輪並進を1kHz、同じyawをJ4補正/SE2へ使用。bias確定前invalid、gyro age>50ms等でfaultラッチ。rawcount50Hz、未補正SI IMU50Hz、整数raw kind7/0x364は通常10Hz/OD2 flags3で診断50Hz。時刻/boot/config/連番/CRCを維持。通常帯域計画48.8%、診断56.48%。Flash16364B/16KiB。実機selftest0/fusion ready/fault0、画像一致・sector1..10保持、CAN6種類の通常/診断10秒各gap/CRC0。証拠`.local/firmware/tests/odom-gyro-config3-2026-11-18/`。dev.4のNOCP(main prologue vpush)はstartupでFPUをCより先に有効化してdev.5で修正、失敗ログも保持。
- r90g3: 新FWでS0/Q1/B3完走、F1-01はソフトウェア診断STOPで中断、残りF1/H05/H075/H10/S1未実施。全raw回収。最終`raw/motor-r90g3-F1-01/stop-readback.json`: mode0/current0A、原点−5.057964deg、gain30/5/.02。帰零なし。STOP_REQUESTED維持、matrix終了。
- **ユーザーが静止ドリフトを指摘。** S0は全輪count変化0なのに60秒でyaw−0.61deg/位置約2.1mm。固定bias .412014deg/s対し実測静止平均 .402100deg/s。`processed/drift-r90g3-S0.json`。wheel yawは診断比較のみでgyroへ戻していなかった。輪尺度未校正なので動作中の固定blendは採用せず、静止輪情報をbias/ZARUへ使用する修正を作成。
- **未配備候補 odom-swing-0.1.0-dev.6 / 608bcf7f / config4。** 100sample非重複の静止窓で連続bias更新、取得後はgyro-bias差0.2deg/s超の窓を拒否。静止成立中はyaw増分0をJ4補正にも使用。候補原点から各輪±2count超で1kHz静止解除。quality bit4=静止、diag46も表示、stationary_samplesは窓内0..99。全輪滑りの極低速回転との識別は外部基準なしでは不可能。yawを過去値へ戻す処理なし。センサーtargetだけ-Osへ変更してbuild hashに記録、Flash16320B/16KiB・RAM110200B/128KiB。native自己test、analytic twist、100秒thermal bias rampで静止yaw/位置0＋続く.01rad/s解除、28ログreplay、ARM all build、host codec6/experiment30test PASS。候補`output/firmware/releases/odom-swing-0.1.0-dev.6/`。**まだ書込み/実機検証なし。**
- GUI sourceは推定/補正gyro/独立wheel-only100msの3曲線へ更新したが、稼働中GUIは旧版。稼働記録`.local/firmware/can-view/gyro-config3-live-01/`、PID10540 parent（child未再確認）、CUA window16979104。最後のCUA呼出しは『physical Escapeでuser停止、同turnでCUA続行禁止』を返した。画面を閉じる処理は未実施。モーターは上記OFFのまま。再開時は実機状態/プロセス/STOPを確認し、旧liveを保存終了→配備版Flash退避→config4の対象/画像照合・書込み・自己test/CAN/静止ドリフト→新tagでS0/Q1/B3/F1/H05/H075/H10/S1を実行。manifest`config/experiment-conditions-angle90-gyro-config3-20261118.json`はe734a566指定なので**config4用に別版を作成しbuild guard更新が必要**。matrixはrequired_sensor_buildを動作前と各fetch後に照合する実装を追加済み。
- Claude独立レビューはユーザー明示依頼によりTandem既存session `local:swing-review-20261118`へ送信済み。READ-ONLY/source変更/ARM build/実機操作禁止、報告だけ`processed/claude-gyro-config3-review-20261118.md`へ許可。config4変更も追加通知済み。最後のcursor2090994、最後の確認では処理中。ポーリングは空text＋cursor、依頼を再送しない。生ログをAIへ読ませずソース/集計だけ指定。実機操作とレビューは分離。

> **Claude報告到着（19:55）:** `processed/claude-gyro-config3-review-20261118.md`を読取確認。原点付近の低速スイングを止める致命傷なし。一方、中央位置制御前に(1)float32の1kHz pose積算で遠方/累積yawの低速誤差、(2)HEALTHのstatus/error bitがDATA_MODELのencoder/IMU意味と不整合、を修正すべき。ほか50Hz ZOH/alias、IMU失敗時の部分バッファ、gyro飽和、bias窓更新のノイズを指摘。config4の静止ZARUと同じyawのJ4補正、viewer輪比較は妥当と評価。**config4書込み前にレビュー指摘の重要項目を照合・修正する。** C4の「初回bias確定後さらに2秒必要」は実装と一致するか要再確認（現コードはbias確定とstationary_validを同時セット）。

## 2026-11-18 J5復帰・90°r90d完了／機体左右をユーザー確認（最優先）

- **ユーザー明示定義:** 機体を真上から見て前方を向くと左=J6、右=J5。正本`docs/control/ODOMETRY_GEOMETRY.md`と確定事項へ追記。治具の内外とは別定義。r90d-Q1のcount幅J5=2887/J6=1720から観測上は右J5が外側、左J6が内側。前の90°治具記録の内外/向きが逆だった可能性があり、元の数値座標の実測確認は未了。
- **再取得完了:** ユーザーの手離し・再開OK後、r90dでS0 60s/Q1±5°/B±25°3回/S1 60s。全motion完走、全capture missed0。S0/S1のcount幅は1/1/0と1/0/0。BのJ5幅14803〜14811、J6幅8727〜8737で全3輪応答あり。100ms診断のB活動279窓で各輪低応答0（低応答の定義は期待比25%未満、精度校正の合格ではない）。
- **条件付き比較:** 新geometry`config/fixture-geometry-angle90-response-frame-20261118.json`はQ1から離散的な内外/向きを推定した別版、寸法100/380/220mmはfitせず維持。raw/batchの元geometryは改変しない。B3を固定モデルで評価し、yaw RMS平均はwheel-only0.4969deg、gyro角＋輪並進0.3457deg。条件付き位置RMSは2.033→1.292mm。各輪の換算角RMS平均J5約0.178deg/J6約0.297deg。自由走行25mm精度の証明ではなく、同期も信号合わせに依存。結果`processed/angle90-r90d-conditional-v1/results.json`、図`B-comparison.png`、再現`analysis/evaluate_angle90.py`。元配置のBで選択したモデル/尺度は凍結、新90°データでfitしない。
- **終了状態:** 正常終了後に保存原点へ帰零、最終誤差−0.002838deg、DISABLE mode0/current0A、gain30/5/.02復元。根拠`raw/motor-home-r90dfinal/stop-readback.json`。回転ジョブ終了。F405は4f4de930/config2、wheel-onlyのまま、今回Flash変更なし。r90a/b/cは診断専用として除外フラグを維持。
- **次:** 治具数値座標の向きを照合し、gyro角＋輪並進を第一候補に融合設計を具体化。固定blendが常に良いとは扱わず、静止bias/欠測/再起動/qualityと姿勢・横輪レバー補正を一貫して扱う。中央G474移植・位置閉ループは未実装。

## 2026-11-18 90°再試験・J5接続をCANで確認（最新）

- r90aはオムニ取付ミス、r90bはJ5未接続（ユーザー確認）で診断専用。各batchにevaluation-status.jsonを保存し、融合replayで正常評価への混入を拒否。r90bはQ1/B3を完走、J5全動作count変化0。固定モデルreplay結果は診断専用で、補正やファームへ反映なし。
- 接続済みとの申告後のr90cはS0/Q1/B-01完了、Q1でJ4=805/J5=1/J6=1760countの幅。J5がなお無応答だったため追加動作を停止。B-02はSTOPを検出しmotor出力開始前に拒否、MCU71点/missed0を保存。motorディレクトリ未作成によりbatch最後のverifyが失敗したが、別stop-r90c-j5-no-responseでDISABLE mode0/0A、原点−1.032007deg、gain30/5/.02を確認。帰零なし、ジョブ終了、STOPラッチ。
- その後ユーザー「きたっぽい」。既存CAN viewer decoded.jsonlで直近約2秒/100sample、J5count幅11411、最新age0.125秒を確認。J5通信復帰は確認できたが接地/正しい輪対応/幾何の合格ではない。J6実測投影は想定−380mmに対し約+224mmで、取付方向/輪対応は未確定。手回し後の手離し・再開確認待ち。
- r90c初期静止はJ4/J5/J6count幅6/1/4で厳密静止条件を満たさず、融合biasには使用しない。r90bは1/0/0で、解析に明示--static-count-range-limit 2を追加（既定0、配備FWの2count上限に合わせる）。gyroに応じた区間選別はしない。既存replay4test PASS。FWは4f4de930/config2・wheel-onlyのまま、Flash変更なし。
- CAN BODY viewerはPID38284/55672の稼働を今回ライブ確認。前の「viewerなし」は誤った状態記述として本節で訂正。次は完全な接続/手離し後、新tagで静止と低速を再取得して3輪応答・幾何を確認。融合ファーム化はその後。

## 2026-11-18 90°試験・オムニ取付ミス申告で明示停止（最優先）

- ユーザーの「一回とめて」によりr90a-B-02を中断。DISABLE読戻しmode0/current0 A、保存原点から−22.638924deg、gain30/5/.02復元。自動帰零なし。STOP_REQUESTED維持、試験プロセス終了確認。停止根拠`experiments/2026-11-19_swing/raw/motor-r90a-B-02/stop-readback.json`。
- r90aはS0/Q1/B-01完了、B-02中断（センサー726点/missed0）、残条件未実施。全て取り付け修正前の診断記録として保持し、正常取付の評価・融合の合否判定には使用しない。申告`raw/batch-r90a/incident-omni-mounting-error-stop.json`。具体的な取付ミス内容は未確認。
- F405は4f4de930/config2のまま、今回Flash変更なし。既存24動作のオフライン融合比較は`processed/fusion-replay-20261118-v1/`。Bだけで選択して独立21動作を評価した範囲ではgyro角度＋輪並進が第一候補（yaw RMS平均0.2505deg、wheel-only1.6794deg）。幾何仮定付き位置比較であり、自由走行25mm精度の証明ではない。融合ファームは未実装。
- 次はユーザーの取付修正・再開指示後、新tagで静止と低速確認から取り直す。J5/J6個別応答と固定済み融合候補を比較する。指示までは回転・帰零・STOP解除なし。過去の「GUI起動中」は最新確認ではなく、直近のプロセス確認ではviewerなし。

## 2026-11-18 高速寄りログ・F405更新・CAN機体状態表示（最新）

- **完了:** 取付変更後24動作セットを保存、0.5/0.75/1.0rad/s各3まで取得。基準は指令角でなく実測RobStride角。位相比較は開始時刻bracket内の信号合わせでハード同期ではない。全生ログ・非理想な応答を保持し25mm精度を認定しない。
- **実機:** F405 `odom-swing-0.1.0-dev.2`/4f4de930/config2へ更新、画像一致/selftest0/fault0/IMU47、50Hz静止250点missed0。旧Flash退避・他sector保持確認。RS02最終原点+.019845deg/OFF0A、回転ジョブなし。個体情報・backup `.local/firmware/tests/odom-swing-can-quality-2026-11-18/`。portable CURRENTは変更なし。
- **表示:** COM15 CANableで実受信、strict10秒で5kind全てgap/CRC/組立0。Windows低分解能monotonicによる誤失効をperf_counterへ修正し受信/描画を別process化。長時間liveには少数失効があり継続監視。機体x/y/θ/vx/vy/|v|/ωの数値・θ曲線を追加しGUI確認済み。起動中ログ`.local/firmware/can-view/quality-config2-live-body-01/`。終了は画面を閉じる。LiDAR/stashへ変更なし。
- **設計変更/次:** user中央MCUをG474へ変更。F405推定・中央G474位置/協調制御・mini PC外部定位の案を`docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md`へ記録。融合/中央移植/位置閉ループは未実装。左右輪軸と横輪中心の非一致は既存幾何式で扱える。最新入口`experiments/2026-11-19_swing/HANDOFF.md`。

## 2026-11-18 400mm IMU/ODOMログ取得・取り付けミス申告で明示停止（最新）

- **やったこと:** 400mm仮定配置でr400a静止60s/Q1±5deg、r400b Q2±15/Q3±25、r400c B5/E1を完走。輪の断続的な動作のユーザー観察で一度停止後、「止めずに機構特性として評価」の指示でr400dへ再開しE2セットを完走。その後ユーザーが取り付けミスを特定して明示停止、r400d-E-03を中断（r400c-E-02も先の停止による中断）。正常完走は動作11セット＋初期静止。全rawを保持し、修正前条件の診断資料とする。
- **現在:** 最終mode0/0A、gain30/5/.02、保存原点−10.940965deg。自動帰零なし、STOP_REQUESTEDラッチ、実行プロセス終了。中断MCU888点/missed0回収。具体的な取付ミス内容/修正は未確認、400mm系列を校正や機構固有性能の合格へ使わない。終了S1未実施。Flash書込みなし。入口`experiments/2026-11-19_swing/HANDOFF.md`。
- **解析/可視化準備:** r400a/b/c集計と`analysis/wheel_response.py`を追加。100ms窓でgyroが動いているのに輪countが小さい区間を診断（特にB04でJ6低応答43/94窓）。取付ミス判明により原因をローラー構造や一律尺度に確定しない。`tools/odom/`へ既存sensor-v2受信/CRC/世代/欠落監視と6panel CAN viewer候補を追加、codec4テストPASS。実CAN受信/GUIは未検証、環境`.local/firmware/can-viewer-venv/`。
- **次:** ユーザーの取付修正と再開指示後、原点/接地/干渉確認から新tagで再取得。今日のゴールはログ取得→CAN配信→CANable可視化→グラフ。現ロガーにも既存CAN配信があるため、その利用を先に検証し不要な全面改修を避ける。ユーザー指定によりログを先行しCANable接続/ファーム工程は後。LiDAR/COM14/stashへ変更なし。

## 2026-11-18 スイングHANDOFF再開・腕長400mm指定

- **最新指定を優先:** 直接の床投影測定は困難との回答後、ユーザー「今回は400mmとして進めて」。J4半径400mm＋既存相対配置を仮定し、全輪実測を開始条件から外す。未測定の取り付け誤差は残す。400mm新manifest（S0/Q1/Q2/Q3）と明示選択`--manifest`を追加しdry-run成功、既存matrixテスト3件PASS。旧480mm設定は保持、回転/停止ラッチ解除なし。未入力の実測JSON/`analysis/mount_geometry.py`は任意補助であり必須ではない。今後の実機確認は現在状態/原点/干渉の確認から。

- **追加方針（取り付け確認を先行）:** ユーザーが取り付け位置をもう少し確認してから試験開始すると指定。`SHORT_ARM_400_REVIEW.md`へ軸中心/各輪接地点X-Y/取付方向/接地とガタの実測手順を追記。全実測値は未受領。最終自己位置25mmは根拠未確定の希望値で、走行距離/外部補正間隔/判定条件は未定。まず配置の実測値と読み取り幅を記録し、予測輪変位への感度を評価してから新配置の低速試験へ進む。今回ハード操作なし。

- **やったこと:** HANDOFFから再開。腕長400mmを記録し、回転中心〜J4中心の定義確認と300mm→400mmの訂正を反映して別geometry計画版を作成。旧480mm試験19セットの角度幅比をB/E/V別に再集計し、400mmでの速度/加速度/50Hz収録点数を計算。詳細`experiments/2026-11-19_swing/SHORT_ARM_400_REVIEW.md`、再現script`analysis/short_arm_review.py`、結果`processed/short-arm-400-review-20261118.json`。
- **現在:** J4半径400mmはユーザー確認済み。改造後全輪座標は未実測。新geometryは実行用へ未接続、旧480mm raw/configは保持。B/Eとも横輪角度幅比約1.032・左右輪約.835・gyro約.989だが、時計同期/原因切分/校正は未了。モーター操作/Flash書込みなし、STOPラッチ維持。現在の実機状態は読戻ししていない。
- **次:** 全輪座標/原点/干渉を確認→旧データの時計対応/残差→400mm新配置の低速確認manifest設計。J4の4.273m/sを±25degへ収めると10.681rad/s/410.733rad/s²、加速区間2.04周期@50Hzとなり、旧matrix上限変更で実施しない。スイングの回頭評価と車輪の高速評価を分ける方向。別LiDAR/COM14/stashは変更なし。

## 2026-11-18 スイング試験の区切り・次回再開入口（最新）

- **まず読む:** `experiments/2026-11-19_swing/HANDOFF.md`。実機終了状態、19セットの索引、除外理由、コード/Flash/原点、次の作業を集約。ファーム側の最新詳細は`firmware/PROGRESS.md`。
- **やったこと:** RS02直接APIのカスケード＋F405 RAM記録を構築。±5/15/25deg、基準B5・独立E5、速度.1/.3rad/s各3で選定19セットを取得、全てMCU missed0。完走は理想駆動/校正合格ではなく、厳しい駆動品質目標の全項目PASSは0。生ログを保持。
- **現在:** 原点+.053866deg、motor OFF/current0A、gain30/5/.02復元。`experiments/2026-11-19_swing/raw/STOP_REQUESTED`をラッチ。高速試験未実施、加速度比較未完了。接触停止はユーザーが障害物と確認し除去後再試験完走。旧matrixをそのまま再開しない。
- **本番条件:** ユーザーの駆動輪68mm/1200rpm/機体半径270mmから周速度4.273m/s・純旋回の幾何上限15.824rad/s（151rpm）を算出。従来.1〜.3rad/sは初期低速確認に限定する。幾何上限への直ちの高速回転を要求していない。正本`HIGH_SPEED_REQUIREMENTS.md`。
- **次:** まず既存19セットの解析と試験仕様を見直す。追加指定は**治具剛性優先で腕を短くする方向（新長未定）**。短腕化後は全輪座標を再測定して新geometry版へ。旧480mm配置を書換えない。必要輪速度とgyro速度を分け、試験方式・計測周期・加減速/制動を具体化する。
- **保全:** commit/pushなし。元ローカル変更のstashを維持。別LiDAR作業/COM14/ログ状態へ本試験から変更しない。

## 2026-11-18 LiDARカゴ試験の区切り・再開入口

- **やったこと:** Windows/UTM-30LXで全1081点の表示/生ログ取得、前方180°表示、径240mm仮定の円フィットを実施。約1m配置→中心1027.8mm（時間内SD3.51mm、29/29支持）、約500mm配置→530.5mm（SD1.98mm、28/28支持）。参照距離へ寄せる調整なし。
- **現在の状態:** 静止カゴの粗位置を把握できることをユーザーと確認。走査断面の実径/傾き/中心距離の独立精測が未了で、約+30mmを校正値にはしない。円/中心のライブoverlayはソース実装済み・再起動表示検証未了。旧viewerの記録継続は停止確認していない。ファーム/RobStride動作の変更なし。
- **保存先:** 正本まとめ`docs/software/HOKUYO_LIDAR_SETUP.md`先頭。再現ソース`tools/lidar/`。生データ/解析/推定図はGit外`.local/lidar/`。1m/500mm条件の独立snapshotは同文書に索引。
- **次の作業:** 本筋はRobStrideデバッグ→ODOM–IMU移動量評価。LiDAR粗位置→ODOM/IMU移動追跡→上面カメラ最終合わせは構成候補で、実走統合は未検証。LiDAR再開時は走査高さの径と中心距離を実測して比較する。壁直線fit/既知マップ照合は将来候補として記録、今回は広げない。

## 2026-11-18 リモート更新の取り込み

### やったこと
- origin/mainをfetchし、mainをe7f6c37から6c3edbeへfast-forward更新した。
### 現在の状態
- 更新前のローカル変更はstash（codex-before-pull-2026-11-18）へ保存。復元時に4文書で競合したため、追跡済みファイルはリモート版とし、元の変更はstashに保持。未追跡4ファイルは作業フォルダへ復元済み。
### 次の作業
- ローカル変更が必要な場合、stashとの差分を確認して最新仕様へ個別に統合する。

## 2026-12-07 U字枠短時間静止プラン

- 100f・150・200 rpmを追加。発着のLiDAR静止窓を確保するため両端は1.5秒、途中は0.2秒。接地プロファイルのセッション上限は250 rpmで、各プランのcapは100・160・210 rpm。
- mini PCのランチャーと採取条件ラベルを追加し、新旧6プランの読込みを確認。次は現地で段階ごとに走行して停車距離と帰着誤差を測る。

## 2026-12-07 U字枠のステア応答と75/100 rpm段階試験の準備

- 中央ホストCブリッジのステア軌道を360 °/s、2400 °/s²、36000 °/s³、追従角周波数25 rad/sに更新。小角度の追従指令が5 ms刻みで収束しなかったため、並進・その場旋回の内部刻みを2.5 msに短縮した。
- 新プランでは3輪の実舵角が目標±1.5°に0.1秒連続で入るとステアを完了する。ステアの上限は2.5秒、LiDAR観測用の各静止区間は3秒。mini PC の `.local/simsync/u_frame_pose_fb_ab.sh shadow|on [50|75|100]` で切替。速度上限は順に60、85、100 rpm。
- ローカルはCTest 8件とPython 164件、mini PCは共有ライブラリ再ビルド後にCTest 8件と関連Python 57件が通過。各新プランの読込みと静止区間を確認した。次は現地で75 rpm、100 rpmの順に走行し、LiDAR静止窓と帰着誤差を確認する。

## 2026-12-07 U字枠の姿勢フィードバック修正

- コース未生成のプロファイル運転で方位目標のログ記録が停止原因になっていた。プロファイルの方位目標を専用項目へ記録し、横ずれ補正と方位補正の合計を設定上限内に収めた。
- 横移動の補正が ±90°を越えるとホスト C ブリッジで拒否されたため、方位補正付きの入口で ±100°まで受理する。ローカルで Python 162 件と CTest 8 件、mini PC で再ビルドしたブリッジの回帰試験と関連 Python 55 件を確認。mini PC の全体試験は 162 件中 161 件が通過し、既存の作業中の `auto_straight.py` とテストで原点復帰メッセージの期待値に差が残った。
- ローカルの採取スクリプトは明示指定、台帳の先頭行、初回の自己基準の順で参照を決める。次は現地で同一キャンペーンの A/B ログを取得し、帰着誤差を比較する。

## 2026-11-06 mini PC作業の保存・停止状態
- 中央診断ファームと非常停止/LED/コイルbench、Matek読取り、DualSense入力、ファイル管理ルールを保存。実機の最終中央版はdev.15/builde1c0dded。個体ログ・SWD読取り・候補成果物はGit外の.local/output、Git portable CURRENTは元の検証済み版を維持する。
- 事故前にC620全6台のID1/2フィードバックを確認。回転試験は未実施。LEDのCAN/clock異常・発熱は未解決。取り外し時のID3との接触/スパーク後、単体SWDは対象電圧約0Vで未接続、故障部位は未確定。追加の通電/書込みは行わない。
- 保存前の入力10件/電源換算4件/コイル・LED core2件の計16テストPASS。新しい実機操作はしていない。
- 次回は新基板の無通電確認/電流制限付き単体電源/SWDから再開。詳細と停止状態は[firmware/PROGRESS.md](firmware/PROGRESS.md)の最優先節、[mini PC引継ぎ](docs/software/MINIPC_FIRMWARE_HANDOFF.md)を参照。

## 2026-11-06 再起動後のmini PC接続確認
- dialout/input所属反映、Teensy CDC open/helloとDualSense USB入力snapshot（接続・中立）を確認。出力禁止monitorのmotor_en=0/selftest=0確認、駆動3枚/ODOMのfresh受信要求は不合格。ログ`.local/firmware/tests/2026-11-06_minipc-reboot/`。FW書込み/運転許可なし。
- USB列挙にMatekは未検出。mini PCの/dev/i2c-*の存在だけではMatek接続を確認できない。次はユーザーの指すMatek機器/接続経路の確認とCAN未受信の切分。

## 2026-11-06 mini PCでラジコン化を再開・入力処理を準備
- cloneとTeensy USB列挙を確認。出力禁止monitorを起動したがdialout権限不足でopen失敗。USB送受信・駆動3枚/ODOMの再確認は未実施。DualSenseは入力デバイス一覧に未検出。権限設定/再ログインとUSB接続をユーザーへ依頼。
- `.venv`へevdev/pyserial/Ninjaを導入。再現用`tools/linux/requirements.txt`追加。既存DualSense snapshotへ○とR1/速度倍率に依存しない中立判定を追加し、接続初期の○状態取得にも対応。入力単体10件PASS。
- 中央host回帰はGCC13の既存`firmware/src/protocol/drive_can.c:115,117`の符号比較警告（Werror）でbuild失敗。operation_controller自体のコンパイルは通過、動作試験完了ではない。FW変更/書込み/電源許可/モーター操作なし。
- 次: シリアル権限とDualSense接続確認→出力禁止monitor/実入力probe adapter。既存host build警告の修正とoperation_controller故障注入試験、本番中央↔駆動v2統合が残る。

## 2026-11-06 ファイル管理・公開ルール整備
- ロボット搭載mini PCとしての役割を確認。`docs/FILE_MANAGEMENT.md`へ保存先・命名・正本更新・端末切替・公開手順を定義し、AGENTS/README/索引へ登録。公開前チェックリストを追加。
- 新規生成物はoutput、個体データは.local、portable FWはfirmware/releasesに整理。ignoreを拡張。既存の追跡済み成果物/CAD/履歴は維持。実機書込み・試験は実施していない。
- 次: 公開時に権利/ライセンス・既存Git履歴・配布対象を確認し、既存のoutputs等は参照と生成処理を確認して段階移行。


## 2026-11-05 mini PC開発向けGit引継ぎ保存（最新）
- ユーザーがmini PC上でロボットへ接続してファーム開発を続けるため、ソース/USB・CANツール/通信仕様と検証済みportable HEX/BINをGit保存対象に整理。入口`docs/software/MINIPC_FIRMWARE_HANDOFF.md`、版一覧`firmware/releases/CURRENT.json`、役割別manifest/SHA256SUMS。sourceと元の検証済みbinaryを区別する。
- `.local/firmware/`の個体原点・全Flash退避・生ログ、build/venv、ELF/MAPと元の大量outputはGitへ含めない。現在Windows上の未commit基板/CAD変更は別作業として保持。GitHubに先行していた機構CAD commit3f98090とPROGRESS追記を保存側で引継ぐ。
- 次の端末ではmainをpullしAGENTS/両PROGRESS/引継ぎを読んで、出力禁止monitorで4基板を再確認。通信修正までの到達点は次節。miniPC DualSense入力adapter/本番session・運転許可統合は未実装で、初回から走行可能とはしない。

## 2026-11-05 CAN3欠落の原因修正・3枚同時通信PASS（最新）
- 原因は駆動G474の共有FDCAN1にもbench用DAR=1（自動再送禁止）が残っていたこと。正常な仲裁負けでSTATEが再送されず欠落。61Ωの終端抵抗値は正常で、CANableとの同時受信も共通欠落を確認。ID3だけ修正するA/Bで欠落0・旧ID2に欠落が残り、設定変更の効果を確認した。
- 駆動ID1/2/3を**0.3.0-dev.3/build189f01a4**へ統一。中央向けFDのみ再送ON、C620 bench再送OFF維持、INFO/bootのTX枠満杯時再試行を追加。制御/設定12sourceは旧版とhash一致。3枚とも全Flash退避・画像読戻し一致・原点/boot page保持・selftest/fault0・出力OFF/電流指令0。
- 同じTeensy **central-usb-monitor0.1.0-dev.4/build28efc1a1**で最終約1分: 駆動STATE合計**35,248件、3枚とも欠落/失効/拒否0**。ODOM pose欠落/組立error0、5kind fresh、USB実機13群PASS、中央overrun/TX失敗/USBdrop0。駆動CAN3 FD1M/2M、ODOMは今回user指定CAN2 Classic1M。回転/走行/本番運転許可は未実施。
- 原因/比較/修正の詳細`docs/communication/CAN3_RETRANSMISSION_FIX_2026-11-05.md`。raw/backup `.local/firmware/tests/drive-can-retry-2026-11-05/`、個体current `.local/firmware/deployments/drive-can-retry-2026-11-05/`。同定用保存先へ50Hz SI snapshot CSV11,796行とmetadataも追加（通信検証ログ、モーター同定ではない）。
- 次: mini PC DualSense→USB入力adapter、本番の中央operation_controller/駆動v2 session統合。今回のUSB入力は診断probeで、Teensy電源許可LOW固定。最大foreground受信時刻間隔35msがあり、IRQ時刻/専用制御周期を用いる本番30ms監視は別検証。以下の「CAN3未解決」「全3枚dev.1」は履歴で、本節を優先。

## 2026-11-05 CAN3終端61Ωをユーザー実測・抵抗値正常（追記）
- ユーザーがCANH–CANL間61Ωと報告。約60Ωの狙いと一致し、終端不足/過多を原因とする前提を外す。CAN3フレーム欠落自体はまだ未解決。次はCANable listen-onlyとTeensyの同時受信比較で、線上/送信側か中央受信側かを切分。最後の確認時モーター電源OFF、回転指令なし。

## 2026-11-05 Teensy USB/CAN初版書込み・CAN3欠落を調査中（最新）
- Teensy4.1に出力禁止USB/CAN monitorを実装・build・書込み。現版`central-usb-monitor-0.1.0-dev.4`/build28efc1a1、COM10。GPIO2/8 LOW固定、CAN送信は診断購読のみ、回転/電源ON要求なし。本番RC運転は未実装。
- ユーザー指定でODOMは今回CAN2のまま試験、本番設計のCAN1とは区別。駆動3枚はCAN3 FD1M/2M。USB不正JSON/分割/型/再送/token/150ms期限/開始拒否など13群の実機試験がdev2/dev3で成功。ODOMの分割受信を割込みring化し、dev3の55秒＋40秒でpose欠落/組立error0。
- **未解決はCAN3の駆動2/3フレーム欠落。終端異常が原因と確定したわけではない。** dev4計測は駆動1 gap0/最大6ms、駆動2に作成済み22frame欠落/最大79ms、駆動3に作成済み91frame欠落/最大391ms。失効後の後着は意図したラッチで拒否。受信の復活を安全条件の復活へ見せない。
- 終端設定/抵抗の実測値はまだ未報告、ユーザーが確認中。CAN ECR0は取得時点の値で、期間全体の物理層error0の証明ではない。受信キューの最大占有・送信タイミングも未切分。全4基板安定通信PASS/走行可能とはしない。
- 保存: `.local/firmware/tests/central-usb-monitor-2026-11-04/`、個体current `.local/firmware/deployments/central-usb-monitor-2026-11-04/`、候補版成果物`output/firmware/releases/central-usb-monitor-0.1.0-dev.{1,2,3,4}/`。仕様`docs/communication/TEENSY_USB_MONITOR_V1.md`、ホストツール`tools/usb/teensy_monitor.py`。次は終端結果の照合/キュー・送信の計測→CAN3安定確認→miniPC DualSense入力adapter。本番許可/駆動v2統合はさらに後。

## 2026-11-04 Teensy USB認識・mini PC直結操作の仕様整理（最新）
- Teensy 4.1はHID bootloader USB16C0:0478で認識。USBから他基板へ給電しているとユーザー申告。今回Teensyへはまだ書込みなし。
- ユーザー指定: mini PCに接続したDualSenseから、mini PC–Teensyシリアルでラジコン操作。USB CDCを操作経路に採用し、旧ESP32/Wi-Fi/CAN2必須経路を履歴へ。役割はmini PC=入力/機体速度要求、Teensy=3輪IK/軌道/運転許可、駆動=局所制御を維持。
- 将来の自律走行/Simにも同じ機体速度要求とcoreを使う実装案`docs/communication/MINIPC_USB_CONTROL_V1.md`を保存。JSON Lines・入力50Hz・状態50Hz・購読診断は提案段階でcodec未実装。既存Options/○/R1、中立保持/150ms途絶/再接続契約を引継ぐ。
- 次: USB wireの上限/型/版/sessionを固定してcodec/operation_controller試験→出力OFFのTeensy USB受信/応答→中央↔駆動の本番v2接続。現在の駆動3枚0.3.0-dev.1はbench版、本番運転通信は未完成。

## 2026-11-04 ID3も原点保存・制御版統一完了（最新）
- ID3へ原点ジグ/AMT22接続、初回DIP読戻し4で書込みを中止。ユーザーがSW3を1/2ON・3OFFへ変更後、DIP3を再読取りして続行。LED版全Flash退避→出力禁止commissionで原点保存/重複拒否→ID1/ID2同一`drive-closed-0.3.0-dev.1`/buildf9d6f57dを書込み。画像読戻し完全一致・原点page/CRC保持・再起動後ジグ0degを確認。
- ID3 selftest0/fault0/boot2、CAN STATE787/DIAG198、欠落/復号error0、出力OFF・電流指令0。ジグ装着中、START/回転試験なし。最新個体記録上は駆動3枚とも同じ制御版。ただしID2/3モーター試験と3輪同時試験は未実施。
- ID3個体証拠`.local/firmware/tests/drive-id3-control-2026-11-04/`、台帳`.local/firmware/deployments/drive-id3-control-2026-11-04/`、3枚の記録索引`.local/firmware/deployments/drive-control-current-2026-11-04.json`、要約`output/firmware/tests/drive-id3-control-2026-11-04/REPORT.md`。最終ST-LinkはID3、CANable COM11。次は保存済み中央/ラジコン統合、追加基板のモーター試験は別工程。

## 2026-11-04 駆動ID2へID1同一制御版・原点保存完了（最新）
- ユーザーがID1と同じ制御版0.3.0-dev.1を指定。最初のID3という呼称は、DIP読戻し2を報告後にユーザーが「2だった」と訂正。**今回の原点保存・制御書込み対象はID2**、ID3へ制御版を書いた扱いにはしない。
- 原点ジグ装着、出力禁止commissionで原点保存/重複拒否を確認後、ID1と同一release/buildf9d6f57dをID2へ書込み。全Flash退避・画像完全一致・原点page保持/CRC・再起動後ジグ0deg保持、DIP2/selftest0/fault0/boot3を確認。CAN STATE798/DIAG200、欠落/復号error0。出力OFF/電流指令0、START・回転試験なし。ジグ装着のまま。
- 個体記録`.local/firmware/deployments/drive-id2-control-2026-11-04/`、raw/Flash`.local/firmware/tests/drive-id2-control-2026-11-04/`、要約`output/firmware/tests/drive-id2-control-2026-11-04/REPORT.md`。CANable COM11使用。SWD単独保存経路の追加は未実装、既存CAN経路を使用。ID2モーターfeedbackは未取得で停止rpm実測の主張はしない。

## 2026-11-04 追加駆動2枚・書込み/起動/LED動作確認完了（最新）
- ユーザー呼称ID3→ID2の順で、STM32G474/512KiB認識・全Flash退避・LED専用ファーム書込み・停止読戻し一致・CPU Fault0を確認。両方ともユーザーがRUN正常点滅/ERR消灯を目視確認し、今回の動確完了。現Flashは両方`drive-led-0.1.0-dev.2`/build46f0c7b3（RUN 200ms ON/800ms OFF、COMM/ERR LOW）。
- ID3で発見したERR点灯は最小blinkのPB11未初期化を修正して解消。修正版をID2にも使用。導通テスター実測値は未報告、DIPのID・CAN・センサー・モーターは今回未検証。モーター等未接続というユーザー指定の範囲を維持。
- 2枚の個体結果/Flash backupは`.local/firmware/tests/drive-id{2,3}-initial-2026-11-04/`、版付き成果物`output/firmware/releases/drive-led-0.1.0-dev.2/`、要約`output/firmware/tests/drive-led-initial-2026-11-04/REPORT.md`。次は保存済みの中央/ラジコン統合へ戻れる状態。駆動ID1の制御確認版は0.3.0-dev.1を維持。

## 2026-11-04 追加駆動ID3・LED初期試験（最新）
- 接続基板はユーザー訂正でID3（DIP読戻しは今回未実施）。モーター等未接続、導通・書込み・LED確認だけの範囲。G474/512KiB認識、初期Flash全512KiB消去状態を退避。`drive-led-0.1.0-dev.2`（build46f0c7b3）を書込み、停止状態で全Flash読戻しと画像一致・先頭2KiB外不変・CPU Fault0を確認。
- dev.1のRUN正常点滅はユーザー目視済み。ERR点灯の申告を受け、回路図でPB11/R22/D10へ照合。未設定だったCOMM PB10/ERR PB11を出力LOW初期化するdev.2へ修正、GPIO読戻しLOW確認。修正後のRUN正常点滅・ERR消灯はユーザー目視確認済み。導通のテスター実測も未確認で合格扱いしない。ID2は未試験。
- 個体ログ`.local/firmware/tests/drive-id3-initial-2026-11-04/`、成果物`output/firmware/releases/drive-led-0.1.0-dev.2/`。中央の途中変更と駆動ID1の検証版は下記の保存状態を維持。

## 2026-11-04 ラジコン統合の途中保存・追加駆動2枚の初期確認へ（最新）
- ユーザー指示で中央側作業を保存し、完成した駆動ID2/3の確認へ切替。今回の範囲は**モーター等未接続で導通・書込み・基板LED点灯のみ**。AMT22/C620/CAN・原点保存・回転試験は今回の範囲外。ID2への接続切替待ち、追加2枚への書込みはまだ実施していない。
- 中央の新しい`operation_controller`をソース保存。Options開始/準備/中立待ち/減速停止/異常停止と入力token/連番/期限を実装途中。M7向け警告error付き単体コンパイル成功、動作テスト/本番adapter接続/書込みは未実施。旧status監視の時計周回後再fresh化を期限失効ラッチで修正、STM32全build/Teensy status monitor build成功、追加host testは未実行。
- 独立Claudeレビューで現ESP32実装が旧Bluetooth→UART単体試験版で、設計書のUDP→CAN→中央経路と未整合と確認。中央実行target/本番handshake/入力v2/○停止の接続は残件。現駆動ID1の実機検証済み版は下の0.3.0-dev.1、今回変更を書き込んだ扱いにしない。

## 2026-11-04 Isaac Sim用ログ取得完了・停止中（最新）
- 現Flashは駆動0.3.0-dev.1/buildf9d6f57d/boot57。同一snapshotの参照・電流指令・実測速度・生encoder・温度・受信ageを200Hzで記録。速度単体と操舵/複合の各90秒を完走、計37,229行、sample欠落/無効0。比較用の修理後90秒を含め計55,637行。
- SI CSV・生CAN・単位辞書・設定・共通制御core・hashを`.local/firmware/datasets/sim2real/2026-11-04/drive-sim2real-2026-11-04-v1.zip`へ保存、ZIPと内部hash検証済み。今後のnative試験は成功時にdataset自動export。空走条件でありKt/慣性/接地パラメータは未同定。
- 終了時に両motor0rpm/出力OFF、fault/selftest/IDENT送信drop0、control period最大1ms、原点Flash不変を確認。詳細はfirmware/PROGRESS.md最新節と`output/firmware/tests/drive-sim2real-2026-11-04/REPORT.md`。

## 2026-11-04 再開・修理後90秒連続運転成功／Sim用ログへ
- ユーザーが周期的な機構引っかかりを修正し再開指示。旧局所摩擦補償を無効にした駆動0.2.0-dev.2/builda28efa20/boot54で90秒を途中resetなしで完走。正逆500rpm・操舵±90deg、全目標受理、欠落/状態error0、最大29℃。終了時両motor0rpm/出力OFFを確認。
- ユーザーのIsaac Simモデル化用にログを継続取得する方針。最初の修理後90秒をSI CSV/metadata/hash付きでexport済み。現在は200Hz単一snapshotの参照・実電流指令・encoder・age記録を追加中。詳細/現Flash/成果物はfirmware/PROGRESS.md最新節。修理前の中断ログは別条件として維持。

## 2026-11-04 駆動・機構問題の申告で停止中（最新）
- ユーザー「機構に問題ありそう」「一旦止めて」で連続試験を中断。host停止＋STOP送信、両motor0rpm/出力OFFを読戻し確認。再始動・再試験は再開指示まで行わない。物理電源OFFは未確認。
- 現Flashは駆動0.2.0-dev.1/build756e7c1b/boot53、停止ラッチ中。90秒連続運転は中断で完走/PASS扱いしない。機構原因は未診断。ログ/停止証跡は`.local/firmware/tests/drive-continuous-2026-11-04/`。詳細はfirmware/PROGRESS.md最新節。
- 直前に41本の空走比較で軌道/FF/gain scheduleを改善、±45deg整定約0.5〜0.6s、行き過ぎ最大約1.4deg、±30rpm誤差RMS約2割減。証跡`output/firmware/releases/drive-closed-0.1.0-dev.5/evidence/`。実用速度の連続運転へ移ったところでユーザー中断。以降は機構確認を優先し、勝手に再開しない。

## 2026-11-03 運転・Sim-to-Real・版管理の設計基準（最新）

- ユーザー追加指定により、今回の設計一式を「重要ドキュメント・実装時の正本仕様」と明記。入口/各文書/ADRへ反映し、必読指定を維持。未確定・未実装の区別と次作業は下記のまま。

- 追加要望「ステア/rpm/センサー返り値を拡張性込みで設計」へ対応。`docs/communication/DATA_MODEL_V2.md`と`schemas/protocol-v2.json`へ周期軌道48byte/COMMIT24byte/状態64byte/診断64byte、F405のODOM/IMU/health/optional共分散・raw count、時刻/座標/invalid/atomic分割受信、軌道の区間開始値と補間式を定義。新定義10layout・15bus/IDの型幅/重複/長さを検査。関連作業時の必読にも登録。
- 独立Claudeレビューは運転/版管理/入口の3文書について完了、ツール拒否なし。RUN許可とRUNNINGの意味を明確化、中央側応答照合、独立ノード時計、HELLO capabilityを補足。R1固着検出のための追加操作は採用せず、通常入力と非常停止の責務を明記。後から追加したデータv2はCodexの静的検証のみで、独立レビュー/codec実装/実機試験は未実施。

- ユーザーより「操作が面倒になる変更以外は通常の内部設計を任せる」「Sim-to-Realを円滑に」「ファーム版/ファイル管理」「公開時の見やすさ」「今後の必読資料化」の指定。
- `docs/communication/OPERATION_AND_SIM_CONTRACT.md`へOFF/STARTING/READY/RUNNING/STOPPING/FAULT、停止優先、世代識別/handshake、周期/freshness、共通core/adapter、故障注入の受入条件を整理。停止中の取消/再開予約なし。GUIはDualSenseモードの必須リンクとしない。既存R1操作は接続無効と分離。
- `docs/software/FIRMWARE_RELEASE_MANAGEMENT.md`へ役割/基板/FW/通信/設定/build版、release manifest、immutable成果物、書込み/読戻し履歴、公開情報の分離を定義。`docs/software/README.md`を入口にし、AGENTS.md/CLAUDE.mdと文書索引へ必読登録。ローカル個体記録用`.local/firmware/`をGit除外。
- 現在は設計文書と機械可読台帳。周期wire/補間式は定義済み、非周期handshake・入力・設定wireは未割当。boot_id provider、codec、manifest/deploy自動化は未実装。150ms以外の新規監視値はhost/SIL初期値で実機評価済みではない。ファーム変更・ビルド・書込み・実機出力操作なし。
- 次: 残るhandshake/入力/設定wireと機体設定schemaを固定し、共通codecと状態機械のhost/SILテストへ進む。以下の時系列の「次」は本節で更新する。

## 2026-11-03 操作コンソールの基本方針

- スティック中立動作を合意: ホイール速度を減速してゼロ、最後のステア目標角を保持。モーター電源/運転許可は維持し、再入力で走行再開可能。○による減速停止→電源OFFとは区別し、異常停止条件を優先する。次は減速停止中の再入力/開始要求の扱いを決める。

- 減速停止時の姿勢を合意: 停止開始時の各輪ステア目標角を保持し、ホイール速度だけゼロへ落とす。正面復帰/X字整列なし。停止後の電源OFFで能動保持終了。次は通常のスティック中立と明示的停止/電源OFFの区別を決める。

- 原因別停止を合意: DualSenseのみ途絶かつ駆動通信正常なら全輪減速→電源OFF、減速未完了でも期限でOFF。駆動通信途絶/再起動なら全輪運転許可取消＋電源OFF、届くノードには停止送信。非常停止は既存ハード遮断。減速量・完了判定・期限は未確定。次は減速中のステア角の扱いを決める。

- DualSense途絶期限を合意: 有効な操作データが150ms途絶したら全輪停止処理へ移行し、中央へ接続無効を通知する。ゼロ速度送信だけで正常扱いを継続しない。復帰にはOptions新規押下が必要。150msは停止開始の判定期限。次は経路各段のfreshness/無効通知と通信異常時の停止方法を定義する。

- DualSense操作を合意: Options新規押下でモーター電源ON要求、中立/各輪準備確認後に操作可能。○は減速後に電源OFFする通常停止。接続途絶は全輪停止、再接続だけの復帰や押しっぱなし再始動は禁止。非常停止は本体専用ボタン。次は入力途絶期限と異常停止処置、ボタン要求wireを具体化する。

- 実装順序の追加指定: ディスプレー＋3キーは最後。それまではDualSenseで操作する（RealSenseとの発言は訂正済み）。次はDualSenseの明示的な電源ON/停止要求の割当と通信仕様を決める。スティック入力だけでARMする仕様には変更しない。

- ユーザー指定: ディスプレーで状態を可視化し、2〜3個の簡単なキーを備えたコンソールから操作する構成を基本とする。ADRへ記録。
- 追加合意: 「↑」「↓」「決定」の3キーを採用。ホームに通信/モーター電源/操作モードを表示し、モーター電源ON・操作モード・センサー/各輪状態・設定を選択する基本案で進める。電源ON後は同じ位置が「運転停止」、非常停止は既存専用ボタン、通常操作で多重確認なし。
- 安全設計の基本を守りつつ過剰に複雑化しない方針。次は開始/停止の詳細遷移と戻る操作をラリーで決める。接続方式・部品選定・実装は未実施。

## 2026-11-03 本番通信ルールの具体化を開始

- ユーザー報告: 最近発注した基板はすべて動作確認済み。これを受け、本番ファームの前提となる通信ルールを詰める。個別試験の範囲/数値とシステム統合試験は従来記録を参照する。
- 既存FD契約と中央ARM実装を照合し、`docs/communication/PRODUCTION_PROTOCOL_REVIEW_2026-11-03.md`へ未決事項・推奨案・受入試験を整理した。設計提案であり既存wire契約の変更/合意済み扱いはしていない。
- 主な残件: sessionと旧指令排除、1輪異常時の全体処置、ARM/RUN接続、各データ期限と停止方法、COMMIT欠落、ODOM/拡張の共通ルール。
- ユーザー合意: 駆動1輪でも通信途絶・再起動を検出したら全輪停止、初版は縮退運転なし。明示的な再ARM＋RUNで復帰する。ADRにも記録。
- 独立Claudeレビュー1回完了、ツール拒否なし。未定義の境界を確認。既存ESTOP/COMMIT時刻のsession流用案は採用せず、明示的な版付き方式を検討する。
- 次: 停止時の電流/電源処置を定義し、状態遷移→session handshake→期限→wire配置の順に確定する。ファーム変更・実機操作は本作業では未実施。

## 2026-11-03 夜間作業終了・次回はここから（最新）

### 実機の到達点と現在のFlash
- **中央Teensy 4.1:** `coil_bench_v1` (`central_coil_bench`) 書込済み。19V安定化電源、動力電源0でコイル励磁→非常停止押下によるGPIO2許可OFFを確認。ユーザーがコンタクタ動作音を確認。
- **終了時にCOM10で停止指令を送信し、motor_en=0 / estop_n=1 / used=1 / reason=1を確認**（uptime100535ms）。電源の物理OFFはユーザー操作。最大10秒、heartbeat300ms途絶でOFF、1起動1試行。通常運転ファームではない。書き込み/再起動だけではONにならず、新しいUSB h/aが必要。
- **駆動G474:** 最後の書込は `unit_fd_diag_g474.hex`。C620電流指令なし。C620はユーザー確認で未給電。新しい `unit_status_g474.hex` はビルドのみ、書込なし。
- **ODOM F405:** `odom_diag_f405.hex`のまま。今回変更なし。

### 今日確認したこと
- 中央USB CDCの起動・ログ取得。CAN3 Classic1Mbpsで駆動へ10/10返信一致。
- CAN3↔駆動FDCAN1のISO CAN FD nominal1Mbps/data2Mbps/BRSで、8/12/16/20/24/32/48/64byte各10回、計80/80全payload一致。両側ECR=0、駆動AMT22正常。ログは `output/bringup/central-fd-2026-11-03/`。
- 非常停止監視: 19V ON・解除でestop_n=0。コイル試験ではms12164にmotor_en=1→ms17814にestop_n=1/motor_en=0/reason=1。50msログなので遮断応答時間は未測定。
- USBが断続的に消失。初期化、途中書込失敗、9回らしき赤LED点滅あり。ユーザーが差し込み具合の問題を発見し復旧。最後の励磁/押下/終了時読取は成功。端子接触/配線固定の対策と長期安定性確認は必要。

### 通信ファーム開発の現在地
- ユーザーとCAN3駆動FD、CAN1センサーClassic、CAN2拡張、USB JSONの方針を再策定して合意。正式仕様は `docs/communication/COMMUNICATION_NAMING_AND_IDS.md` のFD実装契約。
- `firmware/include/protocol/drive_can.h` と `firmware/src/protocol/drive_can.c`: 32byte trajectory、8byte COMMIT、48byte statusの共通codec、pending/sequence/timeout/ESTOP受信判定、中央status freshnessを実装。`drive_can_test` はhost PASS。
- 中央 `central_status_monitor` はCAN3状態受信→USB JSON50Hz、無効/未取得値null、励磁OFF固定。**ビルドのみ・未書込**。駆動 `unit_status_g474` はDIP PC6〜8、状態200Hz、出力禁止、ビルドのみ。
- 本番のsession handshake、再起動からの復帰、全3輪の送信完了→COMMIT、局所補間、安全ARM/RUN接続、ODOM/USB操作経路は未完了。通信コアのCOMMITTEDは運転許可ではない。
- レビュー残件: `drive_status_tracker_fresh`は時刻差のみの期限判定のため、長時間無受信でuint32時刻が一周した場合の再fresh化防止をpollによる失効ラッチ等で補強し、長時間wrapのhost testを追加する。現時点で監視ファームを本番運転に使わない。
- 独立Claudeレビューは最初の設計照合中に中断し、完了結果なし。新仕様での最終レビューは未実施。

### 次回の順番
1. USBケーブルの固定/挿し込みを確認。コイル試験を再開するなら、動力電源0・19V/J403極性を再確認。
2. 非常停止ボタンを解除するだけで再励磁しないことを実機確認（**まだ未確認**）。今回ホスト単体テストでは確認済み。
3. 主接点の無電圧導通試験、ハードNC遮断をソフトOFFから独立させた検証、解放時間/クランプは別途。動作音だけを主接点遮断の保証にしない。
4. ユーザー指定により中央を優先。freshness長時間wrap修正・session設計・中央監視のhost検証を進め、出力OFFで正式状態フレームを受信する。
5. 11月中旬のURDF＋WebUI状態表示へ接続する。モーター駆動試験は今回未実施。

### 保存先
- `output/bringup/central-2026-11-03/`、`output/bringup/central-fd-2026-11-03/`、`output/bringup/central-estop-2026-11-03/`。
- ソース/ビルド設定/テストの終了時控え: `output/bringup/central-handoff-2026-11-03/`。
- Git commit/push未実施。既存の多数の基板/CAD変更を保持。以前の「最新」「現在Flash」記述より本節を優先。


## 2026-11-02 最終到達点（ODOM＋駆動基板の初期診断成功）

- **ユーザーの所感：「めっちゃ最高のきぶんやで！！」** 自作基板でセンサ/通信が実際に動いた節目として保存。
- **ODOM：** MCU書込/実行、三輪AMT102のカウント変化と物理対応、ICM-42688-PのSPI識別、USB-CANとのClassic1Mbps双方向10/10返信一致を確認。
- 三輪は **左縦=J6・前進＋、右縦=J5・前進−、接線方向=J4・右旋回相当＋**。1回転count/距離換算/静止揺れの原因は未確認。IMUはID識別まで、加速度・角速度未読取。
- **駆動：** G474書込/実行とRUN点滅、AMT222A読取（位置変化あり、約1.2万回時点エラー0）、中央CAN Classic1Mbps 10/10返信一致、C620のID1/ID2それぞれ約1kHzのフィードバックを確認。ID修正前の「ID1のみ」は解消。両方rpm0/27℃、CAN ECR0を観測。
- **現在のFlash：ODOM=`odom_diag_f405.hex`、駆動=`unit_diag_g474.hex`。** ODOMはエンコーダ＋IMU識別（CAN試験後に復帰）。駆動はAMT22＋中央CANベンチ返信＋C620受信/ACKのみ。モーター電流指令・実駆動は実施していない。
- 次回：ODOM静止安定性/各輪1回転count、駆動DIP・5V監視・HSE等の残項目を確認しつつ、他基板の組立/単体試験を先行。11月中旬のURDF＋実機状態WebUI表示へ、最小通信経路→表示→精度調整の順に進める。中央CAN FD/本番制御/安全動作の統合試験は別途必要。
- 詳細実測は`firmware/PROGRESS.md`。診断画像/ソース/ログは`output/bringup/odometry-2026-11-02/`と`output/bringup/unit-2026-11-02/`に保存。Git commit/pushは未実施。以下は作業中の時系列記録で、現在の状態は本節を優先。

## 2026-11-02（次回再開用：ODOM実機確認・11月中旬目標）

- **追加完了：USB-CANとのClassic CAN 1Mbps最小試験も10/10返信一致で成功。** heartbeat10、PC error frame0、HSE起動確認済み。試験後は同時診断へ戻して実行確認。詳細とACKエラー履歴は本書/firmware進捗末尾。以下の未完「CAN」は本番通信統合・長時間評価を指す。

- **目標は2026年11月中旬、URDFモデルを作り、実機の状態をWebUIへ表示すること。** ユーザー申告。具体的な締切日と表示項目は未確定。既存Fusion/URDF・差動ビューアーの成果は下記10/21記録を参照。
- ODOM基板の製作・通電・ST-Link接続を実施。MCUの書込/照合/実行、AMT102三輪のカウント変化、ICM-42688-PのSPI識別値0x47を確認。全機能/精度の評価完了ではない。現物版はV2想定で、版の明示確認は未了。
- **現物対応：左端縦輪=J6/TIM4・前進で正、右端縦輪=J5/TIM3・前進で負、接線方向輪=J4/TIM2・右旋回相当方向で正。** 右端は差替えなしとユーザー確認済み。右端=J4という途中の仮判定は撤回。
- 電源経路で一時LM66100出力約2V/PWR消灯の申告、ST-Link VTrefも約1.4Vへ低下。その後ユーザーが復旧、VTref約3.26V・CPU実行を再確認。修理箇所/原因は未申告で、IC故障とは断定しない。
- 現在のFlashは`firmware/build/debug/odom_diag_f405.hex`（AMT102＋IMU識別の同時診断）。RUN点滅、COMMはカウント変化時、ERRはIMU失敗/例外。IMUの加速度/角速度はまだ読んでいない。詳細は`firmware/PROGRESS.md`末尾と先頭の再開情報。
- **次の順序：静止カウント安定性＋各輪1回転countを確認 → 他基板の組立/電源/SWD単体試験 → 最小ファームで測定値→中央→USB→WebUIを通す → URDFへ反映 → 精度/融合を調整。** 完成版ファームの作り込みより、他基板の実装問題を先に洗い出す方針でユーザー了承。
- 未完：非操作チャネルの小振幅揺れの原因、PPR/DIP設定とx4カウント照合、車輪径/取付座標、IMU生値・軸方向、CAN、他基板の今回の実機確認。URDF自体とライブ位置/姿勢/関節状態の通信は別に実装する。
- 再開時は配線/給電を確認して`firmware/scripts/doctor.ps1`、`probe.ps1 -Target stm32f4x`から。通常`flash.ps1`はG474用なのでODOMには使わない。今回のソース・実測ログ・書込画像を保存済み、Git commit/pushは未実施。

## 2026-10-23（セッション終了時点・次回再開用）

- 基板4種は発注済み（ユーザー報告7,800円）。コネクタ/ヒューズ/TVS、Mouser残品も購入完了の申告あり。入荷/実装/通電は未実施。
- Mouser最終分は65品種549個。注文直前の実カートを全行照合し、税込送料込20,340円。実決済明細/注文番号は未照合。TCAN10個、LED用垂直SCQN3個、横SAQNと3bit DIPは手持ち。MCU/Teensyも手持ち。
- 最新購買データ: `output/fabrication/pcb-batch-2026-10-23/BOM/Mouser発注用/` の65品種Excel/CSV、`order-data.json`、`purchase-status.json`。旧67品種版は使わない。代替6型番の対応/仕様差は `docs/electrical/MOUSER_ALTERNATIVES_2026-10-23.md`。
- **次の電子系作業は分電盤製作と通電試験。** まず現物部品・負荷を照合し、動力/制御の分岐、ヒューズ、非常停止の遮断範囲を配線図/端子表にまとめる。その後、分電盤単体→制御電源→基板単体→CAN→動力/非常停止の順で試験を準備する。
- 未完了: 購入済み別調達品の明細と現物数（GH6/7・PTC・ソケット等）の受入照合、代替品の実機検証、分電盤の線径/保護協調/電流制限値の確定。過去資料の暫定値をそのまま製作確定値にしない。詳細作業履歴は本書末尾。

## 2026-10-23 (上半身の制御電源維持要件を保存)

- ユーザー指定で、動力ON/OFF・非常停止・動力/サーボ枝ヒューズ溶断でも上半身MCU/CAN/リミット監視を維持する要件を初期仕様とADRに追記。制御専用保護は残し、旧単一6S入力構想の保護境界は再設計対象とした。
- 部品流用の見通し: 既存ODOMのF405最小回路、CAN・電源・共通部品を流用候補とする。BOMの予備枠は確認したが、購入予定と所有在庫を区別し、現物余剰数・上半身追加BOM未照合のため全数充足は未確定。
- 状態: 文書更新のみ。次: 制御/動力の入力・保護協調・電源維持条件、MCU/PWMタイマー割当を設計し、追加BOMと余剰数を照合する。回路/PCB・購入BOM・製造データは変更していない。

## 2026-10-21 (Fusion URDF書き出しと単体差動ビューアー)

- Fusion実モデルから単体ユニットをURDFへ書き出し、5link・4ジョイント、root=`base_link`、検証エラー0・警告0で成功。ユーザーも3D表示と差動動作を確認。全ロボットへの適用・実機との符号照合は今後。
- 導入: `Adriaeik/fusion2URDF`、commit `4411ffbdffc0364dc6f5922c40b3e14fd7b642f8`。取得先 `C:\Users\posak\fusion2URDF-assembly`、Fusion登録先 `%APPDATA%\Autodesk\Autodesk Fusion 360\API\Scripts\fusion2URDF` は同フォルダへのjunction。Fusion付属Python 3.14で付属テスト通過。旧 `syuntoku14/fusion2urdf` の `URDF_Exporter` も残るが、アセンブリ対応には新しい `fusion2URDF` を選ぶ。
- CAD整理: 単独コンポーネントはそのまま1link。複数部品が一体で動く場合は剛性グループにし、グループ自体をlink名にする。子アセンブリは維持可能だが、入れ物だけでは1linkにならない。動く側まで親の剛性グループに含めること、グループの重複、不要な平面/スライダジョイントによる多重親が今回のエラー原因だった。親=コンポーネント2、子=コンポーネント1。
- 成立した構成: `base_link` → `steering_joint` → `steering_link`。その子に `wheel_joint` → `wheel_link`、`bevel_1_joint` → `bevel_1_link`、`bevel_2_joint` → `bevel_2_link`。4ジョイントともcontinuous。
- 出力正本（現PC上）: `C:\Users\posak\Desktop\urdf_test\URDF_test_description\`。入口は `urdf\URDF_test.urdf` / `URDF_test.urdf.xacro`、メッシュは `meshes\`。`debug\validation.md` と `export_log.md` は最新書き出しの記録。ほかにある `Drive_description` は今回のビューアー読込対象ではない。
- 通常ビューアー: VS Code 1.143.0 + `morningfrog.urdf-visualizer` 5.2.2を導入。デスクトップ `URDF Viewer.lnk` → URDFタブ → Ctrl+Shift+P → `URDF Visualizer: Preview URDF/Xacro`。設定は `urdf_test\URDF-Viewer.code-workspace` に保存。
- Fusionのモーションリンクは本ツールで自動変換されない。初めはURDF/Xacroに `wheel_joint = -4 * bevel_1_joint`、`bevel_2_joint = +1 * bevel_1_joint` のmimicを追加した。ベベル1/2のURDF軸がステア座標系で+Z/-Zと逆なので、同じ角度符号で物理的には逆転する。ただしmimicは一方向で、2入力の差動機構全体は再現できない。この2本は通常URDFに残っているが、専用ビューアーでは読込時に画面内だけで無効化する。Fusion再出力で手編集は上書きされる。

### 仮想モーターで動かす専用ビューアー

- ソース: `C:\Users\posak\Desktop\urdf_test\differential-viewer\`。Node.js + Three.js 0.186.1 + urdf-loader 0.13.1。デスクトップ **差動ドライブ Viewer.lnk** でサーバー起動とブラウザー表示。URL `http://127.0.0.1:8765/`、ループバックのみで動作。VS Code拡張とは別アプリ。
- ベベル1・2を独立した車体基準の仮想モーター入力として各−60〜+60 rpmで指定。再生/一時停止/停止/角度リセット、ステア/ホイール/片側入力プリセット、出力rpm/積算角、軸表示/全体表示を実装。非表示タブは一時停止する。
- ユーザー確認した回転関係: 入力1=+1回転、入力2=−1回転でステア本体+1回転。ステア静止・両入力同符号の駆動では入力1回転につきホイール−4回転。運動学の確認用で、歯面接触・バックラッシュ・トルク・実モーター加速度は計算しない。
- ビューアーの式（車体基準のベベル入力、M3508側の減速比を含まない）: `steering = (input1 - input2) / 2`、`wheel = -2 * (input1 + input2)`。rpmでも積算角でも同じ関係。URDFはベベルの親がステア本体なので表示相対角を `bevel_1_joint = theta1 - steering`、`bevel_2_joint = theta2 + steering` に変換する。実機ファームのモーター符号/減速比は変更していない。
- 検証: `npm test` 3件通過（逆方向入力/同方向入力/片側入力）。ブラウザーでモデル読込・ベベル2独立入力・rpmスライダー・再生/一時停止/リセットを確認。+10/−10 rpm → ステア+10・ホイール0、+10/+10 rpm → ステア0・ホイール−40 rpm。
- 再開: ショートカットで開き、「ステア＋」または「ホイール−」→「再生」。Fusionで同じ出力先へ再エクスポートしたらブラウザーを再読込する。4つのジョイント名を維持する。詳細 `differential-viewer\README.txt`、式 `kinematics.mjs`、画面 `viewer-preview.png`。
- 復元用スナップショット: `output/urdf-viewer-2026-10-21/differential-viewer-and-model.zip` にソース・package-lock・モデル一式を保存（node_modulesは除外）。展開後 `differential-viewer` で `npm ci`、`Open-Viewer.ps1` で起動可能。FusionアドインとVS Code本体は別途導入が必要。

### 次の作業

- ユーザーの機構作業方針: ロボット全体をまずCADで組む → 書き出し用コピーで必要なアセンブリ関係を整理 → 一体で動く部品を剛性グループ化し、link間のジョイントを整える。全階層を解体する必要はない。
- 全体モデルへ拡張する際は3ユニットの取付位置/向き、車体座標、各ユニットの回転符号とゼロ位置を確認し、全体の移動/旋回指令から各輪目標へ変換する計算を追加する。
- 歯の噛み合いの見た目は歯の初期位相と回転比の整合を今後確認。歯面接触による力伝達の物理シミュレーションは未実装。
- 回路/PCBを製造リードタイムの観点で先行させる相談あり。助手案は「全体CAD仮組みで基板取付領域/穴/コネクタ/配線境界と電源・機器仕様を固め、回路/PCBを進め、製造待ちに機構・制御を進める」。作業順の正式変更や発注承認ではない。既存の10月31日・中央/駆動/ODOM/アーム4種類の発注目標を維持し、既存要件と未確定項目を読んで再開する。
- 今回は機構表示環境と記録のみ。回路/PCB・ファームへの変更、製造発注、実機通電/駆動は行っていない。関連する既存の未コミット変更はそのまま維持。

## 2026-10-18 (キャリア構想と詳細検討の保留を保存)

- ユーザーの保存依頼により、旋回は水平面で巻き付くキャリア、Z/Rにもキャリアを使う構想を初期仕様に追記。詳細は機構が固まってから、基板外形/コネクタ位置の確定前に再検討する方針をADRにも記録。
- 未保存だったキャリブレーション連動LEDアニメーションの希望も追記。色/表示区画/CAN状態通知は助手案として区別し、採用・実装済みとは扱わない。
- 状態: 文書更新のみ。次: 電源分配方式、サーボ電源、MCUとピン/タイマー割当の検討。キャリア寸法・機構CAD・回路/PCBの変更は未実施。

## 2026-10-18 (アーム旋回を暫定270°で進める合意)

- 180°案を更新し、有限角270°（中央基準±135°）を暫定設計範囲として初期仕様・ADRに保存。ストライカー＋両端リミット、停止余裕と独立機械ストッパーを基本構成とする。
- 追加エンコーダーなしをユーザー希望として記録。途中角度の位置決め/位置情報/原点復帰は未確定。リミット入力は旋回/Z/R両端の計6点を維持。
- 状態: 仕様更新のみ、機構CAD・回路・PCB変更なし。次: 旋回全域の干渉と配線経路、基板取付領域、リミット/ストッパーの配置を検討し、最終角度と寸法を固める。

## 2026-10-18 (アーム基板の配線集約目的を保存)

- ユーザーの保存依頼により、本体と回転部の間の配線簡略化・ハーネス増加抑制を初期仕様とADRへ明記。回転部側で電源分配・信号集約する構成を基本案とし、単純な外付けハーネス化を採用決定と扱わない。
- 大電流経路はPCB銅箔/太い電線併用/銅バー等を比較する段階。XT60容量・保護・遮断範囲は未確定。アームF405推奨/G431候補、LEDの既存F303K8候補維持という相談状況も保存し、採用確定とは区別した。ユーザーはV2改版も想定。
- 回路/PCB変更なし。次: 回転部をまたぐ接続構成と負荷電流を整理し、分配実装方式・MCUとPWMタイマー割当を決める。

## 2026-10-18 (購入ファンの6S対応をユーザー確認)

- ユーザーが購入した30mm/14000KV/20A ESC付きファンの6S対応を確認済みと回答。初期仕様とADRを訂正。ESCへ6Sを分配する構成に戻し、ファン専用降圧/別2S電源案を撤回。
- 類似品の2S仕様・19.3A/約143Wは購入品に転用しない。購入品の消費電流、連続運転条件、BEC詳細は未確定。次はDM3519等を含む実負荷の電源容量整理。回路/PCB変更なし。

## 2026-10-18 (DM3519・購入済みファン仕様の追記)

- ユーザー指定: モーターDM3519、購入済みファンは30mm/14000KV/20A ESC付き。従来40mm想定を訂正し初期仕様へ保存。
- QX-MOTORの同仕様品は2S、7.4V試験で19.3A/142.82Wとのメーカー記載を確認。購入品との同一性は未確認。ファン6S直結は旧未検証案へ戻し、専用降圧/別電源を検討。20Aは6S対応の根拠にならない。
- DM3519のドライバ型式・メーカー定格と、ファン/ESCの現物型番は照合待ち。回路・PCBの変更なし。次: ファン電源方式と動力分配容量を確定。

## 2026-10-18 (アーム用モーター・ファンの商品リンク保存)

- ユーザー指定のDamiao商品1005013310476949、ファン商品1005013423248112のAliExpress URLをLED_ARM_CAN_NODES_INITIAL_SPEC_2026-10-18.mdへ保存。
- Webで商品本文を取得できず、ブラウザのアクセス許可も得られなかったため、型番/選択仕様/6S対応/電流/ESC・BEC仕様は未確認。部品選定や電源容量を確定していない。
- 次: 商品名・選択バリエーション・仕様表を画像またはテキストで確認し、メーカー資料と照合する。

## 2026-10-18 (10月末のPCB発注目標)

- ユーザー希望: 2026年10月31日までに中央（Teensy）・駆動・オドメトリー・ロボットアームの4種類を発注。「Teensy基板」は中央と同一と確認。LEDノードの同時発注は未指定。
- docs/electrical/PCB_BATCH_V2_CENTRAL_PLAN.mdを更新し、旧3種類計画にアームを追加。発注目標の記録のみで、数量確定・製造承認・注文は行っていない。
- 次: アームの機器型番/電流/電源構成を早期確定。中央の配置配線/既存DRC対応と、駆動V2・ODOM V2の現行データ再確認を進め、最終レビューと製造出力に時間を確保する。

## 2026-10-18 (LED・直交アームCANノード初期仕様保存)

- ユーザーの「一旦保存」依頼でdocs/electrical/LED_ARM_CAN_NODES_INITIAL_SPEC_2026-10-18.mdを追加。LED1m×2/データ1系統、アームのリミット6入力・PWM4出力・CANモタドラ・6S電源分配/制御とサーボの降圧構想を保存。
- LEDの既存正本に使用構成の追記、文書索引とADRに登録。確定要求・暫定台数・助手提案・未確定仕様を区別した。既存LEDのMCU/電源部品等を再選定せず、旧アクチュエータ基板とも区別。
- 状態: 仕様メモのみ。新規回路図/PCB作成なし。中央KiCad変更なし。
- 次: Damiao互換モーター/CANドライバ、M2006ドライバ、40mmファン/ESCの型番・電源側電流を確認し、XT60入力容量/動力分配/降圧/非常停止の構成を決める。サーボは未定のまま選択余地を残す。

## 2026-10-18 (J401復元・配布ライブラリ優先へ変更)

- ユーザー指定で「SamacSys/Library Loader取得品があれば優先、なければKiCad標準」の方針へ更新。J401をConnector_Generic:Conn_01x04に戻し、全ピンを同じ側へ配置。外部NCループ経路の注記と連続配線を保持。
- 計19インスタンスを変更: J401、I/Oコネクタ10個、SRV05-4×6、X402はKiCad標準、J402は取得済みCentralParts:S2B-XH-A（SamacSys）。CentralIOReadableの使用/シンボルキャッシュとsym-lib-table登録を除去。旧ファイルは履歴用に残るが未参照。
- CANのDifferentialSwerveライブラリはgenerator SamacSys_ECAD_Modelを確認し維持。TPS25947はダウンロード版の11〜14ピンが既存10pin修正フットプリントと不整合のため、正しい端子対応を持つ既存版を維持。TeensyソケットとGND_CTRL専用電源シンボルも直接代替を確認できず維持。
- 全128ネット、152部品の値/footprint/UUIDが完全一致。実プロジェクトERC0、回路図等価性0、DRC75/未配線319。今回のPCBファイルはSHA256保全。最終I/O・緊急停止PNGを目視確認。
- 証跡: output/kicad-check/central-standard-symbols-2026-10-18/。次: GUI再読み込み、PCB配置/配線。今後の表示改善は原則としてシンボル改造ではなく部品配置・配線で対応する。

## 2026-10-18 (GPIO/I-O・緊急停止ページの読みやすさ整理)

- ユーザー依頼でio-1/safety-1を再配置。I2C/UART/SPI/GPIOはTeensy→100Ω→外部コネクタを連続配線、TVSへの分岐も実線化。緊急停止は24V入力→ヒューズ→NCループ→コイル、監視、ゲート駆動、帰路結合を区画整理。
- ラベル数: io-1は136→90、safety-1は43→23。電源・シート間信号のラベルとネット名表示は維持。見やすいピン配置のCentralIOReadable.kicad_symを追加（番号・電気種別・フットプリントは維持）。
- 全128ネットのピン集合が前後完全一致、152部品の値/footprint/UUID一致。その他シート保全、PCB SHA256一致。実プロジェクトERC 0、回路図等価性0、既存DRC75/未配線319は維持。最終PNG2枚を目視確認。
- 証跡・バックアップ: output/kicad-check/central-io-safety-redraw-2026-10-18/。詳細: docs/electrical/CENTRAL_IO_SAFETY_REDRAW_2026-10-18.md。
- 次: KiCadで回路図を再読み込みしてレビュー。回路機能/部品定数は今回変更していない。PCB本配置・配線と既存DRC対応を継続。

## 2026-10-18 (中央7部品の割当・MP警告修正)

- C101/C104/SW211/F401/F402/J402/J102の回路図フットプリントを割当し、PCBにも追加。追加7個はx=315mm、y=20〜140mmの右側仮置き列。既存配置・配線・ネットは保存。
- C101/C104をDevice:C_Polarizedへ変更。C104を180→0度とし、1=+5V_SYS、2=GND_CTRLを確認。全128ネットはC104の意図した1/2入替以外同一。SW211はダウンロードの脚1/2→pad1、脚3/4→pad2とした2端子用派生フットプリント（REARM_SW_N/GND_CTRL）。
- GHコネクタ20個の未接続固定ランド40個は番号MP→空欄とし、同じ銅箔形状・位置を維持。CentralParts派生フットプリントを回路図/PCB両方に指定して更新時も維持する。
- J102は暫定0.5mm²用・穴径0.9mm・ストレインリリーフ穴付きの標準由来ランド。実線材の導体/被覆寸法と取出し方法の照合は残件。存在しない任意ワイヤ3D参照はローカル派生版から除去。
- 検証: ERC 0、回路図等価性0（従来missing footprint7を解消）、一般DRC75、未配線319（追加前304）。証跡と変更前バックアップ: output/kicad-check/central-assignment-2026-10-18/。
- 次: 追加部品の本配置/配線、既存DRC75件対応。F401/F402は試作候補のまま、保護協調・突入・遮断容量検証を省略しない。GUIは外部変更を再読み込みしてから編集する。

## 2026-10-18 (中央3D参照修正・追加モデル取込み完了)

- 追加DownloadsのTPS259470LRPWR/XT30PW-Mを取り込み、SW311〜313/U101/U102/J101の6モデル参照を修正。PCB内モデル134参照すべて実在。CentralParts.3dshapesとプロジェクト専用ライブラリで管理し、旧ユーザー絶対パス依存を除去。
- PCBのモデル以外の構文データは作業直前バックアップと一致（配線/ネット/パッド/配置維持）。TPSは既存10pin訂正版フットプリントを維持。XT30はダウンロードのピン番号へ置換せずモデル座標のみ調整。
- 新規6部品のシンボル/フットプリントをCentralPartsへ登録。S2B-XH-Aはダウンロード外形と標準モデルの方向が異なるため、KiCad標準の一致したフットプリント/モデル対を使用。9品の独立プレビューを実描画し目視確認。
- ERC 0、DRC一般75/未配線304/回路図等価性7で既存件数維持。証跡: output/kicad-check/central-3d-fix-2026-10-18/（manifest、resolved-models、model-gallery.png、DRC/ERC、修正前バックアップ）。CLI描画はHKCU書込拒否警告とexit 1が出るが画像生成成功ログと実画像を確認済み。
- 次: 新規部品を回路図/PCBへ割当（現時点はライブラリ登録まで）。C104極性、SW211接点対を調整して接続照合。ヒューズ保護協調/J102線径は引き続き未検証。モデル未設定15個（銅箔/穴等およびTeensyソケット/Harwin TP）は今回追加対象外。

## 2026-10-18 (SamacSysダウンロード・3D参照監査)

- Downloadsの今回6部品ZIPを確認。B3F-1002-G/EEUFR1A101/EEUFR1A471/0451.250MRL/0451.125MRLは3D/*.stpあり、STEPヘッダ/終端あり。kicad_modのmodel参照はファイル名のみで、ZIP内KiCadフォルダと3Dフォルダは別。S2B-XH-Aは3Dファイル/モデル参照なし。インストール済みKiCad標準のJST_XH_S2B-XH-A_1x02_P2.50mm_Horizontal.stepは存在。
- 保存済み中央PCBの3Dパスは128参照が存在し、6参照が欠落。SW311〜313はKIPRJMOD/../libが1階層不足（実体hardware/libに存在）。U101/U102は旧C:/Users/ttiro/.../TPS259470LRPWR.stp参照。J101の標準AMASS_XT30PW-Mモデルも現インストールに不在。モデル未設定15フットプリントには銅箔/穴等の意図的省略とTeensyソケット/Harwin TPが混在。
- 証跡: output/kicad-check/central-3d-audit-2026-10-18/。今回は読取監査のみ、PCB/ライブラリ変更なし。STEP形状の実ロード・向き/高さ/原点照合は未実施。次: モデルをプロジェクト内で管理し、参照パスを統一。欠落品を補い、PCB内埋込み参照も同期して3D表示を確認する。

## 2026-10-18 (中央未割当部品の型番選定)

- メーカー資料からSW211=B3F-1002-G、C101=EEUFR1A101、C104=EEUFR1A471、J402=S2B-XH-A(LF)(SN)、J102=リード線/はんだ付け穴方式を選定。F401=0451.250MRL、F402=0451.125MRLは短絡電流/保護協調/突入確認を条件とする候補。
- 詳細: docs/electrical/CENTRAL_REMAINING_PART_SELECTION_2026-10-18.md。現行C104は無極性symbolのpin2が5Vで、電解pad1=+への単純割当を禁止。回路/PCB変更なし。
- 現在: SamacSys検索用型番を提示。次: 取得CADを図面照合し、極性/スイッチ接点対を確認して割当。ヒューズ保護協調とJ102線径/USB経路は未検証。

## 2026-10-18 (中央PCBの未割当・DRC確認)

- ユーザー保存PCBを読取確認。ERC0件。回路図/PCB等価性の警告7件はSW211/C101/C104/J102/F401/F402/J402のフットプリント未割当と一致。正式型番は未確定のためSamacSys検索用MPNとして推測提示しない。
- DRCは基板端クリアランス8件（J201〜J204のMPパッド、要求0.50mmに対し0.45mm）、シルク重なり37件、シルク対銅箔30件、未配線304件。フットプリント不足だけで全件が解消する状態ではない。
- 証跡: output/kicad-check/central-pcb-review-2026-10-18/。回路/PCB変更なし。次: 未確定品の型番/実装形式を選定してフットプリントを照合・割当し、PCB配置/配線を進める。

## 2026-10-18 (中央電源シートの描き直し)

- ユーザー指定で部品選定より電源回路図の読みやすさ改善を優先。現行power_input.kicad_schを外部5V/U101・USB/U102→共通5Vバス→6枝の配置へ描き直し、D101/D102→VINも連続配線化。GND名の重複表示を整理。CAN・トップ/Teensy・安全/I/O・PCBは保持。
- 専用CentralPowerReadable.kicad_symへ入力左/出力右のeFuse図形を登録し、現行sym-lib-tableから参照。ピン番号/電気属性・部品値/footprintは変更なし。全128ネット名/接続集合、152実部品の値/footprint/識別子一致。最終ERC0件、SVG目視、KiCad PDF出力を実施。
- 記録: docs/electrical/CENTRAL_POWER_REDRAW_2026-10-18.md。退避/検証/プレビュー/PDF: output/kicad-check/central-power-redraw-2026-10-18/。現在: 電源の表示整理済み、製造・実機検証は未完。次: この図でレビューし、F401/F402、C101/C104、J102等の残件を進める。開いているKiCadは外部変更を再読込する。

## 2026-10-20 (機構CAD更新のGit保存)

- やったこと: ユーザー依頼でCADの既存更新10件・新規7件を保存対象にまとめた。治具、ver5機体・駆動ユニット、busbar、interface plate、pillar、cabele clipを含む。origin/mainの中央基板更新をfast-forwardで取り込み済み。
- 現在の状態: 保存済みCADファイルをコミット・push対象とし、SolidWorksの一時ロックファイル（`~$...`）と既存gitignore対象は除外。CAD形状・アセンブリ参照の検証は今回未実施。
- 次の作業: 更新したCADを基準に機構設計を継続する。

## 2026-09-30 (X402更新と中央PCB保存版のGit保存)

- ユーザー依頼でX402選定・関連資料と、KiCadで追加保存された中央回路図/PCB/プロジェクト設定をまとめてコミット・pushする。現保存PCBにX402のNetTieフットプリントが追加されていることを確認。下記の「PCB未実施」は選定作業時点の記録。
- 現在: 保存版の共有。PCB帰路・DRC・実機確認は今回未実施。次: 外部GNDの重複結合、PCB帰路、F401/F402等の残件を確認する。

## 2026-09-30 (X402帰路ネットタイ選定)

- 現行中央安全回路のX402を3端子銅箔ネットタイと決定。`GND_CTRL` / `GND_CTRL_LED` / `GND_24V_RETURN`を基板上1点で結ぶ。KiCad標準`NetTie:NetTie-3_SMD_Pad2.0mm`を現行`safety-1.kicad_sch`へ割当。購入部品ではないためBOM/実装位置ファイルから除外。KiCad ERCは0件。
- PCBへの配置・配線は未実施。J403-2/Q401 source付近に配置し、コイル/LED電流の帰路を制御GNDへ共通化しない。外部24V負極と5V/USB GNDの重複結合を確認し、PCB DRC・実機帰路を検証する。F401/F402等は引き続き未確定。

## 2026-09-30 (中央回路のGit保存)

- ユーザー依頼で中央回路の保存版、SMBJ33CA採用、関連資料/PDF/検証記録/作業スクリプトをmainへコミットしoriginへpushする作業を実施。現行回路の直近検証はERC0件。
- ユーザー追加指定「一旦全部プッシュ」に従い、機構CAD・駆動基板V2・ファーム・製造出力を含む全未コミット変更を保存対象に拡張。gitignore対象の一時ファイルは既存ルールどおり除外。全体の実機/製造検証済みを意味しない。次の中央作業は現行hardware/central-board/central-boardから継続し、実測・帰路・ヒューズ等の残件を確認する。

## 2026-09-29 (クランプ更新先の訂正：現行central-board)

- ユーザーから「更新されていない」と指摘。前回はcentral-board-placement側のみ更新していた。調査でhardware/central-board/central-boardが2026-09-29 22:45保存の新しいシート構成（safety-1等）へ移行済みで、PCBも22:46に更新されていることを確認。従前の「central-boardは旧データ」という説明を撤回。この保存版を今後の作業対象とする。
- 現行safety-1.kicad_schのX401をD405 AOS SMBJ33CA / Device:D_TVS / Diode_SMD:D_SMBへ置換。新しい配置とinstance UUIDを保持。全ネットは参照名変更以外一致、D405両端=J402両端を照合。現行プロジェクトERC0→0、SVG目視確認。他の回路図・PCB・設定はハッシュ一致。
- 退避/検証: output/kicad-check/central-clamp-current-project-2026-09-29/。前回のERC4件はplacement側の結果で、現在のcentral-boardには当てはまらない。PCBへのD405追加はまだ行っていない。実機サージ/解放時間・X402帰路等の残件は継続。

## 2026-09-29 (クランプSMBJ33CA採用・KiCad反映)

- ユーザーの「それに変更」でX401仮ブロックをD405 AOS SMBJ33CA双方向TVSへ置換。J402のコイル両端へ接続。Device:D_TVS / Diode_SMD:D_SMB、Manufacturer/MPN/Datasheetを付与、parts JSON/manifestと正本資料を更新。未割当は10→9参照番号。
- 直前回答のAOS公式資料で品種を固定。SMBJ33CA: VRWM33V、VBR36.7〜40.6V、VC53.3V@11.6A、600Wは10/1000µs条件。旧候補Littelfuseの11.3Aと混用しない。AOS DO-214AA推奨ランド最小2.16×2.26mm/内側間隔最大2.74mmに対し、KiCad D_SMBは2.5×2.3mm/間隔1.8mmを照合。600W定格の銅面積・パルス・温度条件は実装時に別途満たすこと。
- export netlistはX401→D405の参照変更を除き全ネット一致、D405両端=J402両端を確認。他7回路図はハッシュ一致。ERC4→4（既存CANのみ）。SVG表示確認、PCB/PDF/ファーム変更なし。退避/公式PDF/検証: output/kicad-check/central-clamp-2026-09-29/。
- 次: 実ハーネスでQ401 OFF/NC接点開放の双方のサージ、吸収エネルギー、解放10ms以内を確認。X402帰路/F401/F402/正式コネクタ等は未確定。開いたKiCadは外部変更を再読込。

## 2026-09-29 (TN686コイル抵抗・内部保護・クランプ候補)

- ユーザー確認: TN686、24V/100A表記、コイル抵抗0.34kΩ、内部保護なし。24V時70.6mA/1.69Wを計算。販売仕様の解放10ms未満はクランプ追加後の保証と区別。ADR・要件・電源資料へ記録。
- X401の試作候補としてLittelfuse SMBJ33CA（双方向TVS、コイル両端）を調査。公式SMBJ資料でVRWM33V、VBR36.7〜40.6V、VC53.3V@11.3A確認。仮の供給上限26.4V（提示仕様110%）との和79.7VはQ401の100V以内だが、温度・配線サージ・実供給上限を含む保証ではない。
- 正式採用/回路/footprint変更なし。コイルLまたはOFF波形によるエネルギー・パルス幅確認、解放10ms以内の実測、配線長、NC開放時の接点間過渡電圧の確認が残る。X402帰路も未確定。

## 2026-09-29 (コンタクタ現物表記TN686)

- ユーザーが現物表記をTN686と回答。旧E228/1.8W/300Ω/75〜80mAの同一性が未照合となったため、ADR・中央要件・電源E-stop資料に優先注記を追加。回路の定数/部品は未変更。
- 提示ページ https://xianhuielectric.en.made-in-china.com/product/tmDphRcJBgYP/China-Relay-Module-Hongfa-Relay-Wm686-Tn686-Rl-180-12.html を閲覧。型式混載、コイル2.4W/4.8W、TVS組込み可能という記載で、現物TN686の個別仕様は未確定。追加検索で販売店Hadex掲載のTN686仕様PDF https://www.hadex.cz/spec/l620c.pdf を発見。24V/1.8W=320Ωと24V/4.8W=120Ωの行があり、注文例は2.4Wで記載に不整合あり。現物へ適用する仕様は未特定、メーカー正式性も未確認。
- 次: 本体の完全な銘板/末尾型式/コイル電圧/内部回路表示を確認し、保護素子の有無とコイル電流を確定。クランプX401・ヒューズF401の選定へつなげる。

## 2026-09-29 (中央フットプリント報告の照合)

- ユーザー提示の未割当一覧を現保存版で再集計し、C101/C104/SW211/J102/J401/J402/F401/F402/X401/X402の10参照番号と一致。J403はXH2pin footprintがあるがValue=TBDのため選定済みとは扱わない。
- 報告の「J402=別体driver 5pin」は旧仕様。現行は中央driver→コイルの2pin。転記リファレンスの旧案を履歴と明示し、現行BOM/未決表のJ401/J402を4pin/2pinへ訂正。
- X401クランプ、X402帰路結合は機能TBDであり、単に基板除外にして完了させない。SW311〜313/U101/U102/U401/TP/J210は割当済みだが、メーカー図面による照合状況と正式品選定を区別する。
- 現行central-board-placementフォルダにPCBファイルは見つからない。別のhardware/central-board/central-boardにPCBはあるが、今回の報告がいう「PCBへ反映済み」は現行プロジェクトでは確認できない。今回回路/PCBの変更なし、メーカー寸法照合・新規部品採用も未実施。
- 次: 既存基板共通化を優先して未確定品を選定。保護/帰路の設計を確定し、各footprintをメーカー図面で照合したうえで現行回路からPCBへ反映する。

## 2026-09-29 (中央：電源・CAN以外をKiCadへ配線)

- ユーザー指定によりS02B/S04/S05を配線。Teensy用途ラベル40/予約NC8を維持、D212赤ERR/D213緑PWRの誤配列を訂正。E-stop監視・buffer/MOSFET駆動・コネクタ、I2C/UART/SPI/100Ω/TVS/プルアップ、GPIO4pin×4組(J507〜J510)とJP505共通電源選択を反映。
- J401を4pinで復元。F402はLED枝保護TBD、X401はクランプTBD、X402は帰路結合TBDの明示ブロック（導通するnet tieではない）。S04は保護/帰路/正式品を確定するまで実機・製造未完了。
- netlist186端子、Teensy48pad、GPIO/LED/driver接続、レール非短絡を検証。S02A/CAN3枚はバイト一致、既存部品間ネット一致。ERC193→4（error4/warning0、対象外CANの電源未駆動）。除外設定は変更なし。変更3シートをSVG描画・目視確認。PCB/ファーム変更なし。
- parts JSON/manifestを現保存版157参照番号へ同期、目次更新。詳細 `docs/electrical/CENTRAL_NONPOWER_WIRING_2026-09-29.md`、退避/検証 `output/kicad-check/central-nonpower-wiring-2026-09-29/`。既存人間向けPDFは前回の説明版で今回は更新なし。
- 次: F401/F402、X401クランプ、X402帰路、24Vコネクタ等を確定。対象外CAN ERC4件を別途解消。開いているKiCadは古い画面を保存せず再読込する。

## 2026-09-29 (中央PDF描き直し・Teensy GPIO用途global label)

- 人間参照PDFを画像縮小方式から文字/配線のベクター描画へ作り直し。15ページ、Teensy全48端子、電源、CAN、E-stop外部配線/監視/driver、I2C/UART/SPI/GPIOを分離。最新版 `output/pdf/CENTRAL_BOARD_REV1_SCHEMATIC_2026-09-29.pdf`、生成 `tmp/pdfs/build_central_readable.py`。GPIO4pin×4組はPDFへ転記案反映、KiCad S05は今回未変更。
- 保存済みS02BへTeensy用途global labelを30個追加。使用40端子/予約NC8端子を明示。READ_SW_N→REARM_SW_N訂正、GPIO4/5の廃止済み監視割当をpinmapから除去。ラベルと干渉するC212/GNDだけ余白へ移し同名3V3で接続。既存ネットの分断なし、全48padネット照合合格。CAN3系統の既存ラベルとも接続成立。
- ERC217→194（未接続159、ラベル片端23、power未駆動6、wire端3、input未駆動3）。最終合格ではない。他シート/PCB/ファームは未変更。退避・netlist・ERC・SVG: `output/kicad-check/central-readable-2026-09-29/`。開いているKiCadは外部変更を再読込する。
- ユーザー申告: E-stopはPMD22-03-24R、X1-X2へ24Vで押下時LED点灯確認、11-12を安全ループに使用する方針。LEDは20V/0.2Wに続き24V/約0.3Wを実測（約12.5mA、1個なら2個約25mA）。接点導通/LED極性/測定個数は最終照合。J401は現行4pinを維持。未確定部品は既存基板との共通化優先で選定。
- 次: LED枝保護/F401/コイルクランプ/帰路結合点、コネクタ等をメーカー資料で選定。USB接続先/取出し経路とMatek実物を照合。GPIO4組をS05へ反映し、現保存版で未配置のJ323も要求と照合。新PDFのCAN表は保存版U311/312/313・J311〜316を表示し旧番号との差を明示。

## 2026-09-29 (中央回路の設計再開・GPIO接続案整理)

- 最新ADR・中央転記表・ピン表・保存済みS05を確認。4pin×4組の指定に対し、現行はJ507 10pinのままであることを確認。
- 既存8信号を2本ずつJ507〜J510へ分ける接続案を `docs/electrical/CENTRAL_GPIO_4PORT_HANDOFF_2026-09-29.md` に記録。JP505共通電源選択、100Ω/TVS、Teensy割当を維持する案。RefDes/組分けは実装案として区別。
- 現在: 回路/PDF/ファーム変更なし、ERC未実施。次: GPIO正式コネクタの図面照合後、S05/PDF/正本資料を同期。E-stop側はLED給電/J401極数、枝保護、クランプ、帰路接続が未確定。

## 2026-09-29 (会話保存：E-stop配線の理解整理)

- コイル励磁で主接点ON、NCボタンでコイル電流を切る構成、J401 OUT/RETURNは24Vの行き戻りでGNDではないこと、ループ監視と主接点監視の違い、LED別枝保護の役割を docs/electrical/POWER_DISTRIBUTION_AND_ESTOP.md に図付きで保存。
- LEDを24Vバスから独立給電してJ401を2pinにする案は検討段階。確定変更として扱わず、現行4pinを維持。ボタンLEDは反転点灯とのユーザー申告、内部配線は未照合。
- 現在: PDFは12ページ整理版、監視/コイルのコネクタ配線まで図示済み。次: 指摘済み汎用GPIO4pin×4組をPDF/KiCadへ反映、LED給電/J401極数・保護部品・帰路接続の確定。今回回路/PDF/ファーム変更なし。

## 2026-09-26 (E-stop監視・コイル図へコネクタ配線を追加)

- PDF7ページにJ401全4pin、外部NC1/NC2直列ループ、LED枝、R401/R402/D401/U401/R409/TP401への配線を描画。8ページにJ403の24V入力/GND、F401、J401往復、J402コイル2線、Q401への配線と監視分岐を描画。
- LED枝独立保護はF401前からJ401-3への接続を示し、保護素子とクランプはTBD表示を維持。GND帰路の結合点は未確定のまま。変更2ページを描画して目視確認。退避/PNG: output/kicad-check/central-connector-wiring-2026-09-26/。
- 今回はPDF作図修正。KiCad配線は変更なし。次: LED保護・クランプ・正式コネクタ等の未確定設計。汎用GPIO端子はユーザーから4pin×4組への訂正あり、PDF/KiCadへの反映は別途必要。

## 2026-09-26 (中央PDFを12ページの整理版へ再構成)

- 後付け16ページを機能順12ページへ再構成。日本語説明・共通ページ番号・読み方を統一。USBとVIN合流を一枚へ再描画し、コイルの24V→NC直列→コイル→Q401を連続経路で表現。ARMはE-stopページ7、JP505はI/Oページ10へ統合。未確定項目はページ12に集約。
- 図のラベル重なり・分割ランド説明・F205の重複描画を整理。U102の全10端子/NC、分圧/FLT/ILM/dVdt、C103/104/107、D101/102、TPを再描画。基板/ファーム仕様は変更なし。
- 全12ページを描画し、全体一覧と変更図を目視確認。旧16ページ版退避/PNG/抽出テキスト: output/kicad-check/central-pdf-clean-2026-09-26/。生成: tmp/pdfs/build_central_board_clean.py（旧9/26入口も整理版を生成）。次: F401/コイルクランプ/コネクタ等の未確定設計を詰める。

## 2026-09-26 (仮配置KiCadへGUI共通ARMを追記)

- 20:26:10保存版を退避。S02B/S04/トップへGUI USBとSW211の共通ARM判定、E-stop解除だけでは復帰しない、ARM後は新規RUNまでゼロ、古い要求破棄、実機adapter未完を追記。
- 最新保存で戻っていたS04の4ch監視を再度指定済み1chへ修正。消えていたSW211/R214を退避版からS02B余白へ復元し、既存C211は位置保持。部品一覧/manifestを現在の手編集回路図へ同期。退避: output/kicad-check/central-arm-placement-2026-09-26/before/。
- 電源など他の手配線を再生成しない。今回ERC/実機試験は未実施。次: KiCadを外部変更から再読込し、再保存による旧版上書きを避ける。

## 2026-09-26 (GUI共通ARM方式をPDFへ反映)

- 最新中央回路PDFを16ページへ更新。Teensy/SW211ページ6、コイルdriverページ11、目次に共通ARMを明記。ページ16にGUI/USBと物理タクト入力→Teensy共通判定→コイル許可、E-stop解除だけでは復帰しない、新規RUNまで運転ゼロ、旧要求破棄、実装未完の接続部分を記載。
- 変更4ページをPNG化して目視確認。旧版退避/描画: output/kicad-check/central-gui-arm-pdf-2026-09-26/。回路・ファーム変更なし。次: Teensy/GUI接続と実機検証。

## 2026-09-26 (本体GUIからの共通ARM仕様・判定コア追加)

- ユーザー確定: 本体GUIのARM要求とSW211タクトをTeensyの共通判定へ接続。E-stop解除のみでは復帰せず、ARM後も新規RUNまで運転ゼロ。ADR/GUI仕様/ピン表を同期し、撤回済みMOTOR_PWR_SENSE条件を除去。回路変更は不要。
- central_firmwareに判定コアを実装。実機USB/GPIOと本体GUI接続は未実装、ビルド・テスト未実施。詳細/次作業はfirmware/PROGRESS.md。

## 2026-09-26 (再アームボタン方式を維持)

- ユーザー確認: SW211はタクトスイッチのままとする。電圧切替ではなくTeensy pin6/pad8へのREARM_SW_N入力。設計上はTeensyが安全条件と新規押下エッジを判定し、MOTOR_PWR_ENを出力する。
- central_firmwareは現状ハード非依存制御コアで、安全I/O/CAN/USB/STOP・ESTOP状態機械は未実装。再アームは設計済み・実機実装未完として区別。ファーム変更なし。

## 2026-09-26 (E-stop監視を1chへ簡略化)

- ユーザー確定: ボタン個別状態は不要。仮配置S04のU401をLTV-817S 1chへ変更し、R403〜408/R410〜412、D402〜404、TP402〜405の16部品と余分なU401ユニットを削除。R401/R402/D401/R409/TP401でループ全体のみ監視。
- J401は4pin（ループ往復＋LED24V/帰路）へ変更、正式MPN未確定。J402コンタクタコイルは2線を維持。Teensy旧個別入力pad6/7は予約扱い、再割当なし。安全遮断は物理NC直列接点、フォトカプラは診断専用。
- Lite-On DS-70-96-0016 Rev.NでLTV-817S pin1 A/2 K/3 E/4 C、CTR min50%と外形を確認。標準symbolあり、SMDIP-4_W9.53mmは購入実物照合待ち。部品一覧/manifest/要件/転記表/ピン表/ADRへ反映。退避: output/kicad-check/central-estop-1ch-2026-09-26/before/。
- 最新15ページPDFもS04Aを1chへ更新し、変更ページを描画して目視確認。現在: S04は引き続き未配線。次: 1ch接続表に沿って配線、J401購入型番とU401実物footprintを確定。ファーム未変更、個別監視を参照する既存コードがあれば追従が必要。

## 2026-09-26 (中央仮配置の電源回路を修正・再確認)

- 18:40:19ユーザー保存版を退避し、S02AのU101/U102分圧・給電・GND・fault接続、F205 0.75A枝とD101/LEDを修正。S02B旧重複22部品・TP211〜213を削除し、Teensy電源/fault/残存TPを同名ネットで接続。既存配置を保持、仮配置の再生成なし。
- Part Loader eFuseの分割角ランド11/12/13/14を10/1/4/7へ整理したproject-local footprintを作成。銅箔形状は維持。U101シンボルを10端子へ修正、両eFuseへ割当。共有SamacSys libraryは変更なし。
- Netlistの主要65接続・内部6ネット・給電4枝・全eFuse端子を照合。電源シートERC0、全体455→383件（他シート未配線等）。174実部品、Ref重複0。部品JSON/manifest同期。証跡: output/kicad-check/central-power-fix-2026-09-26/REVIEW.md。
- 現在: 電源の接続修正済み。他シート、C101/C104 footprint、J102取出し、USB電流評価、PCB設計は未完。次: KiCad再読込後にラベルの混雑を整理し、未確定部品と他回路を進める。生成器で手配線原本を上書きしない。

## 2026-09-26 (Teensy表示順訂正・ユーザー作成電源回路を確認)

- ユーザー指摘により、J210仮配置シンボル右列の上から25→48を48→25へ訂正。左1→24、USB側上、GND1/VIN48を揃えUSB END表示追加。ライブラリ/cache/生成器/部品JSONへ反映。全48pinの番号と信号名、ソケットfootprint、全38インスタンスの配置/UUIDを保持。公式PJRC Rev.4と照合し、専用検査でlibrary/cache/生成器一致を確認。PDFのTeensy図は既にこの順序。記録: output/kicad-check/central-teensy-pin-order-2026-09-26/。
- 同時にユーザーがS02A電源回路を手配線。17:56:40保存版をsnapshot化し原本byte一致を確認してread-only監査。R104がOVLOでなくENへ接続、C103/C104片側未接続、F205二重/旧S02B枝Ref重複、USB回路未配線かつページ外、local label/GND名不一致を確認。電源原本は編集なし。
- Part LoaderのSamacSys TPS259470LRPWRは14番号。TI RPW0010Aの10端子/L字ランドと比較し、追加11/12/13/14は10/1/4/7の角部分割ランドとして同番号へ整理が必要。現在追加端子NC、footprint名にlibrary prefixもない。メーカー図を保存・描画して確認。
- 最新ERC486件には手配線途中・未配線シートの違反と重複注釈が混在。以前の「未接続のみ」の仮配置判定を現在の回路へ流用しない。詳細/修正先: output/kicad-check/central-power-2026-09-26/REVIEW.md。
- 次: 上記電源結線と部品重複・ライブラリ番号を修正して再照合。ユーザーが手配線を開始したため仮配置生成器で原本を再生成しない。外部変更したTeensyシンボルはエディタ再読込が必要。

## 2026-09-26 (中央駆動枝TP211〜TP213を省略)

- ユーザーの「unitごとのTPはLEDがあるので省く」指定を駆動Unit 1〜3の給電枝へ適用。仮配置S02BからTP211〜TP213を削除し、部品JSON/manifest/目次個数/README/要件/転記表/ADRを同期。LEDで給電状態を確認し、電圧測定はJ201〜J203で行う。
- 最新PDF（CENTRAL_BOARD_REV1_SCHEMATIC_2026-09-26.pdf）の4ページから3つのTPを除去、再レンダリングして確認。ODOM/Teensy/ExpansionのTP214〜TP216、主電源/CAN/USB fault等のTPは保持。
- KiCad netlist/ERCと部品照合: 178部品/181シンボル、重複なし/共有ネットなし/割当footprint実在。ERC521件は未接続493/入力未駆動13/電源未駆動15のみ。未配線段階。退避/記録: output/kicad-check/central-unit-tp-2026-09-26/。
- 次: ユーザーによる手配線とeFuse RPW footprint割当、既存未確定項目の解消を続ける。

## 2026-09-26 (F205正式型番の誤記訂正)

- ユーザーの入手性質問からメーカー資料と流通型番を再確認し、F205の1206L075/16YRを正式発注型番1206L075/16WRへ訂正。Littelfuse 1206LメーカーDS注文表とMouser/DigiKey掲載を確認。保持0.75A/耐圧16V/1206の設計意図は変更なし。
- 中央要件/転記表/回路リファレンス/HTML/未確定表、現行仮配置と部品JSON/manifest、生成器を同期。9月26日版PDFも型番訂正。旧版PDFは履歴として保持。退避: output/kicad-check/central-f205-mpn-2026-09-26/。
- 次: 1206L075/16WRで部品検索/調達。別メーカー品への変更は未実施。Teensy枝の実測負荷/突入による定格reviewは継続。

## 2026-09-26 (中央仕様変更を手配線用回路図・仮配置へ反映)

- 更新済みADR/中央要件/Rev.1転記表を読み、USB→+5V_SYS給電とGPIO電源列選択の差分を確認。`hardware/central-board-placement`へU102 TPS259470ARPWR、R107〜R112、C106〜C108、TP106、JP505の12部品を追加。電源シートをA2に拡張し、既存素子の位置・向き・UUID・プロパティを注記以外保持（変更3シートの既存105シンボルを比較）。配線は作成していない。
- USB eFuseのピンはTI TPS25947 Rev.Cと照合。GPIOはJP505 1=3V3/2=VCC_GPIO_EXT/3=5V_EXP、出荷時1-2。J507-1の電源のみ変更し、IO/TVSは3.3V固定。pad11/pin9 USB fault入力は資料通り提案扱い、pad36はNC。
- 部品JSON/manifest/Teensy対応データ/README/文書索引を更新。最新版人手転記PDFは`output/pdf/CENTRAL_BOARD_REV1_SCHEMATIC_2026-09-26.pdf`（15ページ、14 USB eFuse、15 GPIO選択）。全ページPNG化、変更ページと仮配置S02A/S05を目視確認。旧PDFは保持。
- KiCad SVG/netlist出力、181部品/184シンボル、重複なし、割当footprint実在、custom pin表一致、接続ネットなしを確認。ERC524件は未接続496/入力未駆動13/電源未駆動15のみ。未配線段階で製造用ERC合格ではない。記録/退避: `output/kicad-check/central-placement-2026-09-26/`。
- 次: ユーザーがPart LoaderでU101 `TPS259470LRPWR` / U102 `TPS259470ARPWR`のRPW 10pin QFN footprintを取得し、pad番号を照合して割当。その後PDF/転記表に沿って手配線。ヘッダ購入型番、VUSB取出し電流、コイルclamp等の既存未確定を解消する。中央旧プロジェクト/PCB/ファームは変更なし。

## 2026-09-26 (駆動V2製造前の3仕様をユーザー確認)

- J6逆順はケーブル都合の意図した配列として確定。R13=33k（5V側）/R14=22k（GND側）も確定、33kを調達予定。V2 ADC分圧比0.4、換算値をファームへ合わせる必要あり（今回ファーム変更なし）。
- C620 CANは2個のGHから各ESCへ接続し各ESCの120Ω終端をON。ESC①―駆動基板―ESC②の両端終端なので基板内終端不要で確定。旧「基板内終端欠落＝不備」の扱いを撤回。
- ADR/駆動要件/V2要件/QA/電気監査へ反映。3仕様は既存回路と整合しておりPCB・ZIP再生成不要。電気的エラー/未接続0、残る表示/ライブラリ/実装属性等は前回QAのとおり。ZIPは生成済み、基板注文はしていない。

## 2026-09-26 (駆動V2最終照合・製造ZIP作成、仕様確認待ち)

- ユーザー依頼で最新駆動V2を固定snapshotとしてERC/DRC、全pad/net、要件とメーカーpin資料を照合。原本変更なし。ERC0エラー/1警告、DRC0エラー/7警告・未接続0、別整合警告10。信号padの不一致0（NC slash表記差のみ）。
- MCU電源/VDDA/VREF・reset/HSE・TCAN・LM66100/BAT54Sの主要pin接続を監査。library差が出たU1/D2/D7/SW3/J6のpad番号/位置/寸法は標準libraryと一致。SWD PCB DNP差・RXシルク重なり等の警告は残る。
- 要確認: AMT22 J6が以前指定の全逆順（現在1=CS/2=MISO/3=GND/4=MOSI/5=SCLK/6=5V）。R13/R14は33k/22kで旧実装記録22k/10kと異なりADC換算も異なる。外部C620終端と配線形状も未確認。ユーザーへ質問済み、勝手な回路変更なし。
- C620基板内終端なしを単独で回路ミスとは断定しない。駆動基板がC6202台の間で外部両端終端なら基板終端不要、ハーネスを含めた照合が必要。
- output/manufacturing/unit-v2-2026-09-26/unit-v2-2026-09-26-NOT_RELEASED.zipを作成。4層1.6mm、外形最大45×45mm、Gerber11+job+PTH/NPTH=14files、PTH107/NPTH6。展開byte/層/外形/穴/プレビュー照合済み。QA-NOT_RELEASED.mdとelectrical-audit.md参照。
- 次: 上記3仕様を確認し、必要なら回路/資料/ファーム換算を整合してZIP再生成。発注は未実施。ZIP生成を設計合格と同一視しない。

## 2026-09-25 (駆動V2シルク参照番号を非表示)

- ユーザーの新規配置配線完了後の依頼で駆動V2 PCBを更新。開いているunit-board-v2と最新保存時刻22:55:11から対象を確認。
- F.SilkSのReference表示55件を非表示。保存読戻しでF/B.SilkS参照表示0。部品番号情報、製品名など他文字、配置、pad/net、配線、zoneは保持しfingerprint一致を確認。
- 退避/記録: output/kicad-check/unit-v2-2026-09-25/hide-silk-refs/。表示変更だけなのでERC/DRC再実行なし。ODOMは未変更。次: PCBを開き直して確認、電気的検査は別途実施。

## 2026-09-25 (駆動V2 C620 CAN終端の実装漏れを確認)

- ユーザーの終端有無質問を受け、最新駆動V2 netlistとPCB padネットを確認。C620_CAN_H/Lに接続されるのはU5/D2/J4/J5のみで、基板内終端抵抗はない。
- R1=120RとSW1は中央CAN COMM_A/B側の終端。CARRIER_BOARD_REQUIREMENTS.mdのC620終端120Ω+スライドスイッチ部品表に対し、回路図/PCB未反映。
- 回路図/PCBは今回変更なし。次: C620側/ハーネスの終端有無を踏まえて駆動V2の終端追加を検討。今回生成した製造ZIPはODOM V2で、C620バスは対象外。

## 2026-09-25 (ODOM V2製造ZIP出力・検査残件あり)

- ユーザー依頼で最新保存PCBの固定snapshotから4層Gerber・PTH/NPTHドリルを出力し、output/manufacturing/odometry-v2-2026-09-25/odometry-v2-2026-09-25-NOT_RELEASED.zipを作成。中断後再開時も原本PCBとsnapshotのSHA256一致を確認。
- ZIPは11 Gerber+job+2 drillの14ファイル。展開内容と出力ファイルのbyte一致、4銅箔層、外形中心線65×30mm、PTH113穴/NPTH8穴を検証。原本変更・注文はしていない。
- 最新未接続0。DRC8件（J8固定pad端間隔2、孤立GND、library形状/参照警告等）、別parity7、ERC0エラー/FP警告2が残り、製造検査合格扱いではない。QA-NOT_RELEASED.mdに残件記載。
- 次: J8銅箔端間隔0.225mmと製造条件、library/実装属性等の残件を確認してから発注判断。ZIPは生成済みで、発注は未実施。

## 2026-09-25 (ODOM V2シルク参照番号を非表示)

- ユーザー指定でODOM V2 PCBのF/B.SilkS上のReference表示22件を非表示。保存読戻しで表示参照0件を確認。
- Ref情報、他field、信号表示、pad/net、配置、配線、zoneは保持。変更前後fingerprint一致を確認。表示変更のみのためERC/DRC再実行なし。
- 退避/検証記録: output/kicad-check/odometry-v2-2026-09-25/hide-silk-refs/。PCBを開き直すと反映される。電気的残件は前回検査を参照。

## 2026-09-25 (ODOM V2再確認2: DRC7+未接続1)

- 最新保存PCBをread-only検査。前回DRC8+未接続3から7+未接続1へ改善。U1 GND/3.3V未接続とR9入力のdangling viaは解消。
- 残り: J8固定pad4/5の端間隔0.225mm（要求0.5）、3.3V dangling track、孤立GND、SW3/J7/U7 library差。未接続1は3.3V配線(104.725,104.7352)と(109.475,103.1852)間。
- ERC0エラー/FP警告2、別parity警告6は継続。pad機能不一致0、規則/除外変更なし。原本編集なし。
- 詳細: output/kicad-check/odometry-v2-2026-09-25/recheck-02/recheck.md。次は残る3.3V接続とJ8基板端間隔を修正。

## 2026-09-25 (ODOM V2再確認: DRC8+未接続3)

- ユーザーの修正後をread-only再検査。前回DRC20+未接続4から8+未接続3へ改善。配線間隔/線幅違反0。ERCエラー0/footprint参照警告2、回路図整合の別警告6は継続。規則/除外の変更なし。
- 残件: J8固定padの端間隔2、dangling track/via各1、孤立GND1、library差3。未接続はU1.12 GND、U1.32 3V3、3V3配線の一部。座標はoutput/kicad-check/odometry-v2-2026-09-25/recheck-01/recheck.md。
- エンコーダJ4/J5/J6 1=A/2=+5V/3=B/4=GNDはねじれ防止の意図した変更とユーザー確認。ADR・ODOM要件・ピン割当・V2要件に明記し、旧配列との差を不具合から除外。SWD/CAN/UART/encoderの回路図とPCB接続一致。
- PCB/回路図は今回変更なし。次: 電源/GNDの未接続3件とJ8端間隔を修正する。

## 2026-09-25 (ODOM V2: 保存後の原本へ修正反映)

- ユーザー「保存したから反映して」に従い最新ファイルを退避。PCBは前回baselineと同一、回路図は更新済み。ベタ再充填・LED線幅15本修正・不要枝削除を原本PCBへ反映し、SWD J3のDNPを最新回路図に合わせて解除。
- DRC20+未接続4。ERC0エラー/2警告（J3/J8 footprint library名未指定）。整合検査の別6警告はfootprint ID差2、CAN J8 DNP差1、REF**取付穴extra/duplicate3。規則緩和/除外追加なし。
- 新回路図とPCBのRef/UUID、電気的接続は一致（U5 NCエスケープ差のみ）。J3=SWD/J8=CAN/J9=UART。ユーザーが入力RC6個を削除、encoder J4/J5/J6を1=A/2=5V/3=B/4=GNDに合わせたため旧不一致指摘は解消、資料との仕様差として残した。
- 最新一覧: output/kicad-check/odometry-v2-2026-09-25/REVIEW.md。退避/反映後検査はapplied/。次は未接続4件・配線/端間隔・局所100nF・library/DNP整合を解消する。まだ製造不可。

## 2026-09-25 (ODOM V2 PCB初回監査・修正候補)

- ユーザーからPCB設計完了とエラー一覧/可能な修正依頼。保存済みデータを退避・監査し、output/kicad-check/odometry-v2-2026-09-25/REVIEW.mdへ一覧化。
- ERC0。原本DRC62+未接続4。別candidate PCBへベタ再充填・LED線幅15本0.175→0.200mm・不要短枝線除去を行い、DRC20+未接続4へ削減。原本PCB/回路図は変更していない。
- 残り: clearance10、edge5、孤立ベタ1、lib差4、未接続4。規則緩和/除外追加は行わない。
- 保存済み回路図/PCB間でSWDとCANのRef/UUID、J4/J5/J6のピン割当、入力RC6個等に不一致。PCB SWD J3がDNP。U3/U7の直近100nFも不足。UART J9とbuffer電源padネット割当は一致。
- 回路図エディタに未保存マークあり、保存/終了を質問中。最新保存後に再照合して候補修正を原本へ取り込む必要がある。候補も製造不可。詳細・snapshot・修正候補は同出力フォルダへ保存。

## 2026-09-23 (駆動/ODOM V2: UARTを3pinヘッダ化)

- ユーザー指定で両V2回路図のUART用TP901/902/903を除去し、J9へ置換。共通1=GND、2=MCU TX、3=MCU RX、3.3Vロジック、電源ピンなし。
- Connector_Generic:Conn_01x03とConnector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Verticalを使用。2.54mmピッチのスルーホールで必要時だけヘッダ実装可。
- 駆動J9.2=U4 PA2/pin14、J9.3=PA3/pin17。ODOM J9.2=U1 PA2/pin16、J9.3=PA3/pin17。10pin SWDとODOMバッファ電源修正は維持。
- 両基板ERCエラー0/警告0。旧TP/新J9を除く接続集合は変更前後で一致（駆動77、ODOM85）。検証記録はoutput/kicad-check/v2/{unit,odometry}/uart-header-check.md。
- 今回の対象は回路図で、PCB配置・配線はユーザー担当。次: 変更後回路図を開き直し、PCBへJ9を反映する。SWDの正式ヘッダfootprint選定は残る。

## 2026-09-23 (ODOM V2: 10pin変更の再反映)

- ユーザーから変更が見えないと報告。実ファイルを読むと、19:48:22の保存時点でJ8がGH6へ戻り、V2のライブラリ参照表も無くなっていた。原因は断定しない。
- 現状態を退避し、他の接続を維持してJ8 10pin/UART TPを再反映。ユーザーよりエディタを閉じたと確認。専用symbol/footprintの参照表を復元。
- 保存後の実ファイル読戻し、ERCエラー0/警告0、U3/U7/U9 pin2=GND/pin5=PWR_3.3Vを確認。V1とPCBの編集は行わない。
- 次: hardware/odometry-board-v2/Oddom board.kicad_schを開き直してJ8を確認。PCBはユーザー担当、正式10pinヘッダのfootprintは未選定。

## 2026-09-23 (ODOM V2: J8を10pin SWDへ変更)

- ユーザー指定でhardware/odometry-board-v2/Oddom board.kicad_schのJ8を旧GH6からCortex Debug 10pinへ変更。pin1=PWR_3.3V(VTref)、2=PA13/U1.46、3/5/9=GND、4=PA14/U1.49、6=PB3/U1.55(SWO)、7/8=NC、10=NRST/U1.7。MCUのデジタルVDDと同じレールをVTrefに使用。
- UARTはTP901=USART2_TX(U1.16)、TP902=USART2_RX(U1.17)、TP903=GNDへ分離。既存U3/U7/U9電源修正を維持。
- ERCエラー0/警告0。変更対象を除いた82接続集合が変更前と一致し、回路図PDFも目視確認。レポートはoutput/kicad-check/v2/odometry/swd-10pin-check.md。
- V1とPCBは変更しない作業範囲を維持。J8 footprintは正式ヘッダ/キー/ケーブル未選定のため空欄。
- 次: ヘッダ/ケーブル適合を確定し、ユーザー側でPCBへ同期・配置・配線する。10pin SWD回路図対応は駆動V2とODOM V2の両方完了。残りTPとCAN2pin対象の確認は別作業。

## 2026-09-23 (駆動V2: エンコーダ端子・SWD確認、LED配置方針)

- ユーザー指定のAMT22端子順を駆動V2のJ6で再照合。1=+5V、2=SCLK(R15経由PC10)、3=MOSI(R16経由PC12)、4=GND、5=MISO(R17経由PC11)、6=CHIP SELECT(R18経由PD2)で既に一致し、並べ替えは不要。
- ST-LINK V3用10pin指定を再確認。既存V2 J7は1=VTref(デジタル3.3V)、2=SWDIO、3/5/9=GND、4=SWCLK、6=SWO、7/8=NC、10=NRST。正式コネクタ/ケーブルの機構適合確認は未完了。
- PWR/RUN/COMM/ERRを一か所へまとめる配置方針をADR/V2要件に追加。PCBはユーザー担当で、AIは回路図・接続確認を担当する。
- CAN 2pin化の追加指定あり。駆動V2の中央用J2/J3・C620用J4/J5の両方か、中央用だけかを確認中。現時点ではCAN回路図/PCBの変更なし。
- 次: CAN対象の回答後にGH横挿し2pinへ回路図変更し、ERC・ネット接続を再照合する。V1実機はCAN確認中。

## 2026-09-23 (V2着手前: ODOMバッファのfootprint照合)

- ユーザー指定でSOT-23-6を先に確認。ODOM U3/U7/U9の設計指定はSN74LVC2G17DBVR。TI公式SCES381N/DBV0006AはSOT-23-6、端子pitch 0.95mmで、KiCad割当のパッケージ種別・pitch・番号配置と整合する。
- TI推奨ランド例とKiCad標準ランドは寸法が同一ではない。実購入品の末尾型番は未確認で、DCK版等との取り違えは別途照合が必要。今回は回路図/PCB変更なし。
- 次: 手元品の正式型番と照合し、V2のSWD共通化・測定TP追加へ進む。V1はユーザーがCAN確認中。


## 2026-09-23 (現在地訂正: CAN確認中)

- ユーザーより「今CANの確認中」と訂正。現在の実機作業はCAN確認。前の記録からAMT102手回しを直近作業と推定した案内を撤回する。
- CANの対象基板/バス、送受信結果、他機能の確認結果はこの報告だけでは確定しない。
- 次: 現在のCAN確認を継続し、結果・不具合・ジャンパ修正を記録してV2設計へ反映する。

## 2026-09-23 (進行方針: V1で機能確認、V2で改良を並行)

### やったこと・現在の状態

- ユーザーとV1実機の機能確認を継続しながらV2を改良する方針で合意し、ADR/V2要件へ記録した。
- V1の個体/ファーム/ジャンパ/実測結果を残してV2修正台帳へ反映する。検証中のV1から高価なICを先に回収しない。
- 本区切りは方針記録のみ。実機通電・ファーム書き込み・回路図/PCB変更は実施していない。

### 次の作業

1. ODOM V1のAMT102を手回しし、正逆カウント変化を確認する。記録上、F405の書込/実行/LED確認は済み、エンコーダ機能の成立は未確認。
2. カウントが変わらなければ、センサ5V・A/B→バッファ電源/出力→MCU入力の順に実測して切り分ける。
3. 駆動V1も電源/SWD→AMT22→CAN→統合の段階で確認し、結果をV2のSWD/TP/接続修正へ反映する。
4. V2設計と中央の人手KiCad転記を並行し、機能に関わる未解決点を整理してから次回3種類の製造データを確定する。


## 2026-09-23 (最終方針: CAN横挿しGH3・主接点専用監視なし)

- ユーザー指定でCANコネクタは横挿しJST GH3（1 COMM_A / 2 COMM_B / 3 GND）に確定。同日の駆動/ODOM CAN2pin案を撤回。既存汎用4pinとC620純正ハーネスは別仕様。
- コンタクタ主接点の専用監視を今回省略する方針で合意。C620のCAN応答消失を駆動MCUが検知して中央へ送る補助診断とし、表示は「OFF指令中・C620応答なし」。無応答を遮断成功や溶着検出とみなさず、中央通信断は情報不明として区別する。
- ハードNC E-stop遮断、起動/reset/Hi-Z OFF、明示再アーム、E-stopループ/ボタン補助接点の監視は維持。CONTACTOR_STATUS_N/主接点後24V監視を追加しない。
- ADR・中央要件/転記注記・一括発注計画・V2要件を同期。中央PDF（2026-09-23版、13ページ）の該当箇所も更新し、変更ページを再レンダリング・目視確認。ファーム/GUI/中央KiCad/PCBは未変更。
- 次: 残るコイルclamp・ヒューズ・24V帰路/コイル端子詳細を確定し、人手でKiCadへ転記する。CANシリーズ/極数/向きと主接点監視の要否は未確定から外す。


## 2026-09-23 (中央回路図PDF改版・Teensyソケット寸法訂正)

### やったこと

- ユーザーは中央KiCadの自動編集でなく、見ながら手で転記できる回路図PDFを指定。既存PDFの読みやすさ改善も指定。軽量サブエージェントへ接続照合・PDF作成・フットプリント検証を委譲した。
- 次回PCBの範囲を駆動V2/ODOM V2/中央の3種類とし、中央給電CAN1/3を2pin、別電源LED/スイッチングCANを3pinへ変更。電源2pinとの誤挿入防止とGND共通化条件を計画書へ明記。
- コンタクタ励磁回路を中央へ統合する基本案へ更新。ハードNC E-stop・起動OFF・Teensy直接許可は維持。正式clamp/コネクタ/帰路は未確定を明示する。
- **PJRC公式寸法図で誤記訂正**: Teensy基板幅17.78mmとソケット列中心間15.24mmが混同されていた。関連6資料とADRを訂正。
- `hardware/lib/DifferentialSwerve.pretty/Teensy41_Socket_2x24.kicad_mod`を新規作成。48pad一意、2.54mm pitch、15.24mm列中心間、USB側pad1=GND/pad48=VINを公式ピンカードと照合し、KiCad読込/SVG目視確認。中央PCBへは未配置。
- 専用footprintの説明は`hardware/lib/TEENSY41_SOCKET_FOOTPRINT.md`。既存24pinシンボル2個それぞれへ一体footprintを割り当てず、使用時は1個の48pinシンボルと対応させる。

### 現在の状態・次の作業

- 中央KiCad回路図/PCBは今回変更していない。既存PCBのソケット2列配置は寸法が合わないため、PCB着手時に修正が必要。
- footprintの穴径1.0mmはKiCad標準ソケット基準。購入ソケットの端子径・1:1印刷・実物適合、Teensy下部/USB/microSD空間を確認してから製造する。
- 最終出力は`output/pdf/CENTRAL_BOARD_REV1_SCHEMATIC_2026-09-23.pdf`（A3横13ページ）。生成元`tmp/pdfs/build_central_board_rev1_schematic_2026_09_23.py`、変更記録`docs/electrical/CENTRAL_BOARD_REV1_PDF_CHANGELOG_2026-09-23.md`。旧PDFを保存し、電源/eFuse/USB/分配を分割した独立図へ再描画。全ページをPNG化し、独立レビューと修正を実施。
- 未確定はCAN/コイル端子MPN、F401/clamp定数・過渡/解放時間、24V帰路結合、VUSB取り出し/実ソケット適合等。KiCad手動転記時に該当箇所を確定する。基板発注・部品購入は未実施。


## 2026-09-23 (駆動基板V2: SWD回路図とUART TP)

### やったこと

- `hardware/unit-board-v2/unit-board.kicad_sch`の旧GH6デバッグJ7をCortex Debug 1.27mm 2×5配列に置換。J7 pin1=MCUデジタル3.3VのVTref、2=SWDIO(U4 PA13/pin49)、3/5/9=GND、4=SWCLK(PA14/pin50)、6=SWO(PB3/pin56)、7/8=NC、10=NRST(pin7)。
- UARTを別のTP901(TX=PA2/pin14)、TP902(RX=PA3/pin17)、TP903(GND)へ分離。旧デバッグ枠と見出しを図面から除去。
- KiCad ERCは0エラー/0警告。XML netlistでJ7と新TP以外の既存75ネットの接続集合がV2分岐時の基準と完全一致。回路図PDFのルートページを目視確認。V1回路図/PCBは変更なし。

### 現在の状態・次の作業

- J7の正式MPN、キー形状、嵌合ケーブル、フットプリントは未選定。回路図Footprintは意図的に空欄。V2 PCBは旧GH6のままで、回路図同期・配置・配線と全pad照合が必要。製造不可。
- UART以外の測定TP、SWDコネクタの機構確認、PCB ERC/DRC・実装検査を続ける。

## 2026-09-23 (駆動/ODOM V2着手: デバッグ改善要件・作業データ分離)

### やったこと

- ユーザーのV1反省を`docs/electrical/UNIT_ODOMETRY_V2_REQUIREMENTS.md`へ具体化。VTref付き共通SWD、UART別TP、Pin1/キー/測定点、段階bring-up、回収部品と予備在庫、発注前の回路図/PCB全pin照合を定義。
- V2基本案を1.27mm 2×5 Cortex Debugとし、ST UM2910のMIPI10/STDC14対応表を照合。正式コネクタMPN/ケーブルは未確定。
- `hardware/unit-board-v2/`と`hardware/odometry-board-v2/`へ保存済み作業ツリーから分岐。元の18ファイルはSHA256で変更なしを確認。基準は`hardware/v2-baseline-manifest.json`。
- ODOM共有`AMT102_input.kicad_sch`に74LVC2G17のunit Cを追加し、U3/U7/U9のpin5=PWR_3.3V、pin2=GNDを接続。TI SCES381Nでpinout照合。ERCはエラー3/警告3→0。XML netlistで6電源pinの接続を検証。
- 駆動は複製時ERC 0。レポートは`output/kicad-check/v2-baseline/`と`output/kicad-check/v2/odometry/`。
- 9/22 firmware記録から、V3MINIEによるF405書込/LED成功、バッファ電源ジャンパ施工済み、AMT入力の切り分け継続中を確認。V1の未解決実装問題をV2で根拠なく回路変更しない。

### 現在の状態

- V2は設計途中。SWD/TPの回路置換、ODOM電源のPCB反映・配線、DRC/製造検証は未完了。PCBにはV1の旧配線が残るため発注不可。
- ODOM PCBのU3/U7/U9 pad2/5が未割当のままであることを確認。回路図ERC 0はPCB修正完了を意味しない。
- 元のV1 KiCadデータやユーザー作業中の変更を維持。両プロジェクトに状態READMEを配置。

### 次の作業

1. キー付きSWDヘッダ/接続ケーブルのMPNとメーカー図面・機構スペースを照合し、両回路図へ反映する。
2. UART/電源/CAN/センサTPを追加し、ODOM各バッファの100nFを確認する。
3. その他のジャンパ接続元/先をユーザー記録と照合して修正台帳へ追加。
4. PCBを回路図へ同期し再配置・配線。ERC/DRCと全IC電源pad/回路図対PCB照合後に製造データを生成する。


## 2026-09-21 (実装前チェック: ODOM基板 74LVC2G17電源未接続を発見・組立資料生成)

### やったこと

- 部品着荷を受け、駆動(unit)基板とオドメトリ(ODOM)基板の実装着手前監査を行った。
- `kicad_pcb`のパッド単位でネット未割当と1パッドのみのネットを機械的に抽出した。
  - unit基板(`hardware/unit-board/unit-board.kicad_pcb`): 未接続はGHコネクタの取付脚(MP)のみで正常。
    1パッドネットは未使用の`I2C_SDA`/`I2C_SCL`/`SWO`(U4のみ)で実害なし。
  - **ODOM基板: U3/U7/U9(74LVC2G17)のpad 2(GND)とpad 5(VCC)が全て未接続**。
    発注に使ったコミット`bcd22f1`(2026-07-29のGerber生成元)の`.kicad_pcb`でも同じ状態のため、
    届いた実基板も同じと判断。2026-07-26に回路図側でunit3(電源)を追加した修正が、
    PCBへ`Update PCB from Schematic`されないままGerberが出ている。
  - AMT102 3ch全てがこのバッファ経由(J4/J5/J6 pin1=PWR_5Vで5V出力を3.3Vへ受け直す構成)のため、
    未修正だとエンコーダ入力が全滅する。KiCad DRCの「unconnected pads 0」はネット無しパッドを
    検出しないので、DRCレポートでは気付けない。
- ジャンパ候補位置を抽出した(mm、PCB座標)。U3@(119.6,95.0)/U7@(77.7,102.4)/U9@(110.4,95.1)。
  - GND: 各バッファ隣のDNPコンデンサのGND側パッド(U3=C15/C17 pad2、U7=C23/C24 pad2、U9=C25/C26 pad2)が空きパッドとして使える(約2〜4mm)。
  - 3V3: 最寄りの`PWR_3.3V`ビアはU3=(128.275,104.0)約12.5mm、U7=(80.275,96.8)約6.1mm、U9=(109.475,100.775)約5.8mm。
- 組立用資料を生成した。
  - `output/assembly/unit-board-placement-refdes.pdf`、`output/assembly/odometry-board-placement-refdes.pdf`
    (F.Fab+Edge.Cuts+Courtyard、RefDesのみ、パッド番号表示、DNPは×印)
  - `output/assembly/unit-board-assembly-top.pdf`、`output/assembly/odometry-board-assembly-top.pdf`(値付き)
  - `output/assembly/odometry-board-position.csv`(ODOMの実装座標。unit基板は既存の`output/fabrication/unit-board-revA/unit-board-position.csv`)
- 基板寸法/構成: unit 45.0x45.0mm、ODOM 65.0x27.5mm。両方とも4層1.6mm・内層GNDプレーン・
  裏面実装部品0・裏面ペースト開口0(unitはTHTパッド0、ODOMはJ4/J5/J6/J7のXHのみTHT)。
- BOMと現物の型番差異を確認: `TLV1117LV33DCYR`→`TLV76133DCYR`、`ECS-80-8-33Q-JES-TR`→`FC3BAEBDI8.0-T1`、
  `A6S-3104-H`→`DS04-254-1-03BK-SMT`、`BAT54SLT1G`→`BAT54S-HF`。
  `.kicad_pcb`のValueは更新済みだがfootprintは旧品のまま。特にDIPスイッチは別メーカー別形状のため、
  ペースト印刷前に裸基板で仮置きしてランドの一致を確認する必要がある。

- 実装作業手順書PDFを作成した。`output/pdf/BOARD_ASSEMBLY_PROCEDURE_2026-09-21.pdf`
  (A4横9ページ、生成`tmp/assembly/build_assembly_procedure.py`)。
  p1表紙/対象基板、p2着手前チェック3件、p3 Sn63Pb37プロファイル+ドラッグはんだ、p4チェックリスト式実装手順、
  p5ジャンパ施工図(配線イメージ図つき)、p6通電bring-up、p7極性確認/参照、p8-9配置図。
  `PROJECT_DOCUMENT_INDEX.md`へ9.98として追加。
- **ハンダと表面処理を確定**: 当初はユーザー所有の`Sn42Bi58`(融点138℃、低温鉛フリー)前提で書いたが、
  BiはPbと混ざると Sn-Pb-Bi 三元共晶(約96℃)を作るため、表面処理が有鉛HASLだと使えない。
  ユーザーが実基板を確認して**有鉛HASL**と判明したため、**`Sn63Pb37`(融点183℃)**へ切替えて手順書を作り直した。
  有鉛HASL + Sn63Pb37 は濡れの点で最良の組合せで、合金の相性問題は消滅した。
  なお発注時の表面処理はリポジトリに記録が無く(2026-07-29の「次の作業」以来未決着)、今回実物確認で決着した。
- リフロープロファイル(基板温度基準): 予熱130〜150℃×90〜120秒 → ピーク200〜215℃(183℃超えで45〜75秒) →
  自然冷却。プレート設定は基板温度より10〜20℃高めが目安(4層1.6mm・内層GNDプレーンのため)。
- **5V監視の分圧を変更(2026-09-21確定)**: 実装時にR13の33kΩの現物が無かったため、在庫のある値で
  **R13=22kΩ(5V側) / R14=10kΩ(GND側)**へ組み替えた。分圧比0.400→0.3125、5.00V入力時のADC電圧
  2.000V→1.5625V、測定上限8.25V→10.56V、分圧電流91µA→156µA。過電圧クランプはD7(BAT54S-HF)が
  担うため保護性能は変化しない。在庫は10kΩ 10個(R4で4個使用)、22kΩ 10個なので4枚分を賄える。
  22kΩ/22kΩ(比0.5)案も成立するが、22kΩ在庫をほぼ使い切るため不採用。
  **ファームのADCスケールは`Vin = raw/4095*3.3/0.3125`**。`firmware/src/main.c`の`send_status3()`へ
  コメントで明記した(ADC自体は未実装)。
  反映先: `hardware/unit-board/5V monitoring.kicad_sch`、`unit-board.kicad_pcb`のValue、
  `ARCHITECTURE_DECISIONS.md`、`CARRIER_BOARD_REQUIREMENTS.md`(2箇所)、
  `UNIT_BOARD_SCHEMATIC_REFERENCE.md`(R304/R305表記の3箇所)。
  変更後に`kicad-cli sch erc`で駆動基板0件を確認し、配置図/座標CSV/フラット結線表/実装手順書PDFを再生成した。
- 作業中に参照する回路図資料を3種類整備した。
  1. `output/pdf/UNIT_BOARD_SCHEMATIC_KICAD_2026-09-21.pdf`(6ページ)、
     `output/pdf/ODOMETRY_BOARD_SCHEMATIC_KICAD_2026-09-21.pdf`(5ページ) — `kicad-cli sch export pdf`で
     実回路図をそのまま出力。正確だが階層シート構成で追いづらい。
  2. `output/pdf/BOARD_FLAT_NETLIST_2026-09-21.pdf`(5ページ、生成`tmp/assembly/build_flat_netlist.py`) —
     **階層を潰したフラット結線表**。製造された`.kicad_pcb`のネットリストから、MCU全64ピン→ネット、
     ネット→接続ピン(RefDes.pad(ピン名))、部品一覧を起こす。RefDes・ピン番号が実基板シルクと完全一致するので
     テスターを当てながら使える。ネット未割当パッドの検出結果も各基板の末尾に出力する
     (unit=無し、ODOM=U3.2/U3.5/U7.2/U7.5/U9.2/U9.5)。
  3. 既存の`docs/electrical/UNIT_BOARD_SCHEMATIC_WITH_BOM.pdf`等(2026-07-21) — 機能別1ページで読みやすいが、
     RefDesが旧番号体系(U301/U401/J401…)で実基板(U4/U3/U5/J2-J5…)と**一致しない**。参照時は注意。
- **追加で判明**: ODOM基板の74LVC2G17は、PCBだけでなく**回路図側でもunit 3(VCC/GND)が未配置**
  (`AMT102_input.kicad_sch`に配置されているのはunit 1とunit 2のみ)。2026-07-26のエントリにある
  「unit3を新規配置しERC 0件」は現在のワーキングツリーの内容と一致しない。2026-09-07に記録した
  ERCエラー3件(電源unit C未配置)が現状の正しい姿。Rev.B以降では回路図→PCBの順で修正が必要。
- HASLはパッドが平坦でないためステンシルが密着せず、LQFP64(0.5mmピッチ)で印刷ブリッジが出やすい。
  対策(捨て基板で囲う/スキージ45°1回/印刷直後のルーペ確認)と、逃げ道としてLQFP64のみ
  フラックス+ドラッグはんだで手付けする手順を手順書へ入れた。

### 現在の状態

- 実装未着手。ODOM基板は上記バッファ電源のジャンパ対応が前提。unit基板は製造データ上の阻害要因なし。
- 現行ファームはHSI 16MHz動作でLED_RUN=PA5(NUCLEOと同じピン)のため、unit基板の初回生存確認に流用できる。
  F405 ODOM基板用のファームは未着手。

### 次の作業

1. 実基板でU3/U7/U9 pin5-3V3、pin2-GNDの導通をテスターで確認し、ジャンパ要否を確定する。
2. DIPスイッチ(DS04-254-1-03BK-SMT)とその他置換品を裸基板へ仮置きしてランド適合を確認する。
3. unit基板1枚を先行実装し、電流制限電源で5V→3.3V、SWD Device ID、PA5点滅まで確認する。
4. ODOM基板を実装し、ジャンパ後にAMT102 A/B波形をバッファ出力で確認する。
5. ODOM回路図の`AMT102_input.kicad_sch`へ74LVC2G17のunit 3(VCC=PWR_3.3V / GND)を配置してERC 0件にし、
   PCBへUpdate PCB from Schematicを流す(Rev.B用。今回の実基板はジャンパで対応)。

## 2026-09-17 (24VアクチュエータCANノード Rev.A 人が読む回路図PDF・訂正と提案)

- `output/pdf/ACTUATOR_CAN_NODE_REV_A_BLOCK_DIAGRAM_AND_BOM_2026-09-17.pdf`(ブロック図+暫定BOM)を、LEDノードと同じ粒度の部品・ピン番号・ネット名付き回路図 `output/pdf/ACTUATOR_CAN_NODE_REV_A_SCHEMATIC_2026-09-17.pdf`(A3横9ページ: S01全体/訂正一覧、S02入力保護/GNDスター/Buck/LDO/24Vセンス、S03 F303K8全32pin+TIM AF、S04 CAN、S05 OUT2-4 (AHCT125+IRLML0100)、S06 DRV8251A、S07 分離式CONTACTOR_DRIVER、S08 KiCad割当/BOM数量、S09 ERC非検出13項目+未確定11件)に描き直した。生成は`tmp/actuator-node/build_actuator_rev_a_schematic.py`。PNG化→目視→修正を5周。
- データシート直接照合: TI DRV8251A SLVSFU6(DDA pin 1 IPROPI/2 IN2/3 IN1/4 VREF/5 VM/6 OUT1/7 GND/8 OUT2、`ITRIP×AIPROPI=VREF/RIPROPI`、AIPROPI 1575µA/A、VREF 0〜3.6V、IN内蔵100k PD)、SN74AHCT125 SCLS264R(PW 14pin)、TCAN1051-Q1 SLLSET0D、ESD2CAN24-Q1 SLVSFW5D、Infineon IRLML0100(1G 2S 3D、RDS(on) max 235mΩ@4.5V)。STM32F303K8はst.comに繋がらないため、ST公式GitHub `STM32_open_pin_data` の`STM32F303K(6-8)Tx.xml`とGPIO modes XMLでピン番号とAF番号を取得(LEDノードのU201ピン表もこれで裏付け、転記表へ注記)。
- 訂正: LMR51606のMPN/ピン順/FB分圧(LEDノードと同じ誤り)を要件書§2へ反映。前版ブロック図のRefDes重複(J501がSWDとMOTORの両方)を解消し、SWD=J201、MOTOR=J501、OUT1タブ=U601/Q601/J601/J602/J603とした。
- 提案(未承認、要件書に PROPOSAL として追記): OUT1〜4=PA6/PA7/PB0/PB1(TIM3_CH1〜4 AF2)で§9-1のSTOPを解消案。PA9 service inputはSWDヘッダのUART(PA9/PA10)と衝突するため、SERVICE_IN=PB5、LED_COMM/FAULT=PB3/PB4、PWR LEDは3.3V直結。GND_PWR/GND_CTRLはNT101で1点結合。
- 新たに見つけた正本内の矛盾: §4「未分離時ESTOP_LOOP_RETURNは未接続」と「VIN_ACTがタブを渡る」が両立しない(未分離OUT1負荷の24V供給元が不明)。PDFでは24Vタブ橋を破線の解釈として描き、要件書に未解決注記。 また中央基板Rev.1転記表のJ402-4は`GND_CTRL`、本要件書のパッド4は`GND_PWR`で不一致(未確定#12)。
- 次: (1) 未確定#1〜#3(GPIO/PA9/LED割当)と#6(24Vタブ橋)をユーザー判断で確定 → (2) 入力段・RIPROPI・clamp・コネクタのSTOPは実測後 → (3) 自作symbol(LMR51606XDBVR/TCAN1051VDRQ1/ESD2CAN24DBZRQ1/DRV8251ADDA)を作成 → (4) KiCad転記+`kicad-check`。

## 2026-09-17 (中央基板Rev.1 PDFのコンタクタ制御境界訂正)

### やったこと

- `output/pdf/CENTRAL_BOARD_REV1_SCHEMATIC_2026-09-14.pdf`の旧表現「アクチュエータCANノードがCAN指令でコンタクタを励磁」を削除し、中央Teensyの`MOTOR_PWR_EN` 3.3V ON/OFFを別体`CONTACTOR_DRIVER`へ直接渡す構成へ訂正した。
- S01/S02B/S04/S06/S07を更新し、Teensy pin 2、J402 5線interface、ハードNCループ、別体gate buffer/low-side MOSFET、Reset/Hi-Z時OFFの関係を明記した。
- `ARCHITECTURE_DECISIONS.md`、`CENTRAL_BOARD_REV1_CONSTITUTION.md`、`CENTRAL_BOARD_REV1_KICAD_ENTRY_REFERENCE.md`、PDF生成スクリプトを同じ境界へ同期した。

### 現在の状態

- 中央PCBは24VコイルMOSFETを持たず、3.3V許可信号だけを出力する。E228 24Vコイルの励磁MOSFET/clampは別体`CONTACTOR_DRIVER`側に置き、コンタクタ制御はCANノードを経由しない。
- PDFは8ページを再生成し、全ページのレンダリング、主要ページの文字切れ・重なり、旧表現の残存なしを確認済み。

### 次の作業

1. J402の正式コネクタ型式とpin順、`CONTACTOR_STATUS_N`の実装有無を別体driver回路図と同時に確定する。
2. KiCad転記時に`MOTOR_PWR_EN`の起動時Low、driver入力/gate pulldown、Reset/Hi-Z時Q1 OFFを実測確認する。

## 2026-09-17 (LED CANノード Rev.A 人が読む回路図PDF・転記表の誤り3件訂正)

- `output/pdf/LED_CAN_NODE_REV_A_HUMAN_SCHEMATIC_2026-09-14.pdf`(ブロック図)を、中央基板Rev.1と同じ流れで部品・ピン番号・ネット名付きの回路図PDF `output/pdf/LED_CAN_NODE_REV_A_SCHEMATIC_2026-09-17.pdf`(A3横6ページ: S01全体/訂正一覧、S02電源、S03 F303K8 LQFP-32全32pin、S04 CAN+AHCTデータ出力、S05ハーネス/TP/KiCadライブラリ割当、S06 ERC非検出13項目+未確定11件+チェック手順)に描き直した。生成スクリプトは`tmp/led-node/build_led_rev_a_schematic.py`(KiCad同梱Python + schemdraw + reportlab)。PyMuPDFでPNG化→目視→ラベル衝突修正を5周。`PROJECT_DOCUMENT_INDEX.md`へ9.11として追加(9.10は旧版注記)。
- **データシート照合で転記表の誤り3件を発見・訂正**(TI `LMR51606` SLUSEY1B Rev.B / `TLV761` SBVS349D / `SN74AHCT1G125` SCLS378P はcurlで取得しpymupdfで本文抽出。STM32F303K8はst.comに接続できずKiCad 10標準symbol `STM32F303K8Tx` の32pinで照合、DS9866 Table 13での再確認は未):
  1. U101 LMR51606 DBVのピン順。旧「1 GND 2 FB 3 EN 4 VIN 5 SW 6 BOOT」→ 正「1 CB(BOOT) 2 GND 3 FB 4 EN 5 VIN 6 SW」。MPNも`XDDCR`はDSのDevice Comparison Tableに無く`LMR51606XDBVR`が正。footprintは標準`SOT-23-6`で可。
  2. U101 FB分圧。VREF=0.8Vのため旧R101/R102=100k/24.9kは4.0V出力(TCAN1051V/AHCTのVCC min 4.5V未満)。DS例の118k/22.1k(5.07V)へ変更。DNPのUVLO分圧100k/13.3kはDS閾値で10.4V rising/8.5V falling(旧記載8.0Vは根拠なし)。
  3. U201のLQFP-32ピン表がLQFP-48(F303C8)の内容(VBAT/PC13/PC14/PC15/VSSA、VDD=21等)で誤り。正: 1 VDD 2 PF0 3 PF1 4 NRST 5 VDDA/VREF+ 6〜13 PA0〜PA7 14 PB0 15 PB1 16 VSS 17 VDD 18〜25 PA8〜PA15 26〜30 PB3〜PB7 31 BOOT0 32 VSS。PC13が無いため`LED_FAULT`はPB0を提案(未確定)。VREF+用C208/C209はVDDAと同一ピンのためC206/C207へ統合を提案。
- 訂正は`LED_CAN_NODE_KICAD_ENTRY_REFERENCE.md` §3/§4(日付付き注記+表差替え)、`LED_CAN_NODE_PART_SELECTION.md` §1/§2、`LED_CAN_NODE_REQUIREMENTS.md` §3ピン表(PC13→PB0提案)へ反映。TLV76133DCY(1 GND 2 OUT+tab 3 IN)、AHCT1G125(1 OE 2 A 3 GND 4 Y 5 VCC)、TCAN1051/ESD2CAN24は正本どおりで問題なし。
- 正本に無く本資料が提案RefDesで埋めたもの: 状態LED R211〜R214/D211〜D214(1k、0603)、BOOT0 R201 10k+TP201、SERVICE_IN R202 100k+TP202、センス分圧R105〜R108/C105/C106、TP101〜104/TP301/302/TP401。S06未確定表で承認後に正本へ追記する。
- 次: (1) 未確定#2(LED_FAULTピン)・#3(C208/C209削除)・#5(VIN_LED_SENSE分圧)・#6(GH2誤挿入防止)をユーザー判断で確定 → (2) DS9866 Table 13でU201ピン番号を再確認(st.com復旧後) → (3) 自作symbol 3種(LMR51606XDBVR/TCAN1051VDRQ1/ESD2CAN24DBZRQ1)をDifferentialSwerveライブラリへ作成 → (4) ゾーンごとにKiCad転記+`kicad-check`でERC 0件。

## 2026-09-17 (24VアクチュエータCANノード ブロック図+BOM作成)

### やったこと

- `output/pdf/ACTUATOR_CAN_NODE_REV_A_BLOCK_DIAGRAM_AND_BOM_2026-09-17.pdf`を作成。A3横9ページで、全体構成、入力保護/5V/3.3V、F303+CAN、安全状態機械、4ch low-side MOS、DRV8251A H bridge、分離式CONTACTOR_DRIVER、暫定BOM、release gatesを整理した。
- 主要部品をメーカー資料で再照合し、`DRV8251ADDA`の8pinには`nFAULT`が存在しないことを確認。正本のpin budget、protection記述、status記述、bring-up記述を訂正した。
- `OUT1=breakaway contactor`の4ch境界と旧GPIO表のPA5+PA6-PB1(合計5制御)が矛盾するため、KiCad転記前のSTOP項目に変更した。
- BOMは確定部品、回路分割PROPOSAL、DNP/STOPを区別。入力逆接/TVS、power connector/fuse、負荷別clamp、motor bulk、`RIPROPI`/`VREF`は実負荷/波形測定前に発注確定しない構成とした。

### 現在の状態

- 人間レビュー用ブロック図と基板1枚あたりの暫定BOMは完成。PDFはレンダリングして9ページすべての文字切れ、重なり、表崩れがないことを確認済み。
- KiCad回路図/PCBは未作成。PDFは発注用・製造releaseではない。

### 次の作業

1. OUT1をbreakaway上に置く前提でF303の4ch GPIO/PWM割当を確定する。
2. 実DC motorのstall currentから`RIPROPI`/`VREF`、bulk capacitor、connector/fuseを計算する。
3. 入力最大同時電流とハーネスtransientを測り、逆接保護、入力TVS、J101、外部ヒューズを選定する。
4. 各OUT負荷を確定し、flyback diode/TVS/connectorを選定後、KiCad転記用1pin-1net表を作る。

## 2026-09-14 (中央基板Rev.1 KiCad転記用リファレンス作成・LTV-847Sピン対応の誤り訂正)

- `output/pdf/CENTRAL_BOARD_REV1_HUMAN_SCHEMATIC_2026-09-14.pdf`(S01〜S05ブロック図)を、人がKiCad GUIで回路図を起こせる粒度へ具体化した`docs/electrical/CENTRAL_BOARD_REV1_KICAD_ENTRY_REFERENCE.md`を作成。シート構成とRefDes体系(PDFページ番号=百の位、PDF既出のRefDesは維持)、全ネット名、Teensy socket 48pad表(Rev.1で不要になったpin 2/9/14はNC提案)、部品ごとのピン番号付き接続表、KiCad標準/自作symbol・footprint割当、ERC非検出注意17項目、未確定事項17件、転記後チェック手順を収録。`PROJECT_DOCUMENT_INDEX.md`へ9.25として追加。
- データシート直接照合: TI `TPS25947`(SLVSFC9C Rev.C 2026-05)のRPW 10pin配置(1 EN/UVLO、2 OVLO、3 AUXOFF、4 FLT、5 IN、6 OUT、7 dVdt、8 GND、9 ILM、10 ITIMER)、`RILM=750Ω`→ILIM 3.96/4.45/4.84A(DS表値)、`CdVdt[pF]=2000/SR[V/ms]`(10nF→約25ms、>10nFは100Ω直列推奨)、UVLO/OVLO閾値1.20V、故障ラッチ復帰は電源断のみ(EN固定分圧のため)。Nexperia `PMEG2010EA` SOD-323はpin1=K/pin2=A。
- **訂正**: `LTV-847S`のチャネル対応。Rev.A `CENTRAL_BOARD_SCHEMATIC_REFERENCE.md` D3と`reference-2026-09-12/`安全シートの「ch1=A1/K2, E9/C10」はLite-On図面(BNS-OD-C131/A4 内部接続図)と不一致。正しくはミラー対でch1=1/2↔16/15、ch2=3/4↔14/13、ch3=5/6↔12/11、ch4=7/8↔10/9。旧対応のまま描くとループ監視と予備ch、補助接点1/2が入れ替わる。D3は修正済み、9/12 KiCad参照シートは未修正(Rev.1で作り直す前提)。
- KiCad 10標準ライブラリ確認: `Isolator:LTV-847S`(既定footprint `SMDIP-16_W9.53mm`、実物照合要)、`Power_Protection:SRV05-4`、JST GH SM02/03/04/07/10B横挿し、Molex `43650-0600`、AMASS `XT30PW-M`、`PinSocket_1x24`は存在。`TPS259470` RPWのsymbol/footprintとTeensy 4.1 socket symbolは標準に無く自作が必要(9/14ドラフトのfootprint名`WQFN-10-1EP_2x2mm_P0.5mm_EP0.75x1.6mm`は標準ライブラリに存在しない)。
- 転記リファレンスから人が読む回路図PDF `output/pdf/CENTRAL_BOARD_REV1_SCHEMATIC_2026-09-14.pdf`(A3横8ページ: 全体構成/S02A電源/S02Bスター+Teensy 48pad/S03 CAN/S04安全/S05 I/O/ERC非検出注意/未確定事項)を生成。生成スクリプトは`tmp/pdfs/build_central_board_rev1_schematic.py`(KiCad同梱Python + schemdraw 0.23 + reportlab、日本語はYu Gothic/HeiseiKakuGo)。schemdrawの`Ic`は直前要素の向きを継承するため`.theta(0)`、`Rect`の座標は`.at()`相対、ピン並びはリスト逆順(下→上)という3点に注意が必要だった。
- 同日追記の`ACTUATOR_CAN_NODE_REQUIREMENTS.md`(`J_SAFE`=1 `ESTOP_LOOP_RETURN`/2 `GND_PWR`、ノード5Vは中央CAN2 4pinポートから)に合わせ、J402=`J_SAFE`対、J403=`+24V_CTRL_IN`入力の提案Bで記述。**文書間不整合**: PDF S04は「2本ともノードへ」、ノード仕様書はループ往路24Vを供給しない。往路24V/LED 24Vの供給元(ノード経由か24V制御系直接か)と、`GND_CTRL_LED`(=ノード`GND_PWR`参照)を`GND_CTRL`と結合しない扱いはユーザー判断待ち。
- 作業フロー(再利用用): (1) ブロック図PDFと正本docs(決定事項・要件・ピン割当・Rev.A参照・部品選定)を全部読み、PDFに無い前提と矛盾を洗い出す → (2) ピン配置が誤りやすい部品(TPS25947/LTV-847S/PMEG2010EA)はメーカーPDFを取得しpymupdfで本文抽出、図面ページはPNG化して目視で照合 → (3) KiCad 10標準ライブラリを`ls`/`grep`してsymbol/footprintの実在を確認、無いものは「自作」と明記 → (4) 転記用Markdownを「シート/RefDes体系 → ネット名 → シート別ピン番号付き接続表 → BOM+ライブラリ割当 → ERC非検出注意 → 未確定事項 → チェック手順」の順で書き、確定/DS照合/提案/未確定を印で分離 → (5) 同日追記の関連docs(ノード仕様)と突き合わせて矛盾を未確定表へ → (6) schemdraw+reportlabで1シート1ページのPDFを生成し、pymupdfでPNG化→目視→修正を数周 → (7) PROGRESS/索引/旧docの訂正注記を更新。
- 次: 未確定事項(J402/J403の型式・ピン順と24V供給元、`GND_CTRL_LED`と`GND_CTRL`の結合、Teensy pin 2/9/14の扱い、CANポート数、F205/F206定格)をユーザー判断で確定→`TEENSY41_CENTRAL_PIN_ASSIGNMENT.md`をRev.1へ更新→KiCad転記→`kicad-check`でERC 0件。

## 2026-09-14 (24VアクチュエータCANノード Rev.A仕様固定)

- 中央基板から分離したコンタクタコイル/24V負荷駆動について、`docs/electrical/ACTUATOR_CAN_NODE_REQUIREMENTS.md`を新設してRev.Aの設計境界を固定した。
- MCUは`STM32F303K8T6`（Classic CAN 1MbpsのCAN2には十分、LQFP32）、CANは`TCAN1051VDRQ1`、E228コイル専用低側MOSFETは`IRLML0100TRPBF`、汎用24V低側4chも同MOSFET、DCモーターは`DRV8251ADDA`の保護付きHブリッジ1chを採用した。
- DCモーターchは24V、連続1.5A、短時間3Aに限定し、C620/走行輪や主電流には使わない。CAN timeout、watchdog/reset、E-stopで全出力OFF・明示再アーム必須とした。
- 追加方針: アクチュエータノードは`VIN_ACT=12〜24V`から局所`LMR51606XDDCR` Buckで5V/3.3Vを作る自己給電構成に変更し、中央とのハーネスを`COMM_A/B`のCAN 2線だけにした。コンタクタQ1は、通常はnodeのOUT1、分離時は中央E-stop loopと直接`MOTOR_PWR_EN`を使う`CONTACTOR_DRIVER`になる共用edge blockとした。
- `CONTACTOR_DRIVER`の実装形態を更新: CANノード上で未分離なら通常の`OUT1`、mouse-biteで切り離した場合だけ中央基板用のE228 coil driverになる。切断境界の両側には通常未実装の2.54mm 1x5 through-hole interface padsを置き、中央へ使う時だけpin headerまたは電線をはんだ付けする。

### 次の作業

1. この要件を基にKiCadプロジェクト/回路図を作成し、電源・MCU/CAN・contactor・Hブリッジ・汎用出力を階層化する。
2. E228実コイルでrelease waveformを測り、Q1のflyback diode/TVS最終定数を決める。
3. 使用するDCモーター候補のstall currentを測り、1.5A継続定格内かを判定する。

## 2026-09-14 (KiCadスキル導入・中央基板アーキテクチャ再修正・電源回路ドラフト着手)

- `.claude/skills/kicad-check/SKILL.md`を追加。KiCad ERC/DRCチェックと部品選定を有料プラグイン(ALT TAB Circuit Copilot)なしでkicad-cli+Claude Codeで回す運用に統一。`AGENTS.md`にもCodex向け参照リンクを追記(スキル自動起動はClaude Code専用だが手順書として読める)。
- unit-board/odometry-boardは発注済みのため今回ノータッチ。central-boardに絞って作業。
- **アーキテクチャ変更1**: コンタクタ含む24V/12V機器駆動を中央基板から独立CANノード基板へ分離する方針に変更(2026-07-19・2026-09-12確定分を撤回)。中央基板はE-stopボタン2個の集約・絶縁監視のみ担い、ハードNCループを2pinコネクタ×2でノード基板へ延長する。ノード基板の詳細は未設計。`ARCHITECTURE_DECISIONS.md`・`CENTRAL_BOARD_REV1_CONSTITUTION.md`更新済み。
- **アーキテクチャ変更2**: 中央基板の24V→5V Buck内蔵化(LM76005、2026-09-12確定)を撤回し、外部`SD-25B-5`モジュールで降圧済みの5Vを入力する旧方式に復帰。`ARCHITECTURE_DECISIONS.md`・`CENTRAL_BOARD_REV1_CONSTITUTION.md`更新、`CENTRAL_BOARD_POWER_BLOCK_REV1.md`は冒頭に不採用注記を追加して参考保存。
- 電源回路(XT30入力→TPS259470 eFuse→5V分配)をAI一括生成ではなく1コンポーネントずつのドラフト方式に変更。`hardware/central-board/central-board/modules-generated/`にJ101(XT30)・R105(FAULT pull-up)まで作成。U101(TPS259470)のピン名は初回誤り(TI別eFuse系統と混同)と判明し要修正: パッケージはRPW=10-pin VQFN-HR(HotRod QFN)2x2mm、確認済み実ピンはVIN/VOUT/GND/EN(UVLO)/ILIM/dVdT(SLEW)/FAULT、正確なpin1-10対応は未確認(ユーザーがデータシートをローダーで読んで確認予定)。
- 次: TPS259470の正確なピン配置確認→電源回路ドラフト完成→KiCad GUIで取り込み・実シンボル化。CANノード基板(コンタクタ)の設計は未着手。

## 2026-09-12 (root generated artifact cleanup)

ルート直下の参照なし `.ai_*` 生成物10件を `archive/cleanup-2026-09-12/root-ai/` へ回復可能な移動。CAD・KiCad・BOM・ログ・ソース・仕様、lock、他出力先は変更なし。

## 2026-09-12 (組付け後の差動ステア高応答化計画)

### やったこと

- unit制御、ESP UART入力、中央trajectory coreと既存試験記録を監査し、`docs/control/RESPONSE_IMPROVEMENT_PLAN_2026-09-12.md`へ12チケットの実装計画を作成した。
- 現行UARTでは操舵FFが供給されない点、boot値と7月RAM候補の差、同期UARTログによる周期遅延候補、固定角度摩擦boost、Python/C++のjerk=0非互換を整理した。

### 現在の状態

- 文書のみ変更。制御実装、boot設定、実機状態は変更していない。実機への接続・書込み・試験は未実施。

### 次の作業

- R01の設定/試験metadata、R02の共通応答解析、R03の周期計測から着手し、組付け後の基準を取得する。

プロジェクト全体の進捗ログ。セッション終了時に新しいエントリを**上に**追記する。
ファームウェア固有の進捗は `firmware/PROGRESS.md` に書く。

記載フォーマット:

```text
## YYYY-MM-DD
### やったこと
### 現在の状態
### 次の作業
```

---

## 2026-09-07 (駆動4枚 DigiKey発注BOM最終化)

### やったこと

- 駆動モジュール基板4枚（実機3枚＋基板単位の完全予備1枚）について、
  現行KiCad回路図/BOMと電気設計資料から調達BOMを作成した。ODOM基板分は発注済みのため今回の購入数から除外し、組立確認用内訳だけ残した。
- DigiKey Japanの2026-09-07時点の在庫・数量別単価を確認し、必要数＋実装予備を確保しつつ、
  10/25/50/100個の価格境界で総額が下がる品目は境界数量へ最適化した。
- `outputs/differential-swerve-bom-drive-only-20260907/Differential-Swerve_DigiKey-BOM_Drive4_2026-09-07.xlsx`に
  サマリー、統合発注BOM、基板別内訳、数量判断、全品の在庫・価格段階・Footprint/電気仕様監査を収録した。
  税抜概算は11,617.60円、税込参考は12,779.36円（送料・価格変動を除く）。
- DigiKey BOM Manager投入用CSVを
  `output/procurement/digikey-bom-drive4-only-2026-09-07.csv`として作成した。
- 手持ちのSTM32G474RET6、研究室在庫のSTM32F405RGT6、購入済みICM-42688-P breakoutは発注から除外した。
  ODOMのDNP（C15/C17/C23-C26）も購入・実装対象から除外した。
- 欠品している元品について、LM66100DCKR→DCKT、SN74LVC2G17DBVR→DBVTは同一IC/同一外形の
  カットテープ梱包へ切替えた。8MHz水晶は周波数、CL=8pF、ESR=500Ω、3225 4padが一致する
  `FC3BAEBDI8.0-T1`へ切替えた。
- 手持ち連絡を反映し、JST GHの2極横向き、6極横向き、6極垂直を発注CSVから除外した。
  STM32類は当初から発注対象外。
- DigiKey Quick Viewで`BAT54SLT1G`を追加できずDiotec品も在庫表示が不安定だったため、メーカー資料で
  直列2ダイオード、30V、200mA、SOT-23、同一ピン構成を確認したComchip `BAT54S-HF`へ置換した。
  DigiKey品番は`641-BAT54S-HFCT-ND`、発注数は10個（6個との差額1円、確認在庫306,288個）。
  `TLV1117LV33DCYR`も生産中止表示のため、既存SOT-223 footprintと同一ピン配置で、1A、
  セラミック出力コンデンサ対応の`TLV76133DCYR`へ変更した。候補表示されたROHM品はTO-252で
  footprint不一致、NCP1117系は低ESRセラミックでの安定条件が既存回路と一致しないため不採用。
  DigiKey品番は`296-TLV76133DCYRCT-ND`、発注数6個。
  ODOM発注済みの訂正反映後は27発注行、税抜概算11,617.60円、税込参考12,779.36円。

### 現在の状態

- DigiKey発注CSVは27行・310個で、Customer Referenceはすべて`UNIT:`のみ。ODOM品は含まない。
- `SM03B-GHS-TB`だけは確認時に在庫0/繰越注文表示で、形状互換を保証できない代替品は採用していない。
- Excelは式エラー0件を確認し、全6シートをレンダリングしてレイアウト確認済み。
- BOMは基板実装部品を対象とし、相手側ハウジング・圧着端子・ケーブル、PCB、ステンシル、はんだ材料は別手配と明記した。
- KiCad 10.0.4でERCを再実行し、駆動基板は0件。ODOM基板は既存の`74LVC2G17` 3個について
  電源unit C未配置エラー3件＋警告3件が残る（部品数量には影響しないが基板発注前に要修正）。

### 次の作業

1. CSVをDigiKey BOM Managerへ投入し、`SM03B-GHS-TB`の最新納期と全品の最終単価/在庫を確認する。
2. 手持ちMCUに加え、駆動用GH 2極横4個・6極横4個・6極垂直4個を満たすか現物確認してから発注を確定する。
3. 初号機実装後、Fox水晶の発振開始/周波数、CAN、TLV761の3.3V・温度・負荷変動を通電試験する。
4. ODOM回路図のU3/U7/U9に電源unit Cを配置し、ERC 0件を確認してからPCBを発注する。

## 2026-08-01 (DualSense Bluetooth復旧・mini PC入力preview実装)

### やったこと

- Sony DualSense(`4C:B9:9B:8A:C3:07`、VID/PID `054c:0ce6`)をmini PCのRealtek Bluetoothへ
  接続した。保存済みbondの不整合でBlueZがHID接続を`!bonded device`として拒否していたため、
  古いdeviceを削除して新規pair/trust/connectし直した。
- Bluetooth接続後にLinux入力`/dev/input/event19`、`/dev/input/js2`が生成され、triggerを含む
  実イベントを確認した。DualSenseはmini PCへBluetooth/USB直結、ESP32-C3/MCP2515は入力中継に
  使わない構成を確定し、アーキテクチャ決定へ追記した。
- `tools/linux/dualsense_control.py`を追加。VID/PIDとgamepad capabilityによる自動検出、
  Bluetooth/USB共通mapping、radial deadzone、応答curve、R2速度倍率、R1 deadman、切断時zero化を
  モータ/CAN/serial非接続の独立層として実装した。
- `tools/linux/dualsense_web_ui.py`を追加し、接続状態、stick/trigger/button、生成した車体
  `vx/vy/omega`を表示するpreview GUIをport8766で起動した。offline self-checkとunit test 7件は全PASS。

### 現在の状態

- DualSenseは`Paired=yes / Trusted=yes / Connected=yes`、Bluetooth evdev入力も認識済み。
- preview GUIは`http://localhost:8766`で起動中。R1解放時の指令は0で、CAN・USBシリアル・
  モータ出力は未実装のため機体は動かない。
- 既存の単ユニットCAN bench GUIと新previewは別プロセスであり、指令sourceの競合はない。

### 次の作業

1. mini PC-Teensy間のUSB-CDC command/status frameを固定し、sequence/CRCとTeensy受信timeoutを実装する。
2. Teensyへarm/standby/stop状態機械、R1解放時の通常zero、通信断時disable、再接続後の再arm要求を実装する。
3. Teensy CAN3の3輪CAN FD配信とcentral coordinator coreを接続後、主電源OFFでend-to-end試験し、
   接地はハードE-stopを有効にした低速・低加速から開始する。

## 2026-07-31 (GUIへ空走ベスト設定を明示適用)

### やったこと

- ユーザー指示で、3機構の空走試験に合格した共通高応答候補をGUI/RAMへ全項目明示適用した。
  cap/max=300rpm、profile=1800/12000/3000deg系、jerk=0、unit hard guard=4000rpm/s、
  current limit=4500raw、0/60rpm Kp/Ki=120/50、100/150rpm Kp/Ki=140/50、
  高速decel FF=2.5、brake Kp倍率2、wheel accel/decel=1000/500rpm/s。
- 操作感は高トルク・高応答で良好だが、現ウレタンロープ巻きトレッドは本番負荷で摩擦・固定界面が
  先に負ける可能性が高いと確認した。機械的抜け止めを持つ鋳込みウレタンタイヤを次期候補とする。
- 高グリップ化後はwheel回転数と独立オドメトリ車体速度の差から個輪slipを推定し、駆動トルクを
  ramp制限するtraction controlが必要になる可能性を記録した。方式・採用は接地ログ取得後に確定する。

### 現在の状態

- 機構unit3/controller unitId1、GUI port8080起動中、unit disabled、AMT/C620正常。
- GUI/RAMは空走ベスト候補。未計測の接地起動を永続化しないためFlash boot既定60rpmは変更なし。

### 次の作業

1. 接地ラジコン動作では低いwheel指令から開始し、横振れ・current scale・電源状態を確認する。
2. 外部24V/current計測後に高負荷域の採用可否を確定する。
3. ホイール寸法・輪荷重を基に鋳込みウレタンの硬度/厚さ/抜け止め形状を決め、接地ログ後に
   traction controlの必要slip閾値とトルク復帰rampを設計する。

## 2026-07-31 (機構unit3空走回帰)

### やったこと

- 機構unit3へ切り替え、AMT Flash zeroを再校正せず`zero=1503/seq1`のまま段階回帰した。
  controller CAN IDはunitId=1のまま、機構側unit3として記録する。
- 60rpm・wheel=0・正逆90degは2/2実用合格。初回±2deg到達0.350/0.358s、
  overshoot最大3.60deg、terminal最大0.175deg、実peak61.9rpm。
- 120rpm候補をwheel=0/265rpm・正逆90degで4移動し4/4実用合格。初回到達
  0.302〜0.323s、overshoot最大4.22deg、terminal最大0.264deg、実peak93.6rpm。
  wheel=265正方向だけstrict settleが1.240sだったが実用gateは合格した。
- ramp制動付き300rpm設定/current limit4500rawの90deg fullは4/4実用合格。初回到達
  0.210〜0.237s、overshoot最大15.65deg、terminal最大0.176deg、実peak140.4rpm。
- 同設定の170deg fullも4/4実用合格。初回到達0.328〜0.371s、overshoot最大15.01deg、
  terminal最大0.332deg、実peak160.6rpm。全段階で安全停止、AMT/C620脱落、温度上昇なし。
- unit1/2/3の300rpm設定を同じ補間指標で再集計した。90degのfirst-entry平均は
  0.221/0.230/0.219s、170degは0.348/0.338/0.348sで個体差は小さく、空走では個体trim不要、
  共通table継続と判断した。170deg実peakは172.2/173.4/160.6rpmでunit3が約7%低いため、
  接地時の監視項目として残す。

### 現在の状態

- 機構unit3/controller unitId1はdisabled、wheel=0、27/26degC、`fdbkOk=1`、AMT正常。
  Flash校正は`zero=1503/seq1`、CRC正常のまま変更なし。
- GUI cap60rpm、profile=360/3600/2250deg系、unit max60rpm、unit accel600rpm/s、
  current limit4000rawへ安全復元済み。
- 主要ログは60rpm `auto-tune/2026-07-31T12-22-54Z`、120rpm `12-23-13Z`、
  300rpm設定90deg `12-23-32Z`、170deg `12-23-51Z`。

### 次の作業

1. 外部電流/24V計測器導入後に実300rpmの回生peakを測る。
2. 接地試験用の応答・車体横振れgateを定義して低速から再検証する。
3. unit3の接地実peakが他2台より低い場合だけ個体trimを再検討する。

## 2026-07-31 (機構unit2空走回帰・高速到達指標の補間化)

### やったこと

- 機構ユニット切替ではAMTとステア軸の相対原点は変化しないため、再校正は行わず
  `zero=1503/seq1`を維持した。取付向きやカップリングの回転を理由にFlash zeroを更新するという
  先の判断は撤回した。現ベンチのcontroller CAN IDは引き続きunitId=1で、機構側をunit2へ
  切り替えた状態として記録する。
- unit2を60rpm・wheel=0・正逆90degで回帰し2/2実用合格。初回±2deg到達約0.354s、
  overshoot最大3.34deg、terminal最大0.088deg、実peak60.8rpm。
- 120rpm候補をwheel=0/265rpm・正逆90degで4移動し4/4実用合格。初回到達
  0.324〜0.384s、overshoot最大2.81deg、terminal最大0.264deg。strict settleだけ1本が
  0.991sで0.9sを超えた。
- ramp制動付き300rpm設定/current limit 4500rawを90degで4移動し4/4実用合格。
  初回到達0.202〜0.424s、overshoot最大14.85deg、terminal最大0.352deg、実peak142.4rpm。
- 170deg反復で100Hz sample間に±2deg帯を飛び越え、overshoot後の再進入を初回到達と
  誤認する評価不具合を確認した。方向付き誤差が帯境界を横切る時刻を隣接sample間で線形補間する
  よう`unit_auto_tuner.py`を修正し、自己試験へ正負の帯飛び越しcaseを追加した。
- 修正前8移動を再評価すると初回到達worstは0.666→0.371sとなり8/8合格。修正版の正式な
  170deg 4移動も4/4実用合格で、初回到達0.336〜0.340s、overshoot最大13.43deg、
  terminal最大0.195deg、実peak173.4rpmだった。

### 現在の状態

- 機構unit2/controller unitId1はdisabled、wheel=0、27/26degC、`fdbkOk=1`、AMT正常、
  永続faultなし。Flash校正は`zero=1503/seq1`、CRC正常のまま変更なし。
- GUIは安全側cap60rpm、profile=360/3600/2250deg系、jerk=0、unit max60rpm、
  unit accel600rpm/s、current limit4000rawへ復元済み。
- 主要ログは60rpm `auto-tune/2026-07-31T12-15-31Z`、120rpm `12-15-59Z`、
  300rpm設定90deg `12-16-22Z`、補間修正版170deg `12-19-52Z`。

### 次の作業

1. unit3も同じ60→120→300rpm設定の順で回帰し、共通tableか個体trimかを判断する。
2. 外部電流/24V計測器導入後に実300rpmの回生peakを測り、500rpm/s制動制約を再評価する。
3. 接地では空走20deg overshoot gateを流用せず、車体横振れを含む基準を定義する。

## 2026-07-31 (P4・300rpm応答優先コミッショニング)

### やったこと

- Web/中央coreへ加速度state、jerk制限、jerk過渡込み停止距離を実装した。100k/200k deg/s3を
  host testし、中央coreにも同じ軌道生成器と試験を追加した。120rpm実機比較ではlegacy
  jerk=0が±2deg初回到達平均0.303sで最速、200kは0.326sへ遅くなる代わりにworst overshootを
  7.12→5.10degへ低減したため、応答優先値はjerk=0を維持した。
- G474の`SET_CONFIG idx9`上限を2000→4000 axis rpm/sへ拡張し、中央profileより上のhard guardと
  して二重rampを除去した。boot既定600は維持。build/flash/readback MD5一致を確認した。
- 実用gateをユーザー方針に合わせてfirst-entry 0.5s、overshoot 20deg、terminal 1degへ変更し、
  strict 4deg/0.9sは診断として維持。300rpm cap/profile(1800/12000/9000 deg系)をwheel=0/265rpmで
  6移動確認し6/6実用合格。worst first-entry 0.253s、overshoot 19.863deg、terminal 0.528deg。
- 外側angle Pを切った速度mode試験を修正し、CAN STATUS1実角を安全targetへ使い、fresh CAN seed、
  ACTIVE ack、指令rampを追加した。260 axis rpmはrise90 0.158/0.153s、overshoot 0.79/0%で定常到達。
- C620 24V復旧後、300 axis rpmの正負速度stepを実施した。rise90は正負0.174/0.174s、peakは
  303/333 axis rpm、速度overshootは1.04/11.06%で、300rpm実速度への到達自体を確認した。
  ただし4000rpm/sの対称rampで300→0へ急制動した際に電源保護停止をユーザーが確認したため、
  この試行を安全な300rpm完了判定には使わない。
- `unit_steer_mode_id.py`の加速/制動を分離した。制動既定500rpm/s、制動時間後にzero dwellを追加、
  反転は0rpm経由、Disable前にも明示zero rampを完遂する。単方向stepも追加し、高速制動回数を
  1回へ減らせるようにした。self-check、py_compile、diff checkはPASS。
- 改修版で正方向300rpmを1回確認した。rise90 0.174s、peak 300.9rpm、overshoot 0.85%。
  指令は0.595sで300→0、実測はその3ms後に5rpm未満となり、0.25s zero dwell後にDisableした。
  試験中ACTIVE維持、終了後`fdbkOk=1`、AMT正常、永続faultなしで急制動停止の再発なし。
- 現ベンチは24V計測不能と確認した。STATUS3は`0xffff`、G474 ADCは5V専用、C620 CANにも
  入力電圧なし。ユーザー方針で計測器導入は後段とし、260rpm超・無計測時は制動500rpm/s以下を
  強制、外部計測確認時だけそれ以上を許可する。FEEDBACK_OK脱落は即時失敗としてログへ残す。
- 公式C620ガイドではrated 24Vのみで最大連続入力電圧は明示されないため、推測上限を置かず、
  外部計測手順と電源OVP値の記録項目を`docs/testing/UNIT_AUTO_TUNER.md`へ追加した。
- 改修版の負方向300rpmもrise90 0.174s、peak 300.9rpm、overshoot 0.87%、feedback drop 0で完走。
  正負とも500rpm/s停止を確認した。
- 回生をランプで抑える暫定profileとしてcap300rpm、加速12000deg/s2、制動3000deg/s2を評価した。
  170deg・4000rawはwheel=265負方向だけfirst-entry 0.605sで4本中1本不合格。加速中に未飽和要求
  5375raw/適用3934raw、9 sample中7 sample scaleを確認し、電流上限4500rawへ1段だけ進めた。
- 4000/4500rawの170degインターリーブ各4移動は双方実用合格。4500はfirst-entry平均
  0.356→0.344s、settle 0.941→0.888s、実peak 167→183rpm、overshoot 14.66→16.15deg。
  応答優先で4500rawを空走候補とした。4500rawの90deg full 4移動も4/4合格し、first-entry
  平均/最悪0.225/0.243s、実peak141rpm、overshoot最大15.205deg、terminal最大0.175deg。

### 現在の状態

- Flash bin 16064byte、MD5 `42e5be8774fc61f3d4ea87c5901cb290`、zero=1503/seq1保持。
- unitはdisabled、wheel=0、Web UIはport 8080で起動中。`fdbkOk=1`、AMT正常、
  永続faultなし。角度約315.9deg、zero=1503/seq1保持、GUI capは安全側60rpm、RAM current limitは
  4000rawへ復元済み。
- unit 1浮上・wheel=0では300rpmの速度能力と500rpm/s安全停止波形を各1回確認済み。
  旧4000rpm/s急制動は禁止し、unit 2/3・接地・実電源条件での採用判定は別途行う。

### 次の作業

1. unit 1空走では4500raw/ramp制動候補を追加反復せず、次はunit 2/3または接地へ移る。
2. 電流/電圧計測器導入後に24V peakと電源OVPを測り、500rpm/s暫定制約を再評価する。
3. 接地では20deg空走gateを流用せず、車体横振れを含む基準で再設定する。

## 2026-07-31 (P3a明示加速度を実機化・150rpm段はP4へ継続)

### やったこと

- Classic CANベンチ用`SET_TARGET_ACCEL_FF(0x160+id)`を追加し、Webの200Hz profile加速度を
  G474へ明示送信した。freshな明示値を受信時刻差分より優先し、200ms途絶時は旧差分へ戻る。
  診断bitとauto tuner CSVを追加し、運動中76/76を含む125/125 sampleで明示経路適用を確認した。
- 明示加速度前提で120rpm profile decel=1800/2000/2250deg/s2を各4移動比較。全12移動が
  実用合格し、2000は初回±2deg平均0.313s、overshoot最大5.625degで総合最良だった。
- 制動Kp倍率を0/60/100/150rpm knotで連続補間できるよう拡張した。150rpm段で高速倍率
  3.0/3.5/4.0を比較したが全候補不合格。最良3.5でもovershoot 10.723deg、4000raw飽和、
  実peak 100.7rpmとなり、Kp強化では150rpm到達と制動を両立できなかった。

### 現在の状態

- Flashは明示加速度+速度別制動Kp版(MD5 `448c6ffa65d452268efcd94da6eb68cb`)。
  boot既定は安全側60rpm/倍率1のまま、校正zero=1503/seq1/CRC正常。
- RAM/Webは合格済み120rpm packageへ復元し、明示加速度前提のprofile decelだけ
  2250→2000deg/s2へ更新。unit disabled、wheel=0、約306.0deg、28/26degC。
- Web UIはport 8080で起動中。主要ログは`auto-tune/2026-07-31T11-04-58Z`、
  `11-06-00Z`、`11-08-44Z`、`11-09-08Z`。

### 次の作業

1. P4として中央/Web軌道へ加速度stateとjerk制限を追加し、制動距離へjerk過渡を含める。
2. ユニット内steer rpm rampを通常profile生成からhard guardへ変更し、中央との二重rampを除去する。
3. 4000rawを維持して実peak150rpmを再評価し、overshoot 8deg以下成立後に200rpmへ進む。

## 2026-07-31 (実用到達基準へ変更・120rpm級高応答候補を確立)

### やったこと

- 低速の微小振動を含む厳格settle時間をgain探索の合否から外し、全試行で安全停止なし、
  ±2deg初回到達0.50s以下、overshoot 8deg以下、終端誤差1deg以下を実用基準に確定した。
  旧overshoot 4deg/settle 0.9sは診断列として維持する。
- 制動phaseだけscheduled steer Kpを増幅する`steer_brake_kp_multiplier`を実装。
  `SET_CONFIG idx47`、範囲1〜4、既定1で従来互換。倍率2.0が絶対角間の再現性を含め最良だった。
- 120rpm cap、Kp/Ki=140/50、加速/制動FF=0.5/2.5、brake Kp倍率2.0、
  profile=720/5400/2250を12移動確認。±2deg到達平均/最悪0.301/0.313s、
  実steer peak 119.9rpm、overshoot最大7.647deg、終端誤差最大0.176degで12/12実用合格。

### 現在の状態

- unit 1空走の高応答候補は上記120rpm package。安全停止なし、最大指令/実測電流
  3348/2470raw、最高28degC。current scale最長30msがあるため電流上限は4000rawを維持する。
- Flashにはbrake Kp機能を実装済み(MD5 `63b59d173a7bdef4bc152761b0bb75`)だが、
  boot既定は安全側60rpm/倍率1.0のまま。現在RAM/Webは高応答候補を残し、unitはdisabled、wheel=0。
- 確認ログは`firmware/logs/auto-tune/2026-07-31T10-53-38Z`。

### 次の作業

1. torque scaling 30msが加速不足か制動時の意図的飽和かをphase別に分解する。
2. unit 2/3と接地状態で120rpm packageを確認し、共通table/個体trimを判断する。
3. 接地でも実用基準を満たした後にboot既定を60→120rpmへ変更する。

## 2026-07-31 (P2連続gain schedule実機評価・100rpm制動profile選定)

### やったこと

- 0/60/100/150rpmの連続gain tableを実制御へ接続し、legacy scalar設定は全band同値を維持、
  `SET_CONFIG idx27..46`で各knotのKp/Ki/加速FF/制動FF/Kawを個別設定できるようにした。
- 速度mode同定を100/150rpmへ拡張。角度目標を速度指令から積分追従させ、STATUS3 ACTIVE脱落を
  即時検出するよう修正した。Web UIとの指令競合も起動時に拒否する。
- 150rpm速度stepでKp/Kiを比較し、140/50を高速band候補に選定。160/50は負方向peakが
  32.3%へ悪化し、低ゲイン70/20は帯域低下に対して改善が小さかった。
- 100rpm閉ループでは速度PI/FF/外周Pよりprofile減速開始が支配的と確認。decelを
  2250から1450deg/s2へ前倒しし、確認12移動でovershoot最大3.252deg、平均settle 0.831s、
  最悪0.998s。全12移動がovershoot gate、安全/飽和なし、settle gateは9/12だった。
- DIAGが補間後gainでなく旧scalar値を送っていた不具合を修正し、実schedule最大約121rpm、
  Kp最大140、制動FF最大2.5をCSVで確認した。

### 現在の状態

- 高速候補は`100/150rpm Kp/Ki=140/50、accel/decel FF=0.5/2.5、profile decel=1450`。
  overshootは合格したがworst settleが0.9s gateを約0.1s超えるため、Flash既定には未採用。
- 実機runtimeはKp/Ki=120/50、max60rpm、unit accel600rpm/s、FF=0.5/0.5、Kaw=0、
  Web profile=360/3600/2250、cap60rpm、time scale1へ明示復元済み。
- unit 1はdisabled、wheel=0、角度約232.12deg、温度28/26degC、zero=1503/seq1/CRC正常。
  Web UIはport 8080で起動中。現Flash MD5は`2297433648339d3359bc97be64b96a67`。

### 次の作業

1. 1450deg/s2候補のsettle外れ値を絶対角・方向別に分解し、単体浮上への過適合を避けて
   unit 2/3または接地条件で同じ表を評価する。
2. 3台共通でovershoot<=4degかつworst settle<=0.9sを満たすまで高速表を既定化しない。
3. 収束外れ値がprofile/gainで再現制御できなければ、P3の明示target accelerationとmodel FFへ進む。

## 2026-07-31 (応答指標分離・Kawインターリーブ比較で既定0を維持)

### やったこと

- auto tunerへ初回±2deg/settle band進入、初回目標通過、±2deg進入後の再収束時間を追加し、
  初動応答とovershoot後の振り返しを分離した。
- `--compare-values`を追加。各候補へ同じ絶対角対、正逆、wheel=0/265rpmを均等配分し、
  毎試行後に通常STOP/DisableしてPI/observer状態をリセットするインターリーブ比較とした。
- Kaw=0/1/2を1反復12移動でscreen。Kaw=1は平均settle 0.684s、worst 0.797sと良好だったが、
  初回±2deg進入は0.326sでKaw=0の0.288sより遅く、改善は再収束時間の短縮だった。
  最大overshoot 5.977degで4deg gateは不合格。
- 独立seedの2反復24移動で確認したところ、平均settleはKaw=0/1/2で
  0.689/0.757/0.924s、初回±2deg進入は0.292/0.318/0.320s、最大overshootは
  5.273/13.447/12.217deg。Kaw=1の優位は再現せず、全候補がgate不合格だった。

### 現在の状態

- P1 back-calculationはコード・telemetryを残すが、単独で再現する応答改善は得られずKaw=0を維持。
- Kp/Ki=120/50、max=60rpm、unit accel=600rpm/s、FF=0.5/0.5、Kaw=0/0、
  profile=360/3600/2250、time scale=1へ復元済み。
- unit 1はdisabled、wheel=0、角度約179.74deg、温度28/27degC、AMT/C620正常。
- ログは`firmware/logs/auto-tune/2026-07-31T09-58-59Z`と`2026-07-31T10-00-21Z`。

### 次の作業

1. P2の0/60/100/150rpm連続gain tableを全knot同値から実装し、境界連続性をhost testする。
2. 低速knotはKaw=0を維持し、高速knotのKawは速度schedule・制動FFと組み合わせて評価する。
3. 総合scoreだけで採否を決めず、overshoot/worst settle gate通過後に初回進入時間で比較する。

## 2026-07-31 (P1 back-calculation反復評価・Kaw採用見送り)

### やったこと

- P1 back-calculationの追試として、Kaw=`3 -> 0 -> 4 -> 1 -> 2`の順で、wheel=0/265rpm、
  正逆90deg、複数絶対角を評価した。Kaw=0/1/2/4は各8移動、Kaw=3は設定上のrounds既定値により
  24移動となり、合計56/56で収束、安全停止・温度異常は0件だった。
- Kaw=0/1/2/3/4の平均settleはそれぞれ0.793/0.854/0.847/0.857/0.888s、最悪settleは
  0.938/1.573/1.925/1.432/1.179s、最大overshootは10.02/10.72/9.84/12.57/8.00deg。
  予備2移動で良好だったKaw=2は再現せず、Kaw=0のworst settleを上回る候補もなかったため、
  Flash既定化と60rpm採用回帰は見送った。
- `samples.csv`で各試験の`scheduled_kaw`が指令値と一致し、Kaw>0ではback-calculation補正が
  実際に発生していることを確認した。設定未反映ではなく、絶対角・方向・wheel回転による
  ばらつきがKaw単独の効果より大きい結果と判断した。
- 試験後、Kp/Ki=120/50、max=60rpm、unit accel=600rpm/s、FF=0.5/0.5、Kaw=0/0、
  current limit=4000、profile=360/3600/2250、time scale=1へ明示復元した。

### 現在の状態

- P1コード・telemetry・host testは維持するが、Kaw既定値は0のまま。今回の結果では採用候補なし。
- unit 1はdisabled、wheel=0、角度約171.30deg、温度30/29degC、AMT/C620正常。
  zero=1503/seq1/CRC正常。Web UIはport 8080で起動中。
- 追試ログは`firmware/logs/auto-tune/2026-07-31T09-45-01Z`、`09-45-54Z`、
  `09-46-24Z`、`09-46-51Z`、`09-47-20Z`。

### 次の作業

1. Kaw候補を候補単位の連続バッチではなく、同じ開始角・方向の対ごとにインターリーブして
   再評価できる試験手順へ変更し、時間順・機構摩擦の偏りを減らす。
2. wheel=0/265rpm、方向、到着絶対角ごとに飽和残差・補正量・外れ値を分解し、Kaw単独でなく
   制動FF/速度scheduleとの組合せで評価すべきか判断する。
3. 再現する候補が得られるまでKaw=0を維持し、60rpm回帰・Flash既定化は行わない。

## 2026-07-31 (高速ステアP0 telemetry完了・P1 back-calculation予備A/B)

### やったこと

- 将来のgain schedule用に`max(|steer command|, |observer rpm|)`の10ms LPFを並走計算し、
  scheduled gain、共通scale前後電流、残差、連続飽和時間、制動phaseを制御出力へ追加した。
  現行Classic CANベンチでは`0x1B0+id`の4page診断としてWeb UI/auto tunerへ接続した。
- 60rpm、wheel=0/265、正逆4移動で4/4収束。平均0.742s、最悪0.938s、overshoot最大4.043degで
  従来12移動の平均0.802s/最悪1.391s/最大4.571degに非劣化。未飽和時の残差0も確認した。
- 共通current scale後の残差を次周期の積分へ戻すsteer/drive別back-calculationを実装。
  `SET_CONFIG idx25/26`で0〜20/s変更可能、既定0は従来互換。host test/ARM build/Flash済み。
- 150rpm級条件でsteer Kaw=0/2/4を正逆各1回予備比較。Kaw=0の最大overshoot 11.426degに対し、
  Kaw=2は3.340deg、Kaw=4は3.867deg。Kaw=2は2/2 deadline内だったが試行不足のため未採用。
- 詳細引継ぎを`docs/control/HIGH_SPEED_STEER_HANDOFF_2026-07-31.md`へ作成した。

### 現在の状態

- P0完了、P1はコード完成・予備A/Bまで。Kaw採用値の反復検証が未完了。
- Flash bin MD5 `5b8ec2aedcf418b7887c6f4da76801f3`。unit 1 zero=1503/seq1保持。
- runtimeはKp/Ki=120/50、max60rpm、accel600rpm/s、FF=0.5/0.5、Kaw=0/0へ復元。
  disabled、wheel=0、温度27/26degC、AMT/C620正常。Web UIはport 8080で起動中。

### 次の作業

1. Kaw=0/1/2/3/4をwheel=0/265rpm、正逆・絶対角を分散して各最低6移動再評価する。
2. Kaw=2前後が再現すれば60rpmを12移動回帰し、Flash既定への採否を決める。
3. P1確定後、全knot同値から0/60/100/150rpm連続gain tableを実装する。

## 2026-07-31 (100rpm超の実機評価・連続ゲインスケジューリング計画を確定)

### やったこと

- unit 1をwheel浮上・正逆90degで60〜156rpmまで段階評価した。60rpm既定は12移動平均
  0.802s/overshoot最大4.57deg、100rpmは平均0.789s/最大6.68deg。100rpmで
  `Kp=160/Ki=50/decel FF=1.5`は4移動平均0.696s/最大3.78degまで改善した。
- profile peak 134〜137rpmでは実速度145〜156rpmへ到達した一方、overshootは10.20〜14.77deg。
  4000raw未満でも最大14.77degが発生し、FFを強めて4000rawへ飽和させると反動が悪化したため、
  高rpm到達能力や電流上限より減速位相・積分残りが現在の律速と判断した。
- `docs/control/HIGH_SPEED_STEER_GAIN_SCHEDULING_PLAN.md`を新設。observer/reference速度の
  最大値を10ms LPFし、0/60/100/150rpm knot間でKp/Ki/加速・制動FF/Kawを連続補間する。
  telemetry、back-calculation、速度mode同定、明示加速度FF、jerk制限軌道の順に実装し、
  電流は加速中の不足が計測された場合だけ4000→4500→5000→5500→6000rawと段階評価する。
- 高速試験に必要なWeb UI/auto tunerのrpm・加減速レンジをhard包絡内へ拡張し、Enable後は
  STATUS3 ACTIVEを確認してから動作を始めるようにした。試験後は既定60rpm、Kp/Ki=120/50、
  accel limit=600rpm/s、FF=0.5/0.5へ戻した。

### 現在の状態

- unit 1のFlash内容はAMT原点保存済み採用版のまま。runtime設定は60rpm採用値へ復元済みで、
  motor disabled、wheel=0、温度28/27degC、AMT/C620正常。
- 100rpmは固定PIでも改善余地があるが、120〜150rpm域は固定PI/固定FFを電流だけ増やしても
  安定な制動と短い収束を両立できない。高速化の正本は上記実装計画とする。

### 次の作業

1. schedule rpm/gain、未飽和・適用電流、飽和残差/時間、制動phaseのtelemetryを追加する。
2. 共通current scale後の実適用値を使うback-calculation anti-windupを4000raw固定で実装する。
3. 速度mode単体同定後に0/60/100/150rpm連続scheduleを導入し、60rpm非劣化から段階検証する。
4. unit 2/3でも同じ試験を行い、共通tableは3台の最悪値、個体trimは再現する差だけに限定する。

## 2026-07-31 (AMTソフトウェア原点をFlash保存・実機適用)

### やったこと

- G474REの最終2KiB Flashページ(`0x0807F800`)をリンカでファーム領域から分離し、
  AMT生カウントのCRC32付き24byteレコードを追記保存する実装を追加した。通常保存は消去せず、
  magic/version/CRC/commitを検査して最新sequenceを選ぶため、書込み途中でも直前値を保持する。
- `UNIT_CTRL`の`CALIB_SAVE_ZERO/CLEAR/PING`と`CALIB_RESULT(0x1C0+id)`を実装。
  保存/消去はdisabled、AMT/C620 fresh、両モーター出力軸1rpm以下でだけ許可する。
- 単ユニットWeb UIへ原点保存・状態読出し・確認付きクリアと、保存count/raw count/CRC/sequence表示を追加。
  保存成功時は次回Enable前のGUI目標も0deg/0rpmへ再シードする。
- ユーザーが機械原点へ合わせた実機unit 1で、生count `1503`をsequence `1`として保存。
  表示が`132.100deg`から`0.000deg`へ変わり、CRC errorなし。MCU reset後もboot時
  `valid=1 zero=1503 seq=1`、CAN/VCP角`0.000deg`を確認した。

### 現在の状態

- unit 1はAMT原点校正済み。Web UIは`http://localhost:8080`で起動中、モータはdisabled、
  wheel=0、AMT/C620正常。保存ページはsequence 1で空きあり。
- unit 2/3は同じ機械基準姿勢で個別に保存する必要がある。
- 正逆転最短化を使うため個々のステア実移動は最悪90deg。全輪共通原点からの純旋回は
  この120deg配置では`+60/0/-60deg`で表現できる。

### 次の作業

1. unit 2/3を接続し、各ユニット固有のAMT raw countを同じ手順で保存・reset保持確認する。
2. 現在の60rpmコミッショニング上限を、wheel=0で100→150→200→300 axis rpmと段階評価する。
   差動のhard包絡(純操舵約341rpm)は残し、wheel速度に応じて動的に下げる。
3. 3輪接地後、中央のflip最短化、共通desaturation、`PRESTEER→DEPART`を確認する。

## 2026-07-31 (単体の過適合を止め、Teensy 3輪協調制御コアへ移行)

### やったこと

- 150deg到着の1.4166s外れ値を追加追試する準備まで進めたが、3ユニットの個体差と接地摩擦が
  支配的という実機条件を踏まえ、単体浮上・特定角度への追加チューニングを中止した。
  Web UIはEnable前に終了し、ユニットは一度も駆動せずdisableのまま維持した。
- `central_firmware/`を新設し、Teensy固有I/Oから分離したC++11の3輪協調制御コアを実装した。
  車体twist/微分から3輪のsteer連続角、wheel rpm、steer rate FF、wheel accel FFを同時算出する。
- flipは中央だけが判断し、10degヒステリシス付き・実wheel 30rpm以下に限定。停止特異点では
  直前steer角を保持する。3輪の最悪motor-mode要求に合わせ、planned 422.1rpm包絡へ全輪を
  同一scaleで収めるため車体指令方向を維持する。
- 中央プロファイル完了に加え、新指令後に各STATUS3の`MOTION_SETTLED=0`を一度確認してから
  全3輪Highになった場合だけ完了する集約器を実装した。古いHighや1輪の通信staleでは完了しない。
- 直進、純旋回、停止角保持、低速flip、高速flip禁止、共通デサチュレーション、全輪settledの
  ホスト試験を追加し全件PASS。ユーザー確認により3ユニットは半径0.250mの円上へ120deg等配と
  確定。センサーモジュール搭載辺のunit 1/3を`+Y`側、unit 2を`-Y`側とし、座標を
  `(-216.5,+125)/(0,-250)/(+216.5,+125)mm`へ固定する設定関数を追加した。車輪半径は
  公称径65mmから0.0325mへ確定し既定設定へ反映。接地後は実効半径で上書き可能とし、半径が
  0以下なら全出力0で`false`を返す。

### 現在の状態

- 単ユニットfirmwareは前回採用版のまま。追加実機動作・Flash変更なし、disabled。
- 中央コアはホスト上で成立。Teensy 4.1のCAN/USB/安全I/Oにはまだ接続していない。
- 90deg収束は現プロファイル理論約0.38sに100ms settled dwellが加わるため、判定上の理想下限は
  約0.48s。実測中央値約0.71〜0.75sとの差を単体ごとに詰めるより、中央`PRESTEER`で出発待ちを
  隠し、3輪接地の最遅ユニットへ同期する方針とした。

### 次の作業

1. Teensy 4.1へCAN3 FlexCAN_T4アダプタと100Hz twist profilerを実装する。
2. 3ユニットを接地して共通scale、全輪settled、`PRESTEER→DEPART`を実機検証する。
3. 既知距離の直進から接地変形を含む実効車輪半径をユニット別に校正する。

## 2026-07-31 (observer速度でfriction FFを整形し収束時間を約21%短縮)

### やったこと

- observer推定速度の制御利用をA/Bした。終端速度ダンピングはwheel=265rpmで基準平均
  0.752sに対し10ms候補0.854sへ悪化したため、実装から除去した。
- wheel=0のbreakaway用friction FF=200rawを、observer軸速度0rpmで全量、10rpmで0まで
  線形に減衰する方式を実装した。静止時の突破力は維持し、移動中の余分な電流だけを抜く。
- 触れていない90deg・絶対角4点の12対12 A/Bで、従来一定FFは平均0.9555s/中央値0.7800s/
  最悪2.0402s、速度減衰FFは平均0.7570s/中央値0.7190s/最悪0.9747s。平均20.8%短縮、
  最悪52.2%短縮。`SET_CONFIG idx24`で減衰完了軸rpmを0〜100rpm変更可能にした。
- 既定10rpmへ変更してFlash後、wheel=0を12移動、wheel=265rpmを8移動し20/20収束。
  wheel=0平均0.7636s/最悪1.4166s、wheel=265平均0.7735s/最悪0.9726sだった。

### 現在の状態

- 採用firmwareをFlash済み(bin MD5 `5a48f40f44db9f6f19a6faee545043a3`)。
- observerはfriction FFの速度スケジュールにだけ使用。角度P、settled、安全判定は従来のまま。
- 通常STOP/disable後idle、最終角59.854deg、wheel=0、AMT/C620正常。
- A/Bログは`firmware/logs/webui-2026-07-31T08-18-51Z.log`、採用版回帰は
  `firmware/logs/webui-2026-07-31T08-21-54Z.log`。

### 次の作業

1. 残った1.4166sの絶対角150deg到着外れ値を、角度依存機構抵抗とobserver速度/PI積分で解析する。
2. wheel=1〜29rpmのfade遷移域と接地・3輪条件を回帰し、10rpm閾値を必要なら再調整する。
3. observer角を角度P、安全、settledへ接続するのはfault試験とinnovation閾値確定後に行う。

## 2026-07-31 (P1.5 相補observerを診断専用で実装・実機確認)

### やったこと

- G474の1kHz局所ループへ、2ms LPF後のmotor steer-mode速度を高周波予測、AMT22絶対角を
  低周波補正に使う相補observerを追加した。補正時定数は既定50ms、初回/reset後はAMTで
  再シードし、innovationはshortest angle errorで0/360deg境界を連続に扱う。
- 推定角`obsA`、推定軸rpm`obsR`、AMT innovation`obsE`をVCP/Web UIへ追加し、自動チューナの
  `samples.csv`にも保存するようにした。`SET_CONFIG idx23`で0〜1sをruntime変更できる。
- observerは現段階では診断専用とし、既存の角度P、`MOTION_SETTLED`、安全停止判定へは
  接続していない。専用ホスト試験で初回seed、wrap、ドリフト補正、tau=0、resetを固定した。
- build/flash/verify後、wheel=0と実wheel=265rpm保持で330↔30degのwrap通過を含む実機回帰。
  全移動が収束し、生VCP 292点でinnovation最大2.172deg/p95 0.954deg、静止時observer-AMT差
  p95 0.086deg。±360degスパイクなし。idx23を20msへ変更後50msへ復元する応答も確認した。

### 現在の状態

- observer入りfirmwareをFlash済み(bin MD5 `36452ab63553e842c338604a8c802cdb`)。
  runtime補正時定数は既定50msへ復元済み。
- 実機は通常STOP/disable後idle。最終角30.146deg、wheel=0、AMT/C620正常。
- observerは既存制御へ影響しない診断段階。実機ログは
  `firmware/logs/webui-2026-07-31T08-05-04Z.log`。

### 次の作業

1. 接地・3輪条件でinnovationの正常p95/p99と角速度推定誤差を計測し、滑り/バックラッシュの
   診断閾値と連続時間条件を決める。
2. 閾値を決めるまではobserverを制御・settled・安全判定へ接続しない。
3. P1.2 back-calculation anti-windup、P0.1連続unwrap角、CAN FD軌道は従来計画どおり別工程。

## 2026-07-31 (引継ぎ継続: 角度依存stall回帰完了・60rpm段階採用)

### やったこと

- 既存の角度依存friction補償を、10deg刻み境界42試行とwheel=75/265rpm各24試行で回帰し、
  合計90/90収束。15rpmはステア自体0.049degへ収束したが既知のdrive stick-slipで総合判定外。
- ロードマップ手順2の加速/制動FF 0/0.5/1.0を比較。絶対角4点を含む再試験で候補値に
  外れ値が残ったため、既定0.5/0.5を維持した。
- 手順4を継続し、ユニット側上限も含めた60rpm試験を26/26合格としてcommissioning既定へ
  昇格。80rpmは14/14収束したが60rpmより遅くなったため不採用、100rpmは未試験。
- firmware既定`steer_max_rpm=60`、Web既定cap=60rpm/rate=360deg/sへ更新しflash/verify。
  runtime `SET_CONFIG`上限はhard包絡相当341.1rpmへ拡張した。
- 自動試験ツールの旧friction FF=0・旧time scale=2復元バグを修正し、採用済み構成を
  試験後に壊さないようにした。詳細数値とログ場所は`firmware/PROGRESS.md`参照。

### 現在の状態

- 実機は60rpm既定の新firmwareで回帰14/14後、通常STOPしてidle。温度28/27degC。
- angle補償境界とwheelカップリングは解消確認済み。60rpm段階まで採用、80rpmは保留。
- 未コミット変更と本セッションの自動試験ログが残っている。

### 次の作業

1. 80rpmで増えた収束外れ値を内周追従・加速/制動FF・絶対角別に切り分ける。
2. 接地/3輪が利用可能になればロードマップ手順5へ進む。
3. P1.2 anti-windupはcurrent scalingを安全に再現する専用試験後に実装する。
4. P0.1連続unwrap角、CAN FD時刻付き軌道、Teensy中央実装は保留。

## 2026-07-31 (セッション総括: 実機収束をtime_scale理論値まで短縮・角度依存stall解消)

### やったこと

本セッションは前半でP0.3(mode包絡射影)・P1.4(連続デッドバンド)をコードレビューで
実装し、後半は実機(can0接続・ホイール浮上)へ長時間介入して収束性能を追い込んだ。
詳細な試行ログ・数値は`firmware/PROGRESS.md`の各セクション参照。

- P0.3/P1.4を実装・flash。wheel=0/265/600/1000/1200rpmの回帰で健全性確認。
- Kp=60/Ki=100を開ループstep応答の良さから一度flashしたが、closed-loop MOTION_SETTLED
  A/Bで明確な悪化(1.1-1.2s→1.8-3.7s)と判明し即座に120/50へ復元。**教訓: inner loop
  ゲインは開ループ応答だけで採否を決めず、必ずclosed-loop指標で検証する。**
  同日中に別件で`unit_bench.py`の即時disableがDCバス電圧スパイクを起こす事故が発生し
  (ユーザー指摘で発覚)、減速→disableの安全策を追加した。
- telemetry診断で間欠非収束の原因(commanded currentがbreakaway電流の半分程度しかなく
  純積分の立ち上がりを待っていた)を特定。wheel依存テーパ付きfriction FF=200を実装・flash
  し、wheel=0のstallを解消(wheel≠0は無影響)。
- ロードマップ「time scale段階縮小」を実機で完遂: 2.0→1.5→1.25→1.1→**1.0(理論値
  そのもの)** を複数絶対角・複数wheel rpmで34/34+追加trialすべて成功させ、既定値を
  1.0へ格上げした。
- mode ID(速度ループ単体同定)をwheel=0のみからwheel=265/600/1000/1200rpmへ展開
  (`unit_steer_mode_id.py --wheel-rpm`を新規実装)。wheel≠0では現行ゲインで良好・
  対称であることを確認し、非対称・非収束はwheel=0近傍に集中していると裏付けた。
- commissioning cap(40→60rpm)の動的化に実は入力側の固定クランプが残っていて
  無効化されていたバグを発見・修正。修正後cap=60は動作確認(15/16)したが、既定は
  40のまま据え置いた。
- **8方向×3往復(48試行)で間欠stallの角度依存性を定量化し、90-225deg帯への明確な
  偏りを実測で特定。** ユーザーが物理点検し、3Dプリント部品の積層継ぎ目の出っ張りが
  原因と判断(機構修正はせず制御で吸収する方針)。角度80-235deg(5degランプイン/アウト)
  でfriction FFを最大2倍にブーストする位置トリガー式補償を実装・flashし、**同じ
  8方向×3往復で48/48に完全解消**(修正前45/48)。

### 現在の状態

- Flash済みfirmware: Kp=120/Ki=50/tau=2ms、wheel依存テーパ付きfriction FF=200、
  角度依存(80-235deg)ブースト最大2倍、P0.3(mode包絡射影)、P1.4(連続デッドバンド)。
- `unit_web_ui.py`既定`trajectory_time_scale=1.0`(旧2.0)、`steer_commissioning_cap_rpm`
  は40のまま(動的化バグは修正済み)。
- `unit_bench.py`・`unit_steer_mode_id.py`とも、wheel≠0時の安全な減速→disableに対応。
- ハードウェアはidle・健全。本セッションの実機トライアル総数は概算250件超。
- 未コミット。変更ファイル: `firmware/src/control/unit_controller.c`、`firmware/src/main.c`、
  `tools/linux/unit_web_ui.py`、`tools/linux/unit_bench.py`、`tools/linux/unit_steer_mode_id.py`、
  `PROGRESS.md`、`firmware/PROGRESS.md`。

### 次の作業

1. より細かい角度刻み(10-15deg)でバンド境界(80/235deg)の精度を追い込む
   (このセッションでは着手直前で中断)。
2. wheel≠0での角度依存帯とのカップリング確認。
3. 他3基が同じ3Dプリント部品を使う場合、同様の角度依存点検・補償の要否を確認する。
4. ロードマップ手順2(加速・制動FF同定)、手順4(commissioning cap 60→80→100段階拡張、
   角度依存stallの目処が立ってから)、P1.2(back-calculation anti-windup)、
   P0.1(連続unwrap角)・pre-steer状態遷移は保留のまま。
5. Teensy中央実装は未着手(ドキュメントのみ)。

## 2026-07-31 (実機介入: mode包絡射影flash・stall原因特定・テーパ付きfriction FF採用)

### やったこと

- 前セクションのP0.3/P1.4実装後、実機(can0接続・ホイール浮上済み)へ直接介入し、
  `unit_steer_mode_id.py`で外周を切ったwheel=0 steer速度step/PRBSを70+試行実施した。
  Kp=60/Ki=100が開ループでは0% overshootの良好な候補と判明。
- Kp=60/Ki=100をmain.c既定へ反映しflashしたが、`unit_web_ui.py`のMOTION_SETTLED
  (製品契約のclosed-loop指標)でA/B検証したところ**明確に悪化**(1.1-1.2s→1.8-3.7s、
  1回未収束)と判明し、即座にKp=120/Ki=50へ復元・再flash・再検証した。
  教訓: inner loopゲインは開ループstep応答だけで採否を決めず、必ずclosed-loop
  MOTION_SETTLEDで検証してから採用する。
- 5-6回に1回起きる間欠非収束(0.5deg強で数秒粘る)をtelemetryで直接診断。
  commanded current(~450raw)が既知のbreakaway電流(850-950raw)を大きく下回ったまま
  `steer_min_rpm=0`で床が無く、純積分だけでbreakawayへ到達するのを待つ構造が原因と特定した。
- 定数Coulomb FF(既存の`steer_friction_ff_current`)を再検証。wheel=0のstallは解消するが
  wheel=265rpmの収束を1.1-1.4s→2.4-4.0sへ悪化させるトレードオフを確認(過去の不採用判断と
  整合)。`unit_controller.c`へ`target_wheel_rpm`30rpmで0まで線形テーパするロジックを追加し、
  wheel=0近傍だけに効かせる設計へ変更。wheel=0で14/14 stall解消、wheel=265/600rpmは無影響
  (1.18-1.59s)を確認してflash採用した。
- 実機介入中に重大インシデントが1件発生: `unit_bench.py run`がduration経過後
  `UNIT_CTRL disable`を無条件即送信する実装で、wheel=600-1200rpmのフル回転中に繰り返し
  切断したところ、ユーザーから「制動が急すぎて電圧上昇で電源落ちる」と警告を受けた。
  `unit_bench.py run`へ減速→disableの安全策(`--wheel-decel-rpm-per-s`等)を追加し再発防止。
  ハードウェア損傷は確認されていない(idle・feedback OK・温度正常に復帰)。詳細は
  `firmware/PROGRESS.md`。

### 現在の状態

- Flash済み既定値: Kp=120/Ki=50/tau=2ms(従来値のまま)、`steer_friction_ff_current=200`
  (新規、wheel 30rpm以上でテーパアウト)、P0.3(mode包絡射影)・P1.4(連続デッドバンド)込み。
- wheel=0/265/600(/一部1000/1200)で実機A/B・回帰とも良好。ユニットはidle・健全。
- `unit_bench.py`にwheel≠0時の安全な停止手順を追加済み。

### 次の作業

1. wheel=1000/1200rpmでのfriction FFテーパ後の回帰を実機確認する。
2. 絶対角を変えた反復試験で、残る間欠変動(0.5deg弱で数百ms)の統計を取る。
3. `docs/control/CENTRAL_COORDINATED_CONTROL.md`のロードマップ手順3(time scale 2.0→1.5→…→1.0)
   へ進む。
4. P0.1(連続unwrap角)・pre-steer状態遷移・P1.2(back-calculation anti-windup)は
   引き続き保留(理由は`firmware/PROGRESS.md`参照)。

## 2026-07-31 (P0/P1実装: mode包絡射影・動的commissioning guard・連続デッドバンド)

### やったこと

- ユーザーがwheel=0外周切りのsteer mode速度step/PRBS同定(`unit_steer_mode_id.py`)を
  実機で実施中の並行作業として、実装計画のP0/P1項目をコード側から自走で進めた
  (詳細は`firmware/PROGRESS.md`)。いずれもfirmwareは書き込みまで、Web UIは再起動まで
  現在進行中の実機テストへは影響しない変更。
- **P0.3 mode要求の包絡射影**: `unit_controller.c`の「steerを先にclampしdriveが残りを
  受け取る」非対称スキームを、`|steer_mode|+|drive_mode|<=motor_max_rpm`への共通scale射影
  へ置き換えた。両モード要求の比(=指令方向)を保ったまま469rpm diamondを守る。
  通常のwheel=0/265rpm試験のような非飽和域では無変化(469rpm予算に対して十分小さいため)。
- **固定40rpm上限→動的commissioning guard**: `tools/linux/unit_web_ui.py`の
  `steer_rate_available_dps()`にNoneで無効化できる`commissioning_cap_rpm`引数を追加し、
  `AppState.steer_commissioning_cap_rpm`(既定40rpmのまま、`/api/set`で変更・null化可能)
  経由でGUI/API双方から段階拡張できるようにした。既定挙動・self-check・240dps上限は変更なし。
- **P1.4 連続デッドバンド整形**: `unit_controller.c`のangle P項を、deadband境界で0へ不連続に
  落ちる旧実装から、境界でangle_kp*errorと連続に一致する二次テーパへ変更した。現在実施中の
  外周切りmode ID試験はこのコードパスを通らないため無影響。
- firmware Linux CMakeビルド(`firmware/scripts/build.sh`)、`unit_web_ui.py --check`、
  JS構文チェック、`git diff --check`はすべて合格。
- P1.2(back-calculation anti-windup)とP0.1(連続unwrap角)+pre-steer状態遷移は
  実機チューニング/大きな設計判断が必要なため今回は見送り、理由付きで次回へ持ち越した。

### 現在の状態

- `firmware/src/control/unit_controller.c`と`tools/linux/unit_web_ui.py`にコード変更あり
  (未コミット)。実機への反映(build.ps1/flash.ps1、Web UI再起動)はユーザー側の判断で実施。
- wheel=0速度step/PRBS同定は実機で進行中。実測ログはまだこのセッションでは確認していない。

### 次の作業

1. P0.3/P1.4を含む新ファームをbuild/flashし、wheel=0/265rpm正逆90degの回帰(現行12/12基準)が
   崩れていないことを確認してから、mode ID結果の反映(Kp/Ki/LPF更新)へ進む。
2. mode ID実測ログを基に速度PI・LPFを再同定し、time scale 2.0→1.5→...→1.0を段階的に縮小する。
3. P1.2(back-calculation anti-windup)は実機ログでFF起因とPI起因の飽和を切り分けてから設計する。
4. P0.1(連続unwrap角)とwheel=0 pre-steer状態遷移は、上記の局所帯域向上が一段落してから着手する。
## 2026-08-07 (ラジコン操作による走行動作を確認)

### やったこと

- ユーザー実施のラジコン試験で、無線操作から機体の走行動作まで成立したことを確認した。
- 操作入力から走行系までの統合経路が実機でつながったため、開発段階を単体・空走中心の確認から、接地状態の安全性・再現性・負荷評価へ進める。
- 試験結果の扱いと次段階の確認項目を`docs/testing/RC_DRIVE_TEST_2026-08-07.md`へ記録した。

### 現在の状態

- ラジコン操作による走行成立は確認済み。ただし、速度、走行時間、試験路面、battery条件、実施maneuver、電圧・電流・温度の定量logは未記録であり、性能または安全の受入試験完了とは扱わない。
- 高速走行・急制動へ進む前に、通信断、送信機停止、CAN timeout、E-stop、再起動時の不意再始動防止を確認する必要がある。

### 次の作業

1. 低速で前後・左右・旋回・斜行・並進旋回を正逆実施し、再現性とunit方向／steer反転を確認する。
2. battery A/B電圧・電流、contactor後motor bus電圧、C620 rpm/current/temperature、指令値、停止時刻を同一時系列で記録する。
3. 通常減速、送信機断、CAN断、E-stop、電源再投入を分けて試験し、安全状態遷移を確認する。
4. 25%から段階的に速度を上げ、急制動時の回生energyからbrake resistorとchopper要件を決める。

## 2026-08-06 (主電源遮断方式の再確認)

### やったこと

- C620主電源の遮断をMOSFET式solid-state switchへ置換する案を比較した。
- 回生時にOFF状態で双方向遮断するにはback-to-back MOSFET、high-side gate driver、並列均流、熱・SOA・短絡保護が必要になるため、Rev.Aの主遮断は機械式コンタクタを継続すると再確認した。
- `POWER_DISTRIBUTION_AND_ESTOP.md`に残っていたKILIGEN E228の採用／不採用の矛盾を、2026-07-26の実績根拠付き採用決定へ統一した。

### 現在の状態

- 主遮断はKILIGEN E228、コイル駆動はTeensy制御のlow-side MOSFETとする。
- prechargeと回生brake chopperは独立MOSFET回路として検討を続け、主遮断機能は担わせない。
- E228には正式なDC負荷遮断datasheetがないため、約83Aの過去実績を超えないこと、接点状態、実負荷時の温度確認が残る。

### 次の作業

1. E228主接点の摩耗・ピッティング・溶着兆候を目視確認する。
2. 負荷試験logから最大・連続電流を確認し、E228の約83A実績範囲内か判定する。
3. 独立precharge／brake chopper基板の回路要件と抵抗定格を確定する。

## 2026-08-05 (中央Teensy基板 I/O・回生制動仕様の再検討を保存)

### やったこと

- 中央基板の通信port、汎用GPIO、battery監視、contactor後監視、回生brake chopperについて対話で整理した。
- 旧I/O案を確定仕様として進めず、`SCHEMATIC_DESIGN_OPEN_ITEMS.md`のCTR-16を再オープンし、CTR-21〜25へ検討内容を保存した。
- 現時点の候補として、CAN1/2/3各GH3 x1、I2C x2、UART x1、USB-CDC、2信号単位のGH4 GPIO port、load側bus電圧監視、独立analog comparator式chopperを記録した。
- battery A/Bの市販I2C sensor x2、部室在庫`BM14270AMUV-LBE2`、chopper用既製current sensor moduleの案を記録した。

### 現在の状態

- 上記はすべて未確定の検討メモ。中央基板requirements、Teensy pin assignment、architecture decisions、KiCad回路図には反映していない。
- 特にCAN connector数、I2C sensor型番/address、UART/SPI/GPIO port数、INA238を残すか、chopperをRev.Aへ含めるかが未確定。

### 次の作業

1. 対話を再開し、中央基板の外部接続機器一覧から通信port数を1項目ずつ確定する。
2. battery sensorとchopper current sensor moduleの型番を確認する。
3. 全項目の合意後にrequirements、pin assignment、architecture decisions、回路図を一括更新する。

## 2026-08-05 (Teensy socket pinの階層ラベル／未使用pin整理)

### やったこと

- `hardware/central-board/central-board/modules/200-teensy.kicad_sch`で、使用する44 socket pinの信号名を階層ラベルとしてJ1/J2のpin端へ直接接続した。
- 未使用のTeensy pin 33/37/38/39（socket pad 25/29/30/31）はtest pointへ出さず、回路図上でNo Connect（×）を付けた。
- 再生成用の`tools/kicad/annotate-teensy-hierarchical-pins.ps1`を追加し、pin割当正本とarchitecture decisionsも同じ方針へ更新した。
- KiCad 10 CLIでchild PDF出力、root netlist出力、ERC実行を行い、Teensy sheet内のpin未接続、label dangling、No Connect danglingが各0件であることを確認した。

### 現在の状態

- Teensy socket sheet単体では、使用pinと未使用pinを回路図上で直接判別できる。
- root sheet symbolにはTeensy childの階層pinをまだ配置していないため、root ERCには41種類の`hier_label_mismatch`が残る。他moduleを含む正式な親子sheet接続/ERC収束は未完了。

### 次の作業

1. rootのTeensy sheet symbolへ階層pinを取り込み、CAN・電源・安全・拡張module側の同名netへ接続する。
2. 他moduleも正式symbol／階層labelへ揃え、module単体からroot全体の順でERC 0へ収束させる。

## 2026-08-04 (中央基板 参照回路図＋簡易BOM PDFへ作り直し)

### やったこと

- 前回のKiCad階層sheet PDFは配線表を分割しただけで、人間が回路を追うreview資料として不適切だったため正本扱いをやめた。
- `UNIT_BOARD_SCHEMATIC_WITH_BOM`と`ODOMETRY_BOARD_SCHEMATIC_WITH_BOM`のA3横templateを再確認し、同じ「1機能=1ページ、大きな簡易回路図、重要caption、簡易BOM、page footer」構成で中央基板版を作成した。
- `docs/electrical/CENTRAL_BOARD_SCHEMATIC_WITH_BOM.html`をsource、`output/pdf/CENTRAL_BOARD_SCHEMATIC_WITH_BOM.pdf`をreview PDFとして作成した。全7ページ:
  1. 5 V input/eFuse/star distribution
  2. Teensy socket/pin function/mechanical keepout
  3. CAN interface x3
  4. E-stop hardware loop/contactor driver
  5. isolated E-stop monitor/rearm/24 V sense
  6. INA238/external Kelvin shunt
  7. expansion I/O/test access/review gates
- HTML各pageを1600x1051 PNGへrenderし、全ページを目視確認した。右端clip、CAN bus assignment欠け、Teensy socket label重なり、safety page下端labelを修正後、PDFを再出力した。

### 現在の状態

- オドメトリ／駆動module基板の既存PDFと同じ読み方で、中央基板を機能単位にreviewできる。
- KiCad階層sheetは転記/ERC用の下位資料。人間reviewの正本は新しい`SCHEMATIC_WITH_BOM` PDF。

### 次の作業

1. 新PDFをpage 1から順に人間reviewし、eFuse threshold、24 V protection、coil TVS、shunt source fuse、rearm位置を確定する。
2. 確定内容をKiCad正式symbolへ転記し、module単体からERC 0へ収束させる。

## 2026-08-04 (中央基板回路図を責務別moduleへ再構成)

### やったこと

- A3 1枚へ全回路を詰めた初版は人間reviewに不向きだったため廃止し、`central-board.sch`をroot index、以下6枚をchild sheetとする階層構成へ作り直した。
  - 100 Power input/eFuse/star distribution
  - 200 Teensy socket/pin map/safety GPIO default
  - 300-500 CAN communication x3
  - 600 E-stop/contactor/isolated monitor/motor bus sense
  - 700 INA238/external Kelvin shunt interface
  - 800-900 expansion/test access
- `tools/kicad/generate-central-board-modules.ps1`を追加し、詳細回路generatorから責務別sheetを再現可能にした。
- KiCad CLIでroot＋6 child sheetsの読込み、7ページPDF、netlist、各sheet SVG出力を確認し、全ページを画像renderして目視確認した。

### 現在の状態

- 担当者はroot sheetから自分の機能sheetだけを開いて、部品、pin、保護、TBD gateを独立してreviewできる。
- sheet間はglobal labelで接続している。現段階は引き続きreview draftであり、正式symbol化とERC 0件化は次工程。

### 次の作業

1. 各担当moduleでdatasheet対照reviewを行い、TBDとpin mappingを閉じる。
2. legacy child sheetsを現行KiCad形式へ変換し、正式symbol/pin type/footprintへ置換する。
3. module単体→root全体の順でERC 0件へ収束させる。

## 2026-08-04 (Teensy中央基板 人間レビュー用回路図作成)

### やったこと

- `hardware/central-board/central-board.sch`へA3横1枚のflat schematicを作成した。100=5V/eFuse、200=Teensy socket、300/400/500=CAN1/2/3、600=E-stop/contactor、700=INA238、800/900=expansion/testの機能blockに分け、pin番号・net名・TBD事項を図面上で追えるようにした。
- `output/pdf/central-board-review.pdf`をKiCad CLIから出力し、SVG/PNG renderでA3全体のblock配置、文字欠け、title blockを目視確認した。生成元は`tools/kicad/generate-central-board-schematic.ps1`へ保存した。
- Teensy 4.1はPJRC推奨24x1 socket x2を使い、Teensy直下面を部品/test point/露出copper禁止keepoutとする方針へ修正した。
- review中に判明した設計修正をrequirements、schematic reference、architecture decisions、open itemsへ反映した。
  - Micro-Fitはsingle-row `43650-0600` / `43645-0600`へ修正。旧`43025-0600`はdual-rowで嵌合しない。
  - LTV-847S入力を6.8kΩ x2から2.2kΩ x2、約5mAへ修正。
  - contactor clampを1N4007単独からdiode+TVSの実測選定へ変更。
  - TPS259470 OVLO、24V input reverse/surge保護、shunt sense source fuseを未確定gateとして明示。
- `hardware/central-board/README.md`へ回路図の開き方、review手順、`.kicad_sch`移行後にERC 0件をPCB開始条件とすることを記録した。

### 現在の状態

- 部品、pin番号、net、安全経路を人が照合できるRev.A review draftとPDFがある。KiCad 10で回路図/PDF/netlistを読み出せる。
- 現回路図はpin-explicit generic symbolとlegacy `.sch` labelを含むため、ERC acceptance対象ではない。正式symbolへ置換し現行`.kicad_sch`へ保存した後のERC 0件がPCB着手条件。
- PCBは未作成。Teensy socket方式は確定したが、stacking高さと機体内サービス空間はCAD照合が必要。

### 次の作業

1. KiCad GUIで`central-board.sch`を開いて現行`.kicad_sch`へ変換し、TPS259470/TCAN1051/INA238/LTV-847S/Teensyの正式symbolとpin typeへ置換する。
2. eFuse threshold worst-case計算、24V reverse/surge部品、contactor TVS、shunt source fuse、rearm button配置を確定し、図中TBDを閉じる。
3. No Connect/PWR_FLAGを整理してERC 0件へ収束させ、人間cross-check後にPCB placementへ進む。

## 2026-08-04 (Teensy 4.1中央基板 Rev.A 要件・回路入力固定)

### やったこと

- 中央基板のP0未解決事項を整理し、PJRC公式pinoutに基づくCAN1/2/3、安全I/O、I2C、SPI、UART、ADC、GPIOの全ピン割当を`docs/electrical/TEENSY41_CENTRAL_PIN_ASSIGNMENT.md`へ固定した。
- Teensy 4.1はSamtec `SSQ-124-03-G-S` x2のsocket実装、VUSB-VIN pad切断、CAN3=Drive FD、CAN1=Sensor、CAN2=Expansionとした。
- 5V主入力を`XT30PW-M`+`TPS259470LRPWR`へ確定し、逆接・逆流・突入・過電流・過熱を保護する方針、`RILM=750Ω` typ 4.45A、Teensy枝`1206L075/16YR`を決めた。
- E-stop監視を`LTV-847S`、contactor driverを`IRLML0100TRPBF`+1N4007、操作panelをMicro-Fit 3.0 6pin、物理再アームbutton必須へ固定した。
- バッテリー監視を`INA238AIDGSR`+外付け100A/75mV Kelvin shuntとし、83A級主電流を中央PCBへ流さない構成へ決めた。
- 回路block、接続値、connector pin、PCB配置配線制約、bring-up試験を`docs/electrical/CENTRAL_BOARD_SCHEMATIC_REFERENCE.md`へ記録し、architecture decisions・中央要件・open items・document indexを更新した。
- `git diff --check`で文書差分にwhitespace errorがないことを確認した。

### 現在の状態

- 中央基板Rev.Aの電気要件とKiCad転記入力は固定済み。KiCad回路図・PCBはまだ未作成。
- PCBは4層、暫定100mm x 80mm、四隅M3として開始できる。最終外形・取付穴・connector引出方向は機体CADとの照合が必要。
- 外付けshuntは電気仕様100A/75mV、Kelvin端子まで固定し、正式型番は分電盤の機械寸法確認待ち。

### 次の作業

1. `hardware/central-board/`へKiCad projectとA3 flat schematicを作成し、power、Teensy、CAN x3、安全I/O、battery monitor、expansionの順にERCを収束させる。
2. BOMとfootprintを正式発注型番へ紐付け、Teensy socket列間・XT30極性・Micro-Fit pin 1を現物/図面で二重照合する。
3. 機体CADから基板許容外形、取付穴、USB/CAN/5V/24V harnessの引出方向を確定し、placement/routing、DRC、製造出力へ進む。

## 2026-07-31 (ステア応答高速化・wheel=0操舵 実装計画)

### やったこと

- 最高steer rpmだけを広げず、速度mode単体同定→加速/制動FF同定→time scale縮小→
  速度/加速度包絡拡張→接地3輪回帰の順で理論限界へ近づけるロードマップを
  `docs/control/CENTRAL_COORDINATED_CONTROL.md`へ追加した。
- wheel rpm=0でもsteer角を独立制御することを正式な契約とし、停止角保持、明示pre-steer、
  ETAへの操舵時間算入、ゼロ速度付近の角度ヒステリシス、純操舵非干渉試験を計画へ追加した。
- 主要運用を「指定poseへ到着→タスク→別poseへ移動」とし、`ARRIVE_SETTLED→TASK_HOLD→
  PRESTEER→DEPART`を中央状態遷移へ追加した。低速域は固定40rpmを最終値にせず、
  `Tsettle/Tfeasible`で理論限界への接近を評価する。
- 現行の`min(40rpm, planned包絡)`はcommissioning guardへ格下げし、本番は
  `margin*469rpm`から実効wheel profile rpmを差し引く連続包絡を通常上限にする方針を追加した。
  初期margin=0.90ではwheel=0/265/1200rpm時の上限は307.0/240.7/6.98 steer軸rpmとなる。
- 現コードレビューから、連続unwrap角、時刻付き1kHz局所補間、mode要求の包絡射影、
  back-calculation anti-windup、motor速度+AMT角observer、モデル加速FF、bounded DOB、
  2x2 mode非干渉補償を優先度付き実装項目として追加した。
- 駆動中央バスをTeensy CAN3-G474 FDCAN1のCAN FD nominal 1Mbps/data 2Mbps+BRSへ更新した。
  32byte軌道を200〜250Hzで3輪へ送り、broadcast commit後にG474が1kHz補間する。
  F405センサーCANとC620 CANはClassic 1Mbpsを維持する。

### 現在の状態

- wheel=0の正逆90deg操舵は現ファームと空走試験ですでに成立している。
- 速度mode単体同定ツールは実装済みだが、`firmware/logs/steer-mode-id/`の実測ログはまだない。

### 次の作業

1. 固定治具・ガード・非常停止を準備し、現行Kp=120/Ki=50/LPF=2msのwheel=0速度step/PRBS基準ログを取る。
2. 純操舵中の実wheel rpmと正味回転量を記録し、mode非干渉を確認する。
3. タスク側からpre-steer許可を受ける中央状態遷移と、ゼロ速度時の明示steer目標保持を実装する。
4. Web UIの固定40rpm上限を無効化可能なcommissioning guardへ変更し、planned/hard動的包絡を中央・ユニットで共通化する。
5. 連続unwrap角と時刻付き軌道契約を先に実装し、中央プロファイルとファーム内ランプの二重化を解消する。
6. G474 FDCAN1とTeensy CAN3を64byte/BRS対応にし、32byte軌道+commitと48byte状態を実装する。
7. 内周速度帯域を確定後、time scaleを2.0から段階的に1.0へ縮小する。

## 2026-07-31 (リアルタイムベクトル操作・空走制御セーブポイント)

### やったこと

- 2D速度ベクトルGUIを、Enter確定式からEnable中約30Hzのリアルタイム指令へ変更した。
  矢印キー/Shift微調整/ドラッグ/Escゼロをサポートし、最新入力だけを送信する。
- Enable時はAMT実角度をsteer初期目標に採用し、wheel目標/プロファイルを0へ初期化することで、
  Disable中のdraftや以前の指令による意図しない発進を防ぐ。
- wheel rpmから200Hzでplanned/hard包絡線を再計算し、高wheel rpmほどsteer rpmを連続的に
  減らす本番目標生成をGUIにも適用した。
- 実機でwheel=100rpm、steer=59.854→69.854degを30Hz相当で連続入力し、
  最終70.049deg/104.2rpm、`MOTION_SETTLED=1`を確認した。試験後のSTOPでwheel 0へ復帰した。
- Python構文、Web UIセルフチェック、JavaScript構文、`git diff --check`は合格。

### 現在の状態

- 空走単体制御は、本番形式のwheel rpm+指定角度、time scale=2、rpm包絡線、CAN収束判定、
  リアルタイムGUIまで一続きで動作している。現最良制御はG474へFlash済み。
- Web UIはport 8080で稼働中。保存時点の実wheel/実効wheelは0rpm。Unit Enable状態はtrueのため、
  操作終了時はGUIのSTOPまたはDisableで明示的に停止すること。
- 空走の手応えは強いが、手で回転輪へ負荷を与える試験は再現性と安全性がないため今後行わない。

### 次の作業

1. モータDisable・ステア静止を条件に、治具で機械正面を合わせてAMTゼロオフセットをFlash保存する。
   再起動後に0/90/180/270degと回転方向を検証する。GUIからのゼロ保存操作も追加候補。
2. 固定治具・ガード・非常停止を用意し、代表実車輪荷重でwheel=75/265/1200rpm、正逆90deg、
   急反転、連続8の字を実施する。手で負荷は掛けない。
3. `2*Tmin+0.35s`、角度定常誤差0.5deg、wheel誤差`max(12rpm, 6%)`を暫定受入条件とし、
   電流・母線電圧・温度・包絡線制限率を保存する。失敗時は摩擦補償/トルクFFを先に調整する。

## 2026-07-31 (理論時間x2軌道・CAN収束フラグ・現最良制御の焼込み)

### やったこと

- wheel rpmによる差動モータ包絡、steer最大rpm、非対称加減速を含む台形/三角形の
  `hard Tmin`/10%予備付き`planned Tmin`をWeb UIへ実装した。通常指令はtime scale=2とし、
  steer速度1/2・加速度1/4、wheel rpmランプ1/2で本番相当の目標を生成する。
- G474へSTATUS3を実装し、角度0.5deg、実steer軸1rpm、wheel追従、steer/wheel FF停止を
  100ms連続で満たすと`MOTION_SETTLED`を立てるようにした。STATUS1/3=20ms、STATUS2=50msを
  通常送信し、idx22はベンチ高周期overrideへ変更した。
- 現最良の空走値`steer PI=120/50、mode LPF=2ms、angle Kp=4/moving=1、deadband=0.3deg、
  accel/decel FF=0.5/0.5`を起動時既定へ反映し、G474へFlash/verifyした。
- 本番契約と同じ`SET_TARGET(wheel rpm, 指定角度)`+`SET_TARGET_FF`で、wheel=0/265rpm、
  正負90degを各3回回帰した。time scale=2の12試行はCAN収束12/12、監視期限
  `2*Tmin+0.35s=1.273s`以内12/12、平均1.146s、最悪1.250s、最大overshoot 1.054degだった。
- GUIへwheel/steer実rpm、hard/planned理論時間、2倍軌道、CAN収束状態を表示した。
  2D速度ベクトルの先端を矢印キー/ドラッグで動かすと、Enable中は約30Hzで
  方向=steer角、長さ=wheel rpmをリアルタイム送信するパッドを追加した。Disable中はdraftのみで、
  Enable時は実角度+wheel 0から安全に開始する。最大長は10%予備付きpure-wheel上限1228rpm。
- 実機へ30Hz相当で59.854→69.854degを連続入力しながらwheel=100rpmを指令した。
  最終70.049deg/104.2rpmでCAN収束flagを確認し、STOP後はDisable・wheel 0rpmへ復帰した。
- wheel=1200rpm定常ではplanned steer上限6.98軸rpm、time scale=2後の実指令3.49軸rpmを確認。
  wheel rpmの増減に応じて毎200Hz周期で包絡線を再計算し、steer rpm上限を連続的に増減する。

### 現在の状態

- 最終ファームをG474へ書込み・検証済み。リアルタイム版Web UIはport 8080で起動中、ユニットはDisable。
- 単一ユニット空走では2倍軌道+0.35s監視余裕を12/12で満たす。倍率1の厳しいゲイン試験は
  収束11/12・2*Tmin以内7/12で、終端静止摩擦は残る。

### 次の作業

1. 接地荷重・床材・バッテリー電圧を跨ぐ回帰で追従残差p99を測り、0.35s監視余裕を更新する。
2. Teensy中央100Hzへ10%予備包絡、3輪共通time scaling、STATUS3完了集約を移植する。
3. 終端摩擦は一定floorでなく、摩擦推定/DOBまたは終端専用補償で改善する。

## 2026-07-31 (ステア自動校正・理論速度への接近)

### やったこと

- 実機の粗→細自動探索をKp/Kiだけでなく、angle P/deadband、mode速度LPF、電流上限、
  加速度FF、ステア加速/制動へ拡張した。指令/実測電流peakと運動学的下限比も自動集計する。
- 中央側ベンチ目標生成を200Hzへ上げ、ステア加速3600deg/s^2と制動2250deg/s^2を分離した。
- 局所既定値をsteer mode Kp/Ki=80/25、angle Kp=4、速度LPF=10ms、加速度FF=0.75へ更新し、
  build/flash/verifyした。
- wheel=0/265rpm、正逆90degを各3反復したFlash後回帰は12/12成功。平均0.760s、最悪0.924s、
  理論0.375s比の平均2.03、最大overshoot 2.64deg、温度peak 30degCだった。旧平均1.185sから約36%短縮。
- 電流上限3000〜6000raw比較では指令peakが約2000rawに留まり、電流クランプが律速でないことを確認した。
- 校正を「内周速度PI→外周angle P→FF/プロファイル→負荷・床材ロバスト検証」に分ける手順を
  `docs/testing/UNIT_AUTO_TUNER.md`へ記録し、非対称ステア加速/制動を設計決定へ追加した。
- 巡航中の外周Kp干渉による中間カクつきへ、moving angle Kp=1からhold Kp=4へ連続補間する
  2自由度外周を追加しflashした。加速FF=0.75、制動FF=1.0も分離した。
- 300/360deg/sはovershoot増加で240deg/sより遅く、内周速度帯域が次の律速と判定した。
  最低速度floorと一定steer摩擦FFも悪化したため0へ戻した。
- 定常の多くは0.68〜0.92sだが、冷間1発目が0.527deg残る11/12バッチもあり、初回静止摩擦と
  絶対角依存の再現性は未解決。全ログは`firmware/logs/auto-tune/`へ保存済み。

### 現在の状態

- 最新ファームを書込み済み。200Hz Web UIは起動中、ユニットはDisable。
- 空走採用値はファーム/Web UI/自動調整器で一致している。

### 次の作業

1. **次セッション最優先:** 外周を切ったsteer mode速度step/PRBS同定モードを追加し、
   10ms→5ms以下の速度LPFで内周Kp/Kiを再同定する。
2. 接地時は空走値近傍だけ再探索し、床材・荷重を跨いだ最悪値で共通ゲインを決める。
3. Teensy中央制御へ非対称ステア加速/制動と200Hz相当の目標生成を移植・検証する。

## 2026-07-31 (差動ステア制御の高速収束・rpm包絡線・回生減速方針)

### やったこと

- 機構抵抗低下後の操舵発振を実機ログで切り分け、中央側目標生成を定速スルーから制動付き
  台形/三角形プロファイルへ変更した。90deg収束は最大240deg/s・加減速720deg/s^2を採用。
- `KINEMATICS_AND_RPM.md`の実測済みステア比`8/11`を正本として照合し、
  `DYNAMIC_CONTROL_PLAN.md`と`CENTRAL_COORDINATED_CONTROL.md`に残っていた旧`2/11`の
  包絡線式・数値表を修正した。
- 中央からユニットへの主目標を`omega_w, theta_s`、軌道微分をFFとして併送、中央100Hz・
  ユニット局所1kHzとする指令契約を`CENTRAL_COORDINATED_CONTROL.md`へ明記した。
- 単一モジュール式`|n_drive|/1364 + |n_steer|/341.1 <= 1`をWebUI目標生成へ接続し、
  wheel=1300rpm時のsteer要求240deg/sが96.5deg/sへ自動制限されることを実機確認した。
- 高rpm急減速の回生電圧上昇対策として、中央でwheelを非対称ランプに通し、反転は0rpm経由、
  通常STOPは減速完了見込み後にdisableする方針を`ARCHITECTURE_DECISIONS.md`へ確定事項として追加した。

### 現在の状態

- 改良版WebUIは起動中、ユニットはDisable。ファーム局所ループは1kHzのまま。
- WebUI既定はsteer加減速720deg/s^2、wheel加速1000rpm/s・減速500rpm/s。
- 500rpmからのSTOPは1.51s待機し、disable時実測0.015rpm。ビルド・セルフチェック合格。

### 次の作業

1. WebUIで検証したプロファイル・包絡線・非対称wheelランプを中央Teensy 100Hz制御へ移植する。
2. DCバス電圧を測定し、高rpm減速率500rpm/sの安全余裕を確認する。
3. 低抵抗化後の25/40rpm積分フロアA/Bを完了し、摩擦補償値を再同定する。

## 2026-07-29 (シルク手直し後 Gerber・ステンシルZIP再生成)

### やったこと

- ユーザーによる表面シルク手直し後のPCB(2026-07-29 13:12:32保存)を対象に製造出力を再生成した。
- ゾーン再フィル込みDRCで違反0件・未接続0件・Footprint error 0件を確認した。
- 既存のGerber ZIP、ステンシルZIP、展開ディレクトリを最新内容で置き換えた。
- F.Pasteは234開口、B.Pasteは0開口のため、ステンシルZIPはF.Paste+Edge.Cutsの片面用とした。

### 現在の状態

- `output/fabrication/odometry-board-revA-gerbers.zip`と`odometry-board-revA-stencil.zip`はシルク手直し後の最新版。

### 次の作業

1. 発注サイトのGerber viewerで手直し後シルク、基板外形、穴を最終確認する。

---

## 2026-07-29 (F405オドメトリ基板 Gerber・ステンシル製造ZIP作成)

### やったこと

- 保存後の最新PCBで、IMUコネクタ機能シルク6文字を0.6mmから基板制約の0.8mmへ修正した。
- 埋込みQR/ロゴおよび意図的なローカルFootprint差分について、ライブラリ比較DRCをignoreへ設定した。
- ゾーン再フィル込みDRCで違反0件・未接続0件・Footprint error 0件を確認した。
- 4層銅、表裏マスク/シルク、外形、PTH/NPTHドリルを含む`odometry-board-revA-gerbers.zip`を作成した。
- F.Paste(234開口)+Edge.Cutsを含む片面用`odometry-board-revA-stencil.zip`を作成した。B.Pasteは0開口のためステンシルZIPから除外した。

### 現在の状態

- 製造用Gerber ZIPと表面ステンシルZIPは`output/fabrication/`に作成・検証済み。

### 次の作業

1. 発注サイトのGerber viewerで層構成、外形、表裏シルク、穴を最終目視確認する。
2. ステンシル発注では片面(F.Paste)として指定し、厚さとフレーム有無を選択する。

---

## 2026-07-29 (F405オドメトリ基板 機能シルク仮配置)

### やったこと

- 基板名/Rev、AMT WHEEL 1/2/3とpin配列、PWR/RUN/COMM/ERR、SENSOR CAN、CAN TERM、5V IN、SWD/UART、ID DIP、IMUの機能シルクをF.SilkSへ仮配置した。
- 後から人が個別に移動できるよう、26個の独立したPCB textとして配置した。
- シルク文字高さを基板制約の0.8mm以上、線幅を0.1mmへ統一し、長いSWD/IMU pin列は2行へ分割した。
- KiCad 10トップ面レンダリングで内容を確認し、ゾーン再フィル込みDRCで違反0件・未接続0件・Footprint error 0件を確認した。

### 現在の状態

- 機能シルクは基板内へ仮配置済み。密集部では部品外形・コネクタ・他ラベルとの重なりがあるため、最終位置はPCB Editorで人が調整する。

### 次の作業

1. PCB Editorで各ラベルを見やすい位置へ移動し、コネクタ実装後も読めることを確認する。
2. F.SilkS Gerberを出力し、基板端欠け・パッド上・コネクタ下の文字がないことを最終確認する。

---

## 2026-07-29 (F405オドメトリ基板 部品番号非表示・DRC 0件化)

### やったこと

- PCB上の全68個のFootprint Referenceを非表示にし、部品外形・pin 1/極性マークは残した。
- 同一座標に重複していたGND viaを1個削除し、意図的なローカルFootprint差分チェックはDRCでignoreへ設定した。
- ゾーン再フィル込みのKiCad 10 CLI DRCで、違反0件・未接続0件・Footprint error 0件を確認した。
- 残すべき機能シルクを`ODOMETRY_BOARD_REQUIREMENTS.md`へ列挙した。

### 現在の状態

- 部品番号シルクは非表示。基板上には機能シルクを今後配置する余地がある。
- 電気的DRCは0件。シルククリアランス、Footprintライブラリ差分などの意図的なチェックはignore設定。

### 次の作業

1. 要件書の一覧に従い、基板名/Rev、コネクタ信号、AMT輪番号、LED、ID DIP、CAN終端、デバッグ、IMU軸方向の機能シルクをPCBへ配置する。
2. F.SilkS Gerberを出力し、コネクタ下・パッド上・基板端で文字が欠けないことを確認する。

---

## 2026-07-28 (F405オドメトリ基板 配線DRC収束・共有)

### やったこと

- ユーザーがKiCad PCB Editorでオドメトリ基板の配線を修正し、未接続を0件へ収束させた。
- シルク自体は残し、`silk_edge_clearance`、`silk_over_copper`、`silk_overlap`をDRCの`ignore`へ設定した。
- KiCad 10.0.4 CLIでPCB未接続0件を確認した。
- push前確認で、回路図には`U3/U7/U9 74LVC2G17`の電源ユニットC未配置によるERC error 3件、warning 3件が残っていることを確認した。

### 現在の状態

- PCBの電気的未接続は0件。
- DRCの残りはローカル変更Footprintのライブラリ差分と重複穴の警告で、シルク関連警告は非表示。
- 回路図ERCは未収束で、`74LVC2G17` x3の電源ユニット配置が必要。

### 次の作業

1. AMT102入力3シートへ`U3C/U7C/U9C`を配置し、3.3V/GNDへ接続してERCを再実行する。
2. 重複穴警告の対象を確認し、実重複なら片方を削除する。
3. ローカルFootprint差分を確認し、意図した差分だけ個別除外する。

---

## 2026-07-26 (中央基板 メインコンタクタ確定)

### やったこと

- モジュール評価計画の策定に続けて、中央Teensy基板の要件を固めて回路作成に入る段階へ移った。`docs/electrical/CENTRAL_BOARD_REQUIREMENTS.md`を確認し、CAN構成・mini PC接続・安全I/Oの設計思想は既に確定済みで、回路作成前の唯一のブロッカーがメインコンタクタの正式型番であることを特定した。
- 所有品`KILIGEN E228`(24V DC、100A表記)について、販売情報上の連続使用目安50〜60Aに対し正式なDC負荷遮断定格データシートが無い問題を確認し、採用可否の判断手順(コイル電流確定→想定電流の上限設計→実負荷相当での遮断試験+接点目視検査)を`ARCHITECTURE_DECISIONS.md`・`CENTRAL_BOARD_REQUIREMENTS.md`へ暫定採用として記録した。
- ユーザーがコイル仕様(定格コイル電圧24V DC、コイル電力1.8W、コイル抵抗300Ω、動作電圧14〜16V、解放電圧6〜8V、最大印加電圧28V DC)を確認。計算上のコイル電流は約75〜80mAで、コイル抵抗・電力表記が相互に整合することを確認し、コイルドライバ設計(ロジックレベルNch MOSFET、Vgs(th) 2V以下、Vds 40〜60V級+1N4007フライバック)に反映した。
- 主接点側のDC負荷遮断定格について、ユーザーから前回ロボコン機体でこの個体を使用し、約2000W(24V換算で約83A)の通電中にE-stop等で遮断できた実績があるとの確認を得た。販売情報上の連続使用目安50〜60Aを上回る電流での負荷遮断実績のため、正式データシートの代替根拠として採用し、フル再検証キャンペーンは不要と判断した。残る作業は再利用前の主接点摩耗・ピッティングの目視検査のみとした。
- `docs/electrical/CENTRAL_BOARD_REQUIREMENTS.md`と`docs/ARCHITECTURE_DECISIONS.md`のメインコンタクタ関連記述を上記内容で更新した。

### 現在の状態

- メインコンタクタは`KILIGEN E228`で確定。コイル側の設計値は確定済み、主接点側は前回ロボコンでの実績を根拠として採用し、残作業は目視検査のみに縮小した。
- コイルドライバの具体的なMOSFET品番はまだ選定していない(Vgs(th) 2V以下、Vds 40〜60V級という条件のみ確定)。
- 中央基板の他の未確定事項(5A主入力の逆接/逆流保護、Teensy/拡張枝のヒューズ定格)は今回のセッションでは着手していない。

### 次の作業

1. `KILIGEN E228`の主接点を目視検査し、摩耗・ピッティングがないか確認する。
2. コイルドライバのMOSFET品番を選定する(Vgs(th) 2V以下、Vds 40〜60V級)。
3. 中央基板の残る未確定事項(5A主入力逆接/逆流保護、Teensy/拡張枝ヒューズ定格)を確定し、回路図入力へ進む。

---

## 2026-07-26 (オドメトリ+IMUモジュール評価計画の策定)

### やったこと

- 単一モジュール評価計画の策定に続けて、オドメトリ基板(3輪AMT102+ICM-42688-P、unitId=4)のpose精度をどう評価するかを検討した。
- 2次元経路(XY全体)をトレースする治具は製作難度が高いため不採用とし、代わりに**直線スライダー試験(各輪独立、既知距離で線形換算精度を確認)+回頭ピボット試験(既知角度、平行2輪の差分計算に使うトレッド幅の校正誤差を確認)**の2試験で系統誤差を切り分ける方針とした。直線試験だけでは回頭誤差(トレッド幅誤り)が原理的に検出できない(平行2輪は直線移動中は差分が常時ゼロになるため)ことを確認し、2試験が両方必要と結論した。
- IMUセンサフュージョンの重み付けについて、手動チューニングではなく各センサの誤差特性を先に測定してから重みを導出する方針とした。ジャイロは静止積分によるドリフト特性測定、ホイールオドメトリのθ誤差は回頭ピボット試験(スリップが出やすい条件を振る)で測定する。
- オドメトリ+IMUノードの更新周波数を「①推定値そのものの精度(内部積算レートで決まる)」と「②消費側が使う値の鮮度(配信レートで決まる)」に分けて整理した。中央Teensyの車体逆運動学が100Hzで動く設計(`control/CENTRAL_COORDINATED_CONTROL.md`)であることから、配信は100Hzが妥当と結論し、これが既存の`ODOMETRY_BOARD_REQUIREMENTS.md`のpose 100Hz配信仕様と整合することを確認した。ユニットMCUの1kHzループはSET_TARGET追従用の別経路でオドメトリを消費しないため、そちらに配信レートを合わせる理由はないことも整理した。
- 上記を`docs/testing/ODOMETRY_IMU_EVALUATION_PLAN.md`へ新規文書化し、`docs/PROJECT_DOCUMENT_INDEX.md`へ11.3として登録した。

### 現在の状態

- 評価計画は文書化済み。治具製作・実測はまだ着手していない。

### 次の作業

1. 直線スライダー試験用の治具(定規+スライダー)を用意し、各輪独立で線形換算精度を確認する。
2. 回頭ピボット試験用の治具(固定ピボット+角度ゲージ)を用意し、トレッド幅校正誤差を確認する。
3. ジャイロ静止ドリフト試験を実施し、上記2試験の結果と合わせてセンサフュージョンの重みを導出する。

---

## 2026-07-26 (単一モジュール負荷ロバスト性評価計画の策定)

### やったこと

- ロボコンでの雑談を発端に、差動ステアユニット1基の単体テストの難しさ(steer/wheelが1モータの合成/差分で決まり、機構的に独立評価できない)を整理し、負荷試験の治具方針・評価項目・実施順序を確定した。
- 治具は「実機3モジュール同時稼働」「単輪+台車+重り」を不採用とし、**4隅従動輪+中央に評価対象モジュール1基**を採用した。荷重をシャーシ経由で接地点に伝えつつ、駆動は1モジュールのみで独立評価を維持する。5点接地の静定性は従動輪側のコンプライアンスで確保する方針。
- `docs/control/KINEMATICS_AND_RPM.md`の数値(モータ定格469rpm、DRIVE_RATIO=32/11、STEER_RATIO=8/11)から、wheel/steerが2モータの共有電流予算を通じて1枚の動作包絡線(菱形)を成すことを導出した: `|n_drive|/1364 + |n_steer|/341.1 ≤ 1`。マージン10%を適用した目標境界は`|n_drive|/1228 + |n_steer|/307.0 ≤ 1`で、目標wheel上限1228rpmは既存の2026-07-07実測1200rpm(p-p 3.5〜4rpm)とほぼ一致し、マージンの妥当性を裏付けた。steer軸は理論比で大幅余裕がある(現行ソフト上限40rpm=240°/sは理論比12%)ため、目標値は理論マージンでなく競技要求から決める方針とした。
- 制御ループ周期を確認し、`firmware/src/main.c`の`CONTROL_PERIOD_MS=1`で既に1kHz制御ループが実装済みであることを確定した。これはC620自体のCANプロトコルが1kHz固定であることに整合しており、デジタルループ側はほぼ天井に到達済みで、残る改善余地は機構帯域(バックラッシュ・摩擦)側にあると整理した。
- 計測方針として、wheel rpmはモータエンコーダ由来の計算値(`feedback.rpm/19×DRIVE_RATIO`)をまず信頼性確認する(steer固定・純駆動条件で無負荷/負荷双方を検証)ことを優先し、問題があれば`AMT102`(オドメトリ基板採用品と同型)を出力軸へ仮設する方針とした。オドメトリ基板は駆動輪と別の専用従動輪を使うため、今回の単体評価には流用できないと結論した。
- 負荷試験で追加すべき計測として`torque_current`(C620フィードバック、`c620.c`でデコード済みだが現状ログ未出力)と`temperature_c`を特定した。
- 実施順序を「0. wheel rpm信頼性確認 → 1. 独立軸試験(無負荷、大部分実施済み) → 2. 同時指令試験(無負荷、治具不要) → 3. 4隅従動輪治具の製作 → 4. 負荷試験本体」に確定した。2は差動の合成数式に起因する現象で負荷に依存しないため、治具製作を待たずに着手できる。
- 上記を`docs/testing/SINGLE_MODULE_LOAD_EVALUATION_PLAN.md`へ新規文書化し、`docs/PROJECT_DOCUMENT_INDEX.md`へ11.2として登録した。

### 現在の状態

- 評価計画・治具方針・動作包絡線の数値・実施順序は文書化済み。ファーム・治具の実装はまだ着手していない。
- 動作包絡線を可視化したチャート(Artifact)を作成済み。理論境界・目標境界(菱形)、実測点、現行steer上限帯を表示。

### 次の作業

1. steer固定・純駆動条件でのwheel rpm信頼性確認試験を無負荷/負荷双方で実施する。
2. `main.c`のテレメトリに`torque_current`のログ出力を追加する。
3. 同時指令試験(steer Δθ複数段 × wheel rpm複数点、無負荷)を既存NUCLEOベンチで実施し、クロスカップリングデータを取得する。
4. 4隅従動輪治具を製作する(従動輪側のコンプライアンス機構を含む)。
## 2026-07-26 (F405オドメトリ基板 DRC一次確認)

### やったこと

- `hardware/odometry-board/Oddom board/Oddom board.kicad_pcb`の保存済み状態へKiCad 10.0.4 CLI DRCを実行した。
- 現状はDRC違反152件、未接続13件。ゾーン再フィル後も未接続13件は変わらず、実配線の修正が必要と確認した。
- 自動配線案は密集部で他ネットとの交差・短絡を生じるため基板本体へ適用せず、ユーザーの既存PCB/プロジェクト変更を保持した。
- PCB Editorは同時書き込み防止のため正常終了した。未保存状態のSchematic Editorは閉じずに残した。
- ユーザーがGUI上で配線DRCを0件まで修正した。シルクを基板から削除せず、DRCの`silk_edge_clearance`、`silk_over_copper`、`silk_overlap`だけを`ignore`へ変更した。

### 現在の状態

- 基板本体へ今回の自動修正は入れていない。
- 重要項目は未接続13件、J2取付パッドの基板端クリアランス1件、重複GND via 1組、dangling 3.3V via 1件。
- 残りの大半はシルク重なり/銅箔上シルク、基板端シルク、ローカル変更済みFootprintとライブラリの差分警告。

### 次の作業

1. KiCadインタラクティブルータでDRCレポート記載の未接続13件を接続し、GNDは内層`GND Plane`へのvia追加を基本にする。
2. J2のMPと基板端、重複via、dangling viaを修正する。
3. シルク文字を移動/非表示化し、意図したローカルFootprint差分だけ個別除外してDRCを再実行する。
---

## 2026-07-26 (F405オドメトリ回路図 転記中の部品・接続確認)

### やったこと

- ユーザーがKiCad上でA3横1枚のオドメトリ回路図を転記する過程で、AMT102入力回路とF405最小回路の接続を再確認した。
- `ESDS452DBZR`はAMT102のA/B各信号をGNDへクランプする2ch双方向TVSであり、A-B間を短絡する部品ではないことを確認した。pin 1/2をA/B、pin 3をGNDとし、AMTコネクタ1個につき1個をコネクタ直近へ配置する。
- KiCad 10標準ライブラリには`ESDS452DBZR`の型番固有シンボルがないことを確認した。SOT-23フットプリントは標準にあるため、シンボルは双方向2ch・pin 1/2=IO・pin 3=GNDを満たすものを作成またはピン割当を検証して使用する。
- `SN74LVC2G17DBVR`はKiCad 10標準`74xGxx:74LVC2G17`を使用でき、DBVには`Package_TO_SOT_SMD:SOT-23-6`を割り当てることを確認した。3.3V給電、最大5.5V入力対応の非反転2ch Schmitt bufferとして、AMTの5V A/B信号を整形してF405へ3.3V出力する。
- `C511-C516`は`R511-R516`とRCローパスを構成する入力-GND間の調整用パッドで、初期実装はDNPと再確認した。`C501-C503`の100nFはSchmitt bufferの必須デカップリングであり、役割を区別した。
- STM32F405RGT6のpin 63はVSSであることをST資料とKiCad 10標準`STM32F405RGTx`で再確認した。KiCadシンボルではpin 18のVSSと同一座標に重ねた非表示pinのため、表示上はpin 18だけに見えるが、VSSをGNDへ接続すればpin 63も同一ネットになる。
- BOOT0は専用pin 60から10kΩでGNDへpull-downし、BOOT0テストポイントと隣接3V3テストポイントを設け、ROM bootloader使用時だけ短絡してリセットする接続と再確認した。

### 現在の状態

- 回路図の正本要件、簡易回路図、部品・Footprint・接続表は揃っており、ユーザーがKiCadへ手動転記中。
- 今回はKiCad回路図本体を変更していない。
- AMT入力は`connector -> ESDS452 -> 100Ω -> SN74LVC2G17 -> F405 timer input`、RCコンデンサは初期DNPで確定済み。

### 次の作業

1. `hardware/odometry-board/Oddom board/`の回路図転記を続け、F405電源、BOOT0、AMT102 x3、CAN、IMU、Debug/ID/LEDをA3横1枚へ配置・配線する。
2. `ESDS452DBZR`はpin 1/2=保護IO、pin 3=GNDとなる型番固有シンボルを用意するか、採用する代用シンボルのピン番号と双方向表現をTIデータシートに照合する。
3. 転記完了後、ERC、ネットリスト、PDFを出力し、特にVSS pin 18/63、VDD pin 19/32/48/64、VCAP_1/2、BOOT0 pin 60、AMT A/B全6chを接続表と照合する。

---

## 2026-07-25 (オドメトリ基板 簡易回路図＋BOM作成)

### やったこと

- unit board版`UNIT_BOARD_SCHEMATIC_WITH_BOM`と同じA3横レイアウトで、ブロック別の簡易回路図＋BOMを作成した。
- 6ページ構成: 5V/3.3V電源、F405最小回路、センサーCAN、AMT102 x3、ICM-42688-P、Debug/ID/LED。
- 各ページへRefDes、部品名/値、KiCad Footprint、接続先・注意事項を併記した。
- 電源はunit board共通図を流用し、F405固有回路とCAN/AMT102/IMU/Debug図はオドメトリ用信号名で新規作成した。
- PDF全6ページをレンダリングし、文字切れ・重なり・図欠落がないことを目視確認した。

### 現在の状態

- HTML: `docs/electrical/ODOMETRY_BOARD_SCHEMATIC_WITH_BOM.html`
- PDF: `docs/electrical/ODOMETRY_BOARD_SCHEMATIC_WITH_BOM.pdf`
- 配布用PDF: `output/pdf/odometry-board-schematic-with-bom.pdf`
- KiCad回路図本体は変更していない。

### 次の作業

1. 簡易回路図を見ながらKiCadのA3横1枚へ回路を転記する。
2. IMU現物到着後にJ601 Footprint、pin 1、pitch、外形、固定穴を追記する。
3. 転記後にERC/PDF出力し、簡易回路図の各ネットと1:1照合する。

---

## 2026-07-25 (オドメトリ回路図リファレンス HTML/PDF化)

### やったこと

- Markdown版の接続仕様を、図表・機能ゾーン・信号フロー付きのHTMLへ再構成した。
- ユーザー意図に合わせ、回路図そのものではなく「部品名・値・KiCad Footprint・接続先」を追える回路図転記表へ修正した。
- Chrome印刷用CSSでA4横7ページのPDFを生成した。
- PDF全7ページをPNGへレンダリングし、文字化け、表の切れ、重なりがないことを目視確認した。
- 一時的に作成したKiCad自動生成ドラフトは要求範囲外と判明したため、正規成果物から除外した。ユーザー編集中の`Oddom board.kicad_sch`は変更していない。

### 現在の状態

- HTML: `output/html/odometry_board_schematic_reference.html`
- PDF: `output/pdf/odometry_board_schematic_reference.pdf`
- 回路図本体はKiCad GUIでロック中のため未変更。

### 次の作業

1. HTML/PDFを横に表示しながら、KiCadのA3横1枚へ100番台順で部品を配置する。
2. 回路図保存・終了後、ERC/PDF出力と接続表の1:1照合を行う。

---

## 2026-07-25 (オドメトリ基板 フラット回路図方針確定)

### やったこと

- オドメトリ基板Rev.Aは階層シートを使わず、A3横1枚のフラット回路図へまとめる方針を確定した。
- 電源、F405、CAN、AMT102 x3、ICM-42688-P、Debug/ID/LEDのゾーン配置、100番台RefDes、ローカルネットラベル、接続表を`ODOMETRY_BOARD_SCHEMATIC_REFERENCE.md`へ整理した。
- AMT102入力は`ESDS452DBZR` x3を正式選定し、connector -> TVS -> 100Ω初期値の直列抵抗 -> Schmitt buffer -> MCUの順に確定した。RCはDNP footprintのみ用意する。
- `hardware/odometry-board/Oddom board/`にKiCad 10の新規プロジェクトが作成されていることを確認した。

### 現在の状態

- 新規回路図は空のA4シートで、KiCad GUIにより編集中ロックされている。
- 同時編集による破損を避けるため、今回はこちらから`.kicad_sch`本体を書き換えていない。
- 1枚へ転記する接続仕様とRefDesは準備完了。

### 次の作業

1. KiCad上で用紙をA3横へ変更し、リファレンス資料のゾーン順に部品を配置・配線する。
2. 保存・終了後、`tools/kicad/check.ps1`でERC/PDF出力を行い、接続表とネットリストを照合する。

---

## 2026-07-25 (ICM-42688-P IMUモジュール購入反映)

### やったこと

- ユーザー購入品を`ICM-42688-P`搭載ブレークアウトモジュールとして採用確定した。購入先はAliExpress item `1005012473450791`。
- TDK公式仕様で6軸、VDD/VDDIO=1.71～3.6V、I2C/I3C/SPI対応を確認し、オドメトリ基板では3.3V・4-wire SPIを使用する方針とした。
- F405側をSPI3 PC10=SCK、PC11=MISO、PC12=MOSI、PD2=`IMU_CS_N`、PC4=`IMU_INT1` Data Ready、PC5=`IMU_INT2`予約に確定した。
- キャリア側のIMU電源デカップリングはunit board採用品の100nF+2.2µFを流用する。
- 初回bring-upはSPI Mode 0・1MHz以下で`WHO_AM_I` register `0x75`から`0x47`を確認し、その後に周期取得と速度引上げを行う手順へ確定した。
- 購入モジュールが5V/3.3V給電、I2C/SPI両対応の8pin構成
  (`VCC/GND/AD0(MISO)/SDA(MOSI)/SCL(SCLK)/CS/INT1/INT2`)であることをユーザー情報から確認した。
  本基板ではVCC=3.3V固定、4-wire SPI、INT1/INT2両方を配線する。

### 現在の状態

- IC型式とMCU側信号割当は確定した。
- ヘッダ信号構成は確定。物理pin 1方向、pitch、外形、固定穴、オンボードLDO/レベル変換回路は未確認。

### 次の作業

1. 到着後にモジュールの表裏写真、pin 1方向、pitch、外形寸法、固定穴を確認する。
2. 3.3V/GNDとIC VDD/VDDIO、SPI/INT端子の導通を確認し、オンボード回路を確定する。
3. 確定した外形とpin順をF405オドメトリ回路図・PCB固定方法へ反映する。

---

## 2026-07-25 (F405オドメトリ資料レビュー・unit board部品流用確定)

### やったこと

- Claude作成のF405変更資料を、ST公式DS8626 Rev.12、AN4488、KiCad 10標準`STM32F405RGTx`シンボルと照合した。
- 初稿の「PD2はF405 LQFP64に存在しない」は誤りで、PD2はpin 54に存在することを確認した。SPI IMUのCSはG474案と同じPD2を維持し、PA15はハードウェアNSSが必要な場合だけの代替候補へ戻した。
- 初稿のLQFP64物理pin表にあった複数のずれを修正した。CAN1=PA11/PA12(pin 44/45)、SWD=PA13/PA14(pin 46/49)、VCAP_2=pin 47、SPI3=PC10/11/12(pin 51/52/53)を含む使用pinを確定した。
- F405の電源pinをVDD=19/32/48/64、VSS=18/63と確定し、VDD各100nF+全体4.7µF以上、VCAP_1/2各2.2µF・ESR<2Ωを要件化した。KiCadシンボルではなくSTデータシートを正本とする記述へ修正した。
- F405固有部を除き、unit board採用品を優先流用する方針を確定した。`LM66100DCKR`、`TLV1117LV33DCYR`、`TCAN1051VDRQ1`、8MHz HSE、VDD/VDDAコンデンサ、GHコネクタ、LED、SWD/UART回路を共通化し、VCAP 2.2µFにも在庫共通化できる`GCM21BR71E225KA73L`を割り当てた。
- `AGENTS.md`、`hardware/README.md`、G474最小回路資料、NUCLEOベンチ試験資料に残っていた「オドメトリ=G474」をF405へ更新した。既存`unit_controller`は差動ステア専用のため、オドメトリへそのまま流用しないことも明記した。

### 現在の状態

- F405採用判断は妥当。Classic CAN 1Mbps、TIM2/TIM3/TIM4 Encoder Mode、USART2、SPI3の機能割当競合はない。
- ドキュメント上のF405 pinoutと必須電源回路は確定し、KiCad回路図へ転記できる状態。
- `hardware/odometry-board/`はG474の旧階層シート断片だけで、F405スキーマへの置換は未着手。

### 次の作業

1. `hardware/odometry-board/`へルート回路図とF405最小回路シートを作り、unit boardの電源/CANブロックを流用して接続する。
2. VCAP用`GCM21BR71E225KA73L`のメーカー特性で実装条件におけるESR < 2Ωを確認する。
3. F405回路図完成後にERCを0件へ収束させ、電源pin、CAN TX/RX、3組のEncoder入力をネットリストで自動照合する。

---

## 2026-07-25 (LEDテープ制御を独立CANノード化)

### やったこと

- LEDテープを中央Teensyの直接DATA配線ではなく、独立したCANノード基板で制御する方針を確定した。
- CANではモード、色、明るさ、速度、状態などの高位コマンドだけを送り、全ピクセルRGBの連続転送は行わず、アニメーションをLEDノード側で生成する要件を追加した。
- LED電力は中央PCBを経由させず、24V分電点から専用ヒューズ経由でLED制御基板へ供給する方針を維持した。

### 現在の状態

- 中央基板にはLED専用DATA線を設けず、LEDノードは拡張CANへ接続する。
- LEDテープは12V WS2815系または24Vアドレサブル系を候補とし、2m・高密度を想定している。電圧、密度、最大電力は製品選定後に確定する。
- LEDノードへの`STM32G474RET6`採用はオーバースペックとして不採用。第一候補は64MHz Cortex-M0+、FDCAN x2、128KB Flash、32pin QFNの`STM32G0B1KBU6N`。2026-07-25確認時点でDigiKey在庫2,768個、少量単価US$4.24。手実装・修理性を優先する場合は同系列LQFP32品を在庫と価格から再確認する。
- DC-DC、枝数、ヒューズ定格、電流監視回路は未選定。

### 次の作業

1. 12V個別アドレス品と24Vセグメントアドレス品からテープを正式選定する。
2. `STM32G0B1KBU6N`の電源、FDCAN、SWD、LED出力、ADCピンを割り当て、QFN32実装性を確認して正式採用する。
3. CANメッセージIDとLED高位コマンドを`docs/communication/COMMUNICATION_NAMING_AND_IDS.md`へ割り当てる。
4. テープ実電力からDC-DC、ヒューズ、AWG20電源線、XT30、基板配線幅を確定する。

## 2026-07-25 (オドメトリ基板 MCUをSTM32F405RGT6へ変更)

### やったこと

- 部室在庫から発掘した`STM32F405RGT6`(LQFP64)をオドメトリ基板のMCUとして採用することを確定した。
  オドメトリ基板はセンサーCAN1系統のみ必要で、ユニット基板がG474を選んだ決め手だった
  「FDCANが2系統必要」という制約が掛からないため成立する。センサーCANはClassic CAN 1Mbps固定
  (CAN FD未使用)なので、F405の`bxCAN`(Classic CAN専用)で要件を満たす。
- データシート(`STM32F405xx/STM32F407xx` Doc ID 022152)のピン定義表を確認し、AMT102用TIM2/TIM3/TIM4
  (PA0/PA1、PA6/PA7、PB6/PB7)、CAN1(PA11/PA12)、SWD(PA13/PA14)、LED(PA5/PB10/PB11)、
  ID DIP(PC6/PC7/PC8)、SPI IMU候補(PC10/PC11/PC12)がG474版と同じGPIO名で使えることを確認した。
- F405固有で新規に必要な回路差分を洗い出した: VCAP_1/VCAP_2用2.2µF×2(必須、省略不可)、
  HSEがPF0/PF1→PH0/PH1へ移動、デバッグUARTがLPUART1(無し)→USART2へ変更、BOOT0がG474の
  GPIO共用(PB8)から専用ピンへ変更、VREF+専用ピンが無く内部でVDDAに直結することを確認した。
  SPI IMU CSのPD2に関する初回確認は誤りだったため、直上のレビュー記録で訂正済み。
- ドキュメントを更新: `docs/electrical/ODOMETRY_BOARD_REQUIREMENTS.md`(MCU記載とF405固有要件の節を追加)、
  新規`docs/electrical/STM32F405_ODOMETRY_PIN_ASSIGNMENT.md`(旧`STM32G474_ODOMETRY_PIN_ASSIGNMENT.md`は
  廃止注記を付けて履歴として保持)、`docs/ARCHITECTURE_DECISIONS.md`(オドメトリ関連行とMCU調達数の更新、
  新規決定行を追加)、`docs/PROJECT_DOCUMENT_INDEX.md`の該当説明文。
- KiCadスキーマ(`hardware/odometry-board/*.kicad_sch`)は未着手。MCUシンボルの差し替えはKiCad GUIで
  公式`STM32F405RGTx`シンボルへ置き換える方針とし、本セッションではドキュメントのみ更新した
  (物理ピン番号はデータシートTable 5のテキスト抽出では折り返しの影響で一部確定できず、
  GPIO名を正本として記載し、物理番号はシンボル配置時に照合する方針とした)。

### 現在の状態

- オドメトリ基板は依然スキーマブロックのみの段階(`.kicad_pro`/`.kicad_pcb`未作成)。MCU変更はドキュメント上で完了、
  KiCad上の反映はこれから。
- ファームウェアのオドメトリ実装はまだ存在しない(`firmware/src`はユニット基板用のSTM32G4専用実装のみ)。
  F405用のクロック・GPIO・USART・bxCANドライバは新規実装が必要になる。
- ユニット基板の調達計画(2026-07-25付BOM等)は旧来の「オドメトリ含め必要4個」を前提に計算済みのままなので、
  次回G474調達を見直す際は「ユニットx3のみで必要3個」に更新すること。

### 次の作業

1. `hardware/odometry-board/STM32G474 Minimum System.kicad_sch`をKiCad GUIで開き、公式`STM32F405RGTx`
   シンボルに差し替えて`STM32F405_ODOMETRY_PIN_ASSIGNMENT.md`の割当で再配線する。VCAP_1/VCAP_2の追加、
   HSE/BOOT0/UARTの回路変更を反映する。
2. 確定済み物理pin番号を回路図へ転記し、STデータシートとネットリストで再照合する。
3. F405向けファーム platform層(クロック初期化、GPIO、USART、bxCAN)を新規実装する。

---

## 2026-07-25 (中央基板 `ESTOP_CTRL`ポート要件追加)

### やったこと

- 中央基板へ24V制御系を収容する方針に合わせ、2個のE-stop操作パネルを1本のハーネスで接続する専用`ESTOP_CTRL`ポートを追加した。
- 暫定6pinを、ハード直列NCループ往復、独立保護した24V LED電源/GND、E-stop 1/2補助接点リターンへ割り当てた。
- コネクタ抜去・断線時にNCループが開いてコンタクタが解放されるfail-safe要件と、LED系短絡が安全ループへ波及しない別保護要件を明記した。

### 現在の状態

- `docs/ARCHITECTURE_DECISIONS.md`と`docs/electrical/CENTRAL_BOARD_REQUIREMENTS.md`へ確定事項として反映済み。
- コネクタはキー付き・ロック付き・60V以上を条件とし、正式型番と電流定格はメインコンタクタの24Vコイル電流確定後に選定する。

### 次の作業

1. メインコンタクタの正式型番とコイル電流を確定する。
2. `ESTOP_LOOP_RETURN`と補助接点入力の絶縁・保護回路を選定する。
3. 中央基板回路図へ`ESTOP_CTRL` 6pin、分離保護、コンタクタドライバを実装する。

## 2026-07-25 (ユニット基板 最新シルク反映・製造ZIP再生成)

### やったこと

- ユーザー更新後の`unit-board.kicad_pcb`を再検証し、追加ロゴ、QR、裏面説明シルクを含む最新版を製造出力へ反映した。
- QRフットプリント名に入っていたSSH URLがKiCadからライブラリIDとして誤解釈される問題を修正した。QR図形・格納内容は変更していない。
- 裏面説明文へミラー指定を追加し、基板外へ伸びていた文字揃えを修正した。既知の基板内シルク差異に対する`lib_footprint_mismatch`通知除外も復元した。
- ロゴフットプリントをB.Cu側へ正しく反転し、完成基板の裏面から正向きに読めることを3Dレンダーで確認した。
- KiCad 10.0.4でERC 0件、DRC 0件、未接続0件を確認した。
- 旧`output/fabrication/unit-board-revA`とZIPを削除し、表面ステンシル用`F.Paste`を含むGerber 10層、PTH/NPTHドリル、IPC-D-356、位置CSV、統計、STEPからなる21ファイルの製造ZIPを再生成した。裏面実装パッドは0個のため空の`B.Paste`は含めていない。
- `tools/kicad/fabricate.ps1`へJLCPCB列名のBOM自動出力を追加した。`unit-board-jlcpcb-bom.csv`は32品目・実装対象60個・Designator重複0。LCSC部品番号は回路図に未登録のため全行空欄で、登録済みメーカー型番は4品目に保持した。BOM追加後の製造ZIPは22ファイル。
- 追加製作4枚を基準に、全60リファレンスを31調達品へ割り当てた`tools/kicad/digikey-bom.ps1`を追加した。汎用値の抵抗・コンデンサにもメーカー型番とDigiKey品番を設定し、漏れ・重複・空品番0を自動検査する。
- 4枚の実装必要数240点に対して、受動部品は20%以上かつ2個以上、その他は1個の予備を加え、注文数334点とした。購入済み`STM32G474RET6`は手持ち10個を計上し、必要4個・追加注文0個とした。
- DigiKey投入用30行の`unit-board-digikey-bom-4boards.csv`と、手持ち・必要数・予備を含む31行の`unit-board-procurement-plan-4boards.csv`を製造スクリプトから自動生成し、製造ZIPへ同梱した。
- 今後のG474/CAN系基板でも流用できる`LabStock`調達プロファイルを追加した。4枚の必要数240点は維持しつつ、100nF・0Ω・1kΩは各100個、10k/22k/33kは各50個、その他の受動部品は20～25個、コネクタ・IC・保護部品は用途に応じ10～30個を在庫目標とし、注文合計887点とした。
- 最低限版334点に加えて、在庫込みの`unit-board-digikey-bom-4boards-plus-stock.csv`と数量根拠を含む`unit-board-procurement-plan-4boards-plus-stock.csv`を自動生成する。高価な`STM32G474RET6`は手持ち10個で在庫目標を満たすため、どちらの購入CSVでも追加0個。
- DigiKey調達で使用するコンデンサAVLとLM66100/TLV1117LV周辺の正式型番を、正本の部品選定資料へ2026-07-25付で追記した。HSE/VREF+はC0G、ADCフィルタはX7Rという回路要件を維持している。

### 現在の状態

- 最新製造ZIPは`output/fabrication/unit-board-revA.zip`。
- 最新ZIPは最低限版と共通在庫版のDigiKey BOM計4ファイルを含む26ファイルで、DRC 0件・未接続0件を再確認済み。
- ZIPのSHA-256は`eb22ae9fc2c7c63369b402a837e13c7f1a63ab9febd1684b24c7d99eb1dbc7b0`。

### 次の作業

1. 発注先オンラインビューアへZIPを投入し、表裏シルク、QR、内層、PTH/NPTH、外形の向きを最終目視確認する。
2. 発注先の4層標準stackupと現行1.6mm設定を照合する。
3. 通常はDigiKeyへ`unit-board-digikey-bom-4boards-plus-stock.csv`を投入する。予算を抑える場合だけ最低限版`unit-board-digikey-bom-4boards.csv`を使い、注文時点の在庫、価格、梱包単位、特にJST GH 3極/6極を再確認する。

## 2026-07-24 (ユニット基板 DRC/ERC 0件・配線収束)

### やったこと

- 前セッションの配置・配線済み`unit-board.kicad_pcb`を保持したまま、消失していた`ADC_ANALOG`、`CAN`、`HSE`、`POWER_3V3`、`POWER_5V`、`SPI`ネットクラス、現行階層ネットへの割当、配線幅・ビアプリセット、製造最小制約を`unit-board.kicad_pro`へ復元した。
- 全ネットクラスの最小離隔を製造最小0.20mmへ統一した。5V/3.3Vの既定線幅0.75/0.40mmは維持し、狭ピッチパッド直近だけ0.20mmへネックダウンした。
- `unit-board.kicad_dru`はネットクラスと重複していた片側評価のgeometryルールを削除し、HSEのF.Cu限定・ビア禁止だけを残した。
- HSE直下のIn1.Cu keepoutから`copperpour not_allowed`だけを外し、信号配線・ビア禁止を維持したままGND planeを再注入した。
- NRSTのデバッグコネクタ側とMCU側をIn2.Cuで接続し、TLV1117のpin 2と放熱タブを接続した。電源幹線、3.3V幹線、LED_COMM、U3/D6周辺などを再配線して、未接続、dangling via、短絡、交差、クリアランス違反を0件へ収束させた。
- 密集して読めなかった64個のReferenceシルクを非表示にし、部品番号はF.Fab・回路図・BOMへ残した。SW1と重複していた小型部品4個の外形シルクをF.Fabへ移し、シルク重複・銅箔重なり・基板端警告を0件へ収束させた。
- 意図的にライブラリ原本とシルクだけ異なるため、`lib_footprint_mismatch`は通知対象外とした。その他のパッド、courtyard、銅箔、接続検査は有効のまま。
- SW1の壊れた裸ファイル名モデル参照とPC固有の絶対パス参照を整理し、表示できていたモデルの姿勢（Y=0、Z=0.25mm、X=-90°）を保持した単一の`${KIPRJMOD}/../lib/DifferentialSwerve.3dshapes/JS102011SAQN.stp`参照へ統一した。プロジェクト内フットプリント原本にも同じ3D定義とF.Fab外形を反映し、SW1のライブラリ差異を解消した。
- 消失していた追加6ネットクラスと現行階層ネット16件への割当を再復元した。全クラスclearance 0.20mm、製造最小via 0.60/0.30mm、annular ring 0.15mmを適用し、電源既定幅は3.3V=0.40mm、5V=0.75mmを維持した。
- ECS公式ECX-33Q、Littelfuse/C&K公式JS、JST公式GH図面と照合し、Y1はpad 1/3=信号・2/4=GND、SW1は端子2.5mm pitch・1.2x2.5mm land・φ0.9mm NPTH中心間6.8mm、J7/GH3はpad寸法・pin 1方向が基板と一致することを確認した。
- `tools/kicad/fabricate.ps1`を追加し、Gerber 9ファイル、PTH/NPTH Excellon、ドリルマップ/集計、IPC-D-356、位置CSV、統計、実装済みSTEP、製造ZIPを`output/fabrication/unit-board-revA`へ生成した。gbrjob参照欠落0、Gerber/Excellon終端異常0、STEP内SW1モデル有りを確認した。
- 操作・デバッグ用シルクを追加した。表面はLED `PWR/RUN/COM/ERR`、MCU pin 1、`TERM`、UNIT IDの`1/2/4`を部品近傍へ表示し、裏面は基板名、LED凡例、J1〜J7・SW1・SW3用途一覧を表示した。
- 裏面に`https://github.com/Posaka-Y/Differential-Swerve-Drive`を示す約12.25mm角のQRコード（誤り訂正H）をB.SilkSの矩形として追加した。SW1位置決め穴とのシルク干渉を避け、3Dレンダーで外観を確認した。リンク先は現在privateのため、一般利用前にGitHub側をpublicへ変更する。
- KiCad 10.0.4で`tools/kicad/check.ps1 -FailOnViolations -OutputDirectory output/kicad`を実行し、ERC 0件、DRC 0件、未接続0件を確認した。最終3Dレンダーも目視し、部品Referenceの重なりが解消したことを確認した。

### 現在の状態

- `output/kicad/unit-board-erc.rpt`と`output/kicad/unit-board-drc.rpt`は0 violation。
- HSEはF.Cu・ビアなしを維持し、直下のIn1.CuはGND plane、他信号のtrack/via/pad/footprintは禁止。
- 電気系・シルク系ともKiCad DRCは0件。部品位置、基板外形、銅箔形状は3Dレンダーで読込み可能。
- SW1の3Dモデルはプロジェクト相対パスから1個だけ読み込まれ、別PCへ移しても同じ構成で解決できる。
- 裏面QRコードはGitHubリポジトリのHTTPS URLを直接保持し、Gerberへ画像依存なしで出力される。
- 製造データ一式と機体CAD照合用`unit-board.step`は生成済み。ただしPCBのphysical stackupは1.6mm・4層・各銅35µmの仮設定で、発注先標準stackupとの照合は未完了。
- ReferenceはF.SilkSへ出さない方針のため、実装時はF.Fabプロット、回路図、BOMを併用する。

### 次の作業

1. `output/fabrication/unit-board-revA/unit-board.step`を機体CADへ挿入し、45x45mm外形、39x39mm取付穴、SW1張出し、GH挿抜/曲げ空間、最大高さを承認する。
2. 発注先の4層標準stackupへ合わせて層厚・銅厚・表面処理・最小穴径を確定し、必要ならCAN配線条件を再確認して製造ZIPを再生成する。
3. KiCad Gerber Viewerまたは発注先オンラインビューアで、全9 GerberとPTH/NPTHの層対応・向き・外形を目視確認する。
4. 組立図ではF.FabのReferenceを出力し、初号機の電源投入前に5V/3.3V/GND短絡、NRST、HSE、両CAN終端を確認する。

## 2026-07-23 (ユニット基板 4層・配線ルール初期設定)

### やったこと

- `unit-board.kicad_pcb`を4層構成として整理し、`In1.Cu`をGND plane、`In2.Cu`をPower / Signal層として命名した。板厚は既定の1.6mmを維持した。
- PCBの製造最小制約を試作しやすい値へ設定した: clearance 0.20mm、silk clearance 0.15mm、silk文字線幅0.12mm、via最小径0.60mm、annular ring最小0.15mm。外形銅箔離隔0.50mmは維持した。
- 配線幅プリセット0.20/0.25/0.40/0.50/0.75/1.00mm、ビアプリセット0.60/0.30、0.70/0.35、0.80/0.40mmを追加した。
- `CAN`、`POWER_5V`、`POWER_3V3`、`HSE`、`SPI`、`ADC_ANALOG`ネットクラスを追加し、現行ネット名へ割り当てた。
- `unit-board.kicad_dru`を追加し、CAN、5V、3.3V、HSE、アナログの最小線幅・離隔とHSEのF.Cu限定・ビア禁止ルールを定義した。KiCad 10で非対応の`constraint layer`を使わず、条件式+`disallow track/via`で記述した。
- `JS102011SAQN.stp`を`hardware/lib/DifferentialSwerve.3dshapes/`へ追加し、専用footprintと基板内footprintの3Dモデル参照を`${KIPRJMOD}`基準の相対パスへ修正した。

### 現在の状態

- `.kicad_pro`はNode.jsのJSONパーサで構文正常を確認済み。
- 製造会社固有の4層stackup、CAN差動インピーダンス、基板外形、取付穴、ゾーン形状は未確定のため設定していない。
- Windows版KiCad CLIによる読込み/DRCは、WSL interopの`UtilBindVsockAnyPort`エラーで起動できず未確認。基板にはまだ外形・配線・ゾーンがない。

### 次の作業

1. KiCad GUIで基板を開き、Board SetupのPhysical Stackup、Constraints、Net Classes、Custom Rulesが読み込まれることを確認する。
2. 機体CADから基板外形、取付穴、コネクタ差込方向、高さ制限を確定する。
3. 外形確定後に配置し、`In1.Cu`全面GND、`In2.Cu`の5V/3.3Vゾーン、表裏GNDゾーンとスティッチングビアを作成する。
4. 発注先決定後、その標準4層stackupを入力し、必要ならCAN配線幅/間隔を再計算する。

## 2026-07-23 (ユニット基板 ERC 0件・ネットリスト整合修正)

### やったこと

- KiCad 10.0.4で現行ユニット基板を再解析し、開始時のERC 52エラー/19警告を0エラー/0警告まで収束させた。
- 親子階層名と方向を修正した: `PWR_5V`、`CAN_TX/RX`、`SPI3_MOSI/MISO`、`LED_RUN/COMM/ERR`、`DBG_TX/RX`。誤記`5.5V`、`CANFD]_TX`も除去した。
- MCUのRev.A未使用GPIO 26本へNo Connectを設定し、LM66100のSTにも意図的NCを設定した。入力5V/GNDとVDDAへ`PWR_FLAG`を追加した。
- ERCでは検出できなかったCAN論理方向の逆接続をネットリストで発見し、両バスとも`MCU TX -> TCAN TXD(pin 1)`、`TCAN RXD(pin 4) -> MCU RX`へ修正した。
- GH2電源入力のピン極性を`J1-1=PWR_5V_IN`、`J1-2=GND`へ修正した。
- 中央CANへ2個目のGH3(J3)を追加し、J2/J3を`COMM_A/COMM_B/GND`の並列パススルーにした。C620側J4/J5は`C620_CAN_H/L/GND`で維持した。
- 主要ローカルネットを`PWR_5V_IN`、`COMM_A/B`、`C620_CAN_H/L`、`HSE_IN/OUT`、`VDDA_A`、`VREF_PLUS`へ正規化した。
- デバッグGH6を確定部品`BM06B-GHS-TBT`と垂直footprintへ修正し、COMM/ERR LEDを黄`LTST-C190KSKT`/赤`LTST-C190KRKT`、ADCクランプを`BAT54SLT1G`、22kΩを`RC0603FR-0722KL`表記へ揃えた。
- 45箇所の主要ピン接続、MCU NC 26本、BOM 62部品のValue/Footprint有無、Ref重複なしをネットリストで自動確認した。
- `tools/kicad/check.ps1`へ`-SkipDrc`を追加し、PCB未着手でも`-FailOnViolations -SkipDrc`で回路図だけを厳格確認できるようにした。使用例を`hardware/README.md`へ追記した。
- 最終ERCレポート、ネットリスト、回路図PDFを`output/kicad/`へ、回路図PDFを`output/pdf/unit-board-schematic.pdf`へ出力した。

### 現在の状態

- `tools/kicad/check.ps1 -FailOnViolations -SkipDrc -OutputDirectory output/kicad`は成功し、ERCは0エラー/0警告。
- 電源、中央CAN、C620 CAN、AMT22、SWD/UART、UNIT_ID、LED、5V監視の主要ピン番号はネットリスト上で正本と一致している。
- PDF/SVG書き出しは成功したが、この実行環境にPoppler/Python画像レンダラと利用可能なアプリ内ブラウザがなかったため、ページ画像による目視レビューは未完了。
- PCBは空のままで、DRC/部品配置/配線は未着手。`untitled.kicad_sch`の要否も未確定のため削除していない。

### 次の作業

1. KiCad GUIまたはPDFレンダラのある環境で全6ページを目視し、ラベル重なり、線の交差、可読性を確認する。
2. 正本で要求する主要テストポイント(`PWR_5V_IN`、`PWR_5V`、3.3V、`VDDA_A`、GND、NRST、BOOT0、SWO、両CAN線)を回路図へ追加する。
3. CAN終端抵抗、LED抵抗、残りの受動部品Valueを正式型番表記へ揃え、JS102011SAQN footprintのメーカー推奨ランド照合を完了する。
4. `untitled.kicad_sch`をGUIで確認し、不要な複製なら削除する。
5. 回路図目視レビュー後、PCB外形・配置・配線へ進み、DRCを収束させる。

## 2026-07-22 (ユニット基板 全ブロック回路図入力完了)

### やったこと

- KiCad GUIでユニット基板の全機能ブロックを入力した: 5V入力・逆接保護・3.3V LDO、CAN、STM32G474最小構成、HSE/NRST/BOOT0、AMT22 SPI、デバッグGH6、UNIT_ID 3bit DIP、状態LED、5V監視ADC。
- UNIT_ID DIPをOmron `A6S-3104-H`、KiCad標準footprint `Button_Switch_SMD:SW_DIP_SPSTx03_Slide_Omron_A6S-310x_W8.9mm_P2.54mm`で配置した。
- 5V監視をLM66100後段の`PWR_5V`から33kΩ/22kΩで分圧し、10nFとBAT54Sクランプを介してPA0へ入れるブロックとして入力した。
- KiCad CLIで全階層BOMとERCを試行し、階層ラベル未設定を主因としてエラー57件・警告24件であることを確認した。

### 現在の状態

- 全ブロックの部品配置とブロック内回路入力は完了したが、親子間の階層ピン/階層ラベル設定とルートシート配線は未完了。このため現時点のERC違反は完成判定に使用しない。
- 次回照合事項: 2系統CANのインスタンス/信号名、未使用MCUピンのNo Connect、電源のPWR_FLAG、意図的NC、デバッグGH6の型番・向き、COMM/ERR LEDのValue、R14の正式型番表記、BAT54SLT1GのValue。
- `hardware/unit-board/untitled.kicad_sch`は複製候補のため、確認できるまで未追跡のまま残している。

### 次の作業

1. 各子シートへ階層ラベルを設定し、親シートの階層ピンと1:1で接続する。
2. 中央CAN/C620 CANの2インスタンス化とネット名を正本に合わせる。
3. 未使用ピン、PWR_FLAG、意図的NCを整理し、Value/Footprintを最終照合する。
4. `tools/kicad/check.ps1 -FailOnViolations`でERCを0件まで収束させ、PDF回路図をレビューする。
5. 階層化した全回路図の接続・ERC・PDFレビュー完了後、ユニット（差動ステアモジュール）基板のPCB作成へ移行する（基板外形、部品配置、配線、DRC、製造出力の順）。

## 2026-07-22 (ユニット基板 Block 1・2 回路図入力)

### やったこと

- KiCad GUIでBlock 1「Power Input 3.3V」を`hardware/unit-board/power_3v3.kicad_sch`へ入力し、親`unit-board.kicad_sch`から階層シートとして参照した。
- Block 1へJST GH 2pin入力、`LM66100DCKR`逆接・逆流保護、`TLV1117LV33DCYR` 3.3V LDO、入力/出力コンデンサを配置した。LM66100の`CE_N=VOUT`、TLV1117のtab=VOUT、2.2uF/10uFは0805、100nFは0603の方針で入力した。
- KiCad GUIでBlock 2「CAN Interface」を`hardware/unit-board/can_interface.kicad_sch`へ入力し、親回路図から階層シートとして参照した。
- Block 2へ`TCAN1051VDRQ1`、`ESD2CAN24DBZRQ1`、100nF x2、120Ω終端、`JS102011SAQN`終端スイッチ、JST GH 3pin x2を配置した。TCANのVCC=5V/VIO=3.3V/S=GND、スイッチpin 1=NC/pin 2=COM/pin 3=NOを確認した。

### 現在の状態

- Block 1・2の回路図ファイルは保存済みだが、AIによるS式接続照合とERCは未実施。親子間は階層ラベル/階層ピンで明示接続する必要がある。
- `hardware/unit-board/untitled.kicad_sch`が`power_3v3.kicad_sch`と同じサイズで未追跡のまま残っている。不要ファイルか確認するまで削除しない。
- `JS102011SAQN`専用footprintはメーカー推奨ランドとの最終照合が未完了。C620側コネクタの型番・個数・ピン順も未確定。

### 次の作業

1. Block 1・2のValue、Footprint、ピン接続、階層ラベル方向を正本と1:1照合する。
2. `untitled.kicad_sch`が不要な複製かKiCad GUIで確認し、必要なら正式名へ変更、不要なら削除する。
3. Block 3以降の回路図入力を進め、区切りごとにERCを実行する。

## 2026-07-20 (回路図分業方針の確認・AMT22コネクタGH化・旧XH/4線記述の掃除)

### やったこと

- KiCad作業の分業を再確認: AIは描かず「前(資料・ライブラリ・制約表)と後(S式照合・ERC/DRC・BOM)」、回路図手描き・配置・配線は人がGUIで行う。ピン割当の根拠(ST公式open_pin_data照合+NUCLEO実機動作実績)と、CAN/電源/MCU最小構成の部品選定書が揃っていることを確認。
- AMT22中継コネクタを旧`JST XH 6pin`から横挿しGH 6pin `SM06B-GHS-TB`+`GHR-06V-S`+`SSHL-002T-P0.2`へ確定・修正(`CARRIER_BOARD_REQUIREMENTS.md`)。AMT22と同ピン順でストレート結線、Pico-Lock⇔GH変換ハーネス自作。AMT22はVIH 2.0V/出力High 3.3Vのため全信号直結・レベルシフタ不要(2026-07-02確認済み)。
- DOC-01/DOC-03の旧記述を掃除して解消済みへ: `CARRIER_BOARD_BUILD_PLAN.md`の旧4線一体コネクタ→GH2電源+GH3 CAN x2、`CARRIER_BOARD_REQUIREMENTS.md`の「制御4線」表現を現行ハーネス構成へ、`hardware/README.md`の旧TCAN332記述→`TCAN1051VDRQ1`。
- ユニットID設定を**3bit DIPスイッチに確定**(UNIT-03/ODOM-06解消): PC6-8、内部プルアップ、ON=GND(読み値反転)、起動時に1回読取りRUN LEDをID回数点滅、全OFF(ID=0)は未設定エラー扱い。オドメトリ基板も同一ブロックでunitId=4(0b100)を設定。Flash保存一本化案は不採用。ARCHITECTURE_DECISIONSへ追記済み。DIP型番は部品選定で確定する。
- 回路図の下敷きはNUCLEO回路図ではなく自前の部品選定書3本+candleLightFD/ARK CANnode参考回路とする整理を確認(NUCLEOはST-LINK給電・HSE未実装で回路前提が異なる。実証済みなのはピン割当とファーム)。

- ユニット基板の回路図転記用リファレンス`docs/electrical/UNIT_BOARD_SCHEMATIC_REFERENCE.md`を新規作成: 階層シート6分割案、シート内配置とネットラベル方針、RefDes番号帯割当(シート別100番台)、全接続表(Net/部品/ピン名/ピン番号/電圧)、ブロック別部品一覧、ERCで検出できない誤り8項目(TLV1117タブ=VOUT、LM66100 CE_N=VOUT意図的、BAT54S向き、TCAN Sピン等)、未確定事項12件(C620 CANコネクタ型番が部品リスト未記載と判明、等)。索引9.97へ登録。

### 現在の状態

- docs/electricalの文書間不整合はDOC-01〜04すべて解消。ユニット基板の回路図は「転記リファレンス+ピン表+部品選定書3本」を開けば描ける状態。
- `SM06B-GHS-TB`は既採用のGHシリーズ(SM02B/SM03B)と同系列の6pin横挿し品。発注時に他コネクタと同様の現物確認を行うこと。

### 次の作業

1. KiCad 10 GUIでライブラリロード確認(前回持ち越し)→ G474共通ブロックから回路図手描き開始。
2. 描き終わった回路図をAIがS式でピン表・要件書と突き合わせ、ERC実行。

## 2026-07-20 (KiCad CLI検証環境)

### やったこと

- Windows版KiCad 10.0.4の`kicad-cli`で、`unit-board`のERC、回路図PDF出力、DRCが実行できることを確認。
- `tools/kicad/check.ps1`を追加。既定でユニット基板を検証し、対象プロジェクトと出力先を引数で変更可能にした。
- 厳格確認用に`-FailOnViolations`を用意し、ERC/DRC違反を終了コードへ反映できるようにした。
- `hardware/README.md`へ実行方法を追記した。
- `hardware/blocks/g474_minimum.kicad_sch`を作成し、KiCad 10標準`STM32G474RETx`シンボルへ正式Value `STM32G474RET6`とLQFP64 footprintを設定した。
- ユニット基板ルートへ`G474 Minimum`階層シートを組み込み、確定ピン割当に沿ったCAN、AMT22、SWD/UART、UNIT_ID、LED、予約I2C/SWOの階層I/Oを追加した。
- Rev.Aで使わない26本のGPIOにNo Connectを明示した。I/O名と親子階層ピンはKiCad CLIで解析・PDF出力できることを確認した。
- VDD x4とVBATを`PWR_3V3`へまとめ、VSS x4とVSSAを`GND`へ接続した。中間VDD枝のT字交点には明示ジャンクションを置き、未接続ワイヤ警告0件を確認した。
- `VDDA_A`、`VREF_PLUS`、`HSE_IN`、`HSE_OUT`、`BOOT0`をローカルネットとして分離した。親シートには`PWR_3V3`と`GND`階層ピンを追加した。
- HSE回路を追加: `ECS-80-8-33Q-JES-TR`、10pF x2、OSC_OUT側0Ω調整抵抗を`HSE_IN/HSE_XO/HSE_OUT`へ接続し、水晶ケースGND pin 2/4も接続。HSE部品単体のERC違反0件を確認した。
- VDD/VBAT/VDDA/VREF+用にFB1、R2、C3～C12を配置し、電源ネットへ接続した。FB1は`PWR_3V3`→`VDDA_A`、R2は`VDDA_A`→`VREF_PLUS`。
- NRST用C13、BOOT0用R3、デバッグGH6用J1を配置した（値・footprint・配線は未設定）。

### 現在の状態

- 保存済み`unit-board.kicad_sch`はG474共通階層シートを含み、HSE回路は接続済み。電源デカップリングとReset/BOOT/debugは作成途中。
- 終了時ERCはエラー38件・警告30件。未配線部品を含む作成途中の値で、完成判定ではない。
- C5がオフグリッド。C6～C8はグリッドへ移動済みだが、旧ラベル位置までのワイヤ端が残り、off-grid警告は計6件。KiCadロックファイルなし。
- `unit-board.kicad_pcb`も空のため、DRCはEdge.Cutsなしを1件報告する。
- KiCad GUIで`unit-board`が開かれており、`unit-board.kicad_pro`にはユーザー作業由来の未コミット変更があるため、本セッションでは上書きしていない。

### 次の作業

1. C5をグリッドへ移動し、C6～C8移動前位置へ残ったワイヤ/ラベルを整理する。
2. C3～C12、FB1、R2の未設定Value/footprintを正式型番へ揃える。
3. NRST 100nF、BOOT0 10kΩ pull-down、GH6デバッグ配線を完成させる。
4. 回路完成後に未使用ピンと階層I/Oを再確認し、`check.ps1 -FailOnViolations`でERCを0件にする。

## 2026-07-19 (SamacSysライブラリ取り込みへ方針変更)

### やったこと

- ユーザー要望により、標準ライブラリ流用(前エントリ)からSamacSysダウンロード品の取り込みへ変更。
- Library Loader v2.50が導入済み・アカウント設定済み(ECAD=KiCad、監視=Downloads、自動起動OFF)であることを確認。Chrome自動操作ではCSEのダウンロードがトラッキングリダイレクトで失敗し、ユーザーが別ブラウザで`LIB_TCAN1051VDRQ1/ESD2CAN24DBZRQ1/LM66100DCKR/JS102011SAQN.zip`を手動取得。
- 4部品の`KiCad/*.kicad_sym`を`hardware/lib/DifferentialSwerve.kicad_sym`へ統合。SamacSys原品の誤りを修正:
  - TCAN1051VDRQ1のpin 5が`NC`になっていた(V系列はVIO)→ `VIO`/power_inへ修正
  - 全pinが`passive`だった → データシート通りのelectrical typeへ設定
  - JS102011SAQNのpin 1(切替接点)が`no_connect`型だった → passiveへ修正
  - Footprint欄が裸のIPC名で解決不能 → 照合済みKiCad標準footprintへ変更
- JS102011SAQNのfootprint(SamacSys、2.5mmピッチ3pad+NPTH x2)を`DifferentialSwerve.pretty`へ取り込み(メーカー図面照合は未実施)。
- `LIBRARY_MANIFEST.md`を全面更新(取り込み記録・修正内容・未照合事項)。S式バランス検証済み。

### 現在の状態

- 専用ライブラリはシンボル4個(SamacSys由来+修正)、footprint 2個(Harwin照合済み、JS102011未照合)。
- pin番号・名称はデータシート照合済みの内容と一致。KiCad 10 GUIでのロード確認は未実施。
- 余談: Library Loaderの設定XML(`%APPDATA%\SamacSys\Library Loader\LibraryLoader.xml`)にCSEパスワードが平文保存されている。使い回しなら変更推奨。

### 次の作業

1. KiCad 10 GUIでライブラリをロードし、4シンボル表示とsymbol checkerを確認、保存し直してフォーマット正規化。
2. JS102011SAQNのfootprintをLittelfuse/C&K図面と照合して確定する。
3. G474共通回路図の作成へ着手する。

## 2026-07-19 (自作シンボルを標準ライブラリへ置き換え)

### やったこと

- `hardware/lib/DifferentialSwerve.kicad_sym`の自作シンボル3個を削除し、KiCad 10同梱の標準ライブラリシンボルへ代替。
  - `TCAN1051VDRQ1` → `Interface_CAN_LIN:TJA1051T-3`(8pin全て一致を照合済み。Value書き換えで使用)
  - `ESD2CAN24DBZRQ1` → `Diode:SM712_SOT23`(1/2=ライン、3=GNDでpin番号一致。Value書き換えで使用)
  - `LM66100DCKR` → `Power_Management:LM66100DCK`(同一部品の公式シンボル。定義も自作版と同一)
- 3シンボルとも既定footprintが要件(SOIC-8 3.9x4.9/SOT-23/SC-70-6)と一致することを確認。footprint再割当不要。
- `LIBRARY_MANIFEST.md`を更新(収録表・標準部品表・置き換え照合記録)。`unit-board.kicad_sch`は空でdocs側にも他参照なしのため影響なし。

### 現在の状態

- 専用シンボルライブラリは空(将来の特殊部品用の器として維持)。専用footprintは`Harwin_S1751-46R`のみ。
- LM66100は完全一致だが、TJA1051T-3/SM712_SOT23は別型番名のシンボル流用のため、回路図配置時にValueを正式型番へ書き換える運用。

### 次の作業

1. KiCad 10 GUIで標準3シンボル+`DifferentialSwerve.pretty`のロードを確認する。
2. `JS102011SAQN`推奨land patternのGUI照合とfootprint追加(継続)。
3. G474共通回路図の作成へ着手する。

## 2026-07-19 (KiCad/Codex連携調査)

### やったこと

- KiCad内蔵のCodex公式チャットパネルは現時点でなく、第三者製`KiCad AI Assistant`はOpenAI APIキーと別課金が必要であることを確認。
- Windows版KiCad 10に`C:\Program Files\KiCad\10.0\bin\kicad-cli.exe`が同梱済みであることを確認。
- 現在のWSLセッションからWindows EXEを起動するとWSL interopのvsockエラーになることを確認。

### 現在の状態

- KiCad CLIの追加インストールは不要。Windows側からERC/DRC/製造出力へ利用できる見込み。
- WSL上のCodexからの直接実行は未成立。次回はWindows版Codexから`kicad-cli.exe`を呼び出して確認する。

### 次の作業

1. Windows版Codexでリポジトリを開き、`kicad-cli.exe version`を実行する。
2. KiCadライブラリをGUIでロードして初版部品を確認する。
3. 回路図作成後、ERC/DRCをまとめて実行するPowerShellスクリプトを整備する。

## 2026-07-19 (部品ライブラリ初版レビュー)

### やったこと

- `hardware/lib/`初版を公式データシートと1:1照合レビュー。TI 3部品とHarwin図面のPDFを取得し`hardware/reference/datasheets/`へ保存(ti-tcan1051.pdf、ti-esd2can24-q1.pdf、ti-lm66100.pdf、harwin-s1751r-drg-02202.pdf)。
- ピン照合結果: `TCAN1051VDRQ1`(SLLSET0D)、`ESD2CAN24DBZRQ1`(SLVSFW5D)、`LM66100DCKR`(SLVSEZ8A)の3シンボルともピン番号・名称・electrical typeが完全一致。標準footprint割当(SOIC-8 3.9x4.9/SOT-23/SC70-6)も各パッケージ図と一致。`S1751-46R`のpad 3.45x1.85mmはHarwin DRG-02202の推奨pad layoutと一致。全ファイルのS式構文バランスOK。
- 修正1: `sym-lib-table`/`fp-lib-table`のURIを`${KIPRJMOD}/`直下→`${KIPRJMOD}/../lib/`へ変更。テーブルは各基板プロジェクトディレクトリへコピーして使うテンプレートである旨をマニフェストへ追記。
- 修正2: `Harwin_S1751-46R.kicad_mod`のsilk線をy=±1.0→±1.15へ移動(pad縁との隙間が0.015mmしかなく、solder mask expansionでsilk clip警告/pad上印刷になるため)。
- マニフェストへ照合記録(2026-07-19)を追加。
- レビュー指摘を受け、LM66100の`CE_N`接続をGNDからVOUTへ変更。TIデータシート8.3節のRPP+RCB構成として逆極性保護と逆流遮断を両立する方針を電源選定書、ユニット要件、確定事項へ反映。

### 現在の状態

- シンボル・footprintの寸法/ピンはデータシート照合済み。KiCad 10 GUIでのロード確認とchecker実行は未実施(kicad-cliなし)。ファイルはKiCad 8世代フォーマットのため、GUIで開いて保存し直すと現行フォーマットへ正規化される。
- LM66100の`CE_N`接続はVOUTへ確定し、レビューで見つかった文書不整合は解消済み。
- 軽微(許容範囲として未修正): footprintのcourtyard余白がpad縁から0.1mm(KiCad慣例0.25mm)。

### 次の作業

1. KiCad 10 GUIで`hardware/lib`をロードし、3シンボル表示・footprint link・checkerを確認、保存し直してフォーマット正規化。
2. `JS102011SAQN`推奨land patternのGUI照合とfootprint追加。
3. ライブラリGUI確認後、G474共通回路図へ着手。

## 2026-07-19 (KiCad必要部品ライブラリ初版)

### やったこと

- 回路図作成前に、回路ではなく必要部品ライブラリだけを整備する方針へ変更。
- `hardware/lib/DifferentialSwerve.kicad_sym`へ`TCAN1051VDRQ1`、`ESD2CAN24DBZRQ1`、`LM66100DCKR`の正式pinout付きシンボルを追加。
- Harwin `S1751-46R`のメーカー推奨pad 3.45x1.85mmに基づくリフロー用footprintを追加。
- `hardware/lib/LIBRARY_MANIFEST.md`へ、専用ライブラリとKiCad標準ライブラリの使い分け、STM32/TLV1117/BAT54S/JST GH/水晶の割当を記録。
- 特殊footprintを寸法推測で作らないため、`JS102011SAQN`はメーカー図面とのKiCad上照合まで保留。

### 現在の状態

- 最初のG474/CAN/電源回路に必要な専用シンボル3個とテストポイントfootprintを作成済み。
- この環境には`kicad-cli`がないため、KiCad 10 GUIでのライブラリロード、symbol checker、footprint checkerは未実施。

### 次の作業

1. KiCad 10 GUIで`hardware/lib`を読み込み、3シンボルの表示・pin type・footprint linkを確認する。
2. `JS102011SAQN`の公式推奨land patternをGUI寸法で照合してfootprintを追加する。
3. 必要になった時点でJST GH公式footprintとの差分、TCAN/ESD/LM66100の1:1 pinoutレビューを行う。

## 2026-07-19 (G474 Reset・BOOT・ADC監視・表示部品選定)

### やったこと

- NRSTを内部weak pull-up+100nF、BOOT0を10kΩ pull-down+BOOT/3V3隣接SMTテストポイントに確定。常設Resetボタンと2.54mm BOOTジャンパは不採用。
- 5V監視を33kΩ/22kΩ(0.4倍)、10nF、`BAT54SLT1G`上下クランプでPA0へ入れる構成に確定。
- G474基板表示をPWR/RUN/COMM/ERRの4個とし、Lite-On C190シリーズ緑/緑/黄/赤と1kΩを選定。
- 主要テストポイントをリフロー対応`S1751-46R`、補助信号を1.0～1.5mm露出銅padに確定。
- `STM32G474_MINIMUM_CIRCUIT_PART_SELECTION.md`へ回路、定数、配置条件、実機確認を追記。

### 現在の状態

- G474最小構成の主要部品選定は完了。共通回路図をKiCadへ起こせる状態。
- 中央基板固有のLED、テストポイント数、5A主入力保護は別途選定が必要。

### 次の作業

1. KiCadのG474共通階層シートを作成し、電源/HSE/Reset/BOOT/SWD/ADC監視をERCする。
2. CAN共通階層シートと5V入力/LDO階層シートを作成して共通ブロックを接続する。
3. PDF出力でピン番号、極性、ネット名、部品型番を人とレビューする。

## 2026-07-19 (STM32G474 HSE・アナログ電源部品選定)

### やったこと

- `docs/electrical/STM32G474_MINIMUM_CIRCUIT_PART_SELECTION.md`を追加。
- HSEを`ECS-80-8-33Q-JES-TR` 8MHz、負荷容量をC0G 10pF x2の初期値に確定。CL式とworst-case gmcrit約1.14mA/Vを記録。
- VDDAフェライトを`BLM18AG601SN1D`、各VDD 100nF、全体4.7uF、VDDA 100nF+1uF、VREF+ 10nF+1uFの正式部品まで選定。
- 水晶、デカップリング、VDDA/VREF+の配置配線制約と、温度・HSE起動・ADCノイズの実機確認項目を明文化。

### 現在の状態

- G474共通ブロックはCAN、5V入力保護、3.3V LDO、HSE、VDDA/VREF+、デバッグGH6まで主要部品が確定。
- HSE負荷容量は回路図初期値10pFで、PCB完成後に8.2/10/12pFから最終調整する。

### 次の作業

1. G474のNRST、BOOT0、状態LED、5V監視ADC、テストポイント部品を確定し、最小構成回路を閉じる。
2. 共通階層シートの回路図をKiCadへ作成し、ERC/PDFレビューする。
3. 試作基板でHSE起動余裕、周波数偏差、VDDAノイズを測定する。

## 2026-07-19 (5V共通電源ブロック部品選定)

### やったこと

- `docs/electrical/POWER_5V_COMMON_BLOCK_PART_SELECTION.md`を追加し、G474基板の入力保護、3.3V LDO、中央基板のG474枝PPTC、GH2、枝LEDを正式選定。
- G474基板の逆接・逆流保護を`LM66100DCKR`、LDOを`TLV1117LV33DCYR`、中央のユニットx3+オドメトリ枝を`1206L050/15YR`に確定。
- 5V横挿しコネクタを`SM02B-GHS-TB`、表示LEDを`LTST-C190KGKT`+1.5kΩに確定。
- `TCAN1051V`のVCCが5Vであることを反映し、旧3.3V負荷見積りを修正。LDO損失とPPTC温度derating、配置配線・実機確認条件を明文化。
- 1.5AのLM66100を中央5A主入力へ使わないこと、0.5A PPTCをTeensy枝へ自動流用しないことを明記。

### 現在の状態

- CAN共通ブロックとG474用5V/3.3V共通電源ブロックは正式型番まで確定。
- 中央5V主入力の逆接/逆流保護、Teensy枝の保護定格、XT30基板側正式型番は未確定。

### 次の作業

1. STM32G474の8MHz HSE水晶、負荷容量、VDDAフェライトビーズ、デカップリングを正式選定する。
2. 各G474基板の5V/3.3V電流を試作機で測り、PPTCとLDOの熱余裕を確認する。
3. 中央5V主入力とTeensy枝の保護部品を、実測電流と突入条件から選定する。

## 2026-07-19 (3基板回路設計の未確定事項・作業順整理)

### やったこと

- 中央Teensy基板、差動ステアユニット基板、オドメトリ基板の未確定事項をP0/P1/P2で分類した`docs/electrical/SCHEMATIC_DESIGN_OPEN_ITEMS.md`を追加。
- 旧XH/電源CAN一体4線と現行GH/電源CAN分離、SWDコネクタ、CAN FD方針など、回路図着手前に解消すべき文書不整合を抽出。
- 共通ブロック→ユニット固有→オドメトリ固有→中央固有の回路図作成順を整理。
- AIは公式資料調査、回路ブロック、ERC、配置配線制約表を担当し、人がKiCad GUIで最終配置配線して段階レビューする役割分担を確定。
- G474各基板のデバッグ方式をWeActStudio MiniDebugger直結へ変更。V1.0回路図からJ2が1.0mm 10極SH系、配列が1=5V、2=GND、3=UART_RX、4=UART_TX、5=NRST、6=SWO、7=GND、8=SWCLK、9=SWDIO、10=デバッガ出力3.3Vと確認。ターゲットケーブルは5〜9番だけ実装し、電源逆流を防ぐ方針を確定。
- JST公式資料からSH 10極の正式部品を`SHR-10V-S-B`、`SSH-003T-P0.2-H`と確認。基板側はサービスしやすい横挿し`SM10B-SRSS-TB`を第一候補、上挿し`BM10B-SRSS-TB`を代替とした。
- ロボット側コネクタ系列統一を優先し、G474各基板のデバッグ端子をGH 6pinへ変更。配列を`GND/SWCLK/SWDIO/NRST/DBG_TX/DBG_RX`とし、WeAct側SH 10pinからの専用変換ケーブルを作る。SWOは基板テストパッドへ残し、デバッガ電源出力は接続しない。
- G474デバッグ用GH 6pinの基板ヘッダは、抜き差しと目視性を優先して上挿し`BM06B-GHS-TBT`に確定。コネクタの1番を向ける方向は基板配置時に決める。
- GHヘッダのラッチ側は基板内側へ向ける方針に確定。CANは各区間30cm未満、総延長1m未満を設計条件とし、電源GNDが共通でも非絶縁CANの基準電位を安定させるためGH 3pinのGND線を残す。
- CAN終端120Ωの切替は小型スライドスイッチ方式に確定。正式スイッチ型番は部品選定で決め、シルクに`TERM ON/OFF`を表示する。
- コネクタ嵌合方向は用途別に分離。各モジュールの常設5V電源GH 2pinとCAN GH 3pinは基板端の横挿し、作業時に使用するデバッグGH 6pinは上挿しとする。
- Rev.Aは中央CAN 3系統と各G474-C620専用CANをすべてClassic CAN 1Mbpsで統一し、CAN FDは対象外とした。G474のFDCANはClassicモードで使用し、トランシーバは1Mbps SOIC-8の`TCAN332DR`を正候補とする。
- 部品選定は入手性、少量価格、複数の公開プロジェクト/評価基板での採用実績、信頼性、ステンシルリフロー性、修理性を比較表で評価する方針に確定。Rev.Aは0603以上とリード付きICを優先し、BGA/WLCSP/0201以下は原則避ける。
- CAN共通ブロックの正式部品選定を実施し、`docs/electrical/CAN_COMMON_BLOCK_PART_SELECTION.md`を追加。トランシーバは旧`TCAN332DR`から、5V VCC/3.3V VIO、AEC-Q100、バスフォルト±58V、SOIC-8の`TCAN1051VDRQ1`へ変更し、公開設計で採用実績の多い`TJA1051T/3`を代替候補とした。
- CAN保護を旧PESD1CAN系からActive品`ESD2CAN24DBZRQ1`へ変更。終端は`RC0603FR-07120RL` 120Ωとリフロー対応スライドスイッチ`JS102011SAQN`、CANコネクタは横挿し`SM03B-GHS-TB`+`GHR-03V-S`+`SSHL-002T-P0.2`に正式化した。

### 現在の状態

- KiCad 10の空ディレクトリ構成は用意済みだが、回路図ファイルは未作成。
- 最初にDOC-01〜04の文書不整合、正式コネクタ、G474/Teensyピンマップ、Rev.A範囲を確定する段階。

### 次の作業

1. GH 2pin/3pinの正式型番と、WeAct MiniDebugger 10極ポートのコネクタシリーズ・ピッチ・基板側正式型番を現物確認する。
2. 旧4線一体/XH記述を正本から除去し、共通CANブロック仕様を更新する。
3. Teensy 4.1全ピンマップと初版CAN FD採否を確定する。
4. 水晶、LDO、入力保護、CANトランシーバ、TVSの公式資料調査へ進む。

## 2026-07-19 (E-stop 2個・コンタクタ励磁・状態表示LED要件整理)

### やったこと

- 非常停止ボタンを2個とし、NC安全接点をコンタクタコイルループへ直列接続する方針を確定。
- 各E-stopの24V内蔵LEDをTeensy非依存の`24V_CTRL`ハードワイヤ回路で点灯する要件を追加。
- Teensy中央基板へコンタクタコイル用MOSFETドライバを組み込み、E-stopハード遮断を主、Teensyを励磁許可とする構成を整理。
- Teensyからもコンタクタを解放できる遠隔停止、停止ラッチ、明示的再アーム、主接点開放診断の要件を追加。
- ミッション達成、状態、バッテリー残量用のテープLED/表示LEDを、安全表示灯とは独立して追加する要件を整理。
- mini PCをGMKtec NucBox G2に確定し、常時通電12V系から給電する方針を追加。流通仕様12V/3Aに対して既存候補`SD-50B-12`(12V/4.2A)を採用候補として維持。
- 所有リレーをKILIGEN `E228`(24V DC、100A表記)と特定。販売情報では連続50〜60A目安かつ24V DC負荷遮断定格の正式資料がないため、メインコンタクタには採用しない方針とした。

### 現在の状態

- E-stop個数、安全接点の接続、コンタクタ励磁回路の配置、演出LEDと安全表示の分離は確定。
- E-stop内蔵LEDの点灯条件、代替メインコンタクタの正式型番/コイル/接点仕様、テープLED方式と電源容量は未確定。

### 次の作業

1. 24V DC負荷遮断定格がメーカー資料に明記された代替メインコンタクタを選定する。
2. E-stop LEDを常時点灯、押下時点灯、モータ電源遮断時点灯のどれにするか確定する。
3. E-stopボタンが安全用NCとは別にNO補助接点を持つか確認する。
4. テープLEDの電圧、方式、長さ、LED密度から最大電流を計算し、専用DC-DC要否を決める。
5. コンタクタ仕様に合わせてMOSFET、クランプ、コネクタ、配線太さを確定する。
6. NucBox G2現物のACアダプタ銘板と給電専用USB-C仕様を確認し、高負荷時消費電流を実測する。

## 2026-07-17 (KiCad向け3基板構成・中央配線方針整理)

### やったこと

- PCBをユニット基板、オドメトリ/IMU状態推定基板、Teensy 4.1中央汎用基板の3種類に分け、G474最小構成・CAN・電源・STDC14等をKiCad共通ブロックとして流用する方針を整理。
- 従来の電源+CAN一体4線案を見直し、5V/GNDは中央基板からスター分配、CANはCOMM_A/B/GNDをデイジーチェーン接続する方針へ変更。
- Teensy CAN1=駆動ユニットx3、CAN3=オドメトリ/IMU等センサー、CAN2=汎用拡張/予備としてバスを分離。
- オドメトリ基板をAMT102 x3(Zなし、GH 4pinのVCC/GND/A/B)にSPI IMUを加えた状態推定ノードへ発展させる方針を追加。
- 購入済み24V→5V/5A DC-DCを中央基板へ入力し、各ノードへ個別保護付きで分配する構成を整理。
- バッテリー電圧・電流監視を中央TeensyのI2Cへ接続する方針を追加。
- 基板シルクのQRコードから基板Rev別ドキュメントを開く案を設計要望として整理。

### 現在の状態

- 3基板の役割、MCU、通信バス、電源の大枠が決まり、KiCad回路図へ入る前の主要な構成判断は概ね収束。
- G474は`STM32G474RET6`を10個確保済み。信号・小電流コネクタはJST GH、デバッグはSTDC14を採用する。
- QRコードのリンク先、サイズ、生成方法はPCBレイアウト時に決める。

### 次の作業

1. バッテリー電圧・電流監視IC、シャント定格、I2C絶縁要否を確定する。
2. SPI IMUの候補をデータシート、在庫、価格、リフロー性で比較して型番を確定する。
3. AMT102 A/B 6chのレベル変換/シュミット入力回路を確定する。
4. 所有済みリレーの型番・入力/コイル・接点仕様を確認して中央安全I/Oを確定する。
5. GH各コネクタの正確な型番、許容電流、ケーブル線径と5V電圧降下を確定する。
6. G474共通ブロックと中央基板の電源/CAN分配回路からKiCad設計を開始する。

## 2026-07-17 (G474実装MCUの型番・必要数確定)

### やったこと

- ユニット基板x3とオドメトリ基板x1の実装MCUを`STM32G474RET6`(LQFP64、Flash 512KB)で確定。
- `STM32G474RET6`を10個購入し、実装必要数4個に加えて試作・交換用予備を確保。
- H753への変更検討を終了し、NUCLEO-G474REと同じパッケージ・ピン割当・現行ファーム資産を維持する方針を確定。

### 現在の状態

- G474の型番・Flash容量・調達不足はKiCad設計開始時の未確定事項ではなくなった。
- ユニット基板とオドメトリ基板でG474最小構成、電源、STDC14、中央CANを共通化できる。

### 次の作業

1. JST GHコネクタとSTDC14デバッグヘッダを共通要件へ反映する。
2. G474共通回路ブロックとユニット基板のKiCad回路図作成を開始する。
3. AMT102 A/B 6ch入力回路と既存リレーに合わせた中央基板I/Oを確定する。

## 2026-07-09 (負荷適応制御ロードマップ保存)

### やったこと

- 接地・負荷増加後の制御発展順序を、現行mode PIを土台にした `FF強化 → 摩擦補償 → mode-space DOB → 状態推定 → 必要時MPC` として確定。
- `docs/control/LOAD_ADAPTIVE_CONTROL_ROADMAP.md` を追加し、負荷下での崩れ方、段階導入、`unit_controller_update()` へのFF/DOB挿入点、ログ先行の実装順序を整理。
- `docs/ARCHITECTURE_DECISIONS.md` と `docs/PROJECT_DOCUMENT_INDEX.md` に参照を追加。

### 現在の状態

- 将来の本命構成は `P_theta + PI_d + PI_s + FF + DOB_d + DOB_s`。
- G474は1kHz局所ロバスト制御、Teensy/mini PCは3輪協調・制約処理・必要時の最適化という責務分担で進める。

### 次の作業

1. 接地評価前に `unit_control_output_t` へFF/DOB/外乱推定ログ項目を追加するか検討する。
2. `targetWheelAccelRpmMilliPerS` をdrive accel FFへ接続する実装案を作る。
3. 接地・負荷ありで、摩擦・飽和・drive/steer干渉を分けてログ評価する。

---


## 2026-07-08 (オドメトリセンサをAMT102へ戻し)

### やったこと

- オドメトリセンサ方針をI2Cホール磁気エンコーダ(MT6701/AS5600)からAMT102 x3へ戻した。
- Z相は使わず、各センサ4線(VCC/GND/A/B)のみでTIM2/TIM3/TIM4 Encoder Modeに入力する方針へ更新。
- `docs/electrical/ODOMETRY_BOARD_REQUIREMENTS.md`、`docs/ARCHITECTURE_DECISIONS.md`、AGENTS/INDEX/README/ベンチ計画の記述を更新。

### 現在の状態

- オドメトリ基板はG474 + AMT102 A/B相 x3が正本。
- 磁気エンコーダ案は、シャフトへの磁石・センサ位置合わせの機械接続が難しいため廃止扱い。

### 次の作業

1. AMT102の最新データシートで電源範囲、出力形式、ピン/線色、DIP分解能設定を最終確認して部品表・コネクタ表へ反映する。
2. A/B 6ch分の5V→3.3V入力方式(レベル変換/保護/シュミット化)を決める。
3. NUCLEOでTIM2/TIM3/TIM4 Encoder Modeの最小ファームを作り、1輪手回しでカウント方向と1回転countを確認する。
## 2026-07-12 (Hokuyo USB LiDAR接続・RViz表示)

### やったこと

- mini PCへUSB接続したHokuyo URGシリーズをROS 2 Humbleの`urg_node2_nl`で確認し、
  hardware ID `00905840`、`/scan`のLaserScan実データ取得まで確認。
- USB再接続時に`/dev/ttyACM0`から`/dev/ttyACM1`へ番号が変わることを確認。CANable等との
  競合を避けるため、Hokuyo固有の`/dev/serial/by-id/...`永続パスを使う設定へ変更。
- USB用launchとRViz設定を追加。RVizは`laser`固定フレーム、`/scan`、`Best Effort` QoSで表示する。
- 詳細手順を`docs/software/HOKUYO_LIDAR_SETUP.md`へ記録。

### 現在の状態

- HokuyoはUSB再接続後も永続パス経由で認識され、距離走査をRViz表示できる。

### 次の作業

1. 機体座標系へ取り付ける際は、`base_link`から`laser`への静的TFを追加する。
2. 障害物回避や自己位置推定へ使う場合は、2 mの表示範囲とLiDAR取付高さを実機要件に合わせて見直す。

## 2026-07-08 (Linux mini PC評価環境確立、低速stick-slip対策完了)

### やったこと

- Linux mini PC側の評価環境を確立: can-utils/python3-serial、slcandでcan0(CANableは
  `/dev/ttyACM1`、`/dev/ttyACM0`はST-Link V3 VCP)、`st-flash`でのflashも初成功。
- `tools/linux/unit_bench.py`(socketcan直、run/set-param/disable/profile)を追加。
- ファームへCAN `SET_CONFIG`(0x140+unitId、17パラメータ、安全クランプ付き)を実装し、
  reflash不要のランタイム調整を可能にした。
- 動摩擦電流を実測同定(~200 raw、速度非依存・正逆対称)。低速stick-slipの原因を
  「ブレークアウェイ~850 vs 維持~200の差」と定量確定し、積分フロア(200)+driveKp10+
  動作開始時積分クランプ(400)で40rpm p-p 213→16、25rpm固着46%→0%を達成。
  確定値は`main.c`既定値へ焼き込み済み。コミット`781b516`。

### 現在の状態

- 無負荷単体ユニット(NUCLEO)で、mini PCからCAN経由で25〜1360rpm+ステアの
  安定制御が成立。残るばらつきは機構の角度依存の引っかかり由来。

### 次の作業

1. 連続軌道評価(`unit_bench.py profile`、速度ゼロクロス反転を含む)。
2. 接地・負荷での摩擦再同定とフロア/クランプ見直し。
3. 中央Teensy 4.1のbring-up。

## 2026-07-07 (mini PC Linux評価引き継ぎ)

### やったこと

- Linux mini PC上の別Codexセッションへ渡すため、`docs/testing/MINIPC_LINUX_HANDOFF.md`を追加。
- CANable/socketcan前提の初期セットアップ、CAN ID/payload、smoke手順、Linux側Codexへの依頼文を整理。

### 現在の状態

- `main`と`origin/main`は同一コミットだが、ローカルには未コミット変更が残っている。
- このCodexセッションでは`.git/index.lock`を作れず、commit/pushは不可。

### 次の作業

1. ローカル端末側で未コミット変更をcommit/pushする。
2. Linux mini PC側で`docs/testing/MINIPC_LINUX_HANDOFF.md`をCodexに読ませ、周期送信+CSV再生スクリプトを作る。
3. 実機評価前に`UNIT_CTRL disable`を即送れる端末を用意する。

## 2026-07-07 (未コミット成果のリモート同期)

### やったこと

- CANable bring-up以降の未コミット成果を確認し、ファーム・ドキュメント・チューニングログ・補助スクリプトをGit管理へ同期する準備を実施。
- `firmware/scripts/build.ps1`でDebugビルド成功を確認。
- Codex実行権限では`.git/index.lock`を作れず、さらにGitHubへの443接続もブロックされたため、コミット・pushは未完了。

### 現在の状態

- `main`には未コミット変更が残っている。ローカル端末側で`git add -A`、commit、pushが必要。

### 次の作業

1. ローカル端末側で未コミット変更をコミットし、`origin/main`へpushする。
2. push後、必要なら実機consoleを終了してtimeout修正版をflashする。
3. console再確認でVCPログの`STOP:`行を確認する。

---


## 2026-07-07 (CANable中央CAN指令bring-up)

### やったこと

- NUCLEO-G474REの中央CAN(FDCAN1 PA11/PA12)をCANable(COM16)から制御する経路を実機確認。
- ファームを、起動時disabled、`SET_TARGET(0x101)` + `UNIT_CTRL(0x121)` enableでのみ駆動する構成へ変更。
- CANable送信用スクリプトを追加し、hardware-session経由でflash→短時間smoke→disableを実行できるようにした。
- `θs=179.912°`, `ωw=500rpm`を20Hz送信し、enable後に実駆動、disableで停止することを確認。
- 続けて、CANableから手入力で`θs`/`ωw`を調整するconsole sessionスクリプトを追加。

### 現在の状態

- 最新CAN制御ファームがflash/verify/reset済み。
- 実機は起動時disabledで、最後にCANableから`UNIT_CTRL disable`をBody/SafeIdle両方で送信済み。
- 無負荷ではPC(CANable)から`θs`/`ωw`司令で動作できる段階に到達。
- 手入力確認は `firmware/scripts/run-canable-target-console-session.ps1` から実行可能。
- 手入力consoleで周期的に落ちるような挙動を確認。timeout 200msが主候補のため、
  ワークツリー上では1000ms化+timeout停止ラッチを実装・ビルド済みだが、console sessionが
  mutexを保持していたため未flash。console側は±1200rpm上限を追加済み。

### 次の作業

1. 手元consoleで`q`を押してmutexを解放し、timeout修正版をflash。
2. console sessionで手入力操作を再確認し、VCPログの`STOP:`行で落ち原因を確定する。
3. PC側送信ツールを任意軌道/CSV再生へ拡張し、指令生成とログ保存を分離する。
4. その後、中央Teensy相当の周期送信・timeout・disable手順へ移植する。

---


## 2026-07-06 (7)

### やったこと

- 未コミットだった設計資料、ファームウェア、CAD、開発設定を整理してGit管理へ追加。
- `hardware/reference/ARK_CANNODE` と `hardware/reference/candleLightFD` を、壊れた埋め込み
  リポジトリ参照ではなく正式なGit submoduleとして登録。
- firmware Debugビルド成功を確認し、`main`を`origin/main`へ同期。

### 現在の状態

- 2026-07-06までのプロジェクト成果がリモートリポジトリへ反映済み。

### 次の作業

1. 駆動モードの発散ガード見直しと再チューニング。
2. CAN-G474の実機bring-upと、CAN 2系統の同時1Mbps試験。

---


## 2026-07-06 (6)

### やったこと

- ユーザーがステア軸の手回し点検(引っかかり・ガタ・異音・AMT連れ回りズレ)実施、異常なしを確認。
  Ki=200発振→-114°逆走以降中断していた通電試験を再開。
- gain-tuningスキルでゲイン調整3イテレーション実施(詳細は`firmware/PROGRESS.md`):
  積分クランプ(mode_integral_limit=1200)込みの再現確認に成功 → steer_mode_ki=125で
  収束~3.0秒・終端誤差0.02°まで改善 → 150は125より悪化のため125を確定値に採用。
- gain-tuningスキルのシリアル監視時間を45秒→15秒へ短縮(ユーザー要望、収束が~3秒のため十分)。

### 現在の状態

- ファームは`steer_mode_ki=125`・`CLOSED_LOOP_TEST_ENABLED=0`(安全待機)で書き込み・
  verify・reset済み。操舵(steer)のゲインは実用水準に到達。

### 次の作業

1. angle_kp/steer_accelの追加チューニング、または駆動モード(wheel≠0)の実走テストへ。
2. `drive_mode_ki`は操舵専用試験では未検証のため、駆動実走時に個別調整すること。

---


## 2026-07-06 (5)

### やったこと

- **車体協調制御をゴールとして明文化し、現状とのギャップを仕様レベルで解消**:
  `docs/control/CENTRAL_COORDINATED_CONTROL.md` を新規作成(レイヤー責務=mini PC計画/
  Teensy 100Hzプロファイラ+車体IK+デサチュレーション/ユニット1kHz FF付き追従、
  車体IKとステア角速度FFの式、特異点処理、反転ポリシー、段階導入0〜4)。
- ギャップ4点を確定・文書化:
  1. SET_TARGETにFFがない → `SET_TARGET_FF`(0x110+id、ステア角速度+ホイール加速度、
     FF欠落時=0で後方互換)をCAN仕様へ追加
  2. 飽和処理がユニット単位 → 中央デサチュレーション(3輪最悪値でツイストスケール)を正、
     DYNAMIC_CONTROL_PLANのユニット内配分は保護動作へ位置づけ変更
  3. 反転判断者が未定義 → 中央のみが判断、ユニットへは連続unwrap角(int32 mdeg)と規約化
  4. ユニット内ランプ(steer_accel等)→ 協調制御後は安全ガードへ格下げ(通常は当たらない値に)
- ARCHITECTURE_DECISIONSへ2行追記(協調制御の責務分担、SET_TARGET_FF)。INDEXに5.7追加。

### 現在の状態

- 協調制御の中央⇔ユニット契約が仕様として確定。ファーム実装は未着手(段階0=現行ベンチは
  この変更の影響なし)。ベンチ状況は(3)(4)のエントリから変化なし(手回し点検待ち)。

### 次の作業

1. (変わらず)手回し点検 → 再現確認 → ゲイン詰め → 駆動実走。
2. ベンチのついでに**モード非干渉の実証**(純操舵 n1=n2 でホイールが転がらないこと)を検証項目に追加。
   残留カップリングがあればユニットIKへ補正項が必要(CENTRAL_COORDINATED_CONTROL.md 検証項目1)。
3. モジュール取付位置 r_i・車輪半径 R の正本値をCADから転記(未文書化)。

---


## 2026-07-06 (4)

### やったこと

- **オドメトリセンサを確定変更**: AMT102 x3(約¥9,000)→ I2Cホール磁気エンコーダ x3
  (MT6701第一候補、AS5600代替、約¥1,000〜1,500)。I2Cバス3本分離
  (I2C1=PA15/PB7、I2C2=PA9/PA8、I2C3=PC8/PC9、AF成立確認済み)、プルアップ2.2kΩ、
  バスリカバリ必須、磁石マウントはCAD側。オドメトリ基板ではIDをPB13-15へ移動
  (PC8衝突のため)。`ODOMETRY_BOARD_REQUIREMENTS.md`を全面改訂し、AMT102案は
  差し戻し先として文末に記録。ARCHITECTURE_DECISIONS / AGENTS.md / INDEX / hardware
  READMEも更新。
- **基板の自作vs購入の再検討**: Matek CAN-G474(約¥3,000)×3+オドメトリで約¥11,000と、
  自作(¥18,000〜25,000+設計工数)より安い。CAN-G474ベンチ試験(既定路線)を
  本番採用可否の判定に兼ねる方針。判定材料: CAN2トランシーバ/終端/TVSの実物確認、
  AMT22のSPIパッド直はんだの信頼性(最大の懸念)、オドメトリのホスト選定。
  ユニットIDはMCU Flash保存で代替可(ゼロ点保存と同じ領域)。**決定はベンチ後**。

### 現在の状態

- ユニット基板方式(自作で確定)の決定は、CAN-G474ベンチ結果次第で購入方式へ
  変更の可能性あり。回路図の下準備((2)のエントリ)は自作続行時にそのまま使う。

### 次の作業

1. CAN-G474到着後のベンチで本番採用可否も判定(上記判定材料)。
2. MT6701/AS5600モジュールと磁石の調達、測定輪への磁石ホルダー設計。

---


## 2026-07-06 (3)

### やったこと

- 制御ループをRoboMaster系オープン実装と比較し3点導入(積分独立クランプ
  `mode_integral_limit`=1200、合成電流飽和時のモード比例スケーリング+積分凍結、
  駆動目標ランプ`wheel_accel_rpm_per_s`)。ビルド確認済み・実機未検証。
  詳細: `firmware/PROGRESS.md`、`firmware/docs/CONTROL_LOOP_TUNING.md`。
- 接地移行の議論: 角度ループは流用可、電流系3点(limit/integral_limit/min_rpm)は
  接地実測から引き直し、という整理を確定。
- **将来計画を新規文書化**: `docs/control/CALIBRATION_AND_ADAPTATION_PLAN.md`。
  CALフェーズにブレークアウェイ・時定数の自己同定を追加して電流系パラメータを自動導出
  (重量・床変更へCAL再実行で追従)、走行中変動には将来LESO/LADRC、HARD_MAXは
  自動化しない、駆動同定はCALに含めない、の設計ルール込み。
- gain-tuningスキルのパラメータ表に新パラメータ2つを追記(950未満禁止の注意含む)。

### 現在の状態

- ファームは新制御パラメータ込みでビルド可、`CLOSED_LOOP_TEST_ENABLED=0`の安全待機。
  通電試験は引き続き機構手回し点検待ち。

### 次の作業

1. 手回し点検 → イテレーション3再現確認(積分クランプ込み)→ Ki/angle_kp詰め → 駆動実走。
2. 接地移行時は`CALIBRATION_AND_ADAPTATION_PLAN.md`の段階1(手動再特性化)から。

---


## 2026-07-06 (2)

### やったこと

- ARK CANnodeの公式リポジトリを `hardware/reference/ARK_CANNODE/` へ取得(Rev 1回路図PDF+BOM)。
  回路図を精読し、流用候補ブロック(LM66100逆接保護、CANコネクタ2個並列のデイジーチェーン渡り、
  外部信号ESDダイオード)を `CARRIER_BOARD_REQUIREMENTS.md` の新設「回路図作成メモ」に整理。
- **推奨ピン割当表の全ピンAF成立を机上確認**(ST公式STM32_open_pin_dataのG474Rx XMLと照合)。
  FDCAN1=PA11/12、FDCAN2=PB12/13、SPI3=PC10-12、LPUART1=PA2/3、I2C1=PA15/PB7、SWO=PB3、
  BOOT0=PB8、NRST=PG10(pin7)。要件書の「CubeMXで確認してから」注記を確認済みに更新。
- 主要部品のピン配置をデータシート/KiCad公式シンボルで確認し要件書へ記録:
  TCAN332(SOIC-8)、MCP1826S(SOT-223)、LM66100DCK(SC70-6)、PESD1CAN(SOT-23、標準ライブラリに
  無いので自作シンボルが必要)、OKI-78SR-5。KiCad 10標準ライブラリのシンボル名も表に記載。
- AMT22データシートrev1.10でコネクタピン順を確認(1=+5V/2=SCLK/3=MOSI/4=GND/5=MISO/6=CS)、
  要件書に追記。AMT22/PESD1CANのPDFを `hardware/reference/datasheets/` に保存。
- 回路図のKiCadファイル自動生成も試みたが、**回路図はKiCad GUIで手描きする方針に変更**(ユーザー判断)。
  書きかけの生成スクリプトは削除済み。

### 現在の状態

- 回路図作成(フェーズ2)の前提が全て揃った: ピン割当確定レベルの机上検証済み、参考回路
  (candleLightFD KiCadソース+ARK CANnode PDF+CANable PDF)取得済み、主要部品のシンボル所在と
  ピン配置確認済み。KiCad 10がインストール済み。
- `hardware/blocks/` `unit-board/` 等は骨組みのみ(.gitkeep)。MB1367回路図PDFのみ手動DL待ち。

### 次の作業

1. KiCad GUIで `blocks/`(can_interface / power_input_5v / mcu_min_g474 / status_led)と
   `unit-board/` の回路図を作成する(要件書「回路図作成メモ」と `CARRIER_BOARD_BUILD_PLAN.md`
   フェーズ2のブロック一覧に従う)。PESD1CANの自作シンボルを `hardware/lib/` に作る。
2. CAN-G474到着後のベンチ確認(前エントリの1〜3)は並行して進む。

---


## 2026-07-06

### やったこと

- `docs/S815e87aa382049149032f707af3370877.pdf` を確認。RC FPV Drone Storeが添付した
  汎用製品マニュアルであり、基板の回路・ピン配置・電源・CAN仕様は含まれていないと判明。
- 参考候補のARK CANnodeについて、公式資料と公開ハードウェアリポジトリの所在を確認。
- Matek CAN-L431をベンチ用CANノードとして使う方針を確定。基板製作ではCAN-L431、
  CAN-G474、ARK CANnode、CANable 2.0を参考にすることを設計文書へ反映。
- 購入済みMatek CAN-G474を主試験機へ変更。CAN-L431は対向ノード、NUCLEO-G474REは
  書込み復旧・回帰確認用の予備とする方針を確定。
- CAN-G474のArduPilot hwdef/AP_Periphをファーム設計参考に使い、制御ループは底面SWDから
  ST-LINKで書き込む方針を文書化。GPL実装はライセンス決定前に直接コピーしない。

### 現在の状態

- 対象商品の技術資料は未入手。現PDFのみでは基板設計への直接的な反映はできない。
- ARK CANnodeはSTM32・5V給電・CAN・SWD等の実装参考になるが、G474・2系統FDCAN・
  モーター周辺ノイズ環境との差分評価が必要。
- CAN-G474実機でG474上の2バス同時動作を検証できる。ただし現行NUCLEO用ファームとは
  CAN2・AMT22 SPIのピンが異なるため、ボード別platform設定の追加が必要。
- CAN-L431はCAN物理層・配線・終端・1Mbps通信の対向ノードに使う。

### 次の作業

1. CAN-G474到着後、5V給電、SWD/UART1 DFU、Device ID、LED/GPIO実行を確認する。
2. CAN-G474用ボード定義を追加し、CAN 2系統の同時1Mbps試験を行う。CAN-L431を対向ノードに使う。
3. CAN-G474のhwdefとARK CANnode/CANable公開回路を、現行の`CARRIER_BOARD_REQUIREMENTS.md`とブロック単位で比較する。

---


## 2026-07-05

### やったこと

- ベンチテストを大きく前進: C620フィードバック受信(段階2)→低電流動作確認(段階3)→
  AMT222+C620x2の閉ループ制御まで到達。
- 制御方式を確定: モード座標PI(操舵=モーター和/駆動=差)。摩擦フィードフォワードは
  実測ばらつき(ブレークアウェイ150〜950mA、角度・方向依存)を理由に**廃止**し、
  PI積分のみで摩擦を吸収する構成に。電流上限2000mA(実測最悪値の約2倍マージン)。
- スティックスリップ対策として最低ステア速度フロア(steer_min_rpm=2rpm)を導入。
- ゲイン調整4イテレーション実施。ベスト構成で**+10°ステップを約3.5秒、
  終端誤差0.37°、オーバーシュートなし**を実機達成。Ki=200は激発振でNG確定。
- ゲイン調整の反復作業を下位モデルへ委譲できるようパイプライン化:
  `.claude/skills/gain-tuning/SKILL.md`(手順・判定基準・安全ルール)と
  `.claude/agents/gain-tuner.md`(sonnet固定エージェント)。
- 詳細ログ: `firmware/PROGRESS.md` と `firmware/docs/CONTROL_LOOP_TUNING.md`。

### 現在の状態

- ファームは安全待機(`CLOSED_LOOP_TEST_ENABLED=0`、電流常時0)で書き込み済み。
- **要注意**: Ki=200発振の直後の試験でステア軸が目標から-114°逆走して発散停止した。
  機構(ベルト/ギア/カップリング)に何か起きた可能性があり、通電試験は中断中。
- 操舵制御は「まともに動く」水準に到達。駆動(ホイール回転)側の実走は未実施。

### 次の作業

1. **ステア軸の手回し点検**(引っかかり・ガタ・異音・AMT連れ回りズレの確認)← 最優先
2. 点検OKならベスト構成の再現確認 → `/gain-tuning`(またはgain-tunerエージェント)で
   Ki 100〜150 / angle_kp の詰め。
3. 駆動モードの実走テスト(wheel≠0)、目標角の連続追従評価。

---


## 2026-07-02

### やったこと

- 電装計画の全docsをレビューし、パーツ選定を具体化(AMT22直結化、TCAN332、MCP1826S、SD-25B-5/SD-50B-12、XT90-S、MIDIヒューズ、EVリレー等)。
- AMT22データシートを確認し、MISO分圧不要(全信号3.3V直結可)と判明。要件書を修正。
- 主要アーキテクチャを確定: G474自作基板 / 2バスCAN / Teensy 4.1 / AMT222A-V(5mmボア) / 4線5V給電 / XH+XT / ゼロ点MCU Flash保存。
- 中央CANのID設計案を作成(`docs/communication/COMMUNICATION_NAMING_AND_IDS.md`)。
- STM32G474RET6の推奨ピン割当表を作成(`docs/electrical/CARRIER_BOARD_REQUIREMENTS.md`)。
- 中央ボード要件書を新規作成(`docs/electrical/CENTRAL_BOARD_REQUIREMENTS.md`)。
- KiCad共通ブロック方針を策定(`docs/electrical/CARRIER_BOARD_BUILD_PLAN.md`冒頭)。
- STM32書き込み環境を整備: Arm GCC 14.2導入、toolchain.ps1追加、launch.json修正、日本語パス起因のobjcopy失敗を修正。
- NUCLEO-G474REへFlash書き込み成功、B1→LD2動作を実機確認済み。
- AGENTS.md / CLAUDE.md / PROGRESS.md(本ファイル)を整備。
- オドメトリを確定: 3輪AMT102+専用G474基板(unitId=4)、x/y/θを中央CANへ配信。要件書とCAN payload定義を作成。
- ベンチテスト計画を作成(`docs/testing/NUCLEO_BENCH_TEST_PLAN.md`)。MCP2551の3.3V接続可否をデータシートで確認済み(TXD直結可、RXDはFTピン受け)。
- `hardware/` を整備: lib/blocks/基板3種/referenceの構成。candleLightFD(KiCadソース、CERN-OHL)とMKS CANable V2.0回路図を収集。ST MB1367回路図のみ手動DL待ち(README記載)。

### 現在の状態

- docs体系はG474自作基板+2バスCAN前提で一貫。電装3枚(ユニット/中央/分電盤)の要件が揃った。
- ファームはB1→LD2の最小構成がFlashで動作中。ビルド・書き込みはスクリプトで再現可能。
- KiCad未着手。ピン割当はCubeMX未確認(表はドラフト)。

### 次の作業

1. **ベンチテスト**: `docs/testing/NUCLEO_BENCH_TEST_PLAN.md` に従い、NUCLEO+MCP2551+AMT222A-V+差動モジュール実機で段階テスト1〜7を進める。ファーム実装(FDCAN/C620/AMT22ドライバ、制御ループ)もこの中で行う。
2. CubeMXでピン割当のAF成立確認 → 要件書の表を確定版に更新。
3. `hardware/` ディレクトリ骨組み+KiCad共通ブロック(can_interface等)の作成。
4. 中央ボード用にコンタクタ・E-stopスイッチの型番確定(コイル仕様がドライバ回路に効く)。
5. オドメトリ(AMT102)の受け側MCUを決める(Teensyならレベルシフタ、G474なら直結)。

## 2026-07-07 ゲイン調整セッション保存

- C620の `feedback.rpm` はM3508内蔵19:1減速前のロータRPMで、制御側の差動ステア運動学は減速後出力軸RPMとして扱う方針に整理した。
- ファーム側ではC620フィードバックを `M3508_INTERNAL_REDUCTION` で除算して `unit_controller_update()` に渡す前提へ修正・文書化した。
- 単点RPM試験用に、サブエージェント契約、コンパクトログ収集、実機mutexラッパを追加した。
- 40 wheel-rpm単点試験:
  - Run1: drive Kp/Ki=5/20、steer Kp/Ki=50/20で10秒完走。
  - 後半平均 33.999 RPM、範囲 -0.032〜243.561 RPM、角度誤差peak 1.670°。
  - 周期的stick-slipのためFAIL判定。
  - Run2はログ未生成で評価不能のため採用せず、追加駆動なし。
- 現在状態:
  - `CLOSED_LOOP_TEST_ENABLED=0`
  - clean build後、safe-idle flash/verify/reset成功済み。
  - 40rpmは失敗境界として扱い、次は50rpm以上の安定域から下限探索または試験ハーネス高速化を優先する。

## 2026-07-07 ゲイン調整セッション保存(2)

- `invoke-hardware-session.ps1`経由でstaircase試験を実施し、各回の終了後にsafe-idleを
  flash/verify/resetした。最終状態は`CLOSED_LOOP_TEST_ENABLED=0`のsafe-idle。
- 標準staircase(40/45/50/60/75/100/150rpm)は全stepが`STEP_OK`で完走。
  `STEP_OK`直前1秒では40rpmも平均40.74rpm、角度誤差max 0.97°まで入った。
- 低速staircase(25/30/35/40rpm)も追加実施。25rpm/35rpmは`STEP_OK`、
  30rpm/40rpmはtimeout。最大角度誤差10.37°。結果が非単調で、低速限界は
  始動角・局所摩擦・駆動→操舵カップリングに強く依存している可能性が高い。
- 暫定判断: 現ゲインの正転・無負荷では40rpm以上は動作可能だが、30〜40rpm帯は
  安定採用には未確定。次は角度外乱対策として操舵保持側ゲインを少し戻すか、
  30/35/40rpmを開始角・正逆方向を変えて複数回試験する。

## 2026-07-07 ゲイン調整セッション保存(3)

- 操舵保持を強化して再試験:
  - `steer_max_rpm=1.0`
  - `angle_kp_rpm_per_deg=0.2`
  - `steer_mode_ki=30`
  - step内角度誤差6°/300msでstep FAIL、`scale=`ログ追加。
- 30/35/40rpm再試験では、40rpmのみ`STEP_OK`。30/35rpmは角度ではなく駆動側stick-slipで
  timeout。操舵外乱は最大3.43°まで低下したため、下限は暫定40rpm。
- 中高速staircase(40/75/150/250/350rpm)は全step`STEP_OK`、電流スケーリング0%、
  角度保持良好。350rpm直前1秒は平均345.75rpm、角度誤差max 0.79°。
- 最終状態: 実機はsafe-idle。`firmware/src/main.c`も`CLOSED_LOOP_TEST_ENABLED=0`。
  次は500/750/1000rpm級へ段階拡張して、理論wheel上限(約1360rpm)へ近づける。

## 2026-07-07 ゲイン調整セッション保存(4)

- ユーザー指摘により、各stepの保持時間を長くした拘束領域試験へ移行。
  `STEP_MIN_DWELL_MS=10000`、`STEP_STABLE_MS=3000`、`STEP_TIMEOUT_MS=25000`。
  上限拘束時に要求rpmとの差で失敗しないよう、判定基準を`wheel_rpm_command`へ変更。
- 500/750/1000/1200/1400rpm要求の長時間staircaseを実施し、全step`STEP_OK`。
  500〜1200rpmは直前1秒でp-p 2.5〜5.1rpm程度、角度誤差max 0.62°以下。
  1400rpm要求では制御器が約1363rpmへ制限し、実測平均1363.49rpm、角度誤差max 0.62°。
- 暫定レンジ: 無負荷・正転では下限40rpm、上限は`motor_max_rpm=469`由来の約1360rpm。
  30/35rpmはstick-slipで不採用。次は逆転側と、接地/拘束での温度・電流余裕確認。

## 2026-07-07 ゲイン調整セッション保存(5)

- 逆転代表点 -40/-500/-1400rpm を長時間保持で確認。
  全step`STEP_OK`、終了後safe-idle書き戻し済み。
- 直前1秒:
  - -40rpm: 平均 -42.39rpm、p-p 9.02rpm、角度誤差max 0.53°
  - -500rpm: 平均 -500.31rpm、p-p 1.90rpm、角度誤差max 0.62°
  - -1400rpm要求: cmd約 -1363rpm、実測平均 -1362.55rpm、p-p 2.26rpm、角度誤差max 0.70°
- 結論: 無負荷では正逆とも`|ωw|=40〜約1360rpm`で安定。次は接地/拘束状態での
  温度・電流余裕・低速stick-slip再評価。

## 2026-07-07 ゲイン調整セッション保存(6)

- 接地試験ができないため、`ωw`固定中に`θs`を動かす同時指令試験へ移行。
- `ωw=500rpm`、起動角から`θs=+10°`を実施。
  初回はstep内角度誤差6°ガードが意図せず働いたため、角度step用に12°へ緩和して再試験。
- 再試験結果: `STEP_OK`。角度誤差は約1.0秒で1°以内、final-halfでは
  wheel平均500.11rpm、p-p 9.91rpm、角度誤差max 0.77°、scale 0%、maxTemp 29°C。
- 判断: 無負荷では`ωw=500rpm`を維持しながら`θs=+10°`へ収束できる。
  次は`θs`往復(+10/-10/0)または`ωw=40/1200rpm`代表点で同じ角度step。

## 2026-07-07 ゲイン調整セッション保存(7)

- 目視切り分けしやすくするため、`ωw=500rpm`のまま`θs=+90°`を試験。
- `steer_min_rpm=2`ではログ上は約0.9秒で到達するが、終端で±2〜3°のリミットサイクルが出て
  安定判定timeout。`steer_min_rpm=0`では`STEP_OK`。
- `steer_min_rpm=0`試験のログではAMT角が約49.9°→138.5°へ約90°変化し、wheel平均500.01rpm、
  p-p 6.85rpm、角度誤差max 0.44°、scale 0%、maxTemp 30°C。
- ただしユーザー目視ではステア変化が見えなかった。ログ上のAMT角と物理ステア出力の対応が
  未確認。次は通電せず、ステア出力を手で動かしてAMT角が同じだけ変わるかを確認する。

## 2026-07-07 ゲイン調整セッション保存(8)

- `ωw=500rpm`を先に定常化し、その後`θs=base/+90/+180/+270/+0°`へ90°刻みでstepする試験を実施。
- step0〜3は全て`STEP_OK`。final-half wheel平均はほぼ500rpm、p-pは約5.8〜8.1rpm、
  角度誤差maxは0.62°以内。
- step4(+0°戻し)も`STEP_OK`だが、ユーザーが最終stepでホイールに触れたため外乱あり。
  p-p 93rpmは速度制御評価から除外する。
- 判断: ログ上は500rpm定常中に90°刻みの`θs`変更へ追従でき、ユーザー目視でも良さそう。
  AMT角ログと物理ステア出力は概ね一致している扱いで次へ進める。最終stepはホイール接触外乱あり。

## 2026-07-07 ゲイン調整セッション保存(9)

- 90°刻み同時指令を低速40rpmと高速1200rpmへ展開。
- 40rpmは全step完走し角度は概ね追従するが、wheel p-pが大きく、機構摩擦を超える瞬間の
  オーバーシュート/stick-slip境界。実用下限は40rpmではなく75rpmから扱う方針。
- 1200rpmは全step`STEP_OK`、scale 0%。定常化後のstep1〜4はwheel p-p約3.6rpm、
  角度誤差max 0.70°以内。maxTempは30→36°C。
- 結論: 無負荷単体ユニットでは、実用域`|ωw|>=75rpm`で`ωw, θs`指令制御は成立。

## 2026-07-07 中央CAN受信ログ準備

- 2個目のCANトランシーバをFDCAN1(PA11/PA12)へ接続する前提で、ファームに中央CAN初期化を追加。
- safe-idleのまま、FDCAN1受信フレームをVCPへ`CENTRAL_RX`表示。
- `0x101` DLC8を`SET_TARGET`としてlittle-endian int32 x2で仮decodeし、
  `SET_TARGET_RX steer=... wheel=...`を表示。まだ制御には接続していない。
- `docs/communication/COMMUNICATION_NAMING_AND_IDS.md`へSET_TARGET little-endian規約を追記。
- Debugビルドとflash/verify/reset完了。次はCANableから`0x101`を送ってG474 VCPで受信確認。

## 2026-07-07 中央CAN受信確認

- CANableはWindows上で`COM16`、G474 VCPは`COM15`として認識。
- CANable(SLCAN)から`S8`(1Mbps)、`O`後に`0x101` DLC8を送信。
  payload `90 5F 01 00 20 A1 07 00`。
- G474 VCPで以下を確認:
  - `CENTRAL_RX id=101 dlc=8 data=90 5f 1 0 20 a1 7 0`
  - `SET_TARGET_RX steer=90000 wheel=500000`
- 中央CAN受信経路は成立。次はenable/timeout付きで`SET_TARGET`を制御目標へ接続。

## 2026-07-20 ユニット基板 参照回路図の図面化(CircuitikZ + schemdraw SVG)

- `UNIT_BOARD_SCHEMATIC_REFERENCE.md` 3章の接続表を正として、6ブロックの参照回路図を作成。
  1. 電源チェーン(J101→LM66100(CE_N=VOUT明示)→PWR_5V→TLV1117LV33→3V3)
  2. CANブロック(TCAN1051V ピン1-8、ESD2CAN24、120Ω+SPDT終端、GH3パススルーx2、TXD/RXD方向矢印)
  3. MCU電源・デカップリング(VDD x4各100nF、VBAT、VDDA/VREF+島、C310バルク)
  4. HSE+NRST+BOOT0 / 5. 5V監視ADC(33k/22k+BAT54S) / 6. AMT22・デバッグ・ID DIP・LED
- 成果物:
  - `docs/electrical/figures/unit-board-circuitikz.tex`(article 1本に6図。ローカルにLaTeX環境が
    無いため未コンパイル。pdflatex互換のためtex内注記は英語)
  - `docs/electrical/figures/unit-board-block1.svg`〜`block6.svg`(schemdraw 0.23でレンダリング済み、
    日本語注記付き、テキストはパス化済みでフォント非依存)
- 未確定注記を図中に明記: C620側コネクタ(6章#1)、DIP型番(#2)、R601-604値(#3)、LM66100/TLV1117
  ピン番号(#4,#5)、水晶pad番号(#6)、DBG_TX/RX方向(#7)。
- 生成スクリプトはscratchpad(セッションtemp)の`gen_figs.py`。再生成が必要ならschemdrawで同様に可能。

## 2026-07-23 ユニット基板 回路図ブロック作成・AI監査セーブポイント

- KiCadの`hardware/unit-board/unit-board.kicad_sch`を親シートとして、電源入力/3.3V生成、
  5V監視、STM32G474最小回路、中央CAN、C620 CAN、AMT22/デバッグ/ID DIP/LEDの各ブロックを作成。
- 階層シートからモジュール基板PCBを作成する段階へ進む方針。ユニット基板を正本として整備し、
  オドメトリ基板など派生基板は用途別プロジェクトへ複製して不要ブロックを差し替える。
- AI監査で、5V監視ADCノードの未接続とAMT22 SPI配線の微小ギャップを修正。
- 2026-07-23の保存時点でKiCad CLIから回路図を読み込み可能。ERCは71件
  （Errors 52 / Warnings 19）で、まだPCB更新へ進める品質ではない。
- 未解決の重要項目:
  - 電源入力GH2のpin 1/2極性を要件（pin 1=PWR_5V、pin 2=GND）と一致させる。
  - 4pad水晶Y1を`Device:Crystal_GND24`相当へ変更し、信号pad 1/3、GND pad 2/4を正しく接続する。
  - 親子シート間で`PWR_5V`、`CAN_TX/RX`、`SPI3_MOSI/MISO`などの階層ラベル名を統一する。
  - PWR_FLAG、未使用ピンのNo Connect、電源ピン駆動元を整理してERCを収束させる。
  - J7を縦型`BM06B-GHS-TBT`へ、COMM/ERR LED色とD7/R14のvalueを部品表どおりに直す。
- 次の作業: 上記の重要項目を回路図へ反映し、ERC/BOM/netlistを再検証してからPCBレイアウトへ進む。

## 2026-07-26 (オドメトリ基板 ERC 0件収束)

- `hardware/odometry-board/Oddom board/`のKiCadプロジェクトを対象に、前セッションからの続きでERCを54件→0件（Errors 0 / Warnings 0）まで収束させた。
- 前セッション分（このセッション開始時点で未コミット）: ルートシート未使用MCUピン25本へNo-Connect追加、電源系PWR_FLAG追加（VIN/VDDA/VSSA系統3箇所）、BOOT0の無効な`hierarchical_label`を`label`へ修正、浮いた配線・GNDシンボル整理。`Oddom board/`にsym-lib-table/fp-lib-tableを追加しDifferentialSwerveライブラリ未認識警告を解消。CAN_interfaceシートはVCCへPWR_FLAG追加で0件化。ルートシートとCAN_interfaceシートはこの時点で0件。
- このセッション: 残り18件（AMT102_inputテンプレート、3輪分×6件）を解消。
  - `AMT102_input.kicad_sch`（3シートAMT102_input/1/2で共有するテンプレート）で、チャンネルA/Bを別々の74LVC2G17（2部品、各ゲートB=unit2のみ使用、電源unit3未配置）で受けていた構成を、承認済み方針どおり1部品3ユニット構成へ統合。
    - unit1（ゲートA、pin1/6）= 旧チャンネルA用チップの位置・配線をそのまま流用（座標が同一のため配線変更不要）。
    - unit2（ゲートB、pin3/4）= 既存のチャンネルB用ブロックをそのまま維持。
    - unit3（電源、pin2=GND/pin5=VCC）を新規配置し、GNDシンボルと`global_label "PWR_3.3V"`（ルートシートの3.3Vレールと同名。`ODOMETRY_BOARD_SCHEMATIC_REFERENCE.md`の電源表でバッファは3V3給電と確定済み）へ接続。
    - 各ユニットブロックの`instances`パスを3シート分（U3/U7/U9）に統一し、旧チャンネルA用の重複リファレンス（U5/U6/U8）を削除。GND新規シンボルの参照は`#PWR044`〜`046`。
  - `kicad-cli sch erc`で0 violations確認済み（`fresh_erc*.rpt`はスクラッチ確認用で削除済み、リポジトリには残していない）。
- 次の作業: PCBレイアウト（`Oddom board.kicad_pcb`）側へ配置配線を進める。まだ`hardware/odometry-board/Oddom board/`一式は未コミット（`git status`で確認要）。

## 2026-08-02 ESP32 Bluetooth→UART ベンチ受信機

- ESP32-C3 Super MiniのWi-Fi経路は切り上げ、通常ESP32（30ピン、CH340）へ
  DualSenseをBluetooth直結するベンチ構成へ変更。
- MCP2551中央CANベンチ配線は5V RXDレベルと物理層切り分けの手間から撤去し、
  ESP32↔NUCLEO間を3.3V UART 115200bps、固定長14byte+CRC8へ変更。
- 配線はESP GPIO17/TX→NUCLEO D0=PC5/RX、NUCLEO CN10-21=PA9/TX→
  ESP GPIO22/RX、GND共通。NUCLEOのUSBデバッグPA2/PA3は維持。
- `brltty-udev`停止とCH341ドライバ再ロード後、CH340を`/dev/ttyUSB0`で認識。
  ESP32-D0WD-V3へ安全ロック版を書き込み・verify・再起動まで成功。
- NUCLEO USART1のFIFO/overrun復帰を追加。ESP→NUCLEOは約690byte/s、
  NUCLEO→ESPはSTATUS 50frame/sで連続通信し、`tgt=1`、`fdbk=1`を確認。
- DualSenseをBluepad32で認識（VID 054c/PID 0ce6）。AMT現在位置（raw約3258）を
  0°としてFlash保存し、再起動後もゼロ点が維持されることを確認。
- 車輪浮上状態でOPTIONS arm + R1デッドマンを実動確認。約15rpm指令で車輪速度が
  14.6rpm付近へ追従し、操舵も目標付近へ追従する良好な挙動を確認。
- 安全停止中もR1を保持すると20msごとに再enableしていたため、NUCLEO側に
  「異常停止後はenable=0受信まで再arm禁止」のラッチを追加。ESP側の操舵指令も
  現在角との差を最大±90°へ制限した。
- 操作系をラジコン型へ変更。左スティックX=操舵（中央0°、端±90°。実機確認後に
  左右符号を反転）、右スティックY=正逆スロットル。速度上限は起動時500rpm、十字キー
  上下で250rpmずつ変更（250〜1300rpm、変更時に短く振動）。OPTIONS armとR1デッドマンは維持。
- ESP/NUCLEOともビルド・書き込み成功。現在は車輪浮上試験用として
  `DSD_MOTOR_ENABLE_ALLOWED=1`。
- 次: 新しい分離操作で左右・前後の符号と操作感を確認し、必要なら軸反転・最大速度・
  操舵範囲を調整する。

## 2026-08-04 AMT原点再校正

- ユーザー指定の機械位置を新しい0°として、AMT raw=331をSTM32 Flashへ保存。
- 校正ワンショット版で`save=1`、`zero=331`、sequence=3、CRC errorなしを確認。
- ワンショット設定を無効へ戻した通常版を再ビルド・書き込みし、再起動後も
  `zero=331`が保持され、現在角が359.824°（0°に対して-0.176°）付近であることを確認。
- ST-Link仮想ドライブはHEXが容量を超えたため、同内容のBIN（約11KB）で書き込んだ。

## 2026-08-07 ラジコン同期ログ・PCなし記録

- ESP32へ20Hz同期テレメトリを追加。ESP指令とNUCLEO返信を同じ行へ記録する。
  steer/wheelのtarget/actual/error、enable/unit_active、速度上限、UART bad/gap/txFailを含む。
- `capture_radio_telemetry.py`、`analyze_radio_telemetry.py`を追加し、CSV保存、定常/過渡の
  分離集計、R1停止時間、通信品質、target/actualグラフ、Markdownレポート生成を自動化。
- 車輪浮上状態の90秒ラジコンログ（20Hz、1801sample）を取得。
  - UART bad/gap/txFail=すべて0、enable指令1388sample中active成立1387sample。
  - 定常ステア絶対誤差p95=0.439°、max=1.170°。
  - 定常wheel絶対誤差p95=13.059rpm、相対p95=1.086%。
  - 急な左右切返しではsteer errorが最大90°（ESP側command clamp）へ達するが、保持後の
    定常追従は良好。直接角度指令のrate/profile整形が次の改善候補。
  - R1解除後の30rpm以下到達はmedian 75ms、最大750ms。最大値は解除直前約235rpmで、
    immediate disable後の惰性停止。通常停止の閉ループ減速と緊急disableの分離が候補。
- ユーザー指摘どおりUSB接続・浮上試験だけでは実走評価にならないため、ESP内蔵LittleFSへ
  PCなしで20Hz CSV保存する機能を追加。十字左で開始/停止、走行後USB接続時にPCから
  `D`コマンドを送って自動dumpする。
  録画中はUSB TEL出力を止め、Flashへ保存する。新規録画時は`/radio.csv`を上書き。
- `download_offline_log.py`を追加。USB再接続後の`D`送信、dump受信、自動解析に対応。
- LittleFS mount成功（`LittleFS=1`）、ESP↔NUCLEO UART返信正常、ビルド・ESP書き込み成功。
- PC USBを外した状態で録画し、再接続後に自動回収・解析するend-to-end試験が成立。
  96.09秒/1920sampleを回収し、UART bad/gap/txFail=0、定常steer誤差p95=0.264°・
  max=0.527°、定常wheel相対誤差p95=2.928%、R1停止median=25ms・max=350ms。
  この記録も車輪浮上の無負荷基準であり、接地性能の判定には使わない。
- 最新の内蔵ログ79.08秒/1581sampleも回収。UART bad/gap/txFail=0、定常steer誤差
  p95=0.364°・max=0.777°、定常wheel絶対誤差p95=24.129rpm（相対p95=5.539%）、
  R1停止median=75ms・max=1.300s。単輪の定常操舵と通信は3輪試験へ進める水準と判断した。
- 次: 3輪浮上状態で回転方向・ステア原点・指令mappingを確認し、成立後は250〜500rpm上限から
  接地試験へ進む。3輪同時動作時の電源・通信・停止ログを採り、profileと通常停止を調整する。

## 2026-09-12 中央基板・回路図リファレンス

- `hardware/central-board/reference-2026-09-12/central-board.kicad_sch`へ電源A/B1・安全D・監視E・拡張F/F1の4階層シートを追加し、既存Teensy/CAN1/2/3を含む9ページのKiCadネイティブPDFを出力した。成果物は`output/pdf/CENTRAL_BOARD_MODULAR_REFERENCE_2026-09-12.pdf`。
- 全追加シートはKiCad 10で開けることを確認し、PDFをレンダリングして概観を確認した。USB diode-ORは`+5V_SYS -> F101 -> D101 -> VIN_TEENSY`および`TEENSY_VUSB_PAD -> D102 -> VIN_TEENSY`のリファレンスとして反映した。
- これは組立・発注用ではない。最新ERCは420件で、拡張I/Oの実配線・安全フォトカプラのピン検証・TVS/eFuseの確定・全ERC解消が残る。
- 購入済みMatek `I2C-INA-BM`の情報に合わせて監視Eを更新した。外付けINA238/100Aシャント案は撤回し、外部モジュールのGH4を`GND/I2C0_SDA/I2C0_SCL/+5V_SYS`として描いた。Matek側I2C pull-upが3.3V安全である実測確認は通電前必須。
- 主入力はTPS259470の内蔵逆極性/逆流保護を使う方針へ整理し、SD-25B-5を5.00Vへ封印、UVLO/OVLO divider（732k/51.1k/221k、typ 4.43V/5.46V）、入力/出力bulk、FLT pull-up、USB OR用PMEG2010EAを回路図へ反映した。LTV-847Sは実pin mappingへ修正し、各使用入力を2.2k x2＋逆並列1N4148W、各出力10k pull-upとした。拡張全信号の100R、I2C 2.2k＋normally-open jumperも追加した。
- LTV-847Sは標準SOIC-16に適合しないため、仮footprintを削除した。購入リールとLite-On outlineからwide 2.54mm-pitch SMD用footprintを作成・実物照合するまでPCB配置不可。
- 中央基板は外部5V入力の旧案を停止し、`docs/electrical/CENTRAL_BOARD_REV1_CONSTITUTION.md`をRev.1最上位正本として追加した。24V+USB共存、基板上24V→5V Buck、24V優先ORing、TN686のMCU非依存E-stop、数chの汎用24Vローサイド出力、危険出力default OFF、終了条件、実装順を固定。既存`hardware/central-board/reference-2026-09-12/`とPDFはRev.1発注対象外。次は24V入力・Buck・USB ORingを部品と定数まで確定する。
- ただし根本ERCは544件のまま。現行reference生成形式のglobal labelが多数の未接続として報告されるため、次段階は発注前に各シートを本配線へ置換してERCを0へ収束すること。コイルTVSは実コンタクタのrelease waveformを測るまで未決定。

## 2026-09-12 中央基板 Rev.1 Buck選定

- Rev.1の24V→5V電源を基板内蔵へ確定。TI `LM76005RNPR`（60V入力、5A同期整流、内部補償）を採用し、400kHz・6.8µH・FB 100kΩ/24.9kΩ・5V印加時COUT実効180µF以上を初期定数とした。詳細は`docs/electrical/CENTRAL_BOARD_POWER_BLOCK_REV1.md`。
- 24V入力保護（XT30/Fuse/Pch MOS/TVS）、USBとの24V優先ORing、LiPo UVLOの責務、正式COUT型番は未決。次はBuck入力側の逆接保護とTVSを定数・部品まで決める。
## 2026-09-14 24V addressable LED CAN node Rev.A specification

- 演出/状態用24VテープLEDを独立CANノード化する仕様を`docs/electrical/LED_CAN_NODE_REQUIREMENTS.md`へ固定した。
- MCUはアクチュエータノードと同じ`STM32F303K8T6`、CANは`TCAN1051VDRQ1`、ローカル電源は`VIN_LED`(12〜24V)→`LMR51606XDDCR` 5V→`TLV76133DCYR` 3.3V。中央-ノード間は共通GND分電を前提に`COMM_A/B`のCAN 2線だけ。
- テープ方式はSPIではなくWS2811互換の5V・800kbps・1線アドレサブル方式。F303 timer+DMAでローカル波形を作り、`SN74AHCT1G125`で3.3V→5Vへ変換する。テープの物理LED数ではなく製品依存のpixel group数を扱う。
- テープ電流を小型制御基板へ無理に通さない。基板経由は5A連続/8A短時間の暫定上限、長尺/大電流は24Vをテープ現地へ直接注入する。起動/CAN timeout/E-stop broadcastでは装飾データをblankする。
- 次: この正本を元にA3人間レビュー用回路図（電源、F303/CAN、AHCTデータ出力、テープ電力注入）を作成し、選定する実テープの全白電流・pixel group長・コネクタ/ヒューズを確定する。
## 2026-09-14 (LED CAN node - selection-to-KiCad transfer chain created)

### やったこと

- ユーザー提示の「判断と機械転記を分離する」型に従い、LED CANノードについて要件書の次に`LED_CAN_NODE_PART_SELECTION.md`（データシート照合済み部品・停止条件）と`LED_CAN_NODE_KICAD_ENTRY_REFERENCE.md`（RefDes、固定ネット名、1ピン1ネット、DNP/STOP、目視レビュー）を追加した。
- F303K/TCAN1051/TLV761/LMR51606/AHCTの回路図転記対象を固定し、特に`PA12 -> TCAN TXD pin1`、`TCAN RXD pin4 -> PA11`、TCAN VCC=5V/VIO=3.3V/S=GND、AHCTのOE pull-upによるreset時データ無効を接続表に明記した。
- 24V WS2811互換テープ出力は`PA6 (TIM3_CH1) -> SN74AHCT1G125 -> 33R -> LED_DATA_5V`として固定。CAN timeout/E-stopでbufferを無効化する安全動作を維持した。
- `ARCHITECTURE_DECISIONS.md`の中央4pin CAN拡張ポート記述へ、自己給電アクチュエータ/LEDノードには5V/GNDを用いず`COMM_A/B` 2線だけを使う例外を追記し、ハーネス要件の矛盾を除去した。
- ユーザー提示のテープ仕様PDFを全8ページ確認。対象は24V・WS2811 IC RGB・2m・630 LED packages/m（計1260 packages）、3線`+24V/Data/GND`、データ矢印方向厳守、追加電源注入目安5mであることを確認した。2mなら始端1点の注入でよい。
- PDFはW/m/最大電流を明示していないため、テープ電流を制御PCBへ通す案を撤回。24V/GNDは外部5A fuseからテープへ直結し、基板はGH2経由の5VデータとGND referenceだけを外部adapter harnessへ出す。これにより基板パターン/コネクタの大電流推測を排除した。
- 電源/ESDのSTOPを追加解消: node electronics用逆接は`B160S1F-7`(60V/1A)、入力TVSは`SMBJ33A`(33V standoff/53.3V clamp)、Buck L101は`SRN6045TA-330M`(33uH/1.8A Irms/2.5A Isat)、テープData ESDは`PESD5V0V1BA-Q`(5V/11pF/SOD-323)に固定。UVLO分圧だけはDNPのままEN直結で開始する。

### 現在の状態

- MCU/CAN/降圧/LDO/LEDデータ出力は、推測なしでKiCadへ1部品・1ブロックずつ転記できる。
- `LED-01`（実テープのpixel group、全白電流、長さ）、`LED-02`（データESD）、`LED-03`（L101実装部品/UVLO確認）、`LED-04`（CAN終端位置）はSTOP扱い。J101/J401、テープ電源ヒューズ、逆接MOSFET/TVSを発注図へ入れる判断はまだ行わない。

### 次の作業

1. 実際に使用する24Vテープの型番・長さ・W/m（または最大A）を確定し、LED-01を閉じる。
2. J401/fuse/TVS/reverse MOSFET/L101の正式MPNとfootprintを部品選定書へ追加し、STOPを解消する。
3. 接続表を機械転記してKiCad ERC 0、netlist差分0、Section 7の人手レビュー完了後に人間レビューPDFを生成する。
## 2026-09-14 (LED CAN node - human schematic PDF / transfer-audit flow)

### やったこと

- 指定された7段階フローでLED CANノードを再監査した。要件書、部品選定書、KiCad転記表、提供されたテープマニュアルPDFを突き合わせ、2m/630 packages/m・24V WS2811・3線入力・5mごとの電源追加という根拠を回路図の外部ハーネス条件へ反映した。
- 文書間の矛盾を訂正: 旧「基板上の5A tape power pass-through」表現を撤回し、テープ24V/GNDは外部5A fuseからテープ直結、基板は外部1A fuseのlogic tapとJ401のData/GND referenceだけを担当する構成へ統一した。
- KiCad 10標準ライブラリを実ディスク照合。`STM32F303K8Tx`、`TLV76133DCY`、`74AHCT1G125`、GH connector、SOD-123F/SMB/SOD-323、SRN6045TA footprintは存在する。一方`LMR51606XDDCR`、`TCAN1051VDRQ1`、`ESD2CAN24DBZRQ1` symbolは標準に無いため`DifferentialSwerve`自作symbol必須として転記表に明記した。
- `output/pdf/LED_CAN_NODE_REV_A_HUMAN_SCHEMATIC_2026-09-14.pdf`を生成。A3横4ページ(S01電源、S02 F303最小回路、S03 CAN/LED Data、S04 harness/release checklist)をPyMuPDFでPNG化して全ページ目視し、配線ラベルがブロック内の文字に重なった初回出力を修正して再生成した。

### 現在の状態

- PDFとKiCad転記表は同じRefDes/net/pinを使う。PDFは人間レビュー用であり、KiCad発注回路図ではない。
- 残る未確定はLED-01（実テープの全白電流/pixel group数）、LED-03（UVLO dividerはDNP、EN直結で初期実装）、LED-04（CAN物理末端/終端実装）。未確定を推測してPDF/表へ埋めていない。

### 次の作業

1. `LED_CAN_NODE_KICAD_ENTRY_REFERENCE.md`を1ブロックずつKiCadへ機械転記し、各ブロックでERC/netlist diffを行う。
2. 実テープの全白電流を測り、5A fuseとbrightness ceilingを確定する。
3. CANの物理末端を決め、R301/SW301の実装状態を確定してからPCB設計へ進む。

## 2026-09-23 (中央基板: 未配線の階層シンボル配置プロジェクト作成)

### やったこと

- ユーザー指定「schematicは部品を置くだけ、配線不要」「階層化」を実施。低レイヤー作業をサブエージェントへ分担し、rootが仕様整理と最終目視を担当。
- 新規hardware/central-board-placement/central-board-placement.kicad_proを作成。トップ＋7子シート（電源、Teensy/分配、CAN1/2/3、安全、外部I/O）、169部品/172symbol unit。少部品4頁A3、多部品3頁A2。
- 最新中央仕様の外部5V/eFuse、GH3 CAN、中央コイルdriver、Matek端子、Teensy一体48padを反映。未確定部品はREVIEW/footprint空欄、クランプ等方式未確定は注記として残す。
- 旧参考eFuseシンボルの誤pin番号を検出し、正本の10pin対応で新規symbol作成。Teensy48pinを専用footprintの全padと照合。Q401は標準MOSFET図形。LTV847は4unitすべて配置。
- 初回の機械的ページ分割を目視で改善し、同じ機能を同一頁へ集約。独立検査でSW211のunit0部品欠落を検出・修正。

### 現在の状態

- 配線/ラベル/NC/電源シンボルなし。KiCad SVG/netlist出力成功、169部品と一覧一致、重複ref-unitなし、共有接続netなし、footprint指定は全件実在。
- ERCは意図された未接続464/未駆動24のみ。off-grid/library mismatchなし。完成回路・製造可の判定ではない。
- 全8頁のSVG→PNGを目視確認。検査output/kicad-check/central-placement/、独立監査independent-review.md PASS。
- 既存中央プロジェクトの19ファイルは作業前後SHA256一致、PCB変更なし。
- 生成元tools/kicad/generate-central-placement.pyとcentral-placement-parts.json、Teensy別照合central-teensy-pinmap.json。ユーザーの手編集後は再生成で上書きしない。

### 次の作業

- 新規プロジェクトをKiCadで開き、各子シートへユーザーが配線する。未確定値・コネクタ・footprintを順次確定し、階層pin/電源/NCはその段階で追加。
- 配線後にERCと正本接続表を照合する。V1 ODOMは本日CAN実機10/10成功、明日はIMU→ジャンパ→エンコーダの順（詳細firmware/PROGRESS.md）。

## 2026-09-26 (中央基板: USB単独でCAN・ノード1基給電)

### やったこと

- ユーザー要望「USB接続だけでCAN試験、1モジュール分の電源分配もしたい」を受け、USB→`+5V_SYS`給電を追加設計。
- 以前の構成(D102でVUSB→Teensy VINのみ)では、USBだけだとTeensyは起動するがCANトランシーバ(VCC=`+5V_SYS`)と枝5Vは無電源でCAN不可だった。
- 第2 eFuse `U102 TPS259470ARPWR`(auto-retry)をTeensy VUSB→`+5V_SYS`に追加。TPS25947 DS(SLVSFC9C)照合で`RILM=3.32kΩ`→ILIM 0.85/1.007/1.15A、UVLO分圧232k/100k(3.98V)。
- 外部5V優先は`+5V_RAW`→100k/37.4k→U102 OVLO(rising 4.41V/falling 4.00V、5.46V時1.49V≤推奨1.5V)。両eFuseのtrue RCBで逆流なし。D102は切替時のTeensy保持用に残す。FLT→`PWR_USB_FAULT_N`→Teensy pin 9(提案)。
- 更新: `ARCHITECTURE_DECISIONS.md`、`CENTRAL_BOARD_REV1_KICAD_ENTRY_REFERENCE.md`(3.1接続表、根拠、6章、7章#18〜20、8.1 ASCII)、`CENTRAL_BOARD_SCHEMATIC_REFERENCE.md` B2、`CENTRAL_BOARD_REQUIREMENTS.md`、`CENTRAL_BOARD_REV1_CONSTITUTION.md`。

### 現在の状態

- ドキュメントのみ更新。`hardware/central-board-placement`のS02AへのU102/R107〜R112/C106〜C108/TP106追加は未実施(ユーザー手編集中のため)。

### 次の作業

- S02AへU102周りのシンボルを追加して配線。
- Teensy 4.1のUSB→VUSB経路の電流上限をPJRC回路図で確認、`TPS259470ARPWR`の在庫確認。
- 実機でUSB単独時の電流(Teensy+CAN x3+ユニット1基)と`+5V_SYS`電圧(TCAN1051 VCC≥4.5V)を実測。

## 2026-09-26 (中央基板: GPIO電源の3.3V/5V列切替)

- ユーザー確定: GPIOコネクタの電源ピンだけを、列全体でJP505(2.54mm 1x3ヘッダ+ショートピン、出荷時1-2=3.3V)により`+3V3_TEENSY`/`+5V_EXP`切替。新ネット`VCC_GPIO_EXT`。IOは3.3Vのまま(レベル変換なし、ADC維持)。I2C/SPIの電源ピンは3.3V固定。
- はんだジャンパではなくヘッダにしたのは、3.3V/5Vの同時短絡を構造上防ぐため。
- 更新: `ARCHITECTURE_DECISIONS.md`、`CENTRAL_BOARD_REV1_KICAD_ENTRY_REFERENCE.md`(J507、S05切替節、footprint表、ネット表)、`SCHEMATIC_DESIGN_OPEN_ITEMS.md` CTR-22。
- 次: S05へJP505を追加(KiCad未反映)。

## 2026-09-29 (中央基板 central-board: 階層ラベル化・ERC 0件)

### やったこと

- `hardware/central-board/central-board`の全子シートのグローバルラベルを階層ラベル化し、ルートにシートピン＋ローカルラベルのスタブを追加。ルートのグローバルラベルもローカルラベル化。1シート内でしか使わない名前(+5V_RAW/+5V_UNITx等)はローカルラベルにした。
- 実バグ修正: CAN2/CAN3シートがCAN1シートのコピーで`CAN1_RX/TX`グローバルラベルのままだったため、3基のTCAN1051 RXD/TXDがTeensy CAN1ピンに短絡していた。各シートを`CAN2_*`/`CAN3_*`へ(ピン割当は`TEENSY41_CENTRAL_PIN_ASSIGNMENT.md`と一致)。
- 実バグ修正: CANシートの電源ラベルが`5V_SYS`(+なし)で`+5V_SYS`と別ネットだった→統合。TCAN1051V VIO(U311〜U313 pin5)がデカップリングCのみで未接続だった→`+3V3_TEENSY`へ接続(KICAD_ENTRY_REFERENCE 3.x「VIOをNC/5Vにしない」)。
- Teensy 3.3Vピンがpassiveのため`+3V3_TEENSY`に`#FLG0905` PWR_FLAGを電源シートに追加。CAN2/CAN3/IOのシート枠を1.27mmグリッドに補正。
- プロジェクトローカル`sym-lib-table`/`fp-lib-table`を追加(DifferentialSwerve=`hardware/lib`、CentralPlacement=`hardware/central-board-placement`)。

### 現在の状態

- ERC 0件(Errors 0/Warnings 0)。修正前後のnetlist差分は上記の意図した変更のみ。DRC未実施。

### 次の作業

- KiCad GUIで開き直してシートピン/スタブの見た目を整える(自動配置のため位置は機械的)。
- PCBへ回路図から更新し、DRCへ。

## 2026-09-29 (中央基板 central-board: PCB初期整理)

- ユーザーがGUIで「回路図からPCB更新」後、`central-board.kicad_pcb`に暫定外形100x80mm(Edge.Cuts、原点(100,100))と四隅M3穴H1〜H4(`MountingHole_3.2mm_M3` NPTH、穴中心4mm、board-only)を追加(`CENTRAL_BOARD_SCHEMATIC_REFERENCE.md`の暫定値)。
- 1点に積み重なっていた142 footprintを外形の右側へRefDes百の位(シート)ごとに整列退避→silk系210件が解消。
- DRC(schematic parity付き): 残りは未配線297件(配置・配線待ち)と`missing_footprint` 10件(SW211/C101/C104/J102/F401/F402/J401/J402/X401/X402、すべて型番未確定部品)。
- 要確認: J403にJST XH footprintが割当済みだが要件書は未確定(提案Molex 43650-0200)。JS102011SAQN自作footprintは図面照合未。

## 2026-10-04 中央基板: 電源の読み方整理コピー・静的レビュー

- 現行 hardware/central-board/central-board を別コピーとして整理。元回路図7枚・project・PCB計9ファイルはSHA256一致、元設計への変更なし。調査開始時Gitクリーン。
- 成果物: C:\Users\posak\Documents\Codex\2026-10-04\task\central-review\central-board-review.pdf（説明4頁＋実回路図7頁）、central-board-review-package.zip、readable/central-board.kicad_pro。
- トップのI/O階層枠・ピン間隔を整理、電源経路/枝/安全回路説明追加、I/O注記の枠外表示を修正。電気的変更0。
- KiCad 10.0.6 ERC前後0。152部品/128ネット/445ピンの接続差分0、部品値/footprint一致。DRC前後同一（日時のみ異なる）: 一般75、未配線304、missing footprint7。製造未完了。
- 要確認: 外部5V存在時のU101停止でUSBへ切替しない条件、D102直通分を含むUSB総電流、U102 OVLO分圧の抵抗誤差込み1.5V推奨上限余裕。現行仕様のまま保留。TI/PJRC公式資料を確認。
- 指定memory_summary.mdは.codexと対象repoで見つからず。.agentsなし、既存.claude/skills/kicad-checkに従った。
- 次: 故障時のUSB継続方針、USB供給元とノードの消費/突入電流、外部5Vの最大条件を確認して電気的修正を検討。元PCBは配置配線・部品確定待ち。
- Libraryは現在の公式helperからprepare_uploadsを利用できず保存不可。Library ID発行なし。ローカル成果物は完成。

### 2026-10-04 追記: 成果物Library保存完了

- 追加指示で正式な直接ファイル保存機能を確認し、PDF/ZIPのLibrary保存に成功。先のhelper経由prepare_uploads利用不能という記録はその経路のみ。
- PDF: libfile_16b9836043f081919879218cbc9b707c / ZIP: libfile_df0ceb676d10819189bdf43978385794。
- ローカルファイルへのxattrs付与はWindows Pythonのos.setxattr未対応で失敗。保存結果とIDは作業先library-save-results.jsonに記録。Library保存成功は確認済み。
- 追加の電気的変更なし。3疑義の接続根拠とOVLO公差計算を再確認。

### 2026-10-04 追記: USB診断専用化の設計提案（未実装）

- ユーザーの「セオリー通り」方針に対し、USBはTeensy/診断、外部ノードは外部電源、故障側へUSB再給電しない保守的案を資料化。回路・部品値の変更はまだ行わない。
- 追加PDF: C:\Users\posak\Documents\Codex\2026-10-04\task\central-review\proposal-2026-10-04\usb-diagnostic-power-proposal.pdf（4頁目視確認）。Library保存成功: libfile_2398af09e0548191a38bd6a2b9e251ed。
- 提案はU102 OUTの負荷5Vからの分離、D102をUSB保護後へ、外部I/O用3.3Vと信号境界分離、U402 OE/電源正常監視/再許可保持。最小案はUSB CANなし、必要時に対象バスだけ別診断5Vを設計。
- 実型番はU101 TPS259470LRPWR/U102 TPS259470ARPWR。pin3はAUXOFF、pin4 FLTでPGなし。FLTはUV/OVを全て通知せず、AUXOFFは負荷故障で解除しない。電源正常判定に代用不可（TI表確認）。
- VIN–VUSBパッド切断は正本文書に記載済み、原本KiCadシートに明示注記なし。現物未確認。Teensy 3.3Vから外部端子へ給電する現接続にも対処が必要。
- U402 OE現GND直結、外部NC接点復帰時にMOTOR_PWR_ENがHならコイル再励磁可能。arm_controllerは判定コアのみでGPIO/USB統合未実装。実機安全保証としない。
- 既存整理コピー・PDF・ZIPの14ファイルをハッシュ比較して保全。追加質問はUSB単独でCAN診断が必要か、およびUSB供給元/ケーブル/外部電源の現物仕様。電流・電圧・OFF時漏れ・再始動は後の検証項目。

### 2026-10-04 USB給電の検討条件を更新（設計変更なし）
- ユーザー指定を中央基板＋現行駆動基板最大2枚＋小型センサーへ更新。モーター/ESCの電力は別系統。以前のTeensyのみUSB給電案は未採用の旧案であり、今回の条件に置き換える。
- unit-board-v2の実ルートからネットリストを出力し、STM32G474、TCAN1051×2、LM66100、TLV761、およびJ1 5V/J4-J5 CAN H-L-GNDを確認。
- 典型値ベース概算：中央約190mA、駆動1枚約80mA、2枚時合計約350mA。AMT22、Matek、汎用センサー、MCU周辺機能増分は別。保証最大ではない。USBポートの500/900mAは仮定せず、給電条件・ピーク・電圧降下は未確定。
- D102のU102電流制限バイパス、U102のmin約0.85A、非常停止復帰時の再始動防止は引き続き設計検討事項。配線・部品値・元設計・整理版は変更せず、整理版等14ファイルのハッシュ一致を確認。
- 新資料: C:\Users\posak\Documents\Codex\2026-10-04\task\central-review\usb-two-drive-budget\usb-two-drive-budget.pdf （3ページ、全ページ画像確認済み）
- Library保存成功: libfile_868cf03e2f108191b25b74b263caffb7。ローカル属性同期はWindowsのos.setxattr非対応で不可（Library保存とは独立）。

## 2026-10-21 (中央基板の製作再開・保存データ確認)

- ユーザーの製作再開意向を受け、10/18の部品割当・配布シンボル優先方針と現行KiCadを確認。既存の未コミット編集を保持し、回路/PCBは変更していない。
- KiCad 10.0.6で現保存データを再検査: ERC 0、DRC 75（基板端クリアランス8、シルク対銅箔30、シルク重なり37）、未配線319、Footprint errors 0。10/18記録と同じ件数。
- 証跡: output/kicad-check/central-resume-2026-10-21/（ERC/DRCレポート・現行回路図PDF）。
- 次: 基板外形/取付条件とコネクタの引出し方向を確認して本配置、電源・CAN・安全帰路から配線、シルク整理とDRC再確認。F401/F402保護協調、J102線材、USB経路/電源条件、再アームの既存残件は未解消。

## 2026-10-21 (駆動・ODOM V2 発注前レビュー)

- 現行hardware/unit-board-v2およびhardware/odometry-board-v2をKiCad 10.0.6で再検査。ERCは駆動0 error/2 warning、ODOM 0/4。zone refill・schematic parity付きDRCは駆動0 error/8 warning、ODOM 2/8、両方未配線0。parity指摘は10/7。
- XML全pin→PCB pad照合は駆動228/ODOM244 pinで機能ネット不一致0。ODOM U3/U7/U9のpin5=3.3V/pin2=GNDはPCBまで修正済み。旧READMEのPCB未反映という記述は現状と異なる。
- 発注保留: ODOM U3/U7の最寄り3.3V用100nF padがVCCから18.47/15.28mm（局所デカップリング不足、TI推奨照合）、J8固定padの基板端0.225mm対規則0.5mm×2、ODOM J8上挿しBM03Bと横挿し要件の不一致。両基板の必須TPなし、SWDケーブル機構照合未了、SamacSys参照不備、駆動J8/ODOM J8のDNP属性不一致も残る。
- ODOMの無効シルク検査を別コピーのみで有効化し、J6/J7の基板端シルク切れ4件を検出。GND孤立島1件も残る。個別DRC除外は両基板空。
- 既存製造packageと現回路図/PCB/proはhash一致。両ZIPのNOT_RELEASEDを継続し、新規発注用ZIPは生成せず。J6逆順、33k/22k、C620外部両端終端、ODOM A/5V/B/GNDは既決仕様として維持。
- 証跡と詳細: output/kicad-check/preorder-v2-2026-10-21/REVIEW.md。対象設計18ファイルは監査前後SHA256一致。回路図/PCB変更なし。ODOM新規画像化は環境不足で未完了、現物機構/動作/熱と製造先条件は未確認。
- 次: ODOM入力buffer各ICの直近100nF、CAN connector方向/離隔、共通TPとSWD機械適合、ライブラリ/実装属性・シルクを解消して再検査し、凍結版から製造データを再出力する。PCB配置配線は既存のユーザー担当方針を維持。
- 追記: 作業出力フォルダ内にresvg-pyを導入して画像化を復旧。両基板の現行F.Cu/F.Silkscreen/Edge.Cuts合成PNGを目視済み（上記ODOM画像化未完了を更新）。裏面/内層/実寸嵌合の目視を含めた製造承認ではない。
- Claude Code読み取り専用独立レビュー完了、tool denial 0。上挿し/DNP/旧資料のRefDes誤りを独立確認。全文は同監査フォルダclaude-review.txt。局所C配置はCodexが別途pad距離とTI推奨で検証し、U3/U7の残件を維持。


## 2026-10-21 (中央5V分配の追加・上挿し化)

- ユーザー指定で電源分配を1枝追加、既存J201〜J204と追加J207を上挿しBM02B-GHS-TBTへ変更。F207/R207/D207の独立保護・給電LED、専用+5V_AUX出力。CAN/I/O・他基板は保持。
- 回路図/PCBへ反映。追加4部品はx=335mmへ仮配置。電源図をA2へ拡大し、追加枝を右側に配置。標準由来フットプリントの固定ランドは番号なし。JST一次資料照合、電源PDF目視済み。
- 検証: 既存128ネットの既存ピン集合不変、UUID重複なし、ERC0、回路図等価性0、DRC75、未配線325（変更前319）。証跡/バックアップ: output/kicad-check/central-power-extension-2026-10-21/。
- 次: GUIで外部変更を再読み込みし、新ランドで本配置/配線。追加負荷の用途と電流を確認し、主入力/USB給電予算へ反映。既存USB/ヒューズ保護協調の残件は継続。


## 2026-10-21 (中央CAN終端スイッチ上操作化)

- ユーザー指定でSW311/SW312/SW313を上操作のC&K JS102011SCQNへ変更。メーカーJS資料I-55を代理店保管版で確認し、1×2.5mm推奨ランドのCentralPartsフットプリントを追加。既存配布SPDT図形のピン配置/属性は維持。SW211上押しタクトは変更なし。
- 回路図/PCBに反映。全130ネットのピン集合不変、対象外オブジェクト保全、UUID重複なし。ERC0、回路図等価性0、DRC32（交換前75）、未配線325。メーカー図と新ランドを目視照合。
- 証跡/バックアップ: output/kicad-check/central-top-switch-2026-10-21/。詳細: docs/electrical/CENTRAL_TOP_SWITCH_2026-10-21.md。
- 次: GUI再読み込み、本配置/配線時に操作空間とTERM ON/OFF表示を照合。縦型3Dモデルは未追加で、旧横型モデルは流用していない。


## 2026-10-21 (SPI/XH上挿し・Teensy3D/全48pin・VUSB1穴)

- ユーザー指定: SPI J506を上挿しGH7、安全系J401をB4B-XH-A、J402/J403をB2B-XH-Aへ変更。J102は固定穴なしの1穴（ドリル0.85mm/ランド1.85mm）。電気接続維持。
- Teensyのかさ上げと全48pin引出しを実装。Sullins PPPC241LFBN-RC×2＋Teensy側68000-224HLF×2を組立BOMへ記録。J217/J218（同雄ヘッダー×2）を追加。旧NC8本もRAWとして引出し、用途は予約。追加ヘッダーはPCB右側仮配置。
- XenGi/teensy.prettyのTeensy4.1 STEPとMITライセンスを取込み、48pin位置を照合。KiCad標準ソケット/雄ヘッダーモデルと組合せ、斜視/側面の実レンダリングを目視確認。公式製造モデルではなく現物リビジョン/裏面追加部品の適合確認は残る。
- J210を派生フットプリントへ変更。穴1.02mm、ソケット2列のcourtyard、直下は暫定5mm以下＋現物最小1mm余裕条件へ更新。旧全面禁止注記を関連正本で更新。
- この依頼開始時保存版はユーザー配置更新によりDRC236/未配線325。変更後ERC0/等価性0/DRC232/未配線373。既存130ネットの元ピン集合維持、全48pin照合、対象外PCBオブジェクト保全、148モデル参照実在、UUID重複なし。
- 正本: docs/electrical/CENTRAL_SPI_TEENSY_MECHANICS_2026-10-21.md。証跡/バックアップ: output/kicad-check/central-spi-teensy-2026-10-21/。次: GUI再読み込み、ヘッダー本配置/配線、現物高さ/サービス空間照合、既存DRC対応。

## 2026-10-21 (回生抵抗2Ω・100W候補の資料確認)

- ユーザーの候補2Ω・100Wについて電源分配、CTR-24、走行記録、回生計測ゲートを確認。6S満充電25.2Vで抵抗ON中12.6A/317.52W（理想計算）。100W表記のみでは短時間過負荷・繰返し吸収の適否を確定できない。
- 現在の状態: 回生chopper方式/閾値、停止時energy、抵抗型番とpulse/放熱条件は未確定。2Ω・100Wの採用決定、回路/PCB変更、購入はしていない。
- 次: 候補抵抗のメーカー資料と取付放熱条件を確認し、C620側busの回生peak・停止energyを測定して抵抗/chopper要件を決める。

## 2026-10-21 (中央発注目標の前倒し・LED基板の相談)

- ユーザー意向: 中央基板を明後日（2026-10-23）には発注できる状態へ進めたい。従来10/31の全体発注目標に対する中央の前倒し目標で、製造データ承認・注文実行ではない。
- テープライト基板の難易度を相談。既存正本ではF303/CAN、24V→5V→3.3V、5Vデータ出力の仕様・部品・接続表あり。現行使用構成は1m×2/データ1系統、テープ大電流は外部ハーネス。LED KiCad作成・今回の同時発注はまだ依頼されていない。
- 次: 中央配置配線/DRCを優先。LEDを着手する場合は既存転記表から進め、実テープの全白電流・給電構成・データ区画数を照合する。

## 2026-10-21 (駆動・ODOM V2 発注前修正／各1枚BOM)

- ユーザーの「修正できるならして」「BOMを作成、DigiKey在庫品優先、各1枚分、R/Cは多め」依頼に基づきV2の回路図・PCBへ反映。変更前18設計ファイル等はoutput/kicad-check/v2-fix-2026-10-21/before/へ保全。中央基板・V1・ファーム・旧製造ZIPは変更なし。
- ODOM U3/U7/U9直近の裏面へC29/C30/C31=100nF追加、短いpin5–pin2帰路。J8を既決の横挿しSM03B-GHS-TBへ交換し下辺方向へ配置、H/L最終枝を再配線、基板端違反解消。駆動SWD J8とODOM CAN J8のDNPを解除。
- 裏面露出1.5mm・pasteなしTPを駆動20点/ODOM30点追加。回路図へ階層別測定点凡例を追加し全instance照合。TP台帳・全点番号付き裏面配置図を作成。GNDクリップにはUART J9-1ヘッダも使用できる。
- SamacSysのシンボル/footprintをプロジェクトローカル化。既存銅箔を保持する派生ランドを登録。U7は標準形状へ（6pad位置最大1nmの丸め差、寸法/形状一致）。旧名重複の機械穴・ロゴをboard-onlyとして整理。孤立GND島を除去、シルク検査を有効化して全違反解消。大型裏面説明/一部ロゴをFabへ移して測定点の場所を確保。
- 最終KiCad 10.0.6: 両基板ERC 0、DRC 0、未配線0、schematic parity 0。zone再充填保存後・全severityで確認、個別除外は空。独立XML照合は駆動248pin/ODOM278pinのpad-net不一致0、元信号接続集合不変（旧J8の機械pin4/5は除去対象）。全11回路図頁・基板F/B画像を目視。git diff --check 0。セマンティック監査とハッシュは同フォルダsemantic-audit.json。
- BOM: 購入部品126個→38型番、Excel2シート＋在庫品33型番のDigiKey取込CSV。100nF/0Ω/1kΩは100個、他R/Cは25～50個中心。ICの予備は積み増さず必要数。GH3はユーザー現物確認15個、今回5個で購入0・残10個。GH2（必要2個）/XH4（必要3個）はDigiKey欠品、両MCUとともに手持ち確認枠として発注CSVから除外。前回BOMの提案数を現在庫と仮定しない。
- 在庫優先の調達代替: 10k/33k/22k/100Ωは同定格0603 1% 0.1WのPanasonic ERJ候補、C12は10nF/50V/5%/NP0/0603のTDK C1608NP01H103J080AA。メーカー一次資料で照合。旧良品残品も使用可、抵抗値/ファームは不変。UART候補Harwin M20-9990345もメーカー仕様照合。
- Excel: outputs/v2-one-each-bom-2026-10-21/V2_駆動1枚_ODOM1枚_BOM.xlsx。CSV等: output/procurement/v2-one-each-2026-10-21/。購入数38行の式を独立期待値と照合、プレビュー目視済み。残品入力で再計算できる。CSVは生成時点の固定値。
- Claude Code読み取り専用の旧BOM照合・変更後独立レビュー完了、tool denial 0。追加C/CAN/TP/BOM対応に新たな電気的不具合の指摘なし。残存していた絶対3Dパス5参照を除去し記録（3Dモデルの新規作成ではない）。
- 記録正本: docs/electrical/UNIT_ODOMETRY_V2_PREORDER_FIX_2026-10-21.md、監査要約output/kicad-check/v2-fix-2026-10-21/RESULT.md。README・V2要件・決定表・索引を更新。
- 次: SWDケーブル/アダプタの現物嵌合、裏面Cの高さ/取付板/スペーサ干渉、GH2/XH4/MCU残品数を確認。凍結版から新Gerber/PTH/NPTH/両面pasteを再出力して再閲覧する（今回は製造ZIP未発行、発注未実施）。実機の電源/発振/熱/ノイズ/CAN検証は別工程。


## 2026-10-22 (LED CANノードのKiCadベース作成)

- ユーザーのたたき台依頼に基づきhardware/led-can-node/led-can-node.kicad_proを新規作成。F303K8T6、電源/MCU/CAN/LED出力の4機能＋トップ、61部品の接続済み回路図、4層PCBの機能別仮配置、BOM-starter.csv。既存中央KiCadは今回変更していない。
- ST DS9866/TI LMR51606/AHCT/Nexperia MMBT3904を照合。PA7への5Vプルアップ直結をNPN経由へ訂正し、PA7 HIGH=許可・reset時無効。CANは最新GH3、SWDはVTref付きCortex10pin＋別UART。PA0/PA1 ADCとPB0 FAULT LEDは未実装/NC、UVLOオプションは省略。入力MLCCは100V要求、5V出力22uFは25V要求としMPN/DC-biasは未確定。
- ローカルClaude Proへ文書の独立読取レビュー1回（session a3bcd286-a441-4a41-a089-2e2d6047a393、拒否なし）。指摘を検証し、AHCTが3.3V HIGHを受けられないという主張は不採用。修正根拠はST PA7がTTaで5V tolerantでない点。証跡independent-review.md。
- 検証: ERC0、回路図/PCB等価性0、175ピン（NC13）と全PCB端子を接続表へ照合。54モデル参照実在、UUID重複なし。PDF5ページを全ページ目視して枠外注記/文字重なりを改善。
- 現在: 外形なし/配線なし/ゾーンなし。DRCは外形未定1件、未配線127件。製造用ではなく配置配線へ進めるベース。発光パターン/Flash保存ファームも未実装。
- 正本: docs/electrical/LED_CAN_NODE_STARTER_2026-10-22.md。検査資料/PDF: output/kicad-check/led-base-2026-10-21/（作業開始日基準のフォルダ名）。次: 外形/取付けとコネクタ位置を決め、本配置/配線、MLCC正式MPNと実テープ電流/給電/終端を確認。


## 2026-10-22 (中央CAN固定終端・1ポート化)

- ユーザー指定により中央をCAN1/2/3の物理端点に固定。SW311/SW312/SW313を廃止し、R311/R312/R313を各CAN_H–CAN_Lへ直結。J312/J314/J316を削除し、CAN1=J313、CAN2=J311、CAN3=J315を残す。旧縦型スイッチ決定を更新。下流ノード/LED基板は変更なし。
- 回路図3枚とPCBへ反映。154→148部品。他のPCBオブジェクト/配置を構文照合で保全。削除分を除くネット集合一致、各120Ωの両端をTCAN pin6/7と照合、UUID重複なし。CAN3ページを目視確認。
- ERC0、回路図/PCB等価性0。直前保存版DRC312/未配線358→DRC312/未配線355。以前の配置版ではなく今回開始時の保存データで比較。
- 証跡/バックアップ: output/kicad-check/central-fixed-can-2026-10-22/。正本: docs/electrical/CENTRAL_FIXED_CAN_ENDPOINTS_2026-10-22.md。次: GUI再読み込み、空いた領域の配置整理、配線/既存DRC対応。

## 2026-10-22 J501 / CAN2上挿し化

- ユーザー指定: Matek 5V専用J501を残し、GH4 `BM04B-GHS-TBT` 上挿し型へ変更。CAN2のJ311もGH3 `BM03B-GHS-TBT` 上挿し型へ変更。CAN1/CAN3の向きは変更しない。
- JST公式GHデータシート確認: https://www.jst-mfg.com/product/pdf/eng/eGH.pdf 。KiCad標準の垂直フットプリントを元に、固定パッドを無番号にしたCentralParts派生を使用。標準3Dモデル参照を維持。
- 回路図とPCBを更新。全475ネットリストピンの接続は変更なし。J311のみ固定パッドとD311の干渉回避のためY方向へ-3mm移動。その他のPCBオブジェクトは保存時点のまま。
- ERC 0、回路図/PCB等価性違反0。DRCは変更前381件/未配線355件、変更後も381件/355件。配置・配線途中であり製造可能状態ではない。
- 証跡: `output/kicad-check/central-top-ports-2026-10-22/`。次: ユーザーの配置・配線作業を継続し、最終機構・DRC確認。

## 2026-10-22 (中央基板4層ルーティング初稿)

- ユーザー指定でコネクタ固定、既存配線変更可として配線を実施。保存・編集停止確認後に退避。現行PCB/プロジェクトへ反映済み。固定31部品の位置・向き・面と全148部品の同一性を検査。
- L2 GND_CTRL面、L3 +5V_SYS面＋3.3V/専用24V帰路。電源銅箔/ビアを追加。CANバス6ネットは表面のみ・ビアなし・ネット合計12～17mm。非固定R415/R511/D311と外形外にあったTP4個のみ再配置。
- PCBで削除済みのJ217/J218を回路図からも除去。取り出し専用8ピンをNCへ復帰、J210維持。全473物理パッドを比較し想定外ネット変更0、回路図433パッドも照合。
- Claude Proへ読み取り専用レビュー＋分離worktreeで監査実装を依頼。Codexが実行しパーサーの誤検出を訂正。拒否なし。汎用監査の意図したNC変更16指摘は証跡に残し、独立照合で8ピン変更のみと確認。
- 検証: 未接続161→0、ERC0、等価性2→0、短絡/クリアランス/穴/線幅/コートヤード違反なし。全DRCは380件、すべてシルク(端4/銅箔重なり186/相互重なり190)。発注用凍結版ではない。
- TPS25947の放熱はGNDでなくIN/OUT端子。主U101に表裏銅箔と電力ビア7本を追加したが、TI熱解析条件の再現や5A連続動作は未検証。
- 正本: docs/electrical/CENTRAL_ROUTING_TRIAL_2026-10-22.md。元ファイル/DRC/ERC/意味的照合はoutput/kicad-check/central-routing-2026-10-22/。次: シルク仕上げ、銅厚/正式スタックアップ・電流/熱/ノイズの確認、発注前チェック。開きっぱなしの旧PCB画面を保存せず再読込する。

## 2026-10-22 (中央基板の用途ラベル・ピン表とシルク仕上げ)

- ユーザー依頼で表に電源/通信/安全系/ジャンパ等の用途ラベル、裏に外部21口＋JP505の番号付きピン表、Matek 5V・汎用I2C 3V3の区別、MCU側TX/RX、CAN固定120Ω、Teensy VUSB-VIN切断注意を追加。全文字0.8mm以上、裏面ミラー済み。
- 148部品の位置・向き・面、全パッドの形状/ネット等、配線・ビア・ベタ・外形を変更なしと厳密照合。C101/C104/TP101のみマスクと重なる外形図形をFabへ移し、ローカル図形派生フットプリントを回路図と同期。MPN/3Dモデルは維持。
- 22の印刷ピン表を実パッドネットへ照合、表裏シルクと3Dレンダーを目視確認。DRC380→0、未配線0、ERC0、等価性0。ルール緩和/除外追加なし。
- 正本: docs/electrical/CENTRAL_LABELS_2026-10-22.md。台帳/画像/保存版/チェック: output/kicad-check/central-labels-2026-10-22/。次: 現行を再読込してユーザー確認、銅厚/正式スタックアップ、実電流/熱/ノイズ等の発注前確認を継続。

## 2026-10-22 (中央シルク簡略化・QR・発注前データ確認)

- ユーザー指定で裏面の詳細ピン表を撤去し、GitHubルートQR（12.3mm、4モジュール余白）と最小限の入力電圧/Teensy給電/3.3V注意へ整理。番号表はdocs/electrical/CENTRAL_BOARD_CONNECTOR_PINOUT.mdへ保存。
- 表はCAN/I2C/UART/SPIの通信名を優先して拡大・太字化。主に1.15mm、UART8は1.0mm、狭いCAN2は0.9mm太字。素子番号0.8mm/0.1mm細線、80番号は表、混雑する64番号はFabに保持。
- 全148配置・473パッド・全銅箔/ベタ/ビア/外形/制約を変更なしと照合。DRC/ERC/未配線/等価性0。QRはSVGと3DレンダーからURL復号成功。表裏を目視確認し本体へ反映済み。
- 確認用Gerber（銅4層等10層）・PTH/NPTH分離ドリルを出力。95×60mm、1.6mm設定、ビア165、PTH237穴、NPTH4穴。発注凍結データではない。
- 発注前に修正検討する箇所としてU101-OUT/C103のパッド間8.984mm、U102-IN/C106の6.488mmを実測。TI TPS25947 Rev.C §8.4の近接デカップリング/電源ループ/放熱条件と比較し、局所配置・電流/熱の再確認を残す。部品位置/配線は今回変更していない。
- J101は現行1=GND/2=+5VでFPの＋−と一致。旧入力参考表の逆番号を訂正。実物/メーカー図の極性独立照合、Teensy下高さ、工場の銅厚/正式積層/加工条件、非常停止実配線・サージ/保護協調を残件として明記。
- 正本: docs/electrical/CENTRAL_PREORDER_REVIEW_2026-10-22.md。証跡: output/kicad-check/central-preorder-2026-10-22/。次: eFuse近接配置等の残件を解消し再出力、GitHubへ資料反映/アクセス確認、実寸QRの読取確認。旧GUI画面を保存せず再読込する。push/発注は未実施。
- Claude Proの読み取り専用独立レビュー1回完了、拒否0。J101資料逆番号を確認。AUXOFF/ITIMERのNC許容はTI一次資料で確認し追加変更なし。コイル保護は既決D405双方向TVS方式へ古い要件/open-items表記を同期し、Q401 100VとTVS規定VC53.3Vをメーカー資料で再確認。実サージ/エネルギー確認は継続。

## 2026-10-22 (中央素子番号をFabへ)

- ユーザーはKiCadを参照して実装するため素子番号のシルクは不要と指定。R/C/U/D/Q/F/SW/X等の番号をFabへ移し、コネクタ/ジャンパ/測定点の番号24個と機能/電圧/極性/QRを維持。
- 作業中にGUI側の保存を検出し初回候補を未反映のまま破棄せず退避。最新保存版から再実行し、全148配置・銅箔/外形等、Referenceの層以外は厳密不変と確認して反映。画像を目視確認。
- 最新PCBは変更前後とも同一の既存クリアランス2件。In2.Cuの3V3対SW211-1が0.1743mm、3V3対GNDビア(131.45,86.05)が0.1mm（要求0.2mm）。未配線/等価性0。先のDRC0は以前の保存状態。配線は今回変更していない。
- 証跡/退避/画像: output/kicad-check/central-functional-silk-2026-10-22-current/。次: 最新を再読込し、上記2件と発注前レビューの電源/機構/製造条件の残件を解消する。旧Gerberは今回シルクを含まないため発注時に再生成する。

## 2026-10-22 (中央の軽微DRCに対する扱い)

- ユーザー指定「重大でなければ無視」を受け、既存クリアランス2件（0.1/0.1743mm）は3.3V系の銅箔間隔であり、製造条件に適合する範囲では修正必須としない方針へ。配線/DRC除外/ルールは変更なし。
- JLCPCB一次資料では通常多層1oz最小間隔0.09mm、2oz最小0.16mm。発注先/銅厚が未確定なので0.1mm箇所は工場DFMの受入確認を残す。2oz等で非適合なら見直す。耐圧の重大違反や未配線としては扱わず、その他の電源/機構の発注前残件は継続する。

## 2026-10-22 (中央発注データ作成・Claude最終動作レビュー)

- ユーザー依頼で最新保存版を別コピーに固定し、ベタ再充填後の裸基板アップロード用Gerber/Drill ZIPと資料一式ZIPをoutput/fabrication/central-board-2026-10-22/へ作成。元のPCB/回路図/プロジェクトはSHA256で不変確認。
- ERC0、未配線0、等価性0、DRCは了承済み間隔2件のみ。配置/全パッド/配線/外形/ベタ定義の厳密比較済み。Gerber10＋穴2、4層1.6mm・95×60mm。通常銅厚と内層0.1mm対応条件をREADMEに明記。
- 別パーサーで全Gerber/Drill再読込、PTH237/NPTH4確認、実Gerberの表裏合成PNGを目視・QR復号、両ZIPのCRC/ファイル内容/ハッシュを検証。pretty SVGは可視化制約があり不採用、個別層合成PNGを納品。
- 指定どおりClaude Proの同一セッションを継続し最終動作レビュー1回、拒否0。「静的接続で新規の機能的ブロッカーなし」。CodexがMCUフリーズ時OFFという過大表現を訂正し、Hi-Z/リセットとHigh保持を区別。R415=100kが現行、旧47kは部品変更理由としない。
- Teensy VUSB-VIN切断/J102接続、現物極性/高さ、低負荷初回通電、CAN/非常停止/サージ/熱試験を組立引継ぎ。実機動作を保証したわけではない。
- 正本: docs/electrical/CENTRAL_FABRICATION_2026-10-22.md。次: ユーザーがZIPと通常銅厚条件で工場DFMを確認して注文、組立時ベンチ試験。注文/支払/pushは未実施。PCB編集後は再生成。

## 2026-10-22 (駆動/ODOM V2 Claude最終レビュー)

- ユーザー指定で現行V2の両基板を別々のClaude Proセッションへ読み取り専用で1回ずつレビュー依頼、両方完了・拒否0。「静的接続で新規の機能的ブロッカーなし」。
- Codexが保存版を固定してERC/DRC（refill判定）/未配線/等価性すべて0を再確認。駆動248/ODOM278ユニークピン、SOT223同番号タブ込み249/279物理パッドのネットを照合し不一致0。元データSHA256不変。
- メーカー資料でLM66100 CE=VOUT、TLV761 OUTタブ、ODOM5V許容バッファ、F405電源/VCAP、TCANのVCC/VIO UVLO保護等を照合。Claudeの「フリーズでHi-Z」「中央SW1常時ON」に当たる表現を訂正。
- 動作側の具体的残件: 現行main.c UNIT_ID=1固定、PC6〜8の内部PU/DIP読取が見当たらない。同じファームを3台へ書けばID重複する。基板変更なし、FWコード変更/ビルドなし。ファーム側引継ぎへ記録。
- HSE/熱/ノイズ、ADC0.4換算、SWD嵌合、ハーネスのV2配列、ODOM裏面部品高さと手回し試験は現物確認として引継ぎ。駆動VREF/VDDA Cの中心間10.5/13.9mm等も配置マージンとして記録し、起動不能とは断定しない。
- 正本: docs/electrical/UNIT_ODOMETRY_V2_FINAL_REVIEW_2026-10-22.md。証跡: output/kicad-check/v2-final-review-2026-10-22/。新しい製造ZIPは今回未作成。次: 現物チェックとV2用FW設定確認、必要なら現行から製造データを再生成する。


## 2026-10-22 LED CANノード — 回路と正式部品選定

- ユーザー指定「寸法未定・まず回路を仕上げる」に従い`hardware/led-can-node`を更新。F303K8、CAN、NPN経由の5Vデータ許可、外部テープ給電の構成を維持。ADC/FAULT LEDはRev.A省略。
- 入力HF用C105=100nF/100Vを追加。C101/C102=TDK2.2µF/100V/1210、C104と追加C106=TDK22µF/25V/1210。その他受動部品MPN、メーカー、Samtec SWD、UARTを選定。`BOM-circuit.csv`が現行、旧starter BOMは履歴。
- ERC0、等価性0。63部品/179宣言ピン/180物理番号付きパッドを全件照合。元の61部品の位置を維持、追加2部品は仮配置。外形未定DRC1、未配線131。POWER/MCUを描画確認。検査と変更前コピーは`output/kicad-check/led-circuit-2026-10-22/`。
- 現在: 回路・購入部品の選定を反映済み。DCバイアス/温度下の容量保証、負荷過渡/入力配線リンギング、SWD実ケーブル、テープ電流/外部ハーネスは未検証。外形/本配置/配線/発光ファームなし、製造用ではない。
- 次: 外形/固定穴/端子方向→電源とMCU周辺の本配置→4層配線/GND→DRC解消→電源/SWD/CAN/低輝度テープの実機確認。詳細`docs/electrical/LED_CAN_NODE_CIRCUIT_2026-10-22.md`。既存他基板の編集/発注データは変更なし。

- LED限定Claudeレビュー: Pro/読取のみ/拒否なし、新規の明確な機能ブロッカーなし。出力44µFについてTI資料をCodexが再確認、固定周波数ピーク電流制御（COTではない）。起動/負荷過渡の確認は未了。詳細`output/kicad-check/led-circuit-2026-10-22/independent-review.md`。


## 2026-10-23 LED基板 — XT30でテープ/ロジック共通給電

- ユーザー指定: 24VをXTで受けLEDとロジックの両方へ給電、入力はXT30＋GH CAN。追加確認でテープ側は24V/Data/GNDの3本のはんだ付けパッドを選択。旧「テープ電流は基板外」の構成を撤回。
- J101をAMASS XT30UPB-M（1=GND/2=＋24V）へ、J401を3穴（1=＋24V/2=Data/3=GND）へ変更。生24VをJ101→J401へ直通し、ロジック側へLittelfuse0451001.MRL 1A F101→既存D101→降圧の枝を追加。外部5A以下の主ヒューズを継続。テープ側は生24Vで、ロジック用D101/D102の保護を受けない。
- 元の保存版を退避し別コピーで編集。元63部品の位置/面/回転/UUID/ロック、35×20mm矩形外形を保持。端子2個の形状・接続とD101入力ネットを変更、F101だけ追加仮配置。ハッシュで途中の元データ変更がないことを確認して統合。
- ERC0、等価性0、182宣言ピン/183物理番号付きパッドを全件照合。64部品。通常DRC0、未配線133、配線/ゾーンなし。多くの部品は枠外で、35×20mmへの収容を確認した結果ではない。POWER/LEDのSVGを描画確認。
- Claude Proの同一セッションに今回の分岐だけ追加読取レビュー1回、拒否なし、接続上の矛盾なし。F101とD101の故障時保護協調は未検証。CodexがB160S1F資料を再読、30A/8.3msの単発定格で全故障保護を保証しない。相手の「2Aが電流上限」に当たる説明は訂正。
- 正本`docs/electrical/LED_SHARED_24V_INPUT_2026-10-23.md`、現行BOM`hardware/led-can-node/BOM-circuit.csv`、証跡`output/kicad-check/led-shared-24v-2026-10-23/`。
- 次: 35×20mm候補で両面配置の収容性/端子操作空間を検討→テープ実電流に合わせた電源銅箔・GND帰路・外部ヒューズ・故障時保護協調→4層配線と実機通電。発注データ/ファームは未作成。他基板は変更なし。


## 2026-10-23 LED基板 — 可読性整理・片面60×30mm配置配線

- ユーザー依頼で回路図5枚をA4へ整理。電源/出力/CANを配線で追える形へ、MCU周辺を機能別に整理。CANトランシーバー/ESDの表示シンボルを修正し、全182ピンのネット、部品値/MPN/FP/UUID/階層パスを維持。ERC0、SVGを描画確認。
- 続く指定「片面でなるべく小さく、1：2くらいの長方形」に従い、60×30mmの4層PCBへ配置配線。表面64部品、裏面実装0。元35×20mm仮枠を更新。XT30とテープ出力を近接し、GH CANは上辺外向き。固定穴は追加なし。
- テープ+24Vは幅2.5mm・長さ13mmのB.Cu連続経路、途中ビア0。GNDは両端PTHから内層2枚の連続GND面へ。内層信号トラック0。信号はF/B、最小0.2mm、間隔0.2mm、基板端0.5mmを維持。自動配線の細い部分を拡幅/局所引直し、SWは0.3/0.4mmへ。DRCルール緩和/除外追加なし。
- ERC/DRC/未配線/等価性0。全183物理パッドの接続と64部品の値/FP/識別子を照合。別コピーで検査後、元PCBの途中変更がないことを確認して本体へ反映。現行BOM変更なし。
- 正本`docs/electrical/LED_LAYOUT_READABILITY_2026-10-23.md`。回路図証跡`output/kicad-check/led-readable-2026-10-23/`、PCB証跡`output/kicad-check/led-layout-2026-10-23/`。配置/配線準備と仕上げスクリプトはtools/kicad配下。現行GUI手編集後に再実行しない。
- 残件: 実コネクタ/固定方法、未表示モデルを含む全3D干渉、テープ実電流と銅厚/温度、F101-D101の故障時保護協調、起動/負荷過渡/HSE/CAN/LED波形。ファーム/発注ZIPは未作成。次は現物条件を確認し発注前レビュー。中央/駆動/ODOMは今回変更なし。

- LED PCBの限定Claudeレビューを1回完了（Pro/読取のみ/拒否なし）。ビア周辺の指摘からCodexが全パッドを監査し、初稿13個のパッド内GNDビアを外へ出して再配線。最終ビアインパッド0・全81ビア両面テント、DRC/未配線/等価性0を再確認。内層は引き続き連続GNDのみ。HSE経路は枝込み10.87/8.23mm、ビア0。
- テープ2.5mm幅/13mm/35µm/5Aの旧IPC-2221概算を追加、温度上昇約11.8℃、20℃抵抗2.56mΩ/損失0.064W。筐体/実銅厚/端子/GND帰路を含む保証ではなく、電流と温度の実測を残す。証跡`independent-review.md`、`tape-current-estimate.json`、最終`source-audit.json`。

## 2026-10-23 LED基板 — セッション引継ぎ（3Dモデル補完・小型化が次の作業）

- ユーザー指摘「3dモデルないやん」「俺ならもっと小さくできる」を受領。**60×30mm案は完成/最小寸法として承認されていない。** 片面実装・なるべく小さく・縦横比およそ1：2の要求を維持して配置を再検討する。新しい寸法はまだ決定していない。
- 3Dモデルの補完と小型化は、この指摘以降は未着手。直後にユーザーが「一旦進捗保存して…新しく始める」と指定したため、設計ファイルを変更せず引継ぎを保存した。前回のSMD描画画像は全実装部品の3D確認を意味しない。XT30/SWD/終端スイッチ等のモデル有無・パス・表示設定を部品単位で監査し、実物と対応したモデルで確認する必要がある。
- 再開対象は `hardware/led-can-node/led-can-node.kicad_pro` と同名PCB。最後の保存状態は60×30mm/4層/表面64部品/裏面0、前回検査ERC/DRC/未配線/等価性0。これは現行案の過去の検査結果で、小型化後は再検査が必要。回路の採用部品・ネットは変更しない方針。
- 現行プロジェクト全体を `output/kicad-check/led-handoff-2026-10-23/project/` へ退避し、相対パス/サイズ/SHA256を `source-manifest.json` に記録、全ファイルのコピー一致を確認。現行ソースを正本とし、以後GUI保存があれば最新を優先する。既存生成スクリプトは過去のコピーと固定座標に依存するため、現行へ無条件に再適用しない。
- 次の具体的手順: (1) 現行ファイル/GUI編集状況を確認、(2) 全64部品のモデル参照を監査し欠落モデルを補完、(3) 端子の挿抜・実装高さ・テープ24V/GND帰路を確保しつつ片面で再配置して寸法を詰める、(4) 配線・ERC/DRC/等価性/全パッド照合・実装状態の3D確認をやり直す。未表示の原因をモデル欠落と表示設定に分けて確認する。
- 現行回路: XT30 24V入力をテープ生24Vとロジックへ分岐、CAN入力はGH、テープ出力は24V/Data/GNDの3線はんだ付け穴。F101はロジック枝だけ、外部主ヒューズ5A以下。詳細は `docs/electrical/LED_SHARED_24V_INPUT_2026-10-23.md`。実機電流/温度/故障時保護協調/ファーム/製造ZIPは未了。
- 既存レビューと証跡: `docs/electrical/LED_LAYOUT_READABILITY_2026-10-23.md`、`output/kicad-check/led-layout-2026-10-23/`。Claude Pro既存LEDセッションID `9877c6a0-04fa-43a9-8c91-5ac1d59af2da`（必要な新規変更レビューのみ継続、同一内容の再調査をしない）。この引継ぎ時点で実行中のClaude/ルーターなし。中央・駆動・ODOMの既存変更は今回触っていない。commit/push/注文なし。

## 2026-10-23 LED基板 — 再開確認・モデル修正候補を保存してユーザーへ引継ぎ

- ユーザーが「横挿しXT30PW-Mで進める」を確定。現行PCB/回路図のFootprintはすでに横挿し標準品だが、Value/MPN/BOMには旧XT30UPB-Mが残る。型番整合の修正は候補コピーのみで、正本へは未反映。
- 再開時の正本は前回60×30mm配線案からユーザー手編集済み。64部品、外形/配線/ゾーンなし。開始時DRC87（外形なし1、シルク対銅箔51、シルク重なり35）、未配線133、等価性0。前回のDRC0を現行結果として扱わない。
- 退避 `output/kicad-check/led-compact-2026-10-23/before/` とSHA256 manifestを保存。`candidate/`へ横挿しXT30の型番整合、XT30配布STEP/451同シリーズヒューズSTEP、SWDと終端スイッチの簡略VRMLを設定。SWD/スイッチは精密なメーカーCADではなく、嵌合/高さ/干渉の確定には使わない。J401とTP6個は銅箔/穴のみで購入部品モデル不要。候補の57モデル参照実在、183番号付き物理パッドのネット一致、部品位置/ランド/銅箔の不変を確認。
- 候補ERC0、等価性0。DRC87/未配線133は開始時と同じ。4部品の別体表示画像 `model-gallery-all.png` を目視。SMD非表示があったため分離した一時設定で表示し、ユーザーの表示設定は変更していない。モデルの細部/全基板干渉/小型化/配線は未完。
- ユーザーの「いやそこは俺に任せてくれ」を受け、設計編集とレビュー依頼を停止。Claudeへの今回の依頼は未送信。正本hardware/led-can-nodeには今回一切変更を反映していない。ユーザーの以後のGUI編集を優先し、候補を無条件コピー/再実行しない。
- 次: ユーザーの設計作業を優先。依頼があれば最新保存版を対象に検査または必要箇所だけモデル/型番整合を反映。製造出力/発注なし。

## 2026-10-23 LED基板 — ユーザーの50×30mm配置を読取確認

- ユーザー依頼「一旦確認」で11:33:47保存版を検査。正本の編集はしていない。外形x75〜125/y85〜115mm、50×30mm、4層、64部品全てF.Cu、配線/ゾーン0。TP6個は外形外へ退避中で主要58部品が枠内。
- ERC0、回路図/PCB等価性0、未配線133。DRC176件内訳: copper_edge_clearance10、silk_edge_clearance4、silk_over_copper78、silk_overlap83、lib_footprint_mismatch1（D401）。部品間銅箔クリアランス/コートヤード重なり違反は検出なし。
- 基板端の優先修正: 上辺F101の2padは0.275mm、C104/C106の各GND padは0.25mm。下辺D221/D222の各2padは0.275mm、D223の2padは0.325mm。既存制約0.5mmに不足。余裕を持って0.25〜0.3mm程度内側へ移す案。
- 配線前の確認: U201.2→Y201.1は直線7.24mm、U201.3→Y201.3は5.34mm。U101.SW→L101.1は5.52mm。実配線長ではない。水晶/負荷Cと降圧のスイッチングループは配置と実配線で短くする余地を検討。J101/J401は基板左右に分かれるためテープ電源/帰路の広幅経路を確保する。
- TP6個はいずれもまだF.Cu/外形外。裏面配置の希望は未反映。J502 UARTも残る（削除確定ではなく相談段階）。FB201は残す方針をユーザー確認済み。横挿しXT30のValue/MPN/BOM整合とモデル候補は前項同様未反映。
- D401のライブラリ不一致1件は少なくとも両pad位置/寸法は標準と一致（±1.05mm、0.6×0.45mm）。その他図形との差分は今回確定していない。
- 証跡 `output/kicad-check/led-placement-review-2026-10-23/`: 検査コピーproject/、erc.json/drc.json、placement-audit.json、placement.png。画像はパッド/コートヤードの2D確認図で、3D精密干渉/温度/実機動作の検証ではない。さらに縮小する前に基板端間隔・水晶/電源周辺を優先調整する案を報告。ユーザーが配置配線を担当、助手は依頼に応じ読取検査。
- 追記: 検査中の11:38:01保存版もlatest/projectへ別コピーしてDRCを再実行。全footprintの構文/配置は11:33版と一致、DRC176/未配線133/等価性0と上記指摘は不変。証跡latest/drc.json。

## 2026-10-23 LED基板 — TP6個を裏面用へ変更

- ユーザー依頼でTP101/TP102/TP103/TP104/TP201/TP401をB.Cu+B.Maskへ反転。径2mm、中心座標、ネット、UUIDを維持。裏面ペーストなし。裏面シルク/Fab等はKiCadの通常Flipで対応。現時点では外形外の退避位置のまま、ユーザーが裏面配置する。
- TP6個のfootprintブロックだけを正本PCBへ反映。他のPCBテキストは変更前と完全一致。回路図/BOM変更なし。現行58部品表面/6TP裏面。
- DRC189/未配線133/等価性0。前回読取確認後にユーザー保存があり、今回の変更前PCBも別プロジェクトへ復元して再検査。変更前後とも同件数・同違反種別（前回176件を今回変更直前の値と扱わない）。他のPCBテキストが不変なことは照合済み。証跡と変更前PCB: output/kicad-check/led-back-testpoints-2026-10-23/。GUIは外部変更を再読込してから編集する。

## 2026-10-23 LED基板 — ユーザー配置50×30mmをルーティング

- ユーザーの「ルーティングして」で作業再開。最新保存の58部品/TPなし/未配線127を退避して候補で配線。外形50×30mm、コネクタ/MCU/水晶の位置・方向、部品値/FP/UUID/ネットを保持。基板端間隔と隣接関係のため16部品をY方向0.3〜1.0mm、C205をX+0.2mm調整。その他の座標差はDSN往復の微小丸め。
- PCBで削除済みのTP6個は再追加せず、回路図の測定点注記をon_board/in_bom=noへ同期。BOM-circuitからTP6行を除外し58部品へ。UARTは最新保存状態のまま維持。FB201も維持。
- 配線684セグメント/74ビア。信号はF/B、内層2枚は各1つの連続GND面。最小線幅0.2mm、間隔0.2mm、基板端0.5mmを維持。テープ24VはB.Cu幅2.5mm・途中ビア0。ビア径0.5/0.6mm・穴0.3mm、全両面テント。ビア中心/環状銅箔と全パッド外接矩形の重なり0。
- HSE両ネットはF.Cuのみ・ビア0。枝込みHSE_IN14.268mm/HSE_OUT6.315mm。SW8.338mm/BOOT1.687mm、F.Cu・ビア0。FB5.245mm/2ビア。CAN両線F.Cu・ビア0。局所的に閉じていた帰還/負荷C周辺を引き直して未配線を解消。
- 正本でERC0、未配線0、回路図PCB等価性0、電気的DRC0、177物理番号付きパッドのネット一致。全DRC0ではなく180件残る（シルク対銅箔90/重なり84/端4、D401/Q401ライブラリ差分2）。ルール緩和/除外追加なし。表裏配線PNGを目視。
- 正本SHA256が作業前と一致することを確認してPCB・回路図3枚・BOMのみ統合。他基板変更なし。証跡/退避 `output/kicad-check/led-routing-userlayout-2026-10-23/`、正本記録 `docs/electrical/LED_ROUTING_USER_LAYOUT_2026-10-23.md`。GUIは外部変更を再読込してから続ける。Claude依頼なし。
- 次はシルク/端子表示とライブラリ差分、横挿しXT30の旧Value/MPN整合、モデル/実装/固定/ケーブル確認。温度・保護協調・電源過渡・HSE/CAN/LED実測、ファーム、製造出力は未了。モデル候補は今回未統合。発注/commit/pushなし。

## 2026-10-23 LED基板 — パーツラベルをシルクから除去

- ユーザー指定で全58部品のReferenceをシルクからFabへ移動。J501の非表示ValueもFabへ移し計59フィールド。識別子/値は保持し、既存Fabの${REFERENCE}、XT30の＋/−、ピン1/極性図形は維持。
- Reference/Valueフィールド以外のPCBテキストは変更前と完全一致。配線/ビア/ゾーン/部品配置/パッド/ネット/3D参照/回路図は変更なし。
- 正本DRCは180→2件（既存D401/Q401のライブラリ不一致のみ）。シルク違反0、未配線0、回路図PCB等価性0。ルール緩和や除外追加なし。
- 証跡/退避: output/kicad-check/led-part-labels-2026-10-23/（before.kicad_pcb、audit.json、drc.json）。GUIで外部変更を再読込してから編集する。次は必要な用途/端子表示、ライブラリ差分/型番整合、実装・実機確認。

## 2026-10-23 LED基板 — 編集画面の部品ラベルも非表示へ再修正

- ユーザーの「消えてない」で再確認。14:13:20保存版はReferenceがシルクに戻り、57個が表示状態。前回のFab移動だけではFab表示中に番号が見える問題もあった。
- 最新保存版を新たに退避して修正。全58部品のReference/ValueをFabにして非表示、Fab側の重複${REFERENCE}図形57個は削除。部品ID/値のプロパティと、極性/ピン1図形は保持。計173ラベルフィールドを非表示/除去。再読込したファイルで表示ラベル0を確認。
- ラベルを正規化した構文比較で、それ以外の基板データは最新版と同一。配線/部品配置/パッド/ネット/モデルを巻き戻していない。正本DRC2（既存ライブラリ差分）、未配線0、等価性0。
- 証跡/最新変更前コピー: output/kicad-check/led-hide-part-labels-2026-10-23/。GUIはファイル変更前の状態を上書き保存せず、外部変更を再読込する。前回のラベル済みファイル自体を戻す操作はしない。


## 2026-10-23（中央基板の裏面仕様・QRを反映した製造データ再生成）

- 出力: `output/fabrication/central-board-2026-10-23-r2/central-board-gerber-drill.zip`。今回を10/22版より優先。4層/1.6mm/95×60mmを維持。
- 出力用コピーで重複QRを整理・復号可能なQRへ再生成、GPIO表記を3.3V固定へ訂正。5V分配口は最新CADでJ201〜204の4口、旧資料のJ207は存在しない。
- ERC/未配線/等価性0、DRCは前回と同一の了承済みクリアランス2件のみ。物理部品・パッド・配線・外形・ベタ定義は前回版に一致。Gerber全10層/穴PTH237・NPTH4を別パーサーで照合し、実出力のQR復号成功。
- 元の作業中CADは未変更。修正は出力source/に同梱。次: 今後編集する原本へQR/仕様文修正を取り込み、工場DFMと組立時の実機確認。注文・支払なし。詳細 `docs/electrical/CENTRAL_FABRICATION_2026-10-23.md`。LED基板のレビュー/3D対応は別作業として未完了。


## 2026-10-23（4種類の製造ZIPを集約、LEDレビュー/3Dを完了）

- ユーザー指定により `output/fabrication/pcb-batch-2026-10-23/` へ中央・駆動V2・ODOM V2・LEDの裸基板製造ZIP4個を集約。旧V1/NOT_RELEASEDは使っていない。
- 駆動/ODOMは保存版コピーから再生成しERC/DRC/未配線/等価性0。LEDはERC/未配線/等価性0、電気的DRC0、ユーザーの0.7mm文字7件のみ。中央は同じ了承済みクリアランス2件。
- 4基板の実CAMを別パーサーで確認し、全表裏プレビュー目視、中央/LEDのQR復号成功。ODOMには裏ペーストを含めた。元の配置・パッド・配線・外形不変。
- LEDの前回依頼の独立レビューを完了（原文/是正照合をdetails/led-can-node/checks/へ保存）。XT30PW-Mの部品表記/モデル、QR/ローカルライブラリを修正。57モデルの参照先が存在し、3D実レンダリングを目視。J501/SW301簡略、F101同系列筐体。SMD表示設定を有効化し、LED作業原本にもモデル/メタデータを統合した。
- 次: フォルダREADMEの製造条件で工場DFM、中央の出力用修正版を今後の原本へ取込、組立/段階通電。注文・支払未実施。詳細 `docs/electrical/PCB_BATCH_FABRICATION_2026-10-23.md`。


## 2026-10-23（4基板BOM：補充各1台、新規各3台、MCU/Teensy手持ち）

- 駆動/ODOMは各1台試作の補充分、中央/LEDは各3台分で購入BOMを作成。10/21の購入案は未購入と確認。MCU3型番とTeensyはユーザー手持ち申告で購入除外し、必要数G474=1/F405=1/F303=3/Teensy=3を保持。現物個数を捏造していない。
- 合計107型番、購入候補103型番。共通MPNで合算し、R/C/LED/圧着端子を多め、一般IC予備1個・TCAN/共通ESD予備2個などを加算。GH3は10/21現物確認15個を控除し追加7個。ハウジング/端子とTeensyソケット/雄ヘッダ/JP505シャントも別計上。
- 各製造固定版netlistのRefを照合、中央J210は雌ソケット2本へ展開。PCB銅箔TP/QR/はんだジャンパと現行にないJ217/J218/J207は購入しない。
- Excel全107行の必要数/購入式を独立照合、中央台数変更と手持ち入力の再計算を確認。2シートのプレビューを目視。購入候補CSV103行とExcelの値を照合済み。
- 保存先 `output/fabrication/pcb-batch-2026-10-23/BOM/`。原本Excelは`outputs/four-board-bom-2026-10-23/4基板_補充と予備_BOM.xlsx`。詳細 `docs/electrical/PCB_BATCH_BOM_2026-10-23.md`。価格/販売在庫は全行再照会しておらず、発注/決済なし。次: 調達サイトの型番特定・梱包/MOQ・現時点の価格在庫を確認して注文。


## 2026-10-23（BOM独立レビューと裸基板発注のユーザー報告）

- Claudeの1回の読み取り専用BOMレビューを回収し照合。数量/MPN/ハーネス/銅箔除外に追加問題なし。手持ち個数未確認という指摘を反映し、MCU/Teensyを「手持ち・数未確認」と明示。現物数空欄、必要数保持、ユーザー指定で購入0を維持。レビュー依頼後の追加指定に対応した。サーバー再起動で親wrapperが消えたため同一sessionの完了会話ログから最終回答を回収、再実行していない。
- ユーザーから裸基板の発注完了・7,800円支出の報告あり。注文画面/明細の独立確認はしていない。部品1〜2万円はユーザー概算で、今回のBOMの見積額ではない。部品購入・価格在庫の全行照会は未実施。
- 最新Excel/CSV/レビューを製造ZIPと同じBOM/へ集約。次: 部品価格/在庫/MOQを確認し、費用に応じ予備数を調整。


## 2026-10-23（見積19449005照合、基板実装のみにBOM改訂）

- ユーザー指定でケーブル側を削除、基板側コネクタは残すと確認。MCU/Teensyは引き続き購入除外。基板用JP505シャントを残し、91型番へ改訂。旧ハーネス込み版はBOM/旧版_ハーネス込みへ保全。新しいpurchase-by-MPN.csvの数量は1列のみ。
- 提供見積 C:/Users/posak/Downloads/19449005.xlsx を不変で解析。4つの数量条件のうち第4欄が旧購入候補数と全行一致。複数条件を合算していない。見積全体価格取得分$351.92、基板用のみ$343.30（84/91型番、未見積7と税送料は別）。途中の$341.10はJP505まで外した額で最終額ではない。大幅な数量取り込みミスは見つからず。
- 未見積7: EEU-FR1A101/471、LTV-817S、PESD5V0V1BA-Q、SMBJ33A/CA、XT30PW-M。5型番のDigiKey品番を確認し再照会CSVへ。PESDはメーカー正式OPNの-QXを確認。未見積を不要扱い・ゼロ円扱いにしていない。
- DigiKey見積で在庫0は12型番。Mouser日本向けUSD表示で同一TCAN/SRV05-4/125mA fuseの3品目が合計$19.23安いと確認。別にTLV76133DCYR在庫603、C3225X7R2A225K230AB在庫8488を確認。PMEG2010EAはMouserも2027年入荷待ち。全型番の最安店を決定したものではない。
- 新Excelは基板実装のみ/未見積・欠品/Mouser比較の3シート。84行の価格と未見積7行、小計/欠品数/比較差額を照合しプレビュー確認。元見積SHA256不変。最新納品先 output/fabrication/pcb-batch-2026-10-23/BOM/。
- 次: 未見積7型番の再照会、欠品の別調達またはランド/定格を照合した代替選定、税送料込みの購入先比較。部品の購入/カート変更なし。裸基板は先のユーザー報告どおり発注済み7,800円。

## 2026-10-23（コネクタはAliExpressも比較対象）

- ユーザー指定でAliExpressを候補に追加。基板側17型番の別調達CSVと条件を製造ZIP横のBOM/コネクタ別調達/へ保存。必要部品正本91型番は維持。候補CSVは17行・DigiKey価格あり16型番USD60.91・XT30PW-M未見積を確認。
- Ali商品の選定/価格/送料/ランド互換性は未確認、購入なし。主部品はMouserを軸に検討中。
- Mouser一括照会は91型番中77型番がExcelへ出力。14型番のコネクタは未出力。SMBJ33A/CAで自動選択メーカーがLittelfuseと異なり、SMBJ33A価格も空欄。未補正の集計を完成見積として使わない。元出力はDownloads/31 - Mouser.xlsx、解析はoutput/procurement/mouser-2026-10-23/。
- 次: MouserのTVSメーカー指定修正、欠品確認、コネクタの商品寸法・税送料込み価格比較。全品の最終合計は未確定。

## 2026-10-23（中央1台・CAN購入10個へ削減）

- ユーザー指定: 中央3台→1台、TCAN1051VDRQ1購入17→10個。駆動/ODOM補充各1台、LED3台、MCU/Teensy手持ちは維持。CAN実装必要9個＋予備1個。その他は従来の部品別予備方針で再計算し、33型番の購入数を変更。
- 製造集約BOM/のExcel/CSV/current-bom-data.json、再照会CSV、コネクタ候補CSVを更新。旧版はBOM/旧版_中央3枚_CAN17個へ保全。91型番を管理、GH3は手持ちで足り購入0のため購入CSVは90型番。Excelの91行全購入数を独立計算と照合し、プレビュー目視。
- ヒューズ購入数: 0451.125MRL 2個、0451.250MRL 2個、0451001.MRL 4個、1206L050/15YR 6個、1206L075/16WR 2個。全て現行Littelfuse品のまま。前3つは使い切り、後2つはPTC。AliExpress商品への置換/注文なし。
- 旧価格は数量段階が変わるため新しい完成見積として再利用しない。次: 新数量の価格/欠品再照会、Ali候補商品の型番・寸法・特性確認。現在の見積書原本・CAD/製造データは変更なし。

## 2026-10-23（Ali候補価格をユーザーから受領）

- FTSH10個2300円、TCAN10個2500円、0451 fuse10個1600円、0451001 10個1000円、SMBJ33A 50個566円、SMBJ33CA 50個493円、XT30PW-M 369円（セット/単価不明）の申告をBOM/コネクタ別調達/ユーザー提示価格.mdへ記録。商品リンク・税送料・選択型番は未確認。正本数量・採用MPNは変更していない。
- XT30単価369円×6、0451が両定格で各1600円なら候補ロット合計12273円。既知の旧単価概算へ差し替えた部品小計は約42390円（送料/税扱い未確認、他品目価格段階再照会前）。見積確定額ではない。
- 次: 0451の125/250mAの内訳とXT30販売単位を確認。安い単価と今回のロット支出を区別。購入なし。

## 2026-10-23（Aliヒューズ・XT30の価格単位を確認）

- ユーザー追認: 0451の125mA/250mAはどちらも10個約1600円、XT30PW-Mは1個369円。候補価格記録を更新。
- 候補ロット合計約12273円＋その他既知部品の旧単価概算約30117円＝部品小計約42390円。基板7800円込み約50190円。送料・税扱い/商品適合/数量変更後価格段階は未確認。確定注文額ではない。必要数・採用MPNは変更せず、購入なし。

## 2026-10-23（ユーザー了承で大量予備を撤廃）

- 「それやんけー」を受け、直前の削減案（Aliセットは維持・その他は実装必要数のみ）を実施。駆動/ODOM各1台補充、中央1台、LED3台、MCU/Teensy手持ちは不変。
- Ali候補8型番の購買数: FTSH10、TCAN10、0451.125/0451.250/0451001各10、SMBJ33A/CA各50、XT30PW-M6。他82購入型番は追加予備なし、GH3は手持ちで充足し購入0。Ali候補の適合は未確認なので採用MPN/回路/PCBは変更していない。
- BOM/のExcel/CSV/JSONを更新、旧版は旧版_中央1枚_予備多め/に保全。Excel全91行の購入式と独立計算一致、必要数不足0、購入CSVの0行0。プレビュー目視。再照会用/mouser-remaining-parts.csvと別調達ali-candidate-lots.csvへ分離。
- 概算はAliセット12273円＋その他旧単価約14503円＝部品約26776円、基板7800円込み約34576円。USD160円、少量単価/MOQ/税送料未反映であり確定額ではない。
- 次: 削減数でMouser再見積、欠品対応、Ali商品の型番適合と税送料の確認。購入・決済なし。

## 2026-10-23（購入済み申告を反映したMouser取込Excel）

- ユーザー申告でコネクタ・ヒューズ・TVS購入済み、TCANはMouser購入へ。これに基づき発注用からコネクタ17/ヒューズ5/SMBJ2の計24型番を除外。必要部品正本は保持し、購入明細/数量照合は未実施として扱う。
- output/fabrication/pcb-batch-2026-10-23/BOM/Mouser発注用/へMouser_発注取込_67品種.xlsxと同内容CSVを作成。取込シートは先頭行見出し、品番・数量の2列のみ。TCAN10個、残りは必要数。67行全数を正本と照合、プレビュー目視。Mouser品番は前回一括照会の実出力を使用し、自動選択の誤メーカーTVSは含まない。
- 前回欠品6（1k抵抗/ESDS452/IRLML0100/PESD5V0V1BA-Q/PMEG2010EA/MMBT3904）を確認事項シートに明記。最新在庫を確認済みとはしていない。GHセットに含まない6/7極、Teensyソケット、PTC等の購入済み範囲も明細照合欄で注意書き。
- 次: このExcelのMouser取込シートを価格照会に使用し、数量段階/MOQ/納期/税送料を確認。欠品の代替はまだ選定していない。カート投入・注文・決済なし。

## 2026-10-23（欠品6品種の代替調査＋安価な素子を10個カットテープへ）

- ユーザー依頼で元/候補公式データと固定版netlistを照合。代替候補: 1k→Panasonic ERJ-3EKF1001V、ESDS452→ESDS452DBZRQ1、IRLML0100→PMV280ENEAR、PESD-Q→PESD5V0V1BA,115、PMEG2010EA→Comchip CDBFN140-HF、MMBT3904,215→MMBT3904VL。全6候補のMouser日本向け画面で現在庫を確認し、最少在庫PESD11個に対し購入3個。検索のキャッシュより実画面を優先。
- MOSFETの中央5V AHCTゲート駆動とG/S/Dをnetlistで確認。75～80mAコイル条件で選定。ComchipはSOD323/1A/Vf0.55V/40V、漏れ電流と接合温度125℃の差異を明記。PESD非-Q化でAEC指定が外れる。候補の特性が元品と全用途同じとはしない。CAD/製造データは変更せず、実機検証は未実施。詳細 docs/electrical/MOUSER_ALTERNATIVES_2026-10-23.md。
- ユーザー追加指定で安価な素子は10個カットテープ。抵抗全種、旧単価USD0.20以下のC/LED/FB/小信号素子を暫定基準とし、26型番を増数。高価IC/Cは必要数維持、CAN10個。10個時の再価格照会は未実施、旧概算26776円はこの増数と代替の前の比較値。
- BOM/Mouser発注用/のExcel/CSV/order-data.jsonを更新。旧版を旧版_欠品型番のまま/へ保全。67行全て品番/数量一致、型番重複0、必要数不足0、欠品元コードの残存0、両シートプレビュー目視。購入済みコネクタ/ヒューズ/SMBJと手持ちMCU/Teensyを重複購入へ戻していない。
- 次: 67品種をMouserへ再取込し価格/MOQ/納期/税送料を確認。今回6候補以外の61品種の現在庫は再確認していない。コネクタ等の購入済み注文明細照合も残る。カート投入/購入/決済なし。

## 2026-10-23（ユーザー指定BOM・実カートの最終数量照合）

- Brave拡張接続後、ユーザー指定BOM cd0575b7-0012-4687-a066-8779b7f36793 を直接操作。旧サイトの数量とローカルExcelに多数の不一致。TCANはBOM10でも既存カートは1だったため、先のExcelのみの回答を訂正。
- ユーザー追加指定でSAQN横型計2と3bit DIP計2を手持ち除外し、SCQN垂直3を購入へ。最新版65品種Excel/CSV/order-data.jsonを生成。4固定netlistの319Refから再集計、実XLSX XML/CSV全65行と照合し不一致0。Claude Pro独立読み取りレビューも完了、数量エラーなし。レビュー後の2型番除外はCodexで再検証。
- サイトBOMで40行の数量を修正、横スイッチを削除、欠落SCQN3を追加。普通のキー入力→即納数量再計算待ち→リロードで保存を確認。全65行の品番/数量一致、全数即納、BOM商品18491円。入力値だけを根拠に保存済みと報告していない。
- 既存カート67品種/6192円は旧6欠品型番と少量数量を保持していた。Mouserの新規カート機能で旧内容を自動保存後、空カートへ修正BOM全65品種を追加。カートを再読込して全65行/549個の品番数量一致、欠品0、TCAN10を確認。商品18491＋税1849＋送料0＝20340円。注文確定/決済なし。
- 証跡 output/procurement/mouser-2026-10-23/live-order-audit.json、cart-confirmed-65.png、final-order-recheck.json、claude-order-review.txt。詳細 docs/electrical/MOUSER_FINAL_ORDER_RECHECK_2026-10-23.md。LM66100DCKR/Tの既存差異は温度上限も異なると資料確認し記録。
- 次: ユーザーが配送先/決済/注文内容を最終確認して発注。購入済み/手持ちの現物明細照合と実機動作検証は未実施。新カートタブを保持。

## 2026-10-23（Mouser部品の購入完了をユーザーが報告）

- ユーザーから「かったぞーーー」とMouser購入完了の報告あり。直前照合済み65品種549個、カート表示は商品18491＋税1849＋送料0＝20340円。注文確認画面/注文番号/決済明細は未照合なので実支払額は未確定として記録。
- BOM/Mouser発注用/purchase-status.jsonを追加。購入予定・購入済み・入荷済みを区別し、入荷済み在庫へは未計上。過去の発注前証跡/見積/注文用Excelは不変。
- 基板は既報告で発注済み、コネクタ/ヒューズ/TVSも購入済み申告、Mouser残品も購入完了申告。次: 到着後に最新65品種リストと購入済み別調達品の型番/数量を受入照合し、代替6型番の対応を確認して組立・段階通電。GH6/7等の明細照合と実機検証は継続残件。

## 2026-10-23（電子系の次工程：分電盤製作と通電試験）

- ユーザー方針: 基板/部品発注の次は分電盤の製作と通電試験へ進む。POWER_DISTRIBUTION_AND_ESTOP.mdと最新ADRの制御電源/動力保護分離方針を確認。
- 次の作業: 現物の電源/負荷/コンタクタ/降圧器と購入済み分電部品を照合し、動力・制御の分岐/ヒューズ/非常停止の遮断範囲を配線図と端子表へ落とす。旧資料の候補・型式・暫定電流値はそのまま製作確定値にしない。
- 試験は分電盤単体、電流制限した制御電源、各基板単体、CAN接続、最後に動力枝/非常停止の順で手順化する案。電流制限値・合格電圧・試験負荷は現物仕様と実装状況の確認後に決める。
- 今回は次工程の整理と記録。分電盤の配線製作、実機への電源投入、モーター動作はまだ実施していない。

## 2026-10-28（全体URDF・差動連動ビューアー・Linuxへの受け渡し）

- 全体モデル正本: `C:\Users\posak\Desktop\URDF\differential_swerve_description`。2026-10-28出力、22リンク・21 continuousジョイント、root=`base_link`。参照メッシュ欠落なし。ユーザーが全体モデルの表示を確認。
- 元パッケージ約364 MiB（DAE22個で362.81 MiB）。車体DAEは248 MiB・3,172,758三角形。車体のISO材質で識別できた締結部品は544,740三角形（約17%）。締結部品以外にも機器の詳細形状が重い。
- `tools/urdf-viewer/Prepare-Model.ps1` と `BuildMeshCache.cs` を追加。元データを変更せずISO/DIN材質の三角形を省略し、頂点・法線・色をバイナリキャッシュ化。全22メッシュで637,074三角形を省略、表示バイナリ合計122.19 MiB。出力先 `output/urdf-viewer-2026-10-28/mesh-cache/`。これは専用ビューアー用で、Isaac Simへ直接渡す標準メッシュ形式ではない。
- 全体ビューアー: `tools/urdf-viewer/Open-Viewer.ps1`、URL `http://127.0.0.1:8766/`（旧単体版は8765）。3基別または同時の入力、再生/一時停止/全停止/全リセット、車体表示切替、軸表示を実装。オドメトリ輪は静止表示。
- 入力はM3508減速後の軸回転数、両方とも車体+Z基準。平歯車40:55を反映し、steering=(n1+n2)*40/55/2、wheel=(n1-n2)*40/55*2。電気的モーター符号・raw C620ロータrpmとの対応は別途実機照合。差動・ギアの連動はJavaScript側に実装しており、元URDFのみに含まれる機能ではない。
- 対応: ユニット1=steering1/wheel1/bevel_top1/bevel_bottom3/top_gear2/bottom_gear1。ユニット2=steering2/wheel2/bevel_top2/bevel_bottom2/top_gear1/bottom_gear2。ユニット3=steering3/wheel3/bevel_top3/bevel_bottom1/top_gear3/bottom_gear3。ステアのworld軸は-Z、bottom_gear1も-Zで符号補正。
- 検証: npm test 4件通過（URDF親子・近傍対応・軸方向、運動学の比率、世界座標での外歯車/差動拘束、18ジョイントの独立対応）。CLI側の構文チェックとキャッシュ生成成功。Claude Code読み取り専用レビューで番号違い・軸方向を確認。ツールによる画面確認はブラウザーURL判定で停止したが、その後ユーザーが表示できたと報告。実際の歯の噛み合い・位相・全動作の目視照合は未完。
- ユーザーは原点位置のズレが気になると指摘。次は車体中心/前方向/床面基準を確定して座標を修正し、Isaac用の軽量な標準メッシュ、collision、質量・重心・慣性を確認。Isaacへ取り込み→接地→前後/横移動/旋回→差動入力とセンサー連携の順を提案。Isaac未導入・GPU適合未確認。LiDAR/omniという発言の具体的意図は未確定。
- デュアルブート受け渡し: WindowsはDisk0 KIOXIA 1TB上のC:。Disk1 BIWIN NV7400 1TBはLinux filesystem GUIDの約953.4 GiB区画とEFIを持ち、Windowsドライブ文字なし。Linux起動後にWindows側からZIPをコピーする方針。SSDのパーティション/マウント設定は変更していない。
- 受け渡しZIP: `C:\Users\posak\Desktop\URDF\differential_swerve_description-20261028-220225.zip`。元descriptionパッケージ65ファイルを同梱。ユーザー依頼により本進捗・設計判断・文書索引・運動学を同梱する。専用ビューアーのソース/キャッシュやプロジェクト全体を移すZIPではない。

## 2026-10-31（非常停止ハーネスの接続再確認）

- ハーネス製作中の相談に対し、中央コネクタ配線表と10/23-r2製造版checks/netlist.xmlのJ401/J402/J403全8端子を照合、一致を確認。J401は1→ボタン1 NC→ボタン2 NC→2、3/4は独立LED給電、J402はコイル+/スイッチ帰路、J403は遮断前制御24V/帰路。
- 現物記録はPMD22-03-24Rの11-12を使用、X1-X2へ24Vで押下時点灯。LED極性・他接点からの独立性と11-12の解除時導通/押下時開放は現物最終照合待ち。実配線・導通・動作確認は未実施。回路/PCB/ファーム変更なし。
- 次: 現物端子/ハウジング番号を照合し、電源と基板を外したハーネス単体で両ボタン各々の開放を確認。制御電源維持、解除のみで再励磁しない動作、クランプ付き実ハーネス応答、保護協調は別途検証。

### 2026-11-02 追記：ODOM CAN最小試験も合格

- WinUSB導入後、USB-CANとのClassic CAN 1Mbpsで10/10返信一致、heartbeat10、PC error frame0。基板TXOK20/RX10、内部loopback/HSE8MHzも成功。待機/対向停止時を含む基板ACKエラー履歴はfirmware/PROGRESS.md参照、長時間信頼性は未評価。
- 試験後はエンコーダ＋IMU識別の同時診断へ戻してCPU実行・IMU応答を確認済み。USB-CAN停止済み。先頭のCAN未評価の記述は、この最小送受信確認について更新（本番CAN統合は未完）。

### 2026-11-02 駆動基板もMCU初回試験成功

- ST-Linkを駆動G474へ移行、約3.26V/SWD/Flash512KiB正常。全Flash未書込を退避後、blink診断のwrite/verify/実行成功。RAM時間カウンタとユーザーのRUN点滅目視で確認。
- 現在駆動基板はRUN点滅のみ（CAN/SPI/モーター制御なし）。センサ/両CAN/DIP/電圧監視は次段階。ログと画像をoutput/bringup/unit-2026-11-02へ保存。

### 駆動基板の周辺診断追記

- AMT22読取正常（チェック/通信失敗0、手回し依頼前後4044→2998）、中央CAN Classic1Mbpsは10/10返信一致、C620フィードバック0x201受信成功。
- C620は給電中だがID1しか識別できていないため、各IDと片側通信を要確認。現在unit_diag_g474.hex、C620電流指令なし。実験ログ/画像保存済み。駆動試験・本番CAN FD等は未了。

### 駆動C620 ID修正を確認

- ID設定修正後、0x201/0x202が独立して約1kHzで継続受信、両方rpm0/27℃、CAN ECR0。前段の「ID1のみ」は解消。モーター駆動指令なし、現在unit_diag_g474診断。

### 2026-11-02 PTC在庫訂正

- ユーザーが1206L050/15YRについて「ねーわ」と未入手を確認。以前のヒューズ類一括購入済み申告を、この型番の所有確認として扱わない。中央F201/F202/F203/F204/F206に5個必要。予備込み6個の追加注文を検討中、注文完了とは扱わない。ジャンパは未実施。

## 2026-11-03 中央Teensy初期診断
- ユーザー確認: Teensy取り付け済み、USB給電のみ、CAN3に駆動基板接続。PTC実装/ジャンパ、VUSB-VIN切断の実状態は未確認。外部給電は追加していない。
- central_firmware/platformio.ini と bringup/main.cpp を追加。PlatformIO teensy 6.0.0、Arduino Teensy 1.162.0。production coreをリンクしない独立診断。
- central_diag_v2を書込済み。USB COM10から500ms周期JSON/uptime進行を確認。GPIO2 MOTOR_PWR_EN=LOW固定、GPIO7 RUN 100ms/秒、GPIO8 ERR LOW。モーター制御指令なし。
- CAN3 TX31/RX30 Classic1Mbpsで、0x6e4要求10件→駆動unit_diag_g474の0x6e5返信10/10全8byte一致、0x6e6 heartbeat 3件、送信キュー拒否0。CANハードウェアエラーカウンタは未測定。
- 入力GPIO3/6/9/32はすべてHIGH。ESTOP_LOOP_OK_N未成立。入力pullupありのため、fault HIGHだけで回路実装/正常を認定しない。
- USBコマンド t で1起動1回の有限テスト。現在テスト終了、CAN受信継続。CAN FDは未試験。次は両端の診断ファームをFD設定に合わせるか、安全入力/残CANポートの検証。
- 成果物と実測ログ: output/bringup/central-2026-11-03/。USB初回書込はPROGRAMボタン操作、2回目は自動移行成功。

## 2026-11-03 CAN FD実機成功（最新状態）
- 中央CAN3↔駆動FDCAN1でISO CAN FD、仲裁1Mbps/data2Mbps/BRSを確認。8/12/16/20/24/32/48/64byteを各10回、80/80件の全byte/length/FD/BRS/sequence一致。中央bad=0、enqueue reject=0、ECR=0。駆動RX/echo/FD/BRS各80、最後のlength64、ECR=0、FIFO loss観測0。
- 中央はcentral_fd_v1、駆動はunit_fd_diag_g474.hexに更新済み。GPIO2 LOW固定、電流/回転指令なし。C620 CANはClassicの受信/ACKのみ。ユーザー確認: C620は未給電、今回RX=0は想定通り。
- 駆動AMT22 good=2025、parity/transfer errors=0、current valid=1のスナップショットを取得。
- ST-Link一時未接続/基準電圧0→ユーザー再接続後3.26V/CPU応答復旧。両側Flash書込/実行確認済み。
- FDは独立benchターゲット。firmware/src/platform/fdcan_fd_bench.cとinclude/platform/fdcan_fd_bench.h追加。既存Classicドライバ/production target不変。中央platformioのdefaultはClassicのまま、FDには-e central_fd_diagを明示する。
- USB tで1起動1回80件、10ms間隔stop-and-wait。500ms返信なしで新規要求停止（HW再送を停止するものではない）。現在は試験終了・受信待機。再試験には再起動必要。
- ビルド: firmware/scripts/build.ps1全ターゲット成功、PlatformIO FD成功。既存GNU-stack linker warningあり。
- 保存: output/bringup/central-fd-2026-11-03/。未確認: CAN1/2、安全入力の物理操作、外部電源/分配、C620同時受信、長時間/高負荷、5Mbps。次は安全入力/残ポートまたは状態データのUSB配信へ。モーター実駆動はしていない。

## 2026-11-03 正式CANファーム着手・最新設計の照合待ち
- ユーザーから最近のChatGPTセッションでCAN設計を決定済みとの指摘あり。ユーザーが内容を探して貼付予定。既存7/31仕様を最新と決めつけない。
- 今回作成したcodec/pending/commit/timeout/48byte status案はoutput/firmware-drafts/can-2026-11-03/へ未適用下書きとして退避。正本へのoffset追記とCMake登録を撤回。最新設計と照合するまで採用しない。
- 下書きhost testはZig0.16.0でPASS。ツールはfirmware/build/host-tools内。これは最新仕様準拠や本番制御安全性の証明ではない。
- 実機書込なし。中央central_fd_v1、駆動unit_fd_diag_g474の80/80 FD診断成功状態を維持。C620未給電。

## 2026-11-03 USB再認識・非常停止入力診断へ切替
- PROGRAM短押し後にUSB VID16C0/PID0478(HalfKay)を正常認識。central_estop_inputをbuild/upload成功。CAN未使用、GPIO2励磁許可LOW固定、GPIO3等の入力だけを100ms周期USB配信。
- 起動後COM10は列挙されたが、初回読取でClearCommError/デバイスがコマンドを認識できません(Win error22)となりログ取得失敗。実行継続は未確認。USB通信線の完全断線とは断定できず、通常起動時の電源/USB接続安定性を切分け中。
- コイル励磁なし、非常停止押下/解除の入力確認も未完了。中央の現在Flashはestop_input_v1（以前のFD診断から変更）。

## 2026-11-03 Teensy初期化後もUSB未認識
- ユーザーがPROGRAM長押し初期化を実施、赤点灯後オレンジ点滅を確認。初期化後のプログラム実行はユーザー観察で確認。
- その後PROGRAM短押し実施との回答を受けたが、WindowsでVID16C0機器なし、LoaderもWaiting for Teensy deviceのまま。central_estop_input再書込は行われていない。待機プロセスを中断。
- 現在Flashは初期化後の標準点滅プログラムと考えられる（ユーザー観察）。以前のestop_input_v1保持記述より本項を優先。元ファームだけが原因とは判断できず、USB物理経路/PC側/Teensy側を切分け継続。非常停止試験は未着手、コイル励磁なし。

## 2026-11-03 USB復旧・入力専用ファーム実行確認
- 赤LED点灯時にHalfKay VID16C0/PID0478を正常認識。central_estop_input書込成功後COM10で50行/約5秒のJSON連続受信に成功、uptime5091→9991ms。
- 現在Flash=estop_input_v1。GPIO2 motor_en=0、estop_n=1、edges=0、rearm_n/usb_fault_n/pwr_fault_n=1。監視ループ成立は未確認。19V電源/ボタンの現在状態は未確認なので、入力HIGHの原因は断定しない。
- USB差し込み状態に伴う認識変化と途中書込失敗あり。9回らしきLED点滅はユーザー申告、今回復旧したが接続の長期安定性は未確認。
- ログcentral_firmware/build/estop-recovery-upload.logとestop-recovery-input.jsonl。コイル励磁/主接点遮断試験はまだ未実施。

## 2026-11-03 コイル励磁・非常停止入力によるOFF成功
- ユーザー確認: スイッチ/19V安定化電源/コンタクタ接続、動力電源0。解除後estop_n=0を確認。
- central_coil_bench( coil_bench_v1 )を書込。最大10秒、USBheartbeat300ms途絶/USB切断/ループ開放/電源fault/host stopでOFF、1起動1試行・再自動励磁なし。通常ARM/RUNの代わりではない。
- host単体テストPASS（停止条件/一回制限/拒否指令持越しなし）、PlatformIO build/upload成功。Zig初回C++runtime構築で多数のvendor nullability warningsあり、テスト実行自体はPASS。
- 実機ログ: ms12164 motor_en=1 estop_n=0 → ms17814 motor_en=0 estop_n=1 reason=1(ループ開放)。約5.7秒のON観測。50ms周期ログのため遮断遅延/接点開放時間は未測定。
- ユーザーが反応とコンタクタの動作音を確認。主接点の電気的開放や負荷遮断、CPU停止時のハード遮断の独立検証は未実施。音だけを主接点遮断保証としない。
- USB通信は今回の励磁/押下中に途切れず。接触問題の長期安定性は未評価。
- 現在Flash=coil_bench_v1、used=1、励磁許可OFF。次は解除だけで再励磁しないことを実機確認し、主接点の無電圧導通試験へ。

## 2026-11-03 LED基板U101発熱の初期調査
- ユーザーがLMR51606XDBVRの強い発熱を申告。hardware/led-can-nodeの保存済み回路図からネットリストを再出力し、U101全6ピン、BOOT 100nF、分圧118k/22.1k（約5.07V）、L101 33uH、5V負荷がLDO/CAN/AHCTであることを確認。テープ電源はVIN_24V_IN直結でBuckを通らない。
- 現行ERC0、DRCはシルク文字高さ7件、未配線0、回路図等価性0。レポートはWindows TEMPのled-heat-{netlist.xml,drc.json,erc.json}。回路/PCB変更なし。
- PCBの入力2.2uF群がU101から離れ、IC周辺の表層GND銅箔/放熱配置は改善検討余地あり。ただし発熱原因とは未確定。実装部品/半田/実測温度/入力電流/出力電圧/製造版との同一性は未確認。
- 次: 入力電圧、C104両端の約5.07V、C114両端の3.3Vを確認して過負荷・実装不良・スイッチング異常を切り分ける。急激な発熱時は連続通電を避ける。

## 2026-11-03 LED基板2枚目 SWD接続確認
- 1枚目はU101交換後に発熱消失、C104出力0V、CB対GND約5V、L101両端0.7Ωとのユーザー報告。故障原因未確定。2枚目は5V/3.3Vありとの回答後、ST-Link接続。
- doctor実行。probe.ps1はF3非対応のため同等のOpenOCD読み取りをstm32f3x.cfgで実施。ST-Link serial 001C00363033511735393935、SWD50kHz、報告電圧3.2816V、CPUID 0x410fc241、DBGMCU_IDCODE 0x10016438、Flash size register 0x0040（64KiB）。Cortex-M4応答確認。
- Flash先頭16byteはFFFFFFFF x4。全領域の未書込確認ではない。Flash書込・消去・ファーム起動なし。OpenOCD終了済み。
- 次: F303K8の専用診断ファームを用意し、既存Flash退避後にRUN表示とSRAM進行を確認。その後テープ型番/信号仕様を確認して低輝度点灯へ。既存G474用HEXを流用しない。

## 2026-11-03 LED基板2枚目 初回診断ファーム成功
- led_diag_f303独立ターゲットを追加。F303K8用64KB Flash/12KB SRAM、内部HSI8MHz、ポーリングSysTick。PA5 PWR常時点灯、PA2 RUN 200ms/秒、PA3 COMM消灯、PA6/PA7 LOWでテープ出力禁止。CAN未使用。
- Flash全65536byteをoutput/bringup/led-2026-11-03/flash-before.binへ退避。全byte FFを確認。build.ps1成功、688byte書込/照合成功。RAM magic=4c454431、ms=1289→2799、fault=0、GPIOA ODR=0x20でPA7 LOW確認。OpenOCD終了、CPU実行継続。
- ユーザーが「ついたー」と基板LED点灯を確認。点滅周期の目視確認は未取得。テープ点灯は未試験。
- 保存ログ: output/bringup/led-2026-11-03/{backup.log,build.log,flash-verify.log}。次はRUN点滅の確認とテープ型番/色順/制御IC/電源接続の確認後、低輝度点灯試験。1枚目の電源故障原因は未確定。

## 2026-11-03 600mm WS2811テープ 初回有限点灯試験
- ユーザー申告: 630LED/m、24V WS2811系FCOB RGB、長さ600mm、基板へ接続済み。区画数/色順/現物の正確な型番は未確定。
- tape_test_f303独立ターゲット追加。HSI PLL64MHz、PA6 AF2 TIM3_CH1、TIM3_UP DMA1 channel3（ST RM0316 Table79で確認）、800kbps、0/1 high=20/40 ticks、80ticks周期、256周期ゼロ末尾。64区画分送信し先頭の1色のみ8/255、他はゼロ。3色を各2秒、間に消灯500ms、最後に消灯フレームを送信してPA7 LOW/タイマーDMA停止。1起動1回、CAN未使用。
- 元Flash全64KBをflash-before-tape.binへ退避。MCU ID 0x438 guard、build.ps1成功、1340byte write/verify成功。RAM magic54415031、uptime10586→11589、frames8、stage4、fault0、DMA ISR0x700/remaining0、RCC CFGR0x0038040a、done1。GPIOA ODR0x20（PA7 LOW）、TIM3 CR1=0を確認。
- CPU/DMA完走は確認。実波形のオシロ測定、テープの発光/色順/全消灯の目視は回答待ち。出力禁止だけでテープのラッチ済み発光が消える保証はないため、消灯フレームを先に送っている。リセット/再給電すると有限テストが再度始まる。
- ログoutput/bringup/led-2026-11-03/tape-{build,flash}.log。先のLED診断ファームled_diag_f303.hexも維持。ST本サイトPDF取得は応答待ちで中断、STマニュアル抜粋のミラーで表確認。ハード配線変更なし。

## 2026-11-03 600mmテープ全体 低輝度点灯成功
- 前段の先頭区画点灯と最終消灯をユーザーが確認。続行依頼でTAP2へ更新し、全送信区画へ同一単色16/255、3色各2秒・間500ms消灯・最後に消灯する有限テストを実施。先頭区画版HEXはoutput/bringup/led-2026-11-03/tape-first-pixel.hexへ保存。
- build.ps1成功、1360byte write/verify成功。RAM magic54415032、frames8、stage4、fault0、DMA remaining0、done1、PA7 LOW/TIM3停止。ユーザーが「ついた！」と点灯を確認。全区画均一性・色順・今回の最終消灯・電流/温度は未確認。
- 現在Flash=tape_test_f303 TAP2。1起動1回、約9秒で消灯フレーム送信/出力禁止。再起動で再実行。ログtape-full-build.log/tape-full-flash.log。CANは未使用、1枚目の電源故障は未解決。

## 2026-11-03 色順確認のため明るさ増加
- ユーザー依頼でTAP3へ更新。600mm全体、単色64/255（約25%）、各バイト色3秒、間1秒消灯、約13秒で消灯フレーム送信/出力禁止。起動ごとに1回。
- build.ps1成功、1360byte write/verify成功。magic54415033、frames8、stage4、fault0、done1、PA7 LOW、TIM3停止を確認。ログtape-color-build.log/tape-color-flash.log。色順のユーザー回答待ち。

## 2026-11-03 テープRGB色順を実機確認
- ユーザー依頼でTAP3を再起動して有限試験を再実行（Flash再書込なし）。ユーザーが順に赤→緑→青を確認。送信byte順0/1/2はR/G/Bに対応し、この現物の色順はRGBと確定。
- ログtape-color-repeat.log。以後この600mmテープの色指定はRGB順を使用する。

## 2026-11-03 600mmテープ アニメーションと最大輝度の区画試験
- ユーザーのアニメーション/最大輝度依頼によりTAP4を書込。虹流れ（RGB合計最大64）→全体明滅（最大128）→追光（先頭最大255、尾64/16）の各8秒、40fps、最後に消灯フレーム/出力禁止。全白最大負荷試験ではない。追光範囲は暫定9区画、正確な現物区画数は未測定。
- tape_effects.hとhost testを追加。全モード/320phase/64pixelの輝度上限・消灯・尾の範囲・最大255を検査、Zig cc実行PASS。build.ps1成功、1672byte write/verify成功。
- RAM magic54415034、frames962、stage4、fault0、done1、DMA remaining0、PA7 LOW/TIM3停止。自動試験完走確認。実際のアニメーションの見え方/発熱/電流はユーザー確認待ち。現Flashは1起動1回のTAP4、再起動でデモ再実行。
- ログtape-animation-build.log/tape-animation-flash.log。RGB単色確認版をtape-rgb-confirmed.hexとして保存。

## 2026-11-03 映えるアニメーション TAP5
- ユーザーの再デモ依頼で、青紫/ターコイズのオーロラ、ピンク/シアンの流れ、金色のきらめきを各8秒の40fpsで実装。smoothstep波形で区画間の明るさを補間、各場面の先頭/末尾0.5秒をフェード。RGB合計は各区画160以下、終了時に消灯フレーム/出力禁止。
- host testは全6モード/320phase/64pixelの上限とフェード端ゼロをPASS。build.ps1成功、2084byte write/verify成功。RAM magic54415035、frames962、stage4、fault0、done1、PA7 LOW/TIM3停止を確認。見た目はユーザー回答待ち。
- 現Flash TAP5、1起動1回。前版はtape-animation-v1.hexとして退避。ログtape-showcase-build.log/tape-showcase-flash.log。CAN未使用、現物区画数/電流/温度の実測未了。
- 2026-11-03 追記: ユーザー依頼でTAP5を再生（reset runのみ、再書込なし）。frames962/fault0/done1で消灯処理まで完走。ログtape-showcase-replay.log。

## 2026-11-03 LED基板 ↔ CANable Classic CAN送受信成功
- ユーザーがJ301 H/L/GND接続・両端終端ONを確認。CANable gs_usb SN003800394633500E20303035 Interface0正常、未使用Interface1はPnP Errorのまま。追加ドライバ操作なし。
- 専用can_test_f303ターゲット追加。PA11/12 AF9、HSE8MHz、Classic1Mbps/SP75%、6E4要求を6E5へecho、6E6 heartbeat。ハートビートは要求受信後1500ms以内のみで対向なしの無制限送信を避ける。PA6/7 LOWでテープ出力禁止、CANの自動再送なし。既存F405用host scriptは同じ診断プロトコルとして流用。
- build.ps1成功、1500byte write/verify成功。内部silent loopback成功、HSE起動成功、通常モードphase3/fault0。
- CANable試験10要求→10返信全8byte一致、heartbeat11、errorFrames0、USB送信echo10（基板返信と区別）。事後MCU RX10/TXOK21/TXFAIL0/ESR0/FIFO overrun0/echoDrop0、PA7 LOW。最小双方向通信成功、CAN FD非対応のClassic試験。長時間/高負荷試験は未実施。
- 現Flash=can_test_f303、PCのCANable試験はfinally stop済み、基板は要求待ち・テープ出力無効。アニメーションへは戻していない。TAP5 HEXはtape-showcase-confirmed.hexに退避済み。
- ログoutput/bringup/led-2026-11-03/can-{build,flash,roundtrip,after}.log。次はCAN受信コマンドを色/明るさ/アニメーションへ接続する設計・実装。

## 2026-11-04 LED表示v1
- ユーザーのLED仕様v0.3を優先し、通信/表示仕様をdocs/communication/LED_STATUS_V1.mdへ保存。コンタクタ上流給電を維持。実機調整で通信断は橙の奇数/偶数区画交互点灯に確定。
- LED基板へv1（FW0.1.0-dev.2、led-bench/1）を書込み・照合し、CANable全19表示状態と通信復帰を確認。ユーザーが交互点灯を目視採用、表示時約0.04Aと報告。初版本番v2統合/電池計測連携は未了。
- 詳細・検証限界・成果物はfirmware/PROGRESS.mdの同日記録。旧版を残してrelease manifest、source/config/artifact hash、ローカルdeployment履歴を保存。次は区画数/表示調整と中央連携。

## 2026-11-04 LED末端の点灯範囲修正
- 末端未点灯の申告によりLED v1 dev.3へ更新、暫定点灯対象9→12区画（+3）。交互点灯/輝度は維持。write/verify・実行確認済み。詳細はfirmware/PROGRESS.md。末端の目視確認待ち。
- dev.3目視確認追記: ユーザーが末端まで点灯したことを確認。12区画設定で採用、現Flash=dev.3。

## 2026-11-04 ODOM推定出力まで完了
- 受領寸法・既確認の輪符号から機体中心のx/y/yawと速度を計算し、F405へ0.1.0-dev.3を書込み済み。CANableでpose約100Hz/IMU約50Hz/health・品質・raw各10Hzを復号、10秒でCRC/CAN/連番欠落0。車輪手操作・実走精度は未確認。
- 異常count/取得周期は積算拒否とpose invalid、gyroとの旋回差は浮き/滑りの疑い情報。IMUはraw実測と診断まで、poseは輪のみ。FW/codec/寸法・品質設計の入口はdocs/communication/ODOMETRY_STATE_V1.md。成果物と詳細はfirmware/PROGRESS.mdの最新記録。
- 現在ODOM Flash=dev.3（build ac71d16c）、CANable停止・購読待ち、推定とIMU取得は継続。次は中央/USB/WebUIへの接続と精度/融合評価。

## 2026-11-04 ODOM静止試験
- 傾斜姿勢で有効60秒を取得。3輪count/pose変化0、通信欠落/エラー0。既存bias差引き後のgyro単独積分は約0.84°/分。wheel poseには融合していない。温度24.41〜25.03℃、候補bias未適用。
- 詳細はfirmware/PROGRESS.mdとoutput/firmware/tests/odom-static-*/REPORT.md。古いUSBバッファの混入を検出して初回試行を除外、drain後の記録で評価した。次は温まってからのbias再取得と別記録での評価。

## 2026-11-04 暖機後gyro再ゼロ点取得
- F405だけ再起動し既存2秒の自動biasを取得、別60秒で残留gyro drift約0.84→0.43deg（今回約49%減）。wheel pose/count変化0、通信エラー/欠落0。FWはdev.3のまま、boot5、原点リセット済み。
- 残留偏りはあり、次の候補は取得窓を長くして別記録で評価。詳細firmware/PROGRESS.md、要約output/firmware/tests/odom-warm-zero-*/REPORT.md。

## 2026-11-04 机を離した180秒の静止観測
- 10秒hands-off待ち後3分取得、3輪count/pose変化0、通信エラー/欠落0。最初20秒でbias候補を求め、独立60秒で約0.045deg/分、次の60秒で約0.040deg/分を観測。候補未適用・FW dev.3不変。
- 20秒平均温度幅は約0.05℃のみなので温度補正式は作らない。前の0.84/0.43deg/分は机/接触の外乱混入疑いがあり、純粋な温度ドリフトと扱わない。
- 結果output/firmware/tests/odom-isolated-*/REPORT.md、詳細firmware/PROGRESS.md。次は20秒ゼロ点取得のFW採用と別起動検証を候補とする。
## 2026-11-04 駆動初版とCAN FD実機確認
- 駆動G474 unit1へ出力禁止の立上げFW `0.1.0-dev.1` を書込み・照合。本番CAN FD 1M/2M/BRSの状態約200Hzを確認し、ジグ固定中に原点保存、再起動後0度と保持を確認。二重保存/古いboot/未ARM保存を拒否。
- CANableはFD対応CDC/slcanへ更新、全読戻し一致、FD8〜64byteの往復80/80一致。旧gs_usbホストtoolのbackend変更は残件。
- 現版はモーター指令を送らない。本番運転handshake/軌道追従/局所制御統合と実運動検証は未了。ユーザーがジグ取り外しを申告、電源OFFでの取り外しを案内。完了は未確認。
- 仕様 `docs/communication/DRIVE_COMMISSION_V1.md`、成果物 `output/firmware/releases/drive-commission-0.1.0-dev.1/`。詳細・次の作業はfirmware/PROGRESS.mdの同日記録。

## 2026-11-04 駆動の実動作確認成功（最新）
- ユーザーの「動作まで」と前回空走試験を再利用する指示により、7月31日の既存unit_controllerと不変のFlash既定（current4000raw/steer60rpm等）を自作G474＋CAN FDへ接続。raw pulseからのやり直しは終了。共通設定を一箇所へ抽出し元initializer全文一致を検証。
- unit1を浮かせ、wheel30rpm指令→減速停止と、steer相対+45deg→保持→停止を実機確認。両試験とも最終rotor両0・出力OFF、通信欠落/CANerror0。steer最終誤差+0.087deg、過渡overshoot8.261deg。旧host profile/FF未接続のため、前回の追従性能再現/精度合格とは区別。
- 現Flash=`drive_closed_g474` FW0.1.0-dev.1/build aacc66b0/boot7。原点Flash全2KiB不変、fault/AMTerror0、自己test0、観測max tick1ms。購読停止後は停止ラッチ、ゼロ指令継続。詳細/検証限界はfirmware/PROGRESS.md最新節、仕様docs/communication/DRIVE_CLOSED_BENCH_V1.md、成果物output/firmware/releases/drive-closed-0.1.0-dev.1/。
- 次は旧host profile/FFとWebUIをFD/slcanへ接続して同じ操作で使えるようにする。本番epoch/中央3輪/接地は未統合。closed adapter追加独立レビューは結果待ち、初回raw pulseレビューのみ完了。他基板への書込みなし。

## 2026-11-18 Windows上のLiDARカゴ可視化・接続確認
- 目的: RobStride/ODOM-IMU評価準備と並行し、実物カゴの2D走査を表示して見え方を確認。自動検出/制御接続は今回の範囲外。
- WindowsのPnPでHokuyoの同梱INFと一致するVID_15D1/PID_0000をCOM14、Status OKとして確認。測距応答・型番・点列表示は未確認。COM13等の他機器ポートは開いていない。
- UrgBenriPlusは通常のインストール先/登録/実行中一覧とDesktop/Downloads検索で本体を発見できず、リポジトリ内はマニュアルのみ。メーカー最新版配布はログイン画面へ遷移。開発元SourceForgeからの取得も実行ファイルにならず、ダウンロード候補を実行していない。
- 作業用保存先はGit外 `.local/lidar/vendor/`。取得失敗ファイルはインストーラとして使用しない。
- 次: メーカー配布のUrgBenriPlus本体を取得してCOM14で接続し、連続点列を確認。ユーザーがカゴを配置し、高さ/向き/距離を変えて生データと条件を記録する。

## 2026-11-18 メーカーソフト不要のWindows LiDAR表示・実機確認
- 前節のインストーラ待ちは解消。既存Python3.11/pyserial3.5/Tkと同梱公開SCIP2.0仕様で`tools/lidar/hokuyo_viewer.py`を実装。自動USB識別、機器情報/パラメータ取得、GD約10Hz、checksum/echo/点数検査、2D表示、終了QT、生ログ保存に限定。
- COM14のVV/PP/IIでUTM-30LX・センサー正常・初期IDLEを確認。有限3秒試験で28scan×1081点、checksum error0、センサー時刻前進、最後の有効1077点。仕様のdecode既知値と破損checksum拒否も検査。GUIのLIVE40scan/1077validの点列を画面確認。
- 現在GUIを起動したまま。raw保存先`.local/lidar/20261118-161643-197807/`。有限試験は`.local/lidar/20261118-161556-395858/`。`.local/lidar/`を今回.gitignoreへ明示追加。生wire/全距離/メタデータを保存。ファーム/RobStrideポート操作なし。
- 次: ユーザーが実物カゴを配置し、走査高さを縁/側面へ合わせ、カゴ有無・距離・向きを比較。現点列のどれがカゴかは未確定、自動認識/距離精度/ODOM統合は未検証。起動と停止・データ形式は`docs/software/HOKUYO_LIDAR_SETUP.md`へ追記。

## 2026-11-18 LiDAR点密度・回転調整・前方180度表示
- ユーザー指示で前方180°を初期表示に変更。画面上を表示前方として±90°、全270°へ切替可。生ログの全1081点は保持。実機機体の前方と一致する校正は未実施。
- GD約10HzからMD連続(cluster1/skip0)へ変更。有限試験3秒で89scan、各1081点、checksumエラーなし、センサー時刻前進、時刻差ベース32.54Hz、QT正常応答を確認。GUI実表示20.3Hz、前方最新702点/有効1071点、0.25秒5scan重ね描き3510点を確認。40Hz無欠落の検証ではない。
- 半径5mへ拡張、表示点数/実効Hz、回転±90°/微調整、逆さ付け用左右反転を追加。過去点は暗色、最新は明色。重ね描きは空間分解能向上ではなく、動く物/センサーには残像が出る。Trail0で最新のみ表示。
- 現在新GUI起動中、raw保存先 `.local/lidar/20261118-162440-719293/`。有限試験 `.local/lidar/20261118-162418-706218/`。前版は窓を閉じて終了済み。次は物体を動かしセンサー前/左右との対応を実測する。回転だけで一致するか/逆さかは未確定。

## 2026-11-18 LiDAR正面に物がないという申告・切分中
- ユーザーが「LiDAR正面に物がない」と申告。取付角度だけが原因とは扱わない。同梱SCIP仕様4頁の方向図を再確認し、AFRT540/ARES1440の式は図と整合。
- 最新生ログでstep540=159mm、正面±5度は概ね159〜178mm。再起動GUIでもfront raw153mm。描画回転前の生距離が近距離を返す事実は確認したが、物理対象との対応・距離の正しさは未確認。遮蔽物/走査面の傾き/物理正面の認識差/取得側の問題をまだ確定しない。
- 誤解を減らすためTrail既定を0（最新1scan）へ戻し、ステータスにfront raw mmを追加。GUI再起動、前方180°/回転0/反転OFF/Trail0/1scanの画面を確認。現在保存先`.local/lidar/20261118-162753-710207/`。
- 次: ユーザーによる走査窓高さの周辺確認と既知対象の配置で、生距離と方向を対応付ける。カゴ検出・機体校正は保留。

## 2026-11-18 カゴ中心距離約1mのユーザー申告・短時間記録
- ユーザーがLiDAR中心〜カゴ中心を約1mと報告（概数、独立実測ではない）。中心距離と手前表面の測距を分離。
- 最新約9.96秒285scanの全1081点を`.local/lidar/evaluations/20261118-165214-center-approx-1m/`へ抜粋保存。front step540は中央値905mm、標準偏差4.72mm、5〜95%898〜913mm、有効距離コード率100%。summary.jsonに条件と限界を保存。
- これは固定正面rayの繰返しで、カゴ全体の検出率/中心位置精度ではない。カゴROIの独立ラベル/円fit/直径確認は未実施。次は同距離で縁と網面の走査高さを比較、または別距離で再現性を確認する。

## 2026-11-18 直径240mm仮定のカゴ中心推定
- ユーザー指定「底面径約240mmの円柱」を仮定し、tools/lidar/basket_center.pyへ固定半径円推定を実装。センサー正面±15度/100〜5000mm、既知半径2点候補、手前反射条件、15mm支持点、soft-L1最適化。期待距離1mは推定に使わない。10点/45度支持弧/残差RMS10mmの仮受入条件。一般的なカゴ認識ではない。
- 保存済み約1m条件の10秒データを10scanおきに29例推定し、29/29支持成立。中心距離中央値1027.8mm・時間内SD3.51mm、横位置中央値右37.4mm、半径残差RMS中央値6.45mm。真値の独立精測ではなく精度保証ではない。径200〜280mmで最終scan推定距離1008.6〜1045.5mm、ROI/支持許容差の感度も保存。
- 証拠は`.local/lidar/evaluations/20261118-165214-center-approx-1m/`のcircle_fit_initial.json、circle_fit_sensitivity.json、circle-fit-240mm.png。PNGを目視確認済み。合成既知中心3位置、背景混入、全無効の幾何テスト3件PASS、viewer構文検査PASS。
- GUIへ黄色円/中心十字/距離/支持点/残差/fitログを実装済み。ただしWindows画面操作がDwmFlush desktop composition disabled/coordinate geometry unavailableで失敗し、稼働中旧ビューアを閉じられず、新GUIの再起動/画面検証は未実施。現稼働版に中心表示があるとは扱わない。実装ソースは保存済み。
- ユーザーと、実際の走査高さ（オフセット）での径情報があれば仮定を改善できると確認。底面径と走査断面径は別。カゴのテーパー、LiDARの傾きによる楕円断面は未測定。次は走査面高さ/径/傾きと中心の独立実測を記録して誤差を評価する。

## 2026-11-18 カゴ中心約500mm条件の比較
- ユーザーの配置完了「おいたでー」後に新規10秒を取得。稼働中viewerログから抜粋する`tools/lidar/evaluate_basket.py`を追加。センサーポートの再操作なし。reference500mmは結果比較のみ、中心推定へは入力しない。
- 約9.95秒276scanの全点を保存、前回同様10scanおき28例を径240mm/ROI±15°/支持許容15mmで推定。28/28で仮受入条件成立。中心距離中央値530.51mm、時間内SD1.98mm、範囲524.61〜534.98mm、横位置中央値左18.83mm。支持点中央値71、半径残差RMS中央値6.16mm。最終scan正面414mm。
- 前回約1m条件1027.82mmと、両条件とも概数参照から約+30mm。真値/断面径を独立精測していないため、誤差校正値とは扱わず補正しない。最終scanの半径100/120/140mmで中心508.3/529.9/551.4mm。径仮定への依存は残る。
- 保存先`.local/lidar/evaluations/20261118-165657-094800/`。scans/metadata/fits/summary/radius_sensitivityを保存。ライブoverlayは前節同様再起動未確認で、旧viewerの記録を継続。次は走査高さでの実径と中心距離を精測し、固定オフセット/径仮定の影響を分離する。

## 2026-11-18 LiDAR再接続
- 旧viewerはUSB ClearCommErrorで取得停止。Hokuyo VID15D1/PID0000がCOM14へ再認識されたことを確認し、既存SCIP viewerで有限3秒の再接続試験を実施。86scan、最終有効1081点、errorsなし、正常終了。
- 取得停止済み旧viewer PID54432を終了し、現行viewerをPID39200で起動。新ログの1081点/scanと最新データage約0.03秒を確認。画面の目視確認は未実施。
- 有限試験`.local/lidar/20261118-180352-391912/`、ライブ保存先`.local/lidar/20261118-180402-299440/`。径240mm仮定の中心overlayを含む現行ソースで起動。実径/中心精度の検証は従来どおり未了。次は表示と対象配置を確認する。


## 2026-11-20 中央V2・上半身基板の設計データ共有

- 中央V2の現行KiCad回路図・PCB・BOM、上半身のKiCadプロジェクト、各設計仕様とr0.1裸基板製造データを整理。中央V2 Q501はVishay Si4491EDY-T1-GE3。r0.1の製造ZIPは2026-11-07の試作版。
- 中央V2のUSB DFU書込みとRUN LED点滅を実機で確認。Classic CAN 1 MbpsはCAN1/CAN2を個別に各10/10で確認。MATEK I²CはID応答未確認、接続時の給電挙動とハーネスを切り分け中。詳細は firmware/PROGRESS.md の2026-11-20記録。

## 2026-11-28 (ローカルのGit同期)

- やったこと: 手元の追跡ブランチのCAD更新 `3f98090` をmainに取り込んだ。
- 現在の状態: 既存のローカル変更を保持。GitHubは認証が通らず、リモートの最新コミットは未確認。
- 次の作業: GitHub認証後に `git pull --ff-only` で追加の更新を確認する。

## 2026-11-28（全体URDFのLinux側取り込み）

- やったこと: デスクトップの `URDF/differential_swerve_description` から、受け渡しZIPの収録範囲にあるROS 2パッケージ65ファイルを `exports/urdf/differential_swerve_description/` にコピー。コピー元とSHA-256が一致。
- 現在の状態: URDFは `base_link` を根とする22リンク・21 continuousジョイント。URDF/Xacroから参照されるメッシュとXacro includeの存在を確認。デスクトップにある生成済みUSDは今回のインポート対象外。
- 次の作業: 使用先での読み込みと表示を検証する。Git共有時は約248 MiBの車体DAEと既存のSTL除外ルールへの対応が必要。

## 2026-11-28（Isaac Sim 6.1で全体URDFからUSDを再生成）

- やったこと: 前回の `~/projects/urdf_test/isaac-sim/CLAUDE-HANDOFF.txt` と `SIM_FINDINGS_REPORT.md` を確認。10月28日版と同一のURDFをIsaac Sim 6.1のURDF Importerに渡し、ROSパッケージのパスを指定して変換した。車体はフリーベース、自己衝突OFF。11月27日の別Fusion出力ログは孤立リンクで検証FAILのため、今回の入力には未使用。
- 現在の状態: Isaac Simで開く入口は `output/isaac-sim-2026-11-28/differential_swerve_physx.usda`。同じフォルダの `differential_swerve/` を相対参照する。PhysXバリアントを保存し、駆動輪の箱状コライダーを前回試験と同じ半径34 mmの球（車輪ローカルZ=-27 mm）に置き換えた。22剛体・22外観メッシュ・21回転ジョイントの両端と参照ファイルを再読込で照合。ヘッドレスPhysXで仮の水平面に載せ、60 Hzで3秒後に21自由度を取得し、駆動輪3輪の床との距離は絶対値で0.001 mm未満だった。球は横方向に実際のトレッドより張り出す。
- 次の作業: 走行用のシーンで差動連動、オドメトリ、センサーを検証する。今回のUSDは資産単体で、前回の制御レイヤーとフィールドは未接続。

## 2026-11-28（上半身込みのFusion出力をUSD化）

- やったこと: 直前のUSDは足回り版。デスクトップで別に見つかった11月28日Fusion出力 `URDF_description`（検証PASS、30リンク・29ジョイント）を `exports/urdf/URDF_description/` にコピーし、88ファイルの一致と58個のメッシュ参照を確認。Isaac Sim 6.1で変換し、PhysXを選択した入口 `output/isaac-sim-2026-11-28-full/differential_swerve_full_physx.usda` を保存。
- 現在の状態: 30剛体・29ジョイント（固定1・可動28）、旋回/Z/R/グリッパーの形状と関節の種類・上下限を照合。駆動輪は新版URDFの円柱状STL由来のコライダーを保持し、球は使っていない。平面テスト3秒でPhysXは28自由度を認識。オドメトリ輪・スライダーの当たり判定が床に触れ、駆動輪2番は約33 mm浮いた。検証用シーン上だけでオドメトリ系の当たり判定を全て切ると3輪とも接地した（床との差は0.003 mm未満）。作成したUSDでは当たり判定を保持。
- 次の作業: オドメトリスライダーの初期位置・下限・ばねと床からのクリアランスを見直し、3輪の荷重と低速での転がりを確認する。上半身の実機相当の駆動・走行試験は未実施。

## 2026-11-28（上半身付きUSDの接地調整と低速試験）

- やったこと: `output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda` を別レイヤーとして作成。駆動輪の円柱状STL（半径45.73 mm）を、外観トレッドに合わせた半径34 mm・幅24 mmのPhysX円柱に変更。測定輪は外観から求めた半径29.14 mmの円柱状メッシュ（凸包）に変更。測定輪スライダーは全ストローク27.5 mmを維持し、水平面で接地する位置を中心に上17.5 mm・下10 mmへ配置。ばねは従来試験の仮値500 N/m・5 N·s/m、接地位置で250 gf相当のばね力。PhysXのarticulation sleepThresholdを0に設定。
- 現在の状態: Isaac Sim 6.1 / PhysXで上半身付き28自由度を認識。水平面で駆動輪の法線力49.8〜67.7 N、測定輪3.87〜3.92 N（平行にそろえた+X姿勢）を確認。車輪へ直接0.5 rad/s相当を指令し、3秒で+Xに36.3 mm、+Xから35度に29.0 mm進んだ。35度試験の横ずれ0.42 mm、走行末の駆動輪3輪の床との差は0.003 mm未満。車輪速度は約0.23〜0.31 rad/s。試験用ドライブは試験シーンにのみ設定。
- 次の作業: スライダーの実測ストローク・ばね力を照合し、差動駆動とフィールドをつないで評価する。測定輪のローラーによる横方向の自由度は今回の円柱状当たり判定では再現していない。上半身の動作試験は未実施。

## 2026-11-28（GitHub認証・リモート確認）

- やったこと: gioで開いたブラウザーのデバイス認証を完了し、GitHub CLIのキーリング保存とGitのHTTPS接続を確認。GitHubで全状態のPRを検索し0件。origin/mainをfetchした。
- 現在の状態: ローカルmainは3f98090、origin/mainは1a27499で12コミット先行。作業ツリーへの取り込みは未実施。リモートに駆動閉ループ、中央USB/CAN診断、オドメトリの追加がある。
- 次の作業: ローカル差分を整理してからリモートの更新を取り込む。

## 2026-11-28（実機の足回り制御をIsaac Simへ接続）

- やったこと: `simulation/isaac_sim/` を追加。Gitの中央ツイスト配分・操舵軌道を200 Hz、STM32の `unit_controller.c` を1 kHzで実行。USDの操舵軸位置・車輪半径・符号を読んで仮想回転数をフィードバックし、C620電流指令を操舵・駆動関節トルクに換算する。操舵・駆動のPhysX速度上限はSTM32設定から取得。上半身は試験中だけ可動範囲内で保持。
- 現在の状態: 上半身付き・接地調整済みUSDで3秒ずつ試験。0.10 m/s指令で車体+Xに146 mm、+Yに162 mm。+0.40 rad/sで32.1°旋回、並進約2 mm。指令末の実値は0.080、0.088 m/s、0.260 rad/s。ゼロ指令2.5秒後は前進残速0.0027 m/s・横移動残速0.0001 m/s・残留旋回0.010 rad/s。中央ホスト試験・STM32ホスト試験はPASS。起動時設定を共有後もSTM32のDebug BINは同じArm GCCでバイト一致。
- 次の作業: モーターのトルク定数・反映慣性、測定輪の横方向摩擦を実機で照合し、速度追従と停止距離を詰める。試験は平面でのヘッドレス実行。CAN、実機への書き込み、上半身の動作制御は未接続。起動手順は `simulation/isaac_sim/README.md`。

## 2026-11-28（GitHub mainの取り込み）

- やったこと: `main` を `3f98090` から `1a27499` へfast-forwardし、12コミットを取り込んだ。更新が重なった62ファイルの元データは `.git/before-pull-2026-11-28-nkytt2_g/` に退避。
- 現在の状態: ローカルとorigin/mainは同じコミット。Isaac Sim向けのローカル設定変更と進捗追記を再適用。STM32ホスト試験2件とSim制御ライブラリのビルドは成功。
- 次の作業: Linuxの中央ホストビルドは `firmware/src/protocol/drive_can.c` の符号付き・符号なし比較が `-Werror` で失敗する。確認時だけ `-Wno-error=sign-compare` を指定するとホスト試験2件が通過した。

## 2026-11-28（最新RC制御とROS 2 Jazzyランナー）

- やったこと: GitHubから実機RCブランチ `claude/drive-control-2026-11-16` の `6a7fdfa` を取得し、Isaac Simのビルド入力に固定。中央 `rc_targets`・`yaw_feedback` と、STM32の `drive_rc_configure`・`drive_rc_alignment_scale`・`unit_controller` を使用。600 rpmの共通指令上限。旧シミュレーター用設定コピーを廃止し、現行mainのSTM32起動時設定に復帰。
- ROS 2: upstream文書のmini PCローカルランナー仕様を確認し、Isaac Sim同梱Jazzyを使う `simulation/isaac_sim/run_ros2.sh` を追加。既定はDDSドメイン96・同一PC内。`/dsd_sim/cmd_vel`、`/dsd_sim/odom`、`/dsd_sim/clock`、`/tf` を接続。最新指令が250 ms途切れたらゼロ速度指令へ遷移。起動手順は同ディレクトリのREADME。
- 現在の状態: 別ROS 2プロセスから0.16 m/sを指令。2.7秒時点で前進585 mm・速度0.197 m/s、送信停止後5.0秒時点で残速の絶対値0.0013 m/s。250 ODOMフレームとTFを受信。単独試験で横移動333 mm・その場旋回52.8°（各2秒）。上流中央8件、STM32 10件のホスト試験はPASS。
- 次の作業: 接地向け電流FFとシミュレーターの摩擦・モーター定数を照合し、速度の上振れを調整する。実機USB/CAN、F405・LiDAR融合、上半身の動作制御は今回のランナーから未接続。

## 2026-11-28（ROS 2 TFを上半身付きURDFに更新）

- Ubuntu引き継ぎコミット `5ba8522` 内の11月28日版 `URDF_description/urdf/URDF.urdf` と作業ツリーのSHA-256一致を確認。ROS 2ランナーはこのURDFの名前・親子関係とUSDのジョイントを照合し、可動28本の姿勢をPhysXから配信。車体固定リンク `base_link → 139` は `/tf_static`。機体中心の `odom → base_link` は `/dsd_sim/odom` と同じ高さ・3D姿勢・時刻を使用。
- Jazzyの別プロセスから横移動を指令し、TF全30本（odomから機体まで1＋機体内29）を確認。odomからグリッパーまでの探索、駆動輪の回転、R軸の初期位置0.125 m、OdometryとルートTFの一致を確認。
- 次はLiDARとIMUをセンサーとして追加するときに取付TFを確定する。11月28日版URDFに単独のセンサーリンクはなく、今回の配信には含めていない。座標は `docs/control/ROBOT_TRANSFORMS.md` に追記済み。

## 2026-11-28（Isaac SimでOptunaとQ学習の比較ベンチを追加）

- `simulation/isaac_sim/rl_optuna.py` は実機由来の足回り制御に渡す速度指令の倍率をQ学習し、Optunaで学習率・割引率・探索率を探索する。倍率は0.55〜1.25、停止指令はゼロ。既存のPhysXベンチを再利用し、SQLiteの試行履歴・Qテーブル・基準との比較を保存する。
- `--quick --trials 1 --episodes 2` で実際のIsaac Simを使う一連の処理を確認。検証スコアは0.792→0.332、未使用の反対方向指令では両方0.771で改善を確認できず。成果物は `tmp/isaac-rl-smoke/`。ROS 2ランナーの起動も再確認済み。
- 次は学習条件を増やして横移動・旋回・逆方向で評価する。現在のQ学習はIsaac Sim直結で、Isaac Labのタスク登録には未接続。

## 2026-11-28（Isaac Lab 3.0 Early Accessを導入）

- 既存Isaac Sim 6.1と対応するIsaac Labタグ `v3.0.0-EA`（`ae37b02`）を `~/projects/IsaacLab-6.1` に導入。専用 `.venv` へIsaac Sim 6.1.0.0、RSL-RL 5.4.1、Optuna 5.1.0をインストール。
- RTX 5070 Ti上の `cuda:0` でテンソル演算を確認。Isaac Sim PhysX上の `Isaac-Cartpole` 8環境をRSL-RLで1イテレーション実行し、`model_0.pt` を保存。起動ログは `tmp/isaac-lab-cartpole-smoke.log`。
- 次は差動スワーブの制御・USD・報酬をIsaac Labの独自タスクに接続する。現在の差動スワーブ用Optuna試験は別途Isaac Sim直結で動作確認済み。

## 2026-11-28（接地摩擦を振ったOptuna探索）

- Isaac Sim直結のQ学習ベンチに `--friction` と `--holdout-friction` を追加。各指令を複数の仮の接触係数で走らせ、検証では最悪の係数条件の平均スコアをOptunaで最小化する。係数と条件別スコアをSQLiteとレポートに記録する。
- PhysX上で学習・検証の係数0.05、0.85と未使用の係数0.40を使い、前進軸のみ1試行を完走。検証の最悪スコアは0.75031→0.48135。未使用の係数と逆方向を組み合わせた評価は両方0.71249。実機の同定値と学習の汎化は未確認。成果物は `tmp/isaac-rl-friction-smoke/`。
- 次は床・機体構成を記録して、接地時の車輪速度・電流・操舵と独立した車体速度を同期取得し、滑りが出る境界から摩擦の探索範囲を絞る。

## 2026-11-28（12月中旬の運用に向けた改善ループ案）

- ユーザー予定は12月中旬から本格運用。Sim-to-Real／Real-to-Simで実機ログを回す段階はその先。先行準備として、シムの探索結果をCodexが読み、次の試験条件を提案する流れを検討。
- 初期案は `report.json` とOptunaの試行集計をCodexに渡し、比較に使った試行・仮説・次の指令や探索条件をJSONで受け取る。ローカルランナーが許容範囲と試行予算を検証してから次のシム試験を実行する。探索中に参照する検証条件と、採否に使う最終評価条件を分ける。
- 最初の題材は、仮の摩擦を振った試験で検証スコアが改善し、未使用の摩擦と逆方向の組み合わせでは差がなかったケース。摩擦・指令方向を一つずつ変えて差の要因を切り分ける。API呼び出しと自動実行の実装は今後。

## 2026-11-28（Codex提案からシム比較まで2ラウンドを接続）

- `simulation/isaac_sim/codex_loop.py` は既存のOptuna試行と比較スコアをログイン済みCodex CLIへ渡し、指定した候補から選んだ次の試験と理由をJSONで受け取る。ローカルで候補を検証し、同じ物理条件で倍率1.0と保存済みQ方策を比較する。元のUSD・制御・シムコードのハッシュも照合する。
- 実際のCodex呼び出しとIsaac Simで2ラウンド完走。摩擦0.85で方向だけ反転した試験は0.72937で同点。前進のまま摩擦を0.40にした試験は0.76269→0.46909。成果物は `tmp/isaac-codex-loop-verified/`。
- 今回は既存方策を固定した診断。次は方向と摩擦の組み合わせを増やし、同じ形式で探索設定の次候補を提案・再学習する。採否に使う評価条件は診断ループから独立させる。

## 2026-11-28（並列探索と制御改修を繰り返す運用像）

- ユーザーの狙いは、多数のシム試行でスコアを下げ、頭打ちの兆候からCodexが仮説を立て、制御ロジックの変更案を複数試し、その結果を次の探索へ戻す流れ。前項の2ラウンド試験は診断と実行を接続した段階。
- 案として、Isaac Lab内で摩擦・指令・乱数シードの異なる環境をバッチ実行し、Optunaの試行と制御改修案をランナーが管理する。制御案ごとにコミットと独立した試行履歴を持たせ、同じ計算予算・シード・評価条件で現行制御と比較する。
- 固定の検証条件でスコア推移を追い、最近の完了試行での改善が再試験のばらつきより小さくなった段階で、条件別の追従・停止・電流・操舵ログをCodexへ渡す。採否用の最終評価条件は探索・診断から独立させる。
- 現状の差動スワーブは1環境ずつIsaac Sim直結で実行。次はIsaac Labに実機Cコア付きの差動スワーブ環境を接続し、直結の基準と照合してから、RTX 5070 Tiで環境数ごとの処理量を測る。摩擦の範囲は引き続き仮値として扱う。

## 2026-11-28（実機制御をIsaac Labの並列ベンチに接続）

- `simulation/isaac_sim/lab_batch.py` で既存USDを1つのIsaac Lab PhysXシーンに展開。各環境がピン留めした実機由来のC/C++制御状態を個別に持ち、1 kHzのバッチ呼び出し内で中央200 Hz・ユニット1 kHzを維持する。C ABIのバッチと単体呼び出しは、3種類の指令で250周期の電流出力が一致した。
- 前進0.16 m/s・摩擦0.85の1環境では旧ベンチ0.75031、Lab GPU 0.75346、Lab CPU 0.82047。GPUの停止距離は旧0.03960 mから0.04059 m、ピーク電流は3513から3721 raw。旧ベンチとの照合はこの前進1条件で実施。
- RTX 5070 Tiで1・8・32・64環境が完走し、駆動・停止の計測区間で約179・1413・5333・10470環境ステップ/秒。CPUは1環境約3844、64環境約24989環境ステップ/秒。同じ64環境のスコアはGPUとCPUで差があり、同一条件を割り当てた環境間の最大スコア幅はそれぞれ0.114と0.182。集計は `tmp/isaac-lab-batch/`。
- 次は同じバックエンド・環境配置で候補と基準を評価するOptuna接続と、反復測定から頭打ちを検出する集計を追加する。現時点の並列ベンチは固定制御を測る段階。

## 2026-11-28（Isaac Labのドメインランダム化）

- `lab_batch.py --randomize` は各環境に接地摩擦とC620電流→トルクの換算倍率を割り当て、指令は前後進・左右移動・左右旋回を均等に配置して大きさを振る。初期範囲は摩擦0.25〜0.85、トルク倍率0.90〜1.10の仮値。シード・範囲・実際の環境別条件をJSONへ保存する。
- CPUで24環境を同じシードで2回走らせ、条件とスコアが全件一致。別シードで条件が変わること、GPUでも同じ条件の24環境が完走すること、従来の摩擦固定ケースの全指標が一致することを確認。CPU/GPU間には同じ条件でもスコア差がある。結果は `tmp/isaac-lab-randomization/`。
- 次はOptunaの候補間比較で環境配置とシードを共用し、別シードの評価結果を使って頭打ちと汎化を確認する。実測同定後に探索用の物理範囲を見直す。

## 2026-11-28（夜間探索・昼の実機試験・Real-to-Simを接続）

- `simulation/isaac_sim/campaign.py` を追加。Optunaで速度指令倍率を並列評価して試行をSQLiteに保存し、Codex CLIが途中・エラー時・終了時の集計を監視する。別シードの同一配置で最良候補と基準を比較し、日中用の試験指令・計測テンプレートを出力する。
- Real-to-Simは日中の前進・横移動・旋回の基準ログで摩擦とトルク換算倍率を絞り、独立の後退ケースで旧レンジの中央値との改善を確認する。承認条件を満たした範囲を翌晩の `--calibration` へ渡せる。
- 短縮試験で2候補の並列探索、実際のCodex途中・終了レポート、日中用8指令の出力を確認。模擬計測では摩擦0.85・トルク倍率0.90を選び、後退の誤差が0.01971→0.000077に低下。新しい範囲で翌晩相当の短縮探索も完走。成果物は `tmp/isaac-campaign-verified/` と `tmp/isaac-campaign-next-verified/`。
- 8時間連続運転と実機ログでの同定は未実施。現在は昼の操作・ログ入力を手動で行い、夜間は速度指令倍率を探索する。将来の制御コード改修の自動比較は次の段階。

## 2026-11-28（夜間探索を起動し、実機モーションCSVの集計を追加）

- 22:43 JSTに `dsd-campaign-20261128-night.service` を開始。シムはCPU、1候補24環境、2候補同時、探索時間上限8時間。30波ごとおよび開始・終了・エラー時にCodexが監視する。出力先は `tmp/campaign-20261128-night/`。初回監視と探索が進行していることを確認済み。
- `simulation/isaac_sim/summarize_real.py` を追加。指令開始と同期した車体位置・速度のCSVから、シムと同じ50 ms刻みで追従・停止RMSと停止距離を集計する。繰り返しごとのばらつき、CSVハッシュ、床と機体構成を残す。
- 模擬の8試験×2反復で期待値と一致し、欠測ログをエラーとして検出。生成したJSONをReal-to-Simへ渡してシムによる再同定処理の完走を確認。実機操作と生ログの同期は現場作業。

- ユーザーがPC作業を続けるため、夜間探索サービスを停止。SQLiteに完了28試行を保存し、中断2試行は再開時に失敗扱いへ移す。再開はユーザーの指示待ち。

## 2026-11-28（上半身の旋回・スライド干渉プレビュー）

- 11月28日全体URDFにはθ/Z/Rの関節TF・上下限と上半身の粗いコリジョン箱があり、物理リミットJ501〜J506の取付TFは未収録。既存の足回りベンチは上半身を保持する。
- `simulation/isaac_sim/upper_motion.py` を追加。URDFの箱と `base_link` 基準の禁止箱でθ/Z/Rの指令経路を照合し、上下限または干渉で拒否した場合は直前姿勢を保持する。関節状態と仮想リミットを含むJSON、運動学プレビューUSD、任意の可動域サンプルを出力。物理スイッチの取付が分かれば親リンク付きのUSDフレームを追加できる。
- 例題では始終点とも離れている旋回が途中で仮の禁止箱に触れるため拒否。Zを100 mm上げて旋回すると通過。R=0.505 m指令はスライド板とグリッパーの既存箱が干渉するため拒否。範囲外の旋回も拒否。Isaac Simで生成USDの読み込みと時間変化を確認。成果物は `tmp/isaac-upper-motion/`。
- 隣接リンクのガイド・支持部は粗い箱同士が重なるため判定から除外。実機の可動域を決めるには、実スイッチとストライカーの取付座標、隣接リンク用の細分化したコリジョン、PhysXでの動的追従を詰める。夜間探索は停止中。

- 追確認でAH74505の筐体と `PLUNGER_OP_NOMINAL` の形状を全体USDから抽出。車体 `139`・昇降支柱 `z_frame_3`・昇降板 `aluminium_plate_2_1` に各2個、合計6個。各プランジャの親リンク座標と形状の出典は `tmp/isaac-upper-motion/switch-meshes.json`。独立したURDFフレーム、J501〜J506への確定対応、作動点は別途確認。

- AH74505の押し面と移動部品の形状をCAD上で照合しJ501〜J506を割り当て。Zの初回接触はJ503 −157.242 mm、J504 +201.508 mm。Z上側では昇降板の部品12が `z_striker`（+306.508 mm）より早く触れる。RはJ505収納 +306.336 mm、J506伸展 −66.690 mmで、CAD接触間は373.026 mm。RのURDF座標は伸びると減る。
- 上半身のシム用ガードとPhysXの別オーバーレイへZ −156〜+200 mm、R −65〜+305 mmを反映し、6個のCADプランジャ面フレームを追加。θは部品8の接触からJ端を照合したが、原点と連続角範囲の制限値は確認待ち。実機スイッチの導通点は要実測。成果物は `tmp/isaac-upper-motion/reconciled*.usd*`、数値とCAD出典は `simulation/isaac_sim/upper_limits_2026-11-28.json`。

## 2026-11-28（CADのモーター・伝達から上半身の動力学試験）

- FusionとUSDからθ/ZにDAMIAO DM-S3519-1EC、RにM2006 P36＋C610、グリッパーにDS3225 270°を確認。θの外部伝達は32歯→90歯、Zは3 mmピッチ32歯の固定ベルトモデル、Rはモジュール1・36歯ラック。メーカー出力軸の定格に外部効率0.90を仮定し、軸の連続上限はθ8.86 Nm、Z206 N、R50 Nとした。
- `simulation/isaac_sim/upper_actuator.py` に固定車体でθ/Z/Rへ力・トルクを入れる試験を追加。可動域・禁止箱の経路確認、5 msの制御、1 msのPhysX積分、速度に応じたトルク制限、重力補償、位置・rpm・トルクのログを用いる。粗いCADプロキシの自己接触は元モデルと同様に無効にし、干渉ガードで経路を判定する。
- 定格速度相当の20%設定でZ 100 mmが1.10 s、θ 65°が0.80 s、R 140 mmが1.20 sで整定。規定外のR 340 mm指令は拒否し、残る復帰を含む5指令が完了。PhysXの50 Hzログと再生USDは `tmp/isaac-upper-actuator/`。
- 実機データは未照合。効率、粘性抵抗、制御ゲインは試験用仮値。DS3225は5 Vの仕様を記録し、ホーンからURDF直動スライダーへの機構が未確定のため試験中は保持。夜間探索は停止中。

## 2026-11-28（グリッパー0/1とRスライダーのカメラ）

- ユーザー指定でサーボをDS3225 180°版に修正。URDFの60 mmストロークを維持し、0→0 mm、1→−60 mmに割り当てた。位置ドライブで両端を往復し、経路判定にはグリッパーの実際の位置も使う。PhysXのログで0→−60→0 mmを確認。
- CADからWaveshare OV4689 4MP USB Camera (A)を確認。レンズ面の座標と光軸を元にRリンクへ下向きRGBカメラを追加。公称92°を対角画角として扱い、画像の上下と実機画角の校正は保留。
- Isaac Simではカメラ付きUSDを生成。ヘッドレスRTXの継続取得では空フレームが出たため、MP4は同じUSDをBlenderの別プロセスでレンダリングした。672×380、8 fps、46枚をデコードし視点変化を確認。成果物は `tmp/isaac-upper-camera/`。

## 2026-11-28（φ65 mmボール、かご、カメラ円検出）

- 公開時の見通しを優先し、新規のフィールドと認識コード、レイアウト、使用方法を `simulation/isaac_sim/perception/` にまとめた。シム全体の入口は `simulation/README.md`。動画・画像・試行成果物はGit管理外の `tmp/` に保存。
- フィールドUSDにφ65 mmボール3球と、内寸150×150 mm・高さ75 mmの仮のかごを置いた。OV4689の既存カメラ軌跡で46フレームをレンダリングし、OpenCVによる橙色マスクと円形度で候補を検出。28フレーム・42件の検出があり、42件の中心が対応するCAD投影の10 px以内、最大4.72 px。3球目は今回の動作では検出に至らず、途中フレームで機体に隠れることを確認。実機の色しきい値は現場映像で調整する。
- ユーザー指定で注釈付き動画と画像を生成し、`xdg-open` で既定アプリに渡した。成果物は `tmp/isaac-perception/`。

## 2026-11-28（シム開発の区切りとローカル保存）

- 再開入口は `simulation/README.md`。11月28日版のURDF/USD、足回りとROS 2、Isaac Lab並列探索、夜間キャンペーン、上半身のリミット・駆動シム、OV4689とφ65 mmボール検出までを保存。
- 夜間探索はユーザー指示で停止中。完了28試行、中断2試行。自動再開の予約なし。次はユーザーの再開指示に合わせて探索を継続し、実機検証では独立した車体速度と指令の同期ログを使う。カメラのライブROS 2配信と実機画像での認識は後続。
- シムと生成済み成果物のローカルチェックポイントは `~/projects/DSD-session-checkpoints/2026-11-28-isaac/`。元作業ツリーのステージングは行っていない。

## 2026-11-28 関東春ロボコン2027の競技フィールドUSD

- フィールド図1.00とルール2.00から、7.000 × 6.924 mの床、木枠、テープ、白いφ20 mmプラント30枚、サプライ30球、キャンプ2個、フロント4個を作成した。[フィールドUSDと寸法](simulation/isaac_sim/fields/README.md)
- 床はロンリウム想定で静摩擦0.60、動摩擦0.50。かごは指定品N-7876の公称外径295 mm、高さ350 mm、質量750 gを反映し、底径と網目は商品写真から概算した。
- USDの配置・物理材質の読み戻し、俯瞰と商品写真に対する形状照合、Isaac SimのPhysXで床への接地とフロントへのボール落下を確認済み。次は車体シーンへ参照して走行・把持を評価する。かごの実寸モデルが入手できた段階で差し替えられる。

## 2026-11-28 競技フィールドでOV4689のかご・ボール円検出

- 前回のOV4689付き上半身動作USDと競技フィールドUSDを合成し、フィールド全体の相対位置を変えた3視点を同じカメラ軌跡でレンダリング。RGBから赤青ボールの円と第2フロントの開口縁の円を検出した。かごは画角に収まらないため、銀色の弧から画面外の中心も推定する。
- 各46フレーム（672 × 380、8 fps）で、赤37件／23フレーム、青37件／23フレーム、かご6件／6フレーム。USD投影との最大中心差は順に3.42、4.09、12.34 px。旧橙色検出のJSONは変更前と一致。動画・画像・計測結果は `tmp/isaac-competition-perception/`、再現手順は[カメラ認識試験](simulation/isaac_sim/perception/README.md)。
- 次は、他の視点と実カメラの映像で、かごの短い弧・ボールの遮蔽・照明変化に対する検出を評価する。

## 2026-11-28 円検出映像のかご配置を修正

- 元の3視点はかごと機体のCAD境界が重なるため撮り直した。かご用は同じカメラ取付位置でZ=195 mm、R=295 mmから旋回するPhysX軌跡を生成。赤青は元の腕軌跡を使い、フィールドの向きを変えた。
- 全収録姿勢のCAD境界箱と全かごの外径円柱を照合し、合成時に5 mm未満を拒否。修正版の保守的な最小隙間はかご視点18.8 mm、赤青視点は各317.8 mm。旧版3視点が拒否されることも確認した。
- 新映像はかご8件、赤青各38件。USD投影との最大中心差はかご20.09 px、赤4.25 px、青4.66 px。動画・俯瞰画像・計測結果は `tmp/isaac-competition-perception-clearance/`。実カメラでの評価は次工程。

## 2026-11-29 夜間のIsaac Lab探索を再開

- ユーザーの指示で00:33 JSTに `dsd-campaign-20261128-night.service` を再起動。入出力モデルと制御ライブラリのハッシュを前回設定と照合し、同じ `tmp/campaign-20261128-night/study.sqlite3` を使用した。
- 前回の完了28試行を引き継ぎ、中断した2試行は失敗として記録。再開後の最初の2試行で完了30まで進んだ。CPU・1候補24環境・同時2候補、探索は再開から最大8時間。終了後に別シードで基準と最良候補を比較する。

## 2026-11-29 夜間探索完了と別シードの比較結果

- 08:34 JSTに正常終了。完了3,988試行で最良は試行3490の速度指令倍率0.750148（探索範囲0.75〜1.25）。前後・左右・ヨーの通常指令を一律に掛け、追従誤差は元の目標に対して算出。摩擦0.25〜0.85とトルク換算倍率0.90〜1.10は試験条件として振った。
- 別シードの同一24条件のペア比較で、倍率1.0→0.750148は総合スコア0.5810→0.3646（37.3%減）、正規化した追従RMSの平均0.574→0.482（15.9%減）、停止中速度RMSの平均0.373→0.281（24.8%減）、停止指令後0.5秒の平均XY移動量19.6→14.5 mm。20/24条件で各条件のスコアが改善し、両設定とも失敗0。試験データは `tmp/campaign-20261128-night/holdout-*-sim.json`。
- 倍率は探索下限付近。実機の検証は未実施で、比較指令と計測テンプレートは同フォルダーの `day-tests.json` と `day-measured-template.json`。

## 2026-11-29 駆動基板のステア制御ゲインを優先

- 上位指令倍率に先立ち、STM32駆動基板のステア角・角速度ループを調整する方針。Isaac LabにRC制御コミット6a7fdfaaの `unit_controller` を1 kHzで呼ぶ試験を追加。同じ操舵軌道を入力し、停止・回転の両条件で角度と電流を測った。
- 16候補×6条件を選別し、独立10条件で角度RMS 1.411→0.338°、平均整定0.578→0.483 s、最悪整定0.788→0.608 s。最悪オーバーシュート0.172→0.099°、ピーク4000 rawは両方同じ、平均飽和時間0.473→0.474 s。候補は角度P 5.5、動作中角度P 3.5、角速度PI 180/50、制動P倍率1.5。
- 車体レベルの別24条件では倍率1.0で総合スコア0.581→0.574、車体速度追従RMSはほぼ同等。旧シムAPIの電流出力は合成入力2,000サンプルで従来ライブラリと一致。候補はシムで再現済み。実測ログと比較し、次に実機の低速操舵で段階的に確認する。成果物は `tmp/isaac-steer-tune/`。

## 2026-11-29 ステアの速度帯別ゲインでセンサー遅延時の追従を改善

- 前回のステア候補を基準に、加速・制動フィードフォワードと速度帯別の角速度Pをシムで比較。固定の角速度P=180では、3 ms遅延を入れた一部の条件で操舵後の振動が残った。候補は角速度P=92（0 rpm）→128.8（60 rpm以上）を既存のスケジュールで補間し、動作中角度P=4.9、制動フィードフォワード=0.50、制動時P倍率=1.35。
- 新規12条件（遅延0〜3 ms）の比較は、平均追従RMS 0.453→0.360°、整定9/12→12/12、共通9条件では平均0.410→0.401 s。平均電流飽和時間0.603→0.352 s、最大4000 raw。最悪オーバーシュート0.759→0.848°。飽和時間は各軌道の評価窓だけを集計するよう修正し、従来10条件は再実行で0.448→0.449 s。
- 新候補と再現条件を `simulation/isaac_sim/` に保存。波形と比較ログは `tmp/isaac-steer-feedforward/`。実機のセンサー遅れ・振動を計測し、同じ基準で候補を比較する。ファームへの適用と書込みは未実施。

## 2026-11-29 車輪・ステア同時指令のひし形包絡の検証

- ユーザー指定で、ステア単軸から車輪・ステア同時指令へ評価対象を変更。固定車体のPhysXで全3ユニットに、モーターA/B座標の7×7点を正負両方向で入力した。現行操舵90 rpm枠とモーター上限で決まる全包絡を切替可能。後者はシム内だけ341.1 rpmまでの操舵指令を試す。
- 角速度、車輪PI、定常摩擦FF、飽和時の積分戻しを調整。3 ms遅延、ステア0.12/車輪0.07 N·mのモデル負荷で、通常422.1 rpm包絡47/49、保護469 rpm包絡43/49が追従・整定・回転数条件すべて通過。両包絡とも49/49で整定。保護包絡ピーク468.7 rpm、電流上限4000 raw。
- 保護包絡の未通過は純駆動正逆とその近傍。純駆動1364 rpm指令は負荷あり約1128 rpm、接触無効・無負荷でも定速2秒を通じて4000 rawに達し約1145 rpm。次は高回転域のトルク換算と回転抵抗を実測に照合し、純駆動側を詰める。候補は固定治具用。実機の上限・ファーム書込みは未変更。ログと分布図は `tmp/isaac-steer-max-rpm/`。

## 2026-11-29 高回転のシム剛体上限を修正・49点再検証

- 7月7日の空走ログを再集計し、純駆動実測が正逆約1363 rpm、終盤の差動電流指令約197〜231 rawであることを確認。旧PhysX治具の約1145 rpm頭打ちは、車輪剛体の既定角速度上限で再現。治具内で剛体上限に数値上の余裕を与え、同じ制御・同じ4000 raw上限で無負荷約1365 rpm、定速飽和率100→0%を確認。
- 修正後の車輪FF倍率0.10で、保護包絡469 rpmの7×7点が3 ms遅延・モデル負荷を含め全49点通過。別の負荷・遅延条件および1.2秒ランプでも各49/49、最大モーター回転数468.9 rpm未満。純駆動の負荷あり定速平均±1363.25 rpm。通常計画包絡も49/49。空走500〜約1363 rpmの7比較点で、等価抵抗0.04 N·mのモデルと実機電流指令の差は約20 raw RMS。
- 結果は固定治具のシム評価。新候補の実機接地・連続高負荷は未検証。次は同じ試験条件の実測電流・速度から負荷モデルを詰め、包絡上の点間を移動する軌道も評価する。ログと合否マップは `tmp/isaac-envelope-high-rpm/`。

## 2026-11-29 右壁基準の直動試験をUbuntuのPhysXでリハーサル

- 共有実機記録 `ad76bab` から、20 rpm・35 cmでの往復完了と、45 cmの往路で単発欠測から復帰し折返し待機で連続2欠測停止した経緯を確認。Ubuntuには最新の現地生ログが未同期。
- `simulation/isaac_sim/right_wall_straight.py` で実機側の試験状態機械・壁フィット・方位保持・並行操舵を使い、接地したPhysX機体のSTM32制御へ各輪の目標を入力する。舵合わせ、折返しと帰着の静止待ち、障害物・欠測時の判定とゼロ指令を記録する。試験計画とログはケース別に保存。
- 20 rpm計画の4ケースはすべて期待どおり。35 cmは始点前方3.3 mmで往復完了。45 cmの往路1欠測はF405で継続し25 ms後に復帰して往復完了。折返し待機中の連続2欠測は2枚目を受けた周期で停止し、復路指令ゼロを維持。前方障害物は26.9 cmで検知、5 ms後に指令ゼロへ移行。集計と比較図は `tmp/right-wall-straight/review-2026-11-29/`。
- 共通ランナーの既存44テストを通過。既存のTwist経路は旧ブリッジと合成入力2,000周期の電流出力が一致。実機操作・書込みなし。次の現地試験では現地プロファイルと生LiDAR/F405ログを使い、右壁フィットの棄却と励磁OFFの読戻しを照合する。

## 2026-11-29 右壁直動の実機地図をIsaac Simに取り込む経路

- ROSの地図YAML・PGMから、メートル単位の床・占有セルの衝突形状を持つUSDを生成する。直動ランナーに地図上の機体始点と機体基準LiDAR取付を入力し、同じ占有グリッドから模擬スキャンを生成する。観測がないセルからは反射を作らない。
- 10 mmの合成地図で、原点オフセットと90°のコース方位を使った3 m・4.5 mの静止照合を確認。13地点・19地点で右壁を追跡し、前方を塞いだ地図は試験前の照合で検出。座標、未観測、占有セルのUSDへの変換に関する単体3件を通過。
- 同じ合成地図をPhysXへ配置した35 cmの往復は、計画の往路20 rpm・復路10 rpmで完了。帰着は始点前方4.2 mmで静止。3 m・4.5 mは静止スキャンの照合まで。成果物は `tmp/real-to-sim-course/`。
- 実機地図の本体と走行ログはUbuntuで未確認。次はMini PCの地図ペアでUSDを生成し、保存した床印の機体姿勢・LiDAR取付を使って、3 mの始点と折返しの実測スキャンを照合する。手順は `simulation/isaac_sim/README.md`。

## 2026-11-29 Isaac Simのキーボード手動走行

- ユーザー指定でキーボード操作に切替。追従カメラ付きのIsaac Sim画面から、Spaceを押しながらWASDで並進、Q/Eで旋回する。Space解放とフォーカス喪失で指令ゼロ。
- 接地したPhysXの同じ足回り制御を使って起動。機体の表示、キー入力による走行とゼロ指令への復帰を確認し、手動操作用にウィンドウを残した。再起動手順は `simulation/isaac_sim/README.md`。
- 初回の画面上で日本語IMEが走行キーの連打を文字として拾っていたため、手動走行ウィンドウをX11のキー状態の直接取得に変更。追従中の動きを読めるよう床の1 m目盛りを追加。再起動後に入力で位置が変化し、停止指令へ戻ることを確認した。
- 上下バウンドと前進時の舵角について、キーボード操作を共通の並行操舵・旋回軌道に接続。前進は全輪0°、3輪が±5°に揃ってから駆動。駆動タイヤは同じ中心と半径34 mmの球接触で近似した。
- 同じ旋回→前進および横移動→前進の入力で、車体Zのピーク間振幅は8.43／9.40 mmから0.1 mm未満。全輪の前進舵角±5°到達は0.38／0.50秒（シム時刻）。別走行の実リンク軸と角速度を検証し、舵角は各+0.04／+0.04／+0.06°、全輪+233.8 rpmで機体+Xへ転動。実機のLiDAR正面は機体+Xと一致する記録を確認。比較ログは `tmp/isaac-keyboard/`。
- 11月28日版USDのHokuyo光学窓と背面形状を外形図と照合し、正面はCADの−Yと確認。キーボードの走行座標をCADから−90°回して、Wと全輪の前進舵をLiDAR正面に揃えた。各ホイールの実リンク軸・回転を確認し、前進時の転動方向の前方成分はいずれも+1.0。画面の緑矢印は同じ正面を示す。
- 手動走行に限り接地更新を10 ms、駆動基板コアは同じ観測に対して1 ms×10回・平均トルクとした。GUI計測は5 ms版の約0.3〜0.4×から起動後の実操作で1.00×に到達。直進0.5 m/sまで約0.30秒、停止入力から0.05 m/s未満まで約0.38秒（シム内）。5 msの接地比較で摩擦係数0.20→0.75は加速約0.05秒、停止約0.07秒の差。ログは `tmp/isaac-keyboard/`。
- キーボードの車輪指令上限を画面のスライダーで0〜600 rpmに可変化。W＋E/Qは共通の並行操舵＋ヨー混合で右/左カーブ、W＋D/Aは斜め移動。旋回分を含めた3輪指令は同率で縮小する。
- PhysXで右カーブ200 rpm設定時に前進0.710 m/s・右回頭30.06°/s、曲がったまま80 rpmへ落としたときに前進0.271 m/s・右回頭11.37°/s。左カーブ、前右への斜め移動、右その場旋回、0 rpmへの変更も確認。全サンプルで各輪の速度指令は設定値以内。ログは `tmp/isaac-keyboard/curve-rpm-probe.log`。
- ユーザー指定でキーボード操作の車輪指令上限を1200 rpmに拡大。床を160 m四方へ広げ、Rで始点・速度・操舵制御をリセットできる。
- 同じ前進入力を3秒間与え、600 rpm指令で前5.42 m・右0.34 m・ヨー−1.99°、1200 rpm指令で前7.92 m・右0.47 m・ヨー−2.35°。最後の0.5秒の各輪平均は600 rpm指令で648.8〜649.7 rpm、1200 rpm指令で1253.3〜1268.6 rpm。車輪指令の上限は両ケースとも確認済みで、PhysXの実回転には上振れが残る。計測は `tmp/isaac-keyboard/straight-{600,1200}rpm.json`。
- キーボード並進に既存RCランナーと共通のネイティブ方位保持を接続。PhysXのヨー角・角速度から補正を計算し、並行操舵ミキサーへ渡す。曲線入力・停止で解放し、次の並進開始時の向きを取り直す。右カーブ後の再捕捉、停止、後退、Rリセットを確認。
- 3秒の前進比較で、600 rpmの帰着右ずれ34.1→13.2 cm、最終ヨー−1.99→+1.06°。1200 rpmで右ずれ46.5→9.9 cm、最終ヨー−2.35→+0.53°。全サンプルで車輪指令は設定上限以内。方位保持はシム姿勢による比較で、右壁を使った横位置補正や実機データ照合は未実施。出力は `tmp/isaac-keyboard/heading-hold-{600,1200}rpm.json`。

## 2026-11-29 夜間試行に高速直動の方位保持を追加

- ユーザー操作で方位保持の不足を確認。600/1200 rpm、前後進、試験用の摩擦2条件で、方位保持なし・現行・ネイティブヨー角速度フィードバック等の候補を比較するバッチを `simulation/isaac_sim/heading_hold_trials.py` に追加。走行中の最大ヨー・最大横ずれ・加速中の車輪速度差を採点し、別の摩擦3条件で再試験する。
- 600 rpm・摩擦0.35の予備試験では現行の方位保持によって最大ヨー偏差2.63→1.08°、最大横ずれ5.1→17.7 cm。方位と横位置は両方で改善を判定する。候補はキーボードの走行設定に未反映。夜間用の全条件バッチは未開始。

## 2026-11-29 接地キーボードシムのアーム操作

- Space＋U/JでZ、I/KでR、O/Lでθ、Gでグリッパーを操作。WASD/QEの足回りと同時入力できる。Rは足回りとアームを初期姿勢へ戻す。CAD上半身プロファイルの可動範囲と干渉チェック、定格から求めた力上限を使う接地PhysX位置ドライブで実装。
- 接地PhysXでZ上昇・上限、Rの伸長、θ旋回、グリッパー両方向、走行しながらのZ上昇と目標のリセットを確認。キーボード画面に操作キーと実際の関節位置を表示。
- ユーザー指摘により、11月28日版シム用上半身プロファイルのグリッパー範囲を0〜+60 mmに修正。手動操作、固定台の動力学試験、およびPhysX出力の範囲が同じプロファイルを使う。接地試験と固定台試験で+60 mmに達して0 mmへ戻ることを確認し、手動画面を更新した。
- 手動アームでθ−166°、Z−94 mm、R+3 mm、グリッパー+60 mmの姿勢を確認。粗い衝突箱では通ったがUSDの詳細メッシュではRレールと車体の交差を再現した。昇降板・Rレール・グリッパーと車体の詳細メッシュを指令前に経路照合し、Z位置ドライブの自重による約9 mmの沈み込みを見込んで15 mm低い位置も検査する。
- 同じ姿勢へZを下げ直す接地試験で、Rレールを車体から約11.6 mmの間隔で停止し、上げる入力で退避できることを確認。結果は `tmp/isaac-keyboard/chassis-mesh-guard-final.log`。

## 2026-11-29 夜間の直進試行をF405と駆動基板の調整へ変更

- F405は手元のCの方位推定コアを使い、模擬ジャイロの50 Hz、50 Hz＋時定数20 msのLPF、100 Hzを比較。駆動基板は現行、ステア候補、車輪PI・定常FF・積分戻しの2候補とその組み合わせ。中央の方位保持は現行値。前後進・摩擦2条件・600/1200 rpmの144試行に続き、別の摩擦条件で選出結果を確認する。
- 600/1200 rpm前進の予備36件は終了コード0、車輪指令の上限違反0。100 Hz＋ステア候補の1200 rpmでは最大ヨー4.08→1.01°、横ずれ44.3→8.2 cm。600 rpmの横ずれは6.4→10.5 cm。1200 rpm時の観測ピークは1278→1287 rpmで、観測回転の上振れが残る。独立条件と実機は未検証。予備結果は `tmp/straight-f405-monitored-final-smoke-165656/`。
- Codex App Serverを既存のChatGPTログインで接続し、進捗・終了時の日本語要約を受信。実行中の集計値を2分ごと、10分間進捗が止まった時点、終了時に渡す。シムが候補を決め、失敗と要約をローカルファイルに残す。
- ユーザー指定で夜間試行を11月29日22:00から同日24:00（11月30日00:00 JST）へ変更。旧タイマーを停止し、`dsd-straight-f405-20261130-midnight.timer` の次回起動時刻を確認した。出力は `tmp/straight-f405-20261129-night/`。次は本試行が独立条件でも直進性を改善したか、観測回転の上振れも含めて確認する。実機ファームの書込みは未実施。

## 2026-11-29 上半身基板での先端経路生成を検討

- 上半身F405が先端目標を受け、車体との干渉を避けるθ・Z・R経路を生成する構成を検討。既存URDF/USDからリンク別の簡略衝突形状を用意し、基板側は直接経路と退避姿勢を経る候補の全区間を判定する案。既存シムで確認したのは手動指令の干渉ガードまで。
- 次は既知のRレール干渉姿勢を含めてシム上で簡略形状による経路判定をUSD詳細メッシュに照合し、F405上の最悪計算時間を測定する。経路生成は今回未実装。

## 2026-11-29 自己位置推定の平行壁走行で改善ループ

- 模擬走行の前後進・4乱数種で従来の全26走査棄却を再現。壁法線変位・yawに限定した再照合を追加し、部分補正を状態に明示。全104走査で部分補正を採用。
- 横位置RMSEは43.3 mmから5.4〜7.7 mm、yaw RMSEは1.19°から0.158〜0.180°。壁沿い位置は直接補正できず、RMSE 19〜20 mm。次は地図と実壁の形状差を含む同期ログで部分補正を評価する。
- 部分補正ゲイン0.5・0.75・1.0を比較。独立ノイズでは1.0が最良だが、別seedの走査単位の相関誤差2条件では横位置RMSEの最悪値が順に14.9、17.0、20.3 mmとなり、初版ゲイン0.5を採用した。再現は `python -m simulation.isaac_sim.localization_corridor_trials --gain-sweep`。

## 2026-11-29 上半身先端経路のシム照合

- URDF/USD由来の簡略形状で先端XYZから経路を生成するCコアを実装。低い位置での直接旋回を拒否し、Zを上げた3区間の迂回を生成して詳細メッシュで照合した。F405向け出力なしベンチはビルド済み。次は基板での計算時間測定と実機の座標・追従余裕の確認。詳細は `firmware/PROGRESS.md`。
- 接地PhysXで0.35 m自動往復を新規実行し、帰着・停止を確認。走行ログを60 ms遅延で再生し、944走査採用、位置RMSE 0.44 mmを再現。走行指令は既存ランナー、自己位置推定はログ再生で評価。走行・比較・ゲイン試験ログは `tmp/localization-physx-zGBSyc/`。

## 2026-11-29 上半身3軸の原点出し

- Z上端→R収納→θ時計回りで二度当てする共有Cコア、モーターCAN換算と速度PIを実装。模擬CAN閉ループで3軸原点出しと異常停止を確認、F405ライブラリをビルド。次はJ401実受信と原点・保持条件を照合する。詳細は `firmware/PROGRESS.md`。

## 2026-11-29 夜間直進試行の監視をResponses APIへ移行

- 予約済みサービスが読む監視スクリプトを更新。進捗・停滞・終了の集計を同じ形式で送り、模擬APIで日本語要約の保存と未完了応答のエラー記録を確認。
- 次は作成済みキーを夜間サービスから参照可能にして、既存の予備試験結果で実APIの要約とモデル利用権限を確認する。

## 2026-11-29 大会フィールド上の自己位置推定・走行検証

- 関東春ロボコン2027のUSDに接地した車体を、第3トレンチへ赤・青側から閉ループ駆動。2回実行し同じ結果を確認。木枠のみの地図とフィールド衝突形状への模擬LiDARで、位置RMSEは赤56.1→6.0 mm、青57.7→4.8 mm。
- 往路0.85 mの終端整定に両側とも未達。16秒時点で目標との距離は赤52 mm・青114 mm、復路未実施。初期位置の水平走査を85.5→95.5 mmにすると木枠反射250→0本。次は終端制御と実走査高さを検証。詳細は simulation/isaac_sim/fields/README.md、ログは tmp/competition-localization/verified.json。

## 2026-11-29 大会フィールドの車体経路生成の進め方案

- 第3トレンチ入口の既存往復試験を基準に、直線の速度計画と終端追従を先に評価し、その後に車体外形を考慮した複数区間へ広げる案を整理。今回は相談のみで、実装・追加試験・設計確定はなし。
- 次の試験案は赤青で同じ条件を用い、沿線・横方向の誤差、指令と実速度、各輪の操舵応答を比較すること。

## 2026-11-29 競技シーケンスの作戦検討

- ルール2.00とフィールド図1.00から、キャンプ収納による搭載回数、フロントの完全進入、相手搭載時の退出を整理。内側2本を候補に、初回収納後すぐ運ぶ案と先に2回収納する案を比較する段階。作戦は未確定。
- 次は球とフロントの受け渡しに使える作業姿勢を確認し、初回20点の成立時刻と2本目までの時間を比較する。

## 2026-11-29 開幕4球・端トレンチ案のリードタイム分解

- 開幕の床上での球寄せ、キャンプ1〜4球の収納、5球目の携行、端のフロント搭載・完全進入・着地、球収納、退出を観測イベントに分解。球寄せの有無と収納数、対象トレンチの比較条件を分けた。中央にあるフロントへの事前収納はルール2.00 §2.7.8で不可。球を先に運ぶ場合の保持または仮置き方法は未確定。
- 既存の低速走行ログは競技タクトの根拠に使わない。次は同じ初期配置で寄せあり/なしの連続4球試行を採り、各収納時刻、寄せ後の球位置、車体の移動、失敗復帰を記録。かごを端で運ぶ作業は別計測し、最終的に出発姿勢をそろえて接続する。作戦・機構変更の決定なし。

## 2026-11-29 足回りの曲線追従を検討

- 手動PhysXの並進＋旋回実績と、大会フィールド試験の目標点追従・並行操舵分岐を確認。経路上の位置と車体方位から毎周期の車体速度を生成し、既存3輪配分へ渡す案を整理。相談のみで実装・試験・設計確定はなし。
- 次の試験案は、低速の直線→90°カーブ→直線を同じ経路で方位固定・接線追従の2通りで走り、横ずれ、方位誤差、途中最低速度、各輪の操舵追従を比較すること。

## 2026-11-29 開幕4球・端トレンチ案の相互レビュー

- 作戦、計時、ルールの3担当が互いの案を検討。開幕は4球収納の成立時刻を連続で採り、別試行で2球後の離脱と実際の先着時刻を比較する。寄せの効果は初期配置・使用球をそろえた寄せなしと比較。4球は搭載4回分で、搬送途中の再搭載にも1回を使う。次の球のためプラント側へ戻る走行と重なる場合は、まとめ収納で節約できる区間だけを計上する。
- リンク原点の水平到達だけでは据え置き投入の可否は決まらない。床で保持した球を同じ姿勢でかごの縁越しに運ぶ場合、モデルのZストローク356 mmに対し縁高350 mmで名目差6 mm。球底・指・縁・車体の実位置を含めて一連の動作を確かめる。
- 端で球先行・後送を比較する共通終端は、同一フロントが相手側ヘッドに完全進入して接地、自球1個収納、機体が退出し次の走行に移れる状態。仮置き時に相手が先に搭載した枝では退出を優先し、残った球・権利・時間を別集計する。試合用作戦は未決定、追加の実機走行・計時なし。
- 赤側の未移動Red10〜13を対象に簡易平面探索。赤キャンプ中心(1.787, 3.462)m、候補旋回軸x=[1.25,1.63), y=[3.08,3.70)mを10 mm、yawを5°刻み。全15球と公称かごを置き、車体20 mm格子の全高投影に5 mm余裕を課した。投入点を中心、旋回軸側へ60/75/90 mmずらす4条件で候補0。仮軸(1.4375,3.387)mでは角度を1°刻みで振っても投影格子とかごの距離が少なくとも約62 mm不足。上下のすき間・実TCP・寄せ後の球配置を未評価。寄せ後の1停止と短い1回の車体移動を含む2停止を次の比較候補とした。

## 2026-11-29 Simと実機を往復するアプリの要件整理

- 日常操作で端末入力・手動転送・設定の転記をなくし、同じ試験の準備、実機での明示開始、記録の取込み、シムでの再試験、結果比較までをつなぐ要件案を整理。既存の運転・再接続契約を前提とする。
- 今回は要件の相談段階。次は最初に往復させたい作業を選び、その作業で人が押すボタンとアプリが引き受ける処理を具体化する。

## 2026-11-29 固定台PhysXで上半身3軸の原点出しを検証

- モーターCANと固定台USDの重力・慣性を閉ループで接続。Z上端押下時の落下を再現し、重力保持を残して追加の押し込みを制限するようF405共有コアを修正した。
- 端近傍4.409秒、Z上端押下15.882秒、R伸長・グリッパー開35.033秒で3軸の二度当てと退避が完了。既知のRレール干渉姿勢は開始前に棄却。詳細は `tmp/upper-homing/verified.json`。次はCADのθ接点連続角（約−359.6〜−90.4°）と従来プランナーの運転域（−270〜0°）の整合。スイッチのヒステリシスとオーバートラベルは仮定値、実機への書き込みなし。

## 2026-11-29 第3トレンチ往復の終端制御と接触モデル比較

- 目標距離22 mmでゼロ指令、25 mmで再接近するbrake制御をシムランナーの既定にした。円筒タイヤでは赤13.96秒帰着・真値誤差8.3 mm、青は折り返しのみ。青の復路ではゼロ指令中も残速・車輪回転があり、停止保持に失敗した。
- 同じ制御・条件で既存の球接触近似を使うと赤8.30秒、青8.29秒で帰着、真値誤差15.8、16.9 mm。接触形状を切り替えて比較可能。水平木枠反射は初期点の高さ88.5 mmで250本、89.5 mmで0本。次は荷重時のLiDAR取付と実タイヤの減速・停止ログを照合する。試験ログ tmp/competition-settle-1VXtld/、再現は simulation/isaac_sim/fields/README.md。

## 2026-11-29 実測を基準にしたSim-to-Realアプリの要件

- ユーザーの優先事項は、同条件の実機・シムログの差分、エージェントによる実験計画、実環境に合わせたシムの改善。実機の反復ばらつき、ログの同期・有効性、調整に使わなかった条件での再検証を評価要件として提案。
- 要件整理段階。最初の対象案は駆動1ユニットのステア応答。次は比較に使える既存実測を棚卸しし、初回実験の条件と評価量を決める。

## 2026-11-29 原点出しと通常運転のθ座標を統一

- CAD接点の連続角を採用し、通常運転をJ501/J502の各1°内側（−358.6〜−91.4°）に設定。F405用の生成モデル、キーボード、固定台とUSD出力に同じ範囲を適用した。キーボードの初期θは−180°。
- PhysXの端近傍条件で4.409秒の原点出しから、新規XYZ指令を共有C APIへ渡し、約−356.8°から−210°までの経路を詳細メッシュで確認。以前の3条件の退避姿勢も再照合した。5経路・200姿勢の回帰とF405ビルドが通過。次は実機のスイッチ作動点と停止距離から余裕量を照合する。

## 2026-11-29 大会シムのLiDAR走査面を5 mm下降

- 大会フィールドの模擬LiDAR既定値を床上80.5 mmへ変更。静止ピッチ±0.25°で木枠反射は188→247本、196→230本。水平は250本。
- 同条件の0.85 m往復では4条件中3条件帰着。円筒青は折返し後の整定未達、位置RMSEは6.36→10.10 mm。球接触では赤青とも従来同様に帰着。詳細は simulation/isaac_sim/fields/README.md、走行ログは tmp/competition-height-MBZ3mD/。次は円筒青の棄却スキャンを同一軌跡で高さ比較する。実機取付は未変更。

## 2026-11-29 開幕の自陣キャンプへのサプライ投入

- 開幕の収納イベント列に沿い、保持済みの自球1個から縁越え、静止解放、収納確認、退避までを実装。既存の上半身Cプランナーと大会USDの球・かごを接続した。1〜4球を指定でき、同じ球の二重計上を防ぐ。
- 赤・青とも4球収納。収納確認の累積は赤6.43/16.92/29.34/40.55秒、青6.43/16.92/29.34/40.43秒。4球目退避まで赤44.23秒、青44.11秒。球ごとの集球・移動・再駐車を含まない投入ベンチ値。模擬吸着とキネマティックなアーム追従、MuJoCoの自由落下と球・かご接触で確認。異常系と明示復帰を含む7試験通過。
- 次は収集後の保持・停車観測から投入開始へ接続し、実TCP・吸着解除と収納観測を照合する。再現手順は `simulation/isaac_sim/fields/README.md`、4球試験は `tmp/camp-deposit/result.json`。実機書き込みなし。

## 2026-11-29 Sim-to-Real実験室の初版

- Ubuntuのデスクトップから起動するローカルアプリを追加。保存済み実機の空転階段試験と固定治具Isaac Simを定速指令で対応させ、回転数と差動電流指令を可視化する。Codexが正転5条件から次の車輪抵抗を計画し、シム実行後に逆転2条件の検証結果と履歴を表示。対応ログ2件の取り込み・再起動後の再表示に対応。
- 実機7月7日ログと保存済みの0／0.03／0.04 N·mを比較。GUI用経路でCodexが提案した0.044 N·mを新規実行し、正転／逆転のRMSは30.2／37.9 raw。従来の0.04 N·mの19.7／20.4 rawより悪化。Playwrightでログ取込後の基準シム実行、モデル切替、数値表示、狭幅レイアウトを確認。
- 実機出力なし。定速区間の照合まで。次はmini PCからの実測自動取得、制御版と開始時刻をそろえたステア過渡波形の比較、独立反復でのばらつき評価。

## 2026-11-29 実験室の起動・終了をデスクトップ操作に統一

- GTK/WebKitの専用ウィンドウでアイコン起動、二重起動時の再表示、×での終了に対応。待機中に閉じると内部サーバーも終了する。実験中の終了操作では実験を続けるか画面に戻るかを選ぶ。
- 実際のランチャーから起動し、二度起動してもウィンドウが1枚であること、待機中の終了後にポートが閉じ、再度起動すると履歴が戻ることを確認。実験中の閉じ操作は今回の実走確認対象外。最初の対象は固定治具での車輪空転。次は実測ログの自動取得とステア過渡応答の比較。

## 2026-11-29 赤側キャンプへの4球投入を動画化

- 既存のキャンプ投入ベンチに描画用コールバックを追加。USDの機体形状、経路生成器のアーム姿勢、MuJoCo上の球とキャンプの位置を使い、機体全景と開口部の拡大を同じ時刻で表示する。
- 赤側4球を各球の保持引き継ぎから退避まで等速で収録。収納確認は6.43、16.92、29.34、40.55秒、最後の退避完了は44.23秒。動画は `output/camp-deposit/red-camp-deposit.mp4`。床からの回収とキャンプまでの走行は今回のベンチの範囲外。次の接続点は回収側からの保持引き継ぎ。

## 2026-11-29 実験室のデスクトップショートカット

- デスクトップの既存ショートカットをアプリ一覧の登録内容と同期し、実行権限・信頼済み設定とランチャーからの起動を確認。次回は「Differential Swerve 実験室」をダブルクリックして再表示できる。

## 2026-11-29 SimSyncへ改名

- アプリ名をSimSyncに統一。ウィンドウ、画面ヘッダー、アプリ一覧、デスクトップのショートカットへ反映し、更新したショートカットからの起動を確認。
- 現在の対象は車輪の空転試験。直動・並進・旋回などを段階的に追加する方針を記録。次の試験を追加する際は、比較する実機ログ・シム条件・評価値を決める。

## 2026-11-29 キャンプ投入のボール保持機構を訂正

- かご用グリッパーで運んでいた前回の動画を訂正。伸縮リンク反対端のVortex Catcherを使う配置で、球中心の目標からアーム経路を再計算。退避時はキャンプ上で上昇し、開口から離れてから引き継ぎ高さへ戻る。
- 赤青とも4球収納。赤側は28.85秒で4球目を収納し、32.12秒で退避。赤側動画を同じパスに再出力。保持位置はUSD形状からの仮定で、次はキャッチャーに球が収まる実際の深さと解放応答を照合する。

## 2026-11-29 反転LiDARのジグ死角・正面180°試験

- 大会シムで前方軸まわりに反転、床上80.5 mmを維持。既知初期姿勢・球接触・前方180°で赤青とも往復。270°同軌跡との比較は red 10.9/7.5 mm、0.112/0.047°、採用54/91（全92走査）、blue 4.5/6.6 mm、0.213/0.065°、採用57/84（全87走査）。
- 平行壁だけでは壁沿い位置を補正できないことを回帰確認した。次は実ジグで測った死角を --blind-sector に入れ、側方移動・後退・長距離経路で検証する。

## 2026-11-29 反転LiDARの支柱角度を設計前に比較

- simulation/isaac_sim/field_jig_survey.py で大会木枠地図の24地点×8方向を静止評価。各姿勢で共通の測距ノイズと初期ずれ（+60 mm、−40 mm、+3°）を与えた。
- 1走査で完全補正を採用し位置25 mm・方位1°以内に入ったのは270°で184/192、前方180°で157/192。前方180°からさらに幅20°を遮ると、中心角0°で143、+45°で152、−45°で151、+80°で139。木枠のみ・単一シードでの比較。
- 次はジグ候補の複数支柱を同時にマスクし、横移動・後退でF405予測と融合した際の最大誤差と復帰時間を比較する。

## 2026-11-29 SimSyncとmini PCの実機ログ回収案

- 現在のSimSyncは空転試験の正転・逆転ログを画面から手動で取り込める。Codex CLIが正転5条件の誤差から次にシムで試す車輪抵抗と理由を提案し、Isaac Sim実行後に逆転2条件でも比較する。試験の種類・回転数・反復回数まで自動で計画する機能は未実装。
- 次の候補は、mini PCが実験ごとに生ログをローカル保存し、SimSyncがSSHで記録済みの試験を回収する構成。コード・試験手順・設定の版はGitで管理し、生ログはGit外に置く。SSH接続や自動転送はまだ設定・検証していない。
- 次の作業は、mini PCの実際のログ保存先・形式・記録終了の判別方法を確認すること。空転試験1件で、試験ID・受理指令と時刻・FW/設定版・終了理由を照合し、転送中断後も重複なく取り込んで比較画面に表示できる流れを試す。

## 2026-11-29 曲線追従に先立つ足回りの基本動作評価

- 各輪の追従性・応答性を基盤として、直進とその場旋回を先に成立させる方針を確認した。今回は評価順の整理まで。制御変更・追加試験は未実施。
- 次は接地したシムで低速の前進・後退を同条件で繰り返す。3輪の目標／実舵角・目標／実回転数と車体位置・方位を同じ時間軸で見て、駆動の立ち上がりと横ずれの発生時刻を照合する。走行中の横ずれと減速後の停止位置誤差を分けて記録する。
- 続いて左右90°のその場旋回で角度の行き過ぎ・停止角誤差・車体中心の移動量を測る。両方の基本動作に再現性が出た段階で、一定速度・一定半径の円弧へ進む。

## 2026-11-29 開幕作戦の再開地点

- 開幕4球から端トレンチへ向かう案を第一候補とし、2球で出る案も比較する。球はVortex Catcher、かごは伸縮リンク反対端のグリッパーで扱う。赤青とも保持済みの球から4球収納するシム試験が成立。赤は4球目収納28.85秒、退避32.12秒。床からの回収・球寄せ・走行を含む開幕全体と実機の所要時間は未計測。
- 再開時は同じ初期配置で、寄せあり／なしの床球回収を既存の収納ベンチへ接続し、各収納・離脱・端のフロント初搭載まで計時する。2球で離脱する試行も独立に実行する。5球目を保持したまま反対端でかごを運べるかは、両方を積んだ姿勢と退出まで照合する。

## 2026-11-29 Windows切替前の引き継ぎ（夜間直進試行）

- 11月30日 00:00 JSTの予約をUbuntuのユーザーsystemdに保存。11月29日18:57 JST時点で、タイマーは有効・待機中、本試行は未開始。予定時刻にUbuntuでタイマーが稼働していれば開始する。予定時刻にWindows側にいるなどで起動を逃した場合は、Ubuntuに戻ってから出力先に実行結果がないことを確認し、`systemctl --user start dsd-straight-f405-20261130-midnight.service` で開始する。出力先は `tmp/straight-f405-20261129-night/`。
- 監視の要約先をResponses APIへ移行し、模擬応答で日本語要約の保存とエラー記録を確認した。夜間サービスの認証に使う `~/.config/dsd-night-monitor/api-key` とユーザーsystemd環境の `OPENAI_API_KEY` は未設定。設定まではシムが進み、監視ログに認証エラーが残る。
- ユーザーはAPIクレジットの付与を確認済み。次は新しいCodexチャットでOpenAI DevelopersのOpenAI Platform接続を確認し、クレジット対象の組織のプロジェクトキーをサービスから参照できるようにする。その後、既存の予備試験結果に `--report-only` を実行し、実APIの日本語要約とモデル利用権限を確認する。

- 投入シムの検証記録は `tmp/camp-deposit/catcher.json`、修正版動画は `output/camp-deposit/red-camp-deposit.mp4`。状態遷移テスト7件の成功を再確認。球の保持深さと解放応答は実機照合待ち。

## 2026-11-29 反転LiDARジグの設計再開地点

- 床上80.5 mmでの静止評価から、正面を空ける支柱位置の候補は左右45°。各側を1本ずつ遮って比較した段階。評価コードは `simulation/isaac_sim/field_jig_survey.py`、姿勢別結果は `tmp/competition-jig-survey/static.json`。
- 収納から展開までの最小すき間は未計測。CAD変更前に、反転LiDARと左右の仮支柱を置き、展開途中で最も接近する部品の組み合わせ・展開角・すき間（mm）を記録する。その形状で左右同時遮蔽時の横移動・後退とボール再検出を評価する。

## 2026-11-29 LiDAR低位置版の車体リンク取込み

- Windowsデスクトップの20:58版からリンク139の表示・衝突メッシュ、質量・慣性を現行URDFとXacroに反映。Hokuyoの赤い窓形状の上下端中央はbase_link基準で46.0 mmから11.5 mm。全29関節と既存の足回り設定を保持し、メッシュ参照を照合した。
- Ubuntuデスクトップ直下に今回コピーされた10月版フォルダとZIPをゴミ箱へ移動。次は既存の接地・駆動調整を引き継いだUSDに新車体を反映して走査面の床上高を確認する。

## 2026-11-29 低位置LiDARで木枠裏面への誤照合を低減

- 大会ランナーに低位置版USD、取付XY (0, −275) mm、水平走査面39.8 mmを反映。高さは接地シムと反転CADからの推定。共通推定器が木枠の裏面に合ったとき、面法線と光線を使って別の局所解を比較する。薄い木枠の角の回帰テストを追加し7件成功。
- 正面180°の静止192姿勢で、1走査で位置25 mm・方位1°以内まで補正できた姿勢は157→174。初期誤差を姿勢ごとに変えて145→171。左右45°の仮支柱を同時に遮る場合は149→163、変動条件で138→163。
- 第3トレンチの赤青0.85 m往復は両側で帰着・停止。既知姿勢開始では新旧推定器の同一走査上の位置RMSEは同じで赤11.4 mm、青9.9 mm。ログは tmp/localization-lowered/ の red-final.json、blue-final.json、final-static-{old,new}.json。次は実機の床上走査高さ・ピッチと木枠スキャンを取り、横移動や後退で補正が途切れる区間を確認する。

## 2026-11-29 低位置LiDARの接地USDと視野検証

- 新しい車体をPhysX USDへ変換し、既存の接地設定を引き継いだ。平床静置の投光中心は旧85.3 mmから新39.8 mmへ下降。リンク139で正面±90°が通る。フィールド赤青の開始点で前上がり1°の木枠反射は80.5 mm試験条件の77/181本から148/181本。
- キーボード・上半身の既定モデルを更新。旧・新のCADリミット設定とモデルの組み合わせを照合し、新USDでホーム姿勢と既存の経路テストが通った。夜間直進試験は従来モデル。既存制御で前進・横移動・旋回を新旧各1回比較。新モデル前進時の横ずれ58.9 mm、2.5秒の停止指令後の平面速度2.26 mm/s。
- 次は実機で荷重時の投光面高さと視野を測定し、可動部・配線の遮蔽を照合する。[測定条件と数値](simulation/isaac_sim/README.md#反転lidarの取付と視野2026-11-29)

## 2026-11-29 低位置LiDARで床球と木枠を同時評価

- 単一LaserScanから65 mm床球の断面に合う反射群と中心候補を返す検出器を追加。赤青24静止視点で、旧80.5 mmは球反射0件。床上39.8 mm・0.25°刻みは延べ211/315件、1 m未満101/122件、誤検出10件。真値は1本以上当たった球。検出中心の95%誤差9.5 mm。実機未検証。
- 同じ走査で球候補を木枠照合から除外する比較を実施。0.25°で完全補正採用13→21件、位置RMSE 30.2→33.8 mm。走行の既定には採用せず。球検出と既存定位のテスト9件成功。結果は tmp/low-lidar-balls/paired.json。次は複数走査で球の中心を追跡し、誤検出と木枠誤照合が生じた姿勢で改善を確認する。

## 2026-11-29 床球が木枠を遮る影響を分離

- 赤青24静止視点で球だけをレイの対象から外した対照を作成。床上39.8 mmで球に隠れた木枠は延べ3,695/16,220本。露出角50 mm以内140/830本、その他の面3,555/15,390本。
- 各視点8反復・同一ノイズの1走査比較で、球なし／真値で球反射を欠測化／球ありの位置RMSEは21.0／23.7／29.3 mm、完全補正採用は180／156／107件（各192）。角付近のみの欠測は21.0 mm。評価コードは simulation/isaac_sim/timber_occlusion_survey.py、結果は tmp/low-lidar-balls/shadows.json。
- 次は球が密集した視点で、連続スキャンとF405予測を使って、補正を保留した時間とその間の位置ずれを測る。実機では荷重時の走査面・反射欠落も照合する。

## 2026-11-29 F405の連続予測と球列の壁補正を横移動・後退で比較

- F405融合Cコアに模擬3輪カウント・50 Hz gyroを入れ、低位置TFで同時刻の大会フィールド走査と比較するベンチを追加。指定軌跡は横0.60 m→後退0.45 m。結果 tmp/f405-ball-row/trench.json。
- 尺度+1%の位置RMSEはF405のみ赤5.0／青7.2 mm、通常融合12.6／14.0 mm。+3%ではF405のみ16.6／18.8 mm、通常融合12.9／14.3 mm。補正を2秒保留した間の最大絶対位置誤差は全条件で21.4 mm以内。許可後の最初の走査は全条件で採用。既知初期姿勢・模擬入力・シム評価で実機性能は別。
- 次はF405のTFで過去スキャンを現在へ移し、同じ木枠のずれが複数走査で続く場合に補正する方式を比較する。実機融合・書込みは未実施。

## 2026-11-29 F405で機体の横移動と方位起因のコース横ずれを分解

- tools/odom/motion_components.py で実CAN decoded.jsonlを世代・有効な連続区間ごとに解析できるようにした。コース基準の初期方位を外部から与えたときは初期方位、走行中回頭、機体横移動の寄与を分離。未指定時は開始機体軸のみ。直進シムの試験サマリにもPhysX真値由来と明示した同じ分解を追加。
- F405実装への合成カウント・ジャイロ入力で前進、横移動、後退、その場旋回、混合運動を照合。公開config5 CANログ48,265点・20区間で横ずれ寄与の和と端点投影が一致。実CAN上の確認は分解の内部整合性で、既知初期方位を与えた実車自由走行の精度は未検証。
- 保存済み直進シム（training-50hz_stock-01、走行3秒）の初期機体軸からの右ずれ209.3 mmは、機体の横移動108.1 mmと、回頭しながら前進した寄与101.2 mm。次はコース初期方位・開始終了時刻を記録し、実車の前進／後退／純横移動の寄与を同じ基準で照合する。

## 2026-11-29 低位置LiDARとアーム伸展途中の干渉

- 詳細CADでθ = −270°・Z = −156 mmを評価。収納端から約144 mm伸びるとアルミ角パイプ・ファンブラケットが取付台に接触する。約321 mmで最後の支柱接触が解消。両端だけでは見落とす。
- Z下限の10,125姿勢中、LiDAR周辺との距離5 mm未満だった623姿勢はホスト版Cコアがすべて拒否。同じθでZ = −60 mmなら、R全ストロークが詳細CADの5 mm余裕と15 mm下方ずれ条件を通過した。実機未検証。次はキャッチャーに球を保持した状態で、展開中の球と配線を含む余裕を照合する。[部品・経路・測定条件](simulation/isaac_sim/README.md#収納から伸展する間のlidarとのすき間2026-11-29)

## 2026-11-29 接地PhysXの3測定輪でF405運動分解を検証

- 独立した測定輪関節からJ4/J5/J6のカウントを生成し、F405融合C実装に1 kHzで入力して車体真値と比較。シムに継承されていた測定輪速度1 rad/sを試験内で解除。開始方位はコースに対して+2°、各軸3秒駆動。前進の実横流れ0.48 mmをF405は0.29 mmと推定。初期方位寄与は24.71／25.16 mm。純左移動594.3／595.1 mm。前後距離には10〜13 mmの差が残る。
- その場旋回を独立に再試験。実角67.39°に対し推定67.43°だが、J4の期待234.8 mmに対し11.4 mmしか転動せず、横移動を右224.0 mmと誤推定した。J5も期待93.1 mmに対し1.0 mm。結果はシム限定。実機の輪係数・ファームは変更なし。
- 次は旋回中の各測定輪の接地荷重・接触点相対速度を取り、オムニ輪の横滑り表現と転動方向のすべりを分けて検証する。

## 2026-11-29 旋回時のJ4転動不足を接触形状で切り分け

- 低位置USD、1 ms物理、3秒旋回。J4の車輪中心変位を瞬間の転動方向に投影し、関節角の変化×半径と比較。標準凸包では中心235 mmに対し転動約11 mm、床反力は10 ms間隔の全300点で3.4 N超。輪が接地したまま転動方向に滑る。
- J4の接触形状だけを同中心・同半径の球に置換し、同じ指令で中心236.8 mm／転動235.0 mmに改善。J5は中心94.4 mm／転動0.8 mmで追従しない。球形は原因切り分け専用。実物のローラー・摩擦や荷重を再現したことにはならない。比較ログ tmp/f405-ground-motion/cause-{baseline-exact,j4sphere}.log。次は測定輪の転動方向とローラー方向の接触を別に表現して3輪同時に照合する。

## 2026-11-29 オムニ測定輪の平床接触を修正

- 低位置版の共通接地ランナーに3測定輪の方向別接触を実装。床反力と接触点の転動方向の滑りから摩擦を求め、自由なローラー方向には加力しない。受動関節角をF405へ入力。旧凸包との比較は --legacy-contact。床から浮かせて3輪とも床接線力ゼロを確認。
- 1 ms物理・各3秒の最終試験で、旋回中の期待／測定転動距離はJ4 251.47／251.30 mm、J5 99.49／99.47 mm、J6 −101.79／−101.74 mm。機体横移動は真値−0.14 mm／F405−0.65 mm。前進・後退・左移動の主軸距離誤差は3.82／3.86／3.31 mm。データ tmp/f405-roller-contact/final.json。
- 10 ms物理の比較も完走したが、並進中に50 Hzジャイロ積算と真値に最大約6°の終端差がある。精度評価は1 msで行う。次は実機の各輪距離・荷重条件と照合し、実物の横ローラー抵抗を見積もる。今回の摩擦係数は仮値で実機未検証。

### 2026-11-29　Nav2 AMCLとF405の大会シム再生試験

赤・青の球列脇で横移動後に後退した各6.6秒の記録を、ROS 2 Jazzyのnav2_amcl 1.3.13で再生。F405を全方向運動モデルの入力にし、既知の角材地図と前方180°の低位置LiDARを使用。simulation/isaac_sim/nav2/amcl.yaml にビームスキップ設定を保存。各ログ×3初期・欠測条件×2レーザーモデル×3起動。初期誤差36 mm・1°かつ2秒欠測の場合、位置RMSE（赤/青、mm）はF405単独34.1/43.3、従来法21.7/20.5、AMCLビームスキップ15.6/11.6。正確な初期姿勢ではF405単独3.3/2.6に対してAMCLは15.0/8.7。次は長距離・旋回と実機記録で地図・取付TFの偏りを評価する。

### 2026-11-29　AMCL観測地図の角材表面を細分化

10 mmの塗りつぶし格子から5 mmの表面格子へ変更。角材内部は未知として自由空間から除外。AMCL標準のビームスキップを継続し、尤度場の距離上限は0.20 m。地図受信と初期姿勢設定を待って再生を開始するよう修正。赤/青各6.6秒の同一ログで新旧を再比較。位置RMSEは初期ずれ36 mm・1°＋2秒欠測で15.6/11.6 mmから7.9/7.1 mm、正しい初期姿勢では15.0/8.7 mmから7.2/4.1 mm。逆向きの初期ずれ＋同じ欠測でも新設定は7.5/5.3 mm。球候補除去だけでは赤側の改善は僅少。次は別の軌跡と実測ログで評価する。

### 2026-11-29　スマホからの機体監視・指示の要件案

状態・操作元・停止理由の一覧、通信区間ごとの鮮度、3輪と自己位置の詳細、指示の受付から完了までの追跡を整理。競技向けの候補は目標地点・対象球の指定、回収・収納・離脱の指示。スマホを監視端末として使う場合と運転の操作元にする場合で、切断時の挙動を区別する。今回は要件案の列挙まで。次は初版で扱う指示と操作元を決め、シムで切断・二重送信・停止結果の表示を確認する。

追加依頼を受け、3担当で論点をレビューし、docs/software/MOBILE_ROBOT_OPERATIONS_REQUIREMENTS.md に要件書を作成。実機監視・シムでの移動指示に加え、切断・操作権競合・遅着取消を含む受入試験12件と競技規則第2.00版の関連条件を記載。次は共通データを実装し、シムで移動指示から再接続後の到着結果照会までを結合試験する。

### 2026-11-29　AMCLの別軌跡検証（赤・青通路と正逆旋回）

f405_ground_motion.py に --corridor を追加。物理1 ms、低位置LiDAR 10 Hzで各28.6秒を新規収録し、前回と同じAMCL設定で再生。正しい初期姿勢で最大位置誤差（赤/青）はF405単独31.8/85.7 mm、AMCL 8.7/12.4 mm。初期ずれ36 mm・1°、旋回中13〜15秒を欠測させてもAMCL最大9.0/13.6 mm。全4条件で初回スキャン以降の10 Hz評価点に20 mm超過なし。関連単体試験12件成功。次はLiDAR取付TF・地図の実測偏差の感度と、実機ログ・外部基準による照合。

スマホ実端末をPixel 5aとして要件書に反映。既存アクセスポイント経由とmini PCがアクセスポイントになる構成の違いを追記。方式の選定・端末接続試験は未実施。

### 2026-11-29　F405と壁スキャンからLiDAR取付TFを校正

calibrate_lidar.py で赤通路の69組の走査とF405だけから平面取付TFを推定。推定初期値に±(8 mm, 6 mm, 1°)を与え、取付真値からの残差は両方とも約2.3 mm、0.06〜0.07°。青通路の別記録で正逆のずれと通常・旋回欠測の4条件を比較。補正後の水平位置最大は14.3〜14.9 mm、方位RMSE 0.09〜0.14°。正方向のずれでは位置RMSEが約5 mmから約9 mmへ増え、逆方向では約14 mmから約9 mmに低下。最悪の20 mm超過は0.4秒から0秒。次は別収録反復と実機での再現性、F405自身の姿勢誤差・時刻ずれの影響を評価する。

### 2026-11-29　LiDAR補正間の100 Hz位置評価

通路ログの初回補正以降、赤・青、通常・旋回欠測の各2851点を10 ms刻みで再評価。直近の10 Hz推定を保持した場合の水平誤差最大は37.4〜39.9 mm、補正時刻以降のF405相対運動を合成した場合は8.8〜13.6 mmで20 mm超過なし。即時に補正を利用できるオフライン比較。走行速度は10 ms平均のピーク0.35〜0.38 m/s。次は計測から制御までの遅延・走査内の時刻差を含めて高速条件を評価する。

### 2026-11-29　取得時刻を使ったLiDAR補正遅延試験

latency_replay.py で赤青の通路ログ、通常・旋回欠測の4条件にAMCL出力遅延を付与。100 Hz制御時刻で、地図姿勢を受信時のF405に対応付けた場合の水平最大誤差は0/25/50/100 msで13.61/21.04/26.98/43.47 mm。取得時F405と対応付けた場合は13.61/13.55/13.53/13.46 mm。初回到着以降、10 Hz補正間を100 Hzオドメトリで更新する再生比較。時計同期・F405伝送遅延・走査歪みは未モデル化。次は高速走行時のビーム時刻とF405のageを含めて評価する。

### 2026-11-29　Pixel 5aアプリ基本設計

画面、機体内Webサービス、実機USB監視・シム実行の境界、指示API、結果照会、障害時の復旧を docs/software/MOBILE_ROBOT_APPLICATION_DESIGN.md に記載。現行実機は出力禁止モニター。初回実装は保存ログを使ったPixelの3輪表示から始め、次にUSB監視とシム移動を結合する。設計段階で、実装・Pixel実測は未実施。

### 2026-11-29　高速合成走行での時刻・走査歪み比較

矩形室のピーク4.273 m/s・加減速と方位変化を含む軌跡で、実Nav2 AMCLを再生。100 Hz合成オドメトリ、LiDAR結果50 ms遅延、時計ずれ0、F405の古さ10 msで最大101.2 mm。走査歪み補正で82.6 mm、10 msの等速度予測も入れて44.2 mm。理想瞬時走査でも41.7 mm。時計ずれ+2/+5 msでは両補償ありでも53.0/63.4 mm。現設定はこの高速試験で20 mm未達。運動ノイズalphaを全て0.0005にした比較では時計ずれ0の両補償で29.2 mm、共通設定には未反映。次は観測可能な壁の方向と運動モデル・粒子分布を分けて評価。実機・高速PhysXの結果ではない。

### 2026-11-29　最高速までの自己位置精度を目標化

幾何上限4.273 m/sまで水平誤差20 mm以内を目標に設定。矩形室の同じ加減速軌跡・時計同期・歪み補正・F405 age 10 msの速度予測で、スキャン10/20/40 Hzを比較。標準AMCLの100 Hz制御時刻での最大誤差44.2/48.1/46.1 mm。運動モデルalphaを全て0.0005とした候補は29.2/30.4/28.8 mm。1軌跡・各1試行で、各周期でノイズ系列の時刻対応も変わる。高速域は未達。次は前壁の見える範囲と方向別誤差、別軌跡での再現性を確認。

### 2026-11-29　Pixel 5a向けAndroid監視アプリ 0.1.0

mobile/android にネイティブ画面、同梱の合成ログと端末JSONLの再生、HTTPSによる3輪の監視を実装。mobile/bridge.py が出力禁止モニターのUSBまたは記録を読み、mobile/serve.py が機体LANの読み取りAPIを起動する。署名済みAPKは output/mobile/dsd-monitor.apk。Android 13エミュレータでインストール・サンプル再生・公開CA選択・HTTPS接続を確認し、変換処理の自動試験8件が通った。通信試験の入力は再生データ。次は実Pixelへのインストールと機体Wi-Fi、対象の出力禁止Teensyを使った実測。移動・地図指示は後続。

### 2026-11-29　最高速の壁方向別評価とビームモデル比較

同期済み・歪み補正・50 ms後に補正到着・10 msのF405先読みで水平誤差を100 Hz採点。Nav2 beam＋小さい運動ノイズの候補設定を保存。ピーク4.273 m/sの合成軌跡で前壁が最初から見える／途中から見える6ケース（各距離ノイズ3系列）は最大8.6〜9.1 mm。側壁のみでは12.4〜20.3 mm、最悪条件の進行方向19.7 mm・横5.0 mm、20 mm超過0.04秒。既存赤青通路に適用すると初期ずれ＋欠測時の最大が25.3/27.8 mmで悪化。共通設定の採用は保留。次は初期整合と追跡を区別し、前壁のない区間で進行方向補正を与える条件を検証する。

### 2026-11-29　側壁区間の並進補正と測距輪スケール感度

走査から局所壁法線を抽出し、観測可能な方向へAMCLの並進補正を射影する再生評価を追加。高速合成・同期済み・距離スケール+0.3%の既存9ケースでは20 mm超過なし。前壁可視の結果を維持し、側壁のみの最大は各系列16.3/16.4/16.3 mm。別ノイズで測距輪スケールを±0.3%、+1%とし時計ずれ0/+2 msを組み合わせ、+1%では未達。既存低速の標準AMCLに後処理した4条件は最大8.7〜13.6 mm。高速候補と低速標準の統合運用・物理高速ログ・実機の距離スケール確認は今後の検証。

### 2026-11-29　コンソールホルダー用の横画面 0.2.0

Pixelを左右どちらにも横向きで装着できるよう変更。上段に監視状態、中央に3輪のダイヤルと数値、下段に操作を配置し、LAN設定はダイアログへ移した。署名済みAPKを更新し、Android 13エミュレータで上書きインストール、90度・270度回転、横画面の表示と設定の開閉を確認。実ホルダーでの固定・視認性は未確認。

### 2026-11-29　前壁で推定したF405距離倍率を別走行へ適用

両端で同じ前壁を観測した直進から距離倍率を推定する校正ツールを追加。地図・走行真値不要。前壁あり、距離ノイズseed 1763で推定した倍率を側壁のみの別ノイズ2981の5.13 m合成走行へ適用。最大速4.273 m/s、10 Hz補正、F405 age 10 ms、時計ずれ0/+2 ms。固定倍率誤差−0.3/+0.3/+1%の6条件で水平最大誤差が校正前15.8〜51.8 mmから校正後5.2〜6.8 mmに低下。別途、既存の低速PhysX通路ログでは前進と後退の端点間距離をF405が0.476〜0.506%短く見積もった（真値との差の診断のみ）。次は高速接地で一定倍率と加減速依存の滑りを分ける。実機係数への反映なし。

### 2026-11-29　横画面コンソールの4機能とAndroid 0.3.0

3輪詳細、F405の車体並進・旋回速度、バッテリーの対応表示、次シーケンス候補の端末内選択を追加。旧ログ・旧APIで任意項目が欠ける扱いと拡張契約を基本設計に記載。Android 13エミュレータで候補選択と速度詳細を確認し、模擬APIのvx=0.3・vy=0.4から0.50 m/s、残量未設定の電圧23.75 Vを表示。ブリッジの自動試験10件合格。現行の実機USBはバッテリー未配信。実Pixel・実機測定およびシーケンス送信／実行は後続。

### 2026-11-29　下向きカメラの画像から残留振動を推定する予備試験

かご視点の既存静止画 basket.png を水平方向に 2 exp(−1.5t) sin(2π·5t) px ずらし、60 fps相当の120枚で基準画像からの特徴点変位の中央値を評価。主周波数5.0 Hz、水平変位RMSE 0.0082 px。理想的な画像平行移動の試験。次は停止姿勢でカメラの3D位置・角度に既知の減衰振動を与え、静止したフィールド特徴からの推定と照合する。

### 2026-11-29　高速PhysX接地の頭打ち修正と前後25 m試験

測定輪は関節上限を引き上げてもPhysX剛体の既定5729.58°/sが残り、車体4.04 m/s時に生カウント相当が2.955 m/sで飽和。測定輪の剛体上限を既存の関節上限7500 rpmに合わせて再試験。±4.273 m/s指令で車体ピークは両方向4.076 m/s、4 m/s超各4.5秒、各約25.24 m。区間距離誤差は加速を含む0〜2秒−0.56%、2〜6秒−0.48%、ゼロ指令後−0.38%。低速試験からの倍率1.005を独立適用し、実F405コアの100 Hz姿勢とPhysX軌跡に沿った仮想矩形室LiDARをNav2に入力。50 ms補正遅延＋10 ms古いF405の予測で水平ピーク13.92/13.91 mm。未校正・50 ms補正遅延・F405即時なら122.13/108.61 mm。高速旋回、障害物、速度上限4.273 m/s到達、実機確認は残る。

### 2026-11-29　上限付近のZで床球を探索して捕球するシーケンス

合成RGBで指定色の円を検出し、撮影時のカメラ姿勢で床球中心を推定。停止・再観測後に既存Cコアで吸着位置への経路を判定し、届かない場合だけ車体を寄せる。運動学ベンチでは0.48 mの赤球で車体移動0 m、0.78 mの青球で探索を含む車体移動0.30 mを経て模擬保持を確認。両条件の停止後の中心誤差は1 mm未満。古い画像、見失い、許可喪失、保持未確認の停止試験も実施。次はPhysXのカメラ映像・車体制動・障害物回避で評価し、実機の保持確認手段を照合する。

### 2026-11-29　高速接地軌跡の切返し旋回と欠測

4.273 m/s指令に±0.5 rad/sの正弦波旋回を付与したPhysXログ2本を収録。旋回区間の実速度4.067〜4.077 m/s、方位変化幅26.3〜27.2°、横変位約2.7 m。30×8 m仮想室の歪み補正LiDAR、距離倍率1.005、F405 age 10 ms予測と50 ms後のAMCL補正で通常走査の水平ピーク16.2/14.9 mm。2.5〜4.5秒を欠測すると204.8/133.6 mm。欠測末期の横誤差は約32〜37 mm、復帰後6.5秒付近の進行方向ずれが最大。0.5秒欠測でも両側で20 mm超過。次は復帰時に観測方向が増えた際のAMCL絶対位置と壁残差を突き合わせ、補正が急変する理由を検証する。

### 2026-11-29　捕球時のコリジョンエリアとF405の演算範囲を確認

既存Cコアは機体内の自己干渉・車体干渉を直接経路とZ退避経路で判定。捕球ベンチの車体直進は外部障害物未照合。走行時の上半身張り出しと停止後のアーム掃引域を含む禁止領域の要件を認識試験READMEに追記。F405実機の経路計算時間は未測定。次はフィールド照合付きの捕球試験と、F405の出力なしベンチでの計測、制御・通信との同時実行評価。

### 2026-11-29　高速旋回後の前壁による補正検証

左右の2秒欠測ログの6.5秒で、各軸に対応する壁点と地図の距離中央値がAMCL候補で14→206 mm、12→131 mmと悪化することを確認。方向別補正に壁残差を用いた任意の採否判定を追加。初回位置合わせは対象外。初回を含めた試作では赤低速の初期ずれ試験が21 mmに悪化したため修正し、低速4ケース（10 Hz評価）8.7/9.0/12.4/13.6 mmに復帰。高速（100 Hz）0.2/0.5/1秒欠測6条件の最大は18.9 mm、2秒欠測は左204.8→46.7 mm・右133.6→39.3 mmで目標未達。次は観測消失中の方位と横変位の積算誤差を切り分ける。

### 2026-11-29　相手機の観察入力とAndroid 0.4.0

コンソールに試合単位の相手機の手入力を追加。第1〜第4トレンチの進入・退出と作業失敗を時刻付きで端末に保存し、履歴で誤入力を取り消せる。自機の次シーケンス候補とは独立。Android 13エミュレータで第2トレンチ進入、球回収失敗、訂正、再起動後の履歴を確認。次は実端末とホルダーで操作性を評価し、作戦側へ観察を伝える範囲を決める。

### 2026-11-29　高速LiDAR欠測の横ずれを分解・模擬ジャイロ取得周期を比較

欠測直前2.4秒から4.4秒までの地図y誤差寄与は50 Hzで左/右それぞれ機体並進−1.2/+1.3 mm、相対方位+34.9/−34.4 mm。初期位置・方位も別集計。1 ms生カウントと模擬角速度を新規記録し、同一F405コアに再入力（50 Hz全姿勢が記録と一致）。2.5〜4.5秒欠測・100 Hz採点の全軌跡最大は左/右で50 Hz 46.7/39.3、100 Hz 21.2/25.9、200 Hz 14.0/35.9、500 Hz 11.9/21.1、1000 Hz 14.2/21.2 mm。200 Hz右では開始方位の寄与−12.9 mmが相対方位寄与−16.9 mmに加算。欠測開始を2秒/3秒に変えた200 Hz右も最大34.5/29.3 mm。次は欠測開始前の壁による方位拘束の精度と実IMUの標本化条件を確認。ファーム・CAN周期は変更なし。

### 2026-11-29　フィールドの禁止領域を考慮した探索・捕球

運動学ベンチで高さ付き静止障害物とCAD外形を使い、探索・接近の定方位平行移動を全区間で検査。直接通れないときは拡張矩形の角を経由し、捕球姿勢も候補から選択する。1.72 m先の球を置いた直線閉塞ケースで1.626 m走行して模擬捕球。競技USDの木枠・かご・対象外球の54箱を使うBlue08試験は0.263 m走行し、停止後の推定中心誤差0.58 mm。画像は対象球1個を投影した合成RGB。F405との共有Cコアで近傍箱に対するアーム掃引を判定し、出力なしベンチをビルド。次は実機計時、走行の制動・追従余裕と複数球・遮蔽を含むカメラ試験。

### 2026-11-29　壁の方位補正と3輪由来の相対旋回の比較

高速切り返しのLiDAR線分を地図の壁面方向と照合し、F405方位との差を0.5秒中央値で反映。200 Hzで可視時の方位RMSEは左0.134→0.046°、右0.105→0.049°。2.5秒から2秒欠測では最大14.4/26.4 mm。別比較として同じ生カウントから既存odom_stepで3輪方位・並進を再計算したところ12.5/16.4 mm。欠測開始を2.0/2.5/3.0秒に変えた左右6条件中5条件で20 mm以内、右2.0秒開始で21.3 mm、超過0.13秒。低速の標準AMCL比較は最大8.7〜13.6 mm。シム比較のみ。左右測定輪の相対スケール差・滑りへの感度を未確認であり、次はgyroと3輪の差が走行方向・速度でどう変わるかを検証。

### 2026-11-29　高速欠測時の片輪スケール差と過渡滑り感度

約4.07 m/s切返しの左右ログにJ5のみ全区間+0.1%／欠測中0.5秒だけ−1%のカウントずれを注入。壁方位・方向別補正あり、2秒LiDAR欠測。3輪方位の水平最大誤差は固定275.0/270.1 mm、一時644.6/650.3 mm。200 Hz模擬ジャイロでは固定20.7/27.2 mm、一時22.3/28.1 mm。ジャイロ区間を車輪で補間する試作は両条件・両方向で一律の改善なし。片輪固定ずれでは逆側走行の50 Hzジャイロと車輪だけで相対倍率を校正し、3輪方位の最大を22.5/25.6 mmまで低減。20 mm目標は未達。実機へ未適用。次は固定差の共通距離倍率との同時補正と過渡不一致区間の個別推定を評価する。

### 2026-11-29　片輪一時ずれの因果検出と方位補正の比較

左右の約4.07 m/s切返しで、逆側ログから相対倍率を校正し、過去80 msの車輪旋回と模擬ジャイロ積分を比較。しきい値0.075 rad/sでJ5−1%の0.5秒擾乱を50 Hzで40 ms後、200 Hzで25 ms後に検出。正常ログ・校正済み固定差では両方向とも検出なし。J6で開始時間と継続時間を変更すると、50 Hzで±1%は40 ms、−0.5%は60 ms、−0.2%は未検出。不一致窓の方位積分を因果補正し、同じ校正済み3輪入力のガードなし比較に対しJ5滑り時の全軌跡水平ピーク左643.0→20.9 mm、右648.3→25.9 mm。超過0.10/0.69秒。正常入力でも右22.4 mmであり、実機採用や全域合格は未判定。次は共通並進スケールと滑り中の並進誤差、欠測前の方位再現性を切り分ける。

tools/vision/camera_vibration.py に動画解析と静止画デモを収録。かご画像の水平振動と独立にエンコードした垂直振動動画で5 Hzを回収し、許容0.5 pxでの整定は両方0.883秒。実機映像は未検証。

## 2026-11-29 暫定最新の機体モデル

- URDF・接地USD・対応する進入禁止領域を `exports/urdf/CURRENT.json` から参照する。Git LFSで車体表示メッシュを管理。別ディレクトリへの展開で全65メッシュ参照、USDの11レイヤー、LiDAR周辺の7コライダーを確認した。次は実機の荷重時寸法との照合。

### 2026-11-29　最高速合成軌跡と高速接地ログで壁面並進補正を比較

AMCL後の壁面並進補正を再生オプション化。ピーク4.273 m/sの同期済み合成軌跡、前壁が最初から見える／途中から見える／側壁のみ、各距離ノイズ3系列で、100 Hz評価の水平最大誤差は各4.0〜4.8／3.7〜5.3／15.8 mm。約4.07 m/sの左右切返し接地ログ、LiDAR 2秒欠測・50 ms遅延では、正常7.5/10.6 mm、一時J5−1%で13.7/24.4 mm、J5固定+0.1%で26.1/10.6 mm。未達2条件とも復帰後6.64秒の前後方向が支配的。低速赤青通路4条件の走査時刻での最大16.3〜17.9 mm（従来標準AMCL 8.7〜13.6 mm）。共通設定には未採用。次は欠測復帰後の前後補正と4.273 m/s接地条件を検証。実機未適用。

### 2026-11-29　壁に沿う方向の補正を除いた比較

--track-walls で初回以降の並進をF405予測と対応する地図壁の法線だけで更新。約4.07 m/s・2秒欠測の固定差左は6.5秒時の地図X誤差25.0→1.8 mm、全区間最大26.1→11.4 mm。正常左右6.5/10.4 mm、J5固定差左右11.4/10.3 mm、一時滑り左右13.3/21.3 mm。右滑りの残差は4.54秒（再観測到着直前）、20 mm超過0.26秒。最後の補正からこの時刻までの真値による分解では機体並進由来が地図XYで−9.2/+1.8 mm、初期・相対方位由来の合計−5.3/−14.8 mm。最高速4.273 m/sの合成9条件は最大3.8〜15.8 mm。一方、低速青通路では最大20.2/20.5 mmで従来手法から悪化。共通設定へは未適用。今後は欠測中の方位ドリフト、低速での再捕捉と実機時刻整合を評価する。

### 2026-11-29　最新スキャン方位と履歴中央値の比較

壁追跡時の方位オフセットの履歴を0/0.5/1/2秒で比較。最新スキャンのみでは約4.07 m/s接地切返し（LiDAR 2秒欠測）の正常・固定差・過渡滑りの左右6件が最大7.6〜19.6 mm。滑り左右は18.7/17.9 mm。別LiDAR距離ノイズseed 219/751で走査とNav2 AMCLを再生成した滑り左右4件も16.6〜19.3 mm。0.5秒中央値に比べ右滑り3系列は改善、左滑り3系列は悪化。低速赤青通路4件は走査時刻の最大9.6〜11.4 mm。ピーク4.273 m/sの合成9件は100 Hz最大3.3〜16.0 mm。既定は変更せず。今回のノイズ変更は同一接地軌跡であり、実ジャイロ・時計ずれ・接地の再現性は未検証。次は走査/オドメトリの時計誤差と滑り・欠測の複合条件を評価する。

### 2026-11-29　固定時計ずれと片輪滑り・LiDAR欠測の複合試験

約4.07 m/sの左右切返し、J5−1% 0.5秒、LiDAR欠測2秒、結果遅延50 ms、F405予測10 ms。seed 834、最新壁方位で走査歪み補正・AMCL・取得時刻基準を一貫してずらし、±0.5/1/2/5 msで再生。左右の悪い方の水平最大は負側で19.92/21.21/23.91/32.43 mm、正側17.47/16.35/15.51/18.59 mm。同じ誤差が符号で相殺されうる。別のピーク4.273 m/s合成3室・seed 405では±2 msで8.7〜15.8 mm。定速4 m/sの理想入力でも±5 msが逆符号の前後誤差20 mmになることを検算。時計は定常偏差のみで、実機同期精度は未測定。次は非同期時計のオフセット・ドリフトを実際に観測できるログ経路と時刻精度を確認する。

### 2026-11-29　実F405ログでの時刻可観測性と到着間隔の再生

公開スイング記録のホスト開始ブラケット78件は幅81.3〜208.4 ms（中央値91.3 ms）。内部encoder_us/imu_usとCAN 0x304のcapture_us/host_sは存在するがLiDARとの共通時刻を決める対応観測は確認できず。CAN config4/5の到着ばらつきを右切返し4.07 m/sのF405軌跡に写し、2フレームXY速度予測を100 Hzで再生。取得間隔50 ms超で区切った8秒窓で、最速伝送時間0 ms仮定でも同時刻F405との差が20 mm超の窓はconfig4が5/40、config5が1/49。各窓最大の中央値2.2 mm、全窓の最大128.3/22.6 mm。絶対時計ずれ、実車の自己位置誤差、現行Teensy経路の遅延ではない。このPCにHokuyo固有USBリンクなし。次は実LiDARとF405を同時記録する経路で同期とフレーム鮮度を個別に確認し、遅延時の予測誤差を評価する。

### 2026-11-29　同一ホストでのLiDAR・F405ベンチ記録経路

tools/odom/capture_scan_pose.py を追加。ROS LaserScanを元の走査時刻・ビーム間隔・全測距値ごと保存し、コールバック開始時刻を既存CANビューアの最終フラグメント受信と同じホスト時計に載せた。F405取得時刻と世代・連番も保持する。ROS 2 Jazzyの実pub/subと模擬CAN分割フレームで、42走査と65姿勢を記録、19走査が姿勢受信区間内。CDRから無限遠を含む距離列を復元、スキャン未配信では重複0を検出。実センサー・本番Teensy経路は未検証。次は同時記録に共通の運動イベントまたは時計対応観測を加え、センサー間の時刻差と不確かさを別途評価する。

### 2026-11-29　壁方位での時計ずれ識別限界

100 Hz F405方位と壁方位で一定時刻差を推定し、無観測・角速度変化不足を除外した。約4.07 m/sの左右滑り＋2秒欠測では真の時刻差0に対し左右とも−5.6 ms。±2 msを歪み補正と時刻ラベルに入れ直すと、左−7.6/−3.7、右−7.6/−3.6 msで相対変化は追えた。欠測・同距離ノイズのまま真値方位と理想瞬時走査を使う診断では左+0.3/右+0.1 ms、真値方位と歪み補正走査では−1.4/−2.3 ms、F405と瞬時走査では−3.9/−3.3 ms。50 Hz模擬ジャイロでも欠測有の左右3ノイズ系列は−4.9〜−5.6 ms。絶対同期には未採用。次は走査時刻の独立観測と方位源の動的誤差を分けて測定する。

### 2026-11-29　有効測距範囲と欠測復帰時の初回補正

mini PCの過去のHokuyo設定記録にある2 mとシム6 mを含め、測距時・歪み補正後・ROS LaserScanで同じ距離上限を使用。約4.07 m/sの左右切返し＋J5過渡滑り＋2秒欠測、30×8 m室中央開始、同じノイズ。2/3/4/6 m上限の100 Hz水平最大（左/右）は38.7/98.0、26.9/48.0、67.1/78.3、18.7/17.9 mm。2 mでは取得有効60走査中24回で支持軸ゼロ、残り36回は1軸のみ。初回支持は4.5秒、右では直前45.6 mmから初回補正時92.0 mmへ。正確な初期位置を仮定して初回AMCL並進を抑え、F405方位を壁照合の初期値に使った診断は2 mで27.8/48.5 mm。ピーク4.273 m/s合成3室は2 m上限・欠測なしで最大12.2〜17.4 mm。短距離設定の実機への適否や現行設定は未確認。次は初回観測以前のドリフトと復帰時の観測可能軸を別々に扱う。

### 2026-11-29　PhysXで同色2球の遮蔽探索・制動・低速の寄せ直し

Z上限付近での探索に、木枠で部分遮蔽された同色2球の合成RGBを接続。PhysX 1 ms、カメラ20 Hz、処理遅れ50 ms、7速度×2撮影位相で評価。0.2 m/sは停止後に対象を失い、0.4 m/sは2条件とも同じ球を再取得して木枠とのすき間20.5〜31.7 mmを確保。試した0.5〜1.0 m/sは木枠の保守的な衝突形状または禁止境界へ侵入。全14件中12件再取得、対象の取り違え0。0.4 m/sで追加した寄せ直しは、微速からゼロ指令に替えた際の約22 mmの戻りを考慮して停車候補を選び、再静止・再観測後にアームを駆動。2位相で寄せ移動95.7/84.9 mm、最小すき間8.97/8.85 mm、吸着口の球中心誤差0.36/0.30 mmで5 mm以内100 msを達成。位置合わせの試験で球の吸着・持ち上げは未評価。次は床摩擦・自己位置誤差・対象配置を変え、寄せ直し時の離隔と保持移行を検証する。再現手順はsimulation/isaac_sim/perception/README.md、結果はoutput/pickup-braking/。

### 2026-11-29　壁が初めて見えるまでの並進・方位と模擬ジャイロの整合

正しい開始姿勢から4.5秒、J5一時滑り付きのF405予測の地図XY誤差を分解。左の機体並進由来は(−10.5,−6.2) mm、相対方位由来(+4.0,−19.8) mm、合計半径26.8 mm。右は各(−12.4,+2.1)、(−11.5,−42.9)、合計47.3 mm。左右の高速PhysX走行を再実行し、従来ログとの真値列完全一致を確認。剛体姿勢と角速度の全軸を各物理tickに保存し、真の機体並進と1 kHz角速度台形積分の組合せで方位だけを検査。4.5秒の水平誤差は左12.61／右49.89 mm、方位差−0.072／−0.224度。世界Z、機体Z、水平面へ投影した前方向の角速度の3通りが同値（水平差0.001 mm未満）。投影軸の選択や単純な高周期化で説明できず、シム出力の姿勢と角速度に残る不整合を確認。実機ジャイロの誤差とは異なる。次は接触解法と離散姿勢増分の関係を検証し、独立したセンサーモデルで再評価する。

### 2026-11-29　接触解法による角速度整合差と初回壁補正の再検証

TGS 12/2の左右同じ直進開始2秒で角速度積分が姿勢より0.152°遅れ、右3.502秒で−0.342°。1 ms刻み±3 msの時刻比較は左右とも0 msで最小RMSE。最高速指令を保ち、接触解法だけを変えて左右各1回再収録。4.5秒での角速度由来水平誤差（真の機体並進、左/右）はTGS 12/2で12.6/49.9 mm、TGS 12/8で17.8/54.7 mm、PGS 12/2で8.0/7.4 mm。PGS実到達は約4.08 m/s。別軌跡なので実機一致は未確認。反対側ログで輪倍率校正、J5一時滑りと2秒欠測込みで100 Hz採点。6 m測距の水平最大はTGS 12/8で16.2/18.2 mm、PGSで14.0/13.3 mm。2 mのPGSでは初回壁補正（4.5秒）で右18.7→100.7 mm。既知初期位置からF405予測＋観測壁だけで補正する --trusted-seed を実装し、PGSの2 m最大が66.6/107.2→14.2/18.8 mm。元TGSの同条件27.8/48.5 mmは未達。既定は変更なし。次は初期ずれがある場合の一壁再捕捉とシム・実機での運動再現性を評価。

### 2026-11-29　初期方位ずれを含む一壁再捕捉

2 m測距・片輪滑り・2秒欠測の約4.08 m/s切返し。開始XY既知で方位に±0.2°を注入し、初回に壁法線距離と開始点からの回転感度で積算変位を補正する --align-start を比較。初回補正の到着4.55秒以降の100 HzピークはTGS/PGS左右8条件で10.3〜16.9 mm。最悪のTGS右−0.2°は152.1→16.9 mm。別LiDARノイズseed 219のTGS左右4条件は11.6〜16.3 mm。一方、補正到着前を含む全区間ピークは主試験で20.5〜99.5 mm、全域20 mmには未達。初期Xを+30 mmずらすと壁接線方向の誤差が残り、復帰後も20 mmを超える条件がある。次は発進前に拘束可能な初期姿勢と、初回壁観測前の方位・並進精度を別々に検証。実機には未適用。

### 2026-11-29　床球回収の最終目標を全軸協調に決定

吸着口と球の相対位置・速度を基準に、足回りXY・旋回とアームθ・R・Zを協調させる方針を決定事項に保存した。現在のシムで確認済みなのは再静止・再観測後の位置合わせまで。次はZを探索高さに保持し、制動中にθ・Rで車体の動きを補う試験を行う。比較条件と評価量を simulation/isaac_sim/perception/README.md に記載した。

### 2026-11-29　静止時の壁数と高速区間の精度

発進点近くに有限の側壁と直交面を合成し、走行中も同じ地図・有限壁への遮蔽込み走査を使用。2 m測距、静止11走査、初期誤差(+30,−15 mm,+0.2度)。静止ノイズ3系列で、無壁はランク0、一壁は2（接線の+30 mmが残る）、二壁は3で水平誤差3.7〜4.2 mm・方位絶対誤差0.044〜0.053度。約4.08 m/s・J5過渡滑り・2秒欠測・取得時刻補正の全区間ピークは二壁PGS左8.4/右23.0 mm、TGS左33.7/右51.5 mm。右PGSピークは復帰直前4.54秒。左PGSの通常Nav2再生経路でも8.396 mmを再現。仮想壁の追加は光学モデル上の試験条件。実機の壁配置・測距バイアス・性能は未確認。次は発進点の壁を離れてから再捕捉するまでの相対方位・並進ドリフトに注目。

### 2026-11-29　発進ジグの初期姿勢再現性とF405方位源の感度

ユーザーは発進姿勢を再現するジグを検討中。寸法公差の確定や機構の変更はなし。既存の約4.08 m/s・2 m測距・発進点に追加壁なし・J5過渡滑り・2秒欠測の左右ログで、初期位置/方位を別々にずらし、同じ生入力をF405 SILで再生。既知位置の壁追跡と初回積算変位補正あり。開始誤差ゼロの左/右水平ピークはPGSで50 Hz native 20.7/29.0、輪方位の不一致補正14.2/18.8、輪間補間＋50 Hzジャイロ積分12.1/14.3 mm。TGSはそれぞれ35.4/46.0、26.9/48.0、23.8/55.5 mm。PGSの輪間補間では初期XまたはYの±5 mmを単独注入した最悪16.6/19.0 mm、初期方位±0.05度を単独注入すると18.4/22.0 mm。いずれも公差感度で、ジグの実測値ではない。実機では地図上の発進基準姿勢と、繰り返しセット時のXY・方位の分布を別に測る。

### 2026-11-29　低位置LiDARの球列遮蔽と断片化した壁の方位

ジグで開始姿勢が一致する仮定、既存の片輪滑り・2秒欠測・2 m測距・約4.08 m/sの左右接地ログ。復帰側の壁手前に直径65 mmの静止球31個を0.30 m間隔で置いた光学ストレス試験。39.8 mm高さの円断面で先に当たる球だけを描画し、同じ測距ノイズで球なしと比較。球が有効走査の壁ビーム約16%、単一走査で最大約29%を遮蔽。TGSの最大は左右26.9/48.0→39.7/67.3 mm、候補球の除外だけでは同値。同一地図壁に一致する走査片を集約して方位推定すると左右26.9/48.0〜49.6 mm。右の別ノイズでは超過時間が3.71→4.86秒に悪化し、共通設定へは未採用。PGSは全条件14.2〜19.1 mm。別途、4.273 m/s合成走行・左右反転なしの3室×2ノイズ、2 m測距・側方静止球16個・欠測なしは除外＋結合で13.3〜17.4 mm。実機・移動球は未検証。

### 2026-11-29　トレンチ進入直前に床球を回収する作戦候補

低位置LiDARの複数走査を撮影・取得時刻の車体姿勢で共通座標にそろえ、入口へ向かう経路から拾える球を選び、カメラで色と中心を再確認する案を検討。床上で寄せる場合はルール2.00の搭載・投擲の定義と§2.5.4を区別する。既存のLiDAR中心精度は静止球での評価。次の比較候補は自然に転がった球の回収と方向を付けて床上で寄せた場合の回収率・進入までの所要時間。作戦採用・動球追跡試験は未実施。

### 2026-11-29　固定軌跡の速度域比較と低速片輪滑り検出

左右TGS/PGSの生カウントと角速度を速度1/2/3/4.273 m/s相当に時間伸縮し、同じ経路位置付近に2秒欠測を置き、その中でJ5−1%を0.5秒注入。ジグ初期誤差ゼロ・2 m測距・球列と壁片結合。1 m/sで固定しきい値は4/4件で未検出、水平ピーク124.8〜173.5 mm。80 ms平均前後速度に比例し下限0.025 rad/sの試作では4/4件40 ms後に検出し9.6〜31.3 mm。無擾乱の速度4点×左右×解法で誤検出0。最高速相当は15.1〜49.5 mmで4件中1件のみ20 mm以内。別にPGS右を速度指令1/2/3 m/sで接地から再実行し、100 Hz真値ピーク1.213/2.321/3.399 m/s。全区間ピークは固定83.1/26.1/22.5 mm、可変3.7/27.2/22.5 mm。実機採用なし。低速での見逃し対策が接地再走行でも再現した一方、中高速の残差と実機滑り・ジャイロ雑音での識別は未確認。

### 2026-11-29　開幕の側面押しで退出路を作り、進入経路上の球を条件付きで回収する案

前項の作戦意図を修正。初期位置で機体を囲む床球を、球が床に接したまま機体側面で押し、機体が抜けられる幅を作るのが第一目的。退出後に低位置LiDARで押し出された球を再観測し、トレンチ進入経路からアームが届く自色球だけをカメラで確認して回収する。適した球がなければそのまま進入する。次のシムでは同じ開幕配置で側面押し後の退出可否をまず採点し、その上で道中回収の有無による保持球数と進入時刻の差を比較する。作戦候補であり、側面押し・動球回収は未検証。

### 2026-11-29　単一輪滑りの側識別と前後移動量補正

同じ80 msの車輪/ジャイロ不一致から、両輪の旋回成分を除いた速度と直前の共通前進速度の傾向を比較。最初の方法は加速開始時に128件中6件の左右誤識別があり、80 ms中の予測速度変化が左右差の半分以上なら側識別を見送るようにした。PGS右4走行・8開始時刻・J5/J6・±1%の128件で56件識別、72件保留、誤識別0。別開始時刻・0.31秒・−0.5/+1.5%の128件で65件識別、59件保留、4件不一致未検出、誤識別0。速度指令を変えた独立PGS右走行の水平最大は可変しきい値のみ→前後補正ありで1.213 m/s 3.7→2.1、2.321 m/s 27.2→25.7、3.399 m/s 22.5→19.4 mm。最高速4.273 m/s相当の時間伸縮試験は球除外・壁片結合でPGS左15.1→9.8/右20.1→13.8、TGS左37.0→33.3/右49.5→49.8 mm。方位源・接地条件への依存は継続。実機係数・ファームは変更なし。

### 2026-11-29　開幕の側面押しと道中回収を最終ビジョンとして保存

ユーザー指定により、退出路を作り、その結果を見て進入動作のついでに拾う一連の動作を長期目標に位置付けた。簡略形状による予備シムに着手した段階で区切り、押す角度や速度の採用は保留。将来この作戦を検証するときは、シムと実機で接触後の球の進行方向・転がり距離のばらつきを照合する。

### 2026-11-29　床球回収の基本方針

通常の対象は位置が既知で静止している自色球とする。既知位置を接近目標に使い、捕球時の相対位置はカメラで確認する。次の全軸協調シムも静止球を基準に、制動中の車体の動きを補償する。開幕に押した球の道中回収は将来の選択肢として扱う。

### 2026-11-29　2.32 m/s無観測区間の方位分解と実ジャイロ静止残差の重畳

右PGS・2 m測距・2.321 m/s走行では有効な壁ビームが全区間ゼロ。前後補正後の最大25.7 mm時点6.72秒で、真値による地図XY分解は機体並進(+0.98,−0.18) mm、相対方位(+5.49,+24.97) mm。通常区間の方位を50 Hzジャイロ積分と輪で0/50/100%比較し、同走行の最大25.7/22.7/19.7 mm。100%でもジャイロ取得間は1 ms車輪予測。実F405スイング r90g3-S0 の静止gz_rawから先頭5秒平均を引き、後続8秒×6窓を順番に重畳。ピーク1.21/2.32/3.40 m/sで最大1.2〜3.2／15.8〜24.0／6.6〜12.9 mm、20 mm以内は6/6・3/6・6/6。実走振動は含まない。4.273 m/s時間伸縮試験（追加静止雑音なし）は100%でPGS左右8.4/6.8 mm、TGS左右24.3/58.7 mm。既定は変更せず。次は壁の見えない区間でのジャイロ残留バイアスと、車輪側の低周波方位誤差を実ログで区別する。

### 2026-11-29　実機スイング往復角度で方位源を独立比較

公開r90g4動作16試行×4区間。各停止区間の中央1/3のモーター実測角中央値の差を基準に、F405輪カウント差とS0静止平均除去後の実ジャイロ積分を比較。ホスト開始ブラケット中央/両端での角度差変動はジャイロ最大0.038度、車輪0.032度。正/負方向の符号付き誤差中央値は車輪−0.713/+0.589度、ジャイロ−0.156/+0.012度。動作プロファイル単位で全反復を除外し他プロファイルだけで校正した車輪旋回倍率で、未使用区間RMSが0.667→0.328度、最大1.057→0.720度。静止バイアス除去後のジャイロ単独RMS/最大0.251/0.585度、校正輪と半々は0.271/0.541度。固定具での5/25度往復、保持間の角変位評価。走行中の絶対姿勢や並進精度を検証したものではなく、係数は実装へ反映せず。次はこの角度誤差の再現性を独立した実走条件で照合する。

### 2026-11-29　発進ジグの位置・方位ずれを最高速相当で同時評価

4.273 m/s時間伸縮・球列・2 m測距・2秒欠測・片輪滑り・50 Hzジャイロの既存左右ログを固定し、推定器の初期XYだけを半径3 mmの4方向、初期方位を各±0.03度／±0.10度に設定。ずれゼロで既存4ピークを再現。PGS左右の走行中水平最大はゼロで6.8〜8.4 mm、±0.03度で7.0〜14.9 mm（16/16が20 mm以内）、±0.10度で20.8〜34.0 mm（0/16）。TGS左右はずれゼロで24.3／58.7 mm、±0.03度でも10.0〜69.8 mm（4/16）。ジグの取り付け精度・再現性は未測定。次は発進位置を繰り返しセットし、地図基準の平均ずれと繰り返しばらつきを分けて評価する。

実スイングr90g4で学習した車輪旋回倍率1.024784を固定し、別の運動条件r45h1（7試行28区間）とr45c1（7試行42区間）へ適用。モーター実測との角変位RMSは0.928→0.329度／1.890→0.314度。連続スイングの折返しはモーター実測極値で照合し、同期ブラケット端での車輪角変位の変化は最大0.280度。取り付け変更や自由走行での再現性は未検証。係数は解析のみ。

### 2026-11-29　道中回収の段階目標を保存

通常回収は既知位置の静止球を基準とする。将来の道中回収は、開幕に押した自色球が進路脇で止まった後に見つけて拾う段階から始め、ゆっくり転がる球を減速中の全軸協調で拾う段階へ進める。この2段階を設計決定事項に記録した。

### 2026-11-29　最高速相当・壁補正前の方位誤差と実ジャイロ倍率

4.273 m/s時間伸縮、ジャイロ50 Hz、既知発進姿勢。TGS右はF405単独で2.92秒に半径20 mmを超え、初回壁取得4.40秒の補正到着直前4.44秒で水平58.7 mm。地図XY分解で機体並進(−3.27,−2.48) mm、発進後の相対方位(−14.77,−53.46) mm。ログ角速度をシム姿勢差分由来の角速度に置換する診断を追加。左右×接地解法2種の全区間最大7.1〜9.7 mm。実スイングr45c1の応答倍率0.996047と静止残差6窓を合成すると最大27.1 mm、20 mm以内21/24条件。別スイングr90g4から得た倍率補正1.00299で最大16.0 mm、24/24。補正は実測r45h1/r45c1でも角変位RMSを0.288→0.239度／0.383→0.236度に改善。元のPhysX角速度に同じ倍率を掛けた対照ではTGS右58.7→67.0 mm。シム真値由来角速度は原因切り分け専用。走行振動・姿勢変化・初期ジグ誤差を含む実走精度は未検証。次は実走中に外部位置または既知壁から独立に方位を照合できる区間で残差を評価する。

### 2026-11-29　壁から独立に実走前後のF405相対方位を照合する解析を追加

tools/odom/wall_turn.pyで同時収録のCDR LaserScanと0x304を読み、同一壁面の法線から停止間の角変位を測る。正立・上下反転を明示し、球などの短い前景、短すぎる壁、停止中の動き、CAN欠番・世代変更を検査。実ROS 2シリアライザを使った合成収録（壁距離1.2→1.5 m、2 mm測距ノイズ、4ビームの前景、真の角変位−25/0/+25度、正立・反転）で注入したF405誤差+0.35度を+0.318〜+0.363度として回収。短い壁区間は6条件すべてで棄却。このPCの既定ROSドメインに観測時点で/scanはなく、実走同時収録は未評価。次は実走で同一平面が見える停止区間を使い、測定の繰返しばらつきと走行後の方位ずれを比較する。

### 2026-11-29　最高速相当で有効測距2〜6 mを比較

4.273 m/s相当の時間伸縮ログ、左右×PGS/TGS、ジグ初期誤差ゼロ、50 Hzジャイロ、球列・一輪滑り・2秒欠測・壁片結合の同一条件。光線生成・球除外・歪み補正で同じ有効測距を適用。測距ノイズ2系列（834/219）で2/3/4/5/6 mの全走行ピークの最悪値は61.8/58.7/68.9/29.9/19.5 mm、半径20 mm以内は5/8、6/8、5/8、6/8、8/8。6 mでさらに4系列を加えたところ計20/24条件、最悪22.5 mm。実機で6 mの壁が安定して測れるかは未確認。次は超過した走査で壁方位・並進補正と欠測中のドリフトを分けて評価する。

### 2026-11-29　最高速相当で壁観測を失う時刻と長さの影響

4.273 m/s相当、6 m測距・2秒欠測で超過した4条件は全て壁補正の再到着直前4.44秒に最大。最悪22.5 mmのTGS左を欠測前の最終走査2.30秒基準で分解すると、初期XY(−3.18,−4.32)、機体並進(+2.13,−1.82)、その時点の方位ずれによる変位(−5.24,+17.34)、以後の相対方位(−3.27,+9.20) mm。過去0.2/0.4/0.8秒の壁方位オフセット中央値は最悪25.7/29.4/32.3 mm、既定の単一走査を維持。

球・片輪滑り・50 ms遅延・ジグずれゼロの同一入力で、左右×接地解法2種×ノイズ6系列の24件を再生。6 mで追加欠測なしは24/24で20 mm以内、最大7.7 mm。欠測開始1/2/3/4/5秒を個別に試すと、0.5秒欠測120/120・最大8.9 mm、1秒欠測120/120・最大14.8 mm、1.5秒欠測106/120・最大25.3 mm。同じ軌跡の再生条件数で、独立実走の成功率ではない。2 mでは追加欠測なしでも6/8・最大44.7 mm。次は2 mでも走路近傍の既知面が見える実フィールド条件で、連続して方位が拘束される間隔と精度を測る。

### 2026-11-29　サプライ回収のマイルストーンと最初の全軸協調試験

docs/software/SUPPLY_PICKUP_MILESTONES.md に既知の静止球、実機での回収、開幕の退出と停止球の道中回収、動球回収までの判定項目・証拠・未検証範囲を整理した。04aはPhysXの既知固定XY、Z保持、θ・Rの100 Hz補償と軸固定を比較。制動1.8秒間の最大水平誤差は0.05 m/s指令で31.82→2.24 mm、0.4 m/s指令で61.87→38.46 mm。各1試行でカメラ・オドメトリ誤差なし。次は中間速度で区間最大5 mm以内の範囲を調べてから、撮影時刻の球位置とオドメトリに接続する。実機設定・ファーム変更なし。

- 2026-11-29 23:14 JST、11月30日0:00のF405直進性比較タイマーを再起動し、systemdで active/waiting と次回時刻を確認。既定USD・共有ライブラリ2本を読み込み確認。本試行は開始時刻待ち。

### 2026-11-29　既知木枠面を候補にした大会フィールド高速区間の照合

大会USDの木枠面を事前抽出し、F405予測から各光線の最初の交点を計算する試作を追加。短い木口は遮蔽計算のみ。0.4 m以上の面を候補に、端から25 mm以内・予測距離と離れた反射を除き、残ったビームの面に沿う広がりで方位に効く面を選ぶ。独立した法線が見える場合は2面を使用。取得できた面名を記録。真値は路線配置・光線生成・採点に限定。

2 m測距、39.8 mm走査高さ、角材・30球・6かご初期配置（かごは円断面近似）。4.269〜4.273 m/sピークの既存時間伸縮ログ0.6秒・弦長2.56 mをトレンチ手前へ配置。2陣営×左右旋回×2接地解法×3ノイズ×初期XY半径3 mmの4方向×方位±0.03度。無欠測192条件では旧方式最大13.49→既知面7.32 mm、0.3秒欠測192条件では10.94→9.50 mm。無欠測で区間内に到着した5走査の方位観測は旧1〜5回→全件5回。代表赤ではBay1_Northの北面を継続使用、進入2走査はBay1_Westの西面も使用。近接物と車体中心の最小距離0.308 m。外側通路5.1 mでも試したが球・かごとの余裕が小さく視界の参考のみ。30×8 m室・6 m測距・2秒欠測の既存24条件に同方式を単独適用すると20→19件が20 mm以内、最悪22.5→26.3 mmで全域置換は未採用。実機走行と加減速込みの大会全経路は未検証。次は大会路線の複数区間で候補面の連続性、地図寸法誤差、球の移動・ジグずれへの耐性を確認する。

### 2026-11-29　図面と現物の木枠区画ずれ・ジグからの事前照合

大会トレンチ2.56 m、約4.27 m/s、2 m測距、0.3秒欠測、走行開始誤差(+3 mm,0,+0.03度)。赤Bay1／青Bay3の区画を物理側だけで剛体移動し、無補正地図のビット一致を確認した。左右・接地解法・陣営・ノイズ3系列・正負の48条件。X/Y各5 mmずれは最大14.0 mm、各10 mmと0.2度の同符号ずれは36/48が20 mm以内、最大29.4 mm。位置既知のジグから区画の直交2面を静止12走査で照合し、区画中心の並進と回転を保存して使う試作を追加。校正時は走行時と逆の初期誤差(−3 mm,0,−0.03度)、別ノイズ・一つの校正用軌跡を使用。陣営・物理ずれの符号別に計4つの補正値を固定し同じ48条件に適用すると48/48、最大12.13 mm。実機未確認。別々の木枠の傾きや反り、2面を同時に見られない現場配置は未検証。次は区画の剛体変換で説明できない局所ずれによる誤補正と、走行中に使う面の選別を確認する。

### 2026-11-29　木材一本だけがずれた場合の事前測定

物理側の区画の長辺材または進入側端材だけを地図Y方向±10 mm・中心回り±0.4度ずらした（符号4通り）。赤青トレンチ約2.56 m、2 m測距、最高4.27 m/s相当、0.3秒欠測。材別に面の法線方向ずれと傾きだけをジグ上の12走査から推定し、観測できない接線方向は補正せず。走行時と逆のジグ誤差、校正3ノイズ系列を使用。同じ配置・校正系列では1回の補正を左右・接地2解法・走行ノイズ3種に使い回した。単一走査の強度基準をそのまま静止校正にも使うと長辺材の方位が得られず一部29.4 mm。静止反復数に応じた基準で両材を照合し、材別補正は計576条件すべて20 mm以内（最悪12.50 mm）。区画剛体補正は同条件最悪14.89 mm、無補正最悪28.42 mm。保存済み材別補正の読み戻しで採用面・ピークが一致。一本ごとの剛体ずれを対象にした光学再生であり、材自体の曲がり、実機ジグ上のスキャンでの再現性は未確認。

### 2026-11-29　Isaac Lab並列試験用にGPUを解放

23:22 JST、ユーザー指定の12時開始の並列試験を優先。本作業からは、試験終了の連絡までIsaac SimやGPUジョブ、高負荷の並列再生を起動しない。完了したPGS単発の短距離試行（4.273 m/s指令0.85秒、ゼロ指令2秒）は tmp/field-stop/short.json に保存。真値ピーク2.565 m/s、移動約2.577 m。TGS短距離試行は本作業のプロセスだけを終了（exit 143）。次は保存済みログを使用した発進〜減速の自己位置評価。実機・最高速全域の達成は未確認。

### 2026-11-29　保存済み短距離PGS走行を発進から減速後まで採点

GPUを使用せず低優先度CPU 1コアで再生。0.85秒の4.273 m/s指令と2秒のゼロ指令の接地ログをトレンチ手前の2.577 mへ配置、途中の姿勢リセットなし。実到達ピーク2.565 m/s・2.85秒、同じ生カウントと角速度を時間伸縮したピーク4.272 m/s・1.712秒。別走行の輪倍率・片輪−1%の過渡滑り・10 ms予測、木枠2 m測距・初期(+3 mm,0,+0.03度)。赤青×測距ノイズ3系列×無欠測／0.4〜0.9秒欠測／0.7〜1.2秒欠測で各18条件。100 Hz水平最大は2.565 m/sで10.70 mm（0.18秒）、4.272 m/s相当で10.23 mm（全条件0.25秒）。同一条件のF405単独最悪は10.34／10.53 mm。短い直線では両方20 mm内でLiDAR追加の改善幅は小さい。高速度相当のピークは欠測前。実機の加減速能力・曲線経路は未評価。次は記録済み旋回ログで方位を拘束する観測面の有無と比較する。

### 2026-11-29　最高速旋回の壁位置・壁方位補正を独立比較

保存済み30×8 m室、時間伸縮ピーク4.273 m/s相当、6 m測距、球遮蔽・2秒欠測・ジグ誤差ゼロ。左右×接地2解法×ノイズ6系列を単一CPUで再生。伝播を共通にし、既知面の照合結果を反映する成分だけを変更。走行中20 mm以内／最悪はF405単独6/24・71.74 mm、壁方位のみ17/24・66.33 mm、壁法線方向の位置のみ18/24・52.71 mm、両方19/24・26.33 mm。両方の補正量を半減すると18/24・30.45 mm。姿勢3変数の共分散を伝播するEKFも単一の仮定雑音設定で18/24・32.33 mm。大会区画で有効だった既知面方式を長い室内の既定には採用せず。次は初期位置誤差・実機壁配置を含むログで、欠測前に方位を拘束する基準長と観測残差を評価する。

### 2026-11-29　実機収録形式から材別補正までの接続

F405/ROS同時収録の静止窓を抽出して材別地図補正に入力するCLIを追加。LaserScanの開始角・角度刻み・本数・有効距離・上下反転符号を使用し、同一ヘッダー時刻の重複を除外。1コアCPUで実ROS 2 CDRを往復する合成361ビーム×12走査、真のBay1_North法線+10 mm・角度−0.4度に対し+10.66 mm・−0.372度。保存値を独立した最高4.273 m/s相当・赤側TGSの2.56 m再生（0.3秒欠測）に渡すと最大21.81→5.22 mm。F405が9 mm動いた窓は棄却。校正時はジグ姿勢・TF既知、3 mm独立測距ノイズ。現物木枠やセンサー固有の系統誤差は未検証。次は実機の同時収録でジグを置き直した際の面ごとの再現性を照合する。

### 2026-11-29　測距オフセットの静止測量への混入と既知面の選別

赤青トレンチ2.56 m、4.27 m/s相当、木枠一本のY±10 mmと逆符号の角度±0.4度、測量・走行で逆のジグ誤差、0.3秒のスキャン欠測。物理距離に校正時と走行時共通の定数を加えた。距離偏り0、±5、±10、±20 mmで、全候補を使用した走行中の水平最大は11.90、12.96、13.15、37.89 mm。±20 mmで超過した4/64はすべてジグから長辺材を測量できなかった条件。測量済み材だけで更新し、残りを遮蔽物として扱う診断では同64件中63件が20 mm以内、最悪20.56 mm。別の校正・走行ノイズで±20 mmを再試験し、全図面材27/32・最大22.42 mm、測量済み材32/32・最大18.25 mm。CPU 1コア。均一で時不変な加算バイアスの仮定で、実機の材質依存や測距バイアス値は未検証。試験用オプションのみ追加。

### 2026-11-29　独立した平面観測による定数測距偏りの切り分け

静止NPZの同一壁角度域に、未知の面距離・法線と加算バイアスを径方向残差で同時フィット。角度が狭く定数偏りを分離できない場合を棄却。0.85 mの平面、±58度、12走査、12 mm独立ノイズ・前景6ビーム、偏り−20/0/+20 mm×正面角3×ノイズ4の合成36条件で推定の最大絶対誤差4.02 mm。±12度は全件棄却。独立校正の固定値をジグ測量と走行の有効ビーム両方に適用し、測量済み材だけで更新。4.27 m/s相当・2.56 mの±20 mm条件は補正前63/64・最悪20.56 mmから64/64・12.45 mm。各符号で推定誤差最大の校正値を使い、別の走行・ジグノイズでは32/32・9.90 mm。一方、真の偏り0で壁に横1 m地点で±3 mmの二次曲率があると推定偏り−11.70/+10.06 mm。単独の壁の小残差は実機校正の正しさを証明しない。実機は平面性を独立確認できる基準面での収録が未実施。解析のみ・低優先度CPU 1コア。

### 2026-11-29　経路上の既知面を反対陣営の独立往復で評価

保存済みの大会接地シム28.6秒（赤4.63 m・最大0.376 m/s、青4.94 m・0.352 m/s）で2 m測距、往復・正逆旋回を連続再生。初回走査の2部材に固定すると赤/青最悪13.0/24.7 mm。図面の全材では13.0/14.6 mm、F405のみ33.2/88.3 mm。片側の既存走行で時刻×独立した法線軸のカバーが増える順に選び、180度対称の部材名へ変換して反対側へ適用。初期ずれ3条件×旋回時2秒欠測有無で各6件。事前上位2材は赤16.5／青17.7 mm、上位4材で13.0／14.6 mm。追加の異なるトレンチ2.56 m・4.27 m/s相当区間では上位2材で8/8条件とも区間内に到着した方位観測がゼロ。上位4材で8/8が2回観測。低速コースでの順位の他経路への適用は個別再評価が必要。真値は採点のみ、単一CPU、実機検証なし。

### 2026-11-29　走行中の実収録形式で既知面と無観測時間を追跡

F405 capture_usを遅延・時計倍率の明示した仮定でホスト時刻に対応させ、ROS LaserScanの先頭ビーム時刻・ビーム間隔・上下反転・マウントTFを使用して各ビームを終端F405姿勢へ歪み補正するオフライン経路を追加。選択部材と材別校正を使い、毎走査の採用面、方位観測回数、記録端を含む最長無観測時間を出力する。保存済み赤側28.6秒の瞬時走査・F405をROS CDRとCAN復号形式に変換した286走査で、独立側で選定した4材の使用面が直接シム再生と全件一致、方位観測286回・最大間隔0.10秒。別の4.27 m/s・0.6 rad/s・12.5 ms走査の理想平面テストで、反転スキャンの法線方向最大誤差は補正前39.75 mm、補正後5 mm未満。ホスト遅延・F405時計倍率と実走精度は未検証。GPU使用なし。

### 2026-11-29　独立位置基準の時刻とマーカー位置を含めた採点

保存済み赤側28.6秒・最高0.376 m/sのシム真値を200 HzのマーカーCSVに変換し、F405受信時刻で比較。車体前方150 mm・右50 mmのマーカー、照合遅延20 msの仮定、事前選定4材で2861件中2860件を採点し、半径誤差最大11.68 mm、RMS 3.45 mm、20 mm超過0件。末端1件は基準時刻範囲外。4.273 m/s等速の採点器単体テストで5 msの基準時計ずれが21.365 mmとして現れ、補正到着前と基準欠測中の扱いも確認。CPU 1コア、実機未検証。次は実測同期誤差・外部基準位置精度の分かる走行記録との照合。

### 2026-11-29　100 Hzの出力間を1 msごとに採点

2.577 mの発進〜停止ログでF405の遅延10 ms・走査補正の遅延50 msを仮定。100 Hzの各更新時刻まで外挿した位置を次の更新まで保持する場合と、同じ過去2フレームの地図変換前のXY速度を照会時刻まで外挿する場合を比較。赤青×走査欠測なし／0.4–0.9秒／0.7–1.2秒、単一ノイズseed。1 ms真値採点では、接地計算ログ（最高2.565 m/s）は保持30.86 mm・照会時外挿11.05 mm、同じ経路を4.273 m/s相当に時間圧縮したログは43.63 mm・10.51 mm。保持は各速度6/6条件で超過、照会時外挿は各0/6。最初の2枚がそろうまでは原点相対位置を保持。固定遅延、直進限定のオフライン比較。次は実際の制御側の照会時刻・遅延分布と照合。出力 tmp/field-stop/between-frames.json。

### 2026-11-29　F405受信ジッタと連続欠落時の現在位置外挿

2.577 mの発進〜停止ログで、100 Hz F405の受信遅延を5–15 msの一様整数乱数（固定seed・同じ系列、FIFO、初期姿勢は時刻0で既知）とし、照会時刻より前に届いた直近2件だけでXY速度を外挿。赤青×LiDAR欠測3条件、走査補正は50 ms遅延、1 ms間隔で真値採点。F405欠落開始は各走査時刻の10 ms後を100 ms刻みで走査し1走行につき1回注入、走査内の歪み補正に必要な時刻を避けた。接地計算（最高2.565 m/s）は0/1/2/3/4/5件連続欠落で水平最大11.29/11.50/12.79/13.35/14.71/16.14 mm。4.273 m/s相当への時間圧縮は同11.46/12.26/17.22/19.24/25.09/30.08 mm。4件欠落の最悪点は発進0.164秒、最新観測の経過64 ms。4/5件欠落で赤青×LiDAR条件すべてに超過する注入箇所があった。固定のLiDAR系列・直進のみ、シムの境界値を実機の判定閾値には採用しない。再現スクリプトと集計は tmp/field-stop/replay_f405_jitter_drop.py と f405-jitter-drop.json。実機の外部基準・共通時計での通信遅延は未収録。

### 2026-11-29　直進中のF405連続欠落を欠落前の加速度で補間する試験

オフラインの照会時刻予測で、直近10 msのXY平均速度とその前30 msの平均速度の差から加速度を推定し、最新速度区間の中心から照会時刻までの変化を加算した。連続した100 Hzの5点がそろわなければ従来の2点速度外挿。等速法と同じ走行・走査・欠落時刻では、4.273 m/s相当の4/5フレーム欠落時の最悪水平誤差25.09/30.08 mmが14.01/15.41 mm。走査後10/20/30 msに欠落開始を広げ、予測用XYをF405通信の0.1 mm分解能に量子化、LiDARノイズ・受信ジッタ2系列で走行全体を再評価。5件欠落の最悪は接地計算2.565 m/sで14.11 mm、最高速相当で17.28 mm。単一直進軌跡・走査中の欠落を除く。試験コード tmp/field-stop/replay_acceleration_quantized.py。実機制御には未適用。次は曲率変化・横滑り時の加速度予測の有効性確認。

### 2026-11-29　高速左右旋回で照会時の加速度外挿を独立再生

保存済みの左右旋回接地ログ（各8秒、最高4.078 m/s、方位幅約26–27度）で評価。30×8 m仮想室・6 m測距の保存済み壁照合付きAMCL補正と、F405の0.1 mm量子化位置・受信遅延5–15 ms・2系列を使用。走査補正到着50 ms、F405欠落注入は各100 msの+10/+20/+30 ms、各ケースを1 ms刻みで採点。5件連続欠落では走査正常時の定速／加速度外挿の最悪16.38/16.46 mm、走査0.5秒欠測時19.01/19.83 mm。各観測条件948通りの注入で20 mm超過なし。同じ軌跡と走査の反復で独立走行数は2本。旋回では加速度項は最悪値を少し押し上げ、20 mmまで約0.17 mmしか余裕がない。2 m測距・実機限界速での旋回は未検証。評価コード tmp/f405-speed-turn/predict_receipts.py、出力 predict-receipts.json。GPU使用なし。

### 2026-11-29　大会2 m測距・高速旋回で予測速度の平均区間を比較

赤青トレンチ、初期球と木枠を含む測距断面、左右旋回×2物理ソルバー由来の時間圧縮ログ。0.6秒約2.56 mの区間で最高4.269–4.273 m/s、方位幅8.30–8.51度。区間前50 msのF405履歴を保持。初期X+3 mm・方位+0.03度、走査補正50 ms遅延、F405の5件欠落、0.2–0.5秒の走査欠測。各乱数セット288再生。定速・従来の加速度（10 msと30 msの速度差）・変更案（連続2区間各20 msの速度差）で最悪11.54/22.10/8.15 mm。別の走査ノイズと受信ジッタでは14.06/23.40/10.35 mm。変更案は5点が連続でなければ2点の等速予測に戻す。直進の発進〜停止ログも再評価し、2乱数系列・5欠落時の最悪は接地2.565 m/sで11.75 mm、4.273 m/s相当で17.28 mm。実験スクリプト tmp/field-turn-receipts/replay.py、independent.py、tmp/field-stop/replay_window20.py。現時点では試験用予測で、実機・走査歪み補正と重なるF405欠落・長時間の高速旋回は未検証。

### 2026-11-29　走査中のF405欠落を木枠照合・制御照会の両方に反映

2 m測距・球を含む既存の最高4.269–4.273 m/s相当の短区間で、100 HzのF405を5件連続欠落させる時刻を12.5 msの走査と重ねた。0.1 mm／0.001度に丸めた生存フレームのみで各ビームの姿勢と照合アンカーを再補間し、上側フレームの到着後に50 msを加えてから補正を採用。補間幅は最大60 ms、走査終端から補正利用まで最大115 ms。赤青・左右・2ソルバー・受信ジッタ2系列で、走査0.3秒欠測併用・F405欠落ありは走査ノイズごとに400再生。2つのノイズで20 ms×2の加速度予測は最大9.33/11.39 mm、定速11.83/12.20 mm、10 msと30 msの加速度予測24.14/25.27 mm。再生コード tmp/field-turn-receipts/overlap.py。実収録のprepare_route_captureは現状の連番チェックでF405欠落を拒否するため、この結果はシムでの処理候補。実機運転側への反映・実測は未実施。

### 2026-11-29　収録経路でF405の短い通信欠落と世代変更を区別

prepare_route_capture に --allow-short-odom-losses を追加。前後の有効な姿勢が同一boot／frame epoch／設定版で、欠落5件以下・capture間隔60 ms以下なら走査の歪み補正を補間できる。既定の連番必須を維持、シーケンス折り返し・重複・逆順・上限・世代変更・無効姿勢をテスト。合成CDR＋CANの28.6秒ログで走査終端100 msを含む5フレームを除去し、最大60 msの補間幅と、上側F405受信時刻153 msまで最初の走査が利用不可であることを確認。286走査を再生し、低速の受信時刻採点は2855件・最大11.68 mm。欠落区間内には受信がなく、この採点には含まない。実機ログ未検証。

### 2026-11-29　外部基準の観測時刻でF405欠落中を採点

route_timber.py --at-reference-times を追加。外部基準の観測時刻までに受信したF405と利用可能な木枠補正だけでマーカー位置を予測する。20 ms×2の加速度予測を実収録形式の採点に接続。5件欠落を注入した28.6秒・最高0.376 m/sの合成CDR/CANでは200 Hz基準の5720点で最大11.68 mm、RMS 3.44 mm、欠落中12点だけでは最大0.62 mm、最新F405の経過最大60 ms。定加速度の単体テストで未来フレームの位置を100 mに改変し、受信前の60時点の予測に影響しないことを確認。実機外部基準による評価は未実施。

### 2026-11-29　収録形式の球候補除外をシムと共通化

prepare_route_capture.py に任意の --floor-ball（走査面高さ・球直径、m）を追加。反転を反映した取得順のビームで既存の球候補検出を使い、歪み補正前に該当範囲を除外する。各走査の候補数・除外ビーム数を保存。ROS環境にはSciPyがないため、GridMatcher専用のSciPyをその使用箇所で読み込むようにし、実際のCDR復号環境で処理。合成赤側28.6秒の286走査で258走査・1194候補・24034ビームを除外。4材による方位観測286回、基準時刻5720点で最大11.680 mm・RMS 3.444 mm、球除外なしとほぼ同じ。候補は物体の正解ラベルではなく、実球検出率は未判定。関連10テスト通過。GPU使用なし。

### 2026-11-29　球候補マスクを物体別ビームで採点

赤青の28.6秒の低速接地ログの姿勢で大会フィールドを水平断面から再描画し、2 m内の各ビームの最近接面を木枠・かご・球に分類。12 mm測距ノイズを加えた球候補検出は、球68589本中51219本を除外（74.68%）、除外ビームの球率98.79%、木枠175835本中551本（0.31%）とかご77本も除外した。元のPhysX収録は走査ごとの球ビーム数だけを保存しており、ここでの正解は断面再描画に対するもの。別のトレンチ0.6秒・4.27 m/s相当の左右・赤青・2ソルバー・ノイズ2系列で球ヒットは合計80本、マスク採用0本。現行／除外なし／正解球全除外の100 Hz位置採点はいずれも最大6.83 mm。高速トレンチ試験は球が強く遮る条件を代表しない。CPU1コア。tmp/field-ball-labels/score.py、course.py。次は高速で球が広い角度域を隠す配置での位置評価。

### 2026-11-29　走路脇の球列が木枠を大きく遮る高速旋回

大会モデルの球を走路両脇に70 mmピッチの静止2列へ再配置。トレンチの4.269–4.273 m/s相当・0.6秒の左右旋回、赤青、2ソルバー由来の時間圧縮軌跡。球なしなら2 m内の木枠に当たる24496ビーム中12064本を球が遮蔽（49.25%、単一走査最大91.63%）。F405の5件欠落を走査に重ね、LiDAR欠測0.2–0.5秒も加えた。20 ms×2予測の1 ms採点で、測距ノイズ3系列の最大10.72/22.39/17.02 mm。超過は0/400、19/400、0/400。木枠照合の方位情報閾値を3から6にした診断で同系列の超過19件が6件、最大21.13 mm。閾値変更だけでは解消せず、本体への採用は見送り。球は静止し接触・転がりは模擬しない。実験 tmp/field-ball-rows/replay.py、info6.py。GPU不使用。

### 2026-11-29　遮蔽・両センサー欠測時の方位補正の影響

球列の最悪条件（青側・負旋回TGS由来・5件欠落開始500 ms）では600 ms時点で使用可能な木枠補正は100 ms走査の1回だけ。地図X−9.75 mm、方位−0.385度を適用した後、次の補正が間に合わず最大22.39 mm。並進の補正を保ち方位更新だけ半量にする再生では同じノイズ系列の400条件の最大が15.81 mm、超過19件から0件。走査ノイズ5系列×400条件で半量の最悪15.81 mm・超過0件。独立の低速28.6秒では最大11.68→12.55 mm、RMS 3.44→3.80 mmと悪化。route_timber.py に比較用 --heading-gain を追加、既定1。実機設定は変更せず、速い0.6秒区間とジグの初期精度を仮定した結果。

### 2026-11-29　球列・両センサー欠測条件の区間入口方位誤差感度

2.56 mの高速旋回区間の入口で地図X+3 mmを固定し、方位を±0.1/0.25/0.5度に変更。各絶対角度・ゲイン別に2符号×3走査ノイズ×400再生。0.3秒の走査欠測と5件のF405欠落が重なる条件で、方位半量の水平最大18.89/22.62/28.83 mm、超過0/42/486件。全量は23.32/24.48/26.25 mm、超過115/171/290件。±0.5度では半量の最悪値と超過数が増加。区間に入った時点の方位誤差を独立に注入した結果で、始動ジグから区間までの方位ドリフトやジグ実測値は含まない。tmp/field-ball-rows/jig.py。GPU使用なし。

### 2026-11-29　ジグの方位誤差を発進時にだけ与えた2.577 m直進の連続採点

球2列配置で静止から発進〜減速停止までのF405・木枠補正を連続使用。地図X+3 mm、発進方位±0.1/0.25/0.5度、各軌跡の最高速90%に達する付近で0.3秒のLiDAR欠測、5連続F405欠落の時刻を変更。1 ms採点。ノイズ3571では接地2.565 m/sの全区間最大が方位半量12.69／全量12.75 mm（各1320再生）、4.273 m/s相当の時間圧縮で19.66／17.76 mm（各792）。別ノイズ4409・欠落位相変更・発進方位±0.5度で同14.62／19.08 mm、19.43／17.87 mm。全条件20 mm以内だが単一直進軌跡。最高速相当で発進誤差±0.5度のとき、最高速90%到達0.50秒の推定方位誤差はノイズ3571で最大0.985／1.074度。区間入口を±0.1度と仮定する根拠にはならない。tmp/field-ball-rows/launch.py、launch_check.py。実機未検証。

### 2026-11-29　球列沿いの高速走行を5.11 mへ延長

時間圧縮した左右旋回の接地ログを1.2秒連続再生。10 ms区間速度4.264–4.273 m/s、始終点距離5.113–5.117 m、方位幅11.37–11.72度。球列を両脇に置き、入口は位置X+3 mm・方位+0.03度。方位ゲイン0.5、F405予測20 ms×2で、5件欠落注入の各1056再生（2測距ノイズ・赤青・2物理ソルバー・左右・2受信ジッタ・33欠落開始時刻）。LiDAR欠測なし／0.2–0.5／0.5–0.8／0.8–1.1秒の走行中最大は14.48/15.00/14.48/14.48 mm、終端最大4.37/4.25/4.28/5.34 mm。5 m配置は軌跡の始終点を結ぶ向きでコースに合わせているため、旧2.56 m試験の後続走査をそのまま追加したものではない。車体接触・球移動・実機走行は未検証。tmp/field-ball-rows/long.py、long_late.py。GPU使用なし。

### 2026-11-29　同一配置の高速区間を延長し欠測復帰を採点

competition_speed_replay.py に --placement-yaw-deg（赤側地図内の配置角、青側は180度対称）を追加。球列・高速短区間の位置向きと測距ノイズ3571を固定し、1.2秒まで連続再生。元の0.6秒と共通する512条件で前半最大誤差の差は各ゲイン1e-12 mm未満。旧最悪ケースでは全量方位更新で600 msに22.394 mm、601 msに22.503 mm、613 msに21.431 mm、欠測後最初の木枠補正が届いた614 msに6.776 mm、終端1.204 mm。5件のF405欠落・走査0.2–0.5秒欠測の528再生で、全量／半量の走行中最大22.50／15.91 mm、20 mm超過13／0件、終端最大3.99／3.91 mm。真値は時系列採点、初期配置決定のみ。入口誤差+3 mm・+0.03度、時間圧縮、球静止の仮定。実機未検証。tmp/field-ball-rows/fixed.py、compare_fixed.py、fixed_detail.py。

### 2026-11-29　同期した照会時刻へのF405予測を共通Pythonコアに接続

Localizer.estimate(now, predict_to_now=True) から現在時刻の姿勢を取得可能にした。2点以上で速度予測、100 Hz連続5点でXYに20 ms×2の加速度項を使用。方位速度は±π折り返しを処理。単一フレームでは実観測の時刻を保持し、無効・期限切れ・世代変更時の既存判定を維持。外部基準採点も同じ予測関数へ変更し低速5720点の最大11.67975 mmが再現。4.273 m/s相当の直進・5件欠落（110–150 ms）・ジッタ1系列・LiDAR補正なしの経路で共通コアにフレームを順次投入し1 ms毎に照会。観測時刻の値を保持した場合109.14 mm、現在時刻予測17.88 mm。関連11テスト成功。Python APIまでの接続で、実機の制御呼出し・配備・時計同期は未検証。

### 2026-11-29　方位表現の境界をまたぐビーム歪み補正の回帰検証

F405 ODOM_STATE の規約は連続yawで、デコーダは181度もそのまま扱う。共通Localizerに同一運動の正規化済みyawを入力すると、±π境界の線形補間で点群の座標成分が連続yaw入力と最大2.499 mずれるケースを再現。4.273 m/s・0.5 rad/s、開始方位179.7度、100 Hzオドメトリ、12 ms走査、0.275 mマウント。履歴のyawを連続化してから走査時刻を補間するよう修正し、両表現の照合点群・予測方位が一致。現在時刻予測も境界を挟む2フレームから期待方位に一致。関連14テスト通過。点群の差であり実機の位置誤差ではない。GPU使用なし。

### 2026-11-29　公開済み実CAN到着系列で高速発進時の予測誤差・欠測を分離

このPCとマウント済みWindows側のプロジェクトで自由走行のLiDAR・F405・同期外部XYの組を特定できず。公開can-evidence.zipのconfig4/5と同一のCANログの取得・ホスト到着時刻のみを使い、2.577 m・4.273 m/s相当の時間圧縮した直進ログへ写した。世代内かつ取得間隔50 ms以下の短窓で、最速伝送を0または5 msと仮定し、最初の到着から最終取得まで1 ms採点。0.1 mm量子化、100 Hzの連続5点で20 ms×2予測、他は直近速度。実位置基準はなく、XYはシム真値、LiDAR補正なし。最速5 msの仮定で、観測年齢100 ms以内でも水平20 mmを超えた窓はconfig4で25/231（最大54.62 mm）、config5で7/273（51.82 mm）。年齢100 ms超による利用不可が発生した窓は19/231、3/273。最速0 ms仮定でも超過23/231、6/273。旧ベンチの収録・ホストスケジューリングを含むジッタで、現行Teensyの実通信遅延ではない。tmp/field-stop/swing_arrivals.py。GPU未使用。

### 2026-11-29　最初の20 mm超過・最大誤差時のF405と木枠観測の鮮度

外部基準スコアに first_over_20mm と peak_timing を追加。対象時刻のF405取得からの経過と、その時点で使用可能な最後の軸拘束あり木枠照合の走査終端・利用可能時刻を出力。軸拘束ゼロの後続スキャンを新しい補正として数えない回帰テスト含め4件成功。低速合成CDRログ5720点の最大11.68 mmはF405観測年齢5 ms、木枠走査年齢55 ms（補正利用可能から5 ms）で発生。別の実スイング受信系列を4.273 m/s相当直進へ写したLiDARなし診断では、最短遅延5 ms仮定で各窓の最初の20 mm超過の観測年齢がconfig4で51.33–96.82 ms、config5で53.98–97.69 ms。最大54.62/51.82 mm時は99.87/99.69 ms。実車XY未測定、観測年齢だけで運転閾値を決めていない。

### 2026-11-29　実CANの受信系列で木枠補正あり／なしを同時刻比較

公開スイングのconfig4/5受信時刻を4.273 m/s相当の加速〜停止軌跡へ適用し、赤側トレンチの2 m測距・初期球配置で歪み補正から再計算。最短伝送5 ms仮定、F405量子化、球除外、木枠方位ゲイン0.5。最終ビームの上側F405到着後50 msで走査補正を利用。初期地図姿勢既知、同一の観測年齢100 ms以内の1 ms点だけで対応比較。区間最大が半径20 mm超の窓はconfig4でF405単独25/231→融合26/231（解消2・新規3）、config5で7/273→6/273（解消1・新規0）。最悪54.62→53.06 mm、51.82→48.25 mm。融合最悪時のF405年齢99.87／99.60 ms、最後に木枠を拘束した走査年齢210／230 ms。実測要素は旧ベンチ受信タイミングで、走査・XYは合成。実機精度合格なし。tmp/field-stop/swing_fused.py・swing-fusion/paired.json。

### 2026-11-29　受信直後でも古いF405観測と同時点の他ストリーム

config4/5の実CAN到着系列を用いた木枠融合シムの20 mm超過窓の最大点で、同一boot／frame epoch／configのホスト受信済みIMU(0x314)とwheel(0x344)の最新captureを照合。最悪config4はF405年齢99.87 msのうち推定capture→受信94.13 ms、受信→照会5.73 ms。他2系列のcaptureはF405より0.45/19.08 ms古い。最悪config5では99.60=91.28+8.32 ms、他系列は0.88/1.21 msだけ新しい。26/6超過窓のうち、ピーク時点でF405より10 ms以上新しいIMUがあったのは2/0窓、wheelも2/0窓。窓内最短伝送5 msの時計対応仮定。取得時刻差は同一F405時計、遅延の発生箇所は判別できない。score_referenceのピーク・初回超過診断に観測年齢の内訳を追加、4テスト通過。tmp/field-stop/swing_peers.py。実機の自由走行未検証。

### 2026-11-29　CAN受信のホスト処理間隔と分割フレーム組立時間を収録

can_viewer／capture_scan_pose共通の取得ループで、CAN生フレームにホスト読み出し開始時刻・直前の呼出し復帰からの間隔を追加。空振りを含む最大呼出し時間と最大呼出し間隔はsummaryへ。デコーダに先頭フラグメントの受信時刻を追加し、最終フラグメントとの差を生ログと突合可能にした。擬似トランスポートを通常のacquire入口へ接続し、12フラグメント全件の時刻順、先頭・最終時刻の一致、正常終了を確認。既存デコーダ6テスト通過。旧ログの遅延内訳は未確定。実機バス・夜間試験を使用せず。

### 2026-11-29　絶対時計オフセットなしで実CAN配送遅延の下限を評価

DATA_MODEL_V2ではTIME_SYNCは将来拡張。F405とホスト時計の定数オフセットを消すため、同一世代の2観測の受信時刻差から取得時刻差の上限を引いた。F405時計が連続し相対レート差上限1000 ppmと仮定、先行観測の配送遅延は非負。直前1秒窓で下限が100 ms超の受信は旧スイングconfig4で767/41017、config5で102/48247、下限の最大436.69/214.88 ms。50 ms窓でも最大103.54/61.96 ms。最短遅延を何msと置くかには依存しないが基板・USB・ホストの内訳は未特定。tools/odom/arrival_delay_bounds.py を追加、時刻リセット・世代跨ぎ・窓切れ・既知ドリフトのテスト2件通過。自由走行・現行経路の遅延は未測定。

### 2026-11-29　Teensy USBモニタの周期と50 Hz取得列の予測

現行リリース記録のcentral-usb-monitor dev.4ソースでは最新ODOMを20 ms以上の間隔でUSB出力し、boot/sequence/中央受信後ageはあるが、F405 capture_us・frame_epoch・config_revisionは転送していない。中央モニタは出力禁止。100 Hz CAN記録と同じ時刻対応・サンプル数は仮定できない。共通Python予測に取得時刻20 ms間隔の3点から2区間加速度を計算する経路を追加。安定した50 Hz取得時刻・ジッタ5–15 msのシムで4.273 m/s相当の発進〜停止、2出力連続欠落時の定速33.89 mm→加速度18.24 mm、接地2.565 m/sは17.35→13.14 mm。LiDAR照合用オドメトリは従来の100 Hzで、50 Hzは照会側のみ。実USBでの収録・送信周期・絶対同期は未検証。関連14テスト通過。tmp/field-stop/central50.py。

### 2026-11-30　0時の直進試験の可視化
夜間サービスの起動と走行JSONの生成を確認。単一のheadless Isaac Simで条件を順次実行。先頭2走のforward_m／left_mから平面軌跡を tmp/straight-f405-night-first-runs.png に作成。次は完走後に条件別結果を比較できる。Teensy USB取得時刻の転送変更とビルドはfirmware/PROGRESS.mdに記録。

### 2026-11-30　50 Hzの同一F405受信列で走査歪みと照会時予測を検証
木枠trench経路の発進〜停止で、F405の0.1 mm／0.001°量子化後、20 ms周期の同一列をLiDAR点の補間、走査末尾の補正基準、1 msごとの姿勢照会へ使用。補正公開は走査末尾+50 msと補間右端のF405受信の遅い方。左右×測距ノイズ2系列×配送ジッタ2系列(5–15 ms)×欠落なし／指定6時点で2連続欠落。LiDAR欠測0.4–0.9 s、初期誤差3 mm／0.03°。物理シム由来2.565 m/sは56条件の最悪14.876 mm、時間伸縮4.272 m/sは56条件の最悪19.966 mm。後者の最大は青側で100、120 msのF405欠落後、発進170 ms時点。tmp/field-stop/shared50.pyとshared50.json（jitter 729）、shared50-187.json。定周期の取得時刻を仮定。次は非等間隔な取得列と実USB配送分布で検証。実機未検証。

### 2026-11-30　中央スナップショットが20/30 ms混在時の予測と欠落後の出力時刻
100 HzのF405から中央が20–24 ms間隔で最新値を選び、ホスト着はさらに5–15 ms遅れる合成試験。木枠trenchの発進〜停止、左右×測距ノイズ2×配送ジッタ2×欠落なし／指定6時点の2連続欠落。照会・走査歪み補正は同じ列。20/30 msの混在で等加速度推定が定速へ戻る問題を修正、実測間隔で2区間加速度を算出。予測式単体を使う融合リプレイの最大／20 mm超過条件は2.565 m/sで21.06→15.86 mm、4→0/56、4.272 m/s相当で37.23→23.67 mm、23→7/56。Localizer通常入口は別途、同じシナリオの790→860 msの欠落で履歴をクリアし、898 ms照会に860 ms時点の姿勢を返すことを確認。この間に真値が89.04 mm移動するため、リプレイ値は通常入口の現在位置精度を保証しない。次は取得時点の有効なF405車体速度を用いた欠落後初回の予測を検証。USB配送列は模擬、dev.5実USBログ未取得。関連10テスト通過。tmp/field-stop/irregular50.py、odom-gap-entry.py。

### 2026-11-30　欠落後の1サンプルからF405車体速度で現在時刻へ予測
共通LocalizerとCANデコーダ変換で有効なvx/vy/yaw rateを保持。履歴が1点で現在時刻の照会を受けた場合は定車体速度のSE(2)積分を使用。通常照会・世代・期限切れ・無効速度時の動作を維持。F405の1 ms姿勢増分からファームの積分を逆算して速度を模擬。全ての2連続欠落位置×配送ジッタ2系列で復帰1点目から次の受信までのXY絶対誤差を真値と比較（既知初期姿勢、LiDAR補正なし）。2.565 m/sは最大123.59→21.36 mm（2/254窓超過）、時間伸縮4.272 m/sは188.76→26.05 mm（10/148窓超過）。前回の860 ms復帰窓は95.08→5.56 mm。姿勢はwire量子化、速度は未量子化1 ms姿勢差を車体速度に戻しwire量子化。旧スイングCANでvalidかつ並進速度0.01 m/s以上、38–42 ms後の同世代F405位置との差はconfig4/5で95%点1.42/1.89 mm、最大4.46/4.94 mm、独立真値なし。関連11テスト通過。tmp/field-stop/twist-recovery.py。次は高速時の26 mm超過を取得時点の累積誤差とその後の予測誤差に分解し、LiDAR補正を含む通常経路で確認する。

### 2026-11-30　最高速相当で復帰時の26 mmを分解し速度の平均区間を比較
前回の最悪窓（500 ms取得、542 ms照会）の誤差ベクトルは取得時[-5.54,-1.10] mm＋予測区間[-5.25,-22.60] mm。取得時の位置・方位を真値に固定しても23.24 mm残る。欠落前後の速度差で加速度補償すると最悪36.37 mm。代わりに取得以前のF405姿勢1/2/5/10/20 msの相対変位からSE(2)車体速度を算出してwire量子化し、同じLocalizer入口を使用。5 msで欠落復帰後の最悪は接地2.565 m/sの254窓で9.31 mm、時間伸縮4.272 m/sの148窓で15.15 mm（両方超過0）。追加で各ログの全10 ms格子の取得（開始10 ms以降）と0–100 msの全1 ms照会を組み合わせ、5 ms平均の最高速相当で年齢50 ms以内の最悪18.64 mm、初超過54 ms、100 msまでの最悪52.03 mm。既知初期姿勢、LiDAR補正なし。5 ms平均は基板内の1 kHzデータを想定した候補で、現行の送信値・実機は未変更。次は同じ過去5 msの算出をファーム統合前に加減速・旋回の独立ログで確認し、LiDAR補正を含めて評価する。tmp/field-stop/twist-decomposition.py、twist-average.py、twist-envelope.py。

### 2026-11-30　独立の左右旋回軌跡で5 ms速度窓をLiDAR融合と同時評価
直進で選んだ5 ms窓を固定し、時間伸縮した左右旋回×PGS/TGSの4ログ、2.8–3.4 sの飛行区間（ピーク4.269–4.273 m/s、方位変化8.30–8.51°）で検証。赤青木枠trench、初期ずれ3 mm／0.03°、LiDAR欠測なし／0.2–0.5 s、F405は5通りの開始位置で2出力連続欠落。木枠面照合と歪み補正は同じ間引き取得列、50 ms超の履歴切断を跨ぐ走査を棄却。受信済みで利用できる補正だけを適用し、共通Localizerの照会出力を1 ms毎に採点。20 ms周期＋配送5–15 msは現行1 ms速度の最悪33.23 mm／66件超過→5 msで11.33 mm／0件（80条件）。中央20–24 msポーリング・20/30 ms取得混在＋別の測距ノイズと配送系列は31.91 mm／48件超過→9.27 mm／0件（80条件）。速度はF405姿勢増分の過去窓から逆算・wire量子化。実機での速度窓変更なし。次は送信値に対する5 ms速度推定をホスト上のファームcoreとエンコーダ入力で直接検証し、原点・無効化・サンプル時間ばらつきを確認する。tmp/field-turn-receipts/twist_fused.py、twist-fused{,-irregular}.json。

### 2026-11-30　現行F405の融合coreとODOM_STATE量子化を通した直進試験
ホストで実ソースodometry.c、odom_gyro.c、odom_main.cのpose_payload、sensor_codec.cを使用。スリップ注入済み3輪カウントと50 Hzジャイロを入力。現行の最終1ステップ車体速度と、経過時間で重み付けした直前5000 usの車体速度の試験版を同じpayloadで比較（位置3成分の出力は全件一致）。初期化・再初期化後の最初の有効速度と、ready前／タイミング故障時の無効出力を確認。周期1 msおよび1–1.25 msで、時間伸縮4.272 m/sのLiDARなし50 ms以内の最大水平誤差は1ステップ22.91/22.73 mm、5 ms平均23.11/23.18 mm。周期1 ms・中央50 Hzの木枠面融合、赤青×LiDAR欠測なし/0.5秒×6箇所のF405二連続欠落では両方式の全走行最大が接地2.565 m/sで12.66 mm、高速相当13.98 mm（各24条件）。前回の速度はガード・修復・距離ゲインを含む別の試験用姿勢列から逆算しており、前回の大幅な改善は現行coreでの直進では再現しない。バイアス校正済みを仮定、実機未検証。productionソース／リリース変更なし。次は左右旋回の元エンコーダでも同じcoreを評価する。firmware/build/odom-window-trial/replay.c、tmp/field-stop/window-core.py、native-window-fused.py。

### 2026-11-30　現行F405の左右旋回と独立直進からの距離スケール移植
前回と同じ時間伸縮・一輪誤差付加済みの旋回4ログの3輪カウントと50 Hzジャイロを現行融合C／実pose_payloadへ入力。木枠trenchの2.8–3.4 s区間、初期ずれ3 mm/0.03°、LiDAR欠測なし/0.3 s、F405二連続欠落5位置。現行速度の融合ピークは20 ms取得80条件26.34 mm（15件超過）、20/30 ms混在と別乱数80条件26.31 mm（48件超過）。5 ms平均でも全区間の最大と超過数は同じ。後者の最悪点では500 msの1軸照合時に地図X誤差+21.96 mm、その後100 msのオドメトリ+4.24 mm、照会時の予測+0.12 mm。別の2.565 m/s接地直進の端点変位（シム真値2.57655 m／現行F405 2.55940 m）から得た単一係数1.006700を固定し、ホスト側のオドメトリXYと並進速度に適用。旋回データでの係数調整なし。現行速度のピーク10.93/11.02 mm、超過0/160。物理的な輪径誤差と滑りの内訳は未同定。実機やファームへの係数設定なし。次は独立位置基準として停止時の木枠照合でこの係数を推定し、配置や路面を変えた場合の再現性を調べる。tmp/native-turn/{wire,fused,diag,calibrated}.py。

### 2026-11-30　静止LiDARの始終点照合から距離スケールを求めて別の旋回へ適用
2.565 m/s接地直進ログをフィールドに配置。未補正F405の想定軌跡と公称木枠地図から、始終点で独立2法線と方位が観測できるルートを探索し、中心線の最小余裕が最大の候補（開始x=1.5,y=.5 m、北向き）を採用。LiDAR高さ39.8 mm、範囲2 m、球・かご遮蔽と球除去あり。静止走査12回ずつ、木枠照合姿勢中央値間の距離／F405端点距離2.5594 m。シム真値は走査生成と採点のみ。3測距ノイズ系列で1.006989/1.007362/1.006390（全走査で2法線＋方位有効）。中央値1.006989を固定し独立の左右旋回4ログ（4.269–4.273 m/s相当、0.6 s）へ移植。現行F405速度・LiDAR融合、規則／不規則取得各80条件の最大10.41/10.49 mm、超過0/160。未補正は26.34/26.31 mm、63/160超過。始点でWest/Bay1、終点でWest/Bay3を利用。実地図と公称地図の差を模擬し、1区画をX/Y各±10 mmかつ±0.2°ずらすと同じ測距ノイズでも係数1.00480–1.00906。コース上の2区画の実配置を独立に拘束できるか、同じ木枠で両端の距離が取れるかが次の課題。係数は試験内のみ。tmp/endpoint-cal/{fit,transfer,map-shifts}.py。

### 2026-11-30　同じ北外周木枠面までの距離差でF405を校正
公称地図・F405軌跡だけで始終点から同じ木枠面と方位が見える候補を探索。2 m測距、0.35 mの中心余裕、法線方向0.8 m以上で2.56 m全長の候補は今回の探索格子では見つからず、1.20 m区間では(0.95,4.95)から北向きにNorth/southを共通利用。実停止動作ではなく切出し端点姿勢を固定して各12走査を合成。木枠面法線に沿うLiDAR変位とF405変位の比のみを使用。ノイズ3系列の中央値1.010903を選び、独立の4.27 m/s相当旋回で規則／不規則各80条件の最悪9.83/9.62 mm。木枠単体をXY各±10 mmかつ±0.2°動かしたとき同じノイズ系列での係数変化の絶対最大0.000105。校正に使う元ログの1.2 m区間を0–1.2/0.6–1.8/1.2–2.4 mに変えると同じ面・同じ配置でも中央値1.01090/1.00732/1.00349。元ログは1輪誤差を意図的に付加、荷重・滑り・輪径の個別同定なし。前半だけの係数を実機値には採用しない。次は複数区間の再現性を見て単一係数で扱える区間と滑りが疑われる区間を分けて評価する。tmp/shared-face-cal/{fit,segments,transfer}.py。

### 2026-11-30　同じ木枠での距離校正を片輪／両輪の誤差で比較
同じ接地直進ログで、0.45–0.95 sに誤差追加なし／J5のみ-1%／J6のみ-1%／両方-1%を作成。現行F405のC計算・同一の区間時刻・木枠面・測距ノイズに固定。0–1.2/0.6–1.8/1.2–2.4 mのLiDAR校正係数中央値は追加なし1.006880/1.004981/1.003494、片輪1.010903/1.007324/1.003494、両輪1.014873/1.009763/1.003494。片輪注入を除いても区間差0.003386が残る。別の旋回ログで100 ms窓（20 ms刻み、前後輪移動の平均絶対値50 mm以上）の左右輪差−160 mm×50 Hzジャイロ積分の比率上限0.08372%を決めた。直進で片輪注入内の全20窓が超過、外側0/47。共通モード両輪では内側0/20。別の3旋回ログでJ5/J6それぞれ注入内60/60、追加なしでは評価対象の合計1057窓のうち2窓超過。窓は重複、区間境界を跨ぐ窓は集計外。実機の閾値には未採用。次は同方向にずれる両輪をLiDAR独立変位と照合し、異なる走行位相に一つの係数を用いた時の残差を評価。tmp/wheel-scale-paired/{prepare,fit,score,holdout}.py。

### 2026-11-30　走行中の同一木枠による共通距離誤差と走行位相の比較
接地直進ログ（最高2.565 m/s）を0–0.4/0.4–0.9/0.9–1.1/1.1–1.8 sの4区間に分け、各区間を同じ北壁が見える初期位置に配置。各10 Hz走査は12.5 msで721光線、球除外、50 Hz F405で歪み補正、同じNorth/south面と方位を反復照合。区間始終の壁法線方向変位を現行F405×既定係数1.006989と比較。9ノイズ系列すべてで有効、LiDAR変位とシム真値差の全走査最大3.19 mm。加速区間0.89 mのF405−LiDARは追加誤差なし中央値−0.24 mm（−1.64〜+0.48）、J5またはJ6のみ−1%で−4.44 mm（−5.75〜−3.64）、両方−1%で−8.53 mm（−9.82〜−7.72）。減速区間1.00 mは誤差注入が終了しており、追加なし／両輪の中央値+4.63 mm（真値比+4.16 mm）。この条件では輪間差の出ない共通誤差もLiDARで検出可能だが減速時の通常残差まで校正値に反映すると過補正になる。1次元の独立区間試験で、全経路の半径20 mm判定ではない。次は実測可能な再現性を調べるため、別ログ・逆方向で同じ距離残差の分布を比較する。tmp/wheel-scale-paired/{moving.py,rolling.json}。

### 2026-11-30　独立の接地前進・後退ログに同じ距離係数を適用
tmp/f405-roller-contact/final.jsonの前進／後退（最高0.305/0.306 m/s、3.6 s）をそれぞれ独立に使用。機体方位を固定し、前進時は北壁へ近づき、後退時は同じ壁から遠ざかる配置。保存済みF405姿勢を50 Hzに間引いて12.5 msの走査を補正し、球除外後に北壁1面と方位を照合、10 Hz、9測距ノイズ系列。進行方向の距離残差（F405−LiDAR）の始終点中央値は前進−4.07→+1.02 mm、後退−3.84→+1.25 mm（倍率1→1.006989）。真値比は−3.53→+1.55 mm／−3.58→+1.51 mm。指令終了後200 msの移動は各18.8 mm、補正後の残差は両方とも真値比+0.25 mmで測距ノイズ内。前回2.565 m/sで見えた減速1 mあたり約4 mmの再現性はこの短い制動区間からは判定できない。1 ms真値で別採点した位置補正前のF405水平最大誤差（LiDAR軌跡補正なし）は前進4.08→2.13 mm、後退4.55→2.92 mm、左移動3.34→1.36 mm。その場旋回2.10→2.11 mm。元JSONは走行中のF405姿勢と3輪累積カウントを含み各tickの生差分なし、今回はCへの再入力なし。実機・高速後退は未検証。tmp/direction-scale/{compare.py,results.json}。

### 2026-11-30　高速後退の接地物理記録と最高速相当の融合試験
夜間systemd試験の正常終了を確認後、描画なしCPU PhysX、1コア低優先度で後退指令−4.273 m/sを2.5秒、続くゼロ指令2秒を新規記録。PGS 12/2、1 ms、3輪・ジャイロ・独立位置真値4500ステップ。10 ms差分の水平最高4.07568 m/s。別途エンコーダの累積カウントとジャイロを時間伸縮して4.27273 m/s。現行F405 Cと実payloadの50 Hz間引き、前進静止LiDAR校正1.006989固定、現行速度を使用。加速／最高速／減速中の0.6 sを各々3 mm・0.03°初期ずれで配置、赤青×LiDAR欠測0/0.3秒×F405二連続欠落5位置×規則/不規則取得。実時間速度の120条件最大8.31 mm、時間伸縮120条件9.00 mm。別に起点からリセットのない側壁レーン5.51/5.50 mで0/0.3/0.5 s走査欠測、各36条件の最大15.97/11.54 mm（区間最高4.069/4.266 m/s）。中心と障害物との最小距離0.234 mで車体全体の通過は未確認。トレンチ全長配置は中心線が障害物と交差したため経路検証から除外。床面の全4.5 sでLiDARなしのF405水平最大は無校正53.53 mm、校正後23.19 mm。結果はシムの範囲、実機の最高速後退未検証。tmp/reverse-high/{ground.json,wire.py,fusion.py,side.py}。

### 2026-11-30　横方向J4の高速左右走行と前進校正係数の移植
夜間試験終了後のCPU PhysX・PGS 12/2、1 msで車体+Y/−Yへ4.273 m/s指令を各2.5秒、ゼロ指令2秒。左右それぞれ4500点の3輪カウントと角速度を採取し現行F405 C・ODOM_STATEへ再入力。接地実現ピーク左4.06595/右4.06156 m/s、時間伸縮版4.27297/4.27283 m/s。前進で得た倍率1.006989を固定。木枠trenchで加速/最高速/減速各0.6 sに初期誤差3 mm／0.03°、赤青×走査欠測0/0.3秒×F405二連続欠落3位置×規則／不規則中央取得。全区間1 ms採点で接地左右の最大8.91/10.05 mm、時間伸縮左右9.61/10.08 mm、各72条件・計288条件で超過なし。床上4.5秒の既知開始・LiDARなしでもF405の水平最大は接地左44.3→19.1 mm／右43.1→18.7 mm。各短区間の照合結果であり、木枠コースに9 m横移動を連続配置した試験ではない。最大全条件は右の減速。機体・地図の実測誤差、混合並進・旋回での位相依存、実機は未検証。tmp/lateral-high/{capture,wire,fusion}.py。

### 2026-11-30　斜め並進と切返し旋回を重ねた高速走行
接地ベンチの通常CLIに --travel-angle-deg を追加。発見した試験側の横速度ゼロ上書きを解消し、旋回波形中も指定した両並進成分を保持。修正前の予備記録は成績から除外。CPU PhysX PGSで±45°に4.273 m/s、旋回±0.9 rad/sの正弦波を重畳、左右の独立ログで実現ピーク4.075/4.076 m/s。右斜めの旋回0.6秒の実移動は車体前1.717 m・右1.706 m・右旋回23.776°、現行F405と前進校正係数の成分誤差は前+4.20 mm・左−1.91 mm・方位−0.187°。通常CLIでも同じ運動を確認。木枠融合で赤青、LiDAR欠測0/0.3 s、F405二連続欠落3位置、規則/不規則取得、5つの0.6秒区間（真値上で角速度0.3 rad/s以上の最速付近を含む）。接地240条件最大15.486 mm、時間伸縮4.273 m/s相当240条件最大15.722 mm。各区間は初期ずれ3 mm/0.03°で開始。一部の区間は重なる。最小中心クリアランス0.242 mで全外形通過を保証しない。長時間の複合運動・実機は未認定。tmp/mixed-xy-turn/{wire,fusion,fastest,components}.py。

### 2026-11-30　斜め並進＋旋回を約20 m連続採点、短区間では見えなかった超過
左右の接地混合軌跡各7秒（19.81/19.63 m）と時間伸縮版を、22×5 mの合成通路へ配置。既知起点ずれ3 mm/0.03°を1回だけ与え、現行F405 C、前進距離倍率、低位置LiDAR 10 Hz、球列、20–24 ms中央取得、5–15 ms配送、F405二連続欠落3回とLiDAR欠測0/0.5 s。1 msごと採点。側壁だけ・有効距離2 mで2軸照合ゼロ、初期乱数群16条件すべて超過し最悪73.98 mm。両壁から直角に0.65 m突出する固定面を1.5 m間隔に配置しても2 m測距では従来の方位補正で最悪118.57 mm。試験用に受信済み角速度から50 Hzホールドの位相遅れを10 ms先行補償し、J4レバーアームを反映、壁方位ゲイン0.15で調整群16/16・最大19.824 mm、別4乱数群24/32・最大23.31 mm。4 mまで同じ12 mm標準偏差・欠損モデルで測れる仮定では、従来の推定と1.5 m間隔固定面で48/48・最大11.30 mm。調整群の2軸成立走査数は2 mで14–20回、4 mの成立数は別JSON参照。大会実フィールドのコースではなく、実機で4 m反射時の測距精度・欠損率は未確認。実機設定変更なし。tmp/long-turn/{run,heading,lead,holdout,range,range-holdout}.py。

### 2026-11-30　遠距離反射の欠測形態・バイアスへの感度と実収録の採点入口
約20 m混合走行、4 m測距、直角面1.5 m間隔、未調整4乱数×左右×接地/時間伸縮×LiDAR全欠測0/0.5 sの32条件ずつ。2 m超の理想斜距離だけに劣化を追加。各構成の20 mm以内条件数/32と最悪mmは基準32/9.09、独立測距ノイズ標準偏差12→24 mmで32/18.87、独立ビーム50%欠落32/13.30、毎秒0.5秒連続で遠距離全欠落27/27.85、遠距離バイアス+10 mmで30/20.04、−10 mmで28/21.59。ノイズ増加・遠距離+10 mm・独立50%欠落の同時注入0/31.32。遠距離誤差・欠測は合成仮定。現ワークスペースで既知距離の低い実LiDAR木枠収録は確認できず。実機で独立に測った垂直距離・方位と同一木枠面セクタを指定して生CDRから欠測率・全欠測の連続走査数・斜距離バイアス/標準偏差等を採点するtools/odom/measure_wall_returns.pyを追加。ROS 2の5走査CDR（角度逆順、既知+10 mm、2連続全欠測）で40%欠測、+10.00003 mmを復元。次は実木枠静止収録から距離・入射角ごとの分布を反映する。tmp/long-turn/stress.py。

### 2026-11-30　静止測距校正と木枠XY補正ゲインを独立乱数で検証
合成静止壁1.4/3.2 m・各30走査を既知距離から採点。近距離+0.066 mm／遠距離+9.751 mmを推定。走行時には真の距離を参照せず測距値2 mでこの2値を選択。約20 m混合走行・4 m測距、2 m超に+10 mm・ノイズ標準偏差24 mm・独立50%欠測の同時注入。調整用4乱数32条件と別4乱数32条件を比較。後者で現行補正は2/32以内・最大37.61 mm、距離校正だけ24/32・27.42 mm。方位ゲイン1のまま木枠XY補正35%とした場合は調整群32/32・18.33 mm、別群32/32・16.00 mm。遠距離の校正値にさらに±3 mmを加えた別群も全件以内、最悪16.64 mm。一方、上記の同時劣化に毎秒0.5 s遠距離の全反射欠落まで加えると23/32・28.71 mm。route_timber.pyとTimberFaces.replayへ任意のtranslation_gainを追加し既定1を維持。共有実装で別群結果を再現、3テスト通過、通常CLIで286走査を処理。時間伸縮・仮想反射材・位置既知の静止校正で、実機適用は未検証。tmp/long-turn/{static_bias,static-transfer,verify-translation,robustness}.py。

### 2026-11-30　遠距離反射が周期的に途切れる混合走行で方位遅れ補償を検証
約20 mの左右斜め旋回、同じ接地記録と4.273 m/s相当の時間伸縮版。静止校正、木枠XYゲイン0.35、遠距離バイアス+10 mm・σ24 mm・独立50%欠落と毎秒0.5秒の遠距離全欠落。補償前の調整群最悪では4.1 sに2軸成立、4.2–4.5 sの4走査は0/0/0/1軸、4.6 s走査の補正反映直前に超過。F405の受信済み角速度による10 ms方位先行補償とJ4レバーアーム補正を併用し、木枠方位ゲイン0.1を調整群で選択（32/32、最大17.33 mm）。固定設定で別8乱数64/64、最大16.57 mm。うち2乱数で欠落位相を1/3/5/7/9走査ずらした80/80、最大16.63 mm。追加のLiDAR全欠測0/0.5秒を含む。試験側の推定処理であり実機未適用。次は実測のF405方位遅れと木枠測距分布で検証。tmp/long-turn/burst-{timing,lead,check,phase}.py。

### 2026-11-30　F405方位10 ms先行補償を左右接地ログ・実スイングで照合
接地混合走行の10 ms配信格子で「真値とF405の相対方位差」を配信角速度の初期値からの差で回帰。左接地で10.444 ms、右接地で10.607 ms。左で得た係数を右へ固定してRMS 0.2272→0.0102°、最大0.4638→0.0215°。固定10 msでも右RMS 0.0161°。実機は既存公開config5のCAN実送信pose/角速度・RAM gyroと治具motor実角を既存評価と同じ時刻合わせで再解析。±45°連続往復1.0/1.25 rad/s各3走に固定10 msを適用、走別RMSの平均は0.538→0.387°／0.643→0.478°。この時刻合わせでの見かけ係数9.50–12.86 ms。開始時計の許容幅87–98 ms、比較時計を−10 msずらすと6走とも固定補正で悪化。実機絶対遅延の同定には独立同期した外部方位が必要。自由走行XYはこの治具データでは採点不可。実機設定変更なし。tmp/long-turn/{fit-yaw-lead.py,yaw-fit.json,fixture-lead.py,fixture-lead-results/results.json}。

### 2026-11-30　同一F405時計の輪角度で実効方位遅れを推定
保存接地左右・時間伸縮版のジャイロ入力だけに追加0/5/10/20 ms遅延を入れて現行Cを再実行。静止測距校正、XY/方位ゲイン.35/.1、遠距離連続欠落を含む32条件ずつ。先行補償固定10 msで20 mm以内は32/28/0/0件、各最悪16.57/21.18/37.09/72.72 mm。別途、同一時計のJ5/J6輪方位とF405配信方位差を配信角速度へ回帰（切片、時間、輪方位・前進距離の尺度項も同時推定）。左接地の1走だけから補償値9.50/14.53/19.53/29.51 msを得て固定、別4乱数×右接地/右時間伸縮×全欠測0/0.5秒、各16条件を採点。実スイングconfig5の6走では12.76–14.46 ms。最初の1.0 rad/sで得た13.87 msを他5走へ適用し、従来のgyro信号合わせでmotor対比方位RMSが各々低下。輪とジャイロの相対的な遅れの推定で、接触のねじれ・滑りには依存。時計同期した独立位置真値による自由走行検証、実機適用は未実施。tmp/imu-delay/{wire,apply,wheel-clock,check,fixture-verify}.py。

### 2026-11-30　方位先行補償と距離倍率を収録再生CLIへ接続
tools/odom/prepare_route_capture.pyに任意の--f405-yaw-lead-msと--f405-distance-gainを実装。先頭姿勢を保持し、連続した有効世代の配信角速度から各区間の並進・J4オフセットを補正、全ビームの歪み補正とodom_series双方に使用。既定0 ms/1倍では角速度フィールドのない旧ログでも再生可能。保存済み合成ROS CDR 286走査の既定処理で既存NPZのodom_series/odom/ranges/t/anglesが完全一致。角速度を追加した模擬ログも通常CLIで286走査を処理。共有関数で右旋回・遅れ4水準・各16条件の左右別校正試験を再実行。tools/odomの15テスト通過。実機設定/ファームへの適用なし。次は実測木枠走査と独立位置真値を伴う自由走行での採点。

### 2026-11-30　LiDAR近遠2区分の校正を木枠測量と実機収録の再生で共用
既知距離の静止測距から得た近距離偏り・切替斜距離・遠距離偏りを1つの校正JSONで指定可能にした。raw測距が閾値を超えた場合に遠距離補正を適用。走行CDRの歪み補正・静止木枠測量・大会フィールド再生で共用し、保存した測量と走行側の校正が不一致なら検出。合成CDRの12静止走査で測量、286走査で走行再生、遠距離校正だけ1 mm違う組み合わせを拒否。従来無補正CLIのNPZは全既存項目が一致。4.273 m/s相当を含む前回の右旋回・遠距離欠測・ジャイロ遅れ64条件で共有実装を使用し全成績一致、最悪14.04 mm。tools/odom 17件・nav2 11件通過。ここで使った校正は合成データで、実機の木枠距離別・入射角別の反射条件は未測定。

### 2026-11-30　木枠入射角に依存した反射欠落と固定面間隔の比較
距離校正・方位先行19.53 ms・木枠XY/方位ゲイン0.35/0.1を固定。2 m超のバイアス・ノイズ・独立/周期欠測、全走査欠測0/0.5秒、角速度入力追加遅延10 msを重ね、約20 mの斜め旋回を1 msごと採点。左右×接地/4.273 m/s時間伸縮×4乱数×全走査欠測の32条件/設定。1.5 m間隔の直角面、法線から45°超の反射に+20 mmと独立75%欠落で32/32・最悪16.29 mm。許容入射角超の木枠反射をすべて消すと、上限45/30/15°で32/26/0件が20 mm以内、最悪17.55/21.77/40.03 mm。球の反射は角度処理の対象外。仮想固定面の間隔を0.75 mにして同じ軌跡・乱数で比較するとcut15で0/32・41.09 mm、cut30で17/32・31.34 mm。競技場の実測条件とは異なる。静止壁の実収録を入射角別に集計する --incidence-edges-deg をmeasure_wall_returns.pyへ追加。ROS CDRで正面寄りの+3 mmと斜入射の+20 mm・50%欠測を復元。tools/odomの19テスト合格。tmp/incidence/summary.json。

### 2026-11-30　長手方向の距離倍率を終端壁1走査から校正
22×5 mの合成通路で木枠反射を法線から15°以内に限定した場合、旧乱数群の最悪時は推定誤差X+40.03/Y−0.28 mm。2乱数16条件でXYゲイン0.35/0.65/1と方位ゲイン0/0.1/0.35を交差させても全9設定で合格0/16。短い木枠面を並進だけに採用する試験変更も最大誤差が悪化し採用せず。別途、左接地走行の既知起点と既知終端壁X=22 mを使い、最後のローリング走査の258ビームからF405並進倍率1.00493954を推定（角速度遅れ補償19.53 ms固定、走行真値は測距合成/採点のみに使用）。別100測距乱数で倍率範囲1.004795–1.005065。固定候補を別4測距・配送乱数、左右・接地/時間伸縮4.273 m/s・全走査欠測0/0.5秒、既存の遠距離劣化と角度制限を重ねて再生。従来の短い前進校正1.006989→長距離倍率で、許容入射角45/30/15°の各32条件の最悪は18.54→10.59、21.83→12.03、41.40→15.63 mm。校正に使わなかった右軌跡のみでも15°条件16/16最大11.33 mm。校正走行の実距離・壁位置・初期姿勢はシム設定、速度/床/輪圧の異なる実機へ係数を移植しない。tmp/partial-faces/{chord,repeat,verify}.py、chord-final.json、tmp/incidence/paired.json。

### 2026-11-30　終端壁距離校正を実機収録の通常再生へ接続
calibrate_distance.pyに任意の --surveyed-wall NORMAL_DEG OFFSET_M と --wall-sector-deg LOW HIGH を追加。prepare_route_capture.pyがdeskewした最後の有効走査で、選んだ壁面ビームだけを既知面に投影し、出発ジグからの法線方向変位で絶対距離倍率を推定。地図方位・レーザーTF・入力の既適用倍率を反映。左接地軌跡由来の100 Hz模擬CANと最終ローリングLaserScanをROS CDRで再生。258本から事前選択した前回と異なり35–75°内の154本。入力1倍/1.006989倍から1.00490077/1.00490065を復元。後者を固定して入射角15°以内・遠距離反射欠落・全走査欠測0/0.5秒・左右・接地/4.273 m/s時間伸縮の32条件を評価し最大15.75 mm、校正と独立の右走行16条件は最大11.55 mm。逆方向・斜めの地図法線・取付TF・既適用倍率を含むnav2試験12件通過。実機のジグ姿勢と壁位置、距離別測距偏り、および第三者基準の走行精度は未検証。tmp/chord-route/{make,verify}.py。

### 2026-11-30　出発ジグ誤差・静止LiDAR初期合わせの感度
長距離倍率1.00490065を固定。約20 m混合走行で入射角15°制限、遠距離バースト欠落、左/右・接地/4.273 m/s相当・全走査欠測0/0.5秒・配送測距乱数4個。初期の推定姿勢だけを摂動（実軌道は共通）。乱数219/1701/440/939で初期ずれゼロ32/32、最大18.52 mm。XYを地図4方向の1軸に±1 mm、方位±0.01°で256/256、最大19.27 mm。3 mm・±0.03°で254/256・20.93 mm、10 mm・方位0°で121/128・26.54 mm、10 mm・±0.30°で221/256・29.29 mm。別4乱数で出発静止12走査の距離中央値を木枠合わせすると、発進位置では側壁のみ・長手位置観測0。3 mm/0.03°の元条件はジグだけで32/32最大15.75 mm、静止時の方位も補正すると30/32最大26.48 mm、方位を保持して壁の法線方向だけ補正すれば32/32最大15.75 mm。これらは仮想通路の離散摂動試験で実ジグの必要公差ではない。実機設定変更なし。tmp/jig-replay/{pool,position,sweep,tight,one}.py。

### 2026-11-30　木枠再観測時のゲインと位置・方位の共分散による補正比較
約20 mの左右混合走行・接地/4.273 m/s相当、終端壁校正、ジグずれ3 mm/±0.03°と10 mm/±0.3°の各4組、欠測・配送条件を固定して比較。観測のない方向の再取得時だけXYゲインを増やす方式は、調整2乱数128条件で固定35%と同じ123件以内・最大29.29→33.02 mm。位置2軸の分散だけを別々に更新しても改善しなかった。次にF405の相対移動に伴う地図上のXYと方位の共分散を伝播し、選択した面の法線残差・回転レバーアームと、観測できたときの壁方位を3状態EKFで更新する試験実装を評価。位置プロセス分散4 mm²/m、方位(.035°)²/mを固定。別6乱数（同一物理軌跡）で入射角15°以内の3 mm初期ずれ192/192、最悪18.51→15.62 mm。10 mm初期ずれで172/192→187/192、最大27.49→21.47 mm、20 mm超過時間の全条件合計20.439→0.783秒。45°以内では両方式384/384、最悪14.49→12.77 mm。試験用実装のみ。15°で5条件超過、相関ノイズ・実機自由走行未確認。tmp/obs-gap/{score,quality,ekfmatch,ekf,compare}.py。

### 2026-11-30　3状態EKFを木枠走行ログの通常再生へ接続
route_timber.py --ekf と TimberFaces.replay(...,ekf=True) を追加。共通の木枠照合が受理した各面の法線・回転レバーアーム・中央値残差とその分散を返し、F405相対移動で共分散を伝播、Joseph形式で更新。走査欠測/照合失敗時もF405相対運動を伝播。従来の固定ゲインを既定とし、EKFとの同時指定を検出。先の調整に使用しなかった6乱数、15/45°各384条件で試験実装と1 ms評価の超過時間・最大誤差を再照合。15°は379/384最大21.47 mm、45°は384/384最大12.77 mm。別の模擬大会コースROS収録286走査を通常CLIで200 Hzの基準点5720点に対し比較すると、固定XY.35/方位.1の最大5.57 mm・RMS1.65 mmに対しEKFは最大11.55 mm・RMS4.73 mm。両者ともこの記録では超過0。観測が毎回成立するコースでは固定ゲイン優位であり既定の切替根拠はない。nav2 13テスト通過。実機は未検証。tmp/obs-gap/{integrated-cut15,integrated-cut45,cli-ekf,cli-fixed}.json。

### 2026-11-30　EKF超過5件の時刻と低位置LiDARの視野を照合
前回の720間隔・前方180°試験で超過5件はいずれも初期X−10 mm/方位+0.3°、最大4.308–4.315秒、長手X誤差−17.41〜−19.38 mm。右4件は最後のX観測反映2.450秒、左1件は5.650秒までX観測なし。4.2秒にF405二連続欠落を含むためLiDAR要因だけに帰属できない。今回、0.25°間隔1081本・18.75 ms走査にそろえ、同じ生ビーム/ノイズ/時刻で180°、CAD固定部の開口−98.25°〜+95.50°、仮想225°・270°をdeskew前に遮蔽。入射角15°以内、4.273 m/s相当含む左右、既存6乱数・全走査欠測0/0.5 s、各384条件。180°/CAD/225°はいずれも375/384、最悪22.50 mm、270°無遮蔽は384/384、14.06 mm。初期X−10 mm/方位+0.3°・追加欠測ありの24ケースでCAD開口の初回X補正2.35–5.65秒、遮蔽なし270°で全て0.15秒。3 mm初期ずれはCAD開口でも192/192最大17.56 mm。CADはリンク139水平断面のみ（上半身・実配線・荷重は未確認）。270°無遮蔽は反事実比較。実機設定変更なし。次はCAD開口内で長手方向を早く拘束できる経路・木枠配置を比較する。tmp/obs-gap/peak-details.json、tmp/sector-width/{generate,cad,score,report}.py、summary.json。

### 2026-11-30　CAD開口で発進時の長手観測を狙ったジグ位置の探索と再生
22×5 mの合成通路・既存木枠配置で、左右各2565候補（位置9×15、向き19）を、公称F405経路との中心クリアランス0.45 mで事前選別。左261/右249件が残り、理想静止走査・入射角15°以内で長手Xを照合できたのは4 m測距で左25/右22、2 mでは両側0。走行誤差を使わず、視認可能な候補から(1)公称クリアランス最大、(2)経路上の理想長手未観測時間最短（遠距離全欠落の10位相）の2案を選択。選択後に距離バイアス/ノイズ/遠距離のビーム独立50%欠落と周期欠落、CAD開口、10 Hz/50 Hzで既存6乱数・8初期ずれ×左右×接地/4.273 m/s相当×全走査欠測0/0.5秒を再生。基準375/384・最大22.50 mmに対し(1)364/384・23.35 mm、(2)325/384・35.91 mm。追加の発進前12静止走査をビームごとに中央値統合して1回EKF更新しても(1)374/384・22.00 mm、(2)339/384・32.00 mm。(1)で初期X−10 mm/方位+0.3°の通常1走査ごとの発進前X照合は24組全て0、中央値統合で8/24。発進後の初回X補正は(1)5.05–5.75秒。(2)真値軌跡の木枠までの中心最小距離0.436 mで、公称値0.45 mは車体の実クリアランス保証には使えない。ジグ移動の採用なし。大会フィールドや実機での再現は未確認。tmp/jig-map/{search,search-gap,check_station,visibility_report}.py、tmp/jig-gap/。

### 2026-11-30　大会木枠の近距離反射で横移動の距離拘束を回復
大会USD断面39.8 mm、赤/青側方レーン、前進・後退・車体左/右横移動。球候補マスク、CAD開口、270°走査18.75 ms、入射角15°制限、4 m上限、遠距離劣化とバースト欠測、全走査欠測0/0.5秒、通信欠落を含む。各接地/時間伸縮版の最高速度2.565–4.272 m/s（左横区間4.001/4.206 m/s）。従来EKFで別3乱数左70/96・最大31.45 mm、2軸同時採用0。実際には赤側Bay1_West/Bay2_Westに距離0.254–0.261 mで47–91本が残ったが、面上の広がり0.076–0.140 mは既存の0.25 m方位基準に届かなかった。route_timber.py --short-face-positionを追加。頑健選別後の12本以上/広がり0.06 m以上/中央値0.75 m以下の短い反射群も法線距離へ使用し、方位の独立観測への寄与は0。既定のままでは無効。赤側接地の選定用2乱数から全観測軸を覆う5部材West/South/North/Bay1_West/Bay2_Westを得て、青側は地図鏡映。さらに別3乱数で左右陣地×接地/伸縮×4初期ずれ×欠測有無を1 ms採点。限定5部材の共有実装で全384条件20 mm以内、最悪19.544 mm。従来全木枠の左横72/96・最大30.176 mm→新規96/96・16.878 mm。外周3部材のみでは新方式でも左72/96。横右14.407→10.513 mm、後退18.697→18.781 mm。別CDRの通常CLIで286走査/5720基準点、nav2の14テスト通過。速度上限は時間伸縮を含む。1.7–2.85秒の区間、全身外形の通過・実機測距・実機速度精度は未認定。tmp/field-feature/{generate,lateral,hits,shared,stock}.py、{shared,stock}-scores.json。

### 2026-11-30　0時の直進試験をログから可視化
headless.kitのウィンドウ無効設定、単一Simでの順次実行、00:04の正常終了と走行JSON 150件を確認。独立確認3条件×2設定の走行ログから tmp/straight-f405-night-replay.gif を生成。横ずれはmmで拡大、試行開始時刻をそろえて表示。GPU試験の再起動なし。

### 2026-11-30　短距離木枠の地図ずれと静止再測量の感度
保存済みの大会側方レーン走行で走査・F405・時刻を固定し、赤Bay1_West/Bay2_Westを同時に地図X方向へ移動（青は鏡映）。左横96条件、0 mm時は既存結果と全件一致。正方向3 mmでは96/96、最悪19.196 mm、4 mmは93/96・20.414 mm、5 mmは85/96・21.632 mm、10 mmは48/96・27.954 mm、20 mmは0/96・40.687 mm。逆方向10 mmは96/96、20 mmは59/96。正負依存があり全木枠の許容差を表すものではない。
別の合成静止観測で4部材を各12走査し、法線距離を再測量。面中央正面では球が遮蔽する位置があり、長手方向125 mmずらした位置・距離300 mm・正面±14°で公称+20 mm地図に対応づけ。ジグ座標の想定誤差3通り（地図X方向−3/0/+3 mm、同符号で方位−0.3/0/+0.3°）、測量誤差最大4.019 mm。各測量結果の地図を4運動全384条件に適用し、各384/384・最悪19.544 mm。左横の最悪19.340 mm。静止ノイズは部材ごと1系列、外周・取付け・木枠角度は固定。既知姿勢と静止位置の物理的設置可能性、現物の反射、実機の独立真値は未確認。試験用コード/結果はtmp/field-map-error/。次は外周位置と部材角度の独立ずれ、実機静止測量の入力を検証する。

### 2026-11-30　外周壁の位置・角度感度と二地点からの再測量
大会側方レーン未調整3乱数・384走行条件、同一の保存走査とF405を1 msごとに採点。地図のみを赤基準で変更し青は鏡映。West外周を横へ+5/−5 mmで20 mm以内375/384・最大23.357 mm／384/384・19.791 mm、中心回り+0.1/−0.1°で377/384・21.656 mm／384/384・19.604 mm。いずれの超過も前進または後退。South/Northを互いに内側/外側へ各5 mmで384/384・19.544 mm／383/384・20.222 mm。Bay1_WestとBay2_Westを逆向きに各0.5°回す2組はいずれも384/384・19.544 mm。
選定5材にずれを重ねた場合（外周West 5 mm・0.1°、南北各5 mm内側、内側2材各20 mm・互いに逆方向0.5°）は263/384・37.733 mm。各材の公称長の58%離れた二地点から各12走査、測距300 mmで面内の法線距離と傾きを推定。ジグ既知姿勢が正確なら384/384・19.676 mm。両地点に逆向きのジグ座標誤差を注入（X/Yは逆符号で各1 mm＋0.1°、各2 mm＋0.2°、各3 mm＋0.3°）。符号を入れ替えた2組でそれぞれ383/384と384/384、378/384と382/384、378/384と372/384。最悪22.510 mm。1 mmと0.1°でも20.537 mmの例があり全条件保証はできない。比較用tmp/field-map-error/{geometry,two_station,two_score,two_fine,two_fine_score}.py。静止ノイズは各地点1系列、反射・全身クリアランス・現場ジグの絶対位置は未検証。次は独立地点による地図検証と実機で得られる静止姿勢精度を照合する。

### 2026-11-30　独立した静止確認点と多地点測量の比較
前回の2地点測量と異なる各材中心±36%長の2地点×5材から12走査ずつ取得し、地図法線方向の残差を集計。2陣地×8種の既存地図×8確認ノイズ系列で、確認ジグの姿勢が正確でも最大残差3 mm以下の48判定中8件で走行時20 mm超過、2 mm以下なら20判定中超過0だが走行合格地図の反復72件のうち52件を除外した。判定は地図・陣地単位の192走行に照合、走行を再利用した反復である。
新規8測量系列では地点ごとに独立して各軸±3 mm・方位±0.3°の一様ジグ誤差、独立測距ノイズを付与。各材2地点と、同じ2地点を含む6候補（中心±9,19,29%長）から法線距離・傾きを推定。Bay2側材は十分な反射が得られた4地点、他材は6地点でフィット。各方式8地図系列×384走行。2地点3058/3072、最悪21.637 mm、陣地別12/16地図が全条件合格。4–6地点3066/3072、最悪20.665 mm、陣地別14/16地図が全条件合格。残る6超過は青側時間伸縮の横左5件、後退1件（初期ずれ10 mmと0.3°）。当該新規地図32枚×8確認反復、確認ジグ誤差各軸±1 mm・±0.1°で静止残差3 mm以下の66/256判定中3件が走行超過、2 mm以下では5/256中0件。静止残差だけで走行合格を判定しない。試験コードと集計はtmp/field-map-error/{check_stations,multi_station,multi_score,pair_station,pair_score,check_new,check_report}.py。実機未確認。次は残る青側高速区間の超過時刻、初期誤差・観測面・F405欠測の重なりを分析する。

### 2026-11-30　青側高速6超過を時刻・地図角度・F405欠落で切り分け
多地点測量8系列の6超過を1 msごとの推定で再現。左横5件の最後のX/方位補正は1.450秒、Bay3_East/eastとNorth/south。全て次の1.950秒の走査反映直前1.949秒でピーク、超過7–22 ms。Bay3_Eastの地図角度誤差−0.488°を単独で真値に戻す比較で最大16.16–17.11 mm（中心ずれは保持）。中心ずれのみを戻すと19.33–19.70 mm。F405二連欠測を除いて走査のdeskewまで再生成しても20.18–20.63 mm。後退の1件は1.439秒に20.37 mm、26 ms超過。0.700秒の走査はF405欠落で棄却、0.8–1.3秒LiDAR欠測が重なり最終観測反映は0.650秒。F405二連欠測を除けば0.750秒にも両軸を補正し16.49 mm。同じ欠測のまま0.700秒走査だけを次の受信0.769秒に受理する反事実で16.40 mm。欠落時の補間精度は他の運動で未検証、既定の棄却条件は変更しない。
発進前のCAD視野の静止12走査を中央値1回でEKFへ入れても3066/3072合格・最大20.64 mm、左横発進は全て1軸かつ独立方位観測なし。別3乱数939/2201/5743、青側時間伸縮の左横・後退で初期位置10 mmを8方向に振り、初期方位±0.1°では1536/1536・最大17.887 mm、±0.3°では1526/1536・22.449 mm。8地図・欠測有無は共通。初期方位精度はジグへの候補条件、実機の取付け・再現性・高速走行の絶対精度は未確認。tmp/field-map-error/{peaks,components,launch_score,jig_envelope}.py。
試験実装で各走査の方位観測分散に短い採用面の測量角度分散（3 mm÷面長の58%を1σと仮定）を加えると、元の3乱数は3066→3063/3072、最大20.67→21.46 mm。別3乱数でも3064→3064/3072、最大22.49→23.00 mm。面長に応じて方位観測を弱める変更は不採用。tmp/field-map-error/{map_noise,noise_heldout,ablation_report}.py。次はジグの方位を独立に測定する方法、ならびに欠測をまたいだ走査の部分使用を他の高速・旋回条件で検証する。

### 2026-11-30　発進ジグの絶対方位と置き直し差の外部測定
tools/odom/check_jig_heading.py を追加。地図座標に同期した外部2点A/Bの静止CSVに対し、設置ごとの車体方位の目標との差、置き直し間の平均方位差の最大値、±0.1°の判定を出力。各点の半径誤差上限e・水平基線Lから asin(2e/L) に車体/地図軸校正誤差上限を加算し、測定限界をまたぐ場合は unresolved。フレーム欠落・重複、基線長と誤差の矛盾を検出。使い方はtools/odom/README.md。境界折返し・欠落等の2テスト通過。模擬2基線×各256設置・各5フレームで全512設置の真の絶対方位誤差が出力上下限に含まれた。500 mm基線・点誤差0.10 mm・軸誤差0.02°で角度上限0.04292°、合格47・超過120・未確定89。合成CSVで通常CLIを確認。現物ジグや外部測定系の精度を実測した値ではない。次は実機で校正根拠のある同時2点の設置記録を照合し、走行時は独立XY基準により評価する。

### 2026-11-30　F405二連欠測をまたぐLiDARの部分走査
大会側方の前後・左右の接地/時間伸縮、別3乱数、8測量地図・4初期姿勢・欠測有無の3072条件、および22×5 m合成通路の左右旋回・6乱数等384条件で比較。保存時の生ビームを同じ乱数で再現して球マスク後に再投影し、対象走査の通常deskewが保存済みの距離・有効ビンと一致することを確認。50 ms超のF405間隔に入るビームだけを捨て、最後の有効ビームの姿勢にそろえ、その補間に必要な受信と走査終了+50 msの両方を待って補正。従来の走査丸ごと棄却に比べ、部分走査で追加の面が採用されたのは大会1536/3072、通路192/384。20 mm以内は大会3066/3072（最大20.665 mm）、通路375/384（22.496 mm）のままで両方とも救済・新規超過0。青側後退の1件は部分走査で面が採用されず20.368 mm。欠測区間の全ビームを線形補間する比較は大会3067/3072・20.619 mm、通路376/384・22.449 mm。
走査を回復させた時刻で真値deskewとF405による反射点位置を同じ生測距から比較すると、大会で最大2.168 mm、通路1.085 mm（実反射あり各48走査）。ほかに12軌跡の純補間感度を、真値端点・10 ms刻みの欠測開始・3 ms刻みの走査終了・65方位のCAD開口内の仮想4 m反射で評価。20/60/80 ms補間で最大0.44/3.18/4.91 mm。仮想ビームの移動補償誤差は機体位置誤差とは別。実機収録prepare側には別の連続世代・シーケンス条件があり、実運用閾値の緩和は行っていない。tmp/beam-gap/{partial,score,report,phase}.py と scores.json、phase.json。次は欠測に依存しない横移動のX観測空白を短くできる観測時刻・面を調べる。

### 2026-11-30　走査周期・位相と側方木枠の観測空白
青側時間伸縮左横区間を5 ms刻みのローリング走査で幾何診断。4 m・CAD開口・入射15°、中心両端25 mmを除く木枠で既存の本数・面上の幅・距離条件を満たすX面は1.405秒を最後に消え、1.715秒にBay2_Eastが約0.26 mで現れる。球を取り除いてもこの再出現時刻は同じ。球ありでは1.800秒と1.850秒に同面の有効反射0、その前後1.750/1.825/1.875秒は各120本。反事実の8 m測距では1.45–1.65秒にも約5.27 mのWest/eastが見える。現物測距の仮定は変更しない。
25 msごとの個別走査を生成し、全ての従来100 ms時刻の走査・準備時刻と旧推定ピークの一致を確認。遠距離バーストは物理時刻固定。時間伸縮の左右陣地・左横/後退・6乱数・地図2枚・4初期ずれ・0/0.5秒欠測の384条件。10 Hzで開始位相0/25/50/75 msの20 mm以内は374/383/384/382件、最悪22.378/20.028/18.096/21.259 mm。位相0の20/40 Hzは384/384・18.525/18.039 mm。以前の左横超過例5059では次のX補正が1.950秒→1.800秒→1.775秒で反映され、最大20.665→15.611→14.379 mm。走査終了から反映までの最低50 msは共通。
route_timber.py に実収録形式の scan_host_ready とF405時刻による地図X/Y近傍法線・方位の補正反映回数と最長空白の開始/終了を追加。補正が間に合わず走行終了を過ぎた観測は除外。独立テスト含むnav2の15テスト通過、既存合成CDR由来NPZの通常CLIでも確認。開発PCの1コアで590走査の木枠照合単体CPU時間は中央値0.315 ms・99%点0.637 ms。USB/ROS・球マスク・deskew・EKF・待ち行列および実機mini PCはこの計測外。tmp/scan-phase/。
さらに既存の別3走査乱数939/2201/5743、8測量系列、前後・左右横移動、両陣地、接地/時間伸縮、4初期ずれと追加欠測有無の3072条件で、20 Hzを開始位相0/25 msの両方で再評価。既存10 Hzは3064/3072・最大22.494 mm。20 Hzは両方3072/3072、最大19.474/19.514 mm。初期ずれパターンや地図条件の再利用を含む。同じ大会短区間での結果、長距離旋回・現物走査供給と実機の絶対精度は未検証。次は長距離旋回と補正の配送遅延・ジッタに対する20 Hzの余裕を確認する。

### 2026-11-30　20 Hzの配送遅延・長距離旋回と木枠の誤対応
大会側方短区間の既存8測量地図・別3乱数・全4運動等3072条件×位相0/25 msを1 ms採点。20 Hzで走査終了から50/75 ms経過かつF405上側ブラケット到着後に反映すると両位相全件合格（最大19.474/19.514 mm）。100 msは位相0で全件、25で3071/3072・20.128 mm。独立一様50–100 ms/FIFOでは両位相全件、1秒ごと250 ms間だけ125 ms遅延なら最大19.474/19.905 mm。20 Hzの全1 ms評価点で、遅延50/100 msの累積反映件数差は高々1と確認。欠測系列・更新内容固定で古い順に配送するこの条件では、両端の最大値が任意の50–100 ms配送系列の最悪値を与える。唯一の超過は青側左横・接地・939・測量系列7・初期+10 mm/−0.3°・追加走査欠測なし。1 ms掃引で95 ms時19.976、96 ms時20.006 mm。待ち行列が無限に伸びる条件や実機遅延は未検証。
22×5 m通路の約19.6–19.8 m左右旋回、接地/時間伸縮、6乱数・8初期姿勢・追加欠測有無384条件。10/20/40 Hzの50 ms遅延（位相0）で375/373/379件が20 mm以内、最悪22.496/21.188/20.336 mm。20 Hz位相25は379件・20.948 mm。10 Hzは過去の全誤差と一致。元の20 Hz位相0例で2.300秒のX木枠の12対応が球の位置付近の10点と外周付近の2点に分かれ、予測入射角は約70°。物理モデルの15°制限と矛盾。route_timber.py --max-face-incidence-deg を追加し、手前の面との対応候補を予測法線方向で制限する。30°で同例の不整合なX更新が消え、最大21.19→19.01 mm。20 Hz両位相各379/384、最悪20.621/20.948 mm。仮の面上クラスタ分割は375/378件、最悪22.045/23.997 mmで不採用。別の合成CDRの独立基準5720点では入射制限で最大11.55→13.03 mmのため既定無変更。scan_input_timingに走査間隔と走査終了→入力準備の中央値/95%点/最大等を追加。合成CDRで286走査・100 ms間隔・30 ms準備を確認、nav2 17テスト通過。tmp/turn-phase/{generate,score,field,angle,threshold,report}.py。
共有実装の入射30°・20 Hzで初期位置を半径5/10 mmの8方向・方位±0.1°、長距離旋回の上記24ログ・欠測有無で再試験。半径5 mmは位相0/25 msそれぞれ768/768・最大16.934/16.808 mm、半径10 mmは757/768・20.815 mmと761/768・20.849 mm。50/100 ms両端の合否と最悪値は一致し、全1 ms時刻の可変遅延包絡でも同数。現場ジグの精度・実機の20 Hz反映はいずれも未確認。次は独立2点測量からジグの中心位置の誤差上限も評価し、通路地図のずれと組み合わせた場合の余裕を検証する。tmp/turn-phase/{jig-angle,jig-report}.py。

### 2026-11-30　独立2点測量でジグの半径5 mmと方位を同時判定
tools/odom/check_jig_heading.py に任意の目標中心XY、車体中心からA/B中点への車体座標ベクトル、取付・座標合わせ誤差上限を追加。測定中点から回転したオフセットを差し引いて中心を復元し、各点の半径誤差上限＋取付/位置合わせの上限＋方位誤差による弦長で半径5 mmを判定する。測定回数で上限を縮小しない。既存の方位statusを保持し、pose_statusで両条件を判定。基線500 mm・中点(.18,−.12) m・各点0.1 mm・角度校正0.02°・取付/位置合わせ0.4 mmの合成512設置（各5フレーム）で全ての中心と方位の真値が推定上下限内。通常CLIの全出力が計算結果と一致し、3テスト通過。実機のジグ記録・外部基準校正は未取得。次は通路地図のずれとジグ誤差の複合感度を評価する。

### 2026-11-30　独立走行基準の時刻・位置誤差を採点に反映
route_timber.py --reference-bounds POSITION_MM CLOCK_MS MARKER_MPS を追加。外部マーカーの半径誤差上限・同期誤差×マーカー速度上限を各採点時刻の誤差に加減して、観測された最大誤差の上下限と20 mm判定を出力。線形補間した参照点は両端時刻からの経過時間を時間重みで合算した移動上限も加算。既定出力は維持。模擬大会CDR由来286走査・5720基準点の従来ピーク11.55 mmに対し、位置0.5 mm・速度4.3 m/sを仮定すると、同期1 msでピーク上限16.35 mm、2 msでは20.65 mmで未確定。実機の校正値は未確認。マーカー位置で採点したサンプルに限る。nav2 18テスト通過、通常CLI2条件で確認。

### 2026-11-30　約20 m旋回における地図誤差とジグ誤差の重畳
既存24ログ（左/右・接地/時間伸縮・6走査乱数）、測量ジグ初期半径5 mm・方位±0.1°、20 Hz位相0/25・欠測有無を使用。8方位の初期位置を位相・欠測に割り付けて地図間で対応させた384条件/地図（全直積ではない）。50–100 ms配信遅延の両端ピークを採点。基準384/384・16.460 mm、以前の同一条件と全件一致。各部材の両端を個別に法線方向へずらし（独立一様、同一系列では誤差倍率のみ変化）、±3 mm/±5 mmの各4地図は各1536/1536、最悪18.178/19.378 mm、±10 mmの2地図は759/768・21.438 mm。通路全体を中心回りに回し長手端の横ずれを±5 mmにしても各384/384、最大18.004 mm。両側壁を各3 mm内側/外側は全件以内、各5 mm内側の幅−10 mmは382/384・20.360 mm、各5 mm外側は384/384・17.756 mm。
通路中央付近3地点×32測距/設置乱数で静止、走査上の両側の法線距離を同時に測り幅を推定。近遠補正・CAD開口・2 m超の劣化と周期欠測・球・±5 mm各軸/±0.1°の設置誤差込み。24走査の幅誤差−6.393〜+6.306 mm、120走査で−2.356〜+3.142 mm。中心線が正しいと仮定し、幅測量の正負の両極値で壁を対称に置いた地図を再生すると各384/384、24走査の最悪18.893 mm、120走査は17.328 mm。中間の全地図誤差や区間ごとの中心線誤差を保証しない。現物の距離偏り・同期・独立基準は未確認。追加で4.27 m/s円運動、最大0.8 msの基準時計ずれ・半径0.5 mm測距誤差の合成64軌跡×401点で真のピークが全件採点境界内。tmp/turn-map/{run,heldout,width,resurvey,report,verify_bounds}.py。次は幅計測で識別できない中心線の並進・曲がりと、実機の地図座標合わせを検証する。

### 2026-11-30　相対幅で識別できない通路中心線を外部基準から静止測量
tools/odom/survey_corridor.py 追加。stationary_scans.py形式のNPZ、外部測量した車体座標、LiDAR取付姿勢、地図法線、左右壁の公称オフセットを入力。各走査で同時に両側各12本以上を満たしたものから法線方向の中心線と幅を算出。USB/実機へのアクセスなし。通常CLIの120模擬走査中60走査採用・関数と全項目一致。回転した取付や片側欠測のテストを含めtools/odom 23テスト通過。
実際の壁形状を使った静止レイキャストで、平行移動/折れ線の中心ずれ10 mm、CAD開口・球・遠距離劣化/周期欠測・測距校正・各点半径0.5 mm以内の独立2マーカー測定を合成。各地点120走査・12乱数、x=1/11/21 mのうち2地点または3地点を測り、別の3地点/別乱数で照合。x=11 mに頂点を持つずれでは2→3地点で確認点の真の最大偏差7.47→1.27 mm、頂点がx=8.25 mだと9.81→4.68 mm。一定+10 mmのずれを3地点で測ると最大1.26 mm、同じ外部系に+3 mmの共通横ずれを加えると4.26 mm。確認点も共通にずれていれば測定同士の残差は変わらない。tmp/turn-center/survey-shared.py、survey-shared.json。実機の中心線・座標登録精度は未確認。
約20 m走行再生（前回と同じ384条件/地図、被測定側の物理と幅は固定）。地図全体をY±5 mmに平行移動すると+側382/384・最大20.360 mm、−側384/384・19.752 mm。±10 mmは339/384・24.664 mmと297/384・23.911 mm。地図の両端を固定し中央x=11 mのYだけ±5 mmとした折れ線は+側384/384・19.653 mm、−側374/384・23.589 mm。比較用の曲がりゼロ・線分分割ありは384/384・19.728 mm、元の一本線は384/384・16.460 mm。右時間伸縮3691の同一走行は分割だけで14.963→19.728 mm、3.525/3.575秒の面法線の軸数はいずれも1だが独立方位が採用から棄却に変化。幾何ずれと照合面の分割効果を区別する。
実装した静止測量の真っ直ぐな物理通路に対する3地点中心推定を地図に反映。走行誤差を見ずに測量12系列中の最小・最大の地点値を含む2地図を選び、384条件ずつ再生。両地図384/384・最大19.712/18.736 mm。外部測定系全体を−3/+3 mmずらすと382/384・22.080 mmと384/384・19.715 mm。斜め法線と前景混入テスト追加後tools/odom 24テスト通過。次は同一壁の分割だけで方位観測を失う現象を修正し、物理的に別の木枠・角の区別を維持して検証する。tmp/turn-center/{run,corrected-shared,seam,report}.py。

### 2026-11-30　同一物理面の地図分割で消えていた方位観測を修正
timber_faces.join_wall_segments で、明示的に同じ物理面名を持ち端点共有・無分岐の共線区間を照合前に再結合。区間順・端点順の反転に対応し、別名・間隙・角・折れを維持。route_timber.py の通常再生で適用。NPZにedgesとface_namesがあれば収録側の名前付き地図を使い、既存の無名大会ログは従来のCAD断面を使う。nav2の20テストを通過。既存大会CDR由来286走査・5720基準点のCLI出力は修正前と全項目一致。
長距離旋回ログ24本・384条件、中心線が直線で地図のみx=11 mで分割した場合は全条件のピークが元の一本線に一致。最悪19.728→16.460 mm。問題例の右時間伸縮3691は19.728→14.963 mmで、通常CLIでも3.525/3.575秒の両方の方位採用を確認、全走査traceが一本線と一致。実際に折れた地図の中央±5 mm各384条件も旧折れ線の結果を全件再現（+5 mm最大19.653 mm、−5 mm最大23.589 mm）。実際の曲がりと実機の地図登録誤差が残る。tmp/turn-seam/。次は小さな物理的折れがある連続壁について、各区間の法線を保ったまま同じ走査で得られる方位情報を検証する。

### 2026-11-30　長い側壁の継ぎ目をまたぐ方位観測

保存ログで、同じ壁の接続する2区間を、各区間の法線・距離残差を保持して共通の壁法線変位とヨー角で照合する試験版を評価。22 m模擬通路の中央x=11 mで地図だけを横に±5/±10 mm移動。各384条件で既存方式のピークを個別に再現し、同一入力で1 msごとに比較。走行全体の半径20 mm以内件数／最大水平誤差は、−5 mmで374件／23.589 mm→379件／20.280 mm、＋5 mmで384件／19.653 mm→384件／19.760 mm、−10 mmで322件／27.710 mm→315件／24.873 mm、＋10 mmで353件／23.581 mm→355件／23.711 mm。−5 mmの従来最悪では方位を観測した走査が61→63、ピーク23.589→18.438 mm。継ぎ目両側の25 mm除外を残しても18.717 mm。−10 mmでは新たに9条件が超過し、既定実装への採用は保留。実験・比較値は tmp/turn-curve/。次は地図の調査誤差を同じ壁に共通する位置バイアスとして扱い、異なる向きの独立面で拘束できる場合を分けて評価する。時間伸縮を含む合成走査の結果で、実機の独立基準測定は未実施。

### 2026-11-30　側壁の測量ずれを走行中に推定する効果

継ぎ目をまたぐ照合に、長い左右の壁それぞれの中央測量点のy偏差を静的なEKF状態として追加。事前標準偏差は独立に5 mm、端点固定・区間内線形。位置・方位の両観測に各反射点の寄与を入れ、同じ壁の繰り返し観測で共通偏差が平均化されないようにした。CPU 1コア、4.08 m/s接地ログと4.27 m/s相当の時間伸縮を含む。点列・入力・初期値を揃えた固定地図→偏差推定の半径20 mm以内件数／最悪mm（各384条件）は、中央−10 mmで315/24.87→322/25.27、−5で379/20.28→382/20.97、0で384/16.46→384/17.55、＋5で384/19.76→382/20.53、＋10で355/23.71→359/24.32。反対側の壁が観測されない最悪群では、その壁の偏差標準偏差は事前値5 mmのまま。

独立の3地点静止測量を模した地図4種でも比較。従来の区間別照合は全1536条件中1534条件が20 mm以内、最悪22.08 mm。測量地図を固定して継ぎ目をまたいで照合すると1536/1536、最悪19.68 mm。さらに走行中に偏差推定すると1534/1536、最悪20.77 mm（外部基準＋3 mmの地図）。この検証では走行中の地図補正を採用せず、既知地図を使う継ぎ目照合を次の候補とする。次は大会コース上の接続・分岐・見切れで適用範囲を検証する。試験コード・結果は tmp/turn-survey-ekf/。独立した実機測量と実走真値は未取得。

### 2026-11-30　大会コースの継ぎ目・球遮蔽・分岐

39.8 mm高の大会USD断面は64辺すべて別の面名。join_wall_segmentsが同名の端点だけ数え、別部材が同じ端点に接したT字でも直進側を連結するケースを修正。全名の端点から分岐を判定。同じ狭い反射列の中央に手前物体を置き、単純な継ぎ目だけ採用、T字では不採用となる回帰試験を追加。nav2の21件合格。

模擬大会CDRの286走査・5720基準点で、長い材の中央を法線方向に±3 mmずらして地図だけを分割。同じ名前・接続端点次数2・折れ角0.5°以内の20継ぎ目で、各区間の法線を保った固定地図照合を試験。0.30 m先のφ65 mm球に相当する移動角マスク追加時、別々照合→継ぎ目使用の方位観測は両符号とも277→286走査、ピークは−3 mmで13.06→12.79 mm、＋3 mmで13.58→10.37 mm。遮蔽追加なしの−3 mmでは12.75→12.96 mmと微増。

別の高速大会レーンで赤青・前後左右・接地／時間伸縮4.27 m/s相当・20 Hzの2位相・0/0.5秒欠測・ジグ4条件を固定乱数1組、測量地図1組で比較。各地図256条件。未分割の既存結果を個別に完全再現。−3/0/＋3 mmの最悪は17.85/17.85/17.94 mmで両方式とも各256条件全て20 mm以内。高速で最悪値の改善は確認されず、曲がった継ぎ目の照合は引き続き試験版。結果は tmp/field-seam/。次は誤差が残る長距離走行に対し、反対方向を向く面・独立した絶対位置観測が実際に可視になる区間を確認する。実機精度未確認。

### 2026-11-30　長距離誤差ピーク前後の地図X/Y観測

22×5 mの長距離ログで乱数939/3691、±5/±10 mmの地図中央ずれ、左右・接地/時間伸縮・位相・欠測・ジグ摂動の512条件。既存ピークを個別再現。20 mm超過の38条件すべてが、走行開始からピークまでに地図長手Xの採用候補ゼロ。最悪（−10 mm、右4.27 m/s相当、100 ms配送）は3.674秒で27.710 mm、X/Y成分−13.27/−24.33 mm。側壁は3.525秒取得・3.625秒利用、次が3.575/3.675秒。長手面の初回は5.525/5.625秒。最後に届いた走査の取得時刻で既に−11.54/−20.93 mm、そこからの増分−1.73/−3.40 mm。真値での各走査終了時の幾何と保存済み反射を照合すると、ピークまでに利用可能な60走査のうち、4 m以内・視野内・法線から15°以内の長手面予測ビームは最大30本、測距差70 mm未満の反射は1走査最大11本（候補1面の必要数12）。位置だけに使う短い反射パッチの距離上限を0.75→4 mにしても超過38件。X向きの面のみ最低4本まで許す試験では最悪走行のX誤差は−6.16 mmへ減るが、全512条件の超過は38→150件。採用せず。

route_timber.py の --trace と --reference-csv 併用で最大／初回超過時に各軸の前後の採用面名、走査取得・補正利用可能ホスト時刻を返すようにした。22テスト合格。大会模擬CDRの5720基準点で従来の最大11.549 mmを再現し、その時刻にWest/eastとBay1_North/northが双方受信済みと確認。結果は tmp/turn-visible/。実走未検証。次は独立した走査で同じ短い面が再観測されたときだけ位置補正する方法を評価する。

### 2026-11-30　長手の疎な短面の連続確認と軸別誤差

22 m通路、地図中央±5/±10 mm、測距・配送6乱数、20 Hz・入射角30°照合、4.27 m/s相当を含む長距離ログで4本以上・広がり60 mm以上のX向き短面を評価。50 ms間隔の直前走査と面IDが同じで、法線残差中央値の差が10 mm以内のときだけ当該走査の位置観測を採用。欠測をまたいだ履歴は破棄。短面観測の標準偏差下限10 mm。真値姿勢を入れた独立の残差診断では24ログで候補272件、確認60件すべてが2 m超で、確認後の絶対法線残差95%点21.40 mm。確認だけでは位置精度を保証しない。

既調査の512条件で、半径20 mm超過は従来38・単発採用150・連続確認38（9条件改善／9条件新規超過）。残り4乱数の1024条件で従来65→67、最悪24.769 mm。短面更新を面法線方向だけに投影してヨー更新を除いた比較は512条件で37、別1024条件で65（4条件改善／4条件新規超過）、最悪24.769 mm。通常経路への採用は保留。全1536条件の従来推定を1 msごと・配送50/100 msで両軸に分解。水平超過103条件に対しXだけで20 mm超は0（最大14.984 mm）、Yだけで超過46（最大24.327 mm）。Xを完全に直せてもYを同じに保つ限りこの46条件が残る。次の優先は側壁測量と方位・横並進伝播の切り分け。保存ログと結果は tmp/turn-repeat/。CPUのみ、実機精度は未検証。

### 2026-11-30　側壁測量と方位・並進の寄与を分離、変形した実形状から走査を再生成

前回のY単軸20 mm超46条件のY最大時刻を再現し、同じ1 ms真値、配送順序で、最後に利用されたY壁の取得時点の位置誤差、同時点の方位誤差によるそれ以降の横変位、真の開始方位で回したF405並進・時刻予測残差に分解。絶対値の中央値は各14.15、5.58、1.50 mm。最悪は3.674秒に−24.327 mm＝−20.927−2.737−0.663 mm（最後のY走査3.525秒）。区間の分割を保って地図ずれだけを戻すと同時刻−14.996 mm、分割も取り除くと−7.521 mm。測量位置と継ぎ目の扱いそれぞれに差がある。

別検証として、22×5 mの通路の側壁・短材・球を長手11 m地点で横に＋10 mm変位させた形状で、時刻ごとの走査を再生成。球遮蔽・入射角15°・遠距離偏りと欠測・CAD開口・走査歪みを維持。直壁対照の4走行で保存範囲配列を再現、変形版の全24ログでF405入力・真値・配送時刻の一致を確認。接地約4.08 m/sと時間伸縮約4.27 m/s、左右、6乱数、2位相、0/0.5秒欠測とジグ摂動で384条件／地図。直壁地図を使うと304/384・最大24.692 mm。独立の静止測量シムで1/11/21 m地点を観測した測量地図2枚（測量誤差の両極端を採用）を固定し、区間別の既存照合は両方384/384・最大19.780 mm、壁の実法線を保つ継ぎ目照合の試験版も両方384/384・最大16.326 mm。試験版に地図の共通誤差をそれぞれ−3/+3 mm追加しても両方384/384、最大18.536 mm。切り分けに使わなかった4乱数に限っても各256/256。合成地図・静止測量・仮定した通信/反射条件の結果。実機測量または外部真値での確認は未実施。再生と結果は tmp/turn-y-error/。次はこの照合を任意の名前付き測量地図に適用する際の分岐・候補選択・区間端の扱いを実走ログ用入口で検証する。

### 2026-11-30　測量した壁の継ぎ目照合を走行ログ用入口へ接続

route_timber.py --survey-seams と TimberFaces.use_survey_seams(names) を追加。同一物理面名・端点一致・接続次数2・折れ角0.5度以内の照合候補をまとめる。ビームごとに実際に当たった平面の法線で距離残差と方位の偏微分を計算し、共通の法線方向に投影。内部端点だけ25 mm除外を解除する。線分順序・向きが異なる際も端点で接続し、隙間、別部材、T字と未分割の交差材、対象外の区間で止める。--only に対応し、採用トレースには残差フィルターを通った線分の面名を記録。使い方は tools/odom/README.md。追加2件を含むnav2の24テスト合格。

前回の＋10 mm変形模擬通路で新実装を最終コードから再生。2枚の測量地図とそれぞれに±3 mmの基準ずれを重ねた合計4地図×384条件。試験版の各条件の最大水平誤差を全1536件で一致確認（最大差0 mm）。測量地図で最大16.326 mm、追加ずれ込みで18.536 mm。模擬大会CDRを実際のCLIから、地図中央0/±3 mmと球相当の追加遮蔽あり/なしで6通り採点、それぞれ5720基準点で試験版のピークと一致。--only Bay1_West の採用面はBay1_West/westのみ。オプションなしの元の大会CLIのJSONも保存結果と完全一致。CPU再生のみ、実機精度未検証。次は実機用の複数地点静止測量結果から名前付き地図を生成する経路と、独立測量点でその地図を検証する経路を接続する。

### 2026-11-30　静止測量ログ→独立地点照合→走行再生

tools/odom/build_corridor_map.py で、名前付き公称地図と複数の survey_corridor.py 出力JSONから、指定した平行2壁の法線座標を左右別々に補間した地図専用NPZを生成する。測量範囲外は最寄り駅の値、接続部材端点は対応する公称面とともに移動。別収録を --check に渡し、未使用地点の左右残差をmmで出力。route_timber.py --face-map で同一地図座標の走行への再利用と距離補正メタデータ一致検査を追加。使い方は tools/odom/README.md。

22 m通路の中央が10 mm変位する模擬形状で、生相当の静止距離列を各120走査×6地点生成し、既存距離校正を適用して静止測量CLIを実行。1/11/21 mの3地点から作った地図を5.5/8.25/16.5 mの別乱数の走査で照合し、左右各3点の絶対残差最大1.240 mm。保存地図を --face-map --survey-seams --ekf で使用し、代表走行134走査の採用面を計算コアと照合。距離補正不一致も拒否。6乱数の接地・時間伸縮ログ、左右・2位相・0/0.5秒欠測・ジグ摂動の384条件、1 ms刻み配送50/100 msで全384条件が半径20 mm以内・最悪15.522 mm。既存の直壁公称地図は同一条件304/384・24.692 mm。tools/odom 26件・nav2 24件テスト合格。生成物は tmp/turn-station-map/。静止・走行とも合成で実機精度は未確認。次は測量点間の未検出の局所的な壁の変形が、独立地点照合と走行の両方にどう現れるかを確認する。

### 2026-11-30　測量点の間に局所的な15 mmの曲がりがある通路

22 m通路で、5.5〜11 mの間だけ両側壁と付属形状が横にずれ、8.25 mで＋15 mmとなる三角形の変位を設定。形状から静止・走行スキャンを生成し直し、前回の保存F405、真値、走査時刻、配送系列との一致を全24ログで確認。地図作成1/11/21 mの場合、当初の独立確認5.5/8.25/16.5 mの左右最大絶対残差は2.07/13.98/0.64 mm。8.25 mの誤差が際立つ。別の5点（3.25/6.875/9.625/13.75/18.75 m）を全方式の確認専用として確保。静止測量による最大壁残差は、3点地図9.65 mm、8.25 mを追加で2.89 mm、5.5 mも追加で2.21 mm。

最大4.27 m/s相当の時間伸縮と約4.08 m/s接地ログを含む384条件／地図、走行中の半径20 mm以内／水平最大は3点で360/384・22.247 mm、8.25 m追加で384/384・17.381 mm、5.5 mも追加で384/384・16.673 mm。いずれも同じ20 Hz走査・配送50/100 ms・ジグ・遮蔽・欠測条件を1 ms刻みで評価。追加地点はこの模擬形状に関するもので、一般の推奨間隔は未確定。build_corridor_map.py のJSONに測量区間ごとの独立確認点数、観測最大残差の壁側と位置、確認の空白区間を追加。tools/odom 27件のテストが合格。CPUのみ、実測走行未確認。ログは tmp/local-wall/。次は片側だけが変形する場合と、確認点で局所変形を見落とす場合を比較する。

### 2026-11-30　片側壁だけが曲がり、独立確認点が変形区間を外す場合

22 m通路の低座標側だけを5.5〜11 mで変形（8.25 mで内向き15 mm）。高座標側の壁と付属形状は公称位置。全24走行のF405・真値・走査終端・配送系列を元ログと照合。初期の地図測量1/11/21 m、確認3.25/13.75/18.75 mでは左右の最大絶対残差は2.214 mmだが、地図照合EKFの半径20 mm以内は363/384・最大22.247 mm。この確認配置の最長空白は長手3.247〜10.995 m。中点付近7.125 mで新たに測量すると低側−9.951 mm、高側＋0.256 mm、地図幅−測量幅＋10.207 mm。ここだけを地図に加えると384/384・最大16.662 mm。変形の始点と頂点を測量した5点地図は左右独立で384/384・16.673 mm、同じ測量の中心だけ反映して幅を公称に固定すると384/384・18.132 mm。地図作成に使わなかった5地点での最大壁残差はこの2方式で2.214/5.277 mm。接地約4.08 m/sと時間伸縮約4.27 m/s、20 Hz・2位相・欠測・ジグ・6乱数を含む。中点の効果は今回の変形に対する実測で、任意の局所変形の検出保証ではない。

build_corridor_map.py の確認点JSONに幅と中心の符号付き残差を追加、tools/odomテスト27件合格。結果 tmp/one-wall/。実機精度未確認。次は競技場寸法の走行で独立測量誤差と実際に利用する木材面の対応を調べる。

### 2026-11-30　競技場レーンで測量すべき材の優先順位を独立条件で検証

保存済みの大会コース20 Hz走査（赤青・前後左右・接地/時間伸縮）で、5材をすべて照合候補に保ち、個別に地図のみ測量前の配置へ戻して比較した。初回128条件（乱数939、測量地図0）で全材測量は超過0・最悪17.852 mm。赤側呼称でBay2_Westだけを戻すと33件、Bay1_Westで31件、外周Westで4件、South/Northで各0件が20 mm超。青側は180度対称。これらの超過ではすべて該当材をピークまでに照合していた。赤側の測量前の面端法線偏差は各Bay約24 mm、West約11 mm、South/North各5 mm。同じ量での感度も別途検証し、全材測量後の1材に法線方向±8 mmの一定並進を追加すると、Bay1_Westの最悪21.868、South 20.931、West 20.232、Bay2_West 18.312、North 17.852 mm。優先度は材自体の感度と設置誤差の両方に依存する。

初回で優先したBay2_West・Bay1_West・West（青側Bay2_East・Bay3_East・East）を、別の走査乱数2201/5743と別の6地点測量地図3/7、初期ずれ4種・位相2種・欠測0/0.5秒で固定検証。各512条件。未測量377/512以内・最大33.055 mm、Bay2/Bay1のみ506/512・22.896 mm、外周を加えた3材は512/512・19.460 mm、全5材も512/512・19.460 mm。すべて地図の測量対象を変えた比較で、未測量材の照合も継続。1 ms刻み真値評価。元の全材採点を個別に再現。CPUのみ、実機の設置偏差・位置真値未確認。結果 tmp/field-priority/。

### 2026-11-30　大会3材測量で残る前進ピークとF405欠測復帰の採点

既出512条件のピークを各条件で再現。最悪19.4599 mmは赤前進・接地・発進821 ms、LiDAR欠測あり／なしで同値。ピークまでに採用したのはWestが13走査のみで、Y法線材は0。最新F405は780 ms取得・800 ms受信、照会時は41 ms齢。地図XY誤差［+2.018,−19.355］mmのうち、その41 msの予測と実際の移動との差は［+0.292,−4.461］mm（照会時に有効な地図変換を固定）。未観測Yの誤差の大半は外挿以前から残っている。

走査・照合・地図は固定し、現行の受信済み姿勢履歴外挿と、F405速度のみ、速度＋直前の受信速度差からの等加速度（間隔31 ms超では加速度ゼロ）、速度と現行の半々を比較。既出群512条件の半径20 mm超過／最大は順に0/19.460、24/29.709、0/19.014、4/20.615 mm。別乱数・別測量地図128条件では0/17.852、12/26.558、0/18.078、0/19.942 mm。速度＋加速度は一貫した改善にはならず、通常推定に採用しない。

比較時に独立基準採点の履歴が欠測復帰をまたいでいた差異を確認。score_reference.py の基準時刻採点を50 ms超で履歴切断、単一フレームは有効body twistがあれば共通の等速旋回式、なければ姿勢保持、100 ms超は推定対象外に修正。prepare_route_capture.py は速度3成分が有効なフレームの車体速度をNPZへ保存。ROS CDR＋模擬CAN経由で286走査・2861フレームの単位、速度倍率、無効行を確認。姿勢のみの従来CDRの5720点採点JSON一致。nav2 25件、localization 13件、odom 27件のテスト合格。CPUのみ、実機未確認。結果 tmp/field-predict/。

### 2026-11-30　大会発進ジグのY位置・方位を独立に変え、設置ずれから走査を再生成

優先3材の測量地図、赤青前進、接地/4.27 m/s相当、測距・配送3乱数と測量地図0/3/7、20 Hzの2位相、欠測0/0.5秒で発進時の推定Yを0/±5/±10 mm、方位を0/±0.1/±0.3度に振り、全1200条件を1 ms刻みで評価。公称の真の出発姿勢でY初期誤差0のとき方位0→±0.3度で水平最悪14.764→15.197 mm、方位0のときY誤差0→±10 mmで14.764→19.434 mm。地図Y法線材の初回補正が利用できたのは接地の前進で1.575–1.600秒、時間伸縮で0.850–0.875秒（欠測あり1.575–1.600秒）。全4走行方向・初期位置半径5 mmの8方向×方位±0.1度（推定種のみ変更）も3072/3072・水平最悪15.570 mm。

さらに実際の出発姿勢を地図Y±5 mm・方位±0.1度またはY±10 mm・方位±0.3度の全符号組合せだけ動かし、CAD開口・球・入射角制限を含む走査と真値を再生成して公称ジグ姿勢から推定。F405相対運動・配送は共通、全12件のゼロずれ対照で元の走査列と一致。前進は各192/192条件が20 mm以内で最大15.475/19.543 mm。後者の最悪は青側接地821 msで初Y補正1575 ms。青側左横4.27 m/s相当でも機体を地図X/Yの4軸方向±5 mm、方位±0.1度ずらした64/64条件で最大13.769 mm。接地挙動は保存ログを剛体変換したもので、実際の置き直しによる滑りの変化は未検証。

check_jig_heading.py の各設置に目標からの符号付き平均地図XY偏差（mm）を追加。既存の合成512設置で半径判定を照合、odomテスト27件合格。再生結果 tmp/field-jig-axis/ と tmp/field-jig-side/。実機ジグの位置・方位精度および実走精度は未確認。

### 2026-11-30　独立した外部A/Bマーカーから走行中の車体中心を採点

route_timber.py --reference-csv と --reference-pair-xy AX AY BX BY で、同時刻の外部A/B点のみから車体中心を復元し、推定した中心と比較できる。ジグ判定と車体中心幾何・不確かさ計算を共通化。--reference-bounds の点位置上限・同期上限・中心速度上限に --pair-setup-bounds の中点取付/地図登録上限・軸角度上限を組み合わせる。点の誤差から方位とオフセットの不確かさも伝播。片側のみは計数して基準から除外し、同時刻重複・有界評価での基線長不整合を検出する。既存単一マーカーの模擬大会CDR 5720点の採点JSONと完全一致。半径0.5 mの単一マーカーに3度の姿勢誤差を打ち消す並進を与えた回帰試験では、そのマーカー誤差0に対し車体中心26.18 mmを検出。

保存4.27 m/s相当赤前進ログ（実際の初期配置Y+5 mm、方位+0.1度、0.5秒走査欠測）から200 Hz模擬外部トラックを作り、実コマンドで採点。各マーカーに独立半径0.5 mm以内の雑音、2時刻で片側欠落、車体中心の判定339点。真値中心トラックで最大14.736 mm、外部2点からは14.839 mm。校正済み基線0.5 m、中点車体座標(0.18,−0.12) m、取付/登録上限0.4 mm・軸上限0.02度で位置上限1.408 mm。中心速度上限4.3 m/s・時計誤差上限0.5 msなら採点点の最大誤差上限18.397 mm、1 msなら20.547 mmで未確定。時計誤差は仮定を変えた評価で実機計測ではない。nav2 27件、odom 27件合格。使い方 tools/odom/README.md、再現 tmp/paired-track/。実機の独立位置トラックは未取得。

### 2026-11-30　外部基準の時計同期を含む高速走行の採点

外部トラッカーの共通イベントをホスト単調時計の上下限で記録し、両時計の相対レート上限から各露光時刻を換算する処理を追加。赤前進4.27 m/s相当、ジグY+5 mm・方位+0.1度、LiDAR欠測0.5秒の保存再生に模擬外部時計を適用。レート上限100 ppm、追加時刻誤差ゼロ、中心速度上限4.3 m/s、前節と同じマーカー・取付誤差を仮定。0.4秒間隔で幅0.4 msの同期イベント5回なら時計換算上限0.167 ms、339点の水平最大14.768 mm、上限16.893 mm。開始時1回なら338点・上限17.844 mm。5回でも幅3 msなら338点・最大14.843 mm、上限20.602 mmで合否未確定。旧ホスト時刻CSVの採点JSON一致、odom 30件・nav2 27件合格。再現 tmp/marker-clock/demo.py。次は採点点間・欠測区間を含めた上限の評価。実機の露光・同期イベント・独立位置基準は未取得。

### 2026-11-30　高速再生の採点点間を含む車体中心誤差

前節の赤前進4.27 m/s相当・LiDAR欠測0.5秒で、200 Hzの真値採点を1 msずつ5位相にずらすと最大14.720–14.753 mm。F405受信・走査補正切替の直前直後を追加して50 µs間隔で採点した全34,473点の最大14.762 mmは発進約1.618秒。受信区間全体1.700秒に予測失効なし。1 ms真値間の位置を線形補間するモデルでは、真値速度最大4.274 m/s。中心予測の区間内速度上限は、F405位置差分の最大速度Vと最小・最大時刻差から保守的に72.605 m/s以下（単一フレームの有効twistも包含）。補正・受信で区間を切って同じ区間の採点位置から50.001 µs以内の移動を両側に見込み、連続時間の最大水平誤差上限18.606 mm。tmp/subsample-peak/check.py で再現。真値の補間方法に条件付き、実機や他経路への上限ではない。次は旋回や横移動で同じ切替時刻評価を行う。

### 2026-11-30　青側左横移動の補正切替・受信直前を含む連続時間上限

保存した青側左横の時間伸縮走行で、XYの4方向に5 mm・方位±0.1度の8設置と公称設置、2乱数、20 Hz走査2位相、0/0.5秒欠測の全72条件を照合。優先壁3材は青側に鏡映。1 ms真値を線形補間し、F405受信・地図補正の切替刻みで古い状態の左極限と新しい状態の両方を評価。区間内は中心予測の加速度上限A（定加速度の速度差分または等速旋回の速さ×角速度）から、端点を結ぶ直線との差 AΔt²/8 を加算。全条件の既存1 ms誤差と一致。最大は刻み上13.769 mm、切替直前込み13.789 mm、連続上限13.843 mm。0.5秒欠測あり群の上限13.139 mm。真値の水平最高速は4.208 m/sで幾何上限4.27に未達。tmp/field-jig-side/continuous.py、continuous.json に記録。次は横移動の不足速度域および旋回を個別確認。実走は未検証。

### 2026-11-30　横移動4.27 m/s域を含む観測欠測の検証

前回の2.0秒窓は速度ピークより早く終了していた。同じ生エンコーダ由来の時間伸縮ログ・F405ネイティブ出力を使用し、真値・予測・走査・使用可否・配送時刻が旧窓と全18ファイルで完全一致することを確認して、2.4秒まで走査を生成。1 ms真値差分の最高4.27435 m/s、4.27 m/s以上は合計64 ms。青左横9設置×2乱数×2走査位相×欠測なし/早期0.8–1.3 s/後期1.9–2.4 sの108条件で、線形補間真値・受信補正直前直後を含む走行全区間の最大水平誤差上限13.843 mm。4.27 m/s以上の区間だけの上限は欠測なし10.762 mm、早期欠測8.354 mm、後期欠測11.620 mm。欠測指定は走査終了時刻基準。時間伸縮した同一走行で、実機接地・最高速の持続・高速旋回を実証するものではない。再現 tmp/lateral-envelope/。

### 2026-11-30　並進4.27 m/s以上で旋回角速度が最大になる時刻に欠測を重ねた試験

22×5 mの模擬通路で壁に10 mmの曲がりと測量誤差を含む左右旋回の時間伸縮ログを使用。1 ms真値差分で並進4.27 m/s以上だったのは左202 ms、右312 ms（合計）。この速度域で絶対角速度が最大となる左3.599秒（28.97度/s）・右3.720秒（38.79度/s）を中心に、走査終了時刻で幅0.5秒の欠測を設定。左右・測距配送2乱数・測量地図2種・20 Hzの2位相・位置半径5 mmと方位±0.1度・欠測有無で128条件、各条件は50/100 msの補正遅延のうち最大を使用。全走行の1 ms採点最大17.010 mm以下。4.27 m/s以上の区間終端で欠測なし/ありの最大は左13.975/16.288 mm、右11.426/11.856 mm。結果 tmp/turn-high-window/result.json。各輪の実現可能速度および実機での滑りは未検証。次は旋回時の各駆動輪速度と速度飽和を照合する。

### 2026-11-30　旋回ログの各駆動輪速度と接地シムでの採点

現行USDの操舵軸3点をベース原点・LiDAR前方座標に変換し、各時刻の真値姿勢で各軸の地上位置を求め、1 ms差分から無滑走時に必要な輪速を算出。φ68 mm・1200 rpmの幾何上限と比較した。時間伸縮で4.27 m/s以上の左202 ms／右312 ms中、全輪上限以内は左5 ms／右2 ms。前節の欠測中心では第3輪が左4.368、右4.402 m/s必要で、同じ曲率のまま全速度を一様に下げた瞬時中心上限は左4.177／右4.145 m/s。時間伸縮前の接地ログは中心最高4.078/4.079 m/s、各輪の必要速度は全区間上限内、全輪最大4.242/4.236 m/s。接地ログの並進4.0 m/s以上で最大角速度の時刻（左44.85/右44.09度/s）に0.5秒の走査欠測を重ね、前節と同じ128条件・1 ms刻みで再採点。全条件の最大15.437 mm以下、欠測あり群は左13.471、右15.230 mm以下。輪速は幾何学的要求値でモータ回転数や実機の滑りは未測定。再現 tmp/turn-high-window/wheels.py、actual.py。次は旋回中の各輪速度を制限した最高速域の評価。

### 2026-11-30　各輪の幾何上限に合わせて区間別に時間伸縮した左右旋回

1 ms真値の並進・方位を区分線形とし、現行USDの3操舵軸ごとの要求速度を角速度ベクトルの区間内変化込みで抑えるよう元の高速ログを局所的に減速。再サンプル後の各区間でも全3輪上限4.272467 m/s以下を検算。元の輪エンコーダ累積カウントの終点一致を検証し、時間換算したジャイロの区間角を使いネイティブF405出力と球を含む曲がり壁通路の走査を再生成。左/右で走行時間は約71/69 ms増加、中心最高4.27141/4.27161 m/s。4.27以上は左13 ms/右8 ms、4.0以上は左3.448秒/右3.379秒。20 Hz、2乱数・2測量地図・2位相・4発進ずれで、欠測なしと、4.0または4.27以上で最大角速度の時刻を中心とする0.5秒欠測の計192条件（重複する欠測なしを1回と計数）。50/100 msの補正遅延を両方評価、全走行1 ms刻み最大14.971 mm。4.0以上で欠測中心の左4.066 m/s・45.24度/s、右4.069 m/s・44.55度/s。4.27以上での欠測試験の同速度域最大左11.475/右9.687 mm。輪速は平面幾何モデル、電流・操舵速度・荷重下の滑りの再現や実機達成は未検証。tmp/turn-wheel-limited/ に再現用スクリプト・結果を保存。

### 2026-11-30　高速旋回中の単一計測輪カウント減少に対する感度

前節の欠測あり最悪条件（右旋回・測距配送乱数2201・survey0・位相0・発進X−5 mm/方位+0.1度）に固定。2.308–2.808秒の500 msだけF405入力の1チャンネルの符号付きカウントを0.5/1/2%縮小、累積を整数丸め。真値とジャイロは共通、ネイティブF405を再実行しオドメトリ依存の走査歪み補正も再生成。中心は約4.07 m/s・44.55度/s。20 HzのLiDARを同区間で欠測させ、1 ms採点の全走行最大水平誤差（0.5/1/2%順）は入力1で19.556/26.066/41.731 mm、入力2で16.708/18.655/22.637 mm、入力3で16.776/19.048/23.101 mm。0%対照は前節の14.970 mmと一致。欠測なしでも入力1の1%で24.770 mm。入力1のカウント感度が高い当該姿勢・走路で、実際の滑り率・発生頻度は未測定。次はジャイロと三輪の整合残差で検知可能か確認。再現 tmp/turn-slip/。

### 2026-11-30　横計測輪J4の滑りは輪ヨー対ジャイロの診断から観測できない

前節の全10入力（0%対照＋各輪0.5/1/2%）を現行odometry.cとodom_quality.cのネイティブ実装へ再入力。ジャイロは20 msごと、走行前に静止100サンプルでゼロバイアス取得、加速度ノルム二乗1・故障なしを仮定。LiDAR欠測2.308–2.808秒と滑りは共通。50/100 ms補正遅延の早い方の20 mm初回超過と判定フラグを比較。J4（横輪、入力1）は1%で滑り開始335 ms後、2%で178 ms後に超過、どちらも警告なし。対照との残差差は全窓でゼロ。輪ヨー=(右−左)/160 mmにJ4が入らないため、しきい値調整でJ4単独の誤差を検出することはできない。J5/J6の2%は各470/457 ms後に超過、J5は警告なし、J6は開始212 ms後に警告（超過の245 ms前）。現在の警告フラグ単独による20 mm保証は不可。再現 tmp/turn-slip-quality/。次はJ4並進と独立な横方向観測の可用性を点検する。試験はCPUのみ・実機未検証。

### 2026-11-30　J4滑り時の横方向壁観測とEKFの横方向プロセス雑音

右旋回の前節J4条件で、採用壁法線と推定車体横軸の内積絶対値、走査終了時刻、補正利用可能時刻を照合。100 ms補正遅延・1%カウント減少・0.5秒欠測の初回20 mm超過は2643 ms。投影0.5以上の直近観測は2300 ms、投影0.638、その後のJ4計測距離1.022 m。投影0.8以上はその時点まで利用なし。欠測なしでも2814 msに超過、投影0.8以上の直近観測は2650 ms（0.818）、その後のJ4距離0.487 m。単一法線の投影だけでは横成分を並進・方位から分離できず、観測以後の距離だけでも残存誤差を捉えきれない。

参考としてJ4移動量相当に比例した車体横方向プロセス分散をEKFに追加する案を、同じ入力・0/0.5/1/2%外乱で比較。追加標準偏差係数0.005 m/√mでも、滑りなし・欠測なしの最大14.905→20.35 mm、1%滑り・欠測なし24.770→27.54 mm。0.01/0.02でも悪化し通常推定への採用は見送り。再現 tmp/turn-slip-wall/。次は複数時刻の独立した法線方向と方位の情報から、横成分の拘束を評価する。実機は未検証。

### 2026-11-30　旋回時の壁観測で区別できる位置・方位成分

前節のJ4入力を再生し、EKFが実際に採用した距離・方位の各線形観測行を、利用可能時刻までに限って同一座標のXY・方位へ移送。1%滑り、100 ms補正遅延、欠測なしで初回20 mm超過（2814 ms）前の250/500/1000 msには2/7/17走査があり、採用面はすべてwall2/face。位置・方位3自由度に対する観測行列のランクはどれも2で、壁に沿う並進が残った。滑り開始・終了を既知とした1%損失の線形予測信号から初期XY・方位に吸収可能な成分を除くと、独立観測雑音を仮定した重み付きノルムは0.266/1.073/2.019。検出確率や実機の信頼区間ではない。欠測ありの初回超過（2643 ms）では各窓0/4/14走査、滑り発生後の観測なし。短い壁面を位置だけに使う既存オプションでも、この右旋回で採用面・最大誤差は全8組同じ。次は独立した法線がセンサーから見える経路・方向を選べるか検証する。再現 tmp/turn-slip-rank/、CPUのみ。

### 2026-11-30　同じ高速右旋回を模擬通路内の4配置で再走査

元の開始位置・方位から（地図X m,Y m,角度）=(0,+0.2,0°)/(0,−0.2,+2°)/(0,−0.4,+4°)/(+0.65,−0.4,+4°)へ配置変更。モデル上の壁と機体中心軌跡との1 ms最小距離は順に0.548/0.661/0.730/0.708 m。機体全体の3D衝突は未判定。曲がり壁・直交リブ・球の走査を再生成し、同じJ4カウント減少0/1%、2測距配送乱数、補正遅延50/100 ms、欠測0/0.5秒で全64条件を採点。滑りなし全条件最大15.21 mm。滑り1%では、各条件の初回20 mm超過（超過なしはピーク）前の1秒の採用面が全て同一長壁で、位置・方位の行列ランクは2。最終配置は欠測なしの最大が16.61–24.96 mmと乱数・遅延依存、欠測あり24.47–25.51 mm。4配置すべてで滑り＋欠測時は20 mmを超過。前回の仮説に対して配置変更だけでは別向きの面を採用できず。次は直交リブが走査のどの段階（視野・入射角・点数・面の長さ）で消えるかを特定する。再現 tmp/turn-placement/。

### 2026-11-30　通路の直交リブが位置補正に残らない理由

右旋回4配置・乱数2201・J4の1%減少で、2.300–2.750秒に終了した各10走査をビーム単位で追跡。15度入射上限の既存走査は全4配置で保存済みの歪み補償レンジ列と完全一致。4 m以内の直交リブへの理想ヒットは1配置当たり2955–3146本、機体視野内1849–1991本、入射15度以内184–314本、遠距離欠測・測距条件後36–100本。点を同一面ごとに照合すると、外れ値除去前に12本・幅0.25 mを満たしたのは全40走査中2走査、最終採用0。既存マッチャの入射制限30度は固定して、センサーモデルの有効入射角だけ30度までとした反実仮想では、直交面を40走査中14走査で採用。全走行1 ms刻み・50/100 ms遅延の水平最大は欠測なし各配置11.025–12.398 mm、0.5秒欠測あり18.342–19.936 mm。変更は長壁の斜入射点にも効くため、改善分を直交面だけに帰属できない。現物の材・高さ・距離で15–30度の戻り率と測距誤差は未計測。通常設定変更なし。再現 tmp/rib-loss/。次は直交リブだけの寄与を分離し、複数乱数で再評価する。

### 2026-11-30　直交リブと長壁の有効入射範囲を個別に変更

右旋回の発進変更(+0.65,−0.4 m,+4度)、J4カウント1%減少0.5秒、測距配送乱数2201/5743/8111、補正遅延50/100 msで因子比較。端壁は15度に固定。対照の保存レンジ再現一致。LiDAR全欠測なしの6条件で水平最大誤差／20 mm以内件数は、全15度25.908 mm・2/6、直交リブのみ30度16.191 mm以下・6/6、長壁のみ30度23.975 mm・2/6、両方30度14.783 mm・6/6。0.5秒欠測ありでは順に28.621 mm・0/6、22.674 mm・2/6、26.976 mm・0/6、23.928 mm・2/6（丸め）。端壁の角度固定が前節の全材30度と異なる。J4誤差注入は0.5秒に固定し、旋回角速度最大時刻を中心に走査を無効化する窓だけ縮小。直交リブのみ30度で100/250/350 msの各最大16.191/18.204/21.144 mm以下、両方30度で14.783/18.134/22.924 mm以下。全20 mm以内はどちらも250 msまでの試験点。連続的な安全時間ではなく同一経路・同一配置のシム結果。再現 tmp/rib-factor/。次は実測した木枠の角度・距離別反射率と偏りをこの試験に反映する。

### 2026-11-30　静止木枠の反射率と測距偏りを斜距離×入射角で集計

tools/odom/measure_wall_returns.py に --range-edges-m を追加。距離と角度の各セルにビーム数・有効反射数・欠測率・斜距離の平均誤差/標準偏差を出力。測量距離と面法線から計算した予測斜距離で分類するため、欠測や測距偏りで分母・セルが移動しない。未観測セルと全欠測を区別し、従来の入射角別出力を維持。距離境界上、欠測、非有限境界・既存出力一致を含むodom 31件合格。使い方 tools/odom/README.md。現機のLiDAR高さで材・距離・面方位が独立に分かる静止木枠収録を今回の作業で特定できず、実測に基づく15〜30度の有効化や実機精度は未判定。

### 2026-11-30　直交面の15–30度の反射で、ビーム単位・走査単位欠測と測距偏りを比較

前節のJ4 1%滑り、同じ高速右旋回・3乱数・2補正遅延で、既存の距離依存欠測に加えて直交リブの15–30度帯だけを退化。対照3走査列の完全一致を確認。LiDAR全体を250 ms欠測させた条件で、追加劣化なし6/6・最大18.204 mm、各ビーム独立に確率0.5で追加廃棄6/6・17.699 mm、同じ確率で走査ごとに同帯域を一括廃棄4/6・21.548 mm。帯域だけ+10 mmの系統偏りでは2/6・24.577 mm（全体欠測なしでも4/6・22.316 mm）、−10 mmは6/6・16.190 mm。ビーム廃棄と+10 mmの併用は2/6・23.548 mm。誤差の符号効果は同一配置での結果。実測なしに有効角を拡大しない。tmp/rib-return/run.py に再現条件。静止収録ツールの距離×角度セルに全反射欠落走査数と最長連続回数を追加し、欠測率が等しく時間構造が異なる合成入力で検証。odom 32件合格。実機で同帯域の符号付き偏り・欠測連続性と走行中の独立位置基準を確認する作業が残る。

### 2026-11-30　推定姿勢と測量地図で対象ビームを選んだ入射角別測距補正

走行の真値を参照せず、走査終了姿勢の予測と測量地図でレイが最初に当たる面・入射角を算出。直交リブの法線から15–30度に対応したビームだけ、歪み補償済み測距から既知の模擬バイアスを減じて照合。前節の全5プロファイルでゼロ補正時に旧採点JSONと完全一致。J4 1%・0.5秒滑り、250 ms全走査欠測、3乱数・2遅延の全走行1 ms採点。survey0/位相0、+10 mmで補正0/+7/+10/+13 mmの最大24.577/19.851/18.107/16.853 mm、−10 mmで−13 mm補正は最大20.186 mm（4/6以内）。校正値を変えず別測量地図survey1/位相25 msで+10 mm補正時19.227 mm（6/6、補正前22.994で0/6）。同条件で対象ビームを50%追加廃棄すると+10 mmを正しく補正しても最大20.300 mm・4/6。追加廃棄なしの両符号で正しい補正は両地図・位相とも6/6だが、特定走路・既知の模擬偏りであり実測・標準設定変更はなし。再現 tmp/rib-calibrated/run.py と heldout.py。次は少数反射＋欠測条件の超過位置・採用面を診断する。

### 2026-11-30　残る20.30 mm超過は走査補正の処理時間を縮めても解消しない

survey1/位相25 ms、斜入射リブの追加50%欠測、J4 1%滑りと250 ms全走査欠測で20.300 mmだった乱数8111を追跡。発進後2806–2808 msの3採点点が超過。最後の受信F405取得時刻2770 ms・受信2785 msで、2808 msの外挿年齢38 ms。2809 msに取得2790 msの新F405が届き18.202 mmに低下、その時刻の新しい壁補正はゼロ。20 Hzのまま処理遅延0/25/50/75/100 msで評価しても3乱数最大20.300 mm。取得時刻2710/2730 msのF405欠落のため、2700/2725/2750 msの走査は歪み補償に必要な履歴が不足した。

同じ保存済み走査で20 Hz位相0と40 Hz全位相を再生。+10 mm偏りを正しく補正し半数ビーム欠測のとき全体最大19.090/18.568 mm、−10 mmなら19.577/18.839 mm。追加欠測・偏りなしでは40 Hzで19.691 mm（20 Hz位相25は19.124 mm）。別にF405の選択周期20–24→10–12 msへ変更し、各バーストの欠落取得窓を保ち、同じ5–15 msの配送分布で位置・走査を再生成。+10 mm・半数欠測で3乱数最大は20 Hz位相25で20.492 mm・40 Hzで20.549 mm。F405周期のみの改変では保証できず、本番周期は変更しない。CPU再生 tmp/rib-recovery/。実機取得・配送の実測、独立位置真値は未取得。

### 2026-11-30　F405欠測復帰の2フレーム目だけ車体速度でXYを外挿

50 ms超の取得欠測後、姿勢履歴が2点だけのときに位置差分の平均速度で外挿すると、加減速・旋回中の古い速度が残る。最新の有効な車体速度・角速度を使う等速旋回のXY予測に変更。方位外挿は従来の姿勢差分、速度がない場合は位置も従来通り。起動時と復帰3点目以降は従来の予測。オンラインLocalizerと独立基準採点score_reference.pyの両方に適用。通常／高速取得×3乱数で全時刻のオンラインXYが評価予測と一致。localization 14、nav2 27、odom 32テスト合格。

旋回・直交面の半数欠測＋10 mm偏り補正・通常の取得周期で3乱数×走査周期位相3種×欠測有無×補正遅延50/100 msの36条件、超過2→0、全体最大20.300→19.144 mm。追加反射劣化なしの36条件は19.691→18.349 mm。一方高速取得の別配送列は超過14/36・最大21.799 mmで変化なし。大会前後左右の接地・時間伸縮・測量誤差・ジグずれを含む従来640条件でも全条件ピークの悪化なし（1 µm差基準）、群別最大17.852→17.418 mm、19.460→18.493 mm。実機未確認。tmp/two-frame/ に比較と照合。次は高速取得で残る超過の時間帯を調べる。

### 2026-11-30　高速配送列の超過を取得時点と取得後の運動予測に分解

前節の高速取得36条件の超過14件はピーク2時刻に集中。現在の地図補正をそろえ、取得時点の位置誤差と外挿した変位の誤差をベクトル分解。2754 msの最大21.799 mmは取得2680 ms（外挿74 ms）時点10.622 mm・変位誤差11.321 mm。4282 msの20.760 mmは取得4190 ms（外挿92 ms）時点8.517 mm・変位誤差15.150 mm。各ベクトル和のノルムが総誤差と一致。受信が古くなる25/35/45 ms以後だけF405車体速度で等速旋回予測を続けると、高速配送列は全36条件以内・最大19.118 mm。しかし大会フィールド独立128条件でそれぞれ12/8/8件、512条件で24/16/16件が20 mm超過（45 ms切替でも両群最大20.861/23.222 mm）。一律切替を通常実装に採用しない。現行の大会フィールド640条件全数が以内、両群最大17.418/18.493 mm。tmp/aged-frame/。実機目標は未確認。
自己位置推定の区切り。大会フィールド640条件最大18.493 mm、高速配送で最大21.799 mm。再開点は上記高速配送列の外挿誤差。ローカル保存先 /home/posaka/localization-checkpoints/f405-lidar-20261130-rcxJq9.tar

## 2026-11-30 夜間のF405直進性比較を6時間に拡張

- 12月1日0時〜6時JSTの一回予約をUbuntuのユーザーsystemdへ登録し、タイマー待機を確認。前回と同じ足回りモデルで4速度×前後×4摩擦×3初期舵角を1ブロックとし、F405模擬ジャイロ50/100 Hzと標準/候補ステアの4設定を同じ乱数で比較する。次ブロックは別seed。
- 実行は simulation/isaac_sim/overnight_straight_trials.py、保存先は tmp/straight-f405-20261201-night/。走行波形を圧縮して4走単位でSQLiteに保存し、方向・回転数別summary.jsonを更新する。予備8走＋再開4走で全12波形と比較組を照合。本試行の実績は翌朝の集計待ち。

## 2026-11-30 夜間F405試験の定時監視と引き継ぎ

12月1日0:05〜6:05 JSTの毎時、別のユーザーsystemdタイマーが simulation/isaac_sim/overnight_review.py で集計を読み、試験出力の monitor.jsonl に状態・走数・前回差分を追記する。API利用時は前回記録と今回の集計から日本語の比較と次回確認候補を生成。試験条件は事前に定めた共通seed順を維持する。予備12走の集計で連続2回のローカル記録と差分0を確認。予約と待機は確認済み。監視サービスは任意の環境ファイル %t/dsd-f405-review.env から OPENAI_API_KEY を受け取れる。今回のセッションにキーがなく実APIは未検証。次はKeePassXCからキーを受け取った端末で監視用環境を設定し、翌朝の最終記録を確認する。

KeePassXC経由のAPI疎通確認では、Codexプロセスと実行シェルに `OPENAI_API_KEY` が見つからず、APIへの送信は0回。次はキーが引き継がれたCodexセッションで1回だけ確認する。

## 2026-11-30 Claude Tandemのローカル接続

Ubuntuのユーザー領域にtmuxを導入し、Codexに `tandem-local` を登録。Claude Codeのみを有効にし、セッション開始先をこのリポジトリ配下に限定した。Claude Code 2.1.326の入力欄とステータス行の間に入る空行をTandemが扱えるよう、ローカルの判定条件を修正。登録済みのMCP設定を使ってClaude Codeの起動、セッション一覧、`OK` の応答、試験セッション終了まで確認。判定とハーネスの既存テスト4339件合格、3件スキップ。次回のCodexセッションでは `tandem-local` を使う。既存のTandemプラグインは接続先一覧の取得で内部エラーを返しており、この作業では別のローカル接続を追加した。

2026-11-30 追記。KeePassXCのOpenAI項目でResponses APIの疎通を確認後、予備12走のsummaryをgpt-4.1-miniに送り、前進600 rpm・100 Hz候補ステアの再試験案を取得（入力1780・出力225トークン）。横ずれ4.35 cm、ピークヨー角3.07°を元集計と照合。各設定1走。夜間サービスへの認証設定は別途必要。

2026-11-30 夜間監視の認証設定を完了。ユーザーruntime内の専用EnvironmentFile（0600）を設定し、本番と同じ読み込み方式・監視スクリプトで予備12走を1回処理、API要約の保存とタイマー待機を確認。次は12月1日の本試験・最終監視記録を確認。
2026-11-30 ユーザー指定で夜間監視モデルを gpt-6.2-sol に更新。予備12走を本番の認証設定で再解析し、要約保存とタイマー待機を確認。
2026-11-30 GPT-6.2 Solの試験レビューを単独で1回実行。初回レビューとして予備3条件×4設定のピーク横ずれ・ヨー角を全12走で元集計と照合。反復候補は前進600 rpmの両周波数と後退900 rpmの50 Hz。

2026-11-30 10:35:28 JST、夜間と同条件の1時間試行を開始。最初の4設定各1走のSQLite保存を確認。11:35:28終了予定、11:05頃の中間レビューと11:37頃の最終レビューを別途systemdへ登録。試行とレビューの保存先 tmp/straight-f405-hour-20261130-103528/。次は最終記録の件数、終了状態、レビューを確認。
2026-11-30 1時間試行は期限到達。579組・2,316走、6全ブロックを保存し、11:37のSol最終レビュー成功。50 Hz前進300 rpmは候補ステアで平均ピーク横ずれ8.08→9.14 cm、ヨー2.35→4.26°。次は夜間結果で同条件を照合。

### 2026-11-30　Isaac Simの手動走行を起動

既存のキーボード操作を既定の車輪指令上限200 rpmで起動。Isaac Simのウィンドウが前面にあり、停止状態とシム速度1.00倍を確認した。DualSenseは未接続。実機操作なし。次はウィンドウでSpaceを押しながらW/A/S/DまたはQ/Eで操作できる。

### 2026-11-30　大会フィールドのキーボード手動走行

既存の手動走行に `--field red` / `--field blue` を追加し、各色のスタートゾーン中央でLiDAR正面をフィールド内側に向ける。赤側で起動し、Space＋Wで約0.28 m前進、キー解放で停止指令、Rで機体がスタートに戻ることを確認。赤側の画面を開いたまま、平床セッションは終了した。青側のGUI走行は未確認。次は赤側の画面から手動操作できる。

### 2026-11-30　大会フィールドの手動走行と自己位置推定の同時実行

`--field red --localization` で赤側を起動。PhysXのJ4/J5/J6と模擬ジャイロをF405のCコアに渡し、180°・10 Hzの瞬時LiDARで木枠を照合。画面に推定XY・方位、照合状態、シム真値との差を表示する。赤側の前進・旋回で推定値が更新され、前進後にLiDAR照合の採用を確認。スタート付近では低い重なりで照合が棄却され、F405単独にフォールバックした。共通coreの14テスト通過。赤側の画面を稼働継続し、次は任意の走路で照合採否と誤差を確認できる。

手動画面の座標指定の対応状況を確認。現在の画面は推定座標を表示し、走行指令はキーボード入力から作る。別の自動走行ベンチでは事前設定した目標で赤青の0.85 m往復を確認済み。手動画面への目標入力・開始・取消と、指定点への走行は未接続。

## 2026-11-30 夜間シムの並列数実測と定期予約

Ryzen 9 9900X・RAM 60 GiB・RTX 5070 Ti 16 GiBで、昼の単独実績2,316走/時・127 MiBを基準に、Isaac Sim / PhysXの独立プロセスを同時起動。Kit既定の90秒比較は2/4/6/8並列で64/64/48/64走。Kit各2スレッド上限の95秒比較は1/2/4/8並列で60/64/64/64走。2並列のCPU中央値9.5%、GPU中央値93%、VRAMピーク1,636 MiB、利用可能RAM最小48.3 GiB。8並列はCPU中央値36.2%、VRAMピーク4,476 MiB。各測定は起動を含み、完了した4走単位をカウント。

採用した2並列・Kit各2スレッドで4分再確認。各80走・計160走、DB 8.8 MiB。終了処理を含む245秒で2,351走/時。全設定別の合算値を独立したSQLite集計と照合し、Solレビュー成功。今夜6時間は約1.4万走・DB約0.8 GiBの見込み。単独比の差は小さい。保存先 tmp/parallel-bench/confirm/ に300 rpm前進の同一seed4走の上面リプレイも作成。Isaac Labのベクトル環境は未計測。

今夜から毎日0〜6時に本試行、0:05〜6:05に計7回の合算レビューを行うユーザーsystemdタイマー2本を有効化した。単発予約2本は無効化。各日・各ワーカーを別seed系列とし、結果は tmp/straight-f405-YYYYMMDD-night/。次は12月1日の実績で所要時間・容量を校正し、50 Hz前進300 rpmの傾向を確認する。

## 2026-11-30 Isaac LabのF405直進比較・4台ライブ表示

既存のLab専用環境（IsaacLab-6.1）で lab_straight_compare.py を実行。昼の2並列確認 worker-02/group 2（前進300 rpm、摩擦0.65、初期舵角オフセット0°）の同じUSD・制御ライブラリ・seedと指令で、Lab SimulationContext / PhysxCfg・USDクローンを使用。CPU/CUDA各々で4設定の逐次1環境と同時4環境を完走。各環境が独立の基板・方位保持・F405状態を持ち、全環境のトルクを設定して10 ms進める。各360時刻で位置・ヨー・車輪rpm・車輪目標を比較。

100 Hzのピーク横ずれ（標準/候補）は昼7.33/2.72 cm、Lab CPU単独3.13/5.76 cm、CPU4環境3.32/5.76 cm、CUDA4環境2.87/1.76 cm。この1条件ではベンチ間で順位も変化。4設定の実行区間（アプリ起動を除きシーン構築・終了処理を含む）はCPU単独順次2.38 s・並列1.70 s、CUDA単独順次12.69 s・並列6.09 s。ホスト側制御とのデータ転送を伴う試作の単発計測。原因未特定、夜間方式の移行は保留。次はシーンの接触・ソルバー設定、ワールド原点からの配置の影響を分けて検証する。

tmp/lab-f405/ に波形・CPU4台×30リンクの姿勢・CADメッシュの実時間再生動画を保存。Kit GUI試行は起動中に終了コード137、別の軽量3DビューでCPU版Labのライブ姿勢ストリームと画面表示を確認した。

## 2026-11-30 RTX 5070 TiのIsaac Lab 1〜32環境とIsaac Sim波形の照合

昼の摩擦0.65・前後×300/600/900/1200 rpmの各1 seed、50/100 Hz×標準/候補で32走。昼以降にF405ライブラリのハッシュが変わったため、現行ライブラリでIsaac Sim参照を再取得。全360時刻の前進距離・横ずれ・ヨー・車輪実測/目標rpmは昼と完全一致。Labではホスト側の独立した制御状態を維持し、全環境の状態取得・トルク送信を一括化。4環境で旧転送経路との差も全5波形でゼロ。

同じ32走を1/4/8/16/32環境で各2回（昇順・降順）計測。ウォームアップとアプリ起動を除き、シーン構築・解放を含む合算完走数/秒は順に0.39/1.68/3.18/5.72/9.29。32環境は3.515秒と3.378秒。2巡目途中に元プロセス終了、同じ設定・参照DBで完了済み区間から再開した。共有PCでの短時間測定。測定中のLabプロセスのGPUメモリは約3.5 GiB。探索範囲上限が32で、最適数・長時間速度は未確定。

各走のワールド座標を固定した場合、並列数間・反復間で全32走の全5波形の差がゼロ。32環境とSimの走行3秒のピーク横ずれ絶対差は中央値3.31 cm・最大32.75 cm。候補対標準の優劣は横ずれ9/16、ヨー6/16一致。各走を原点へ移して1台ずつ計算してもSimと同じ順位になる件数は横ずれ9/16、ヨー6/16。同じLab内でも配置を変えると波形は変わる。例：前進300 rpm・50 Hzの標準→候補のピーク横ずれはSim 3.48→25.12 cm、Lab32固定レーン36.24→3.99 cm、Lab原点7.49→4.18 cm。今夜の基準シムは引き続き予約済み。次は相対配置の差を除いた原点条件で、前進300 rpmの初期姿勢・最初の接触・速度とヨー補正の分岐を照合する。
計測・リプレイ・図は tmp/lab-gpu-sweep-143255/、Sim参照は tmp/lab-f405/reference-current/、実行入口は simulation/isaac_sim/lab_gpu_sweep.py。

## 2026-11-30 12月1日未明の直進試験をIsaac Lab GPU 32環境に予約

12月1日0〜6時JSTの既存タイマーを日付指定でLabへ切替。32レーンで摩擦をそろえ、各条件の50/100 Hz×標準/候補は同じワールド座標・同じseedで4走する。128走をまとめてSQLiteに保存し、全360点の車体・車輪波形を保持する。00:05〜06:05の毎時SolレビューはLab専用ディレクトリを参照する。12月2日からは従来の2ワーカー設定。夜間経路の72秒試運転で384走（96組）を確定し期限終了。128走時点のSolレビュー成功。起動・保存を含む短時間実績から6時間換算は約11万走。長時間の実測はこれから。

前進300 rpm・50 Hzの原点1台で接地待ち0.75秒後、制御開始前から第2ユニットのステア角がSim −89.00°、Lab GPU −91.36°。標準設定の走行中は車輪実測rpmが最初の標本で異なり、目標rpmの差は指令開始後110 msで初出。反発閾値0/0.5と外力適用頻度の2×2では全設定で順位の逆転が残った。Labのリセット後に追加する物理1ステップを除く比較でも逆転が残る。今夜のゲイン比較はLab内の探索。次に、初期接触の姿勢・関節速度をそろえた再生でピーク差への寄与を測る。比較記録 tmp/lab-cutover-144256/。

本番日付のseedによる追加試験で512走・全96条件を一巡。ホームディレクトリを起動位置として同じDBから再開し、640走・160組まで追記できた。全組の4設定が同一seed・同一レーン、640波形すべて360点×9列を復号し、SQLite整合性検査も成功した。

## 2026-11-30 パラメータ探索と並行する作業の整理

- 夜間の直進試験とレビューの次回予約が12月1日0:00・0:05 JSTであることを確認。固定配置のLab内の再現性は確認済みだが、Isaac Simとの候補順位の一致は横ずれ9/16、ヨー6/16。次は前進300 rpm・50 Hzを共通条件にして、接地待ち後の舵角・車輪速度と指令直後の波形を照合する案。
- 並行候補は、静止球のカメラ＋F405による制動中追従（04b）、大会シムの座標指定・取消への既存往復ベンチの接続、接地時の駆動・自己位置推定を照合する実機ログの準備。最初は04bを現行ゲインで小規模に試す案。今回は進捗と仕様の確認までで、試行設定・実装・実機操作の変更なし。

## 2026-11-30 仮シーケンスに入る停車姿勢の試算

- 静止球回収とキャンプ投入の部分シーケンスは実装済み。回収後に保持を引き継いでキャンプまで走行する通し試験は未接続。
- Blue08の既存開始座標から、旧停車点の周囲XY±30 mmを10 mm刻み、CAD方位±10°を5°刻みで評価。0°以外の4方位は開始位置の保守的な外接箱判定で除外。0°の49点中26点で、定方位接近、停止後のZ展開、合成RGBでの再検出、F405共有Cコアの吸着経路を確認した。停止点の中心・辺・角を5 mm刻みの幅で試し、通過幅が最大の候補のうち接近距離が最短の点は、大会USD座標の base_link (5.4957, 4.3008) m、CAD +X方位0°。接近は直線0.261 m、停止XY誤差の試験点は各軸±10 mmまで合格。選定点に停止した状態から既存の回収シーケンスを再生し、模擬保持の中心誤差0.58 mmを確認。実機や接地制動、吸着力、ターゲット球に対する吸着口以外の接触は未検証。
- キャンプ投入は仮定の原点高85 mmで現行ベンチを再実行し赤青各4球を収納。接地シムの原点高33.8 mmでは、保持球中心の最大高364.1 mm、球底331.6 mm。350 mmの縁に従来余裕5 mmを加えると23.4 mm不足し、既存の縁越し投入はXY・方位で解決できない。投入を接続する前に、搭載時の床からの車体原点高・吸着口の保持球中心・かご縁高を同じ基準で照合する。
- 再現は `tmp/sequence-entry/evaluate.py`、結果は `tmp/sequence-entry/result.json` と `legacy-camp.json`。既存の回収・投入テスト15件合格。実機操作・ファーム変更なし。

### 2026-11-30 Vortex Catcherの保持高さの再確認

接地シムの車体原点高33.8 mmでCAD順運動学を再計算。Zソフト上限+200 mmで吸着口の先端面中心は床上396.6 mm、吸着軸はほぼ真下。球半径32.5 mmだけ軸方向に離れて接する仮モデルでは球中心364.1 mm・球底331.6 mmとなる。縁350 mmまで18.4 mm、5 mmの余裕を含めると23.4 mm不足する。CAD推定の上側スイッチ作動点+201.508 mmとの差は約1.5 mm。実球が口へ入り込む量と荷重下の原点高が未測定のため、実機の投入可否は未判定。

同じ仮モデルでは床球への吸着高さがZ＝−131.6 mmになり、上限までの実効持ち上げ量は331.6 mm。Z全ストローク356 mmで床球を拾って球底を355 mmまで上げるには、拾う時のZが−156〜−155 mmの範囲にある必要がある。実球を保持してZ上限で床から球底までを直接測れば、縁越え条件を照合できる。旧投入ベンチの車体原点高85 mmは別の仮定。今回はCAD・ベンチ値のみ確認。

### 2026-11-30 保持寸法約109 mmを使ったキャッチャー断面照合

ユーザー実測の保持球底〜キャッチャー上端約109 mmを現行USDの吸着軸断面と照合。φ65 mm剛体球を軸に沿って近づけた初接触では、印刷ハウジング上端から球底まで109.94 mm、EDFの外装上端からは128.69 mm。測定値は印刷ハウジング上端と約0.94 mmで整合するため、その面を暫定基準とした。Z上限+200 mm・接地原点高33.8 mmで同面は床上461.4 mm、実測109 mmを引くと球底352.4 mm。縁350 mmに名目+2.4 mm、従来の5 mm余裕には2.6 mm不足。剛体初接触だけからは球底351.5 mm、縁に+1.5 mm。いずれも旧先端接線モデルの球底331.6 mmより高い。現行ベンチの解放球中心397 mmと5 mm縁余裕に対し、修正見積もりの球中心上限は384.9 mm。実機荷重下の床基準寸法・縁を横切る全経路は未検証、ベンチ設定は未更新。断面と再現は `tmp/sequence-entry/catcher-section.png`、`catcher_section.py`。

### 2026-11-30 キャッチャー取付をシムで3 mm上げた

- ユーザー指定により、アルミ支持部に対して樹脂ハウジングとEDFを3 mm上へ移した。URDF/Xacroの固定TF `vortex_catcher` は `r_link_3` 基準で (0.093, 0, 0.00925) m。USDの11,074表示頂点、対応する2つの衝突形状、Cプランナー用モデル、保持球座標を照合した。アルミ支持部とカメラは従来位置。現行モデルは `exports/urdf/CURRENT.json` で識別する。
- 保持寸法109 mmと接地原点高33.8 mmでは、床球を拾うZが−155.4 mm、下限側の余裕は約0.6 mm。Z上限+200 mmで球底は床上355.4 mm、縁350 mmに名目+5.4 mm。実測値の丸め・荷重・追従の影響は未計測。
- 回収ベンチの寄せ直しは、低いZで車体ガードに当たる場合にRとθの候補を追加。回収・投入の単体15件、共有Cコアのアーム経路と原点出し、原点高85 mmでの赤青各4球投入を確認。Blue08の従来の定方位接近は、新しい低Zの捕球姿勢では競技障害物を含む経路が取れなかった。方位変更を含む再計画と、接地条件の解放高さ・投入掃引の確認が次。実機の取付変更・書込みなし。

### 2026-11-30 開幕4球の停車位置探索

- 赤側を先に評価。Red10〜13を公称列へ残し、Red09/14/15が作業域外へ移動したと仮定。5°刻み、XY 20 mm刻みの323,208姿勢で、関節上限、固定車体、Cコアの回収姿勢、かご上の解放候補を照合。固定で処理候補になったのはRed10のみ。周囲の赤球をさらに除く有利な条件でXYを10 mm刻みにした1,292,832姿勢でも、Red10以外と投入点を共有する停止姿勢は得られなかった。
- 既存の片側押しの試行（36°、転がり摩擦0.001 m、seed 0）の停止後配置では、同じ20 mm格子に共通作業姿勢なし。この試行では対象列の一部も押し動かされており、両側押しの再現には使えない。回収専用・投入専用に分ければ、名目列で4球それぞれの回収姿勢候補はあった。4球分の移動経路と最短性は未検証。
- 仮定した退避配置で赤側の1球目候補を確定。大会フィールド座標で `base_link=(1.520, 2.960) m`、CAD +X方位 `75°`。据え置きで上方から視野に収め、下降・模擬保持・上昇・縁越え・解放・退避の掃引を確認し、MuJoCoでRed10の収納を確認した。両側押し後の実測配置や現物の停止余裕は未検証。再現と詳細 `tmp/four-ball-entry/`。

### 2026-11-30 赤側1球目の作業位置へ自走

- 両端の球が退避済みという仮定の大会シーンで、赤側の退出後の位置 (1.550, 2.481) m から、F405＋LiDAR推定と共有駆動制御で自走。最初のCAD方位75°目標では位置誤差4.2 mm・方位誤差2.2°となり、到着姿勢での捕球経路が通らなかった。そのため同じXYで方位80°へ変更。
- ゴール (1.520, 2.960) m・80°、停止真値 (1.5155, 2.9565) m・77.78°。位置誤差5.7 mm、方位誤差2.22°、停止後速度0.70 mm/s、シム時間12.83秒。Isaac Simを到着状態で前面に表示。
- 停止真値のXY・方位を接地高さ33.8 mmの幾何モデルに戻し、Red10の視野、回収から投入・退避までの経路、およびMuJoCoでの収納を別実行で確認。GUIでは自走・停止まで実行。4球連続収録と実機運転は未実施。再現 `tmp/four-ball-entry/autodrive.py`、結果 `autodrive-f405-80.json` と `arrival-release.json`。

### 2026-11-30 赤側4球の移動順と保持搬送の探索

- Red10を前回確認した実際の停止姿勢から投入するところを固定。残る3球の全6順序を比較した。車体のXY 30 mm・方位10°格子で、回収・解放姿勢、取得済み球の除外、車体・アーム・保持球の掃引を照合。使用した候補はRed11/12/13で37/47/27回収姿勢、61投入姿勢。Red01〜08を公称配置に残した条件ではこの候補群に全行程がつながる経路はなかった。
- 赤の脇球が作業域外という条件では Red10→Red13→Red12→Red11 が成立。1球目の停車からの並進5.83395 m、累積方位変化12.219°、空車・保持を合わせて6区間。並進を優先した別経路は5.80910 m・282.219°。並進差約25 mmで方位変更が270°少ない方を実行候補とした。後半の共通投入姿勢は (1.440, 3.870) m・CAD +X方位90°。Red13/12/11の回収姿勢はそれぞれ (0.720, 3.480)/(0.720, 3.600)/(0.720, 3.450) m・同90°。
- 選定経路の175区間を連続掃引で再照合。Red01/05は公称位置に残せる。Red02〜04、Red06〜09、Red14/15の公称位置は選定経路の掃引に掛かるため、押し後に実際にその掃引域を空けられるかが次の確認事項。MuJoCoで同じかごに4球を連続収納し、全4球が残ることを確認した。足回りは幾何軌跡、捕球は模擬保持。PhysX閉ループでの全行程走行と実機は未実施。
- `tmp/four-ball-entry/sequence_nodes.py`、`sequence_drive.py`、`sequence_replay.py`。選定軌跡 `four-ball-cleared-sides-less-turn.json`、物理試験 `four-ball-cleared-sides-less-turn-physics.json`、上面図 `four-ball-route.png`。

### 2026-11-30 物理シム統一と可視化資料の置き場

- 大会の一連動作はIsaac Sim／PhysXの同一ステージを基準にする。既存の経路とCアームの区間サンプルを使う `simulation/isaac_sim/four_ball_physx.py` を追加。保持中の球位置を拘束し、解放後は大会USDのかご・床・球をPhysXで連続計算する。
- 標準接触設定の静置対照で、機体や球の運搬を行わなくてもかごが移動。5秒時の横移動約50.6 mm。接触オフセットを2 mmにした試験では初期に約15.1 mm移動した後、2〜5秒の測定で停止。オフセット2 mm・初期静置2秒で先行案（Red10→Red13→Red12→Red11）を再生し、同じかごに4球が残った。既定モデルのかご安定性と本番接触値は未確定。今回の車体・アームは計画軌跡を再生し、閉ループ運転の通し検証は未実施。
- ユーザー指定で人が確認する画像・動画・図表・比較資料は `output/sim-review/` に集約する。索引を `AGENTS.md` のシム作業の必読項目と `docs/software/README.md` に追加。キャッチャー断面、先行経路、PhysX比較を集約済み。生データと再現コードは各作業ディレクトリに保持。

### 2026-11-30 赤側04・09・10・11の南側経路に更新

- ユーザー提案のRed04→Red09→Red10→Red11を、同じ退出位置 (1.550, 2.481) m から評価。先行案は同位置からの自走サンプル約0.493 mと後半5.834 mの合計約6.33 m。南側案では足回り2.2548 m、CAD方位の累計変更90°。比較は各案の対象外球の退避を仮定したもの。
- 最初に得た2.32 m案は縁の高さが通る一方、静置後の実際のPhysXかご中心に対するRed04の水平余裕が不足。静置したかご位置で解放点を絞り、南側の投入候補を追加して選定経路を更新。Red04は (1.530, 2.670) m・80°から回収。Red09の投入とRed10の回収・投入は (1.500, 2.970) m・90°を共有。Red11だけ西側で拾い、斜めにキャンプへ寄る。
- 選定した2.25 m案をPhysX同一ステージで再生。従来の5 mmの縁上限余裕、球の収納・速度の判定を全4回で通過し、終端でも4球がかご内に残った。接触オフセット2 mm・初期静置2秒、球保持は模擬、車体・アームは計画経路を再生。標準接触値の修正採用、押しから閉ループ走行までの連続試験、実機は未実施。経路の掃引では少なくともRed02/03/12/13/14/15の公称位置が障害になる。
- `tmp/four-ball-entry/four-ball-south-native-lane.json`、`south-native-lane-sites.json`、`four-ball-south-native-lane-physx.json` に記録。比較図は `output/sim-review/four-ball-south-comparison.png`。

### 2026-11-30 左右を先に退避し、04の外側を回り込む

- ユーザー指定の順序は、キャンプ正面の左右の障害球を床上で退避させ、Red04を残して外側を回り込み、04→09→10→11を投入する。前回の2.25 m案は退出後からだったため、今回の進入を追加した。
- 赤側は南への押し出し終了点 (0.530, 2.420) m・CAD方位90°から中央へ戻らず、Red04のX座標1.088 mをY約2.445 mで南から横切る。回収姿勢は (1.530, 2.670) m・80°。回り込みは1.113 m、04との保守的な最小離隔は約7.1 mm。退避終了から4球目投入までの足回りは計画上3.174 m。
- 簡略車体によるPhysXの押し出し試験では、評価した3条件で04・09・10・11の対象球位置が維持された。1条件の押し出し後の球配置で、搬送・回収・投入を再照合して全経路が通った。残り2条件は11の保持搬送で球が経路に残った。図は `output/sim-review/opening-around-red04.png`。
- 選定押し出しを同じPhysXステージで再実行し、球を残した状態で回り込みを開始。駆動区間ごとに観測位置と短時間の等速予測で掃引を再照合し、Red04の下降・保持・解放まで通った。解放後のRed04はかご内に入ったが、4秒の静止判定に未達。6秒の原因調査でも未達のためRed09へ進まず停止した。接触オフセット2 mm、押しは簡略キネマティック車体、後半の車体・アームは計画軌跡。前回の退避済みシーンでは同じ順の4球収納を確認済み。次は押し後のかご姿勢を基準にRed04の解放位置を再評価する。
- 再現と証跡は `tmp/four-ball-entry/around_red04.py`、`opening-push-physx.py --complete --south`、`around-red04-south.json`、`opening-native-clearance.json`、`opening-combined-physx-south-guard4s.log`、`opening-combined-physx-south.log`。

### 2026-11-30 開幕の足回りアニメーション

簡略車体のPhysX押し出し試験を再実行し、成立候補の車体と赤球15個の位置を25 Hzで記録。押し出し結果を保持した上面図に、Red04の南側回り込みと04→09→10→11の足回り計画を重ねた約32秒のMP4を `output/sim-review/opening-drive-sequence.mp4` へ保存し、可視化資料の索引に追加。押し出しと計画再生は画面上で区別。通し試験は04をかごに落とした後に停止したため、09〜11の表示は計画。再現元 `tmp/four-ball-entry/opening-push-trace-south.json`、`four-ball-around-red04-south.json`、`render_opening_drive.py`。

### 2026-11-30 退避対象を01〜03・05〜07の6球に訂正

前の動画は11の北側搬送路を空けるため、北側の押し軌道をキャンプ寄りへ延ばして08と12〜15を巻き込んでいた。ユーザー指定に合わせて、押し出しはX=0.530 mで前後に横移動させる形へ変更。簡略車体のPhysX試験で位置が変化したのはRed01/02/03/05/06/07のみ。Red04/08/09/10/11/12/13/14/15の変位は0 mmだった。

11の保持搬送を北側から南側の往路を戻る経路に変更。押し出し後の実測配置で4球分の車体・保持球・アーム掃引を確認。退避終了からの足回りは3.445 m、累積方位変化20°。別のPhysX再生で08・12〜15を残した状態から04→09→10→11の4球収納を確認。押し出しと回収を続けて行う実機・閉ループ試験は未実施。

`output/sim-review/opening-drive-sequence.mp4` を修正版へ差し替え、可視化索引の旧図を区別した。再現は `tmp/four-ball-entry/opening-push-six.py --south --record-push`、`six-south-return.py`、`render_opening_drive.py --six`。証跡は `opening-native-push-six.json`、`six-south-return-clearance.json` と `four-ball-six-south-return-physx.json`。

### 2026-11-30 開幕の差動スワーブ向け曲線経路を試算

6球の退避後から04→09→10→11を投入する経路について、各回収・投入時の車体位置・方位を固定して、区間の短絡と2次ベジェ曲線を比較した。退避後の記録配置で車体・保持球・アームの掃引を再確認し、全区間で通過した。移動距離は3.445 mから3.254 m。差は主に11番の回収・搬送で出た。

Isaac Sim機体の3輪配置と輪径から求めた並進中・旋回中の舵角変化の絶対値合計は、区間内だけで約2,198°から598°。仮の速度・加速度・舵速を使った走行時間は20.21秒から15.53秒。停車中の舵合わせとアーム動作は含めていない。曲線案の閉ループ追従は未検証。次は同じIsaac Sim機体と共通制御で、停車中の舵合わせ、走行誤差、最小離隔、4球収納を含めて比較する。

比較図は `output/sim-review/opening-drive-curve-comparison.png`。試作と集計は `tmp/four-ball-entry/drive_curves.py`、`opening-drive-curve-comparison.json`。図は `render_curve_comparison.py` で再生成できる。

### 2026-11-30 押し出し終了から04へのオンライン進入補正を試作

回収姿勢 (1.530, 2.670) m・80°と南側の曲線を事前計画から使用。開始時に車体姿勢のずれを手前18・26・34 cmのいずれかで吸収し、押し出し後の球配置で車体掃引を再照合する。経路が塞がれた場合や観測が欠落・期限切れの場合は経路を返さない。対象球の移動が試験上の5 mmを超えた場合は回収姿勢を再計画する結果を返す。

Isaac Simの押し出し記録を入力に、名目およびX +35 mm・Y −25 mm・ヨー +3°の開始姿勢から同じ回収姿勢へ接続できた。経路の前後を塞ぐ球、04の移動、古い姿勢、球の欠測も分岐を確認。全経路が通った場合のこのPCでの評価は約110〜130 ms。試作は `tmp/four-ball-entry/opening_entry.py`、結果は `opening-entry-check.json`。

次はIsaac Simの走行入口に接続し、計算中は停止、発進時に観測の鮮度を再確認し、オンライン補正した経路を押し出し直後の足回り状態から共通制御で追従する。実機向けには進路の観測で自由空間を確認できる範囲と、停止距離を含む監視範囲を検証する。

## 2026-11-30 赤側の手動走行シムを再起動

- 22:58 JST、大会フィールドの赤側を自己位置推定付き・車輪指令上限200 rpmで起動。X11で入力待ちの停止ログと、前面のシムウィンドウを確認した。起動ログは `tmp/isaac-keyboard/manual-red-launch.log`。
- ウィンドウを開いたままにした。次はSpaceを押しながらWASD／Q・Eで操作できる。

## 2026-12-01 Isaac Labの夜間直進試験が完了

- 00:00開始、06:00:02 JSTに正常終了。GPU 32環境で50,848条件・203,392走を保存し、529ブロックを完了。集計と波形DBは `tmp/straight-f405-lab-20261201-night/`。
- 50 Hzでは候補ステアが前後・4速度の全8区分で最大横ずれと最大ヨー偏差の平均を改善。前進300 rpmでは横ずれ12.11→2.48 cm、ヨー6.24→1.23°。100 Hzの後退900/1200 rpmでは平均横ずれが増加。今夜の自動レビューは起動記録なし。次は既存Isaac Simとの不一致条件を照合してから実機への採否を判断する。

2026-12-01 夜間試験・レビューの予約を初回NTP同期後に開始するようユーザーsystemdへ反映。同期済みの現セッションで両タイマーの次回12月2日00:00・00:05 JSTを確認。再起動時の実地確認とレビュー用のキー再設定は未実施。

2026-12-01 3夜計画を同期後の毎日00:00のタイマーへ接続。12月2日はSim/Lab発進状態一致と既存2並列、3日は受動3輪のF405横位置観測8条件、4日は観測判定を通過した条件の補正OFF/ON。5日の通常経路も日付振分けを検査。実シム予備走行で前進0.20 m/s・初期方位−2°の最大推定誤差0.20 mm、補正OFF/ONの真の最大横ずれ25.16/9.06 mm。発進比較は両エンジン各2設定で状態の読戻しと波形保存を確認。次は各夜の結果を照合。レビューの一時キーは未設定。

2026-12-01 レビューキーをGit外の永続設定（0600）に復元。夜間サービスで12月1日分203,392走のAPIレビューが成功し、monitor.jsonlへの保存を確認。次は予約済みの12月2日00:05の定期レビュー。

2026-12-01 20:59〜21:29 JSTの30分限定試験が期限終了。Isaac Labで16,768走をSQLiteと照合。5分・15分・終了後のレビューは2,688／8,320／16,768走の全3回でAPI成功と日本語本文を確認。履歴 tmp/review-check-20261201-205953/monitor.jsonl。次は予約済み3夜計画。

## 2026-12-01 SimSync の右壁直動比較

mini PC の評価 JSON と同じ評価器で PhysX の4ケースを登録。20 rpm・35 cm往復を再実行し基準ケースの帰着前方3.27 mmを再現。保存済み評価の表示とSFTP回収手順を handoff/simsync-straight にまとめた。次は現地ログとの照合。

- 2026-12-01 mini PC の公開鍵ログインと SimSync の SFTP 取得を確認。右壁直動の実機35 cm・20 rpm往復ログを評価し、帰着静止の前後位置は実機 −1.52 mm、基準シム +3.00 mm。次は壁形状・ゲインを現地計画にそろえて比較する。

## 2026-12-01 直動35 cmの実機照合と反転LiDAR

測量した右壁、ゲイン100、静止待ち3秒を揃え、実ログとシムを共通評価。復路終端から帰着静止まで実機は約5.6 mm、標準シムは2 mm後退し、静止時の差は−4.52 mm。低位置反転版はCAD−Yを走行前方としてセンサー前方275 mm・反転ビームを適用。標準・候補とも復路終端+4 mm、静止時+44 mm。全4走で停止後ゼロ指令・静止確認。候補適用を保留し、次は停止時の輪速・電流・接地モデルを照合する。[集計](output/sim-review/surveyed-straight-35cm.html)

### 2026-12-02 浮上3輪のID別同定と実機ログ再生

実機5走の駆動・操舵66区間を1 msの閉ループで再生。標準のログからID別の摩擦・慣性・実効遅れを合わせ、舵候補と摩擦補償450の2走を独立に照合。駆動の定常誤差0.19〜0.43 rpm、舵角RMSE 0.42〜0.61°。同じ指令で摩擦補償だけを変えた予測は全6条件で実機と同じピーク低下方向。CADの浮上PhysXでも標準・450を確認し、角度・つられ回り・発進の残差を保存。接地夜間試験は既存の設定で継続。次は同一版・同一手順の新規浮上反復で残差を検証し、床負荷は別途同定する。[照合結果](output/sim-review/float-sync-20261202.md)

### 2026-12-02 競技フィールドとオブジェクトの引継ぎ

[配布ZIP](output/handoff/Robocon2027-field-objects.zip) に初期配置の全景GLB、赤球・青球・かごの単体GLB、物理設定付きの元USDと日本語の読み込み手順を収録。ZIPを別フォルダーに展開し、Blenderで4つのGLBの読込み、球30個・かご6個の配置数とモデル寸法を確認した。次はこのZIPを後輩へ共有する。

### 2026-12-02　高速取得時のF405外挿を改善

- 10/20 ms混在時も直近5姿勢から20〜30 msの連続2区間を選び、位置差から加速度を推定する。オンラインと独立位置基準の採点は同じ関数を使用。
- 保存済み高速右旋回36条件で水平誤差最大21.799→19.118 mm、20 mm超過14→0件。通常取得の旋回3乱数と大会フィールド60ログ（125,232時刻）で従来のXY予測と一致。自己位置・球検出15件、Nav2関連27件の回帰試験通過。[結果と再現手順](output/sim-review/localization-mixed-cadence.md)
- 実機精度は未検証。次は別の高速旋回・制動走路で再現性を確認し、実機ではF405とLiDARの時刻対応、走行中の独立位置基準を取得する。

### 2026-12-02 今日の接地直動に向けた引継ぎ確認

実機運用側 9132a05、接地比較 81965c9、浮上ログ 0034da7 を照合。浮上5試行のID2状態CSVをGitから展開して読取り確認。接地試験は現地mini PCで無励磁のタグ・LiDAR受信・中央オーバーランと未コミット設定を確認するところから。現行駆動タグは前回終了時73b11c18、旧run.shはdffe3202固定。次は現地で開始判断し、停止後の計画・駆動・LiDARの対ログ・評価と実行版を試行単位で受け渡し、Sim側でID2の発進追従と方位を照合する。今回の作業は既存記録の確認まで。

### 2026-12-02　混在取得間隔の外挿を左旋回・後退制動で追加検証

- 別の左旋回・後退ログで、定時3回のF405欠測と最大減速時に1回追加する条件を作成。各走路・欠測列36条件、旧・現行とも144条件すべて20 mm以内。追加欠測時の制動区間最大は左15.733→4.495 mm、後退16.134→10.704 mm。後退の個別条件ではピークが最大0.149 mm増えた。推定器の追加調整なし。[比較表・再現手順](output/sim-review/localization-left-braking.md)
- 次は時刻を対応付けた実機F405・LiDARログに独立位置基準を重ね、高速域の誤差を照合する。今回の追加試験は既存シムログのCPU再生。

### 2026-12-02 足回りの経路生成の初期検討

開幕4球の既存曲線を基準に、固定経由点、2D A*＋方位付与、全方向の姿勢格子探索を比較候補として整理。回収可能な終端姿勢の集合と、保持状態に応じた外形・許容接触を共通入力にする案。方式の採用と比較実験は未実施。次は同じ退避後配置でRed04への外側進入とRed11保持帰還を比較し、配置ずれと閉塞も試す。

同日、現地ランナーからログ圧縮・評価までをつなぐ改良を codex/simsync-straight-session（f860046）へpushし、このUbuntuのSimSync起動先へ反映。実機のガード停止ログでGit・ローカルSFTP・ローカル取込を照合。次はmini PC現地で現行タグを確認して開始から無励磁確認まで実機検証する。

### 2026-12-02　実機に依存しない自己位置推定の欠測回帰と測距偏り評価

- ログ変換の歪み補償でF405の50 ms超の取得欠測をまたぐ走査を除外。模擬CANの60 ms空白でROS CDR 286件中1件のみ除外し、285件の入力配列・利用時刻が一致。受信時刻採点の欠測直後は古い位置差を外挿に使わず、採点対象外の時刻を理由別に集計。自己位置関連16・Nav2関連30・ROS環境のodom 33試験通過。
- 未使用乱数3種・制動欠測・左旋回／後退／J4滑りあり右旋回で測距偏りを評価。+10 mm未補正の右は30/36超過・最大28.620 mm、補正後も8/36・22.395 mm。ピークの19 ms外挿の誤差0.224 mm、2方向を採用した最後の走査は1.499秒前。短面採用と偏り帯域の低重み化では解消せず既定維持。[試験条件・全結果](output/sim-review/localization-bias-gap.md)
- 次は2方向の壁面を採用できない区間の候補面・棄却理由と地図軸ごとの誤差を追跡する。シムおよびCPUログ再生の結果。実機作業なし。
- 上記ピーク前の21走査で、X方向の位置を測る候補面は19走査で面ごとの有限反射が12本未満。3050〜3500 msの10走査は該当反射0本。Y方向は15走査で観測条件を通過。次は欠測区間の前後で得られる少数反射の時系列統合と、観測がない間の誤差・可用性の区別を同一データで評価する。

2026-12-02　差動rpm包絡付き経路生成をオフライン実装。開幕4球の8区間で固定形状・共通上限、固定形状・区間別上限、曲線形状と区間時間の最適化を比較し、最後の方式を採用。事前操舵を含み60 rpmで95.19 / 23.96 / 22.65秒、422.1 rpmで42.66 / 18.52 / 18.32秒。両条件のCAD離隔と連続セル上界、60 rpmで最大59.95 rpmを確認。閉塞時の候補棄却と純並進・旋回・混合の運動学を検査済み。次は接地ログから制動・操舵追従の制約を同定し、通路閉塞時に別の経由姿勢列を生成する。[試験条件・結果](output/sim-review/diamond-path-planning.html)

2026-12-02　経路の計算時間を開発機Ryzen 9 9900Xで計測。開幕8区間の常駐時の生成＋CAD検査＋保存は最適化で中央値0.967〜0.968秒（各条件5回）、うちCADが約0.92秒。直列の計算＋計画移動は60 rpmで固定24.91秒→最適化23.62秒、422.1 rpmで19.45秒→19.29秒。次は現地mini PCで同時負荷・観測から採用までの遅延を測る。[計測結果](output/sim-review/diamond-runtime.html)

### 2026-12-02　木枠の少数反射を2走査で結合して別乱数で評価

- 木枠ログ再生の試験オプション --pair-sparse-scans を実装。隣接する有効走査で同じ線分の端点をF405座標経由で合わせ、一度だけ法線方向に利用。移動・旋回・センサーオフセット、走査欠測、線分の取り違え防止を試験。Nav2関連32件通過、CLIの3走査で2走査目だけ採用を確認。
- 3走路×3偏り×36条件を2乱数群で比較。右旋回+10 mm・1%滑りで20 mm超過は30→20/36、追加乱数で23→13/36。後者のジグ8配置でも178→107/288。追加乱数の左旋回−10 mmは0→4/36と悪化するため既定化なし。X向き面を250 ms未観測で警告する案は追加群検出52.53%、偽陽性54.04%。[数値・再現方法](output/sim-review/localization-paired-scans.md)
- 次は左旋回で新規に超過した区間と右旋回で残る超過について、同一面の相関する距離誤差とオドメトリ誤差を分離する。実機不要の作業として継続。

### 2026-12-02　手動シムの球押し方向

- 手動シムの標準車体で低い車体箱をCAD由来の48個の凸形状へ変更。平床の直進0.35 m/s・横9位置で球の初動を旧形状と比較。次は実機で同じ当て位置の初動を照合する。[比較](output/sim-review/ball-contact-direction.html)

2026-12-02　序盤は既知経路を使用可能とする方針を記録。6球退避後の実配置でRed04外側への進入可否を判断する。次は現地mini PCで既知経路の再検査に要する時間を測る。

### 2026-12-02　同一木枠面の2走査更新と相関する距離偏りを検証

- 左の新規超過4条件の最悪時刻は1976 ms。面12の1600/1800 msの更新がそれぞれ地図Xに+4.803/+6.337 mm寄与。同じ軌跡・乱数で1550/1600 msの測距だけ偏りゼロに置換すると全体最大23.817→15.938 mm、面12のペア補正だけ除外で16.293 mm。木枠CLIの --ekf --trace に面別の観測残差・標準偏差・地図姿勢への寄与を追加。関連82試験合格。
- 入射角帯で共通の偏りを推定する候補は新規乱数・2測量地図648条件で36→6件超過、最大23.650→20.657 mm。一方、リブ列ごとに符号を交互にすると28→53/216・26.251 mmに悪化。面別の法線オフセットは交互条件25/216・23.417 mm。共分散しきい値は交互条件の超過検出26.8%、偽陽性68.1%。既定設定を維持。端部の距離段差も有効反射が少なく超過を解消しなかった。[対照試験・新規検証](output/sim-review/localization-face-bias.md)
- 次は独立した模擬静止収録から推定した面別・入射角別の補正を走行に適用し、既知偏りを直接与えた対照と比較する。残る滑り・時間誤差も評価する。

### 2026-12-02　静止収録による面別の入射角補正と、残る滑り誤差の分解

- fit_face_range_profile.py で測量した静止面のCDRから指定帯域の残差偏りを推定。route_timber.py の --face-range-profile で同じベースレンジ補正を照合し、予測した面だけ補正する。26面・134走査のCLI経由、異なるベース補正の拒否、関連84試験を確認。
- 独立模擬校正のRMS 0.741 mm、最大1.949 mm。新しい3乱数の864条件で超過64→0件。符号交互は28→0/216・24.921→18.989 mm。既存648条件は39→6件・最大20.375 mm。0/0.5/1/2%のJ4滑りで同一右旋回の最大13.837/15.045/20.281/34.878 mm。取得後の変位を真値にした診断でも2%で33.011 mmが残る。[比較・再現手順](output/sim-review/localization-static-faces.md)
- 次は1%時の外挿寄与と2%時の取得時点での大きな誤差を区別し、F405の車体速度・履歴と別観測で改善できる範囲を検証する。実機測量・走行は未実施。

2026-12-02　動的経路生成の対象を修正。対象は開幕後の実測姿勢から選択したトレンチへ進入し、フロント輸送へ渡す区間。進入可否と搭載権を候補選定に反映し、固定入口と観測したかごに対する把持開始姿勢候補を組み合わせる設計案。次は現在姿勢のずれ、第一候補の閉塞、フロントの位置ずれを含むシムで引渡し成立率と計算時間を比較する。

### 2026-12-02　駆動輪とJ4の同時収録による横滑り補正の評価

- 平床の速度試験に3駆動輪の実測舵角・回転数の任意記録を追加。通常CLIで2101点を確認。左右各7秒の別収録とF405ネイティブ再生から、5開始時刻×4減少率の全40再生をホストの比較CLIで照合した。
- 2.308秒開始・2%減少で走行全体の最大誤差は右33.5→11.2 mm、左49.1→19.7 mm。一方、1.2秒開始では右25.9→28.1 mm。標準推定への適用を保留。次は駆動輪の接地誤差と区別する地図観測・駆動フィードバック遅延と欠測を検証する。[条件と数値](output/sim-review/localization-drive-feedback.md)

### 2026-12-02　前後測定輪を基準にした斜行補正と地図照合

- 駆動輪の横／前後変位比とF405の前後変位から横滑りを推定する比較方式を追加。不規則フレーム、欠測復帰時の100 ms履歴、過去だけを使うことを検証。従来方式の40再生を再現、関連8試験成功。
- 2地図・3乱数等の主432条件で地図照合後の20 mm超過280→48件、別の注入時刻・強度の288条件では140→0件。駆動観測が毎秒200 ms欠落し20 ms遅れると加速中の2%滑りは左右とも全条件で20 mm超過。比較用に留めた。[試験表・残差分解](output/sim-review/localization-drive-map.md)
- 次は無注入の左走行でも5.645秒の取得時点に残る地図Y方向−21.76 mmを、壁面別の観測と方位更新に分解する。実機試験・設定変更は未実施。

### 2026-12-02　測距上限で偏る南壁の更新を抑制

- 左無注入の4.950秒、南壁の予測距離3.983〜4.008 mに残った14本が地図Yを−11.96 mm更新。4.950/5.000秒の2走査だけ上限付近を除くと5.500秒のY誤差は−20.59→−3.75 mm。地図照合CLIに走査ごとの有効上限と予測距離の余裕を追加した。
- 60 mm設定で主試験432条件の超過48→0、最大22.815→17.948 mm。4 m上限の2,664条件を共通実装で照合し、追加の3.5/4.5 m各192条件を再生成。関連25試験と134走査のCLIを確認。欠測群は230/432件超過、旧右旋回の6件も残る。[条件と結果](output/sim-review/localization-range-cutoff.md)
- 次は駆動データが欠けた区間で横変位をどこまで拘束できるか、欠測直前の斜行方向と前後測定輪を使い、方向が変わる走行での誤補正も比較する。実機の上限余裕は未確定。

2026-12-02　赤側の開幕終了姿勢から第3トレンチへ進入し、観測フロントの西側の縁にグリッパーが届く停止姿勢まで走るシム経路生成を実装。車体CADが壁・球・全かごを避け、停止後のアームが縁の150 mm上まで干渉なく届く候補を選ぶ。60 rpm・初期舵角−90°で標準1.640 m、計画4.62秒、生成0.89秒。開始・かご位置ずれも成立し、入口閉塞で15候補を棄却。次は車体の閉ループ追従と実際の指先接触・かご持上げをPhysXで確認する。[経路と再現手順](output/sim-review/trench-entry.html)

### 2026-12-02　駆動輪欠測と斜行方向変更の分離

- 方向の安定を受動輪で確認し、駆動輪が欠けたときに最大240 msだけ直近の方向を使う診断方式を追加。比較CLIで遅延・周期欠測を指定可能。期限切れ、方向変更、履歴打ち切りを含む関連23試験を確認。
- 同じ向きの斜行の20 mm超過は230→0/432。新規の方向変更12°では従来432/432・389.39 mm、候補132/432・32.05 mmで受動輪単独と同じ。振幅1°/4°の別走行では202→176/288だが最大28.95→35.71 mmに悪化。欠測と重なる短時間滑りは8→0/288。[条件・結果](output/sim-review/localization-feedback-gap.md)
- 次は方向変更で残るJ4滑りを、駆動輪から独立した横加速度の観測で識別できるか、姿勢誤差・バイアス・取得遅延を含めて検証する。現段階はオフライン診断。

2026-12-02　第3トレンチの入口線通過時の車体方位を把持開始方位から独立させた。期待方位は未決定。未指定時は現在方位と把持候補方位を試し、指定時は入口線上にその方位の経由姿勢を置く。従来の4条件を再検証し、別途85°進入・180°把持待機の経路が成立。次は走行・把持試験で方位ごとの得失を比較する。

### 2026-12-02　50 Hz比力・ジャイロと横測定輪の比較

- 平床速度試験に --record-imu、ホストに inertial_slip.py を追加。6走行の真値・受動輪入力の一致を確認して3次元の比力・角速度を再収録。静止1秒の校正、受信済みIMUだけの速度差、30 ms超の履歴リセットを実装。通常CLI・関連26試験を確認。
- 駆動輪の方向が安定した区間で従来補正を選ぶと、主1,152条件で20 mm超過308→12件（小誤差）、大誤差78件。10 Hzでは補正を休止して受動輪基準に戻る。12°方向変更中の1.5秒滑りは全96条件で超過、最大68.71→83.35 mm。実機への反映を保留。[誤差条件・全件比較](output/sim-review/localization-inertial-slip.md)
- 次は壁面法線の残差と車体横軸を結び、J4倍率を継続推定できる条件・観測不能時の不確かさを調べる。

2026-12-02　F405夜間シムのAPIレビューを毎時から10分間隔へ変更。毎晩00:05〜06:05 JSTに37回。リポジトリの定義とユーザーsystemdに反映し、次回12月3日00:05の予約を確認。次は新間隔でのmonitor.jsonlの記録を確認する。

2026-12-02　第3トレンチ進入経路をPhysX閉ループで比較。開幕終了XY・85°発進・90°把持待機、初期舵−90°、同じ位置経由点とアーム動作、各1走。入口手前／進入直後／かご手前で旋回を完了した場合の把持待機は8.69／8.76／8.84秒。実走姿勢で復元したCAD木枠最小離隔は29.8／25.7／25.6 mm。先端と実際の縁上方目標との終端誤差4.0／4.6／5.5 mm。真値姿勢帰還で待機まで、物理把持なし。期待進入方位は未確定。次は開始姿勢・かご位置を振り、推定姿勢帰還で順位と最小離隔を再検証。[比較結果](output/sim-review/trench-turn.html)

2026-12-02　赤側第3トレンチの入口方位30候補を比較。開幕後の標準配置ではCAD −30°（LiDAR南西）で入口から奥300 mmまで2方向の木枠を観測。経路成立10方位の連続推定で入口位置誤差P95は標準2.51 mm、支柱遮蔽3.75 mm。計画10.93秒。現状は計画軌道上の模擬オドメトリ評価。次は配置を振り、閉ループ追従・実測の遮蔽で検証する。[試験条件・全方位](output/sim-review/trench-heading-localization.html)

2026-12-02　赤側第3トレンチでCAD 270°の半回転方向なら後ろ向き進入から把持待機への経路が成立。前後2経路×各12再生、後方の入口位置誤差P95は13.0 / 25.2 mm（通常 / 支柱想定）。次は支柱遮蔽時と終端での精度、カメラからの木枠の角の視認区間を確認する。[比較](output/sim-review/trench-axial.html)

### 2026-12-02　壁面法線を使うJ4倍率の推定と観測欠落

- route_timber.py の --j4-scale-model で倍率・標準偏差・壁ごとの更新寄与を記録。現在位置の参照評価では最新の受信済み倍率を減衰して適用。134走査で寄与の和を照合、関連46試験成功。
- 12°の方向変更中にJ4が1.5秒間2%欠けると、測定輪＋LiDARの20 mm超過96→24/96件、最大68.71→29.93 mm。新しい2乱数と増減両符号の384条件は152→84件だが、無注入は0→6件。観測済み方向の残差を真値にすると長時間滑り0/96件・最大19.05 mm。診断用として維持。[条件・観測別の比較](output/sim-review/localization-wall-scale.md)
- 次は同一壁を複数回観測した距離差を利用し、地図X方向の観測が長く途絶えたときの倍率誤認を検証する。実機での係数は未確定。

### 2026-12-02　同一木枠の反復観測による自己位置推定

- 短い面の点を100 msまで蓄積する再生オプションを追加。既出の384条件は20 mm超過84→56件、新規の900 ms倍率変動を含む768条件は293→306件。通常設定への採用は見送った。同一面の距離差と面ごとの地図ずれ推定も比較した。[試験条件と結果](output/sim-review/localization-repeated-faces.md)
- 再生CLIで134走査を処理し、nav2ディレクトリの39試験が成功。実機への書込みなし。次は+0.75%欠落・12°左で超過に転じた例について、X方向観測が途絶える前後の面別補正を比較する。

### 2026-12-02　短い木枠の位置補正と観測分散

- 前回の12°左の悪化例は、3.000秒の同一面の−6.43 mm補正だけを外すと最大21.15→14.61 mm。25 mmの外れ値除去でばらつき推定が15.79→6.74 mmに縮んだ。
- 隣接2走査の採用条件を維持し、照合点すべての中央値・ばらつきを使う任意再生オプションを追加。新規1,200 ms滑りを含む768条件は20 mm超過252→211件、無注入16→0/192件。既出の900 ms条件は293→292件だが最大30.99→32.04 mm。nav2の40試験成功、140走査のCLIで点数を照合。[比較と条件](output/sim-review/localization-sparse-residuals.md)
- 次は新規条件で残った±2.5%の超過211件を、最後のX方向観測時の位置誤差と、その後に積算した誤差に分ける。既定設定・実機版への反映は保留。

### 2026-12-02　最後の壁面観測後の誤差と走査端点の保持

- 前回の超過211件中187件で、最後のX観測時のX誤差より、その後のX誤差増分の方が大きい。X誤差を全時刻で除いてもY方向だけで78件が超過。直近走査終了時のY誤差がピーク時の誤差に寄与。[誤差分解と条件](output/sim-review/localization-deskew-endpoints.md)
- 収録変換と木枠照合に任意の --deskew-endpoints を追加。1.2秒条件で超過211→195/768件、新規1秒条件194→187/768件、900 ms条件は292→292/768件で最大は0.81 mm悪化。通常設定は維持。模擬CDR 286走査と2乱数560走査の端点を検証、関連45試験成功。
- 次は走査終了時のY誤差について、予測時の誤差と壁面更新の寄与を照合する。実機書込みなし。

2026-12-02　赤側第3トレンチはLiDARを入口側に向けた後ろ向き直進を基本方針として記録。支柱遮蔽下の独立照合では、正解ラベルで木枠反射を選ぶと前後／左右の絶対誤差P95は4.0／4.2 mm。次は固定木枠の直線を点群から抽出し、球・かごが混じる同じ54条件で検証する。[試験結果](output/sim-review/trench-axial.html)

2026-12-02　赤側トレンチ経路生成の標準をバック進入に変更。LiDAR西向き、後方を東に向けて入口線を通る候補を検査。第3トレンチは標準／開始ずれ／かごずれで生成、入口閉塞は棄却。標準の接地PhysXで入口線通過4.95秒・CAD方位270.15°、車体整定7.80秒、把持待機10.58秒。真値姿勢帰還・標準配置1走。次は同じ後退経路で木枠の観測による自己位置推定を使った追従を確認する。[実走軌跡](output/sim-review/trench-back-entry.html)

### 2026-12-02　Y方向の欠測と実舵角によるJ4倍率観測

- 1.2秒群の超過195件中156件で最後のY観測を含む更新はY誤差を減らしたが、直近走査でもYを捉えたのは37件。3輪の実舵角・受動輪の前進量からJ4倍率を観測し、共通の舵角原点ずれを同時推定するオフライン再生を追加。[試験条件と結果](output/sim-review/localization-steering-scale.md)
- 既出3群は超過674→602/2,304件。新規群は240→237/768件、最大39.00→39.94 mm。140走査で17観測の受信・倍率寄与を照合、関連85試験成功。運転設定・実機版への採用は保留。
- 次は新規群の12°左で、滑り終了後にX観測が3秒以上途絶えた間の倍率と方位の寄与を切り分ける。

2026-12-02 ID2逆転をmini PCの保存資料で照合。11/22退避と12/02修正直前のID2補正はともに−1、基準角と姿勢符号は現行まで不変。11/16・12/02のID2書込み前後退避で最終2 KiBのCALIBが一致。接地の修正前後ではほぼ同じ舵指令60°で前進時の送信輪速符号が反転、修正後r4〜r6完走。物理モーター割当とエンコーダ軸の機械角は保存データのみでは判定できず、次は現物の対応とジグ姿勢を確認する。

2026-12-02　本番前の未解決懸念として、ID2逆回転の再発による進路逸脱を実機レビューチェックリストとSimSync引継ぎに記録。極性修正後は同条件3走完走、再発原因は未特定。次は治具姿勢・C620の物理割当を照合し、本番前に3輪の回転方向を目視する。

### 2026-12-02　J4倍率と方位の寄与、駆動輪周速度による観測

- 39.94 mmの最悪例で、最後のX観測後のカウント注入は地図X+41.56 mm、方位誤差はX+2.50 mm・Y−27.41 mm。768条件でピーク時の符号付き合計を照合。[試験結果](output/sim-review/localization-wheel-speed.md)
- 任意の --j4-wheel-speed で3輪の周速度・実舵角を使い、駆動輪の共通倍率も同時推定。新規850 ms群で舵角のみ比168→161/768件・最大36.16→33.64 mm。無注入は3→6/192件。既出1.4秒群は237→220件、一時的な駆動輪滑りを加えると254件。関連86試験成功。実機設定への採用は保留。
- 次は駆動3輪の一時的な共通滑りとJ4カウント誤差が重なる区間で、周速度観測をいつ棄却できるかを独立な観測で検証する。

### 2026-12-02　駆動3輪の共通滑りをIMUと実舵角で照合

- オフライン照合に --j4-imu-reference を追加。受信済みの水平加速度と過去の速度差から求めた横速度に、実舵角だけの推定も一致するとき、周速度由来のJ4観測を置換。欠測・遅着・履歴再開・方位回転を含むodom 47試験、nav2 42試験成功。[条件と全4群の結果](output/sim-review/localization-inertial-wheel-check.md)
- 新規1,050 ms群で駆動3輪+2%は20 mm超過309→259/768件、−2%は330→274/768件（小誤差IMU）。駆動側に誤差なしは209→209件。950 ms群の+1.5%は260→271件で悪化。実機への書込み・既定設定変更なし。
- 次は950 ms群で置換により新たに超過した例を抽出し、過去の速度差に混じった滑りと、置換時点の舵角・加速度の誤差を切り分ける。
2026-12-02 上半身なしの接地r8/r9からGPUで応答同定し、独立r10をCAD PhysXとともに再生。応答モデルの前後誤差は前進+4.6 mm・後退+2.2 mm、CADは前後移動量を約14／27 mm過小評価し横の符号も異なる。F405の固定座標と車体基準を区別して評価。次は接地電流・制動と横移動の物理モデルを照合する。結果と再現手順は output/sim-review/ground-r10.md。

2026-12-02　950 ms群の周速度+1.5%で新規超過27件・解消16件。768条件で受信待ちのみの影響はゼロ。置換速度に真値を入れても新規超過24件が残った。代表例の2区間では履歴は滑り注入前で、速度置換後に横速度誤差は縮小したが、3.624秒時点の位置誤差は20.00→23.50 mm。次は倍率の区間平均と取得時刻を考慮した更新を、無注入と異なる立ち上がりで比較する。[対照試験](output/sim-review/localization-950ms-ablation.md)

2026-12-02 深夜試行に向け、自己位置推定のオフライン作業を一時停止。1,050 ms群では改善を確認、950 ms群の一部では悪化。現行EKFが100 ms平均のJ4観測を受信後の現在倍率に直接当てている箇所まで確認した。再開は simulation/isaac_sim/nav2/timber_faces.py の倍率更新から。時刻を考慮した方式の比較試験は未着手。

2026-12-02　追加の接地9走（65a8994）をr8/r9応答モデルと照合。速度別の移動量換算で保留3走24区間のF405との前後平均絶対差22.40→11.39 mm、最大平面差70.23→26.18 mm。加速度掃引の前後差・旧r10後退には悪化があり既定採用は保留。次は発進・停止後の変位を区別して比較する。[条件と結果](output/sim-review/ground-sweep-localization.md)

2026-12-02　接地ログ1dd29ceの50/60 rpm完走3走12区間で固定モデルを照合。40 rpm係数で前後平均絶対差24.60 mm、最大平面差49.75 mm。+50 rpmの前後差は指令終了時+56.40 mm、0.5秒後+46.99 mm。次は+50 rpm前進の発進・定常部を分解する。[比較結果](output/sim-review/ground-50-60-validation.md)
2026-12-03　接地ログ87b4e80までの24走で速度・勾配・旋回・ステアを低優先度CPUで照合。直進の検証36脚で全速度係数の前後MAE 19.7 mm、同条件係数で6.0 mm。旋回の検証4脚は同条件0.30°（F405基準）。次は70/80 rpmの残差と生LiDAR旋回照合。output/sim-review/ground-sweep-20261203/README.md に記録。
2026-12-03 接地ログc186470の100 rpm加速度掃引3走を照合。3走目の正逆8区間で前回係数の前後MAE 24.54 mm、同条件の最初の2走で合わせると3.25 mm。LiDAR始終点の収録を確認。次はLiDAR独立変位と発進過渡を比較。
2026-12-03 接地100 rpmの発進ピークを同じSTATE時刻で評価。平均18.6〜27.3 rpmの過小予測。生LiDAR二面の距離変化と同条件モデルの3走目前後差22.9 mm、壁抽出幅への依存あり。次は駆動出力・輪速過渡と独立距離基準を照合する。
2026-12-03 既存Localizer/GridMatcherに実F405・LiDARを接続して100 rpm加速掃引3走を再生。走行別ローカル地図で13,069姿勢、484/1,257走査採用。次は独立地図とセンサー時刻・取付の照合。

### 2026-12-03　夜間APIの仮説検証・並列調整・日報

- 横ずれ観測8走の後にモデルが比較条件と予測を選び、OFF/ONを3組6走実行。後退0.7 m/s・初期角+2°はゲイン0.50/0.70で80.94→38.64/30.46 mm。0.70の予測上限30 mmには届かなかった。各組1回のシム評価。
- CPU並列試験の監督に資源計測とワーカーの増減を追加。このPCの夜間設定は開始2・上限4。別の155秒試験でAPIが1→2→1を選び、22組88走を保存、減員対象は組の境界で終了した。
- 毎夜の終了時と最終チェックで[人向け図表](output/sim-review/nightly/2026-12-03/index.html)・[AI向け詳細](output/sim-review/nightly/2026-12-03/evidence.md)を生成する。観測・試験条件・判断理由・予測外れを記録。次は異なる初期角・速度・反復条件で再現性を検証し、通常キャンペーンでの長時間の並列効率を照合する。

2026-12-03　12月4日0時の横ずれ補正試験の前に、実機100 rpmログc186470の発進照合を追加。試運転は3走目24ピークのMAEが既存22.42→同定5.83 rpm、走単位の2ドメインの包絡は2/24件。既存変位モデル対LiDARの前後MAEは22.92 mm。予約分岐・既存試験への引渡し・日報への反映を確認。次は異なる走行条件での検証とばらつき不足の切り分け。[事前確認](output/sim-review/ground-launch-night-preflight.md)

2026-12-03　SimSyncに足回り試験の共通画面を追加。時間指定の8方向並進・左右旋回と右壁基準の距離往復を既存ランナーにつなぎ、現地Options待ち、停止理由、手動の再試験、走行前予測、条件別の反復統計、センサー収録状況、L1入力→輪速指令→STATEの時刻照合、実測のばらつきのシード付き出力を実装。旧ログは出典付きで閲覧用に取り込む。模擬実行と実ログ再生で確認。次は現地の運転版と設定を照合し、新GUIで1走したログと無励磁読戻しを確認する。手順は simulation/workbench/STRAIGHT_HANDOFF.md、mini PC側の測輪カウント対応は codex/simsync-ground-counts の4487cd9。

2026-12-03　UbuntuのSimSync起動アイコンを修正。更新時にapp.pyの実行ビットが消えていたため復元し、デスクトップとアプリ一覧のExecに/usr/bin/python3を明示。アイコン経由でSimSyncウィンドウの表示を確認。

2026-12-03　実機runnerを管理する codex/simsync-ground-counts の 29d7800 で、中央V2 USBの運転入口、3基の期待タグ73b11c18、停止応答・異常終了の扱いを修正しpush。Python試験154件・中央ホスト試験8件・擬似USBでの監視起動と停止を確認した。中央V2と駆動実機版の再ビルド結果は台帳と一致。次はmini PC反映後の無励磁確認。

2026-12-03　12月4日0時の横ずれ補正本試験と追加比較をIsaac Lab CUDAに切替。実機100 rpmログのCPU再生は先行。8レーンで補正OFF/ON（各3秒指令＋2秒停止、1 ms）を同じ位置から比較する。試運転16走は起動・保存込み約58秒、全走の5000センサーティックと5001姿勢を確認。追加試験の単一条件2走も完走。保存先 tmp/lab-lateral-preflight-1Cf0i7JS/final と probe。次は予約実行の日報で実機ログ再生とLab結果を照合する。

### 2026-12-03 吸引EDFの加減速ログを再集計

11月26日の速度・PWMログで、要求値の変化から推定速度が最初に閾値を通過する時間を確認。30,000 rpm吸着試行は90%到達5.64秒、1,122 rpmへ戻した後の50%到達3.09秒、25%到達4.30秒。40,000 rpmの2試行は50%到達3.08〜3.09秒。減速中もPWM指令が徐々に下がるため、惰走・能動制動・球解放の時間は未同定。次は同じ吸着条件で出力オフ時の独立回転計と球離脱を同期計測し、制動比較の基準を取る。今回の作業は既存ログの解析のみ。

2026-12-03　実機側の codex/simsync-ground-counts に12月のログ収録・試験計画を保存（f10089f）。上半身稼働の目安は12月第2週。次は搭載前の20 rpm正逆・操舵3走を生カウントとLiDAR付きで保存し、搭載後に同じ条件を繰り返す。実機試験は未実施。[実機側の計画](https://github.com/Posaka-Y/Differential-Swerve-Drive/blob/f10089f/docs/testing/DECEMBER_REAL_TEST_PLAN.md)

2026-12-03　SimSyncのアイコンから開く画面を「動きを選ぶ→画面で予測→実機3回→文章で結果」に変更。実機と共通の計画を保存し、UbuntuのCAD車体・PhysXで前進、斜め移動、旋回、距離往復を確認。35 cm往復のシム終点は原点から前方3.3 mm。現地は走行ごとにOptionsで開始し、完走と無励磁を確認して次の準備へ進む。接続設定の自動探索、停止・再開・3回完走の模擬試験を確認。実機走行は未実施。この端末からのmini PC接続名は現時点で解決できず、現地での接続と初走が次。

2026-12-03　会場での故障切り分け用に、mini PC引継ぎブランチ codex/simsync-ground-counts の42c33b9までpush。中央V2の再起動、無励磁確認、古い入力・STATEの拒否、運転中の通信断と停止読戻しを改善。試行フォルダーを tools/linux/field_diagnose.py でオフライン診断できる。UbuntuでPython 203件、中央ホスト8件、疑似USB 4条件を確認。次は現地mini PC反映と駆動3基・F405の無励磁照合。

2026-12-03　12月4日0時のLab予約に速度5水準×正逆×初期角4水準×摩擦5水準の200条件を追加。OFF観測とゲイン3種で最大800走、基本16走・AI最大6走と合計最大822走。条件ごとに観測判定し、除外と完了数は区別する。実Labで基本16走と±0.45 m/s・摩擦0.40・4角度のOFF/0.50の16走を完走。保存先 tmp/lateral-sweep-check-bc0tBfdM/output。再開・予約分岐と日報のゲイン別集計を確認。次は当夜の結果で改善と悪化の範囲を照合する。

2026-12-03　12月4日のLab枠にドメインランダム化最大512走を追加。16 seedで床と受動輪摩擦を独立に引き、各8レーンに速度と初期角を割り当て、同一条件で4ゲインを比較する。既存分込み最大1334走。最初のseedのOFF/0.50は16走完走、再現用条件と日報のseed表示を確認。事前試験は tmp/lab-dr-check-PM0t7uBx。次は全seedで悪化条件を確認する。

2026-12-03　12月4日のLab試験を時間枠方式に変更。固定800枠は40レーン、ランダムは通常2×128レーン、資源不足時は縮小。1×128で6,633走/時、別seedの2×128で256走を89.1秒・10,348走/時。GPU全体6,345 MiB、保存波形256本、件数統合・期限停止を確認。05:40に収まるバッチまで新規投入。次は本番で各ゲイン込みの実走数と時間当たり処理量を照合する。[並列数比較](output/sim-review/lab-lateral-capacity-20261203.md)

2026-12-03　50 rpm前進3走のモデル−F405前後差は最初0.5秒+15.42 mm、その後の駆動+40.98 mm、停止後−9.41 mm。別のLiDAR付き斜行1走12区間でF405との壁法線変位差は中央値3.4 mm・最大9.0 mm。残り2走は壁追跡の採用条件を満たさず、生スキャンの独立XY照合も3走36区間中1件のみ成立。次は静止ログでスキャン照合の再現性と壁方向の拘束を評価。[比較資料](output/sim-review/ground-wall-and-phase.md)

2026-12-03　mini PCの独立作業ツリーで42c33b9を使用し、中央V2・駆動3基・F405を無励磁で5回確認。全回で3基のHELLOタグ73b11c18、各100周期のゼロ指令適用、停止後の中央idle・motor_en=0を確認した。姿勢のみ2回は復号エラー0。姿勢＋生カウント3回では0x304の欠番は各0、0x344は順に2・0・1、assemblyエラー2・0・2、orphan_fragmentは26・0・16。無励磁確認の合格と生カウント記録品質を区別する。次はF405から中央J401の受信・USB中継まで段階ごとに同一区間のカウンターを比較する。現地ログは試験ツリーの .local/manual-rc/ 内（17:05:09〜17:05:37開始）に保存。励磁走行・書込みは未実施。

2026-12-03　SimSync距離往復の上限を40 rpmへ引上げ。現地ランナーは20 rpm以下で従来上限を使う。20/40 rpmの片道2 m計画が通り、41 rpmが拒否されることを実機無走行で確認。

2026-12-03　SimSyncとmini PCを距離往復200 rpm対応へ更新。100 rpm以上で往復とも同一の発進・減速式を使用。PhysXでは片道2 mの100/200 rpmを完走。現地のソフトで計画を確認し、実機走行は未実施。

2026-12-03　往復試験の wall lost を停止ログで照合。右壁の初期値1.456 mに対し停止時は約1.414 mで、既存の3 cm探索帯外。停止ログ295走査を再処理し、補正値1.41434 m・−89.0783°では全295走査で右壁を追跡できた。端末のSimSync設定を補正。実機は再走行前。

2026-12-03　mini PCのSimSync往復起動で右壁の自動再測定を有効化。停止ログで8走査以内の取得を確認。計測は各回のOptions待ちより前に行う。走行試験は未実施。

2026-12-03　SimSyncの準備状態を画面に表示。進行中の比較が終了してからUbuntuのサービスへ反映。

2026-12-03　SimSyncの区間比較と輪速同定をバックグラウンドに追加。120 rpm・片道3 mの完走3回で解析を確認。

2026-12-03　SimSyncへF405軌跡の重ね表示と次のシム試験提案を反映。OpenAI APIのキーと提案はローカルのGit管理外。

2026-12-03　SimSyncの完走3回の距離往復を深夜シムに登録し、基準と変更条件を同一モデルで比較できるように更新。参照はF405推定姿勢。

2026-12-03　SimSyncの日中すり合わせと深夜の制御候補比較を分離し、GPUの空き確認・版付きモデルの採用・最大2条件並列を追加。

2026-12-03　過去接地45走をSimSyncへ取り込み、距離往復の完走12走でPhysXを再比較。120 rpmで摩擦0.35／0.45／0.60はいずれも帰着・復路の横差を増やし、モデルは更新せず。40 rpmと200 rpmで別条件を照合。200 rpmの1完走でF405と右壁由来の帰着横変位の差が約47 mm。次は120 rpmでF405・右壁・床の帰着位置を同時照合する。[比較レポート](output/sim-review/historical-fit-20261203/index.html)

2026-12-03　120 rpm・片道3 mの別シリーズで、床の目印による帰着3回を対応するSimSyncログに記録。床の左右は右15／9／9 mm、F405の左右平均絶対差7.7 mm、右壁LiDARからの横変位換算の平均絶対差1.8 mm。前後は床が前1／後3／後6 mm、F405は約5.7 mm前。生IMUは未収録。

2026-12-03　床の帰着目印を測った120 rpm・片道3 mの3走は、開始方位がF405で最大1.23°、右壁の局所法線で1.03°異なった。走行ごとのセンサー照合に使用し、同じ開始方位での再現性やモデル同定の基準には使わない。床基準の記録に併記。

2026-12-03　120 rpmの往復3走で、1回目の出発静止LiDARを固定点群地図とし、F405姿勢を使わず各走の出発・帰着静止スキャンをSE(2)照合。6 m範囲の別走2回で床との差の平均は前後1.15 mm、左右1.58 mm。地図変更と測距範囲変更で前後が数mm変動。走行中の精度と絶対方位は未評価。[静止点群の比較](output/sim-review/known-map-closure-20261203/index.html)

2026-12-03　LiDAR取付変更前後の点群を混ぜないようユーザー指示。既存の40 rpmと120 rpmログは水平化・反転の属性は一致するが、取付位置・高さと変更境界が記録されていないため、走行間の点群照合とモデル採用を保留。実験用再生器は確認済み取付版と変換が全走一致するときだけ再生する。同一走行内はLiDAR原点の静止前後位置の比較まで実施。

2026-12-03　ユーザー確認で12月3日分のLiDARログはすべて取付変更後。12月1日23:28実機反転搭載の追記も確認。旧取付を除外し、当日分の3 m往路を固定点群地図として120 rpmの別2走を再生。F405を探索初期値にして373走査を照合。床との帰着差は平均で前後0.8 mm・左右1.6 mm。低速の2 m地図では先端区間を除外。走行中の独立位置基準は未収録。[軌跡と条件](output/sim-review/known-map-route-20261203/index.html)

2026-12-04　120 rpm・3 m往復（`6def2a48`）の全8走を解析。停止したRun 2・4・6はいずれも復路でID3が`JOG_BUS`（reason 8）を検出し`Node permission lost`で安全停止（Run 3/7開始時にID3のC620側`mTEC=133/131`、Run 5以降に中央側`cTECmax=168`を確認、ID1/2は無傷）。ID3コネクタ確認後、計画書に従い片道35 cm・20 rpm・横ずれ補正OFFの固定条件で3往復（`cf8ab9daf2844458a1296eabdc3f94b1`）を完走（`JOG_BUS`再発なし、開始壁距離差1.7 mm・角度差0.04°）。Run 1・2で床側係数を再同定（実効輪径66.69 mm、斜行角+0.96°、浮上ID別係数は固定）し、未学習Run 3で採点した結果、往路最大横ずれ誤差が事前PhysX −5.29 mmから+0.13 mm（全区間Y RMSE 0.28 mm）へ改善。[比較レポート](output/sim-review/ground-roundtrip-35cm-20261204.md)

2026-12-04　Claude仕様レビュー反映済みの `.ai/spec.md` に従い、SimSync 物理モデル（`motion_physx.py` / `motion_predict.py` / `motion_nightly.py` / `motion_refinement.py` / `guided.js`）へ全輪共通の斜行角オフセット `steer_offset_deg`（`[-5.0, +5.0]°`、候補 `steer_offset_p050/p096/n096`）と往路横ずれ指標 `out_y_mm` / `out_max_abs_y_mm`、および往復相殺による誤採用を防ぐ判定を実装。`test_motion_*.py` 全33件・`py_compile`・`guided.js` 構文検査 PASS（Isaac Sim 実起動比較は未実施）。次は SimSync 上で 35 cm・20 rpm シリーズに対する `steer_offset_p096` の PhysX 比較、または QF1611 吸引ファン実球試験へ進む。

2026-12-04　マップ作成前のDualSense切断をmini PCで確認。Bluetoothのペアリングは残っていたが、手動再接続2回は応答なし。現地操作後の22:51にBluetoothで復帰し、既存のDualSense入力検出と5秒間のスティック軸読み取りを確認。切断原因は未特定。次は現地でマップ作成シーケンスを再開する。走行・収録は未実施。

2026-12-04　mini PCでマップ収録をOptions開始待ちに設定。直前の試行は開始待ち中にID1が再起動し、LiDARは0走査。前回ログと一致する10手順の計画を使い、LiDARビューアをROS /scanへ切替。駆動3基で無励磁のゼロ指令100周期、F405復号エラー0、LiDAR点群の収録とDualSense接続を確認。収録先はmini PCの .local/manual-rc/20261204-225257-grounded-l8Ns7W。次は現地Optionsで開始し、完走と停止後の無励磁を確認する。

2026-12-04　マップ用収録走行は全10手順を正常完了（動作開始から約60秒）。LiDAR 2,588走査とF405姿勢を保存し、終了後に中央のidle・motor_en=0を実機から読み戻した。次は保存ログから地図を生成して、始終点の照合を確認する。

2026-12-04　指定座標走行の接続状況を確認。シムは事前設定した0.85 m往復、実機は固定地図に対するF405・LiDARログの再生と既存の距離指定走行まで確認済み。次の候補は、新地図と現行センサーで停止中・手動走行中の推定を照合し、地図上の目標と現在姿勢の差を既存の機体速度指令につないで低速の一点停止を検証すること。今回は仕様・実装状況の確認のみ。

2026-12-04　実機走行20261204-225257-grounded-l8Ns7WのLiDAR 2,588走査とF405 8,269姿勢から地図を生成。点群91キーフレーム（照合補正86、F405姿勢採用4、初期1）を15 mm格子（573×397）へ変換し、ROS地図と軌跡付き画像をローカル・mini PCの output/localization/2026-12-04-map に保存した。LiDAR水平オフセットはCADの前方275 mmを暫定使用。静止始終点の独立点群照合は共通領域不足で成立せず、閉ループ補正なし。次は別走行で地図照合を確認する。

2026-12-04　地図のヨーずれと前方欠けを元ログで照合。出発時の正面±15°で前版の6 m制限により中央値74点/走査が除外されていた。右壁の法線で時系列ヨーを補正（終点+2.97°）、上限8 m、格子15 mmで比較版を再生成してローカル・mini PCの output/localization/2026-12-04-map/wall-yaw に保存。X>6.4 mの占有セルは1→65。始終点の局所照合はRMS 16.5 mmで成立したが、補正に使わない西側壁の法線P90−P10は2.02→2.23°。次は前方を別位置から収録して、壁の二重線と地図全体の姿勢を独立に確認する。

2026-12-04　追加のLiDAR収録をOptions開始待ちに設定。前方0.9 m幅のレーザー走査で約5.9 mの空きを計測し、20 rpm・17秒（計画1.16 m）の前進、3秒静止、-30 rpm・17秒のその場旋回（約1周）、3秒静止を設定。駆動3基の無励磁ゼロ指令、F405、LiDAR点群の収録、DualSenseを確認。mini PCの収録先は .local/manual-rc/20261204-230114-grounded-M57t47。次は現地Optionsで始動し、走行収録完了・無励磁を確認して前版地図と照合する。

2026-12-04　追加の前進・その場旋回は全5手順で正常終了。F405で前進1.298 m・旋回359.175°、LiDAR 2,693走査、終了後の中央idle・motor_en=0を確認。既存の壁ヨー補正版へ追加55キーフレームを照合して統合（点対平面RMSの中央値10.5 mm）。15 mm格子の前方X=5.5〜7.0 m・|Y|<1.5 mの占有セルは417→473。前方の二重線は残る。統合地図はローカル・mini PCの output/localization/2026-12-04-map/forward-scan に保存。次は前方の壁を別位置から照合して残る二重線の要因を特定する。

2026-12-04　前回停止位置で正面約4.6 mの空きをLiDARで確認し、同じ前進・その場旋回の計画をOptions待ちに再設定。駆動3基のゼロ指令100周期と電源OFF、DualSense接続、LiDAR収録継続を確認。無励磁試験のF405復号にassemblyとorphan_fragment各1件があったが、待機中に有効な姿勢を受信。追加収録先はmini PCの .local/manual-rc/20261204-230523-grounded-ibr0vq。次は前方に寄った走査を統合地図と照合する。

2026-12-04　2回目の追加収録は全5手順を正常完了。F405で前進1.260 m・旋回364.21°、LiDAR 2,816走査。終了後に中央idle・motor_en=0を読み戻した。追加55キーフレームを既存地図へ照合（点対平面RMS中央値11.1 mm）し、15 mm格子の統合版をローカル・mini PCの output/localization/2026-12-04-map/forward-scan-2 に保存。前方評価範囲の占有セルは473→481、空きセルは10642→10546。旋回直前の正面±15°は120反射・距離中央値2.97 m。二重線は残り、次は同じ壁の反射を走行別に分離して比較する。

2026-12-04　3回目の前方収録をOptions開始待ちに設定。開始位置の幅0.96 m内にLiDARから約1.22 mの反射があるため、前進だけ20 rpm・6秒（計画0.408 m）に短縮し、3秒静止、その場旋回17秒、3秒静止を設定。無励磁ゼロ指令100周期、F405復号エラー0、LiDARの収録を確認。mini PCの収録先は .local/manual-rc/20261204-230930-grounded-KRnRPg。次は現地Optionsで開始し、停止と前方点群を照合する。

2026-12-04　3回目の前方収録は全5手順を正常完了。F405で前進0.465 m・旋回371.62°、LiDAR 1,774走査。終了後に中央idle・motor_en=0を確認。出発姿勢を再探索してから追加49キーフレームを照合（RMS中央値6.1 mm）、15 mm格子に統合。前方評価領域の占有セルは481→492、空きセルは10546→10452。正面±15°の旋回前距離中央値は2.50 m、前方の二重線は残る。ローカル・mini PCの output/localization/2026-12-04-map/forward-scan-3 に保存。次は前壁付近の点を収録回別に比較する。

2026-12-04　最新マップの用途判定のため、3回目の追加走行を取り込む前の地図に、出発時の位置合わせ後に約5 Hzで照合。静止43/43、前進30/30、旋回85/85を採用し、点対平面RMS中央値6.5 mm。F405予測からの位置補正P95は前進7.8 mm・旋回41.1 mm、ヨー補正P95は0.32°・1.52°。最新格子上では走行中心の3,148姿勢すべてが観測済み空間。現時点で停止中・手動低速の自己位置推定試験に使える見込み。絶対位置精度・旋回中の精度・前方の二重線付近の自律走行は未検証。

2026-12-04　地図座標の一点停止試作を追加。車体系速度要求、既知空間の直線検査、到達・取消・位置失効の停止を実装。mini PCで新規静止収録（F405有効899、LiDAR224走査）を取得し、最新点群地図で間引き36/36件採用、残差中央値2.9 mm、静止位置の最大ばらつき3.3 mm。前進の独立ログは前版点群地図で35/35件採用。目標候補 (3.450, 0.083) mまで約35 cm、占有地図で通過余裕0.503 m。mini PC別作業ツリーで地図照会と6試験を確認。接地PhysXの真値帰還では直進・斜行の停止1秒後誤差40.3/37.8 mmで35 mm未達、照合欠測は360 msで零指令。Ubuntuの関連48試験通過。実機に走行指令は送っていない。次は低速応答と停止判定を詰め、既存Options・停止手順に接続して無励磁で検証。作業ブランチ codex/simsync-point-goal、[目標候補](output/sim-review/point-goal-route.png)、再現データは tmp/point-goal/。

2026-12-04　指定座標への実機初走を完走。ROS LiDARとF405を地図照合に接続し、既存Options、地図・LiDAR双方の進路確認、中央停止を使用。別ツリーのUSB単調カウンターを実機既存ツリーと共有。1回目の電源ON拒否は中央をファーム書込みなしで再起動し、3基各100周期ゼロ適用・F405復号エラー0の無励磁確認から再開した。上半身なし接地、車輪指令12 rpm上限、目標 (3.292, 0.137) m、推定移動182.6 mm、到達判定5.00秒・推定誤差17.5 mm。81 ms後の中央idle・motor_en=0確認。停止後の照合32件の位置中央値は目標19.3 mm手前、F405の停止後260姿勢の並進速度0。床基準の絶対誤差は未計測。地図出発姿勢 (0,0,0°) までの直線は約3.28 m、地図上の余裕下限0.50 m、原点の旋回中心で0.64 m。次は発進・到着旋回を含む長距離帰還の試験。帰還指令は未送信。実機ログ .local/point-goal-run-14slzK、ローカル照合 tmp/point-goal/real-run-14slzK、ブランチ codex/simsync-point-goal。

2026-12-04　地図原点への実機帰還を一回完走。目標 (0,0,0°)、上半身なし接地、車輪指令上限12 rpm。無励磁時に実LiDARで旋回余裕0.57 m以上、直線の地図余裕0.50 mを確認。Optionsで発進旋回23.6秒→前進79.0秒→到着旋回23.9秒、合計126.5秒。前進停止時の地図上の原点差27.8 mm。停止後の94走査の点群照合中央値は (0.0602, −0.0148) m・−2.47°、原点差62.0 mm。中央idle・motor_en=0とF405停止後速度0を確認。床上の独立測定は未実施。次は到着旋回の平行移動を減らす。実機ログ .local/origin-return-run-mfl7qF、再生 tmp/origin-return/real-run-mfl7qF、図 output/sim-review/map-origin-return-real.png。ブランチ codex/simsync-point-goal。

2026-12-04　地図原点→(3.000,0.000) m→地図原点の反復試験モードを追加し、上半身なし接地・12 rpm上限で実機基準1回を完走。出発ゲートは原点から75 mm・初期方位差3.5°以内。原点差65.9 mm・方位差−2.51°で開始。往路72.0秒、復路70.7秒、全体198.5秒。約2 Hzの地図推定で最大横ずれ往路18.7 mm／復路33.5 mm、各直進停止時の目標差24.5／31.3 mm。最終旋回・電源OFF後96走査の照合中央値で原点差69.7 mm・方位差−2.26°、次回出発ゲート内。中央idle・motor_en=0、F405停止後の並進速度0。床の独立測定と別回転数は未評価。関連10試験通過、次は同じ地図区間で速度条件を変えて比較する。実機ログ .local/map-roundtrip-run-29FtUN、再生 tmp/map-roundtrip/real-run-29FtUN、図 output/sim-review/map-roundtrip-baseline.png。ブランチ codex/simsync-point-goal。

2026-12-04　12 rpm往復の最終旋回前後を同じLiDAR/F405ログで地図3版に照合。旋回直前11走査・停止後88走査の各中央値の差は初版7.1 mm、壁ヨー補正版38.1 mm、最新統合版37.9 mm。最新に対し前方追加の2回目版で停止後の推定中央値は同一。ライブ推定の前後変位は40.9 mm、F405だけの前後変位4.9 mm。先行の3.28 m帰還もライブ33.0 mm、F405単独7.8 mm。地図版による推定差が確認できたが、床の独立基準がなく実際に動いた量や初版の絶対精度は未確定。次は原点の床基準で旋回前後の機体中心を測り、地図照合とF405を同一試行で比較する。

2026-12-04　夜間タイマーの次回予定を確認。12月5日00:00にF405直進シミュレーション、00:05から集計レビュー（最終06:05）、00:30にSimSyncフィードバック比較。次の実機候補は12 rpm往復の最終旋回前後を床基準で測り、LiDAR地図照合とF405の変位を同一試行で比較する。試験設定・予約の変更なし。

2026-12-04　片道4 mの地図収録を実行。20 rpm上限で地図X=1/2/3/4 mの各一周を収録し、帰還指令なし。第2地点で既存地図の見かけの変位が上限に達して停止（F405変位4.7 mm、停止直前のLiDAR余裕約0.73 m）。F405相対変位・地図推定変位・LiDAR余裕を別々に判定し、現地Optionsで残り半周から再開。最終X=3.970 m、中央idle・motor_en=0確認。LiDAR 7,083走査、F405 22,090姿勢から170キーフレームの点群候補を別保存。別の12 rpm往復ログで旋回前後の見かけの変位は既存40.5→候補13.6 mm、照合残差中央値は前9.2→10.1 mm、後3.2→3.7 mm。床の絶対基準と新地図を使う実機走行は未評価。現行運転地図は候補に切り替えていない。mini PCの候補は output/localization/2026-12-04-map/meter-stations-candidate、照合は tmp/map-survey/combined-SC135K-6U1XoD。次は床基準で旋回前後と直進停止位置を検証する。

2026-12-04　最新運転地図251キーフレームと1 m旋回収録候補170キーフレームを、現在の整列のまま単純に結合して別の12 rpm往復を採点。旋回前後の見かけの変位は旧40.5 mm、新候補13.6 mm、単純結合40.3 mm。点対平面残差中央値は旧9.2/3.2 mm、新候補10.1/3.7 mm、単純結合8.1/2.9 mm。三方式すべて旋回前10・後81走査採用。単純結合で照合残差が減っても姿勢の一貫性は改善しなかった。比較は tmp/map-survey/combined-SC135K-6U1XoD/heldout-union-comparison.json。次は共有壁ごとに整列を確認し、重複する壁を整理してから同条件で再評価する。

2026-12-05　新点群を基準に旧地図の共通壁を局所法線方向に整列し、反復観測の少ない部分へ163点を補った。新しい収録の170キーフレームを維持し、旧地図の共通壁支持3,824セル、補足点の補正絶対値P95は11.2 mm。近傍初期値を共通化した別走行2本の旋回前後の推定差は、旧地図40.5／33.1 mm、単純合成40.3／33.4 mm、新点群13.5／16.5 mm、壁面合成15.7／17.9 mm。開始時のみ地図とF405を合わせた場合、3.28 m帰還の前後差は旧110.5 mm、新187.5 mm、合成191.3 mm。走行・旋回中の間引き照合は旧327/386、合成326/386。外部真値なし。合成版は評価用としてローカル・mini PCの output/localization/2026-12-04-map/wall-fusion-candidate に保存しハッシュ照合。次は外部基準を用意する段階で地図・F405の誤差を比較する。14試験通過。コードと条件は codex/simsync-point-goal。

2026-12-05　右壁の長さ6.820 mをユーザー実測として記録。地図で右側壁の内面と手前・奥の主壁面をそれぞれ直線近似し、交点間を測ると既存地図6.986〜6.992 m、新候補と壁面合成版6.963〜6.973 m。測定端点が同じ内側角なら地図は約0.14〜0.17 m長い。現地の測定端点・測定高さの対応は未確認。地図・F405倍率の補正は保留。

2026-12-05　ユーザー確認で右壁6.820 mは手前・奥の内側角どうし。4 m旋回収録から、右側の3面を1走査内で別々に近似して交点差を測った。地図姿勢は反射点を壁候補に振り分ける剛体変換のみに使用。走査中のF405で補償し、角から反射点まで0.25 m以内の28走査の中央値7.031 m、X=1.5〜2.5 mの5走査は中央値7.001 m。代表走査6.999 mでメジャー実測との差179 mm。複数走査を合成する前にも差があるため、地図やF405の倍率は変更せず。次はLiDARが反射を拾う高さで壁面・角を対応付ける。結果は tmp/right-wall-6820/、図は output/sim-review/right-wall-length-single-scan.png。

2026-12-05　箱マーカー設置後、地図X=3.97 m付近から原点に12 rpm上限で帰還しながらLiDARを収録。旋回・前進・方位合わせを145.4秒で完了し、中央idle・motor_en=0、F405停止後並進速度0を確認。LiDAR全6,897走査、帰還開始から電源OFFまで4,515走査、F405姿勢21,072件。復路の間引き374走査を設置前と比較し、地図Y負側で新しい反射のまとまりを複数の車体位置から観測。マーカーの個別対応と角間の実測距離による縮尺校正は次。mini PCの生ログ .local/marker-return-run-NclhJe、ローカル tmp/marker-return/real-NclhJe、図 output/sim-review/marker-return-cloud.png。実機帰還の対応距離拡張・記録は codex/simsync-point-goal に保存。

2026-12-05　30 mm角の箱を現地左下基準X=1 mから2 m間隔、Y=510〜520 mmに置いた状態で、直進25 rpm・旋回20 rpm上限、停止1秒、片道1/2/3/4 m一周収録を完走。170.5秒、最終推定X=3.969 m、中央idle・motor_en=0。LiDAR6,136走査、F405姿勢19,218件。20 rpm収録に対し直進計62.2→54.3秒、速度の短周期RMS区間平均8.90→8.84 mm/s。箱2個の中心距離は同時成立8走査の中央値1.990 m、P5–P95 1.969–2.033 m、静止同時成立0。30 mm角では校正に使える点密度が不足し、縮尺は保留。169キーフレームの別地図を作成・mini PCへ転送。近傍初期値の別走行2件では前回地図の旋回前後差13.5/16.5 mm、今回12.8/15.2 mm。床の独立基準なし。次は長い面を持つマーカーで停止中の同時照合を増やす。資料 output/sim-review/marker-survey-calibration-check.png、生ログ tmp/marker-calibration/real-nc2xyL、候補 output/localization/2026-12-04-map/marker-survey-25rpm。ブランチ codex/simsync-point-goal。

2026-12-05　夜間F405直進の床摩擦は0.35／0.45／0.65／0.80の4条件。12月5日分worker-01のSQLiteで全4条件の記録を確認。SimSyncの床摩擦比較候補は0.35／0.45／0.60。実機床の摩擦係数は未測定。

2026-12-05　LiDARの単発外れ値に対する既存処理を確認。壁追跡は直線の再当てはめ、点群地図照合は大残差の重み低減、進路・旋回余裕は最接近点を使用。コの字往路後の復路拒否では記録の進路余裕324 mm、対応する走査の41 cm以内に109反射（壁方向の広がり488 mm、直線残差RMS 6.0 mm）。自己位置用に壁の支持点を選ぶ候補を整理。次は別の走行ログで単発反射の影響と狭い実障害物の残り方を評価する。

2026-12-05　夜間試験から実機採用までを照合。前進300 rpm・50 Hzの候補ステアはIsaac Labで平均ピーク横ずれ12.11→2.48 cm、12月2日CPU夜間では8.91→8.81 cm、12月5日CPU途中集計では7.98→8.77 cm。横ずれ補正50%はシムの後退0.7 m/s・初期角±2°でおよそ半減したが、接地実機での効果は未確認。次の評価はシム間で判定が割れる条件か、現地の測定条件を揃えた補正OFF/ON比較。夜間試験設定は変更していない。

2026-12-05　同定の適用範囲を確認。浮上時のID別駆動・操舵モデルと、20 rpm・片道35 cmの接地換算は実機ログを使って同定し、同定に使わなかったログで評価済み。実効輪径66.69 mmと斜行角+0.96°はその接地条件の換算候補。斜行角の要因分離と別速度での検証は未完了。120 rpmの摩擦3候補はいずれも横の誤差が増え、接地摩擦の採用値は未確定。

2026-12-05　高回転域の評価に向け、既存の接地記録を確認。片道3 mの120 rpmでID3のJOG_BUSによる途中停止があり、コネクタ確認後の再確認は20 rpmまで。200 rpmの完走実績はあるが、測定した1走でF405と右壁由来の帰着横変位に約47 mmの差。高回転比較の候補は120 rpmで停止再発の有無を確認し、200 rpmで発進・制動・ヨーを同じ指標で比較すること。

2026-12-05　距離往復の現行加減速ランプ80 rpm/sを確認。既存の100 rpm接地ログでは発進時の平均輪速ピークが50／100／200 rpm/sで118.6／124.4／128.0 rpm。次の比較案は120 rpmで制動80 rpm/sを固定して発進50／80／100 rpm/sを比較し、候補を絞って200 rpmへ進む。発進と制動は個別評価とし、既存の設定・運転予約は変更していない。

2026-12-05 01:36 JST　発進ランプのLab追加試験に先立ちGPUを確認。既存のF405夜間試験の2ワーカーが使用中で、GPU演算使用率は連続8点で87〜94%。追加試験は起動せず、既存の夜間試験を継続。次回の比較条件は120 rpm、発進50／80／100 rpm/s、制動80 rpm/s固定。

2026-12-05　現行の手動RC経路を `codex/simsync-point-goal` の `d28eb7e` で確認し、既存ホスト試験35件が通過。右スティック上下の並進と左右のその場旋回は別モードで、切替要求150 ms継続かつ全輪の実測・指令が15 rpm未満で切り替わる。600 rpm設定では同方向の斜行から直進へ戻す際のゼロ指令を解消済み。駆動 `73b11c18` は20 rpm浮上で輪速の行き過ぎ低下を確認したが、旧版との手動接地の操作感比較は未実施。次に操作感を評価するなら、同条件で並進・その場旋回の切替と斜行から直進への復帰を比較する。今回はコード・記録確認のみで実機読戻し・走行・書込みは未実施。

2026-12-05　手動RCの並進・旋回切替を滑らかにする案を確認。既存の車体逆運動学は並進速度と旋回速度を同時に3輪へ配分できる。候補は右スティック上下を並進、左右を旋回として斜め入力を合成し、速度と角速度を制限付きで連続遷移させる方法。現在の斜め入力の解釈が変わるため、操作方針の確認後に現機の原点・極性で低速検証へ進む。実装・実機操作なし。

2026-12-05　mini PCの `~/Desktop/manual-rc-blended` で手動RC候補 `a56a911` を起動。既存ツリーのdfu-utilを指定して中央をソフト再起動し、無励磁のゼロ指令を駆動3基に各100周期適用。F405姿勢163件、assemblyエラー1件、motor_en=0を確認してOptions待ちに入った。起動段15 rpm、並進・旋回上限600 rpm。今回の起動で書込み・走行は未実施。次は現地のOptions操作から低速で直進・カーブ・その場旋回の遷移を確認する。

2026-12-05　手動RC機の初回Optionsは受理されて電源ONになったが、運転許可が成立せず約5秒で終了。F405並進・ヨーレート0、3輪の速度最大0.229 rpm・舵速度最大0.344°/sで、静止条件の閾値内。運転準備後に非中立のスティック状態を観測した。運転許可前のR1時系列はログにないため、入力の瞬間は特定できない。中央idle・motor_en=0を確認。次回はOptions後、運転許可が成立するまでR1を離し、スティック中立を維持する。

2026-12-05　手動RC再試行の中央USB再列挙直後に一度シリアル権限エラー。権限が通常に戻った後に再起動し、3基各100周期ゼロ適用、電源OFFからOptions待ち。現地操作で運転許可と初回舵合わせが成立し、15 rpm段で合成モードに入った。F405の無励磁確認は173姿勢、assembly 3件・orphan_fragment 12件。次は現地で切替の操作感と走行ログを確認する。

2026-12-05　並進・旋回合成の実車手動試行は舵合わせから約46秒で停止。450 rpm段、停止直前のF405は約0.60 m/s・35°/sで並進と旋回を同時に観測。ID3のREADYが許可あり・ACTIVEから許可なし・理由8（JOG_BUS）へ遷移し、他2基の直近READYは許可あり、F405は有効。ID3の直前CANヘルスは両バスのTEC/REC・bus-offカウント0で、JOG_BUSの発生源は未確定。中央idle・motor_en=0を約0.19秒後に確認。走行中のF405最大は1.546 m/s・152.63°/s。生ログはmini PCの候補ツリー `.local/manual-rc/20261205-014758-UjqiLG/`。次は過去のID3 JOG_BUS記録と停止前の診断を比較する。再起動していない。

2026-12-05　ID3 JOG_BUS停止後、ユーザー依頼で手動RCを再度Options待ちまで起動。中央idleで再起動し、3基各100周期のゼロ指令適用とmotor_en=0を確認。F405姿勢163件、assembly 1件・orphan_fragment 6件。mini PCの候補ツリー `.local/manual-rc/20261205-015012-vZSdyH/`。速度段は起動時15 rpm。次は現地のOptions操作から再開。

2026-12-05　ID3 JOG_BUS後の手動RC再走は600 rpm段でID3のSTATEが109.4 ms途絶し、drive_feedback_lostで全輪停止。ID1/2の最終STATE ageは各2.4 ms、F405は有効。ID3最終READYは許可あり、停止前のJOG_BUS通知は記録なし。停止0.154秒後に中央idle・motor_en=0を確認。直前の並進要求は約503 rpm、旋回成分約24 rpm。mini PCの候補ツリー .local/manual-rc/20261205-015012-vZSdyH/。2試行でID3に異常が集中したため、次はID3のCAN・電源経路とログを照合して切り分ける。再起動なし。

2026-12-05　ID3異常履歴を照合。12/04の従来120 rpm・3 m往復でもID3だけが3回JOG_BUSとなり、一部でC620側送信エラーカウンタ上昇を記録。コネクタ確認後の20 rpm・35 cm往復3回は完走。今回の手動2走ではID3の起動IDが最終受信まで同一で再起動の記録は見えず、後者はID3のSTATE・DIAG・CANヘルス・READYが先に途絶した。次は電源OFFでID3の中央CAN・C620側CANと給電経路を確認し、低速の同条件ログと比較する。今回はログ照合のみ。

2026-12-05　ID3停止2走のmini PC生ログ（手動・無励磁・再起動ログ、計6ファイル）を開発PCの .local/firmware/tests/2026-12-05_id3-manual-rc/ に複製し、元のSHA-256と全件一致。JOG_BUS理由8は駆動基板の中央向けFDCAN1側とC620向けFDCAN2側の複数の条件で共通。前回120 rpm往復にはID3のC620側送信エラー増加の証拠がある一方、今回の最後のCAN診断は両側0で原因側の断定不可。次は電源OFFでID3の両CAN・給電経路を照合し、再現時に両バスを同時収録する。

2026-12-05　手動RCの現地所感を次回の検討事項として記録。ユーザーから「ラジコンやっぱ楽しいが、直進性についてはまだまだ改善の余地がある」とコメント。次の評価では右スティック左右・左スティックが中立で前後のみを入力した区間を取り、速度段ごとにF405の方位変化・横ずれ・3輪の舵角と輪速差を確認する。別の検討事項としてID3の断続的な通信異常を継続追跡。今回の停止2走では中央側CANとC620側CANは未切り分け。生ログは .local/firmware/tests/2026-12-05_id3-manual-rc/ に照合済み。今回は記録のみ。

2026-12-05　手動RC保存2走を再生し、操作者の旋回成分ゼロ・R1保持の並進区間を抽出。区間開始後150 msから終了までのF405姿勢増分を、初期移動方向に対する方位変化の寄与と瞬間移動方向に直交する変位へ分解。1.754 m前進で横+62.2 mm（方位+57.3／直交+4.9 mm、方位最大5.15°）。別の2.593 m前進は横+56.5 mm（方位+21.4／直交+35.1 mm、方位最大0.70°）。4.755 m前進は横−14.8 mm（方位−39.2／直交+24.3 mm）。90°並進への入力区間は意図方向235.1 mm・直交75.0 mmで、方位寄与0.7 mm。手動移行区間と定常を混在させず、次は入力と各輪の実舵角を重ねて切替の寄与を確認する。床の独立測定なし、調整・走行なし。

2026-12-05　Optunaの利用状況を確認。Isaac SimとIsaac Labの両venvで5.1.0の1試行がCOMPLETE。既存Labキャンペーンは速度指令倍率を探索する。発進・制動ランプのOptuna接続は未実装。GPU試験は起動していない。

2026-12-05　ユーザー指定により並進の直進性改善は残タスクに移した。30 rpm上限の基準試験ランナーは無励磁確認後にOptions待ちまで立ち上げたが、実機走行前に終了し中央idle・motor_en=0を確認。次回は現行手動RCで低速の前進・後退の基準を採り、旋回入力ゼロでF405方位変化・横ずれ・各輪の実舵角と輪速差を比較する。ID3の断続的な通信異常と原因側の切り分けも残タスク。今回は走行・設定変更なし。

2026-12-05　終了時にmini PCへSSHで接続し、中央V2のidle・motor_en=0を再確認。OSのシャットダウンはsudoまたは対話認証が必要で、SSHからは実行されなかった。mini PCは稼働中。

2026-12-05 02:01 JST　Isaac LabのOptunaキャンペーンへ距離ランプ探索を追加。現行80/80 rpm/sと片側だけ50・100に変えた4条件を先に試し、以後は発進・制動を独立に探索。実機と同じランプ式を使い、別シード・同一レーンで現行と候補を照合して実機比較条件を生成する。Optunaの再開・判定3件、直動44件、SimSync夜間パスを確認。作業ブランチ codex/lab-distance-ramp-optuna（c43243b）をpush済み。[再現と引継ぎ](docs/testing/LAB_DISTANCE_RAMP_OPTUNA.md)。初回120 rpm・3 m・正逆6条件・12試行をユーザーsystemdへ登録。GPU空き待ち、Lab本走は未確認。出力は tmp/lab-distance-ramp-120-20261205/。

2026-12-05　夜間Simの運用を、問題と採点条件の固定→Optunaの並列探索→時間または完了試行数でSolの進捗レビュー→頭打ちはAstraで原因診断→必要なら制御を変更して同じ指標で再評価、の順に確定。現課題は上半身F405の衝突考慮済み可動範囲と任意座標指令の初期ファーム、並進の直進性、高rpm域の摩擦、加減速。並進8方向のOptuna評価とF405入力・実機共通の横ずれ補正式を追加し、Labのランプ試験に続けて実行するよう登録。Optuna・レビュー振り分け5試験、既存直動44試験、F405ネイティブコアの角度入力を確認。GPU待ちのためLab本走とAPI実呼び出しは未確認。上半身初期ファームと高rpm摩擦は個別試験の設計が次。作業ブランチ codex/lab-distance-ramp-optuna。[運用と4課題](docs/testing/NIGHT_SIM_WORKFLOW.md)

2026-12-05 21:11 JST　夜間Simの結果を確認。F405の定期直進は4,179組・16,716走で期限到達。Optunaの加減速と並進は各2試行がKitの非対話EULA設定漏れで失敗し、完了0件。SolのAPIレビューは両方で応答、Astraの頭打ち判定は未到達。現在のUbuntuはロード済みNVIDIA 580.178.04と更新済みモジュール／ライブラリ580.196.07の不一致でNVMLも失敗。次はGPUドライバ版を揃え、定期試験で使用済みのKit設定を一時サービスにも引き継いで再試行する。今回は再起動や試験の再登録はしていない。

2026-12-05　Kit設定を既存の受諾済み環境に揃えてCPU版Labの小バッチを実施。120 rpm・1.5 mで固定4組＋Optuna各2試行と別シードの6／8レーン照合を完了。加減速の最良は現行80/80 rpm/s。並進25°/mは集約スコア約8%改善も、180°時の横ずれ・輪速上振れと135°の停止誤差で実機候補に進まず。GPU復旧調査で、現行カーネル用の署名済みNVIDIAモジュールとライブラリはディスク上で580.196.07に一致。ロード中だけ580.178.04で、Ubuntuも再起動要求中。[小バッチ結果](output/sim-review/lab-small-batch-20261205.md)

2026-12-05 21:19 JST　ユーザーの条件に従い、Lab小バッチとGoogle Drive同期の終了、残りのsystemdジョブなしを確認したうえで開発PCを再起動。次のログインでNVIDIA照会とIsaac Lab環境のCUDA実演算を確認するユーザーサービスを有効化。結果は tmp/gpu-restart-check-20261205/result.json。夜間試験の既存予約は変更していない。

2026-12-05 21:52 JST　NVIDIA 580.196.07への更新後、CUDA実演算とIsaac Lab GPU小バッチ64/64走を確認。加減速の2試行では80/80 rpm/sが最良。並進25°/mは別シードの集約スコア約20%改善、輪速と停止時間の許容悪化幅を超過。120 rpmの並列数比較を12構成で実施。3 m・1×16はCPU 42.7秒、GPU 103.1秒、両方16/16。CPU 1×16で同条件の加減速Optuna各2試行と別シード64/64走も完了。次回は同条件で24試行・探索45分を上限に先行し、独立条件のGPU一括照合は1×128を基本とする。[実測と深夜条件](output/sim-review/lab-gpu-capacity-20261205.md)。

2026-12-06 00:13 JST　高rpm直進向けOptunaを定例F405の先頭に追加し、既存サービスを再起動。旧2ワーカーを比較組の区切りで停止し、4プロファイル×148組（592走）のSQLite整合を確認。再起動後は300〜1200 rpm正逆の高rpmステア探索が先行。朝6時までの残りを定例比較に使い、既保存組から再開する。実シムの小バッチは300／1200 rpmで6試行完了（固定5点＋TPE提案1点）、現行を上回る採用候補なし。試験途中の失敗を注入して条件別結果とSQLiteの再開を確認済み。[探索・採点条件](docs/testing/NIGHT_SIM_WORKFLOW.md)。

2026-12-06 00:20 JST　ユーザー意図に合わせ、先行する単独Optunaを終了してF405定例のワーカー1に探索を直接統合。既存4プロファイルとOptuna候補を同じ初期条件・乱数で比較し、8組をSQLiteに確定するたびにOptunaへ採点結果を返す。他ワーカーでは定例を並行継続。再始動時に既存592走を維持。実シムで17組、既存4プロファイル計68走と追加候補1走の波形保存・Optuna 2試行完了を検証。別途、途中再開、TPE提案、別条件16組の判定をテスト。定例の0時起動からこの統合経路を使う。[条件と保存先](docs/testing/NIGHT_SIM_WORKFLOW.md)。

2026-12-06 午後　定例本体の全比較組にOptunaを適用。全ワーカーが一つのSQLite試行履歴を共有し、従来の300〜1200 rpm・前後進・摩擦4種・初期舵角3種の定例96条件を1試行として朝6時まで継続する。途中再開時は候補割当と確定済み比較組を再利用。候補の別シード照合を定例4巡ごとに挿入する。通常の夜間起動経路で実シム3ワーカー・定例8組32走・追加候補2走を確認。96条件×2ワーカーの試行確定、再開、別シード照合は模擬結果で検証。次回タイマーは12月7日0時JST。[条件と保存先](docs/testing/NIGHT_SIM_WORKFLOW.md)。

2026-12-06 午後　同一計画の120／200 rpm・片道3 m、上半身なし実機6走とPhysX6走を照合。保存済み予測とUSD／制御ライブラリのハッシュ一致。20 rpm由来の+0.96°は120 rpmのLiDAR復路誤差を増やした。120 rpm LiDAR Run 2の往復から+0.48°を候補として選び、別のRun 3で往路／復路横位置MAE 17.8／13.3→4.1／4.8 mm。帰着床目印との横誤差17.5→22.1 mm。200 rpmはF405のみ比較し、往路13.7→7.0 mm／復路17.1→21.7 mm。120 rpmの輪速追従MAE中央値は実機5.25／シム4.79 rpm、舵角は0.105／0.107°。接地モデルは候補の採点まで。次は復路と静止帰着の差を独立位置基準で照合する。[波形](output/sim-review/sim-real-residual-20261206.png)。

2026-12-06 午後　SimSyncの採用モデルを通常予測と次の深夜比較の基準へ接続。現場・機体・駆動版・適用条件ごとに版を切り替え、旧版と採点根拠を保存する。候補比較で変更していないパラメーターを継承し、基準版が変わった比較の再採用を防止。CAD／制御ライブラリが変わった場合は公称モデルを使用して記録する。+0.48°は帰着・200 rpm復路の悪化により候補としてローカル保存。Workbench 60件通過。模擬の採用証拠を使う分離環境で、通常予測の実PhysXが対象条件に採用版、対象外に公称版を選ぶことを確認。[更新手順](docs/testing/NIGHT_SIM_WORKFLOW.md#simsyncの基準モデル更新)。

2026-12-06 午後　保存済み120／200 rpm往復の定速寄り区間（0.75〜2.25 m）で輪回転と外部位置を照合。120 rpm LiDAR Run 2の縦方向有効径66.752 mm（標準PhysX比0.9805）。別走LiDAR往復2区間の換算誤差31.4→3.0 mm、200 rpmのF405基準6区間は35.4→7.5 mm。120 rpmのLiDAR軌跡と車体向きの有効差は+0.73〜+0.84°。指令送信から対応STATE受信の中央値は各輪・各走で約19〜22 ms。ゼロ入力イベント以降のF405横位置変動は最大0.45 mm、床基準の停止中変位は未測定。モデル候補の値として保存。[比較図](output/sim-review/sim-real-roll-estimate-20261206.png)。

2026-12-06 午後　有効径66.752 mmと有効斜行角+0.48°を固定し、実測3輪の輪速・舵角とF405ヨーを入力して120／200 rpm・3 mの別5走を全往復再生。120 rpmのLiDAR別走では往路終端前後誤差71.4→11.5 mm、往路／復路の横位置MAE 22.1／19.6→7.8／5.1 mm。床目印での帰着の前後／左右誤差12.4／2.0 mm。200 rpmのF405別3走で往路横15.3→4.2 mm、復路15.9→15.8 mm。実測応答を与えた運動学の再生であり、入力指令から輪速・ヨーまでの予測は別途検証。基準モデルの採否は保留。[全往復波形](output/sim-review/sim-real-whole-replay-20261206.png)。

## 2026-11-07 開発端末へClaude Code導入
- 公式native installerでユーザー領域へ導入し、`claude --version`で2.1.319を確認。
- 現在は未ログイン。次は端末で`claude`を起動してアカウント認証を行う。実機・ファーム変更なし。
- 2026-11-07 04:02 追記: ID1へのdev7書込み（03:55、.local/firmware/deployments/2026-11-07_canable-rc-id1/035529/）はOpenOCD「open failed」でidentity段階に失敗、erase/writeは未実行でID1はdev6のまま。直後にセッションが落ちた。再開時lsusbでST-Link未検出・書込みプロセス残なし。現在ID1/2=dev6、ID3=dev7。次はST-Link再接続→ID1/ID2をflash-drive-unit.pyでdev7へ。
- 2026-11-07 追記: ST-Linkが再接続後もlsusbに出ず、ユーザー申告で故障疑い。CANable2(slcan /dev/ttyACM0)は認識しておりハブは正常。ID1/2=dev6、ID3=dev7のまま。代替はNUCLEO-G474RE搭載ST-LINKを外部SWDとして使う案を優先（FDCANブートローダーはBOOT0短絡・バス分離・新ツールが必要なため保留）。
- 2026-11-07 追記（中断）: ST-Link代替を調査。NUCLEO-G474RE搭載STLINKでの外部書込みはUM2505に公式手順なし・SB改造要で不採用（コネクタ形状でも不可とユーザー申告）。AN2606 Rev61 Table101よりG47xシステムブートローダーはUSART1/2/3・I2C2/3/4・SPI1/2・USB DFU(PA11/12)のみでFDCAN非対応→CAN書込み不可。残る代替はUSART2(PA2=TX/PA3=RX、GH6の5/6番)＋BOOT0 TP短絡＋3.3V USB-UART（またはTeensy中継）だが未着手。ユーザー一旦離席。状態: ID1/2=dev6、ID3=dev7、書込み/試験runnerなし。次は新ST-Link入手またはUART経路の選択。

## 2026-11-16 Claude: 各基板の堅牢・冗長制御 設計案
- ユーザー要望「より堅牢かつ冗長な制御を各基板に」「カスケードとか監視とか」。回答: 異常検出時は制御停止（舵角保持・wheel減速→出力OFFラッチ、明示再ARMのみ）、堅牢化と監視は同一リリース。
- 新規 `docs/control/UNIT_ROBUST_REDUNDANT_CONTROL.md`: L1位置→L2速度(PI+FF+DOB)→L3 C620電流のカスケードと帯域分離、操舵優先配分、解析的冗長(AMT vs モーター積算角、C620 rpm vs ロータ角差分、電流指令 vs 実電流)と性能監視(駆動ストール等)、WARN/STOP/TRIPの重大度。しきい値は初期案。
- **設計案のみ・実装待ち（ユーザー指示）。** Codexが同時にunit_controller/RC dev8–9/ADRを更新中のため既存ファイルは変更せず、ADR追記・PROJECT_DOCUMENT_INDEX登録・実装はCodex作業のcommit後。
- 追記: ユーザー方針「高応答性を確保し、制御で個体差を吸収するのが理想」を設計書§0.1/§2.5へ反映。2自由度制御（共通規範モデル＋公称逆モデルFF＋Flash保存の個体同定補正＋範囲制限つきDOB/オンライン適応）、FB/DOBのパラメータは全基同一。補正量の張付きと規範モデル追従誤差を監視R6/R7に追加。引き続き設計のみ、実装待ち。

## 2026-11-16 mini PC操作停止の遅延計測
- RC runnerへ任意のhost処理時間記録を追加、回帰テスト成功。出力OFFで計15000周期を計測したが、停止時の57.5ms送信gapは未再現。詳細と現在の計測付き10%操作待機はfirmware/PROGRESS.md末尾。FWは全3基dev9、実機原点の追加変更なし。
- 2026-11-16追記（Claude）: ステア＋移動同時操作の阻害原因（PC bridgeが最終目標角で全輪停止、FWの15deg硬切替/余裕なしguard）を修正、指令上限を方向キー→/←へ、`scripts/check.sh`で全テスト＋ARMビルド一括化。詳細firmware/PROGRESS.md同日節。FW未書込み・実機未検証。堅牢/監視coreは未着手。

## 2026-11-16 Claude: 駆動制御の大幅改善（RC dev10→dev13、接地走行）
- 原因修正: PC bridgeが最終目標角で全輪停止していた不具合（ステア＋移動不可）、FWの15deg硬切替→cos補正、低速固着（駆動FF＋stuck Ki boost＋onset clamp見直し）、PCログ同期書込みによる56ms送信空き→非同期化、**ID2の駆動極性逆（個体設定drive_polarity）**＝これまでのID2重い/急落の主因。
- 追加: 最遅輪同期、平行性チェック、高応答profile（操舵270deg/s・1440deg/s²、wheel 1000rpm/s、unit guard2倍）、右スティック横のその場旋回（主軸＋ヒステリシス＋150ms＋低速時のみ姿勢切替）、指令上限→/←、バスオフ時の停止ラッチ＋通信復帰、CAN健全性フレーム0x2E0+id、stick値ログ。
- 接地結果（dev11 r03）: 同時操作29s/35s、wheel誤差p50 8〜11rpm、固着ほぼ0、駆動電流約1/3。dev12で最大約1180rpm・操舵誤差p95 1.2〜3.6deg。
- ビルド/テスト: `scripts/check.sh` 一括（firmware host CTest10本・central CTest・Python・ARM）、`drive_can.c`のLinux gccビルド不具合修正。
- 残課題: ID3のCAN（dev12でバスオフ、dev13でTEC0のままJOG_BUS）、センサーFB（部品待ち）、設計書 `docs/control/UNIT_ROBUST_REDUNDANT_CONTROL.md` の監視core未実装、浮上時dev11 FF overshoot未確認。現Flash全3基dev13（tag 4b498a81）。詳細firmware/PROGRESS.md。

### 2026-11-18 作業の区切りでGit同期

- ユーザーの希望に合わせ、キリの良い区切りで進捗と関連変更をコミットし、作業ブランチを `origin` にプッシュする手順を `AGENTS.md` に追記。
- 次の作業から、区切りごとにこの手順で同期し、ブランチ名とコミットIDを共有する。

## 2026-11-20 中央基板組込み後の監視確認

- ユーザーから中央基板組込みの報告を受け、mini PCでUSB機器とCANインターフェースの列挙を確認。USB CDCで見えたのはHokuyo LiDARのみ。Teensy、USB-CANアダプタ、SocketCANインターフェースは検出されず、実機の受信・状態読戻しは未実施。
- 設計上はコイル許可信号と非常停止ループを監視できる。中央基板に主接点専用入力はなく、駆動側C620応答は補助診断。詳細は [中央基板要件](docs/electrical/CENTRAL_BOARD_REQUIREMENTS.md) と [USBモニター仕様](docs/communication/TEENSY_USB_MONITOR_V1.md)。
- 次はTeensyの制御電源とmini PCまでのデータUSB接続を確認。認識後にFlash識別を読み、現行版で取得可能なCAN1（ODOM）・CAN2（LED）・CAN3（駆動3基）とコイル許可・非常停止入力を観測する。今回は駆動・励磁指令の送信や書込みは行っていない。
- 同日訂正: 現物の中央はユーザー確認でSTM32G474REのCANハブに変更済み。mini PCでSTMのUSB DFU（0483:df11）を認識。上記Teensy向け監視仕様・ピン割当は旧構成。現checkoutの中央回路図と `01_Central_CAN_Hub.zip` の製造記録も旧Teensy版。新ハブの回路図・ファームの所在確認待ち。DFUではCAN・コンタクタの状態読戻しは未実施、Flash書込みなし。

## 2026-11-20 Claude: ラジコン操作へODOM（gyro融合pose）フィードバック
- 中央V2デバッグ（Codex）と干渉しないよう、PC側だけで実装。F405 config5のpose 0x304を中央V2 USB経由で受け、直進時のヘディング保持と旋回角速度の閉ループを追加（`--odom-feedback`、既定OFF）。旋回モデルの符号は最初の旋回で自動確認するまで補正しない、発散/逆符号ならセッション中OFF、ODOM途絶時は従来の開ループ。
- `scripts/check.sh` 全PASS。実機走行・書込みなし。詳細はfirmware/PROGRESS.md同日節と `docs/communication/CANABLE_RC_V2_BENCH.md`。
- 次: CANableと中央V2を同時接続し、低速で旋回→直進して効果を比較。
- 2026-11-20追記: ユーザー了承で、yawフィードバック制御則を中央G474とmini PCで共有するC++ core（`central_firmware/src/control/yaw_feedback`）へ移行。Pythonはwrapperのみ、check全PASS、ADR追記。中央V2ファームへの組込みは、CANable→中央V2移行（作業中）の構成確定後。

## 2026-11-20 Claude: オドメトリ1m信用度テストの準備
- ラジコン走行で1m×5往復、区間ごとにメジャーで実距離を測って比べる手順とツールを用意（`docs/testing/ODOMETRY_1M_TRUST_TEST.md`）。端点の規則は事前固定（600mm確認の事後選定を避ける）。校正ではなく信頼度の確認。
- 実施は、中央V2のUSB（Codex作業中）と駆動経路が使えるようになってから。

## 2026-11-20 接地試験中のHokuyo単体測距
- mini PCでUTM-30LXのUSB永続パスを確認。既存のROS 2 Humble環境が現端末に見つからなかったため、HokuyoのUSBポートに限ってSCIP 2.0で直接試験した。駆動指令の送信なし。
- 99スキャンを取得し、各1081点、センサー時刻から約40.4 Hz（23〜26 ms間隔）。全スキャンの応答・データのチェックサム一致。正面は1311〜1334 mm。終了時にQT成功応答を確認。
- 次は表示を用意し、車体停止中に既知距離の物体を置いて距離と位置の変化を確認する。走行中の測距・障害物判定は未評価。

## 2026-11-20 Hokuyo 2Dスキャンビューア
- `tools/linux/lidar_viewer.py` を追加。USB直接入力とROS 2 LaserScan購読で距離と角度の描画処理を共有。mini PCのローカルブラウザで距離リング、表示半径、一時停止、入力周波数、点数、正面距離を表示する。
- UTM-30LX実機とChromiumで約40 Hz、1081点/スキャン、点の描画、半径変更、表示停止と再開を確認。公式urg_node2への移行手順はdocs/software/HOKUYO_LIDAR_SETUP.md。
- 次はROS 2環境で公式ドライバを起動し、/scan購読とRVizとの方向・距離の一致を確認する。

## 2026-11-20 mini PCにROS 2 Jazzyと公式Hokuyoドライバを導入
- Ubuntu 24.04のユーザー領域 `.local/ros2` にJazzy・RViz2を導入し、北陽電機公式 `urg_node2` をビルド。ドライバは公式ソースを維持し、C++17と `unistd.h` のビルドフラグで調整した。
- UTM-30LXをUSBで接続してノードをactiveにし、 `/scan` で約39.9 Hz・1,081点/スキャン・frame `laser` を受信。ローカルブラウザ用ビューアはROS入力で稼働中。再起動手順はdocs/software/HOKUYO_LIDAR_SETUP.md。
- 次は車体停止中に既知距離の物体を置き、距離・向きと車体の映り込みを確認する。

## 2026-11-20 ODOM接地ログをROS 2 Jazzyで変換・再生
- `tools/linux/odom_rosbag.py` を追加。Central V2の接地ログから有効な `0x304` を `/odom/replay` のMCAPへ変換し、取得間隔とROSの座標・SI単位を保存する。
- 往復接地ログ57.765秒・5,772件を全件照合し、位置・姿勢・速度と時刻を確認。Jazzyのbag playとtopic echoで購読を確認。別途ライブ `/scan` を5.367秒・215件記録し、MCAPの内容を確認した。
- bagは `.local/ros2/bags/`。ライブODOMは未接続。次は中央USBの既存所有プロセスからODOMをROS側へ渡し、クロック対応とLiDAR取付TFを確認する。

## 2026-11-20 接地往復ログの軌跡を可視化
- 同じODOM往復ログ5,772件を出発時の車体座標に変換し、同一縮尺の前後・左右プロットで表示。時間選択で推定方位を確認できる。
- ODOM推定では最遠1.020 m、終了点は出発点から約1.4 cm。床の実測を使った誤差評価は別。ライブ軌跡表示は未実施。
- ブラウザ表示を始動位置 (0, 0) のXY座標へ変更。ODOMの軸を保ち、X/Yを同じ縮尺のmで表示。終了点は (0.0129, 0.0045) m。mini PCのローカルビューアはポート8768。

## 2026-11-20 ROS 2自己位置推定とXYビューア接続設計
- 始動位置を表示原点に固定する仕様、REP 105のTFと配信担当、取得時刻・世代、ブラウザの共通姿勢入力をdocs/software/ROS2_LOCALIZATION_AND_TRAJECTORY.mdへ記録。
- 現在はHokuyoの /scan とODOMの記録再生まで。次は共通描画の実装と、中央USB所有プロセスからのライブODOM分岐、取付TF・クロックの実測。

## 2026-11-20 Claude（Codexから引継ぎ）: 直進時の操舵振動を修正
- ヘディング保持中の3.5Hz操舵振動は、PC側の操舵軌道生成器（時間最適型）がゆっくり動く目標を追うときのリミットサイクルと特定。小誤差だけ線形追従する方式を追加し、実機ログ入力のリプレイで操舵レートの揺れを約1/8〜1/12に低減。大きな舵角変化の応答は従来と同等。接地での再試験は未実施。詳細firmware/PROGRESS.md。
- 2026-11-20追記: 走行ログ形式v1（`docs/software/RUN_LOG_FORMAT.md`、`tools/linux/runlog.py`）。生ログを正本として残し、同定用の信号CSVとAI用の小さな要約（9KB/40s走行）、範囲指定の取り出しを用意。既存ログも変換可。
- 2026-11-20追記（接地r02）: 操舵軌道の修正後、直進往復で操舵の3.5Hz振動が消えた（送信軌道の操舵レート揺れ12〜36→1〜5deg/s、操舵誤差p95 約2°→約0.2°）。車輪電流のピークも低下。ヘディング保持は補正上限（10%）に張り付く時間が長く、次は上限の見直し。
- ユーザー訂正に合わせ、往復試験の軌跡ビューアは始動前方を+Y、右を+Xとする試験表示に変更。元のODOM座標・bagは変更なし。折返しY=+1.020 m、終了X=-0.0105 m、Y=+0.0088 m（ODOM推定）。
- 2026-11-20追記（接地r04）: ヘディング保持に積分を追加し、1m直進の向きのずれが ±1.1〜1.7° → ±0.03°、横ずれが 15〜26mm → 5〜8mm（ODOM）。残りは走り出し直後の約1°の過渡と、車輪自体の揺れ。

## 2026-11-20 Claude: 壁＋LiDAR評価と監視付き自動直進ループ（Codexへ引継ぎ）
- LiDARで壁までの距離・角度（向き）・進路上の空きを測る環境と、パラメータを試行ごとに変えて直進往復を自動で繰り返すループを実装。人がOptionsで励磁、○とE-stopで監視、逸脱時は即停止・励磁OFFで自動再開なし。採点と次の計画案まで自動。
- 自動走行の実機試験は未実施。前進方向1.02mに物体があるため、空きを作ってから初回は低速・短距離で。手順と引継ぎは `docs/testing/AUTO_STRAIGHT_LOOP.md`。

## 2026-11-20 Codex: LiDARゲイン調整の引継ぎと走行前確認
- 停止中にHokuyoの `/scan` とDualSenseのOS認識を確認。前方空きは約1.01 m。左壁は検出時に約1.24 m、法線約88°で、10スキャン目を表示するsurveyでは候補が出ない回もあった。自動ループ関連の単体テスト12件成功。
- 既存の20 rpm、約1 m往復の現行PI（Kp 1.0、Ki 0.5）では区間終点の方位変化がODOMで−0.03°／+0.03°、保持誤差p95は0.97°／1.21°。初回の比較基準として20 rpm・片道0.5 mの現行PI計画をローカルに用意した。
- 前方1.4 m以上、復路の空き、LiDARから車体前端までの実測、現地監視が揃ってから初回走行。走行後に壁の角度・距離とODOMの過渡を照合し、Kpの変更を判断する。今回の走行・励磁・Flash書込みは未実施。
- 左壁設置後の停止測定では157/157スキャンで壁を追跡。平均距離0.391 m、法線87.03°、標準偏差0.57 mm／0.057°。走行監視の前方通路（左右±0.35 m）に左端付近の反射が入り、前方空きの最小が0.657 mとなった。左壁の平行・横位置を調整して再測定し、車体前端実測と現地監視を確認してから基準走行する。

## 2026-11-20 Codex: LiDAR監視付き直進の初回実機往復
- 初回は自動ループにODOMのXYが渡らず、2回目は運転状態機械の中立R1入力が不足して往路タイムアウト。両回とも終了時に中央idle・励磁OFFを確認。デコード済みXYと有効フラグの確認を追加し、各区間開始前に150 msの中立R1入力を供給。自動走行・ODOM関連テスト21件成功。
- 修正後、操作者のOptionsと現地監視で20 rpm・片道0.35 mを1往復（Kp 1.0、Ki 0.5）。LiDARが車体前端にあるとの現地確認をもとに前方停止距離を0.25 m、左壁の初期方位を65°に設定。ODOMで折返し0.346 m、復路の停止指令時は原点手前0.004 m。計画完了・中央idle・励磁OFF確認。Flash書込みなし。
- 左壁による方位変化は往路+0.44°／復路−0.31°、壁距離の生の差は−14.6／+10.9 mm。壁法線が約87°なので壁距離差には前後移動の投影が含まれる。ODOM横変位は+1.4／+3.1 mm、保持誤差p95は1.02°／1.15°。駆動STATEに2件のログ間隔警告あり。次は同条件で再現を取り、Ki 0.5を固定してKp 1.25のみ比較する。走行ログはGit外。

## 2026-11-20 Codex: Kp交互比較の前方監視停止
- 20 rpm・片道0.35 m、Ki 0.5でKp 1.0と1.25を交互に2往復ずつ計画。初回往路の約0.22 mで前方反射0.236 mを検知し、停止閾値0.25 mにより終了。中央idle・励磁OFF確認。完走データとゲイン比較結果は未取得。
- 停止時の反射は車体座標の左約0.35 mに集中し、左壁の当てはめと整合。監視範囲と停止閾値を維持し、左壁を外側へ移動・機体を開始位置に戻して再測定してから比較を再開する。
- 左壁を約0.48 mへ移動後、前方空き約0.76 m、停止距離0.25 mで再開。20 rpm・片道0.35 mをKp 1.0／1.25交互に各2往復、合計4往復完走。中央idle・励磁OFFを読戻し。Ki 0.5を固定。
- 各4区間の平均はKp 1.0／1.25の順に、方位保持誤差p95 1.058／0.955°、LiDAR端点方位変化の絶対値0.301／0.389°、横変位の絶対値7.82／7.21 mm（同じ静止窓のODOM前後変位で壁傾きを補正）、最大ユニット操舵レート標準偏差9.52／9.71°/s。駆動STATEに最大約0.47秒の記録間隔警告2件。Kp 1.25は過渡誤差と端点方位にトレードオフがあり、既定値はKp 1.0を維持。次の比較ではKpを固定してKiを一因子として調べる。

## 2026-11-20 Codex: Ki交互比較4往復
- 20 rpm・片道0.35 m、Kp 1.0固定でKi 0.5／0.65を交互に2往復ずつ完走。前方停止閾値0.25 m。終了後に中央idle・励磁OFFを読戻し。
- 各4区間の平均はKi 0.5／0.65の順に、LiDAR端点方位変化の絶対値0.297／0.199°、方位保持誤差p95 1.041／0.984°、横変位絶対値8.04／8.38 mm（同じ静止窓のODOM前後変位で壁の傾きを補正）。駆動STATEの記録間隔警告2件、最大約0.56秒。
- Kp 1.0・Ki 0.65を次の確認走行の候補にする。現行コードの既定ゲインは未変更。次は距離を確保した上で、長めの直進でも端点方位の改善を再現できるか確認する。生ログはGit外。

## 2026-11-20 Codex: 片道45 cmでKi比較を再確認
- 前方空きの停止時最小0.745 mを確認し、停止閾値0.25 mを維持。20 rpm・片道0.45 m、Kp 1.0固定でKi 0.5／0.65を交互に2往復ずつ完走。監視ログの前方最小0.309 m。中央idle・励磁OFF確認。
- 各4区間の平均はKi 0.5／0.65の順に、方位保持誤差p95 1.057／0.999°、LiDAR端点方位変化の絶対値0.321／0.343°、壁の傾きをODOM前後変位で補正した横変位絶対値9.23／8.89 mm。駆動STATEの記録間隔警告2件、最大約0.46秒。
- Ki 0.65の走行中の誤差低減は35 cmに続いて確認。35 cmで見られた端点方位の改善は45 cmで再現せず、既定ゲインはKp 1.0・Ki 0.5のまま。次は試験場の前後距離を確保して、より長い往復で比較する。生ログはGit外。

## 2026-11-20 Codex: 20／30 rpmの初回LiDAR比較
- Kp 1.0・Ki 0.5、片道0.35 m、前方停止0.25 mで20／30 rpmを各1往復完走。2巡目の20 rpm往路約0.16 mで前方反射0.235 mを検出し停止。反射は車体左0.349 mにあり左壁側と整合。中央idle・励磁OFFを読戻し。左壁移動と開始位置への復帰を依頼した。
- 完走した各1往復の保持誤差p95は20 rpmで1.05／1.09°、30 rpmで1.66／1.71°。LiDAR端点方位変化は+0.21／−0.29°、+0.64／−0.82°。車輪速度リップル最大標準偏差は4.41／3.97 rpmから5.96／6.34 rpmへ増加。駆動STATEに記録間隔警告2件。再測定後に30 rpmで再現性を確認する。

## 2026-11-20 Codex: 試験機体の横位置合わせを準備
- 既存自動試験に右方向1回のみの位置合わせモードを追加。10 rpm以下・15 cm固定、実舵角が揃うまで車輪速度ゼロ、右方向のLiDARとODOMの移動量・方向を監視。操作者のOptionsで開始し、区間後は励磁OFF。関連テスト22件成功、位置合わせの実機走行は未実施。
- 待機中の右側LiDAR最短反射は約0.264 m（センサーから後ろ0.14〜0.15 m）。現地から物と機体の映り込みの報告があり、反射を除外せず励磁前に待機。右方向の停止距離0.35 mと移動分0.15 mを確保できる場所で再測定する。

## 2026-11-20 Codex: 機体移動後の20／30 rpm比較と横ずれ評価
- ユーザーが機体を移動。停止時の前方空き最小1.041 m、左壁約0.493 mを確認。片道0.35 mで20／30 rpm各2往復、計4往復完走。終了時に中央idle・励磁OFFを確認。駆動STATEの間隔警告1件。
- 各4区間の平均は20／30 rpmの順に、方位保持誤差p95 1.046／1.588°、LiDAR端点方位変化の絶対値0.374／0.928°。30 rpmの往路では壁距離が約11 mm縮み、うち約8〜9 mmは壁と始動時の向きの角度差で説明できる。補正後の車体左向き変位は30 rpm往路+2.5／+2.7 mm、復路+11.4／+11.2 mm。
- runlogで壁距離から同じ静止窓のODOM前後変位の法線投影を引き、自動採点の横変位に使用。従来ログの再変換と関連テスト18件を確認。次は始動時に左壁へ平行に向けた条件で比較し、残る復路の左寄りを評価する。旋回制御の追加・実機試験は未実施。

## 2026-11-20 Codex: 30→32→35 rpm段階試験
- 現行Kp 1.0・Ki 0.5、片道0.35 m、前方停止0.25 mで30・32・35 rpmを各1往復完走。前方監視の最小0.684 m、終了後の中央idle・励磁OFFを確認。初期旋回は未投入。
- 速度順にLiDAR端点方位変化（往／復）は+0.89／−1.17°、+1.19／−1.34°、+1.41／−1.52°、補正後の左向き変位は1.5／10.5、3.9／11.1、5.2／10.6 mm。保持誤差p95は1.63／1.51、1.87／1.74、1.96／1.83°。最大車輪速度リップル標準偏差は各7.15、7.42、8.24 rpm。駆動STATEの間隔警告2件。
- 速度とともに方位誤差が増える傾向。次は運転開始時の壁平行合わせを入れた条件で35 rpmを再評価し、誤差を切り分けてからさらに増速する。

## 2026-11-20 Codex: 35 rpmでKi比較、37／40 rpmへ増速
- 片道0.35 m、Kp 1.0、前方停止0.25 m。35 rpmでKi 0.5と0.65を各1往復、続けてKi 0.5の37・40 rpmを各1往復、全4往復完走。前方最小0.690 m、停止後中央idle・励磁OFF確認。駆動STATEの記録間隔警告2件。
- 35 rpmのKi 0.5→0.65でLiDAR端点方位変化は+1.30／−1.52°→+1.06／−1.32°。方位保持誤差p95は1.91／1.81°→1.91／1.80°、補正後の左寄り4.6／10.9 mm→3.6／13.0 mm。Ki 0.65は35 rpmの候補、既定値は維持。
- Ki 0.5の37／40 rpmでLiDAR端点方位変化は+1.48／−1.75°、+1.70／−1.88°、方位保持誤差p95は1.99／1.95°、2.12／2.07°。自動試験の上限40 rpmに到達。次は35／40 rpmでゲイン効果を再現確認する。

## 2026-11-20 Codex: 直進の横ずれ比例補償
- セッション始動時の直線を往復共通の基準とし、ODOM横変位に応じて車輪方向を±6°以内で補正。復路で操舵角補正の符号を反転。試行の `lateral_kp_deg_per_m` で指定、既定0。既存の方位保持・停止条件を使い、操舵補正をログへ記録。関連テスト14件成功。
- 20 rpm・片道0.35 m、方位Kp 1.0・Ki 0.5固定で、横補償0と150°/mを交互に各2往復。全4往復完走、中央idle・励磁OFF確認。補償時の操舵補正最大約1.44°。
- LiDAR壁傾き補正後の往復合計は、補償なし+6.8／+5.6 mm、あり+5.0／−6.7 mm（正は左）。一方、始動直線に対する停止時ODOM横位置は+0.9→+3.9→+5.8→+8.5 mmと増加が残った。試行順で初期横位置が異なり、効果は未確定。次は試行ごとに始動位置を揃えて比較し、LiDARとODOMの差を確認してから既定化・増速を判断する。

## 2026-11-20 Codex: 直進試験の効果レビュー
- 自動LiDAR試験ログ12セッション、完走30往復を確認。以前の約1 m接地ログでは、操舵軌道の修正で最大ユニットの操舵レート標準偏差が24.1／34.7→6.9／5.9°/s（20 rpm、往／復）。PI導入後の20 rpmではODOM端点方位変化の絶対値が約1.1〜1.7°→0.03°。試験条件を変えた前後比較で、反復A/Bは未実施。
- LiDARの同条件比較ではKp 1.25は走行中の方位保持誤差を減らし、区間端の方位ずれが増えた。Ki 0.65は20 rpmの35／45 cmで走行中の保持誤差が約0.06°減少。区間端の改善は35 cmと35 rpmで観測したが、20 rpm／45 cmでは再現せず。現時点で既定のKp 1.0・Ki 0.5を維持。
- 補償なしの30 rpmは片道35 cmの再試験2往復で各約14 mm左寄り。35→40 rpm混合セッションでは4往復で壁ベースの区間横変位和約70 mm、始動線基準のODOM終点約48 mm。壁ベースは各区間の局所軸で求めた増分の和。40 rpmは完走を確認した試験速度。
- 横補償150°/mは20 rpmで操舵が実際に作動したが、OP順序と開始時の横位置が異なり改善量は未確定。次は30 rpm・同一初期位置と壁平行の条件で補償のオン／オフを揃えて比較。暫定合格案は同設定4往復後の累積横ずれ15 mm以内、補償なしより半減、途中の最大横ずれと方位誤差も併記。既存の横逸脱80 mmは運転停止条件。

## 2026-11-20 Codex: 現行制御で中央V2手動ラジコンを構成
- Claudeの30往復レビューと改善候補は `docs/testing/AUTO_STRAIGHT_LOOP.md` に保持。今回は中央V2経由のDualSense手動モードと `tools/linux/manual_rc_session.sh` を追加。Optionsで1回励磁、R1で手動操作、○・非常停止・接続断・ODOM失効で終了する。前後運転は現行の方位PI、旋回は既存の低速補正、車輪上限20 rpm。
- 関連テスト49件成功、起動シェル構文確認。無励磁チェック初回はID3再起動検出で停止、再試行は3基でゼロ軌道各100件とODOM受信・励磁OFFを確認し、手動モードのOptions待ちまで到達。ファームの書込みなし。手動接地での操作・停止は次の確認項目とする。
- 初回の手動接地ではOptions・R1前進・方位保持の作動と、○による終了／中央idle・励磁OFFを確認。十字キーで表示だけが変わり実上限20 rpmが据え置かれていたため、手動モードで設定車輪上限に対する速度段へ修正。起動10 rpm、十字キー1操作あたり2 rpm、範囲2〜20 rpm。右スティック左右のその場旋回にも同じ上限を適用。
- 修正版は関連テスト50件通過。無励磁ゼロ軌道とOptions待ちを実機確認。横ずれ補償と次回の改善案は手動走行で未投入。

## 2026-11-21 Codex: Claudeの角速度ループと学習FFを手動RCに接続
- Claudeの共通C++コア（63994fb）を踏襲。手動RCに `rate-ff` 選択を追加し、既存の直進PIに角速度ゲイン1.5・学習率0.5/sを追加。学習比率0で各セッションを開始し、前後直進の停止をまたいで保持。引数なしは従来PIで比較可能。
- `scripts/check.sh` 全PASS、Python 81件。駆動3基の無励磁100周期とODOM 168件・復号エラー0を確認し、rate-ff選択でOptions待ちまで実機確認。中断後中央idle・励磁OFFを読戻し。励磁走行とFlash書込みは未実施。次は監視付きA/Bで新制御の実機効果を確認する。
- 枠を使う自動比較は励磁前に中止し、手動 `rate-ff` に切替。手動ランチャの車輪上限を20→30 rpm（開始15 rpm、3 rpm刻み）に変更。30 rpm設定で無励磁チェックとOptions待ちまで確認後、1200 rpmの要望を受け中断し、中央idle・励磁OFFを読戻し。手動の新制御走行は未実施。
- 1200 rpmは既存高速要件の車輪出力目標。現行PCランナー上限は40 rpm、中央V2の現行RCイメージの中継上限は45 rpm。高速の実機運転はPC・中央の版変更と段階的な検証が必要。Flash書込みなし。

## 2026-11-21 Codex: 600 rpmを選べる手動RC試験モード
- 中央V2の600 rpm中継版を導入し全Flash読戻し一致、駆動3基の無励磁確認。中央の通知値をPCで照合し、600 rpm手動モードで15 rpmから段階的に選択。合成後の各輪指令も選択された上限で制限し、旋回は30 rpm上限。ランチャの引数省略時は30 rpm。
- `scripts/check.sh` 全PASS、Python 82件。中央600 rpm版の導入記録は `firmware/PROGRESS.md`。600 rpm選択の手動ランナーはOptions待ちまで実機確認。
- 600 rpm手動接地試験を1セッション実行。CAN車輪指令の最大はID1/2/3で600.0／555.3／579.3 rpm、同じセッションの実測ピークは644.8／620.3／631.7 rpm（各最大の時刻は個別）。ODOM並進速度ピーク2.24 m/s。手動旋回の指令上限30 rpmをログで確認。
- 600 rpm設定中の後退区間で方位保持目標約170.0°からの偏差が10°に達し、自動終了。中央idle・励磁OFFを読戻し。600 rpmは指令到達と走行を確認した値で、速度追従・方位保持の合格は未達。次は低い上限で前後の速度ステップを分離し、単輪ごとの指令／実測と減速・方位過渡を比較する。生ログはGit外 `.local/manual-rc/20261121-000845-lxKcGt/`。

## 2026-11-21 Codex: 手動の最高速・減速計測モード
- `manual_rc_session.sh rate-ff 600 top-speed` を追加。人のR1・前進入力で1回走行し、R1解放後は再駆動せず静止まで計測して終了。ODOM速度の瞬間ピーク・0.5秒持続速度・解放時速度・静止までの変位と時間をログ化する。テレメトリを使った計測の単体テストを追加。
- `scripts/check.sh` 全PASS、Python 83件。中央600 rpm版で無励磁チェックとOptions待ちを確認。
- 直前の600 rpm手動ランの旋回は上限30 rpm、ODOM角速度ピーク24.7〜32.8°/s、実指令から3°/sを超えるまで0.28〜0.56秒。旋回上限と、モード切替待ち・実舵角が揃うまでの時間を区別する。最高速計測は前進専用。
- 再起動後の最高速モードで、Optionsによる励磁要求・アーム、15 rpm上限で前進（ODOM速度ピーク0.068 m/s）、R1解放での終了を実機確認。R1解放時には既に静止していたため、減速距離の実測は未取得。終了後に中央idle・motor_en=0を読戻し。主接点は専用監視なし。
- 終了時の舵姿勢に左右されないよう、手動開始時に前進姿勢への舵合わせを追加。Optionsでアーム後、最初の中立R1で車輪駆動ゼロのまま合わせる。3輪の実舵角±5°以内を150 ms保持し、スティック中立で `manual_steering_ready`。5秒で揃わなければセッション終了。通常手動と最高速モードに共通。
- 関連テスト30件成功。最高速モードの15 rpmでアーム→舵合わせ完了→前進→R1解放を実機確認。前進開始前の車輪指令は0、終了後中央idle・励磁OFF。大きく舵が残った状態からの再試験は未実施。
- 旋回後に○で終了し、前進姿勢に対してID1/2/3が−30.2／+30.0／+90.0°残った状態で再起動。中立R1で舵合わせし、完了時−0.82／+0.47／+0.97°、15 rpm前進直前−0.03／+0.47／+0.53°。アームから前進までの1791軌道すべて車輪指令0。R1解放で正常終了し中央idle・励磁OFFを読戻し。ユーザーからID1の機械的原点ずれの疑いあり。エンコーダ上は前進目標−60°に追従しエラー0。現物の原点確認はジグ基準で読取り、保存値は今回変更していない。

## 2026-11-21 Codex: ID1再校正後の600 rpm再試験と1200 rpm版導入
- ID1再校正後の現地監視付き手動運転で車輪指令600 rpm、車輪計測ピーク約641 rpm、ODOM並進ピーク約2.21 m/sを再確認。走行指令300 rpm以上の方位保持誤差は最大約3.95°、○で正常終了。各ピークは別時刻。生ログはGit外。
- 1200 rpm中継版の構成・書込み・無励磁読戻しを完了。PCで750／900／1050／1200 rpmの段を追加し、600 rpm超の設定は前進計測モードでのみ選択可。起動は15 rpm。`scripts/check.sh` 全PASS、Python 84件。750 rpmを最初の増速試験として準備した。
- 1200 rpm版で750 rpm段の前進計測を実施。最大輪指令636.4 rpm、実測ピーク637.5 rpm、ODOM瞬間2.080 m/s・0.5秒持続1.467 m/s。R1解放時は静止済みで減速距離未取得。750 rpmおよび1200 rpmへの到達は未確認。
- ユーザー指摘の旋回・斜め入力は前進専用モードで抑制されていた。通常手動（600 rpm上限）へ切り替え、旋回モード・ODOM角速度ピーク約31°/sと、斜め入力の受理を実機ログ確認。1200 rpmの中継版は導入済み。600 rpm超の試験と通常手動は別モード。

## 2026-11-21 Codex: 旋回45 rpmと高速通常手動
- 750 rpm設定の前進専用で旋回・斜めが無効とのユーザー指摘を受け、600 rpm超の上限を通常手動でも選択可能にした。斜めと後退を600 rpm以下とし、高速前進から斜めを入力した場合は実測・直前指令が600 rpm以下になるまで前進舵姿勢を維持。その場旋回への切替には既存の車輪15 rpm未満判定を使い、旋回上限を30→45 rpm。
- `scripts/check.sh` 全PASS、Python 85件。750 rpm設定の通常手動で旋回45 rpm指令、ODOM角速度ピーク約39°/s、斜め入力受理、並進車輪指令ピーク約671 rpmを実機ログ確認。橋渡し用ファームの追加書込みなし。750 rpmより上の接地走行は未確認。

## 2026-11-21 Codex: 旋回後の前進復帰と750 rpmの再試験
- 旧750 rpm手動ログで旋回後、ID3が前進舵角へ戻る途中から加速し、その後に車輪速差と方位偏差が増え10°で停止。600 rpm超設定時の前進に実舵角±5°・150 msの再整列と300 rpm/sの要求増加制限を追加。旋回45 rpmと斜め・後退操作を維持。
- 関連チェック全PASS、Python 86件。実機は初回静止窓不足、次に5秒以内にアームできず停止。再起動後、旋回→前進の車輪指令再開時の実舵角が全輪約±1.3°以内であることを4回確認。750 rpm指令・駆動実測ピーク約789 rpm・ODOM 2.59 m/s、方位保持誤差ピーク約7.3°。○で終了し中央idle・励磁OFF確認。900 rpmは方位誤差を改善してから再評価。
- ID1再校正後の手動試験継続。ユーザー指定で高速度設定の前進要求ランプを300→400 rpm/sに変更。舵再整列・旋回/斜め・停止条件は既存。チェック全PASS、Python 86件。750 rpm指令、ODOM 2.75 m/s、方位保持誤差ピーク9.62°を記録。300 rpm/s試験とは操作経路・原点が異なり、誤差差分をランプだけの効果とは判断できない。今回の生ログはGit外。

## 2026-11-21 作業終了・mini PC引継ぎ
- ユーザー指示で手動試験を止め、○の終了ログ、走行プロセスなし、中央V2 idle・励磁OFF・中継上限1200 rpmを確認。物理24 V遮断は未確認。
- `docs/software/MINIPC_FIRMWARE_HANDOFF.md` の先頭に実機版、手動制御・試験結果、ID1確認と速度試験の再開順を記録。生ログ・Flash退避・個体原点はGit外。

## 2026-11-22 Codex: 6 m直動治具とセンサーCANのLED
- 6 m直動治具完成と、センサーCANへのLED追加をユーザー確認。中央V2 `codex/central-v2-monitor` の `69a9d92` を駆動出力無効・LED dev.3互換設定で書込み、全Flash読戻し一致。前回RC版はGit外に退避。
- J401でLED応答有効・表示ID 0とODOM同時受信を確認。90秒記録でpose 9000件・生カウント4501件、復号エラー・連番欠落0。ユーザー指定の現在位置を始点として静止ログを確保。検出された移動区間は0で、距離評価は未実施。
- [6 m直動試験手順](docs/testing/ODOMETRY_IMU_EVALUATION_PLAN.md)と[LED仕様](docs/communication/LED_STATUS_V1.md)を更新。Hokuyo USB 2Dビューアをmini PCのブラウザで起動し、約39 Hz・1081点を確認。次は実測した印間距離で往復を記録する。

## 2026-11-22 Codex: 右壁基準の自動旋回と距離復帰
- 右壁を基準に各直進往復前の低速旋回・静止確認を追加。直進の左右振れ10 cm以内を評価目標とし、停止閾値はODOM横ずれ8 cm、壁間隔変化9 cm。右壁への接近が5 cmを超えたら区間を中断して停止し、左側の空きを確認してから初期の壁間隔へ戻す。
- 実スキャンで右壁約1.65 mを取得。シーケンスのホスト試験と全体チェックPASS（Python 90件）。中央は駆動出力無効版で、実機の旋回・横移動・10 cm精度は未検証。
- 次はLiDARの近距離反射源と旋回範囲を現地確認し、中央RC保持版で低速・短距離から確認する。手順は [自動直進試験](docs/testing/AUTO_STRAIGHT_LOOP.md#右壁を基準にした直進試験)。

## 2026-11-22 Codex: 直動初回と自動試験LED
- ユーザー確認の駆動24 V物理OFFで中央V2をLED対応RC保持・45 rpm中継版に変更。LEDの紫表示対応版 `a32447b` まで更新し全Flash読戻し一致。無励磁で全3基各100軌道、ODOM復号エラー0。
- 初回は角度判定が0.6°を外れ旋回範囲未確認のため停止。前方180°を障害物判定に用い、35 cm試験では許容角±1°で再試行。前方進路は約5.97 m、壁角度約0.61°で旋回不要と判定した。
- 5 rpm往路は25.6秒で時間切れ。ODOM前進267 mm、横ずれ最大6.5 mm、右壁距離の最大変化23 mm。復路なし。試験中LED表示ID 2、終了後ID 0と中央idle・motor_en=0を確認。実測距離と再現性は次の試行で評価する。
- 簡易自己位置推定と原点復帰を実装。初回ログのF405世代と原点を固定し、右壁で相対方位を補正。ホスト試験と全体チェックPASS（Python 92件）。実機の停止位置を原点から前方267 mm、左6.5 mm、相対方位+3.1°と読戻した。
- 8 rpm上限の原点復帰をOptionsで実施。前方267.2 mmから後退し、静止後の推定残差は前方2.7 mm・左0.4 mm・相対方位+1.88°。LEDはID2からID0に戻り、中央idle・motor_en=0。外部基準による位置精度は未測定。

## 2026-11-22 Codex: 自動試験の正常・異常LED
- 正常な自動試験中の紫ID02に加え、ガード停止・異常終了に黄色点滅ID09を追加。正常終了と操作者中止は待機表示へ戻す。中央RC保持45 rpm・LED互換版 `e7171fd` を駆動24 V OFF確認後に書込み、全Flash読戻し一致。
- 模擬異常で実機LEDのID00→09とidle後の保持を確認。終了時motor_en=0。確認用の黄色表示を保持中。走行中の異常表示切替と復帰は次回の実試験で確認。
- ユーザーが別途準備中の自己位置推定フレームは受領後に座標・単位・時刻と現行の復帰経路を照合する。

## 2026-11-22 Claude: 試験コース用 自己位置推定フレームワークの設計（ROS 2、Codex引継ぎ）
- 6 m直動試験コースの完成を受け、[自己位置推定フレームワーク](docs/software/LOCALIZATION_FRAMEWORK.md)を作成。course→odom→base_link→laser、F405 ODOM増分で予測し既知壁の線観測で更新する3状態EKF、状態（UNINIT/OK/DEAD_RECKONING/DEGRADED/LOST）、コース定義course-v1、遅延スキャン補償、再生CLI・合成シミュレーションを同じcoreで動かす構成。
- 既存の `local_pose.py` は `anchor: session` の特殊ケースとして再現・比較してから切替える。推定器は停止・運転許可を持たず、既存ガードを残す。
- 同日改訂: ユーザー指示でROS 2ノード化を前倒しした（`swerve_interfaces`・`swerve_localization`、ROS非依存の純Python coreをrclpyで包む構成）。復路は向きを変えずに後退するので、前方の壁で往復ともxを観測できる（初版の「復路では端壁を使えない」は誤りで、訂正した）。Isaac Sim接続（ROS 2 Bridge、ノイズ注入、真値の分離、ドメインの分離）を追加した。
- ユーザー指定で、以降のmini PC側の制御はROS 2ベースにする。運転許可・停止は中央MCUのまま。ARCHITECTURE_DECISIONSに2件を登録した。
- 試験中のため、実機・プロセス・Codexが編集中のファイルには触れていない。仕様のみで、実装・検証は未実施。次はCodexがM0〜M3（実機不要）を実装する。前方約6 mの物が前方の壁の条件を満たすかを現地で確認する。

## 2026-11-22 Claude: 試験結果を新ファームへ反映する流れ
- ユーザー指定で、[ファーム管理§8](docs/software/FIRMWARE_RELEASE_MANAGEMENT.md#8-試験結果を新ファームへ反映する流れ2026-11-22ユーザー指定)を追加した。一まとまりの試験で判定 → ファームにある変更だけを版にする → 書込み → 確認走行 → 台帳の更新、という流れ。
- 駆動は既存の `flash-drive-unit.py` を使い、1基で確認してから残りの2基に書く。F405は生カウントのログをPC上で再計算して効果を確かめてから書く（sector11のboot記録を保持する）。ARCHITECTURE_DECISIONSに登録した。
- `firmware/releases/CURRENT.json` が2026-11-04のままで、実機（駆動RC dev.13など）と食い違っている。更新は書込み記録から行うべきなので、Codexへ引き継ぐ。判定表の生成、F405推定のホストビルドと再生、F405の保護付き書込みは未実装。書込み・実機操作は行っていない。

## 2026-11-22 Codex: ROS 2コース自己位置推定の初版
- Claudeの設計をベースに、測量壁の正規距離・法線を使う3状態EKF、ROS 2インターフェース・シャドーノード・UDP受信ブリッジ、世代付きMCAP変換を実装。
- Claude CodeとAstra 6でレビュー。単一壁の観測ランク、時刻順の補間、有限壁の重なりと曖昧対応、非有限・重複観測の棄却を反映。AMCLは測量地図ができた段階での比較候補。一般融合ライブラリにも壁抽出と対応付けは必要。
- colconビルド、合成7件、ROSノードで姿勢と世代変更時のLOST、実ログのODOM 7013件のMCAP変換を確認。次は取付・壁・時計を測り、同期した生スキャンで旧推定と比較。実機の駆動系・ドライバ・書込みは実施していない。

## 2026-11-22 Codex: Optunaによる直進試験とレビュー
- Optuna 4.6.0のTPE ask/tellとSQLiteを用い、現行PIのKp/Kiだけを探索するオフライン手順を実装。基準反復と途中の基準確認、固定ガード・速度・距離、実行側SHAと生ログSHAを照合。採点に全区間の軌道横ずれピークを追加。
- Claude CodeとAstra 6のレビューで、異常・欠測時の即時レビュー、独立した基準反復、証拠ハッシュに結び付いたレビュー、事前凍結した別条件の反復A/B、振動指標の非劣化判定を追加。構造的な欠陥が見つかれば制御候補を設計して新しいキャンペーンで旧版と比較する。
- 合成ログでSQLite、基準失敗、重複証拠、レビュー停止、保留データの再利用拒否を確認。過去の実走ログ再変換で8区間の横ずれピークを取得。全体チェックPASS。実機の探索は未開始。

## 2026-11-22 Codex: 前壁基準の候補確認と同期ログ
- 駆動指令を出さず、Hokuyoビューアの生スキャン352件とODOM pose 800件を記録。ホストmonotonic時刻で約7.84秒重複し、ODOMの復号エラー・連番欠落0。ROS 2 MCAPへの併合を確認。LiDAR受信時刻はビューア応答のageから近似し、センサー間の取得時刻差は未校正。
- 正面±35°には異なる法線・距離の面候補が複数ある。約5.72 mの候補を固定初期値で再追跡すると静止352/352スキャン、距離標準偏差3.9 mm。どの物理面を追ったかと、走行中に同じ面へ対応し続けるかは未確認。次は現地で面を特定し、短距離往復の壁距離差と独立距離を照合する。生ログはGit外。

## 2026-11-22 Codex: 前壁の駆動往復ログ
- 10 rpm・目標35 cmの往路は時間切れで停止。停止後のODOM前後343.0 mm、前壁法線距離5.7441→5.4095 m。壁角度とODOM横ずれを使った前後換算337.0 mm、差5.9 mm。往路の前壁候補を553/553スキャンで追跡。
- 原点復帰の初回は右壁の1スキャン欠測で移動前に停止。右壁抽出条件を生ログ1653スキャンで再評価し、平面支持長0.4 mと当てはめRMSを確認した条件で再試行。8 rpm上限で原点復帰完了。前壁を698/698スキャンで追跡、始点からの法線距離差2.2 mm、ODOMは前方2.3 mm・左0.6 mm、相対方位−1.25°。終端で中央idle・励磁OFF・LED待機を確認。
- 前壁は短距離の比較基準候補。動的な取得時刻差、LiDAR取付位置、巻尺基準との照合は次回。生ログはGit外。ファーム書込みなし。

## 2026-11-22 Codex: 前壁ログのホスト時計統一と35 cm往復
- ODOM受信とLiDARビューア受信のホスト単調時刻を明示。F405取得時刻・中央時計は別フィールドで保持。35 cm試験の片道期限余裕を既定3秒から6秒へ指定可能にし、Optuna側は計画全体で値を固定・照合。
- 10 rpm・片道35 cmを1往復完走。静止ODOMは折返し347.3 mm、帰着時前方3.3 mm・右7.9 mm。全区間の最大横ずれ7.9 mm。中央idle・励磁OFF・LED待機を確認。ODOM 8446件とLiDAR 2731件をMCAPに併合。
- 前壁候補の追跡は解析対象1155/1216件で、始動前の基準距離も揃わなかった。受信時刻基準で相対シフトを当てはめると往路−30 ms、復路−95 msが最小だが、残差差は小さく校正値には不採用。同一物理面が遮られず、速度変化が取れる条件で再計測する。
- ローカライザの追加レビューを受領。core単体7件が再現し、壁の観測可否・世代失効と配信停止を確認。今回の実機は現行の制御を使用。全体チェックPASS。

## 2026-11-22 Codex: 前壁時刻差の反復と1 m方位評価
- 10 rpm・35 cmの2往復計画は最初の復路で時間切れ。発進から10 mmまで往路3.52秒、復路7.20秒、移動時の速度中央値は両方向33 mm/s。前壁主候補・比較候補は往路488/488件で追跡したが、受信時刻の相対シフトは主候補が探索端+200 ms、比較候補+55 msで採用不可。
- 20 rpm・1 mを往復完走。中央idle・励磁OFF・LED待機。ODOM折返し約1.002 m、帰着差は前後約0.2 mm・左約1.5 mm。右壁までの距離は始点から折返しまで4.9 mm減少し、1 m換算の進路傾きは壁側約0.28°。
- 右壁の全体フィットでは折返し方位が−1.31°、ODOMは−0.04°。壁の区間を固定した再解析で差の向きが区間により反転するため、現段階ではODOM補正値に採用しない。前壁の時刻差も1 mで往路−25 ms・復路+90 msと再現せず。前方・側方の固定面を現地で特定・測量してから比較する。
- `analyze_wall_timing.py` を追加。合成65 msの回収と、定速区間で時間差を特定できないことを確認。全体チェックPASS。生ログはGit外。ファーム書込みなし。

## 2026-11-22 Claude: 自己位置推定の進め方と精度目標
- ユーザー提示の目標±25 mmを暫定とし、[§18](docs/software/LOCALIZATION_FRAMEWORK.md#18-今後の進め方と精度目標2026-11-22指針)に評価の定義（停止時・独立の真値・95%以上・誤ったOKは0件）、誤差予算、段階P0〜P6、真値の取り方を追記した。
- 目標を左右するのは、xの距離の偏り（Hokuyoの公称±30 mm、要データシート確認）と、スキャンとODOMの時刻差（現状−30〜−95 msで定まっていない）の2つ。P1の静止での距離偏りの表と、P2の時刻校正を先に行う。
- Codex実装のレビュー指摘（ROSドメインの分離、ODOM欠けの許容、高速時の状態、ビームの測定時刻）はP0にまとめた。実機操作・書込みは行っていない。

## 2026-11-22 Codex: 1 m再試験と固定側壁区間の比較
- 20 rpm・片道1 mを再度完走。ODOMの折返し約1.002 m、帰着差は約前方0.5 mm・左1.5 mm。右壁距離は往路で5.0 mm短縮。中央idle・励磁OFF・LED待機を確認。
- 停止点で同じ側壁座標区間を選び、レーザー座標で角度を別々に求める解析を追加。前回と今回で有効な重複2区間の折返しLiDAR−ODOM差は−3.38〜−3.97°、帰着では±0.16°以内。LiDAR取付x/yは0の仮値で選点。2区間は重複するため独立な裏付けとは扱わない。
- 別の点群照合では折返しの見かけの方位差が約−0.11°、残差中央値45 mm。固定区間と広域照合の差が大きく、壁に基づくyaw補正は採用保留。次は独立の角度基準または現地で確認した単一平面と照合する。
- 固定区間・非零LiDAR取付の合成テストと全体チェックPASS。実機記録はGit外。FW更新なし。

## 2026-11-22 Codex: 壁角度の静止再現性と独立参照の準備
- 車体を動かさずLiDAR 310スキャンとODOM 800件を取得、ODOMエラー0。静止の候補で右壁角度標準偏差0.052°、前壁の約5.73 m側0.111°、約6.05 m側1.214°。右壁の線当てはめ残差中央値12.1 mm。停止中の繰返し値で角度の絶対精度は未判定。
- 固定壁区間の解析に巻尺の前後2点・角度目盛りを比較する入力と読取り誤差幅を追加。角度測定のため往路だけ完了し励磁を落とすランナー設定を追加。ホスト試験と全体チェックPASS、実機での片道停止は未実施。
- 壁面LiDARを相対角度基準の候補とし、点数を増やしたときの静止ばらつきと視点依存の偏りを分ける。次は同じ平面を異なる停止位置で追えるか現地で照合する。

## 2026-11-22 Codex: 片道停止の実機確認と側壁点密度の比較
- 20 rpm・片道1 mの測定モードを実機確認。停止後ODOM前進1000.1 mm・左7.0 mm。車体は終点に残し、中央idle・励磁OFF・LED待機を読戻し。FW更新なし。
- 右壁の重複2区間は始点41/41・終点38/38スキャンで対応。全点フィットのLiDAR−ODOM方位差は−3.77°・−3.99°。空間8区間の中央値に均等な重みを与えると−4.76°・−4.12°。過去2走の均等重みでも−4.01〜−4.58°。点の密度の影響だけでは差が消えず、独立の基準値は未取得。
- 均等重みの診断を固定壁区間ツールに追加。重複点を増やしたときの不変性と全体チェックPASS。生ログはGit外。次は単一平面か独立角度で取付・視点の影響を分離。

## 2026-11-22 Codex: 固定なし1.5 m往復と右壁距離評価
- 前回の1 m片道終点から、向きの機械固定なしで20 rpm・片道1.5 mを1往復完走。折返しODOM 1501.3 mm、始点への帰着は前後−0.7 mm・横−3.7 mm（車体初期方向基準）。中央idle・励磁OFF・LED待機を確認。
- 右真横±3°のビームを投影し、法線の当てはめとは独立に壁間隔を集計。往路17.4 mm接近（推定進路角−0.66°）、復路10.2 mm離反（+0.39°）、帰着時の壁間隔差−7.2 mm。走行区間1877/1877スキャン、始点からの壁間隔変動は−21.8〜+6.6 mm。横方向の距離に基づく進路評価で、車体yawの正解は未判定。
- `analyze_wall_gap.py` と合成テスト追加。全体チェックPASS。生ログはGit外。ファーム書込みなし。

## 2026-11-22 Codex: 校正後の始動停止と舵・右壁合わせ
- ID1校正直後の20 rpm・1.5 m試験は、始動時のID1前進姿勢との差約60°から舵が動き、約25 mm進んだ時点でODOM方位偏差+5.03°となり停止。LiDARも同方向約4.4°の変化を記録し、ユーザーは舵の摩擦で車体が回ったと現認。ID1追従誤差p95 4.32°。励磁OFF・黄色異常表示を確認。
- 自動直進は許可取得後に車輪指令ゼロで舵を揃えてから始点を取る。右壁モードは舵合わせ→低速旋回→舵の再整列→静止後の壁角度再確認。再整列後のずれは1回まで旋回をやり直す。`--auto-align-only` は直進を省いて終了。
- 初回は中立時に舵指令が通らず停止、許可と中立R1で舵専用指令を出すよう修正。次の試行で舵合わせ中のゼロ指令を確認したが低速旋回が時間切れ。5 rpmで静摩擦を越えられない条件を確認し、静止中のみ最大8 rpm、回転後に減速する処理と二段階期限を導入。
- 最終試行は同じ右壁への平行判定−0.114°、舵は前進基準から最大0.615°。初回舵合わせ309件と再整列204件は車輪指令ゼロ、旋回最大8 rpm、直進指令なし。中央idle・励磁OFF・待機LED。全体チェックPASS。走行ログはGit外、ファーム書込みなし。

## 2026-11-22 Claude: 直動試験セッションの振り返り（Codex引継ぎ）
- ユーザー依頼で、18:41〜19:56の通電17回を集計した。完了8回、実走距離の合計約10.7 m（片道最長1.5 m）、通電時間は全体の約9%。[振り返り](docs/testing/TEST_SESSION_REVIEW_2026-11-22.md)。
- 始点での回転（方位+5.03°で停止）は、ID1の再校正直後に、舵がそろった後もID1の車輪が指令の約2割しか回らず、大きな駆動指令を出していたことが原因。正常な20 rpmの回でも、ID1はID2の約2倍の駆動指令を必要としている。ID1の原点の保存し直しは4〜5回目で、機構の点検をユーザーへ依頼した。
- Codexへ: 追従不足での早期停止、輪ごとの負荷の監視、1回の励磁で複数の試行、6 mの活用、LiDAR角度の解析の保留（先に真値を取る）。舵を先にそろえる処理と低速旋回の処理は `353f398` で対応済み。実機操作は行っていない。

## 2026-11-22 Codex: 1励磁の反復計画と駆動負荷ログ
- Claudeの試験レビューを受け、ユーザー指定でID1の調整・新規停止条件を保留。同一励磁で既存の往復計画を繰り返す `repeat` と、試行名・往復区分・輪ごとの速度追従比・駆動指令rawのログ要約を追加。過去の正常2試行とID1異常試行の生ログで集計できることを確認。3往復のシミュレーションと全体チェックPASS。
- 実機は20 rpm・片道0.5 m×3往復をOptions 1回で開始。舵合わせの誤差は最大0.263°、合わせ中の方位変化−0.002°。1本目の往路で約21 mm進んだ時点で方位偏差+5.04°となり既存ガードが停止し、完了0往復。ID1は実測/指令の中央値3.7%、駆動指令絶対値の中央値2155 raw。ID2/3の追従中央値88.0%/76.6%。中央idle・励磁OFF・異常LEDを確認。生ログはGit外、ファーム変更なし。
- 次はID1の機構点検後に同じ条件で反復し、往路と復路の負荷の再現性を確認してからフィードフォワード候補を評価する。

## 2026-11-22 Codex: ID1のフィードフォワード検討用のログ再解析
- 20 rpmの完走3試行（片道1 m×2、1.5 m×1）の各往復で、走行区間の前後2 sを除外してID1を比較した。駆動電流指令の絶対値中央値は往路1481〜1509 raw、復路1574〜1604 raw。1試行ずつ外して残り2試行の中央値から予測すると、平均絶対誤差は往路17.7 raw、復路16.5 raw。同日・同速度での再現性に限る。
- 完走時のID1のPI積分項中央値の大きさは往路1076〜1107 raw、復路1182〜1195 raw。現行RCには共通のクーロン・粘性・加速度FFがある。DIAGの総駆動指令には既存FFとフィードバックが含まれるため、総指令を追加FF量として使わない。校正後の始動異常2件は別枠に保持し、係数推定から除外。
- 既存ログ5件をオフラインで再変換。ID1の点検・設定変更、実機の再走行、FFの適用は保留。今後比較するデータは校正後に完走した同条件の往復と複数速度の往復。

## 2026-11-22 Claude: 車輪を浮かせた試験と解析ツール
- `tools/linux/float_bench_report.py` を追加した（輪ごとの無負荷の駆動の重さ・追従・舵の誤差・つられ回り・温度、ODOMによる浮上の確認。単体テスト5件）。中央の現行版のまま、手動RCの上限30 rpmで、浮かせた3輪を前進・後退・斜め・旋回で回した。終了後に励磁OFFと無励磁100周期を確認。書込みなし。
- 浮上時はID1の駆動の重さがID2と同じだった。接地時の後退で約2倍だった原因は接地側にある。無負荷で最も重いのはID3（1.5〜1.8倍）。舵だけを回すと車輪がつられて回る（95%値で4〜7 rpm）。ID2の温度は最大58 ℃。詳細は[振り返り§5](docs/testing/TEST_SESSION_REVIEW_2026-11-22.md#5-追記-車輪を浮かせた試験2012claude実施)。
- 十字キーでの上限の変更は、ログ上は効いていた（15 → 30 rpm）。範囲は15〜30 rpm。

## 2026-11-22 Claude: 指令を自動で生成する浮上試験
- `tools/linux/float_profile.py`（Optionsでアームしたあと、R1・スティックを合成する。人の入力や車体の移動を検出したら停止する）、`float_bench_session.sh` を追加し、`canable_rc.py` に `--float-profile` を追記（21行）。Python 108件PASS。
- 浮かせた状態で上限30 rpmの既定の25手順を完走し、終了後に励磁OFFと無励磁100周期を確認した。無負荷ではID3が1.35〜1.59倍重い。車輪速度は指令が変わる瞬間に大きく行き過ぎる（10 rpmで最大2〜3倍）。舵だけのときに車輪が6〜20 rpmつられて回る。詳細は[振り返り§6](docs/testing/TEST_SESSION_REVIEW_2026-11-22.md#6-追記-指令をスクリプトで生成した浮上試験2019claude実施)。

## 2026-11-22 Claude: ID1の車輪が逆向きに回っていることを確認（床での試験は中止）
- 浮上試験の前進10 rpmで、ユーザーがID1だけ逆向きに回ることを目視で確認した。11/16は正常で、11/20のエンコーダ交換・原点の保存し直し以降の変化。接地時だけID1が約2倍重いこと、5°回った件と整合する。詳細は[振り返り§7](docs/testing/TEST_SESSION_REVIEW_2026-11-22.md#7-id1の車輪が逆向きに回っている2033現地で確認)。
- **修正するまで床での走行試験は行わない。** 11/20以降の接地データは制御の評価に使わない。原因（舵の原点の180°ずれか、駆動の極性か）を現物で判別してから、ユーザーの了承を得て修正する。設定・Flashはまだ変更していない。

## 2026-11-22 Claude: ID1の極性を修正し、接地の直進を再開
- ユーザーの判断で、ID1の `drive_polarity` を−1にした（ローカル設定。元の設定はバックアップ済み。Flashは変更なし）。浮上試験で3輪の向きがそろったことを目視で確認した。LiDARはROSドライバ（`urg_node2`）へ切り替えた。
- 20 rpm・片道1.5 m・2往復を完走した（`.local/odom-tests/2026-11-22_after-id1-polarity-204014`）。駆動の負荷は修正前の約4割になり、3輪がほぼ同じになった。最大横ずれ10.5 mm、最大方位誤差0.68°、帰着の誤差は横6.5 mm以内。床での試験の中止を解除した。詳細は[振り返り§7.1](docs/testing/TEST_SESSION_REVIEW_2026-11-22.md#71-修正と接地での再試験2040claude実施)。
- 次は、修正後の条件で6 mの直動を延ばす（片道3 m → 5 m。今の計画の上限は1.5 mなので、上限の見直しが必要）。

## 2026-11-22 Claude: 改善ループと、ODOMが横方向の滑りを見落としている件
- 片道3 m・4.5 mの自動往復を計10往復走らせた（20・30 rpm、横ずれ補償あり／なし）。40 rpmは、LiDARの `/scan` が1.39 s途切れたため往路0.79 mで正しく停止した。
- 始点に戻るたびに、機体の真横の右壁の位置を生のスキャンで測った。ODOMでは帰着位置が±4 mmでそろっているのに、実際は往復ごとに1〜6 cm横へ滑っていた（4往復で約10 cm）。ODOMの横方向が滑りを捉えていない。詳細は[振り返り§8](docs/testing/TEST_SESSION_REVIEW_2026-11-22.md#8-改善ループ2050claude実施とodomの横方向の見落とし)。
- 次は、励磁OFFで機体を手で横へ押してODOMの横方向を確認する。機体は今、往路0.79 m地点で停止している。

## 2026-11-22 Claude: 原点への自動復帰と位置合わせ（途中）
- 長い距離のODOM復帰（方位保持あり、横の目標オフセット指定可）、右壁合わせの1スキャン欠けの許容、旋回範囲を前方180°で判定、中央の再起動のDFU離脱のやり直し、横移動3〜20 cm、壁追跡条件の引数を追加（各コミット済み）。
- b01の始点から壁側へ5 cmの点へODOMで戻ると、LiDARでは約11 cm遠かった（ODOMの横滑りの取りこぼし）。右壁合わせで平行（+0.07°）にしたあと、右へ7.1 cmの横移動が残っている。
- 右への横移動は、右側の監視が機体自身の後ろの角（約0.27 m）を拾って停止した。前方監視で、LiDARの後方（±100°より後ろ）0.30 m未満の点を左右の通路の判定から除外した（未コミットなら次に確認・コミット）。実機での再試行は未実施。中央の励磁OFFは確認済み。

## 2026-11-22 Codex: 右横移動の停止を生スキャンで再現
- 停止を起こした点は右後方−118.5°、LiDARからの実距離0.303 m、右方向への投影0.266 m。既存の通路計算は実距離0.30 m未満を除外するため、Claudeの `017ef9b` を適用してもこの点は残る。
- 中央idle・励磁OFFを読み戻し、静止で718スキャンを取得。同じ右後方−118.75〜−118.5°、実距離0.300〜0.306 mの点が42スキャンで右側0.60 mの停止範囲に入った。反射源は現物未確認。真横の壁まで約1.507 m、目標1.436 mとの差は右へ約71 mm。
- 前回ログのODOMは試験開始から横移動の基準取得まで同じ値。基準取得から停止まで右へ約3.5 mm、前後約3.1 mm、相対方位−0.148°。静止中にも反射が出るため、初期の車輪回転が停止反射を生んだとは判断しない。
- 次はLiDARから右後ろ約30 cmの反射源を現地で特定する。機体部品と確認できた場合、その部位の範囲でマスクを検討し、保存ログと静止データで検証してから横移動を再試行する。今回の駆動・設定変更・書込みなし。生ログはGit外。
- 追試のオフライン照合で、壁距離が約1.23〜1.57 mと変わる複数の走行ログにも同じ向きの近接反射を確認。機体に固定された反射源の可能性は高いが、取付寸法と現物の確認は未了。停止試行1022件と静止718件に限り、候補範囲（レーザー座標−119.0〜−118.25°、実距離0.310 m以下）を右通路計算で除くと、0.60 m未満の検出が計43件から0件になり、残りの最短は1.487 m。候補はオフライン評価のみ。監視設定と実機状態の変更なし。

## 2026-11-22 Codex: ROS LiDARの監視視野を前方200°に統一
- ユーザー指定で、機体正面から左右100°を通路・旋回監視と壁追跡に適用。測距範囲内なら30 cm未満も監視に使用する。生スキャンは全点を記録。
- 停止時と静止時の保存1,740スキャン、および今回の静止238スキャンで右側0.60 m未満の検出0件、右壁追跡は計1,978/1,978件。境界角と近距離の合成確認も通過。駆動・ファーム書込みなし。次は現地で死角を確認し、Options操作で右へ約7.1 cmの試験。

## 2026-11-22 Codex: 前方200°での右横移動
- 現地Options操作で右71 mm・上限5 rpmを開始。前方200°の監視で前回の近接反射による停止は発生せず、速度の確認中にホストから停止。ODOMは右54.1 mm・相対方位+1.32°。停止後の真横の壁距離は1.463 mで、目標1.436 mとの差は27 mm。
- 中央idle・励磁OFFを読戻し。ユーザーの「うごいたからええか」を受け、横移動の動作確認で区切る。目標位置への到達と10 rpmでの試験は未実施。生ログはGit外。

## 2026-11-22 Codex: 前方200°で直動を再開
- 前方約5.82 m、中央待機・励磁OFF、3輪の無励磁ゼロ指令100周期を確認。現地Options操作で30 rpm・片道4.5 m・横ずれ補償150°/mの1往復を開始。往路は到達し折返し。復路で方位偏差−5.01°となり既存ガードが停止。始点から前方3.405 m、左35 mmで停止し、中央idle・励磁OFFを読戻した。
- 近接反射による停止は発生せず、往復は未完了。生ログはGit外。次は折返しと復路の方位・舵・車輪のログを照合してから、現地監視のもと復帰手順を決める。ファーム書込みなし。
- 復路の生CANを指令seqと駆動STATEのapplied_seqで照合。停止前約2秒の舵追従誤差p95はID1/2/3で0.22°/0.20°/0.54°。この区間の車輪指令／実測の中央値は−26.4/−14.8、−28.2/−22.3、−27.3/−19.7 rpm。3輪とも速度が落ち、特にID1は実測/指令約56%、駆動電流指令の絶対値中央値は直前の387から1116 rawへ上昇。駆動STATEの異常コードは0。方位PIと横ずれ補正は動作中。舵の指令不追従より車輪速度低下と負荷の偏りを優先して調べる。路面・機構の原因は未特定。追加走行やゲイン変更なし。
- ユーザーが現地で、配線がレールの継手に引っかかり、張力で車体が回ったと確認。復路の全輪の速度低下・駆動電流指令増加・ODOMとLiDARで同方向の方位変化と整合する。この試行は配線干渉の事例として扱い、方位補正ゲインの比較から除外する。次回は配線が継手を張力なしで通過することを確認し、同じ30 rpm・片道4.5 mの条件で再試験する。

## 2026-11-22 Codex: 配線干渉で中断した直動の始点へ復帰
- ユーザー指定の破棄ログを通常の試験フォルダから隔離。復帰に必要な始点座標・方位・ODOM世代を別ファイルへ抽出し、評価には使わない。
- 現地Options操作で、ODOM上の約3.405 mを上限10 rpmで後退して復帰完了。始点から後方0.9 mm・左9.2 mm、方位差−5.75°。位置の判定はODOMによる。中央idle・励磁OFFを読戻し。ファーム書込みなし。

## 2026-11-22 Codex: 復帰後の40 rpm直動
- 実機の中央上限45 rpm、現行自動ランナー上限40 rpmを確認し、ユーザー了承で40 rpm・片道4.5 mの1往復を開始。往路1.741 mで右壁距離1.403→1.202 mとなり、接近上限0.20 mで停止した。始点方位に対するODOMの偏差は−0.409°、横ずれは右7.4 mm。
- 復帰位置からその場の方位を基準に直進したため、コース壁に対する角度は別途合わせていなかった。次は走行前に右壁との平行を確認する。往復未完了。中央idle・励磁OFFを読戻し。追加走行やファーム書込みなし。

## 2026-11-22 Codex: 40 rpm試行の始点へ復帰
- 現地Options操作で上限10 rpm、約1.754 m後退。ODOMで始点との差は前方2.7 mm・左5.5 mm・方位−0.63°。復帰完了と中央idle・励磁OFFを読戻し。コース右壁との方位合わせは未実施。次は直動の前に右壁との平行を確認する。

## 2026-11-22 Codex: 微旋回の前に左側の近接点を確認
- 原点復帰後の右壁に対する向きは測定法により右寄り約2〜3°。既存の0.80 m旋回監視で、左80〜84°に約0.69〜0.73 m、左95〜100°に約0.65〜0.75 mの反射を確認。Options待機を解除し、中央idle・励磁OFFを読戻し。旋回・直動は未実施。次は左側の反射源を現地確認し、旋回範囲の空き確保後に右壁合わせを再開する。

## 2026-11-22 Codex: 方位微調整後の40 rpm往復完走
- 現地確認とOptions操作のもと、今回の微旋回に限り監視半径0.65 m、上限8 rpmで右壁合わせを実施。追跡面に対する終了時誤差+0.289°。別の範囲で壁を当てはめると左寄り約1.6°で、数値は採用する壁区間に依存する。
- 再度Options操作で40 rpm・片道4.5 mを1往復完走。ODOMの最大前進4.505 m、最大横ずれ32.9 mm、最大方位偏差2.41°。帰着差は後方6.2 mm・左10.9 mm・方位−0.33°。中央idle・励磁OFFを読戻し。生ログはGit外。ファーム書込みなし。

## 2026-11-22 Codex: 自動直動の100 rpm対応を設計・ビルド
- 通常の自動直動に100 rpmまでの計画を許容。40 rpm超は中央中継上限を待機前に照合し、方位補正後の3輪指令を比例縮小して車輪上限内に収める。ホストテスト114件PASS。
- 中央100 rpm専用の候補を `codex/central-v2-monitor` の `d60e2d4` でビルドし、成果物とSHA-256をGit外に保存。中央の現物は直前の読戻しで45 rpm。書込み・励磁・追加走行なし。次は中央の全Flash退避と候補の書込み・読戻し、無励磁確認、50 rpmからの段階試験。

## 2026-11-22 Codex: 50 rpm直動と前方ガード停止
- 中央RC保持・LED対応100 rpm版を更新し、全512 KiB読戻し一致・中継上限100 rpm・無励磁3輪各100周期を確認。ファーム作業は firmware/PROGRESS.md に記録。
- 現地Optionsで50 rpm設定・片道4.5 mの1往復を開始。最大車輪指令48.173 rpm、停止前5秒の各輪実測中央値44.7〜45.6 rpm。往路3.518 mで前方ガード停止。停止点のODOM横ずれは右5.8 mm、方位偏差−0.223°。中央idle・励磁OFFを読戻し。
- 停止スキャンに左前62°付近、実距離0.383 mの隣接3ビーム。前方投影0.177 m、左0.338〜0.340 mで通路端に入り、前後のスキャンには同点がない。反射源の現地確認待ち。折返し・自動再開なし。生ログはGit外。
- ユーザーから周囲に物は見当たらないと報告。停止位置で励磁せず8秒・318スキャンを再取得し、左前60〜65°・実距離0.30〜0.50 mの反射を3スキャンで再現。うち1スキャンが通路内に入り、前方投影0.188 m。50 rpm試行1606スキャンでは停止時の1件のみ、直前の40 rpm完走3857スキャンでは0件。静止でも出る断続反射で、反射源は未特定。走行とガード設定の変更なし。

## 2026-11-22 Codex: 通路端の単発LiDAR反射の判定
- 往路の通路外縁2.5 cmだけに近接点が出た場合、直前の新鮮な空きがあるときだけ次スキャンで再確認。残存・有効な空きなし・50 ms以内に確認不能なら停止。中央寄りの近接反射は初回で停止。
- 50 rpm試行・停止位置静止・40 rpm完走の計5,781スキャンを再生し、既知の通路端単発点2件が次スキャンで消えることを確認。単体試験で残存・欠測・中央の近接点の停止を確認。Python 116件PASS。実機走行なし。

## 2026-11-22 Codex: 終了・次回引継ぎ
- [終了記録](docs/testing/TEST_SESSION_REVIEW_2026-11-22.md#9-終了記録と次回の再開位置)に、40 rpm完走、50 rpmの停止位置、中央の100 rpm版、単発反射判定の検証範囲を整理。
- 終了時は中央idle・励磁OFF、非常停止入力Low、LED異常表示ID 9。走行ランナーと試験用LiDAR記録の終了を確認。ROS LiDAR配信は稼働中。駆動24 V物理OFFは未確認。次回は50 rpm試行の始点へ復帰し、方位合わせ後に50 rpmを再試験する。

## 2026-11-23 Codex: 中央V2 STM32G474のUSBログ取得
- USB CDCを受信専用で10秒記録し、中央V2のステータス20件を取得。終了時はidle、励磁OFF、非常停止入力Low、車輪中継上限100 rpm、LED表示ID 0。
- 生ログはGit外。駆動指令・ファーム書込みなし。駆動CANやODOMのフレームが必要な場合は、対象ストリームを指定して別途記録する。
- 同じ中央V2の診断購読を10秒記録。駆動STATEはID2が424件、ID3が399件、ID1は0件。ODOMは0件。中央のUSB dropとoverrunは0で、購読終了後にidle・励磁OFFを読戻した。軌道指令・励磁要求・書込みなし。次はID1とF405の給電および各CAN接続を現物で照合する。
- ユーザーがLED表示の正常点灯を現認。中央の `led_fresh=1`・表示ID 0と整合。J401上でLED応答が確認できているため、ODOM未受信の確認対象はF405側の給電・接続・配信とする。

## 2026-11-23 Codex: 直動再開前の静止LiDAR確認
- ST-LINKは現地指示で接続を維持。前方通路約5.9 m、右壁距離約1.42 m、壁法線約−93.6°。再測定の158スキャンすべてで壁追跡、最大受信間隔26 ms。
- 左約87°の0.64〜0.66 m付近の反射が既存の0.80 m旋回監視範囲内に継続。走行ランナーの起動・励磁・旋回なし。次は左側の反射源を現地確認し、旋回範囲の空き確保後に右壁合わせを再開する。生ログはGit外。
- 左側の反射は再測定118/118スキャンで残存。ユーザーの現地確認と指定で、今回の右壁合わせのみ旋回ガード0.50 m・車輪上限8 rpm。Optionsで開始し、右壁基準の方位差+0.20°・距離1.448 mで完了。終了idle・励磁OFFを読戻し。直動は未実施。生ログはGit外。
- dev.14統一後の50 rpm・片道4.5 m試験。初回は右壁合わせと同じ中央起動世代で許可拒否し発進なし。中央を無書込みで再起動し、新しいOptions操作で開始。往路ODOM 2.994 mで右壁接近ガード停止（壁フィット1.445→1.244 m）。停止時ODOMは右約9.9 mm・方位差−0.236°、横ずれ最大12.8 mm。中央idle・励磁OFF・LED異常表示9。復路なし、生ログはGit外。
- 50 rpm停止位置から同じODOM世代の始点へ、現地Optionsで上限10 rpm・約3.01 mを後退復帰。静止残差は前方2.1 mm・左4.3 mm・方位−0.35°。帰着時の右壁距離約1.449 m、中央idle・励磁OFF・LED待機を確認。
- 往路50 rpmと復路10 rpmをODOM前後位置0.5 m刻みで照合。壁距離中央値は各区間で両方向とも同様に変化し、その差は6〜22 mm。コース形状と再現性のある走行偏差は未分離。次の自走補正候補は、独立した基準線で測った前後位置ごとの壁距離との差を低速で旋回と独立に横補正へ入れる方式。今回の制御変更なし。

## 2026-11-23 Codex: 右壁距離プロファイルでの自走横補正
- 直動試行の任意設定として、独立した床基準直線から測った右壁距離をODOM前後位置で補間し、LiDAR実測との差を横補正に使う機能を実装。上限20 rpm・横補正±3°、始点差30 mm超または右壁追跡無効で停止。方位保持と既存ガードは継続する。
- 往復の符号、位置補間、補正上限、欠測、始点不一致・不正計画を単体試験で確認。全体チェックPASS。復路から仮作成したプロファイルで往路617サンプルをオフライン再生し、指令計算は中央値+1.46°、範囲−0.04〜+2.69°。既存ログは床基準の校正値には採用しない。実走行・書込みなし。次は床基準線に沿って採寸し、短い低速試行で検証する。
- ユーザー指定で10 rpm・片道1 mの低速自走採寸を1往復完了。始点の右壁距離中央値1.450 m、同じODOM基準の帰着時1.483 mで33.5 mm差。仮の壁距離プロファイルは採用せず、自走横補正は未使用。中央idle・励磁OFF・LED待機。生ログはGit外。
- 床印照合用に10 rpm・片道1 mをもう1往復完了。車体を帰着位置に残し、中央idle・励磁OFF・LED待機を確認。励磁前と帰着静止時の比較でODOM前方1.8 mm・左10.2 mm・方位差+0.045°、LiDAR右壁距離1.4826→1.4945 m（+11.9 mm）。生ログはGit外、床印の実測値待ち。
- 帰着後の床印をユーザーが目視し、右壁から離れる側へ約10〜15 mmと報告。今回の帰着ではODOM左10.2 mmとLiDAR壁距離+11.9 mmの両方が目視の方向・範囲と整合した。前後2点の個別測定なし。走行中の横位置精度と50 rpm試行の壁距離変化は引き続き未判定。
- ユーザーが床の基準線を設置。現地Optionsで10 rpm・片道3 mの終点停止を完了し、中央idle・励磁OFF・LED待機。励磁前→終点静止でODOM前方2.997 m・右2.5 mm・方位−0.025°、右壁距離は線フィット1.494→1.307 m、真横ビーム1.494→1.309 m。床線との差の実測待ち。車体は終点に残した。
- 床線3 m試行の初期値を現地で未測定だったため、現地Optionsで上限10 rpmの始点復帰を実施。静止ODOM残差は前方3.1 mm・左9.0 mm・方位+0.005°、帰着時右壁距離1.473 m。中央idle・励磁OFF・LED待機。次の試行は励磁前に床線からの車体中央オフセットを測る。生ログはGit外。
- ユーザーが床線の初期位置を採寸後、10 rpm・片道3 mを再試験し終点停止。励磁前から静止終点までODOM前方2.998 m・右6.2 mm・方位−0.009°。右壁距離はフィット1.473→1.298 m、真横ビーム1.472→1.301 m。中央idle・励磁OFF、車体は終点。床線の始点・終点の実測差待ち。生ログはGit外。
- 床線から車体中央までの概測は始点425 mm、終点258 mmとユーザー報告。車体が床線の同じ側なら床線に近づいた量は167 mm。右壁側への移動として符号が一致する場合、LiDAR壁距離縮小174.5 mmとの差は約7.5 mm、ODOM右6.2 mmとの差は約160.8 mm。床線に対する左右は未確認。今回の試行の概測であり、一般的な精度評価は未実施。
- 床線は車体右側の1 m基準とユーザーが確認。床線実測は右へ167 mm、同区間のLiDAR右壁距離縮小174.5 mm（差7.5 mm）、ODOM右6.2 mm（差160.8 mm）。この3 m低速試行では横ずれ評価に右壁LiDARを優先する。
- F405 SWDを接続した10 rpm前進再試行は、右壁接近20 cmで約2.22 mにて停止。J4の生タイマと累積は+144 count（右3.2 mm相当）で一致、ODOMは始動前に対し右3.4 mm・方位+0.013°。中央idle・励磁OFF。ユーザー現認では機体は自身の初期方位に沿って直進し、床線に対する初期方位のずれが主因候補。床線を横切る距離と機体初期座標での横滑りは異なるため、次の比較では励磁前に車体の前後2点を床線に合わせる。

## 2026-11-23 Codex: LiDARの方位基準と横補正で2 m反復
- 現地Optionsで低速壁合わせを実施し、右壁方位差−0.08°・距離1.303 mで停止。旋回上限8 rpm・ガード0.50 m。続いて新しいOptionsで同距離を目標とする横補正を適用し、15 rpm・片道2 mを2往復完走。中央idle・励磁OFF・LED待機。
- 発進時のLiDAR法線角差は−0.07°/+0.18°、F405最大方位変化は各0.65°/0.61°。右壁距離目標からの範囲は−23〜+23 mm/−30〜+21 mm。各折返しのLiDAR壁距離変化は−15/−29 mm、初期壁法線にF405変位を投影した予測は−11/−16 mm。帰着時の各往復始点からのODOM横変位は左1.9 mm/右1.7 mm。
- LiDARは外界に対する初期方位・壁間隔・クリアランス、F405はその初期状態からの機体の相対変位・方位変化に使用。投影との差は同一壁面の仮定に依存する。独立床基準での比較や補正あり／なしの対照試験は未実施。生ログはGit外、ファーム変更なし。
- 同じ右壁目標1.3034 m・横補正で20 rpmへ上げ、片道2 mを2往復完了。初期右壁角+0.35°/+0.07°、壁距離誤差−17.7〜+16.4 mm/−18.3〜+11.6 mm、F405最大方位変化0.44°/0.60°。折返しの右壁接近はLiDAR 29.9/20.3 mm、F405を初期壁法線へ投影した推定は23.5/20.2 mm。帰着時の横変位は左0.4 mm/右18.4 mm、右壁距離の帰着差は−5.2/−0.7 mm。2往復目の帰着では両推定に約18 mmの差が残り、床の独立実測なし。中央idle・励磁OFF・LED待機。生ログはGit外。

## 2026-11-23 Codex: 長距離試験の床マークとLiDAR基準地図
- 手前へ人力移動し、ユーザーが新しい始点と床マークを確定。静止ODOM 400件（boot68/epoch1/config5）とLiDAR 157スキャンを保存。右壁距離1.446 m、右壁に対する機体初期方位+3.24°、前方通路最短観測5.945 m。中央idle・励磁OFF。
- 静止点群から25 mmグリッドの部分地図（PGM/YAML）を作成。地図X軸を右壁平行とし、床マーク位置のLiDARを地図(0,0)に保存。F405の初期変位・融合方位をゼロにする変換と、地図へ置く変換を数値照合。F405設定、実行中のTF、原点Flashは変更なし。地図は静止1視点、LiDAR取付並進は未実測。成果物はGit外。次は同じ床マークから初期方位を合わせ、前方の空きを確認して長距離試験を行う。

## 2026-11-23 Codex: 機体TFの引継ぎ文書
- 既存の全体URDFの履歴と現行の座標系設計を照合し、[機体とセンサーのTF引継ぎ](docs/software/ROBOT_TF_REFERENCE.md)を追加。配信担当、足回り関節の照合、LiDAR・IMUの採寸、地図始点から機体中心を出す変換を整理。
- mini PCではプロジェクトURDF本体が見つからず、既存ルートと関節名は開発履歴を参照。次はURDF正本の原点と固定ジョイントを確認し、足りないLiDAR取付値を測る。TF設定・ファームは変更していない。
- mainの `350cf9a` のTF正本を作業ブランチに取り込み、制御上の機体中心 `base_link` から既存CADルート `urdf_base_link` とLiDARへの静的TFを起動できるROS launchを追加。CADルート変換は正本値、LiDARは6成分を明示入力。別DDSドメインのJazzyで両TFと合成変換の読戻しを確認、全体チェックPASS。
- CAD由来の暫定LiDAR取付で、既存地図始点での機体中心を前後−15.1 mm・左267.4 mm・方位+3.24°と算出し、仮の地図–ODOM変換をGit外に保存。移設後のスキャン原点XY・姿勢は現物確認待ち。実機TF・URDF・ファームは変更なし。

## 2026-11-23 Codex: TFを使う自己位置推定の初期化
- ROS 2のシャドー推定に、スキャン時刻の `base_link → laser` 固定TFから平面取付値を取得する選択肢と、地図上のLiDAR姿勢から機体中心を初期化する `set_laser_origin` を追加。TF未着はUNINIT、従来の機体中心指定と静止・壁照合は維持。URDFは別作業。
- 別DDSドメインのJazzyで、非ゼロの並進・取付yawと機体初期yawを使った合成テスト、世代変化時のLOSTと従来経路、launchの起動と停止を確認。全体チェックPASS。現物LiDAR取付と点群地図による実機再局在は未検証。

## 2026-11-23 Codex: 既存地図でのNav2 AMCL比較
- ユーザー方針に合わせ、ライブ地図照合の比較候補に標準Nav2 AMCLを使用。別Pixi環境にJazzyのAMCL・Map Server・Lifecycle Managerを導入し、コース地図と全方向移動モデルを使うシャドーlaunchを追加。制御用TFの配信なし。
- 現地の新しい静止スキャンを別DDSドメインで再生。保存始点から初期値を144 mm・3°ずらし、20更新後の差は37 mm・0.57°。単一視点地図とCAD取付候補による相対比較であり、走行・独立真値・再局在は未検証。試作の停止スキャン照合はローカル比較用に保持し、配信には使わない。全体チェックPASS。

## 2026-11-23 Codex: 実走ログでのAMCLとF405比較
- 新しい床マークで地図保存時のODOMと照合。壁合わせは舵再整列後に壁方位差約0.8°が残り、0.6°判定で停止。角度差を記録して右壁目標1.427 m・20 rpm・片道2 mの比較試験を開始し、1往復完走。帰着時の壁距離約1.462 mは開始許容の30 mmを超え、2往復目は発進前に停止。中央idle・励磁OFF・LED異常表示9。
- 別DDSドメインで3,118スキャンをAMCLへ再生し、姿勢130件。F405の取得時計をホストへ近似変換（受信残差p95 6.83 ms）。初期姿勢との差を各系統で比較すると、折返しのAMCL−F405は前後−69 mm・横+32 mm・yaw−1.45°、帰着は−43 mm・+34 mm・+0.06°。隣接AMCL更新からF405変位を差し引いた平面補正の最大16 mm、p95 11 mm。
- 単一視点地図・暫定LiDAR取付での比較。床の独立真値は未取得。AMCLは姿勢の比較のみで、駆動・運転許可・実機TFの配信に使用していない。生ログ・再生結果はGit外。
- 始点と折返しの静止スキャンから、元地図の観測済みセルを保持し未観測部だけ埋めた2視点候補を作成。F405と暫定取付で配置し、観測済みセル+5404（+12.6%）。地図作成に使用した26スキャンを両条件とも除外し、同一2 m走行の3092スキャンを各地図で2回再生。各129 pose更新。
- 最大平面補正は単一視点16.7〜22.7 mm、2視点11.3〜13.3 mm。折返しでのAMCLとF405の絶対方位差は1.53〜1.98°→0.08〜0.10°。帰着の平面差は約38〜54 mm→63〜65 mm。局所更新は滑らかになったが帰着差の改善は確認できず、別走行の独立真値で比較する。候補地図・再生ログはGit外。実機走行・制御変更なし。
- 地図作成に含めていない20 rpm・片道2 mの1往復を新規取得。中央idle・励磁OFF・LED待機。3,254スキャンを元地図と2視点地図で再生し、各136 pose更新。折返しのAMCLとF405の前後差は127→16 mm、最大平面補正25→16 mm。床印との照合区間（励磁前→帰着）の推定変位はF405後方0.2/右13.2 mm、元地図AMCL後方15.3/左29.0 mm、2視点AMCL後方37.9/左45.1 mm。右壁距離は真横ビームで28.4 mm増。車体を帰着位置に残し、床印の現地値待ち。
- 独立2 m往復の帰着後、ユーザーが床印の同一点を目視し、右壁から離れる側へ約45 mm、車体の向きも変わったと報告。横方向は2視点AMCL左45.1 mmが概測に最も近く、元地図AMCL左29.0 mm、F405右13.2 mm。角度・前後量は未測定で、印位置と機体中心の差により回頭分が含まれるため、機体中心の横変位精度は未確定。
- 独立した20 rpm・片道2 mを2往復完了し、中央idle・励磁OFF。両地図で新規5,816スキャンを再生。折返しでのAMCLとF405の前後差（絶対値）は元地図226/61 mm、2視点地図2/14 mm。最大平面補正は23.5→15.4 mm。今回の励磁前→最終帰着の横変位はF405右9.6 mm、元地図AMCL右0.6 mm、2視点AMCL左29.2 mm。LiDAR真横の壁距離増加は20.5 mm。
- ユーザー現認で最終帰着は前回試験前の床印から約65 mm、方位は始点と似た状態。以前の同じ印から壁と反対側へ約45 mmだったため、同じ側なら今回分は約20 mm。AMCL再生の3系列を等縮尺XY・横変位・同期スライダーで比較するブラウザビューアーを追加し、Chromiumで描画と操作確認。今回のデータ入りHTML・生ログはGit外。

## 2026-11-23 Codex: AMCLライブ比較と更新レート改善
- 中央V2走行ログのF405 poseを任意の非ブロッキングUDPで別ROSドメインへ複製する設定を追加。AMCLを制御から独立させ、暫定LiDAR取付と2視点地図で20 rpm・片道2 mを各設定で1往復完走。中央idle・励磁OFF、両試行でUDP送信エラー0。全体チェックPASS。
- 移動更新しきい値20→5 mmで、実走の中央値による更新レート3.32→10.14 Hz、最大間隔360→135 ms。報告スキャン時刻から姿勢受信までのp95は49.9→49.5 ms。古いAMCL姿勢を保持した場合にF405上で進む距離のp95は22.1→8.4 mm。ビーム数・粒子設定は維持。
- 同一走行再生（強制更新なし）で20/10/5 mmは3.33/6.64/13.02 Hz。実走5 mmでもAMCLとF405の横変位差は最大126 mmであり、レート向上後も比較用に留めた。次は時刻付きAMCL補正を現在のF405へ伝播しつつ、暫定TF・地図に伴う横位置差を独立計測で検証する。生ログはGit外。
- AMCL遅延を励磁OFFの静止スキャンで分解。時刻付きF405 TFを使用した73 poseの中央値／p95は、LiDARヘッダ→最初の購読22.2／25.4 ms、中継0.45／7.1 ms、中継先スキャン→AMCL受信3.7／14.0 ms、合計29.6／41.6 ms。観測上、スキャン時刻をカバーするTFは中継時に到着済み。固定ODOMの109 poseでは合計28.0／36.1 ms。Hokuyoは25 ms周期で現1081点のビーム時間幅約18.75 ms。ヘッダはドライバの受信呼出し前の時刻を起点に計算され、測定は物理取得時刻の校正値ではない。次はF405を用いた現在時刻への伝播と、健全性判定を比較用に検証する。生ログはGit外、走行・構成変更なし。

## 2026-11-23 Codex: F405とAMCLのライブ軌跡表示
- 同じROSドメインからF405とAMCLを購読し、暫定始点基準で座標を揃えてリアルタイム表示する受信口を追加。XY・横変位・系列別の受信経過時間を表示し、直近180秒を確認できる。
- 励磁OFFの実機で両方のデータが受信口まで届くことを確認。mini PCのChromiumでライブ画面を開き、確認後に実機USBを解放した。次回走行時は既存のUDP複製とAMCLを同じROSドメインで起動して軌跡を比較する。

## 2026-11-23 Codex: 直動ログからのAMCL用固定地図
- 保存済みの片道2 m往復から、往路141・復路148スキャンを使用。F405の取得時計をホスト時刻に近似対応させ、スキャン受信時刻まで姿勢を補間し、暫定取付TFで登録した。両方向に支持がある未観測セルだけ25 mmの2視点地図に追加（障害物171、空き2,988）。既存観測セルは保持した。
- 地図生成に使っていない別走行2往復の5,816スキャンを、同条件のNav2 AMCLで各地図に再生（各243姿勢）。2視点地図→走行点追加で、折返しのF405に対する前後差の絶対値は42.0/18.1→0.7/16.7 mm、平面補正p95は10.7→9.8 mm。励磁前から最終帰着までの横変位はAMCLで左7.2→左6.1 mm、現地概測は左約20 mm。再生は各1回で、絶対精度の改善は未確認。
- 地図と軌跡の比較はローカル出力。次は複数の独立ログで壁の位置がそろうかを確認し、10 mm候補を元スキャンから生成して同一条件で比較する。

## 2026-11-23 Codex: AMCL地図の25 mm・10 mm比較
- 始点の157スキャンから得た中央値の反射点と、同一の直動ログ289スキャンを同じコース座標に投影。共通範囲12.35×9.35 mを25 mm（494×374）と10 mm（1235×935）でそれぞれ生成。走行点は往復で支持された未観測セルに追加。PGMは185 kB／1.15 MB。
- 地図作成と別の片道2 m×1往復・2往復を、移動更新しきい値5 mm・強制更新なしで各地図に再生。3,254／5,816スキャン、AMCL姿勢668／1,340件は両版同数。初回の並列起動はDDSドメインが重複したため除外し、各系統を独立ドメインにして再試験した。
- 25→10 mmで帰着の横変位は、1往復で左14.0→27.9 mm（床印約45 mm）、2往復で左54.3→35.3 mm（床印約20 mm）。折返しでのF405との前後差の絶対値は12.6→52.9 mm、8.2→3.8 mm、33.2→44.7 mm。横の床印概測には近づいた一方、前後と独立真値での改善は未確認。各条件1再生。地図・軌跡比較はローカルに保存。次は複数の直動ログで壁の位置を照合し、地図登録の偏りを評価する。

## 2026-11-23 Codex: 直動ログの右壁登録を照合
- 20 rpm・片道2 mの5ログ（計6往復）から有効な右壁観測11,747件をF405と暫定取付でコース座標へ変換。共通の前後位置0.25〜1.75 mを25 cm刻みで比較すると、同じ区間の走行別・方向別中央値は横位置で141〜167 mmに分散。走行点の単純な追加で10 mmの壁位置を再現できる状態ではなく、取付・ODOM・壁検出の寄与は未分離。
- 地図作成に使う289スキャンだけ、右壁観測の±0.30秒中央値で横位置・方位を合わせた10 mm候補を作成。別走行1往復・2往復を未補正版と再生（各3,254／5,816スキャン、各668／1,340 pose）。帰着の横変位は左27.9→37.3 mm（床印約45 mm）、左35.3→43.4 mm（床印約20 mm）。平面補正p95は3.8→4.3 mm、3.1→3.6 mm。全体の改善は確認できず、比較用候補として保持。地図・ビュー・ログはローカル。
- 次は右壁の同一物理区間を固定して再計測し、壁に沿う位置を拘束する前壁・角と併せてスキャン配置を評価する。

## 2026-11-23 Codex: 地図拡張用の片道3 m直動試験
- 監視と往復経路の現地確認後、中央再起動・無励磁チェックを通し、現地Optionsで20 rpm・片道3 mを開始。開始前の前方最短5.94 m、右壁目標1.559 m、既存の前方0.60 m・右壁接近0.10 mガードを使用。
- 往路38.4秒、F405前方約2.605 mで右壁距離1.559→1.459 mの接近ガードが作動。折返しなし。停止後に中央idle・motor_en=0を読み戻した。静止時の真横ビームも1.557→1.461 m。車体は停止地点、往路1,279スキャンと停止後の静止スキャンはGit外。
- 3 mの往復地図への取り込みは保留。往路の観測は比較に使える。再試験前に右壁の形状と実際の機体軌跡を切り分け、停止地点からの復帰を現地と合わせる。

## 2026-11-23 Codex: ライブビューの試験原点
- ライブビューに地図IDごとの名前付き原点を追加。停止中のAMCL機体中心姿勢をブラウザに保存し、XYの原点と方位、現在の車体軸での前後・左右・方位差を表示する。F405速度無効・動作中・受信途絶・世代変更では登録と相対量表示を止める。
- 合成メッセージで静止・移動・欠測・世代変更を確認し、HTTP読出しとChromiumでの登録・相対量・地図ID切替・保存の読戻しを確認。実機の床マークとの照合は次の試験。直動と高速化の結果が揃うまで走行中のAMCLフィードバックは保留。

## 2026-11-23 Codex: 地図と走行軌跡の重ね合わせ
- 2往復の保存ログを10 mmのF405登録地図に重ねたローカルHTMLを作成。地図の原点・解像度を使い、F405と両AMCL候補をコース座標の等縮尺で表示する。軌跡周辺と地図全体を切替可能。Chromiumで地図描画を確認し、mini PCのブラウザで前面表示。

## 2026-11-24 Codex: 地図の始点と右壁の表示を照合
- 10 mm重ね合わせのF405・AMCL両候補の各1,340機体中心点を占有グリッドで照合し、全点が空きセル。地図作成時のLiDAR原点と機体中心は暫定取付で約268 mm離れており、ビューに両方の目印を追加した。
- 始点寄りの右壁直線はコース座標のY ≈ −1.44 m。X=1〜2 mではその奥の占有点が元の静止地図にも見える。地図のセルは編集せず、同一壁区間の実測と生スキャン照合で壁の形状と配置誤差を切り分ける。

## 2026-11-24 Codex — C・E 中央の文書と未追跡ファイル
- 現行の中央V2 G474、mini PC USB、自動直動、比較専用AMCLを両READMEに記載。Teensy/ESP32の説明を旧構成として保持。
- npmの11月6日付ログに `npm install claude code`。ルートのpackage.jsonの依存2件とlock、node_modulesが対応する。node_modules/はignore推奨。package*.jsonは将来の正規manifestも隠すため共有ignoreは非推奨。
- .claude/worktrees/にはGit登録済みのoscillation-isolation作業ツリーがある。端末の.git/info/excludeでの除外を推奨。4件とも削除・除外設定変更なし。

## 2026-11-24 Codex — B 中央V2版管理とソース統合案
- 11月22日の全Flash読戻し記録と一致する中央V2のBINを登録。CURRENTのcentralは `central-v2-rc100-d60e2d4`。中央のsemverは未記録。駆動3基のdev.14と区別した。
- 統合案：まず現作業ブランチから統合用ブランチを切り、共通祖先から `codex/central-v2-monitor` の中央モニター、依存ドライバ、ビルド設定、ホスト試験を特定して取り込む。駆動側の同名設定・共通codecの差分を照合し、駆動と中央の両方をビルドする。中央はmanifestの構成でBINを比較し、差異を記録する。確認後に作業ブランチ向けPR、その検証済み差分をmain向けPRとする。統合・書込みは未実施。

## 2026-11-24 Codex — D AMCL静止ログ再生
- 隔離したROSドメインで34試行。10 mmと25 mmの両地図で、並進・回転を同時にずらした8条件はいずれも10秒以内の収束0/8。初期ずれなしの静止ばらつきと判定基準、全条件の結果を docs/software/LOCALIZATION_FRAMEWORK.md に記録。
- 同じ32スキャンを繰り返した評価で床実測は含まない。AMCLは比較専用を継続。次は現地で床マークとの独立比較。

## 2026-11-24 Codex — A 地図生成ツール
- tools/linux/ に6コマンドを収録。保存ログから再生成したF405 10/25 mm、右壁補正10 mm、静止点追加・走行点追加25 mmは、既存PGM・YAML・要約とバイト単位で一致。合成も旧版と一致し、重ね合わせの画像・座標・軌跡を照合。
- 単体テスト3件追加。scripts/check.sh 全体PASS。実行例は docs/software/ROS2_LOCALIZATION_AND_TRAJECTORY.md。再生結果・個体入力はGit外。

### Claude差分レビュー引継ぎ
- ブランチ `claude/drive-control-2026-11-16`、前回 `447e81f`。C/E `deb8f3f`、B `07e106f`、D `b3aa191`、A `2a3831e`。11月24日19:24:55 JST、中央USBの周期通知を読取り専用で受信し `port=idle`、`motor_en=0`（励磁OFF）。送信・走行・再起動・書込みなし。
- A〜E完了。中央V2ソース統合は提案まで。中央V2のsemverは未確認。次の現地作業は床マーク帰着3回以上と独立実測。要相談は実機試験の実施時期。部品・配線・操作負担・安全上限の変更なし。
- 終了時には .claude/worktrees/ が端末の .git/info/exclude で既に除外されていることを確認。npmの3項目は未追跡のまま。

## 2026-11-24 Codex — 自己位置推定を走行試験の採点に使う方針
- 承認済みの目的、床印からの初期化、地図補正の評価専用運用、楕円・旋回への拡張を確定事項に追記。次は保存ログを参照経路に照合し、床印の報告値と比較する。

- 現地比較は独立した0.5 m・10 rpm往復を3回とする計画。測点・向き・地図ID、毎回の再起動と無励磁確認、Options操作と停止後測定の順序を試験手順に記録。実施には現地の立会いと原点の対応確認が必要。

## 2026-11-24 Codex — 直動評価器と過去4走行の照合
- tools/linux/trajectory_evaluate.py を追加。試行・往復脚ごとの横ずれ最大/RMS/p95、方位最大/終端、停止位置の誤差、推定源間差、有効範囲と欠測を保存ログから出力。参照線への座標投影を測定値の集計と分けた。回帰試験5件を含む scripts/check.sh が通過。
- 過去4走行を再生。3 m往路終点の床線は右167 mm、当日の壁距離変化は右174.5 mm、今回の投影値は右153.0 mm、F405は右6.2 mm。1 m帰着は床の左10〜15 mmと壁・F405が整合。2 m帰着2件は右壁・AMCLが床と同方向。測点・窓の違いと全数値を自己位置推定フレームワーク§18.5に記録。次は新規床印試行。

## 2026-11-24 Codex — 床印帰着 1回目
- ユーザーが前回の印に合わせ、前方の空きを確認。始点右壁1.444 m（登録時1.446 m）から保存した床印の機体中心姿勢を暫定採用。比較用10 mm地図へ初期姿勢を渡し、最初のAMCL受信後に現地Optionsで開始。始点の手採寸は「印に合わせた」として記録。
- 中央再起動・3基100周期の無励磁確認後、10 rpm・0.5 m往復完了。励磁前→帰着でF405 前4.0/左2.8 mm、AMCL 後18.9/左7.0 mm、右壁投影 右0.9 mm。20:13:38 JST 中央idle・motor_en=0を周期通知から読戻し。帰着の床実測待ち。次は床印へ再整列し、別試行として再起動・無励磁チェックから繰り返す。

## 2026-11-24 Codex — 新しい測定印からの2回目
- 1回目の帰着はユーザー目視でずれを判別できず、mm値は未測定。その位置にユーザーが新しい印を付けて2回目を開始した。
- 中央再起動・無励磁で全3基100周期適用、ODOM 163件・組立途中の置換1件。AMCL初期姿勢確認後、現地Optionsで10 rpm・0.5 m往復。往路・復路の両終了イベントあり。復路終了2.68秒後の静止待機中に駆動フィードバック監視で停止し、計画の正常終了には含めない。終了直前のID3 STATE受信経過109 ms（健全条件100 ms未満）、ID1/2は4 ms以内。欠落の原因は未特定。20:17:42 JSTに中央idle・motor_en=0を読戻し。
- 励磁直前から帰着静止までの評価はF405 前2.0/左0.9 mm、AMCL 後18.5/右2.0 mm、右壁投影 左3.0 mm。床採寸待ち。3回目は未実施。次回も既存の駆動監視・上限を維持する。
- 2回目の帰着後、新しい印に対するユーザー概測は前へ約2 mm、壁から離れる側（左）へ約2 mm。推定－床概測の差（前・左を正）は、F405が前後約0 mm・左右約−1 mm、AMCLが前後約−20 mm・左右約−4 mm、右壁投影が左右約+1 mm。この1回ではF405の前後・左右と右壁投影の左右が概測に近い。測点の機体中心からの距離・方位差の床実測・採寸の不確かさは未記録。一般的な精度は未判定。

## 2026-11-24 Codex — 3回目の帰着とAMCL前後差
- 車体を動かさず、床の開始値を前約2/左約2 mmとして独立試行。中央再起動後、全3基が無励磁100周期適用、ODOM 163件・組立エラー1件。AMCLの保存床印姿勢からの初期化・受信を確認し現地Optionsで10 rpm・片道0.5 m往復。auto_doneあり、20:21:05 JSTに中央idle・motor_en=0を受信。
- 3回目の開始から帰着の推定変位はF405 前2.3/右0.4 mm、AMCL 後10.0/左20.6 mm、右壁投影 右4.1 mm。床の終了値は測定待ち。3回とも往復両脚を終え、計画正常終了2件、帰着待機で監視停止1件。
- 2回目のAMCL－F405の地図X差は初回姿勢−0.2、励磁直前付近−27.1、往路終端−28.5、復路終端−48.9、終了時−47.4 mm。静止時にもAMCLの地図位置が変化し、往復中の前後差は主に復路で拡大。壁平行方向の観測の弱さは候補、原因未確定。現段階でAMCL単独によるmm単位の帰着採点は保留。
- 3回目の帰着後、ユーザー概測は同じ床印に対して前約3 mm・左右約0 mm。開始時（前約2 mm・左約2 mm）を引き、今回の床変位は前約1 mm・右約2 mm。F405との差は前後約1 mm・左右約2 mm、右壁投影の左右差は約2 mm、AMCLとの差は前後約11 mm・左右約23 mm（いずれも絶対差）。
- 新しい印で数値を比較できた2回（2・3回目）では、床概測との差はF405が前後・左右とも概ね2 mm以内、右壁投影は左右で概ね2 mm以内。AMCLは前後が両回とも後方に偏り、横も3回目は床と逆方向。短距離帰着の前後はF405、横はF405と右壁投影の照合を当面の判断材料とする。右壁投影は前後を単独で測れず、過去3 m往路ではF405が大きな横ずれを取りこぼした。床計測2件は独立の精度保証には足りず、走行中の軌跡・方位の床真値は未測定。AMCLは評価専用を継続。
- AMCL差の区間別再確認：各試行の励磁要求時を基準に、イベントに最も近いAMCLサンプル（受信時刻－報告age）で同時刻対応のF405との差を比較。地図X方向の相対差は1/2/3回目の順に往路終端 −8/−1/−12 mm、復路終端 −26/−22/−18 mm、最終待機終了 −24/−20/−12 mm。全3回とも復路で後方差が増え、待機中に一部戻る。3回目の地図Y差は往路終端 +2 mmから復路終端 +20 mmへ拡大。床真値は途中になく、地図・観測モデル・時刻対応の寄与は未分離。

## 2026-11-24 Codex — 保存ログでAMCLの前後ずれを切り分け
- 床印3走行で前方約6 mの同一反射3区画を追跡。床概測のある2・3回目の前後帰着は床+2/+1 mm、前方LiDAR +2.8/+1.8 mm、F405 +2.0/+2.3 mm、AMCL −18.3/−10.5 mm（共通静止窓）。折返しのF405はLiDARより10〜13 mm長いが、途中の床真値はなく半径・滑りは未判定。
- 右壁単独は前後への感度が弱く、前方横断面には前後の手掛かりあり。3試行では前壁から遠いほど前後粒子分布が広がる傾向は確認できず。スキャンと対応ODOMの時刻差の距離換算は最大0.9 mm未満。
- 同一の第3走行を7設定×3シードと確認用2回で再生。60/180/360ビームの終了時前後変位中央値は後22.6/24.2/25.8 mm。αを下げると中央値は床に近づくが、同条件で後26.7〜前10.0 mm。現行設定を維持する。
- 前後の連続評価はF405、独立照合は同一前方反射を追えたLiDAR。横と壁に対する方位は右壁LiDARを優先し、AMCLは比較用。前後の原因を一つに特定できず、距離倍率の判断には折返しでも床の前後採寸が必要。§18.6に位置別共分散・全設定・測定条件を記録。既存ログだけを使用。

## 2026-11-24 Codex — LiDARの距離・入射角別の再現性
- 既存3試行・静止9窓の同一ビームで距離帯・面への入射角を分けて再集計。正面寄りの単発距離の絶対偏差p95は2 m未満9.5 mm、5.5〜6 mと6〜7 mはいずれも13.0 mm。2〜4 mでは正面寄り12.0 mm、斜め17.0 mm。距離だけではAMCLの後方偏りは説明できない。
- 自己位置推定フレームワーク§18.7に数表、対象選別、距離と軸別観測の使い分けを記録。絶対距離精度・材質差・無反射時の捕捉率は未評価。次は距離・入射角・追跡区画・残差を併記し、独立した床測定で重みの妥当性を確認する。実機操作・推定設定変更なし。

## 2026-11-24 Codex — 前方特徴がある区間だけを直動の前後評価に使う
- 静止ログから横に離れた前方反射区画を登録するCLIと、軌跡評価器の任意入力 `--lidar-front-profile` を追加。複数区画が一致した時刻だけ前後変位を出し、右壁は横・方位専用。F405前後値で欠測を補間しない。使い方は自己位置推定フレームワーク§18.8。
- 床印3試行を再生。励磁前→帰着の前方LiDAR変位は前2.7/2.8/2.0 mm、各脚の有効時間98%以上。3回目の復路の正面を人工欠測にすると前後の有効時間0%、停止値null、右壁評価100%。6 mで切ると3試行とも帰着時に区画不足となった。scripts/check.sh 全体PASS。
- 独立測量・別コースは未検証。次は試行開始時に登録した面とその区画が同じかを確認して使用する。実機操作・制御変更なし。

## 2026-11-24 Codex — 直動評価の観測源を確定
- 床印3試行後のユーザー判断を確定事項に記録。標準はF405＋右壁＋前方LiDAR、AMCLは比較用。次は3 m・20 rpmから段階的に距離・速度を広げ、少なくとも各条件1回は折返しで床の前後距離を採寸する。

## 2026-11-24 Codex — 段階試験の評価器と初回往路
- 評価JSONに主要3系列の段階表と別走行の保存原点復帰の照合を追加。AMCLは任意。過去の別ログで世代・原点対応を検証、scripts/check.sh PASS。
- 3 m・20 rpm往路：開始印合わせ・前方確認後、中央再起動と全3基100周期の無励磁確認、現地Optionsで往路完了。終点静止F405前2998.4 mm、往路の右壁投影横ずれ最大114.4/RMS65.2 mm、F405方位最大0.401°、右壁方位最大2.383°。前方特徴の有効時間23.1%、折返しの前方LiDARは欠測。20:40:47 JST 中央idle・励磁OFF。折返し床実測待ち。横投影は初期軸基準で、壁間隔変化そのものではない。

## 2026-11-24 Codex — 3 m試験の保存原点復帰
- 往路20 rpm・折返し床概測2,970 mm、壁側へ約10 mm。ユーザー指定により折返し値は参考。F405との差28.4 mmから距離倍率・車輪半径を変更せず、開始印への帰着を主に評価する。
- 復路は既存の保存原点復帰上限10 rpm。中央再起動・無励磁チェック（3基100周期、ODOM164件・復号エラー0）後、現地Optionsで正常終了。20:49:45 JSTに中央idle・motor_en=0を読戻し。帰着床印は現地確認待ち。

| 脚 | rpm | 右壁投影横ずれ 最大/RMS mm | 停止時F405 前後/横 mm・方位 | 停止時 前方LiDAR前後 / 右壁投影横 mm |
|---|---:|---:|---|---|
| 往路 | 20 | 114.4 / 65.2 | 前2998.4 / 左3.3・+0.103° | 欠測 / 右111.8 |
| 復路 | 10 | 113.5 / 59.8 | 前2.2 / 右1.2・+0.114° | 前8.2 / 左16.9 |
- 帰着床印のユーザー概測は前約7 mm・壁から離れる側（左）約17 mm。前方LiDARは前8.2 mm、右壁投影は左16.9 mmで、両軸とも方向・大きさが概測に近い。F405は前2.2 mm・右1.2 mmで、特に横方向は床概測と反対。折返しの前方特徴は欠測、往路途中の床真値もないため、この一致は帰着位置についてのみ。床採寸は概測で、単発の差から精度や距離倍率は決めない。

## 2026-11-24 Codex — 4.5 m・20 rpm 往路
- 事前前方最短5.940 m、右壁距離1.462 m。中央再起動後の無励磁で3基各100周期、ODOM164件・復号エラー0。現地Optionsで往路正常終了、20:55:06 JSTに中央idle・励磁OFF読戻し。復路未開始。

| 脚 | rpm | 右壁投影横ずれ 最大/RMS mm | 方位ずれ最大 F405/右壁 | 折返しF405前後 | 折返し前方LiDAR |
|---|---:|---|---|---|---|
| 4.5 m往路 | 20 | 214.8 / 124.5 | 0.324° / 2.962° | 前4498.2 mm | 欠測（脚の有効時間17.6%） |

- 右壁投影は初期機体軸を基準とした推定で、壁との実距離の減少量とは異なる。折返し床概測と帰着評価待ち。
- 折返し床概測は前4,445 mm、壁から離れる側約10 mm。F405との差53.2 mmは参考値。半径補正なし。右壁フィット距離の0.5秒中央値は励磁前1.4610 m→停止時1.4449 m（約16 mm縮小）。右壁投影の終点右215 mmは、生の壁間隔差に加えて、始点壁法線と4.498 mのF405前進量から求めた斜行成分を含む。床で右215 mmを確認したとは扱わない。
- 4.5 mの保存原点へ復路10 rpmで正常帰着。中央再起動・無励磁確認（各100周期、ODOM164件、復号エラー0）と現地Optionsを経て実施。21:02:22 JST 中央idle・励磁OFF。復路の右壁投影横ずれ最大216.8/RMS114.5 mm。帰着静止はF405 前3.1/右1.1 mm・+0.024°、前方LiDAR 前4.8 mm、右壁投影 左36.7 mm・−0.160°。開始印との床概測待ち。
- 4.5 m往復の帰着床概測は今回の開始印から前約5 mm・左（壁から離れる側）約37 mm。前方LiDAR前4.8 mm、右壁投影左36.7 mmと方向・大きさが整合。F405は前3.1 mm・右1.1 mmで、横変位は床概測と反対方向。以下は各試行の開始印基準、床は概測。

| 片道（往路20・復路10 rpm） | 帰着床 前後／左右 | 前方・右壁LiDAR 前後／左右 | F405 前後／左右 |
|---|---|---|---|
| 3 m | 前約7／左約17 mm | 前8.2／左16.9 mm | 前2.2／右1.2 mm |
| 4.5 m | 前約5／左約37 mm | 前4.8／左36.7 mm | 前3.1／右1.1 mm |

- 各距離1試行。今回の2帰着では床の横ずれを右壁LiDARが捉えた。長距離の途中・折返しでの右壁投影や距離による誤差増加率までは検証できていない。次の段階は片道3 m・往路30 rpm、保存原点復帰10 rpm。
- 帰着時の並進と方位を切り分けるため、開始・帰着の静止0.5秒のビーム別中央値を暫定取付TFで機体中心へ変換し、F405を初期値に平面の点対線照合（対応距離120 mm以内、ロバスト尺度8 mm）を実施。3 mは前6/左17 mm、相対yaw約0°、4.5 mは前4/左34 mm、相対yaw約+0.02°で整合。4.5 mの対応点の法線残差絶対中央値はF405姿勢32.1→照合後3.8 mm。帰着残差は主に横並進。走行途中の斜行・回頭や原因まではこの終端比較では識別できない。方位の絶対精度は未検証。

## 2026-11-24 Codex — F405位置で往復の右壁観測を対応
- 開始機体軸に投影したF405前進量を100 mmごとに分け、各脚5スキャン以上、F405前後速度の絶対値12 mm/s以上の区間で中央値を比較。壁法線の角度差は機体yaw変化と逆符号にして、同じ前進位置での復路−往路をF405と照合した。
- 方位差の2系列間の絶対差は3 m・30区間で中央値0.129°／最大0.853°、4.5 m・45区間で0.081°／0.400°。4.5 mでは復路の右壁距離が往路より大きく、その差の中央値は折返し寄り4–4.5 m区間で2.8 mm、3–4 mで12.9 mm、2–3 mで22.4 mm、1–2 mで24.1 mm、始点側0–1 mで28.9 mm。F405の連続方位と壁の角度が概ね整合しつつ、往復軌跡の横方向の開きが始点側ほど大きくなる。機体の斜め並進と小さい方位差の寄与は未分離。区間はF405距離で仮対応し、同一物理面の独立識別はしていない。実機操作なし。
- 3 m・30 rpm準備で中央再起動と無励磁確認（3基100周期、ODOM168件・復号エラー0）。前回と同じ右壁距離プロファイルによる横補正の上限は20 rpmで、走行計画読込時に拒否。Options待ち・発進なし。21:15:04 JSTに中央idle・motor_en=0を確認。要相談：上限を維持し、既存のF405横補正モードで20 rpm対照と30 rpmを比較するか。開始印への再整列後に壁距離を測り直す。

## 2026-11-24 Codex — F405横補正の速度比較・20 rpm対照
- 右壁プロファイルによる操舵を使わず、F405横補正ゲイン100 deg/m、右壁接近0.10 m・前方0.60 mのガードで片道3 m。中央再起動後に無励磁3基各100周期、ODOM166件・復号エラー0。現地Optionsで往路正常終了、21:19:38 JSTに中央idle・motor_en=0。
- 往路横ずれ最大/RMSはF405 6.6/4.2 mm、右壁投影112.4/60.5 mm。方位ずれ最大F405 0.259°／右壁2.231°。折返し静止はF405前2998.6 mm・右6.6 mm、前方LiDAR欠測。床概測待ち。次は既存10 rpmの保存原点復帰で帰着を評価し、同じ横補正で30 rpmへ。
- 3 m・20 rpm対照の折返し床概測は壁から離れる側へ約2 mm。右壁LiDARの静止0.5秒中央値は励磁前1.46019 m（20スキャン）、折返し1.46015 m（18スキャン）で、壁間隔の正味変化は約0 mm。壁法線は−92.29°→−90.48°で観測区間も異なる。これは折返しまでの正味変化で、途中の最大偏差や床概測2 mmの方向まで確かめた結果ではない。
- 3 m・F405横補正20 rpm対照の復路は10 rpmで保存原点へ正常帰着。再起動後の無励磁確認で全3基100周期、ODOM168件、復号エラー0。21:25:25 JST 中央idle・motor_en=0。開始→帰着の右壁距離中央値1.4602→1.4756 m（壁から約15.4 mm離れた）、法線−92.290→−92.386°。帰着静止は前方LiDAR前3.4 mm、F405前3.5/右0.5 mm・+0.014°、右壁投影左13.6 mm。復路の右壁投影横ずれ最大112.1/RMS59.4 mm。帰着床印は目視待ち。30 rpm未開始。
- 帰着時のユーザー概測は前約4 mm・壁から離れる側約15 mm。前後は前方LiDAR前3.4 mmとF405前3.5 mmが整合。横は開始→帰着の右壁距離増加15.4 mm（開始軸への投影は左13.6 mm）が概測と整合し、F405は右0.5 mm。3 m・往路20 rpm／復路10 rpm・F405横補正の対照値として記録。床は概測で、サブmm精度の検証ではない。

## 2026-11-24 Codex — F405横補正の3 m・30 rpm往路
- 初期マークに再整列し、20 rpm対照と同じ制御・ガードで往路速度を30 rpmに変更。中央再起動後の無励磁3基各100周期、ODOM174件・復号エラー0。現地Optionsで往路正常終了。21:28:53 JST 中央idle・motor_en=0。
- 静止窓の壁距離は1.46158→1.44209 m（壁に約19.5 mm接近、20 rpmではほぼ0）。壁法線−92.33→−90.59°。往路の右壁投影横ずれ最大136.8/RMS75.0 mm、F405横最大4.4/RMS3.3 mm。F405方位最大0.367°。折返し静止はF405前3005.4 mm・左3.4 mm、前方LiDARは欠測。各速度1試行、速度による系統差は未判定。次は床概測後に10 rpmで保存原点復帰。

## 2026-11-24 Codex — 右壁の横ずれ主指標を壁間隔変化へ修正
- 評価器のschema v2で横は始点の壁間隔からの変化、F405横と従来の投影は参考。始点法線・距離に静止複数スキャン中央値と外れ値除外を使い、欠測・壁面不連続は採点から除外。別撮りの復路は元の壁への対応を確認した区間から再開する。
- 保存ログ13脚の再評価表を自己位置推定フレームワーク§18.9へ追加。4.5 m往路 最大/RMSは旧投影215/125→壁間隔20.5/10.1 mm、F405横補正3 m・20 rpm往路は112/60→11.9/6.2 mm。3 m・4.5 m壁補正の帰着壁距離は左18.4/35.4 mm、床概測は左約17/37 mm、F405は右1.2/1.1 mm。4.5 m折返しの概測とは方向が一致せず、途中の独立真値は未取得。
- F405前後の4.5 m折返しは床概測より約1.2%長い。追加2回の折返し採寸まで倍率判断を保留。30 rpmは既取得の往路のみを再評価。実機操作なし。Linux単体131件とscripts/check.sh PASS。

## 2026-11-24 Codex — F405横補正・3 m往路30 rpmからの帰着
- 中央再起動・無励磁3基各100周期、ODOM168件・復号エラー0。往路ログの保存原点3.005 mを確認し、現地Optionsで復路10 rpmを正常終了。21:37:43 JSTに中央idle・motor_en=0を確認。
- 折返しと復路開始で壁距離中央値の差0.26 mm、法線差0.001°。評価器v2で復路の壁間隔変化 最大30.7/RMS17.6 mm、帰着は壁側へ28.6 mm。F405は前2.9/左0.2 mm・+0.047°、前方LiDARは前2.0 mm。20 rpm対照の帰着（壁から離れる側15.4 mm）とは横方向が逆。各条件1回。帰着の床概測待ち。
- 帰着床概測は開始印から前約3 mm・壁側へ約26 mm。前後は前方LiDAR前2.0 mm・F405前2.9 mmと整合。横は右壁間隔が28.6 mm縮小し、概測と同方向で大きさも近い。F405横は左0.2 mm。3 m・F405横補正の20 rpm対照では床は前約4 mm・壁から離れる側約15 mm、壁間隔も15.4 mm増加。両条件の復路はいずれも10 rpm、各条件1試行で速度による横ずれの再現性は未判定。
- F405横補正20/30 rpmを既存の同位置照合法で比較した。前進位置100 mmビンの往復中央値を比較し、復路−往路の右壁間隔を折返し側（2〜3 m）→中央（1〜2 m）→始点側（0〜1 m）の順に並べると、20 rpmは+1.5/+2.1/+10.0 mm、30 rpmは−2.0/−10.5/−19.6 mm。30 rpmの3区間で壁が示す機首の往復方位差は+0.10/+0.13/+0.18°、F405は+0.08/+0.07/+0.04°。全31ビンの方位差の食い違いは絶対値中央値0.055°・最大0.236°。微小な機首変化を伴いつつ往復軌跡の横方向の開きが始点側ほど増えた。方位制御の因果や横輪の滑りの特定には至らない。実機操作なし。
- 始点を基準にした折返し・帰着の採点は、対応する壁を観測できた軸についてLiDARを基準とする方針を確定事項に追記。F405は走行中の連続推定、床印は概測照合。長距離折返しで前方特徴を失った回のF405前進量は引き続き参考値。

## 2026-11-24 — 直動の反復と制御改版の進め方
- 次は3 m・F405横補正・往路30 rpm／保存原点復帰10 rpmの反復。20 rpm対照と同じ条件を保ち、各回の始点・折返し・帰着、右壁間隔の最大/RMS・有効時間、方位・停止理由を照合する。往路と復路の速度は別々に記録する。
- 同条件の再現性とガード停止の有無を見て距離・速度を一つずつ上げる。同じ傾向が繰り返されてから制御の変更仮説をまとめ、現行版と候補版を同条件で比較する。駆動ファーム側の変更を採用する場合は既存の版管理手順で候補を固定し、書込み前に対象・版を確認してユーザー了承を得る。今回は試験計画のみ、書込みなし。

## 2026-11-24 Codex — 3 m・30 rpm反復2の往路中断
- 開始印に再整列し、前回と同じF405横補正で試行。前方最短5.947 m、中央再起動後の無励磁3基各100周期・ODOM174件・復号エラー0。現地Optionsで開始したが、3 m到達前に Node permission lost で終了。21:47:59 JSTに中央idle・motor_en=0を受信。復路・再試行なし。
- 中断時のF405は前2735.6 mm・右6.0 mm・方位−0.102°、最終記録の前後速度は0.078 m/sで停止後の静止位置は未測定。右壁間隔は中断時+23.9 mm、実走区間の最大28.2/RMS18.8 mm。停止直前のSTATEはID1/2が0x3d、ID3が0x3c（許可ビット落ち）、報告fault値は全基0。許可失効の根因は未確定。完走・折返し・帰着の比較対象に含めず、次の増速前に許可失効の要因を確認する。
- 21:49 JSTに無励磁でCANを3秒観測。STATEはID1/2/3順に138/138/134件、全件fault=0。中央側CANの最終TEC/RECは全基0/0、現在bus-offなし。累積bus-offは0/0/1、最大TECは8/0/255で、ID3にbus-off履歴あり。中断との時刻一致は未確認。C620側は全基error-passive、TEC 128/128/129、累積bus-offは全基0。21:49:54に中央idle・motor_en=0を再確認。次は中断ログのCAN健康情報でID3のカウンタ変化時刻を照合する。
- 中断走行ログを再照合。ID3のCAN健康フレーム533件は最終受信まで中央側bus-off累積0、中断後の無励磁確認で1。発生は両観測の間で、許可失効との前後順は未確定。21:50:30にidle・励磁OFFを再確認。再試行は開始印に再整列して同じ3 m・30 rpm条件から。
- 中断位置（保存原点前方2.740 m）から10 rpm上限で自動帰着。中央再起動後の無励磁チェックは3基各100周期、ODOM166件、復号エラー0。現地Optionsで開始し正常終了。帰着時F405は前2.6 mm・左0.4 mm・方位−0.115°。右壁の同一区間照合は未確認のため横の実誤差は未確定。21:53:49に中央idle・motor_en=0を確認。次は床印との照合。
- 3 m・30 rpm反復3は現地Optionsで往路を完走。前方最短5.947 m、無励磁チェックは各100周期・ODOM164件・復号エラー0。前回の許可失効による中断は今回の往路では再発せず。停止後F405は前3004.6 mm・右2.7 mm・方位+0.023°。21:57:16に中央idle・motor_en=0。折返し位置で床概測待ち。
- 反復3折返しの床概測は始点より壁から離れる側へ約35 mm。前後は今回の始点静止スキャンで前方特徴を登録して再評価。往路の有効時間は25.5%、折返し静止時の前後値は欠測。前後の実測誤差は未確定。

## 2026-11-24 — 直動の試験計画（レビュー#6・ユーザー了承待ち）

現時点の計画は実機走行0回、Options操作0回、床採寸0回。機体の最終確認位置は反復3の折返し、中央idle・励磁OFF。原点復帰・増速を含む次の実機操作は計画了承後に扱う。

| 答えたい問い | 保存ログから分かること・次の解析 | 答えで決めること | 回数・打切り・現地作業 |
|---|---|---|---|
| A. 30 rpm反復2でID3の許可が外れた原因は何か | ホスト受信時刻9215.3743秒でID3 STATEは0x3d、中央側bus-off累積0。約95 ms後に届いたID3 STATEは0x3c、同じ時間帯のID1/2は0x3d。中断後のID3累積は1。通信断との関連は候補だが、許可失効とbus-offの発生順は未確定。中断窓の送信指令・各基の適用シーケンス・許可タイムアウト条件を正常な30 rpm往路と照合する。 | 原因を特定できれば修正対象を選ぶ。時系列が足りなければ次に必要な記録項目を定める。 | 中断窓と正常対照を一度照合し、原因または識別できない理由が分かったところで終了。現地作業なし。追加記録で仮説を区別できる場合だけ、同条件の再現試験を最大1往路として別途提案する。Options 1回、採寸0回。正常終了またはガード停止で終了し、自動再試行しない。 |
| B. 直動の完了基準案に何が足りないか | §18.9の13脚に、その後の30 rpm復路・中断・反復3を重複なく加え、距離、往復別rpm、制御設定別に集計する。対応する右壁区間の横ずれ最大/RMS・帰着横、前方特徴が一致する区間の前後、方位、有効率、完走数を使う。中断は完走率に残す。 | 既存ログで観測できた条件に限って数値案を出し、許容値はユーザーが決める。長距離折返しの前後や未試験速度を基準に含めるかを明示する。 | 既存データの集計1回で基準案と未判定項目が出れば終了。現地作業なし。追加走行は未計画。床採寸は、自動評価の検証に必要な測点と回数を特定して了承を得た場合だけ。 |

現時点の判定：横の基準案は既存ログから作れる。既評価の3 m・4.5 m帰着では右壁の変化+18.4/+35.4 mmと床概測+17/+37 mmが対応。反復3の前方LiDARは折返し静止16件すべて無効で、この条件の前後精度は未判定。同じ走行を増やす根拠にはしない。次は机上解析のみ。

## 2026-11-24 Codex — 3 m・30 rpm反復3の保存原点復帰

- ユーザー了承と現地Options操作を受け、F405の保存原点へ上限10 rpmで後退し正常終了。中央再起動後の無励磁確認は3基各100周期、ODOM正常復号162件、分割組立エラー1件（orphan_fragmentとincomplete_replaced各1を併記）。始動直前は2.5秒の静止ODOMを確認。22:03:51 JSTに中央idle・motor_en=0を読戻した。復路ログの中央側CAN bus-off累積はID1/2/3で0/0/1のまま、全観測で現在bus-offなし。
- 往路停止時と復路始動前の右壁スキャンで距離中央値差0.9 mm、法線差0.020°、共通169ビームの距離差中央値1.5 mm。復路の壁間隔変化は最大35.5 mm／RMS 26.4 mm、有効時間100%。帰着静止時は右壁から離れる側へ11.5 mm、前方LiDARでは後ろ0.9 mm（復路全体の前後有効時間25.0%）。F405は前3.4 mm、右1.5 mm、方位+0.013°。次は開始印との差を床概測で照合する。
- 帰着時の床概測は開始印から後ろ約2 mm、右壁から離れる側へ約13 mm。LiDARは前後・左右とも床概測と同方向で、数値差は前後約1 mm、左右約1.5 mm。F405は両軸で床概測と反対方向。この回の帰着照合を完了。次は保存済みの直動ログに反復3の往復と床概測を加え、同条件間の再現性を比較する。

## 2026-11-24 Codex — F405のSWD生カウントで直動を再評価

- 11月23日のSWD同時計測2走行を再生。ホスト単調時計でJ4/J5/J6の生カウントとF405方位を同期し、J4から前方200 mmの旋回分を引き、各ステップを始動時の機体座標に積算した。10 rpmの約2.99 m後退は左11.0 mm、横最大19.3／RMS 15.6 mm、方位最大0.347°。10 rpmの約2.23 m前進（壁接近で停止）は右3.4 mm、横最大4.2／RMS 2.8 mm、方位最大0.202°。いずれも測輪由来の推定。右壁間隔差はコースに対する初期姿勢や観測壁区間にも依存する。11月24日の30 rpm反復3には対応するSWD／0x344記録なし。
- F405のJ4/J5/J6累積値は既存の0x344で配信される実装があり、現行中央V2 100 rpm版のRC受信フィルタはセンサーバスの0x304だけをUSBへ通す。mini PC側は0x344の復号・保存に対応済み。次は中央V2で診断の明示指定時に0x344も中継する候補を作り、無励磁で同じF405世代の0x304／0x344が記録できることと受信欠落を確認する。今回は既存ログとソースの照合。

## 2026-11-24 Codex — SWDと右壁の幾何照合、生カウント収録の実装

- 11月23日の後退では右壁間隔が+176.4 mm、初期壁法線−87.02°と後退2.99 mから前後移動の寄与は+155.4 mm。J4・方位から算出した左11.0 mmを加えると+166.4 mm。壁法線は終点で−90.04°となり、残る約10 mmは同一平面を仮定した残差。前進ログも壁法線が−88.33°から−85.16°へ変わるため、単一平面での横ずれ分解は未確定。
- 11月24日の30 rpm反復3の帰着は床概測左約13 mm、右壁LiDAR左11.5 mm、F405右1.5 mm。同じ始点近傍で比較した横の差は約13〜15 mm。帰着F405の前後3.4 mmと方位+0.013°ではこの差を説明できず、この回はJ4生値がないため測輪と推定のどこで差が生じたか未確定。
- mini PCに `--odom-counts` を追加。直動セッションでは `ODOM_COUNTS=1` で無励磁確認と走行の両方に適用できる。全体チェックと混在USBの再生PASS。中央の候補と実機確認範囲はfirmware/PROGRESS.md参照。次は候補の書込み了承後、無励磁で収録を確認する。

## 2026-11-24 Codex — mini PCで動きを判定し、中央V2で生値を収録

- F405が速度と有効性を配信し、mini PCが停止・並進・旋回・並進と旋回の同時発生を判定する構成を確定。直動評価の脚ごとに `f405_motion` を出す。診断用の暫定しきい値は5 mm/s、0.5°/s。118件のPython単体試験と全体チェックPASS。
- 30 rpm反復3の再生で、往路の並進2,939件／並進＋旋回178件、10 rpm復路の並進8,915件／並進＋旋回486件。有効時間は両脚100%。並進中の横速度・ヨー角速度の最大絶対値は往路24 mm/s・1.370°/s、復路23 mm/s・1.005°/s。
- 中央V2の生カウント中継を実機へ反映し、無励磁で姿勢と3輪の生値を欠落なく収録した。次の現地直動で `--odom-counts` を使い、同じ時間軸で測輪・F405推定・右壁LiDARを照合する。[ファーム進捗](firmware/PROGRESS.md)

## 2026-11-24 Codex — 3 m・1励磁3往復の増速比較

- 採点は右壁LiDARの壁間隔変化を横の基準とし、前後は同じ前方反射が追えた範囲で照合。増速比較中はF405の距離・方位・横補正の設定を固定し、速度とJ4/J5/J6生カウントを記録。着手時に前方約0.26 mの反射を検知して始動待ち前に終了。現地確認後、前方最短5.958 mと右壁を再確認した。
- 20 rpmは同じ励磁で3往復完走し、22:26:16 JSTに中央idle・motor_en=0。右壁間隔の最大変化は往路17.3〜25.6 mm、復路16.0〜31.6 mm、帰着は壁側へ11.8／8.3／13.3 mm。有効時間は全脚100%。前方LiDARの帰着は前4.5／7.7／10.2 mm、折返し静止は全回欠測。生カウントは6脚すべて収録、脚内の連番欠落は各1〜5件、駆動3基の中央側bus-off累積に増分なし。
- 20 rpmの2回目の折返しは静止待ち31.8秒。F405は停止直後を除きほぼ静止を示したが、ID2の操舵・車輪速度などが既存静止判定のしきい値を断続的に超えた。3回とも復路まで完走。次は同設定で30 rpmの3往復を比較する。
- 30 rpmは20 rpmの帰着位置から再開し、その位置をLiDARの新しい基準にした。前方最短5.936 m、現地Optionsで同じ制御の3往復を開始。1往復目を完走し、2往復目も3 mの往路を完走。折返し静止中の `Node permission lost` で終了し、2回目の復路・3往復目は未開始。停止時F405は始点より前3004.1 mm、右4.6 mm、+0.056°。22:29:02 JSTに中央idle・motor_en=0を確認、最終確認もidle・励磁OFF・LED表示9。
- 30 rpmの右壁間隔最大変化は、1往復目で往路25.0／復路27.0 mm、2往復目往路35.4 mm。有効時間はいずれも100%。1回目の帰着は右壁から離れる側へ0.4 mm、前方LiDARで後ろ3.7 mm。2回目の折返しは壁から離れる側へ35.3 mm（前方LiDAR欠測）。生カウントの脚内連番欠落は0〜2件。各速度1セッションで速度による系統差は未判定。
- 停止直前のID3 READYはprepared/permittedから両方解除へ遷移し、理由8（JOG_BUS）。直前の適用sequenceは9028、fault=0。トライ中・停止後の中央側bus-off累積は全基0/0/1、C620側bus-off累積は全基0。理由8はCANエラー・RX FIFO損失・送信受付失敗などで共用されており、このログで発生経路は特定できない。次はID3の停止要因を切り分ける。増速・自動復帰は行わず、機体は2回目の折返し位置に残した。
- 現地でST-LINKをID3へ接続し、停止後にリセットなしでRAM照合。中央側bus-offの1件は読取り約43分前で、今回の増分はなし。C620側bus-offと中央側RX FIFO損失は0。累積送信受付失敗だけでは今回の発生経路を判定できず、次の切り分けは[ファーム進捗](firmware/PROGRESS.md)参照。
- 22:33:17 JSTに無励磁でCANを3秒再確認。中央向けCANはID1/2/3全基応答、TEC/RECは各0/0、現在bus-offなし。F405姿勢299件・生カウント149件。C620側は無励磁で全基error-passive（TEC128）、ID3のREC33。励磁時のC620応答は今回の確認範囲外。終了時は中央idle・motor_en=0。

## 2026-11-24 Codex — ID3をSWD連続記録して直動を再開

- 30 rpm中断時の折返しから上限10 rpmで保存原点へ復帰し、22:37:39 JSTに中央idle・motor_en=0。帰着の前方LiDARは前3.6 mm、右壁間隔は始点より9.0 mm増加、F405は前2.7 mm・横約0 mm・方位−0.018°。往路停止と復路前の右壁は共通169ビームの距離差中央値1.5 mmで照合。
- 復路走行中のID3 SWDは3,466件、中央値36 Hz、boot53継続。中央／C620のECRはともに0、バス回復数・送信受付失敗・RX FIFO0損失に増分なし。次は同じ3 m・30 rpm・3往復で折返し停止を含めて観測する。
- SWD付き30 rpmは2往復完走し、3回目の往路で前方端の反射0.301 mを確認して停止。反射はLiDAR基準で前301〜308 mm・左339〜347 mm付近の複数ビームに連続して現れた。現地から障害物なしの申告。反射源は未確定。22:42:00 JSTに中央idle・motor_en=0。停止直前のF405は前2.823 mで、静止後の復帰開始点は前2.834 m。
- 30 rpm再試行の走行中SWDは6,267サンプル、中央値36 Hz、ID3 boot53継続。両CANのECRは0、RX FIFO損失・STATE送信失敗・バス回復に増分なし。LiDARの右壁間隔最大変化は完走した1/2往復目で46.9/80.2 mm、帰着は壁から離れる方向へ22.1/39.8 mm。3往復目は停止まで102.5 mm。右壁の有効時間は全記録脚100%。次は10 rpmの復帰後、ユーザー指示の50 rpmを片道3 mの1往復で試す。
- 50 rpmの前に10 rpmで原点復帰。最初は右壁初期値が始点用で停止位置の壁を捕捉できず、後退を始める前に停止。停止時の実測1.568 mで同じ右壁を再捕捉し正常帰着、22:45:51 JSTに中央idle・motor_en=0。前方LiDARは後ろ0.9 mm、右壁は再試行の始点から離れる方向へ73.4 mmに対し、F405は前2.5 mm・右2.2 mm。復帰中のSWD 3,273件は両CAN ECR=0、送信失敗の増分なし。次の50 rpmはこの帰着実位置を新しい起点として採点。
- 50 rpm（片道3 m計画、1往復）は前走行から約73 mm壁から離れた実位置を新しい始点とした。前方最短5.949 m、無励磁で3基各100周期、姿勢164／生カウント82件、復号エラー0。現地Optionsで始動したが、F405前2.825 m付近で前方0.281 mの反射により停止。実車輪速度の停止前3秒中央値約45 rpm。復路なし、22:47:02 JSTに中央idle・motor_en=0。駆動基板の中央側bus-off累積に増分なし。
- 50 rpmの有効F405観測は並進1,386・並進＋旋回371・静止7・旋回単独0件、前進速度中央値0.165 m/s。始点比のF405ヨー角最大0.602°、停止直前+0.112°、J5/J6だけでは同区間の回転推定+3.83°。右壁間隔は+52.3 mm、F405横は右5.4 mm、測輪とF405方位から積算した横は右5.3 mm。F405横補正はこの誤差に対し壁から離れる方向へ出る。次は同じ壁区間での独立方位照合と、床基準を使う既存の低速LiDAR横補正の再検証。

## 2026-11-24 Codex — LiDARで直動のコース方位を固定し、機体を保存原点へ復帰

- 50 rpmの停止点からSWD付き10 rpmで保存原点へ正常復帰。帰着時F405は前2.3 mm・右2.9 mm、独立照合の前方LiDARは前8.9 mm、右壁距離は始点より35.5 mm増加。そこで既存の右位置合わせを上限5 rpm・目標36 mmで1回実施。右壁距離は1.5785→1.5495 mで29.0 mm縮小し、50 rpm始点に対して壁から離れる側へ残り7.1 mm。22:55:12 JSTに中央idle・motor_en=0。右位置合わせ時はSWD再接続に失敗したためLiDAR・CAN・F405で記録。
- 直動計画に測量コースの右壁法線プロファイルを追加。始点の距離と方位をOptions前および舵合わせ後に照合し、F405の連続変位をコース軸で追跡、右壁の有効な観測で横・方位を補正する。往復で目標方位を固定し、固定した方位目標と往復の横補正方向をテスト。全体チェックPASS（Python120件）。直動での新補正は未実機検証。次は床基準に沿って距離と法線を採寸し、既存の20 rpm以下の枠で確認する。
- 帰着ごとの物理位置合わせは、補正前の残差を記録し、同じ原点に低速で戻して補正後を再測定する方針を検討。今回の右位置合わせは単独実行で、反復中の自動遷移は未実装。

## 2026-11-24 Codex — 60 rpm計画の帰着位置合わせを実装

- 測量済み距離・法線プロファイルを使う往復計画に `return_realign` を追加。直動はユーザー指定の上限60 rpm、帰着横移動は上限5 rpm。帰着静止の残差を記録してから、同じ原点へ横を寄せる。前後25 mm、方位は既定0.6°の範囲を確認し、横12 mm以内で静止を確認。次の往路前は車輪速度ゼロで舵を正面に戻し、再照合する。
- 通常の帰着採点は位置合わせ前の窓で確定し、評価JSONに補正前後を別記録。60 rpm計画読込、左右の寄せ、側方障害物による停止、採点境界を確認。全体チェックPASS（Python123件）。
- 実機は中央idle・motor_en=0。現停止位置の静止計測は右壁1.5488 m・法線−93.83°、前方最短5.936 m。既存15件の壁距離計画はいずれも一定値で、床直線に対する区間全体の距離・法線プロファイルは未取得。60 rpmと新シーケンスの実車確認は、床の開始印・向きを合わせて独立測量してから実施する。

## 2026-11-24 Codex — 現在位置のLiDAR基準で60 rpm・短距離2往復

- 現在の実位置と機体の向きから静止LiDAR110スキャンを取得し、F405走行軌跡を使わず、現在の機体軸に沿う仮想視点で0〜0.8 mの壁距離・法線を算出。遠方1 mを除いた再計算との差は全測点で0.3 mm／0.05°以内。これは静止1視点からの短距離基準で、床線との角度や離れた位置での別計測との一致は未検証。Options前の照合は横+0.4 mm・方位+0.075°。前方最短5.950 m、無励磁3基各100周期・姿勢164／生値82件・復号エラー0。
- 上限60 rpm・片道0.8 mを1励磁で2往復完走。毎回5 rpmの右寄せが働き、帰着のLiDAR横残差は16.4→2.6 mm、15.5→8.3 mm。補正後の方位は+0.239／−0.180°、F405前後は後ろ13.5／10.8 mm。1回目の補正後に舵を戻し、同じ原点で2回目を実施。駆動3基にbus-off観測なし。23:04:54 JSTに中央idle・motor_en=0。
- 直動中の最大車輪指令は56.9 rpm。2回目の往路発進直後に実測速度がID1/2/3で最大82.3/76.4/78.8 rpm、対応指令は54.9/54.2/54.6 rpm。次は増速前に駆動の発進過渡を記録・比較する。

## 2026-11-24 Codex — 同じLiDARコースで片道1.0 mへ延長

- 元の静止LiDAR点群を1.0 mまで再計算。遠方1 mを削った場合の終点の差は0.12 mm／0.047°。60 rpm試験の実測オーバーシュートを受け、距離延長は上限40 rpmで実施。Options前の照合は横+9.3 mm・方位−0.20°、前方最短5.953 m。無励磁3基各100周期、姿勢166件／生値83件、欠落・復号エラー0。
- 1 mの往路と復路を2回完走。折返し静止はプロファイルより壁側へ7.8／10.0 mm、方位+0.007／+0.196°。帰着1の横残差は22.6→4.4 mm。帰着2はID1の車輪・操舵速度が既存の静止しきい値を断続的に超え、横補正開始まで49.7秒。帰着2は横残差19.2 mmから右寄せに入った直後に手動でランナーを終了したため、自動の補正後判定は未完。終了後に別途77スキャンで横+3.7 mm・方位−0.055°を確認。23:09:20 JSTに中央idle・motor_en=0。駆動3基にbus-off観測なし。
- 次の距離では折返し位置にも静止LiDAR基準を設け、同じ方位・横残差を測る。今回の1 mで必要だったのは主に帰着の横寄せ。次の反復では静止待ちが長引くID1の速度フィードバックも切り分ける。

## 2026-11-24 Codex — 100 rpm直動と原点復帰の速度切替

- LiDAR配信を復旧。無励磁で駆動3基各100周期、F405姿勢166件と測輪生値83件を復号エラー・連番欠落なしで確認。当初ランナーに指定した旧駆動タグでは運転許可に進まず、3基のHELLOと直近の実機ログでdev.14のタグ `dffe3202` を照合して再開した。
- Optionsで片道0.8 mを各1回、60→70→80 rpmで完走。最大実測は71.7／84.3／91.3 rpm、F405静止位置の距離超過は17／21／28 mm。約2.47 mを10 rpmで元の区間へ戻し、F405原点残差は前1.3 mm・左1.1 mm。
- 100 rpm設定で片道0.8 mを完走。車輪実測の発進後中央値はID順98.8／97.9／97.8 rpm、最大109.2／104.7／108.8 rpm。最大車輪指令93.5 rpm、F405静止位置0.838 m、右壁LiDARの最大間隔変化10.7 mm。終了時は中央idle・motor_en=0、中央のUSBドロップ・オーバーラン0。生ログはGit外。
- ユーザー指定で保存原点への長距離復帰を上限40 rpmへ拡張し、残り60 cmから比例減速、30 cm以内は10 rpm。F405の残距離が一時的に増えても減速後に再加速しない。従来の低速計画と壁方位付き短距離復帰もテスト。コミット対象のPythonテスト125件PASS。
- 100 rpmの停止位置から新しい40→10 rpm復帰を現地Optionsで実施。約0.838 mを発進後約16.1秒で後退し、静止判定まで17.7秒。ログで40 rpmの区間、60〜30 cmでの連続減速、30 cm以内の10 rpmを確認。最大実測52.2 rpm、F405静止残差は前2.7 mm・横0.1 mm未満・方位−0.793°。中央idle・motor_en=0。次は同じ床区間で発進過渡と停止距離の再現性を確認する。

## 2026-11-24 Codex — 片道1.2 mと1.8 mの往復

- 100 rpm設定で片道1.2 mへ延長。F405は前1.198 mで停止指令、静止観測では前1.239 m。実測ピーク110.2 rpm、右壁LiDARの最大間隔変化18.7 mm。停止指令から約2.5秒後に中央USB読取りが途切れて待機中に終了し、中央idle・motor_en=0を読戻した。原因は未特定。
- 無励磁の3基各100周期、F405姿勢166件・測輪生値83件で再確認。同一F405世代と静止、連番欠落・復号エラー0を確認してから別のOptions操作で40→10 rpmの復路を実施。F405帰着は前3.3 mm・右6.0 mm。復路は静止判定まで20.5秒。
- 連続往復の試行に `return_wheel_rpm` を追加し、折返し静止から残距離で減速する復路へ1回のOptions操作で遷移。保存原点復帰と速度計算を共用。コミット対象のPythonテスト127件PASS。
- 片道1.8 mの連続往復を1回完走。往路は100 rpm設定で実測ピーク108.8 rpm、F405折返し静止1.839 m、右壁LiDARの最大間隔変化20.7 mm。復路指令は40→10 rpm、車輪実測ピーク59.3 rpm。F405帰着は前3.8 mm・右8.0 mm・方位+0.471°。復路の右壁LiDAR評価の有効時間は42%、帰着のLiDAR採点は欠測。
- 終了時は中央idle・motor_en=0、USBドロップ・オーバーラン0。生ログはGit外。次は同条件の反復で折返し距離と発進ピーク、USB読取り異常の再現性を確認する。

## 2026-11-25 Codex — 手動RCの上限600 rpmと直進発進時の舵合わせ

- 手動RCの無励磁確認と起動を駆動3基のdev.14タグに合わせ、ランチャーは車輪指令上限600 rpmまで受け付ける。F405の融合ヨー角は直進の方位保持、角速度はその場旋回補正とrate-ffに使用。
- 過去の600 rpm接地ログでは後退中に方位偏差が10°に達して停止。旋回入力を入れていない区間にも偏差があり、ログからは発生原因を特定できない。600 rpm設定の前後直進に、実舵角±5°で150 msの確認と400 rpm/sの速度要求ランプを適用した。以前の高速後退で方位目標を周期ごとに解放する挙動も解消した。
- 旋回の増速依頼を受け、その場旋回の上限を45→90 rpmに変更。現在の速度段を超えない範囲でF405角速度補正を適用し、切替時は全輪15 rpm未満を確認する。新上限の実旋回速度は未測定。
- Pythonは直動の既存未コミット差分を除いた構成で127件PASS。作業ツリー全体ではその差分のエラーメッセージ不一致が1件。中央V2の600 rpm候補はビルド済み・書込み待ち。次はユーザー了承後に中央だけ更新し、無励磁確認と低速の前後・旋回切替でヨー角、各輪の舵角・速度を照合する。

## 2026-11-25 Claude — 中央600 rpm版の手動RC接地2回とODOM途絶
- ユーザー了承・駆動24 V物理OFFで中央V2を `central-v2-rc600-odom-counts-4c2e8b9` へ更新（全512 KiB退避・読戻し一致、無励磁3基100周期、上限600 rpm読戻し）。詳細は firmware/PROGRESS.md。
- 手動RC修正: 斜め走行からスティックを直進へ戻すと600 rpm設定で車輪指令が0へ落ち再加速していた不具合を修正（`df83eba`）。手動RCでも走行中の紫表示（ID02）とガード停止時の黄ラッチ（ID09）を使用（`eef28c5`）。
- 接地2回（`manual_rc_session.sh pi 600`、上限100%まで段階的に増速）。最高速度 2.40 / 2.29 m/s、最大旋回角速度 85 °/s。2回とも約1.4〜1.5 m/s走行中に「ODOM lost」でランナーが自動停止（F405姿勢の受信が60 ms超途絶）。同時刻の駆動3基のSTATEは最大29 ms間隔で受信継続しており、途絶はセンサー側のみ。
- F405の起動IDが1回目69→2回目70で、走行の間にF405が再起動している。高速走行中のF405の電源瞬断（電圧降下またはコネクタ・電源線の振動）が最有力。中央 overrun_events は走行で増加（3→12、再起動後6）、因果は未確認。停止後は無励磁でODOM 164件受信、再起動後も正常。
- 終了時: 中央idle・motor_en=0・600 rpm上限、LED表示ID 9（ガード停止の黄ラッチ）。ランナー終了済み。駆動24 Vの物理OFFは未確認（ユーザー操作）。生ログ `.local/manual-rc/20261125-001421-rNgHqw`, `…002050-TjieCO`（Git外）。
- 次: (1) F405の給電・コネクタ・ハーネスの現物確認、F405のリセット要因（RCC_CSRのBOR/ピン/ウォッチドッグ）をSWDで読む。(2) 高速走行の再試験はF405の瞬断対策後。(3) エラー停止のLEDをID10（黄/赤交互）にする中央の変更案（状態フラグをWARNING bit4→MAJOR_ERROR bit1）はユーザー確認済みの方向、未実装・未書込み。

## 2026-12-01 Codex — mini PC再起動後の無励磁チェック

- 中央Teensy V2はUSB応答あり。約5秒間の購読で駆動ID1/2/3のSTATEを211/206/197件受信。全基dev.14タグ一致、舵角有効、fault 0、中央側CANのTEC/REC 0/0、bus-offなし。LEDノードの応答はfreshで待機表示ID 0。終了時に中央idle・motor_en=0をUSBで読戻した。
- F405は融合姿勢491件・測輪3軸生値246件。姿勢の連番欠落1件、同間隔の最大は約22 ms。組立エラー1件、中央USBドロップ0、オーバーラン3イベント。静止時の受信確認で、前回走行中のODOM途絶は未解決。
- HokuyoのROS 2ドライバとローカルビューアを起動し、/scan約40 Hz、1,081点/スキャン、ビューアHTTP 200と連続更新を確認。両サービスは稼働中。DualSenseはUSB/Bluetooth入力に未検出。C620側は全基error-passive（TEC 128）、6台分の回転フィードバック無効。駆動24 Vの物理状態は未確認。
- 走行・励磁指令・書込みなし。次の走行前にDualSense入力と動力系のフィードバックを別途確認し、前回のF405途絶の切り分けを続ける。生ログはGit外。

## 2026-12-01 反転LiDARと直動制御の座標照合

- 距離・法線の測量プロファイルを使う直動制御に測距原点の取付XYを指定できるようにした。旋回による右壁距離の変化を機体中心の横移動から除く。
- ROS自己位置推定のTF入力で反転取付を扱い、水平化済み収録からROS bagに戻す際はセンサー固有のビーム順を復元する。次は新搭載の実測XY・yawと現コースの測量を照合する。実機走行なし。

## 2026-12-01 Codex — 接地直動から20 rpm空転の準備へ

- ID2の輪速低下と全輪の駆動電流指令増加の切り分けを空転で先に行う。既存の空転ランチャーを現行駆動dev.14タグと20 rpm上限に対応させ、前進・後退各4秒の計画をGit外に保存。空転プロファイルと評価器のテスト11件PASS。
- 無励磁で駆動3基の各100周期とdev.14タグを確認。F405姿勢162件、生カウント81件。連番欠落と組立エラーがあり、中央USBドロップ0、オーバーラン累積7。終了時に中央idle・motor_en=0を読戻した。
- 実空転・書込みは未実施。次は現地で3輪の浮上と機体の固定を確認し、起動時の無励磁チェック後にOptions操作で空転を開始。接地ログと同じ20 rpmの輪速・駆動モード電流指令を比較する。

## 2026-12-02 Codex — 現行dev.14の20 rpm空転を確認

- 現地の浮上・固定確認とOptions操作で正転・逆転各4秒を完了。Options受理から舵合わせ完了2.55秒、初回回転ステップまで4.57秒（初期静止2秒を含む）。正転ステップから3輪が実測5 rpmに達するまで37〜49 ms。
- 正転開始0.5〜1.5秒の実測輪速平均はID1/2/3順に25.12／24.95／23.25 rpm、駆動モード電流指令絶対値平均195／173／269 raw。逆転は29.87／29.58／25.79 rpm、192／168／273 raw。ID2は接地時の8.76 rpm・2221 rawを空転では再現しなかった。正逆とも20 rpm指令を超える過渡を観測し、全輪の最大実測は逆転ID1の46.16 rpm。
- 空転中は状態エラー・bus-off観測なし。終了後に中央idle・motor_en=0を読戻し。書込みなし。次は標準版の発進・停止過渡を基準に、同じ空転条件でステア候補を比較する。生ログと評価JSONはGit外。

### 2026-12-02 Codex — 20 rpm空転の反復

- 現行dev.14で正転・逆転各4秒を再実施。初期静止だけ2秒から0.5秒へ短縮し、Options受理から初回回転指令まで4.57→2.89秒。3基とも無励磁100周期を受理、F405姿勢168件・復号エラー0。
- 正転のピークはID1/2/3で41.95／32.69／36.36 rpm、逆転は47.92／43.10／37.05 rpm。逆転ID1は初回46.16 rpmに続いて20 rpm指令の2倍超。正転開始0.5〜1.5秒のID2は25.18 rpm・158 rawで、接地時の輪速低下を今回も再現しなかった。
- 試験中の状態エラー・bus-off観測なし。評価器が検出したID2/3のSTATE受信間隔増大はOptions待ちの時間帯。終了後に中央idle・motor_en=0を読戻し。書込みなし。次に比較するステア候補は舵の応答変更なので、空転では直進の駆動過渡に加え、舵角ステップの整定と車輪のつられ回りを標準・候補で照合する。生ログはGit外。

### 2026-12-02 Codex — 正逆駆動と舵角ステップを1回の空転で収録

- 比較用計画 [float_profile_straight_steer.json](tools/linux/float_profile_straight_steer.json) を追加。現行dev.14で `tools/linux/float_bench_session.sh 20 tools/linux/float_profile_straight_steer.json` を実行し、Options 1回で正逆各4秒と舵角45→0→−45→0°を完了。計画22.5秒、Optionsから最初の回転指令2.89秒。無励磁3基各100周期、F405姿勢164件・復号エラー0。
- 20 rpm指令に対する逆転ピークはID1/2/3で44.09／45.93／40.50 rpm。舵角ステップの目標±1°内に収まるまでの時間は、各輪の4ステップ全体で0.38〜0.83秒（最後の0.2秒以上保持を確認）。舵だけを動かす際の車輪つられ回り最大はID順14.70／12.94／11.18 rpm。ID3のC620温度の記録最大は59°C。
- 状態エラー・bus-off観測なし。終了時に中央idle・motor_en=0を読戻し、書込みなし。次は同じ計画でステア候補版と整定時間・つられ回りを比較する。生ログ・採点はGit外。

### 2026-12-02 Claude — ステア候補の空転比較を準備（Codexから引継ぎ）

- `tools/linux/float_bench_session.sh` に第3引数の駆動タグを追加（省略時は従来のdev.14 `dffe3202`）。構文チェックのみ、実行は未実施。
- 候補 `e24689a1` の成果物SHA256SUMS一致とBIN内のタグを照合。`flash-drive-unit.py` 用に、候補と復帰用dev.14のBIN＋manifestを `output/firmware/releases/`（Git外）の `drive-rc-simsync-steer-1-flash`／`drive-rc-0.1.0-dev.14-flash` に用意。書込み・実機動作なし。00:14に中央idle・motor_en=0を読戻し。
- 次: ユーザー了承と駆動24 V物理OFFで3基を候補へ更新し、`float_bench_session.sh 20 tools/linux/float_profile_straight_steer.json e24689a1` を1回実施して標準版の基準と比較する。

### 2026-12-02 Claude — ステア候補 e24689a1 の20 rpm空転比較

- 3基を候補へ更新後（firmware/PROGRESS.md）、標準版と同じ計画をOptions 1回で完走。状態エラー・bus-off 0、終了後に中央idle・motor_en=0。無励磁確認のF405は169件、組立エラー1・孤立断片1。車体移動7.3 mm。
- 同じ採点スクリプトで舵4ステップ×3輪（各版1回、n=12）。標準→候補の平均: 整定±1° 0.62→0.60秒、行き過ぎ 0.25→0.81°（最大0.9→1.9°）、ステップ窓内の車輪つられ回り 11.3→10.5 rpm（最大17.0→14.2）。整定の差は輪ごとのばらつきより小さく、行き過ぎは増えた。20 rpm・空転では採用を支持する改善を確認できない。Simで差が大きい300 rpm・接地は未試験。
- 逆転ピークはID順47.2／44.1／41.3 rpmで標準（44.1／45.9／40.5）と同程度。舵の持続振動は、DIAG約10 Hzの舵指令と約70 Hzの舵角からは見えない範囲で未検出。
- 正転ステップ24 ms後のDIAGで3輪とも駆動指令1837〜1895 rawを1サンプルずつ観測。標準版では同時刻のサンプルが立上り前か後に当たり未観測。DIAGが約10 Hzで発進パルスを取りこぼすためと推定（標準版での同パルスは未確認）。発進オーバーシュートの候補原因として次に調べる。
- 訂正: 標準版ログのID3温度59°Cは233サンプル中1件のみで他は25°C。単発の異常値で、発熱の記録ではない。生ログはGit外。
- 次: 採否基準どおり標準dev.14へ戻すかをユーザー判断。発進パルスはDIAGより速い記録で確認する。

### 2026-12-02 Claude — 空転ログの台帳とSimの空転モデル合わせ込み

- ユーザー方針: 標準に戻さず版を重ね、ログをためてSim改善につなげる。`tools/linux/float_dataset.py` を追加し、変換済み空転ログのステップ別指標を駆動タグ付きで `.local/firmware/datasets/float_runs.jsonl`（Git外）に蓄積。dev.14の3回と `e24689a1` の1回、計48行を登録。
- 先の「発進パルスがオーバーシュートの候補原因」は訂正。パルスは加速FF（2 raw/(mode rpm/s)×約687＝約1375）＋摩擦・粘性FF約460＝約1836 rawで説明でき、標準版からある設定。ホストSimで加速FFを0にしても行き過ぎは減らず、主因は接地向けの摩擦補償600 raw。
- `drive_ff_sim_test` と同じ摩擦モデルを、実機dev.14の正転4秒→静止2秒→逆転4秒の指標（ピーク・0.5〜1.5秒平均・電流）に輪ごとに粗い格子で合わせた。j／静止／動／粘性: ID1 1.0／300／150／2、ID2 2.5／300／150／1、ID3 1.5／250／250／0。既存の空転モデル（2.5／300／200／1）では20 rpmの行き過ぎが+9.7 rpmで、実測の正転+13〜22・逆転+17〜28より小さい。正逆の差はこの手順を通すと再現する。
- 次版 `drive-rc-simsync-steer-2`（`73b11c18`、`claude/drive-variants` の `acd6d7b`）は舵候補＋摩擦補償450。`e24689a1` は同ツリーでビルドしBINハッシュ一致。ホスト試験は標準・変種とも10件PASS。書込み・実機は未実施。
- 実機前の予測（450、ピーク rpm 正転／逆転）: ID1 41／46、ID2 28／35、ID3 28／30。標準モデル値は ID1 43／48、ID2 32／43、ID3 30／36。0.5〜1.5秒平均は各輪で約2〜4 rpm低下。接地モデルは再合わせしていない。

### 2026-12-02 Claude — 摩擦補償450（`73b11c18`）の空転とSim予測の照合

- 3基を `73b11c18` に更新し、同じ計画をOptions 1回で完走。状態エラー・bus-off 0、終了後に中央idle・motor_en=0。台帳に18行追加（計66行）。
- 0.5〜1.5秒平均 rpm（予測→実測）: 正転 ID1 23.1→23.5、ID2 23.5→23.9、ID3 21.7→23.0。逆転 ID1 26.1→26.5、ID2 26.9→26.3、ID3 23.5→23.3。差は最大1.3 rpmで、予測は当たった。dev.14（3回平均）からの低下は正転0.9〜1.4、逆転2.9〜3.6 rpm。
- ピーク rpm（予測→実測）: 正転 41→32.0、28→32.8、28→33.6。逆転 46→39.7、35→42.0、30→35.9。最大9 rpm外れ、輪ごとの大小も合わない。ピークは1サンプルの最大値で輪速リップル約±5 rpmの影響も受ける。立上りのモデルは未完成。
- dev.14平均に対する実測ピークの低下は正転1.4〜7.4、逆転2.0〜6.3 rpm（450は1回のみ）。定常（最後の1秒）19.9〜21.0 rpmで変わらず。
- 舵ステップ（n=12、`73b11c18`）: 整定0.59秒、行き過ぎ0.79°（最大2.19°）、つられ回り10.0 rpm。舵設定は `e24689a1` と同じで、行き過ぎが標準（0.24°）より大きい傾向も再現した。
- 次: 平均と定常は現モデルを使える。立上りは時系列全体（0〜0.5秒）で合わせ直す。舵の行き過ぎを減らす版と、接地での出足確認は別に行う。生ログはGit外。

### 2026-12-02 Claude — 終了時の状態と次回の開始点

- 実機: 駆動3基 `73b11c18`、F405 dev.9 `6cdf7b4e`（boot80）、中央は600 rpm版のまま。00:39に中央idle・motor_en=0を読戻し。駆動24 Vの物理OFFとST-LINKの取外しはユーザー操作で、終了時の状態は未確認。LiDARビューアのプロセスは稼働中（/scanの受信は終了時に未確認）。
- ログ: 今夜の空転5回・F405受信・無励磁確認・台帳を `logs/2026-12-02-float`（ログ専用ブランチ、マージしない）に圧縮して保存。Flash退避は含めず `.local/` のみ。以前のログは `.local/` のみ。
- Codexの未コミット差分（折返し位置合わせ、`auto_straight.py` とPROGRESSの11/24項）は作業ツリーのまま。
- 次回: (1) 中央の受信オーバーラン（9秒で12〜30）の切り分け。(2) 空転の発進波形0〜0.5秒と舵の行き過ぎをSimへ反映。(3) F405 dev.9の途絶改善を高速走行で、摩擦補償450の出足とID2の輪速低下を接地で確認。`manual_rc_session.sh` と `float_bench_session.sh` の既定タグは `dffe3202` なので現行版ではタグ指定または変更が要る。

### 2026-12-02 Codex — 上半身なし・接地試験の計画

- [接地試験計画](docs/testing/AUTO_STRAIGHT_LOOP.md#2026-12-02-足回り単体の接地試験計画)を追加。静止、20 cm往復、加速度比較、その場ステア、同定に使わない基準再走を設定。各runに「上半身なし」を明記する。
- 計画段階。実機の起動・収録・走行は未実施。次は標準ランナーの片道下限30 cmに対する20 cm対応とホスト検証、無励磁読戻しを経て初回1往復のOptions待ちまで準備する。

### 2026-12-02 Codex — 上半身なし・20 cm基準往復のOptions待ち

- 明示した片道20 cm・上限10 rpmの短距離往復に対応。今回の変更単独で直動・RCホスト試験72件合格。作業ツリー全体では既存の折返し位置合わせ差分による例外文言の不一致1件あり（今回の計画は位置合わせを使用しない）。
- 無励磁の静止30秒で駆動3基のタグ73b11c18、F405姿勢2999件（連番欠落0）・測輪1495件（欠落4）、中央受信オーバーラン+13、LiDAR前方最短5.94 m。無励磁のゼロ指令は3基とも100周期適用、motor_en=0。F405の実行版タグはこの収録では取得できず、姿勢と生値を確認。
- 全体の構成と初回計画に「上半身なし」を記録。DualSense・壁と通路の実測・F405静止を確認し、22:21に初回1往復のOptions待ち。次は走行後の停止状態とログの採点。

### 2026-12-02 Codex — 上半身なし・接地20 cmの初回結果

- 往路開始9.48秒で時間切れ。停止指令直前のF405始点差は前方103.2 mm、右19.3 mm、yaw −1.336°、LiDAR右壁距離は20.2 mm減少。復路未開始。22:26:07 JSTに中央idle・motor_en=0を読戻し、駆動・F405・LiDARを同じrunへ変換した。
- 発進約0.9秒後から停止直前の平均指令／実輪速（rpm、前進正）はID1 8.05/3.92、ID2 10.19/1.21、ID3 9.21/3.75。設定10 rpmで方位補正後のID2指令が最大10.70 rpm。次は個別指令上限の扱いと接地時のID2の駆動出力・電流を確認。反復・加速度比較は未実施。

### 2026-12-02 Codex — 接地時のID2電流と20 cm再試行

- 初回往路（ホスト968.0〜976.59秒）でID2の輪速中央値は0 rpm、駆動出力中央値1696 raw、M1/M2実電流中央値+1785.5/−1526 raw。ID1/3の駆動出力中央値1229/1322 rawより大きく、ID2のC620フィードバックageは両側最大1 ms。機械的原因は未確定。
- 方位補正後の全自動直動指令に既存の比例縮小を適用。初回の同一区間644組の再生で426組に作用、最大10.00 rpm。今回の差分を確定版直動コードと合わせてホスト試験72件合格。
- 「上半身なし」接地r02は同じ片道20 cm・10 rpm・停止時間条件。現在位置を新しい往復始点とする。無励磁3基各100周期、F405姿勢163件（連番欠落1）・測輪82件（欠落0）。右壁を再計測し、ランナーのOptions待ちイベントを確認。

### 2026-12-02 Codex — 上半身なし・20 cm再試行も往路で停止

- r02は9.47秒で往路時間切れ。F405の始点車体座標で前方104.8 mm・右20.5 mm・方位−2.78°、LiDARの右壁距離は33.7 mm減少（停止指令直前）。復路未開始。22:32:02 JSTに中央idle・motor_en=0を読戻し。
- 補正後の送信指令は全輪最大10.00 rpm。往路開始0.89秒後〜停止直前の平均実輪速はID1/2/3順に4.22/0.86/3.92 rpm、ID2は平均指令9.66 rpm、実測中央値0 rpm、駆動出力中央値1740.5 raw。初回と同様、ID2の実輪速が低い。原因は未特定。ログ変換・初回との同一区間比較を保存。次はID2の駆動出力・実電流・動き出す時刻を照合する。

### 2026-12-02 Codex — 接地その場ステア±15°の収録準備

- 各輪の車輪速指令をゼロに固定して0→+15→0→−15→0°と動かす接地試験を追加。各段の整定、電流、車体変位、LiDAR、操作入力を監視する。今回の変更単独で直動・RCテスト73件合格。
- 上半身なし。無励磁で各100周期を確認、F405姿勢167件・測輪83件で各1件の連番欠落。右壁LiDARを確認して初回±15°のOptions待ち。実測後は整定・つられ回り・電流・車体変位を比較する。

### 2026-12-02 Codex — 接地±15°完了、±45°初回を準備

- 上半身なし。0→+15→0→−15→0°全段を完了。初期整列を除く各段の確認時間（0.4秒の静止確認込み）は1.643／1.481／1.527／1.247秒。全輪の送信輪速0 rpm、実輪速絶対値最大はID順13.32／10.87／12.63 rpm、実電流絶対値の観測最大は1066／787／1113 raw。F405の始点からの変位最大0.71 mm、右壁距離の最大最小差4.68 mm。22:35:01 JSTに中央idle・motor_en=0。
- 同じ構成と監視条件で振幅を45°に変更。無励磁確認を経て1系列目のOptions待ち。

### 2026-12-02 Codex — 上半身なし・接地±45°を3系列完了

- 全3系列で0→+45→0→−45→0°を完了。送信輪速は全輪0 rpm。つられ回りの絶対値最大は回順12.33／13.09／13.17 rpm、実電流絶対値の観測最大1287／1613／1168 raw、F405変位最大1.57／1.90／2.38 mm。LiDAR右壁距離の最大最小差6.07／4.10／5.36 mm。各回の生ログ、変換済み時系列、段別の整定・行き過ぎはGit外。3回目は初回のLiDAR準備判定で走行前終了、再準備後に完了。
- 22:37:50 JSTに中央idle・motor_en=0を読戻し。その場ステアの予定分は収録済み。次は接地状態の加速度比較。10 rpmの直進2回はどちらも約10 cmで時間切れのため、発進区間を独立に採点する。

### 2026-12-02 Codex — 接地時の発進加速度比較

- 発進の基準輪速勾配を各往路・復路でゼロから指定可能にした。5と10 rpm/s、各輪上限10 rpm、片道20 cmの比較。変更単独のホスト試験74件合格、両勾配の往復を確認。上半身なし、初回5 rpm/sの無励磁確認・LiDAR確認後にOptions待ちへ移行。

### 2026-12-02 Codex — 発進勾配5／10 rpm/sの初回比較

- 上半身なし・接地、駆動3基/F405/LiDARを記録。各輪の送信勾配（発進0.2〜0.8秒）は5設定で4.54 rpm/s、10設定で9.09 rpm/s。両方とも最大指令10.00 rpm。どちらも往路9.47秒で時間切れ。停止指令直前のF405始点差は順に前進75.3／71.8 mm、右14.0／7.6 mm。帰着データなし。
- ID2の実輪速絶対値が2 rpm以上で0.1秒続く最初の時刻は7.89／8.42秒。最初の1秒のID2モーター電流絶対値最大は831／1094 raw。開始位置が異なる各1回の比較。両回で終了後idle・motor_en=0。5 rpm/sの2回目を準備しOptions待ちを確認。

### 2026-12-02 Codex — 接地5 rpm/sの2回目

- 上半身なし。送信勾配は全輪4.54 rpm/s、最大指令10.00 rpm。往路9.47秒で時間切れ、F405は前進85.3 mm・右16.7 mm、復路未開始。ID2が絶対輪速2 rpm以上を0.1秒維持した時刻は4.53秒（同条件初回7.89秒）、発進1秒のID2実電流ピーク587 raw。22:50:16 JSTに中央idle・motor_en=0。次は10 rpm/sの2回目。

### 2026-12-02 Claude — Codexから引継ぎ、ID2駆動極性の再反転を修正

- Codexを停止（TUI 2つ＋app-serverデーモン）。デーモンが加速度比較r02をOptions待ちで再起動していたため、通電前にSIGINTで停止。
- 空転と同一入力を接地で流す `--grounded-profile`（`float_bench_session.sh` 第4引数 `grounded`）を追加。直進のみ・計画移動0.40 m以内、0.50 m／10°／上限速度3倍で停止。目的は空転モデルとの差から接地負荷を同定すること。
- 接地r1〜r3（上半身なし、20 rpm、`73b11c18`）でID2の追従率0.13〜0.37、駆動出力はID1/3の1.4〜2倍、車体が最大11°旋回。ユーザー目視で**ID2のホイールが逆回転**（ステア向きは正しい）。11-16と同じ症状。個体設定・ファームの符号は11-22以降不変なので実機側で極性が変わった（原因未切分、C620 m1/m2割当を疑う）。`.local` のalignmentで `drive_polarity` ID2を−1→+1（退避 `.bak-20261202-before-id2-polarity`）。
- r4で全行程完走。追従率ID1/2/3 前進1.12/1.09/1.07・後退1.06/0.94/1.03。駆動出力は310〜620 rawへ低下（修正前1050〜2250）。終了後idle・power 0を読戻し。
- 今夜のCodexの接地試験（20 cm往復・加速度比較・その場ステア）はID2逆回転下の押し合いデータなので、接地モデルの同定には使わない。
- 次: 修正後の接地r4（と追加の反復）を空転台帳と同じ指標で比較し、接地負荷をSimへ。接地試験の前には3輪の回転方向を目視確認する。

### 2026-12-02 Claude — 修正後の接地プロファイル3回と空転との比較

- 上半身なし・接地・`73b11c18`・ID2極性修正後に同一プランを3回（r4〜r6）完走。各回終了後idle・power 0を読戻し。各回の追従率は全輪0.94〜1.15、温度最大37 °C、状態エラー・bus-off 0。
- `runlog.py convert --alignment` 後に `float_dataset.py` で `.local/firmware/datasets/ground_runs.jsonl`（Git外、54行）へ登録。空転（同タグ1回）→接地（3回平均）:
  - 1秒後以降の駆動指令 raw: 前進 ID1 198→491、ID2 168→605、ID3 242→354／後退 ID1 160→261、ID2 170→292、ID3 226→580。接地3回の標準偏差14〜50 rawで再現性あり。方向と輪で負荷が非対称（前進はID2、後退はID3が最大）。
  - 最後1秒の輪速は空転・接地とも19.7〜21.1 rpm。ピークは接地で0〜13 rpm低下、0.5〜1.5秒平均は0〜4.5 rpm低下。5 rpm到達は空転0.023〜0.037秒→接地0.033〜0.042秒。
- 次: この差を接地負荷（輪ごとの静止・動摩擦／粘性＋車体慣性、方向依存は重心と方位保持の配分を確認）としてSimに入れ、r4〜r6を再現するか照合する。ID2極性が変わった物理原因は未切分。

### 2026-12-02 Claude — 接地（上半身なし）での各輪挙動のまとめ評価

- 対象: 修正後接地r4〜r6（`73b11c18`、20 rpm、上半身なし）と同タグ空転1回。集計 `tmp/20261202-ground/ground-eval.py`、結果 `.local/firmware/datasets/ground_eval_20261202.json`（Git外）。
- 定常（1.5秒〜）: 全輪20.3〜21.5 rpmで目標の約+1 rpm。輪速リップルSDは接地2.8〜4.2 rpm（空転2.0〜3.7）。走行中の舵角誤差p95 ≤0.22°、舵の保持出力は接地88〜119 raw（空転65〜97）。舵は駆動負荷で崩れない。
- 発進: 5 rpm到達は前進で約10 ms遅れ（0.033〜0.042秒）、後退は同等。ピークは接地29〜33 rpm（空転32〜42）、3回のSD 0.3〜2.1 rpm。
- 駆動負荷（駆動出力 raw、3回平均）: 前進 ID1 491／ID2 605／ID3 354、後退 261／292／580。向き平均（転がり相当）376／448／467、向きで反転する成分 ±113〜156。重量だけなら向きで反転しないため、直進姿勢の各輪の微小なトー（非平行）による押し合いが疑わしい（未検証）。
- 車体: 前進300 mmで横−21 mm、後退−292 mmで横+28 mm、方位変化 ≤0.15°。方位を保ったまま約4°斜めに進む（横流れ）。押し合い仮説と同じ原因の可能性。
- 舵ステップ±45°（接地／空転）: 整定0.51〜0.63／0.51〜0.66秒、行き過ぎ0.9〜1.6／0.3〜2.2°、つられ回り7〜11 rpm、モーター電流ピーク+100〜330 raw。車体変位 ≤1.5 mm。その場の舵は接地でもほぼ空転と同じ。
- 次: トー（3輪の平行度）を確認してから接地モデルを当てる。モデルは転がり（向き平均）と押し合い（反転成分）、4°の横流れを分けて入れる。

### 2026-12-02 Claude — ID1のジグ原点を再保存（+13.7°ずれ）

- 前進方向へ20秒保持（`.local/simsync/plans/ground-hold-straight.json`）で3輪とも指令0°に対しエンコーダ上±0.14°以内。ユーザー判断でID1をジグ校正。
- 24 V OFF・ジグ装着・ST-LINK接続（ユーザー申告）。`tools/linux/id1_jig_zero.py` にビルドタグ引数 `--tag` を追加（従来はdev.13固定）。`73b11c18` は `claude/drive-variants` の v2 ビルドとBIN SHA256一致、`drive_closed_debug` は同じ 0x20000130 をmapで確認。
- 読取り: ジグ位置が保存原点から **+156カウント（+13.71°）**、保存sequence 7。保存: Flash全体退避→sequence 8を追記→再起動後の残差0カウント、CANでジグ0°を50サンプル確認。ログ・退避はGit外 `.local/firmware/20261202-231502_id1-jig-*`。
- ID1の原点は過去にも繰り返しずれている（今回でsequence 8）。エンコーダと軸の固定のすべりを疑う。接地r4〜r6の向きで反転する負荷と約4°の横流れは、このずれで説明できる可能性が高い（再試験で確認）。r4〜r6はID1が13.7°ずれた状態のデータとして扱う。
- 次: ジグを外し24 V投入後、同じ接地プロファイルで負荷の反転成分と横流れが消えるか確認。ID1のエンコーダ固定を点検。

### 2026-12-02 Claude — ID1原点ずれの原因候補: エンコーダの軸上すべり

- ID1再保存後の接地r7（上半身なし・`73b11c18`）は完走、終了後idle・power 0。横流れは前進−21→−14 mm、後退+28→+12 mm、駆動負荷合計は前進1450→1088、後退1133→792 rawへ減少。
- ただしID1の舵ステップで行き過ぎ7.2°と**34.8°**（他輪0〜1.6°）。高速舵の途中でAMT角度が約0.1秒止まる（−88.33°の保持）一方、モーター由来の舵速度は400〜530°/s、validity・errorは正常。今夜の全run・全輪で「舵速度>150°/sなのに角度が前サンプルと同じ」はr7のID1の4件のみ（再保存前のr4〜r6は0件）。
- 解釈: 舵軸は回っているのにAMT222A-V（スリーブ圧入）が追従していない＝エンコーダの軸上すべり。これが繰り返す原点ずれ（今回でsequence 8、+13.7°）の原因とユーザーも判断。
- ID1は固定修正までは運転しない。次: 24 V OFFで合いマークを付けて手回しで滑りを確認→固定を修正→ジグ原点を再保存→同じ接地プロファイルで「角度停止」0件と舵行き過ぎを確認。

### 2026-12-02 Claude — ID1エンコーダ固定修正後に原点を再保存（sequence 9）

- r7と前方保持の後、24 V OFF・ジグ装着で読取り: sequence 8の保存原点から **−570カウント（−50.10°）**。約15分・接地1回で50°ずれ、エンコーダの軸上すべりを確定扱い。
- ユーザーがエンコーダ固定を修正したと申告。保存: ジグ誤差−570カウント（修正前の読取りと同値）→Flash退避→sequence 9追記→再起動後残差0、CANでジグ0°を50サンプル確認。ログ・退避はGit外 `.local/firmware/20261202-232212_id1-jig-*`。
- 次: 接地プロファイル1回で「舵速度>150°/sで角度停止」0件・舵行き過ぎ≤2°を確認し、その後ジグで再読取りして±1カウント以内を確認する。

### 2026-12-02 Claude — ID1固定修正の確認とジグ精度、温度の訂正

- 接地r8（エンコーダ固定修正・原点sequence 9後）: ID1の角度停止0/45件、舵行き過ぎ最大1.76°（他輪1.06〜1.45°）。横流れ前進−11／後退+13 mm。向きで反転する駆動負荷は残る（前進ID2/3約360〜380、後退ID1 460 raw）。
- r8後にジグ読取り: +9カウント（+0.79°）。従来の−483〜−1314／+156／−570カウントから2桁減で、すべりは止まったと判断。0.79°はジグ再装着のばらつきの範囲とユーザー判断し保存しない。改良ジグは後日。これ以上の角度合わせは機体精度の範囲として、残差はSimで同定し運転では補正で吸収する方針。
- 訂正: 評価レポートの「温度最大」（37／53 °C等）は各run約230サンプル中1サンプルの外れ値。中央値は全run・全輪23〜25 °Cで変化なし。外れ値の出所は未調査。

### 2026-12-02 Claude — Sim基準データ: 接地r8〜r10（全原点・極性修正後）

- 上半身なし・`73b11c18`・20 rpm・同一プランで3回完走（r8〜r10）、各回終了後idle・power 0。台帳 `ground_runs.jsonl` に登録、集計 `.local/firmware/datasets/ground_eval_r8-r10.json`（Git外）。
- 車体: 前進308±1 mmで横−12.2±1.0 mm、後退−316±1 mmで横+14.2±0.9 mm、方位変化 ≤0.01°。約2.4°の横流れは高い再現性。
- 駆動出力 raw（3回平均±SD、空転）: 前進 ID1 307±98（198）、ID2 370±16（168）、ID3 288±68（241）。後退 ID1 247±151（160）、ID2 174±35（169）、ID3 323±111（226）。合計は前進965・後退744（空転607・555）。輪ごとの配分は回ごとに±100 raw以上ばらつくが、合計と車体運動は安定。3輪の静的不定な押し合いで配分が積分状態に依存すると解釈。
- 定常輪速20.9〜21.3 rpm、リップルSD 2.5〜3.9 rpm。
- Simへの入れ方（次）: 接地負荷は合計（前進+360、後退+190 raw相当）を輪均等の転がり抵抗＋方向依存分として、横流れ約2.4°を輪の実効舵ずれとして同定。輪ごとの配分は不確かさとして扱う。

### 2026-12-02〜03 Claude — 接地ログの大量収録（上半身なし・横補正なし）

- 方針（ユーザー）: モデル合わせは別環境。ここではReal-to-Simすり合わせ用のログを撮りためる。補正は方位保持のみ（横補正なし）。上限は段階的に引上げ（40→60→80 rpm、接地モードのみ。空転は40のまま）。
- 追加: 走行ステップの台形勾配 `ramp_rpm_s`、プランの `max_travel_m`（≤2.0 m、停止は+0.10 m）、接地上限 `GROUNDED_PROFILE_MAX_RPM`。40 rpm超で高速リミッタが15 rpm段のまま頭打ちになる不具合を修正（`set_full()`）。
- 収録（各3回完走、`73b11c18`、全run終了後idle・power 0）: 速度掃引10〜40 rpm（短・長ストローク）、加速度25/50/100 rpm/s＋段差（40 rpm）、50/60 rpm、70/80 rpm。ログは `logs/2026-12-02-ground` ブランチ。
- 傾向（3輪合計の駆動出力 raw、前進／後退）: 10 rpm 1284/999、20〜40 rpm 990〜1055/745〜780、50〜60 1042〜1048/814〜867、70〜80 1098〜1105/907〜930。速度依存は小さく大部分がクーロン摩擦。前進が約2〜3割重い。各条件3回のSD 2〜41 raw。
- 定常輪速は目標の+3〜6%（30 rpm以上）。発進ピークは50〜80 rpmで+31〜46%。横流れは約3°で速度によらず一定。舵角誤差p95 ≤0.36°。
- 欠損: 50/60の1回で−50 rpm区間4.1秒にID3 STATEが約100 ms欠落→停止（既知の中央受信オーバーラン系か、未切分）。15 rpm頭打ちの1回は12.5/15 rpmの回として注記保存。

2026-12-03　mini PC向けに駆動3輪の操舵軸とF405測定3輪の平面位置を配信する wheel_positions.launch.py を追加。次はmini PCでビルド後にbase_linkからのTFと現物の前後左右を照合する。

### 2026-12-03 Claude — 90/100 rpm、その場旋回、ステア振幅（LiDAR記録開始）

- 接地上限を100 rpmへ（段階3）。90/100 rpm各3回完走: 定常+4〜7%、発進ピーク+23〜34%、3輪合計の駆動出力 前進約1070・後退950〜1010 raw。横流れは高速で約0.7°へ減り、回ごとのばらつきが増える（±14 mm）。
- 接地セッションでLiDAR（`lidar_wall_capture.py`、生距離つき）を同時記録するよう変更。これ以前の接地runはLiDARなし。プランで `max_yaw_deg`（≤180）を指定可能に。
- その場旋回 ±20 rpm×3秒・±40 rpm×1.5秒を3回: 実効旋回半径（輪周速÷ヨーレート）約264 mm、並進ずれ2〜3 mm。操舵軸個別の位置は開発PCのURDFのみにあり未照合。
- ステア振幅 ±5/15/90°を3回: 整定0.15／0.44〜0.51／0.57〜0.59秒、行き過ぎ最大1.63°、つられ回り8〜11 rpm。初回の+5°でID3のみ+2.6°（以降は再現せず）。
- ログは `logs/2026-12-02-ground`。次: 高速での加速度掃引（100 rpm、50/100/200 rpm/s＋段差）。

### 2026-12-03 Claude — 終了時の状態と次回の開始点

- 実機: 駆動3基 `73b11c18`、ID1原点sequence 9（エンコーダ固定修正後、ジグ再読+9カウント＝ジグ精度内）、ID2 `drive_polarity`=+1（`.local` alignment）。最後の読戻しは静止ログ後の中央idle・power 0。24 VとLiDARドライバ（urg_node2）は稼働のまま、物理OFFはユーザー操作。
- 本日分の接地ログ（上半身なし・横補正なし）: 速度10〜100 rpm、加速度（40／100 rpm）、その場旋回、ステア振幅、斜め・真横、静止。各3回（静止は1回）。ブランチ `logs/2026-12-02-ground`（マージしない）。旋回以降はLiDAR付き。台帳 `.local/firmware/datasets/ground_runs.jsonl`。
- Codexのapp-serverデーモンはTUI停止後も試験を起動したため停止した。再開時はCodexとの分担を決めてから起動する。
- 次: 接地セッションに `--odom-counts`（F405測輪生カウント0x344）を追加し、LiDAR付きで直進速度掃引を撮り直す。IMU（0x314）は中央が中継しないため未記録。ID3 STATE約100 ms欠落（50 rpm時1回）と中央受信オーバーランの切分け。集計スクリプトの短いステップ・旋回対応。

## 2026-11-24 Codex — 直動のF405・右壁LiDAR受信時刻合わせ候補

- 試験作業ツリーと分けて、既存のF405・右壁コース補正に `course_fusion_time_aligned` を追加。指定した計画だけで、LiDAR受信時刻のF405姿勢を補間または直前値で対応付ける。補正対象は横・方位。前後の停止判定はF405。試験プロセスへの接続・設定変更・走行・ファーム書込みは未実施。
- 片道1.0 m・40 rpmと0.8 m・60 rpmの保存ログ計8脚を、同じ原点・ガードログから比較。各脚で両方式の右壁更新数が一致し、融合の停止は0件。受信時刻差の絶対値p95は脚別で10.7〜11.2 msから1.3〜2.3 ms。推定差は最大で横0.107 mm、方位0.0104°未満、前後0 mm。受信時刻の一致を確認した範囲で、物理取得時刻・実際の走行精度は未検証。
- Linux Python 125件とファーム・中央のホスト試験を通過。生ログ再生手順は[自動直動試験](docs/testing/AUTO_STRAIGHT_LOOP.md#f405と右壁lidarの受信時刻を揃える候補)。次は現行試験の区切りでログ比較を続け、新旧の走行比較をする場合は同じコースと速度で位置と方位を独立に測る。

## 2026-11-24 Codex — 時刻合わせ融合を直動フィードバックへ接続

- 直動試験のコミット `7ace64e` を基点に別ブランチへ統合。融合後の横偏差と方位偏差を横舵、融合後のヨー角を中央共通方位保持coreへ渡す。固定した方位目標とF405ヨー角速度を使う。生ログに融合の選択、制御に渡した方位・横偏差、右壁観測時刻と受信時刻差を記録。
- 往路・復路それぞれの横舵の符号と、実際のC++方位保持coreが融合後の方位を使うことを単体試験で確認。Linux Python 128件、ファーム・中央ホスト試験がPASS。
- 現コースで片道0.8 m・20 rpm・1往復の候補計画をGit外へ作成。準備時の読取りでは中央idle・motor_en=0、同じ右壁に対し横+8 mm・方位−1.12°で、始動時の方位許容0.6°の外だった。ユーザーから100 rpm別試験中と連絡を受け、候補の発進待ちや再起動・出力指令には進んでいない。次は別試験の終了後に床基準で始点と方位を照合し、現地Optionsから候補の1往復を評価する。

## 2026-11-24 Codex — 既存の100 rpmログで融合フィードバックを再生

- 0.8 m往路のF405フィードバックを保存ログから再計算。横舵・方位保持出力は実ログ187周期すべてと一致。右壁融合は両方式とも約0.47 mで停止判定。右壁未検出は脚内78スキャン中1件で、元のLiDAR記録でも未検出。次の約26 ms後のスキャンで再検出した。
- 停止前の共通113周期で、F405実ログに対する時刻合わせ融合の指令差は最大で横舵2.11°、方位補正0.27 rpm。時刻合わせの有無だけの差は最大0.003°／0.005 rpm、受信時刻差の絶対値p95は10.3→3.6 ms。1.2 m往路は始点方位−1.07°が許容0.6°を超え、既存壁プロファイルも1.0 mまでなので比較対象外。
- 再生結果とスクリプトはローカルの `output/localization/2026-11-24_straight-fusion-feedback-replay/`。既存ログでの出力比較で、実機操作・計画上限・停止条件の変更なし。次は壁フィットが1スキャン途切れた要因を同じ記録から確認し、高速での融合採用可否を判断する。
- 欠測の保存レンジを直前の壁フィットから再計算すると、247点・残差RMS 12.15 mmで、既存の12 mm上限による棄却を再現した。元のオンライン内部残差は未記録、再計算には1 mm量子化がある。

## 2026-11-24 Codex — 融合版で直動試験を引き継ぎ

- 最終の往復制御 `0295d32` と融合版を `c52cfc5` に統合。Python 130件・ファームと中央のホスト試験PASS。mini PCでこの版を使用。ファーム書込みなし。
- 既存の横位置合わせを現地Optionsで実施。目標右39 mm・上限5 rpmで完了し、壁距離は1.5013→1.4668 m、法線−92.521°。元の始点基準との差は約+5 mm・−0.07°。中央idle・motor_en=0を確認。
- 直動前に無励磁100周期で全駆動応答とF405姿勢164件、復号・連番欠落0、受信FIFOオーバーランは初回状態報告2件→試験末尾2件。融合版の片道0.8 m・上限20 rpmを現地Optionsで開始。融合後の横舵・方位保持を走行519周期・右壁220更新で確認、受信時刻差の絶対値p95 1.47 ms。
- 往路F405前0.479 mで右壁観測が無効になり、既存ガードで停止。静止F405は前0.483 m、右2.4 mm（コース座標）、方位−0.616°、並進速度0。復路・再始動なし。保存スキャンの再フィットは182点・RMS 12.04 mmで既存12 mm判定の棄却を再現。約25 ms後に壁を再検出。走行後の中央はidle・motor_en=0、走行セッションのCAN RX FIFOオーバーラン表示18、ソフトキューdrop0。FIFO発生のバス・時刻と壁フィット棄却の因果は未確定。生ログはGit外。次は欠測しきい値を保ったままの壁フィット改善を既存ログで評価し、実機再開時は停止位置から保存原点への復帰を扱う。

## 2026-11-24 Codex — 右壁欠測の停止スキャンを可視化

- 融合版の停止前後8スキャンをローカルの `output/localization/2026-11-24_right-wall-dropout/viewer.html` に出した。停止フレームには右側の点が残っており、保存レンジで再計算した候補182点の残差RMSは12.04 mm。約25 ms後の採用フレームと切り替えて確認できる。Chromiumで描画とスクリーンショットを確認。実機操作・次の走行は行っていない。

## 2026-11-24 Codex — 右側点群の形状を静止ログと照合

- 右壁欠測ビュワーの俯瞰図をXY等縮尺へ修正。無励磁で静止した68スキャンの右側近傍（LiDAR前後−0.2〜+0.45 m）は、各スキャンの直線フィット残差RMSの中央値4.75 mm。近傍の直線を延ばすと、前方0.95〜1.15 mの右側点は外側へ中央値63 mm、1.15〜1.35 mは114 mm。横寄せ前の別静止窓117スキャンでも同じ前方区間に形状差が現れた。
- 点群の形状差は停止スキャンより前からある。単一の平面とレーザー走査面の交線は直線なので、一定の取付傾きだけでは局所の折れを説明できない。実物の面形状・反射・走査高さの寄与と取付roll/pitchは未特定。実機操作なし。

## 2026-11-24 Codex — 融合直動35 cm・20 rpmの1往復を完走

- 前回停止位置（保存原点前方0.482 m）から現地Optionsで上限10 rpmの復帰を正常終了。停止時は保存原点から前2.75 mm・左0.59 mm。中央idle・励磁OFFを読戻した。
- 前回の右壁欠測地点より手前で折り返すため片道0.35 mを選び、同じ壁プロファイル・停止条件・時刻合わせ設定を使用。無励磁で全3基100周期、F405姿勢164件・連番欠落と復号エラー0、中央受信FIFO表示3→3。現地Optionsで往復を開始し、両脚・帰着の静止待ちを完了。右壁観測の欠測停止なし。
- 融合入力を往路381・復路387周期で確認し、右壁更新は各脚165件。受信時刻差の絶対値p95は往路1.49・復路1.33 ms、融合横偏差の最大絶対値は8.37・8.01 mm。折返しの静止F405前後は+350.6 mm。帰着静止F405は後ろ1.5 mm・右2.7 mm、コース方位差+0.087°。床真値は未測定。終了後中央idle・motor_en=0、終了時の中央受信FIFOオーバーラン・ソフトキューdropとも0。実施は1往復、ファーム変更なし。生ログはGit外。

## 2026-11-24 Codex — 融合直動45 cmへの延長

- 片道0.45 m・20 rpmを正常帰着できたら同距離30 rpmへ進む計画を使用。融合フィードバックと既存の壁判定・停止条件を維持。無励磁3基各100周期、F405姿勢164件・連番欠落／復号エラー0、中央受信FIFO表示4→4。現地Optionsで開始。
- 20 rpmの往路は前445.5 mmで停止指令。折返しの静止待ち中、約0.186秒後に右壁が欠測して停止。F405最終は前451.9 mm・右5.6 mm、並進速度0。復路と30 rpmは未開始。中央idle・励磁OFFを読戻し済み。走行終了時の中央受信FIFO表示7、ソフトキューdrop0。
- 往路485周期で融合入力、右壁更新215件、融合横偏差最大14.49 mm。欠測スキャンの再計算は既存2段で192点・RMS 12.78 mm、上限12 mmによる棄却を再現。次の約25 msで右壁を再検出。同スキャンの既存の15 mm残差選別後に再フィットすると145点・RMS 7.26 mmだった。これは1スキャンの机上結果で、フィッタと停止条件の変更や再始動は行っていない。

## 2026-11-24 Codex — 45 cm試験の停止位置から保存原点へ復帰

- 45 cm・20 rpmの折返し停止位置から、F405の保存原点へ上限10 rpmで現地Optionsによる復帰を実施。始動時は原点から前449.8 mm・右5.6 mm。同一F405世代、無励磁3基各100周期、F405姿勢164件・連番欠落／復号エラー0、受信FIFO表示1→1。右壁フィットは静止中に断続的な欠測があり、現在位置で再捕捉してから開始。
- 正常帰着。F405静止位置は前2.88 mm・左0.88 mm、コース方位差−0.596°。中央idle・motor_en=0を読戻し済み。今回の指示範囲は復帰のみで終了。ファーム変更なし。

## 2026-11-24 Codex — 右壁1スキャン欠測をF405で補完

- ユーザー指定により融合直動の右壁1スキャン欠測時は、最後のLiDAR補正を保持してF405で前後・横・方位の追跡を継続する。連続2スキャン欠測、または前回有効観測から上限100 msで停止。折返し・帰着・横寄せは壁観測が戻るまで待つ。障害物・壁接近・世代／鮮度・有効な壁との不一致の判定は維持。保持と復帰をイベントに出す。
- 100 rpm・0.8 mの既存ログでは旧融合が113周期で欠測停止した箇所を通過し、候補は記録の187制御周期を再生。以前に中断した融合0.8 m／0.45 mの両ログでも、終了直前の欠測を候補は1スキャン保持した。両ログは直後に制御収録が終わるため、その後の候補走行は未確認。35 cm往復は再生上の停止なし。結果はローカルの `output/localization/2026-11-24_single-wall-dropout/`。
- ホスト試験とPython 132件PASS。実機再始動・書込みなし。保存原点に復帰済みの機体には今回の候補を適用して走行していない。

## 2026-11-24 Codex — 始点のコース方位合わせを準備

- 1スキャン欠測を保持する版で片道45 cm・20→30 rpmを準備。無励磁で駆動3基各100周期、F405姿勢164件・連番欠落／復号エラー0、受信FIFO 0→0。静止した右壁法線は−91.98〜−91.99°で、保存コース−92.587°に対する始動許容0.6°の境目。直動未開始。
- ユーザー指定の始点合わせとして、既存の舵合わせ→低速旋回→前進舵・方位再照合に、測量コース法線を目標に指定できるようにした。ホストチェックPASS（Python133、自己位置推定15、Optuna3）。今回の自動旋回は準備時に左約59〜62 cmの反射を全52スキャンで検出し、既存の旋回確認65 cm未満で保留。Options待ち前に終了し、中央idle・励磁OFFを確認。旋回と直動は未実施。
- 左側を空けたとの報告後も、ほぼ真左の同じ反射は全56スキャンで約0.606 m。手で床線に合わせた後の別計測は右壁1.422 m・法線−91.37°、旋回範囲に0.637 mの反射。既存の始点復帰はF405前後の推定がすでに原点付近で（後ろ5.2 mm）、右40.5 mm・方位−1.135°が残っているため後退だけでは解消しない。旋回クリアランス不足で始点合わせを開始できず、中央idle・励磁OFFのまま終了。直動未実施。

## 2026-11-25 Codex — 旋回クリアランス50 cm案のTF照合

- 正本のCADベース値ではLiDARのXYは機体中心基準でほぼ前後0・右267.845 mm。左側の操舵軸は機体中心から左269.972 mm、LiDARから約537.8 mm。機体外端や操舵中の包絡はさらに外側になり得る。最右外端の確定TF、移設後の測距原点XY、現物の完全な外形は未照合。
- 現在の判定は左右100°内の最短レンジをLiDAR原点から見た単一の半径と比較する。50 cmではCAD上の左操舵軸まで覆えない。65 cmは過去の微旋回に使った試験値で、正確な外周の実測値ではない。しきい値・実機動作は変更せず。方向別の余裕を見るには機体中心へ点を変換し、実測外形と微旋回の通過範囲を照合する。

## 2026-11-25 Codex — ユーザー指定50 cmで始点の方位合わせ

- 今回の微旋回に `--auto-right-wall 0.50` を指定。既存のLiDAR原点基準の判定と、前方・直動の停止設定は保持。受信FIFOの初回増分後に無励磁を再確認し、3基各100周期、F405姿勢164件・欠落／復号エラー0、FIFO表示3→3。事前の最短反射0.638 m。
- 現地Optionsで上限5 rpmの旋回、前進舵への再整列・静止方位再照合を完了。保存コース法線−92.587°に対し最終誤差+0.245°。右壁距離1.426 mなので始点基準より壁側へ約36 mm、既存横許容30 mmの外。中央idle・motor_en=0を確認し、直動未開始。ファーム変更なし。

## 2026-11-25 Codex — 始点シーケンスに横位置合わせを接続

- 方位合わせ専用モードは舵・方位を合わせて終了し、従来の横寄せは直動の帰着後だけだった。保存始点ログと右壁目標距離を始点合わせに指定し、F405同一世代・保存前後位置を確認してから、既存の左右横寄せ（上限5 rpm）を呼べるようにした。移動方向の空き、前後位置、方位の判定を維持。横寄せ後は舵を正面に戻し、前後・横・方位を再照合して終了する。
- 横36 mmの試験入力で左寄せへ進み、側方クリアランス不足で停止し、正常時は正面舵と再照合を経ることをテスト。ファーム・中央ホストとPython134件PASS。今回は実機の横寄せ・直動なし。

## 2026-11-25 Codex — 始点横寄せと45 cm融合再開

- 現地Optionsで横寄せを実施。開始時の壁基準横−34.4 mmから−22.6 mmへ約12 mm左に移動。横寄せ中に壁方位偏差0.620°で既存の0.6°条件に掛かり停止。停止後の静止横中央値−22.3 mm、方位差中央値0.596°。別の直動の無励磁は駆動3基各100周期、F405姿勢166件・欠落／復号エラー0、FIFO 0→0。始動照合は横−21.9 mm、方位−0.578°で許容内。
- 現地Optionsで片道45 cm・20 rpmの往路を完了。折返し直前の右壁欠測をF405保持で通過し、有効観測へ48.0 msで復帰。その後の折返し待機で2スキャン連続欠測し、既存の新ガードで停止。生LiDARにも該当2スキャンの棄却を確認。復路および30 rpmは未開始。
- 停止後に無励磁でF405を読取り、直動開始点から前450.1 mm・左8.1 mm、並進速度0を確認。中央idle・motor_en=0を読戻し済み。走行終了時の中央受信FIFO表示17、ソフトキューdrop0。生ログはGit外、ファーム変更なし。

## 2026-12-01 SimSync の右壁直動比較

mini PC の評価 JSON と同じ評価器で PhysX の4ケースを登録。20 rpm・35 cm往復を再実行し基準ケースの帰着前方3.27 mmを再現。保存済み評価の表示とSFTP回収手順を handoff/simsync-straight にまとめた。次は現地ログとの照合。

- 2026-12-01 mini PC の公開鍵ログインと SimSync の SFTP 取得を確認。右壁直動の実機35 cm・20 rpm往復ログを評価し、帰着静止の前後位置は実機 −1.52 mm、基準シム +3.00 mm。次は壁形状・ゲインを現地計画にそろえて比較する。

## 2026-12-01 直動35 cmの実機照合と反転LiDAR

測量した右壁、ゲイン100、静止待ち3秒を揃え、実ログとシムを共通評価。復路終端から帰着静止まで実機は約5.6 mm、標準シムは2 mm後退し、静止時の差は−4.52 mm。低位置反転版はCAD−Yを走行前方としてセンサー前方275 mm・反転ビームを適用。標準・候補とも復路終端+4 mm、静止時+44 mm。全4走で停止後ゼロ指令・静止確認。候補適用を保留し、次は停止時の輪速・電流・接地モデルを照合する。[集計](output/sim-review/surveyed-straight-35cm.html)

### 2026-12-01 反転搭載した実機LiDAR
- 実機の壁計測・ガード・記録とUSB/ROSビューアは反転搭載を既定にし、センサー角を水平化してから既存のyawを適用。正立搭載または水平化済み入力では `--upright`。新規ログの距離配列は水平化済みで、過去ログに再補正は不要。
- 非対称の合成スキャンで右・前方の距離、記録の復号、ビューアと正立時の挙動を確認。停止状態で既知の右側目標を見てから実走評価する。基板ファームの変更は不要。
- mini PC運用側にe063b05の計測・表示変更を適用し、USBビューアを再起動。停止状態で機体右約50 cmに箱を置いた5スキャンでは、真横±3°の中央値は右0.454–0.459 m、左1.992–1.998 m。実機USB入力の左右を確認。既定の前方±100°・半幅0.35 mで同じデータを壁ガードに通すと右0.426–0.434 m、左0.206–0.219 m。左の近距離反射の由来とROS /scan経路の実測は未確認、走行指令なし。
- 停止中の実機でurg_node2から壁計測スクリプトへ3秒間入力。118スキャンの真横距離中央値は右0.456 m、左1.997 m。左のガード最短点は全118回とも+100°（視野端）、水平レーザー座標で中央値x=-0.036 m、y=+0.207 m。反射物の特定は未完。右壁距離0.46 mで初期化したwall0のfit成立は70/118回。箱を使った結果のため実壁で連続追跡を別途確認する。走行指令なし、終了後USBビューアactiveを確認。

### 2026-12-01 Claudeへの引き継ぎ（右の箱を撤去した時点）
- ユーザーが右の箱を撤去したと確認したところで引き継ぎ。撤去後の計測は未実施。実機は静止試験のみ。mini PCのUSBビューアを復帰済み。
- 箱ありのROS生ログはmini PCの `/tmp/tmp.J3n6x7ee17/scan.jsonl`、デスクトップのコピーは `/tmp/simsync-ros-stationary.jsonl`（どちらも一時ファイル）。保存レンジは既に水平化済み。118スキャンを同じ壁追跡器でリプレイし、成立/棄却が全件一致。成立70回、残差RMS上限12 mmで棄却47回、法線角変化で棄却1回。点数不足は0回。設定変更なし。
- 左の反射は箱ありログの角度別距離中央値で +99.5°が1.718 m、+99.75°が0.215 m、+100°が0.210 m。ガード視野外でも+100.25°から+105°の確認点で約0.21 m。反射源の実物は未特定。
- 次は現在の位置で箱なしのROS静止ログを取り、右壁の距離・法線を実測して追跡の成立率を確認。左の反射も箱あり時と比較する。USBビューアとROSドライバはデバイスを共用するので切替手順は docs/software/HOKUYO_LIDAR_SETUP.md を参照。今回の変更はmini PC上の計測・表示のみ。走行や基板書き込みはしていない。

### 2026-12-01 箱なし静止計測（Claude引継ぎ後）
- 箱を撤去した停止中の実機でROS `/scan` を10秒取得。右面のfitは389/390スキャン成立（不成立は先頭の1スキャン、初期法線−90°）。距離1.4247 m・標準偏差0.8 mm、法線−88.47°・標準偏差0.07°、RMS 7.0 mm、長さ中央値約5.9 m。同じログを初期法線−88.5°で再生すると390/390。箱あり70/118は箱の面が約0.18 mと短いことで説明できる。受信間隔の中央値25.1 ms、最大324 msは先頭の1回だけ。
- 左約0.21 mの反射は箱の有無で中央値が1 mm程度しか変わらない。水平座標で左は99.75〜108.75°と110.75〜135°、右は−103.5〜−135°に距離0.08〜0.24 mの近い反射があり、左右とも停止中の位置は同じ。自機構造と推定、実物の照合は未実施。
- 既定の視野±100°では左通路の余裕が0.208 mとなり、`left_clear_m` は右壁モードの `front_stop_m` 下限0.35 mを下回る。`rotation_clear_m` も同じ点を拾う。同じログを視野±99°で再生すると左通路の余裕は中央値0.615 m（約+65°、x=0.27・y=0.62 mの実在の反射）。±100°は2026-11-22のユーザー指示のため設定は変更していない。
- 右面1.42 mは今の停車位置での値で、測量した直動コースの壁との対応は未確認。走行指令・基板書込みなし。USBビューアはactiveに復帰。生ログはmini PCとデスクトップの `.local/simsync/stationary-nobox-20261201/`（Git外）。次は近い反射の実物照合とガードの扱いの決定、続いて右壁沿いの開始位置での静止確認。

### 2026-12-01 走行ガードの視野を±95°へ変更
- ユーザー指定で `VIEW_HALF_ANGLE_DEG` を100→95に変更。通路・旋回監視、壁追跡、同じ関数を使うシムの直動に適用。箱なし保存ログの再生では左通路の余裕（中央値）0.208→0.615 m、旋回の最短距離0.211→0.670 m、前6.038 m・右1.412 mは不変。右面のfitは初期法線−90°で390/390。
- mini PC運用側へ反映（旧版のhash照合後に1ファイルのみ）。停止中の実機10秒で右面387/387、距離1.4237 m・標準偏差0.8 mm、法線−88.49°。左0.615 m・旋回0.670 m（最小0.602・0.658 m）。ホスト試験63件PASS。走行指令・書込みなし、USBビューア復帰済み。生ログは `.local/simsync/stationary-view95-20261201/`（Git外）。
- 後方監視は真横から5°後ろまで。近い反射の実物照合は未実施。旋回の最短は約65 cm試験値に対して余裕約1 cmで、左前方約+65°（x=0.27・y=0.62 m）の物による。次は直動コースの開始位置で静止確認。

### 2026-12-01 開始位置の静止確認・無励磁チェック
- ユーザーが開始位置を確認。10秒の静止で右面397/397、距離1.4238 m（標準偏差0.9 mm）、法線−88.50°、前6.04 m・左0.615 m・旋回0.670 m（最小0.659 m）。設置前の計測と1 mm以内で同じ。左前方の物は旧LiDAR高さの視野外にあったもので、ユーザーは影響なしと判断。
- 無励磁（中央の再起動なし、`motor_en=0`を毎周期確認）: 駆動3基がdev.14 `dffe3202` で各100周期を受理、F405姿勢164件・生カウント82件、連番欠落・復号エラー0、中継dropped 0、overrun_events 1。終了時 `port=idle`・`motor_en=0`、`estop_n=0`（ランナーが要求する正常値）、上限600 rpm。DualSense接続を確認。C620フィードバック・F405途絶（11/25）の原因は未確認。
- 11/24の測量プロファイル（旧搭載）を今の始点に当てると、壁距離は約−38 mm、壁法線は約+4.1°（許容は30 mmと方位1°以内）で始点照合に通らない。旧プロファイルは旧搭載での測定であり、新搭載の取付yawは未確定。プロファイルなし20 rpm・35 cmの計画を `.local/simsync/plans/noprofile-20rpm-35cm.json`（Git外）に作り、`load_plan` の検査を通過。走行は未実施。この走行の機体移動と壁距離の変化から取付yawを推定し、新搭載での測量へ進む。
- 手順書の横移動の視野を真横より5°後ろへ修正。

### 2026-12-01 プロファイルなし20 rpm往復（往路1.5秒で停止）
- 現地Optionsで励磁、舵合わせ・3秒静止の後、往路の約1.5秒で向きガード（5°）が −5.05° を検知して停止。F405の前進は約52 mm、LiDARの壁法線も−88.5°→約−83.1°へ動き、回転は実際。終了後 `port=idle`・`motor_en=0`、LED表示9。再走していない。
- 出足0.5〜1.5秒の実測輪速平均／駆動モード電流指令平均（raw）。11/24の同じ20 rpm・35 cm（横補正あり、測量プロファイル使用）と比較: ID1 20.2 rpm／1267（前回21.4／534）、ID2 8.8 rpm／2221（前回21.7／479）、ID3 18.4 rpm／1422（前回21.2／465）。3輪とも前回の約2.4〜4.6倍の電流を要し、ID2は指令約20 rpmに対し0 rpm付近まで落ちる。C620/CANエラーなし、fault 0。
- ID2の追従不足と全輪の負荷増を主因候補とする。床・車体重量・床への接触・駆動部の摩擦など機械的な原因は未確認。方位保持の補正は約3.5 rpm（上限20%）に達していた。プロファイルなしの計画は横補正を使わない点が前回と違うが、輪速・電流の差の説明にはならない。
- 次は24 V OFF・非常停止後に、各輪の手回し、床と車体下面の接触、ID2の異音・固着を現物で確認する。原因が分かるまで再走しない。LiDARの取付yaw推定は、この走行では回転を含むため未実施。生ログ `.local/simsync/20261201-234751_noprofile-20rpm-35cm/`（Git外）。

### 2026-12-01 mini PC側への引継ぎ（区切り）
- ユーザーの現物確認では問題は見当たらないとのこと（確認項目の内訳は聞いていない）。電流増とID2の追従不足の原因は未特定のまま。以後の実機試験はmini PC側で継続。
- 再試験の手順: `.local/simsync/run.sh <名前> <plan> <右壁距離> <右壁法線>`（中央の書込みなし再起動→無励磁→LiDAR監視→Options待ち、10分で自動終了。dev.14タグ `dffe3202`・20 rpm上限に固定）。今回の計画は `.local/simsync/plans/noprofile-20rpm-35cm.json`、壁は1.424 m・−88.5°。置き場所を変えたら実測し直す。surveyは右壁を約57%のスキャンでしか拾わないため真横の距離も見る。
- 次の切り分け案: 駆動輪を浮かせた同じ20 rpmで各輪の電流を11/24の接地値と比べる（浮かせても重ければ駆動系、軽ければ床・荷重側）。その後に接地で1輪ずつ確認。旧測量プロファイルは新搭載では使わず、取付yaw推定→測り直し。
- mini PC運用側 `~/Desktop/Differential-Swerve-Drive` はLiDAR反転・視野±95°などが未コミットのまま。

## 2026-12-13 駆動G474REのCAN更新を実機評価

ID1・2はdev16導入済み。ID3は旧版。中央USBで再配信と中断復帰を確認。原点保持、中央は終了時idle。実機の旧版復元・電断・走行は未評価。[試験結果](firmware/releases/drive-can-maintenance-dev16/evidence/RESULTS.md)

## 2026-12-13 駆動3基のCANブート導入完了

ID3の初回導入とCAN再更新に成功し、3基ともdev16。原点保持と無励磁各100周期を確認。以降は中央V2 USB経由で配信。実走は未検証。[試験結果](firmware/releases/drive-can-maintenance-dev16/evidence/RESULTS.md)

## 2026-12-13 中央USBでODOMとLEDも更新可能に

駆動3基に続き、ODOM F405（5da344d6）とLED F303（79f7e366）を導入。各2回のCAN配信と全域読戻しに成功。中央V2（a2e11ebd）はUSB DFU更新。最後の無励磁5回は欠落なし。直前に観測した測定輪データ1件の欠落は原因未確定。実走・書込み中の電断は未評価。[記録](firmware/PROGRESS.md#2026-12-13-led-f303k8と中央v2のclassic-can更新を実機で確認)

## 2026-12-13 基板3灯でCAN更新を表示

LED基板にdev6をCANで導入。実機で3灯の往復を目視し、RAMからのアプリ再配信も2回成功。駆動とODOMのWAV1版は模擬試験まで。次は機体のテープに各ノードの更新を共通表示する。[手順と確認範囲](firmware/docs/CAN_UPDATE_WAVE.md)

## 2026-12-13 機体のテープに全5宛先のCAN更新を表示

中央V2（8506565f）とLED（cbd9aac1）に導入。駆動ID1〜3とODOMは書込みなしで表示の切替を確認。LED自身の再更新2回とも青い進捗バー全12段とFlash処理中のDMA完了を確認。再起動後は表示15に復帰。中央自身のDFUは表示対象外。[手順と範囲](firmware/docs/CAN_UPDATE_WAVE.md)
