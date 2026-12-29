# 30 rpm・1励磁3往復の反転評価　2026-12-20

**12/20 07:55　新Aは2往復目の帰着静止で中止、出力OFF。末尾に記録。** [Aの台帳](../../firmware/releases/drive-v3-dev7-guard-a-20261220/manifest.json)・[Cの未配備候補](../../firmware/releases/drive-v3-guard-c-candidate-20261220/manifest.json)・[異常解析](../../output/sim-review/rpm-spikes-20261220/README.md)。旧Aの始点静止中止は末尾に記録。

## 12/20 07:51　書き込み結果

現地で動力24 V隔離・指令元停止を確認。中央DEV9の整備接続で最初の識別はHELLO/OFF取得期限切れ（書込み前）、再接続で4局一致。個体登録・ローダー退避照合、AのSHA-256・配置・役割・定数を確認して1台ずつ更新。全台CRC32 87af46b6、17,656 B。ID順に起動番号212→213、116→117、129→130、DATA再試行1/28/23。アプリ再起動応答と全局の再識別を確認。中央boot 34、測位boot 135据置。

無励磁点検 ob-check-i2mw7m1v は10秒、15 PASS・0 FAIL・5 SKIPのうち中央タグはAPIで照合。motor_en=0、idle、peer mask 0xf、駆動・測位通信損失の増加なし。CAN1占有率、POWER_DIAG由来の破棄、独立IMU valid、USBポート指定検査は未確認。終了時に従来同様libusbキャンセルまたはエラー表示、中央ポート解放を確認。実機の回転・走行は未実施。

両版とも同じC620受信判定。1 kHz収録は生RPMを保持。以前のrepeat-edf788ffは旧タグ用で使用しない。今回のmini PC配置は下表。単発保留の実機効果と誤保留は未検証。

## 比較条件

| 系統 | A（基準） | C（反転積分） |
|---|---|---|
| 駆動3局共通タグ | 88922300 | bbd6fe80 |
| 中央 / 測位 | 91fa9b2e / 9e08a46f | 同左 |
| mini PCの専用コピー | repeat-guard-88922300/A | repeat-guard-88922300/C |

- 1試験ID・1励磁・1候補。上限30 rpm、0.8 m前進と同距離の自動後退を3回、計4.8 m。始点と折返し3回、帰着3回の計7地点でそれぞれ連続3秒静止を確認する。**途中の帰着2回は通電を保持し、静止成立後に次の前進が始まる。** 最後の出力OFFまで近づかない。現地Optionsは試験開始時に1回。準備完了後のR1保持、R1解放・○・本体非常停止、通信異常時の停止を引き継ぐ。中止した試験は再開しない。
- 走行は[既存の経路と停止手段](ODOMETRY_CLOSED_TRIALS.md)を全区間事前確認した場合だけ。30 rpm単発版と同じf0d85fd系の寄せ（下限50 mm/s、係数2.5/s、惰行0.15 s、寄せ最長2 s）を固定。時間打切りフラグと静止失敗は区別する。停止から1.5 sを過ぎてなお静止条件を外れた場合や折返し位置差50 mm超で中止。各帰着時は最初のODOM基準から水平30 mm・方位2°をともに満たさない場合に中止。位置をゼロに戻して誤差を隠さない。LiDARは収録後の独立採点用。
- [専用ホスト](../../tools/fullrate/repeat_host.py)が中央・測位・駆動タグ、起動番号とPEER_DIAG受信時刻を照合する。起動番号変化、タグ混在、運転中の0.5 s以上の版情報失効は停止処理へ。既存の制御用フィードバック期限は維持。開始待ちを含む既存180秒の全体期限も維持。実際の残り時間とログ空き容量を確認する。
- 実機比較の単位は試験ID。最初の往路は初発進、後の5脚は反転。3往復を独立した3試験として扱わない。各脚の指令を出す前の積分、負方向指令面積、半速到達、寄せ時間打切り、停止中の片側再回転、帰着ずれを別々に比較する。

## Cの範囲と未確認事項

[駆動単体SIL](../../output/sim-review/drive-hold-sil-20261220/README.md)のCのみ。Bは無効。平坦・外力のない保持を仮定する。通常走行で確認した方向に対し、静止200 ms以上の後に逆方向の新しい指令を受けた時だけ、残った旧方向積分を最大4 raw/ms・最大200 msで解消する。保持中の積分を強制消去しない。候補専用の[生成器](../../tools/fullrate/build_reversal.py)はDEV6を再現した隔離コピーだけを変更。速度指令上限30.01 rpmの範囲で、センサー正常、古い指令・制動・再合流なし、操舵速度・加速度指令ゼロ等を確認して補正を許可する。制御周期抜け、再合流開始、AMT欠測や制動時には履歴を消す。通常の制御と保護は継続。30.01 rpmは補正を許す範囲であり、駆動ファーム全体の速度制限ではない。

Cの駆動バイナリ単体はROSの試験名を識別しない。専用ホスト以外での運用を想定しない。実機未配備。CのSHA-256は `2f14fba9107092ab2788795be96304dbf6458084ec38ee0470a5ccc0ae9d891a`。開発PCの firmware/build/reversal-hptcjppb にcandidate.jsonと生成物を保持。初期試作のタグ2d3d7de7は再合流時の履歴消去が不十分だったため棄却。測位バイナリは基準版と同一、中央は変更なし。

- [テスト方針](TEST_POLICY.md)に従い、実機変更前に[残っている回帰の確認](../../output/sim-review/drive-hold-sil-20261220/README.md)と実機での適用判断を別途行う。12/18測位再生の異常群は5/7で、未検出2本は車体逸脱とノード許可喪失。12/13・17の全件とStage 3は未確認。実機保持外力、負荷時の処理時間、旧ID2・ID3の微動再現、実際のログ容量と動作は未評価。
- まずAで複数帰着・記録を検証する案。Cへ切替える場合は無励磁での版照合、全局更新・再照合、停止と極性の確認が別途必要。混在状態で動かさない。実機評価の開始操作・書込み許可をこの文書で与えない。

## 記録

1本のMCAP内の /trial/sample に variant、drive_tag、peer_boots、round_index、rounds を保存。result.json の rounds に各往復の開始・折返し・帰着窓、両脚のleg_stops、共通始点からの帰着時ODOMを保持。中止時には正常帰着済みの往復と、現在の脚の停止情報を区別する。全往復完走・OFF後に score.json で全体、round_scores.json で各回の直前帰着基準と共通始点基準の十字・LiDARを採点する。旧任意の発進窓集計は複数往復の評価に使わない。

0x5A1〜3の駆動診断busフィールドbit7の解釈は版別。AはRPM保留を表す。Cは保留時に反転補正の履歴を消し、bit7には反転補正を記録する。Cでは前回の診断送信キュー投入後に1回でも積分補正があれば立てる。通信制御や許可条件はこのログに依存しない。復路だけでなく2・3回目の往路でも観測する。単発の回数をbitの個数から求めない。記録欠落や不発の場合、候補名だけで補正ありとはみなさない。

## 再現（オフラインのみ）

DEV6を再現可能なソース、Arm GNU 13.2.1と、隣接ツリーdev1-20261220の版照合済みROSソースが必要。生成先は新規フォルダ。生成された各フォルダをA_TREE、C_TREEに指定する。

```sh
export ARM_TOOLCHAIN_BIN="$PWD/tmp/arm-toolchain/usr/bin"
python3 -m tools.fullrate.build_rpm_guard firmware/build/fullrate-qfw6nvo_
python3 -m tools.fullrate.build_reversal --rpm-guard firmware/build/fullrate-qfw6nvo_
uv run --no-project --with scipy --with mcap python -m tools.fullrate.reversal_sil "$C_TREE"
python3 -m tools.fullrate.repeat_host ../dsd-worktrees/dev1-20261220 "$C_TREE" tmp/repeat-new --guard-a "$A_TREE"
DSD_TRIAL_SOURCE=../dsd-worktrees/dev1-20261220 uv run --no-project --with scipy --with mcap python -m unittest tools.fullrate.test_rpm_trials tools.fullrate.test_repeat_plan tools.fullrate.test_repeat_review
```

mini PCの基準ディレクトリは[単発と同じ](V3_RPM_TRIALS.md)。次は生成物の検証と模擬試験のみ。専用ディレクトリは通常起動時の検索パスに入れていない。

```bash
source /opt/ros/jazzy/setup.bash
source trace-install/setup.bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_DOMAIN_ID=93
d="$PWD/repeat-guard-88922300"
(cd "$d" && sha256sum -c --quiet SHA256SUMS)
for v in A C; do
  PYTHONPATH="$d/$v:$PWD/ros2_ws/src/dsd_ros2/test:$PWD:$HOME/Desktop/dsd-sync-20261216:$PYTHONPATH" python3 "$d/repeat_ros_check.py"
done
```

開発PCのプラン・解析等6件合格。mini PCのROS模擬各6件合格。A/Cとも1世代3往復71.88秒（模擬時間）、途中R1解放、収録途絶、版不一致、版失効、帰着ずれを確認。カメラ・LiDARの採点関数は模擬。ARM用ソースのホスト試験で通常5反転、モーター更新欠落・AMT欠測・返信失効・再合流・周期抜けでの履歴失効、非常停止後の無効化を確認。専用許可処理を使った[30 rpm単体SIL](../../tools/fullrate/reversal_sil.py)は3負荷とも従来のCと6脚の集計一致。実機の1 kHz期限達成は未確認。

実走後の解析は、mini PCの同じ基準ディレクトリからTRIALを1試験のフォルダに指定する。入力は1世代・完走OFF、全局連続記録。中止ログは個別に調査する。

```bash
d="$PWD/../fullrate-91fa9b2e"
export PYTHONPATH="$PWD/repeat-guard-88922300/postflight:$PWD/rpm-stop-9d88d0a/postflight:$d/deps:$d:$PWD:$HOME/Desktop/dsd-sync-20261216"
python3 -m tools.fullrate.decode "$TRIAL"
python3 -m tools.fullrate.repeat_review "$TRIAL" > "$TRIAL/repeat-review.json"
```

## 2026-12-20 07:37　現行A、始点静止で中止（0/3）

cross-cycle-20261220-073715-7a12a8ff。現地で24 V接続中・経路・監視体制と機体状態を確認。073702-618f142fでセンサーのみの再読込、欠測なし。A用コピー、30 rpm、中央DEV9 boot 34 epoch 9、駆動DEV6 d7b726bd boot 212/116/129、測位boot 135、ID1反転。Options 1回とR1保持。始点静止開始から1.76秒で「静止を確認できません」、約0.22秒後に出力OFFを確認。前進指令なし。自動再開なし、24 V物理隔離は現地へ依頼、未確認。C未配備。

- 停止判定時の車輪速度はID順0 / −19.598 / +0.153 rpm。絶対3 rpm未満をID2が外れた。ODOM並進0.070 mm/s、角速度0.000349 rad/s。中央・駆動・IMU受信齢9/9/8 ms。比較配信断・必須欠測なし。中央の許可中2824指令は全局輪速ゼロ。1 kHz記録はID順14152/14141/14153行、復号エラー・時刻飛び・投入失敗0。帰着・反転性能は採点不可。
- 中央の適用番号2784付近でID2 M1新着速度が駆動時計5119048〜5119050 msに −5 → −254 → +2 rpm。同時に角度は3632 → 3634 → 3634カウント。中央の−19.598 rpmと、M1 −254 / M2 +2からの換算値が一致。ブロック内の取得と制御で参照する時刻は同一とは限らない。ID2が角度でも大きく動いた061605とは区別する。
- 13件の単発変化を確認。対象は全区間記録9本（061605、064212、064521、064806、065121、065940、070136、070302、073715）。モーター別に3点連続新着、中央点の絶対値200 rpm超かつ前後とも20 rpm未満で抽出。前後の角度差は13件とも折返し補正後5カウント以内。11件で直前の上位バイトと直後の下位バイトを連結した値に一致し、今回の4件では4件とも一致した。例は0xFFFB → 0xFF02 → 0x0002。更新の時差を疑う材料であり、発生箇所の証明ではない。抽出条件は解析用。静止条件は変更せず、次はC620送信・駆動受信・制御周期のデータ整合を調べる。

## 2026-12-20 07:55　単発対策A、2往復目の帰着静止で中止

試験 cross-cycle-20261220-075512-2f4c38d4。現地確認、075420-91195654のセンサー収録再読込、24 V接続後の現地待機、版・極性照合を経てOptions 1回とR1保持。駆動DEV7 A 88922300（起動213/117/130）、中央DEV9 boot 34 epoch 10、測位DEV2 boot 135。30 rpm・0.8 m。**試験不合格。3往復中、静止まで成立したのは1往復。** 2往復目の帰着後に中止、3往復目は未開始。開始から停止要求まで50.30秒、約120 ms後に出力OFF確認。現地へ24 V物理隔離を依頼。自動再開・判定変更なし。

- 1往復目は両脚とも寄せ時間打切りなし。成立した始点と初回帰着の窓だけを既存cross_score.windowsで再集計。LiDARは前後+0.145 mm、左右−2.782 mm、水平2.79 mm、方位+0.599°、fit ok。全試験の帰着成績ではない。
- 2往復目も両脚の寄せ時間打切りなし。復路の停止判断から2.020秒後、輪速ID順−6.124 / 0 / 0 rpm、ODOM速度0.279 mm/s、角速度0.00140 rad/s。ID1が絶対3 rpm未満を外れ、静止不成立。中央・駆動・IMUの受信齢4/4/2 ms。帰着採点なし。
- ID1の目標輪速ゼロで駆動ms 357339〜357367の29点連続で換算輪速絶対3 rpm以上、最大6.584 rpm。両モーター全29点新着。357301〜357367 msにM1角度2254→1991（−11.56°）、M2は4752→4795（+1.89°）。M1は最低−84 rpm。357301 msの指令はM1 −503、M2 −96 raw、操舵P −50・I −50、駆動I −203 raw。停止保持時の電流と片側の動きの関係は未確定。実車の移動量とは区別する。
- 保留印はID2駆動335047 msとID1駆動350741 msの2診断。新着ログの判定式再生ではID2 M2の335046 ms（−3→−256→0、角度4790固定）とID1 M1の350726 ms（−254→−17→−273、角度7080→7046→7014）が該当。中止したID1の29 msの動きには保留印なし。診断は前回送信からのラッチであり原CAN全フレームの証明ではない。
- 1 kHz記録60,389 / 60,350 / 60,383行、全局連続。復号失敗・投入失敗・必須トピック欠落・比較配信断0。旧任意current_burstのみ未収録。両PCに試験ログを保持。次はID1保持電流と操舵・駆動の合成を調査。C未配備。
