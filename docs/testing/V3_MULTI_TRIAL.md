# 駆動A 複数条件・1励磁の往復試験（2026-12-20、未配備）

**現地で中立からOptionsを新しく1回押す。R1保持は不要。実パッドのR1を離しても止まらない。** 通常停止は○、緊急時は本体非常停止。スティック操作、Options再押下、パッド切断・入力喪失、制御通信・版・記録の異常でも中止する。途中の帰着後も自動で発進する。全経路を監視し、最終静止・出力OFF確認まで近づかない。中止後は復旧しても再開しない。

停止保持中の片側再回転と反転後の応答を、中央91fa9b2e、駆動3局88922300、測位9e08a46fで連続観測する。[試験方針](TEST_POLICY.md)・[既定の閉路収録](ODOMETRY_CLOSED_TRIALS.md)に従う。本書は運転許可を兼ねない。

## 計画

|選択|上限rpm、片道m、保持秒、往復数|移動m|理想秒|最悪秒|全体期限秒|
|---|---|---:|---:|---:|---:|
|hold|30、0.3、5、5|3.0|88.47|182.07|243|
|repeat30|30、0.8、3、3|4.8|70.46|129.26|190|
|speeds|15→30→45→60、0.8、3、各2|12.8|189.76|335.56|396|
|all|上記順に16往復、32脚|20.6|342.69|627.69|688|

[条件表と保持監視](../../tools/fullrate/multi_plan.py)から[専用コピー](../../tools/fullrate/multi_host.py)を生成する。始点静止は最初の1回。各帰着が次の始点静止を兼ね、全往復で同じODOM原点を使う。各脚の理想秒は距離/v＋v/0.25、vは車輪周速。各静止を加算。最悪は各脚に寄せ2秒、各保持に整定1.5秒と取り直し5秒、各境界に制御周期上限0.1秒を加算。起動からの期限はさらに60秒（準備・Options待ち・極性確認等）を足して切上げ。待機が長ければ途中でも期限で中止。OFF応答待ちは既存の最長2秒。従来の単発・A/C版は180秒のまま。

- 過去の再回転はゼロ指令後1.189、1.991、3.077秒。holdは5秒連続静止を観測する。075512の4脚×3局で、各局の目標輪速絶対値を駆動5 msブロックごとに積分した0.30 m地点と走行指令末尾（絶対0.05 rpm超）の直前200 msの駆動I絶対値平均を比較。254～363対200～305 rawで12組とも0.30 m時点で既に末尾以上。0.3 mを採用。短距離で減速した後のIは未測定。
- 中央MANUAL・極性一致後、R1なしの中立を1標本送り、次の中立からホストがR1を生成する。開始前は離されたOptionsを確認し、40 ms未満の押下だけ受理。以後、各条件のSession上限と正規化分母を同時に切替える。加減速0.25 m/s²、惰行0.15秒、寄せ下限0.05 m/s、係数2.5/s。寄せ時間打切りを記録し、停止・位置判定を通った帰着だけ次へ進める。折返し差50 mm、帰着水平30 mm・2°、経路偏差150 mm、方位10°・横150 mmを維持。
- 制御系の記録失効・heartbeat喪失は停止。開始後の比較系だけの欠測は従来どおり記録。起動番号変化、版混在、運転中のPEER_DIAG失効0.5秒で停止。入力更新がなくなると中央は150 msで停止処理に入る。物理的に停止するまでの時間は別途必要。

## 保持の取り直し（この試験限定、暫定）

静止は並進0.01 m/s未満、角速度絶対0.02 rad/s未満、全輪絶対3 rpm未満。到着後1.5秒までの整定中の揺れは従来どおり数えず、静止時間だけ数え直す。1.5秒以内に一度も静止しなければ中止。その後の逸脱と、始点での逸脱をホストイベントに記録し、連続静止時間をゼロから数え直す。**指令ゼロのまま待つだけで、再始動や補正動作はしない。** 以下のいずれかで全体を中止する。

|監視|中止条件|
|---|---|
|全輪の最大絶対速度|30 rpm以上がホスト2標本連続|
|連続逸脱|0.5秒超|
|同じ保持で最初に静止したODOMからのずれ|水平5 mm超または方位0.5°超。取り直しで基準を更新しない|
|車体速度|並進0.03 m/s以上|
|同じ保持内の逸脱|4回目|
|連続静止の完了期限|到着（始点は保持開始）から規定保持＋1.5＋5秒を超過|

## 配置と照合

開発PCの作業ツリー直下で生成。元のROSツリーには作業中の変更がある。生成先は空の新規名。次の転送は配備担当者が現地確認後に行う。MINIPCは既存の接続先を使用する。以下のmini PCパスは[前回記録](V3_RPM_TRIALS.md)に基づき今回未確認。

```bash
S="$HOME/Desktop/dsd-worktrees/dev1-20261220"
B="$HOME/Desktop/Differential-Swerve-Drive/firmware/build/rpm-guard-dqomjoqx"
d=multi-a-88922300
python3 -B -m tools.fullrate.multi_host "$S" "$B" "tmp/$d"
base=Desktop/Differential-Swerve-Drive/.local/firmware/tests/ros2-checkout-AvI8mJbJ
ssh "${MINIPC:?}" "mkdir '$base/$d'" && scp -r "tmp/$d/." "$MINIPC:$base/$d/"
```

mini PCで新しいbashを使用。以降同じシェルで作業する。

```bash
set -e
root="$HOME/Desktop/Differential-Swerve-Drive"
sync="$HOME/Desktop/dsd-sync-20261216"
cd "$root/.local/firmware/tests/ros2-checkout-AvI8mJbJ"
d="$PWD/multi-a-88922300"
(cd "$d" && sha256sum -c --quiet SHA256SUMS)
source /opt/ros/jazzy/setup.bash
source trace-install/setup.bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_DOMAIN_ID=93
pp="$PWD:$sync:$PYTHONPATH"
for v in hold repeat30 speeds all; do
  PYTHONPATH="$d/$v:$PWD/ros2_ws/src/dsd_ros2/test:$pp" python3 -B "$d/multi_ros_check.py"
done
```

## 現地手順

1. 動力24 Vを物理隔離し、他の指令元・ブリッジを停止。上半身の隔離と支持を確認。点検中は操作しない。

```bash
(cd "$sync" && source ros2_ws/install/setup.bash && export PYTHONPATH="$PWD:$PWD/ros2_ws/src/dsd_ros2:$PYTHONPATH" && python3 -B "$d/multi_check.py")
```

[無励磁点検](../../tools/fullrate/multi_check.py)は期待タグを今回用に固定したob_demoのcheck限定コピーで10秒観測する。中央HELLO・時刻同期と上半身参照のみ。常駐監視なしで既定APIの取得が終了1になるため、点検専用18780に tools.dsd preflight を併用。API観測秒、boot、idle、motor_en、累計始終値・増分を表示。前回bootは中央34、駆動213/117/130、測位135。変更時は現在の版・起動番号を記録し、前回累計と差し引かない。飽和・失効・再起動時の増分はnull。過去の累計だけを新規異常としない。既存FAILは読み替えず原因を確認する。SKIPは未確認。終了時のlibusbキャンセル・エラー表示は過去にもあり、終了コードと中央ポートの解放を確認する。

2. 上記に続き、無励磁のままセンサーだけを再読込確認する。点検時は配信元の停止や名前の変更で配信数0があり得る。比較3トピックはこの収録で、制御4トピックは走行用ホストの開始待ちで確認する。USBの全区間収録は復号で確認。

```bash
fuser /dev/dsd-central && echo '所有者を確認' || true
export DSD_MULTI=hold
export PYTHONPATH="$d/$DSD_MULTI:$pp"
ros2 launch "$d/multi.launch.py" execute:=false
```

3. 0.8 m往復全域と停止余裕、○と本体非常停止に手が届くことを確認。上記の選択を変える場合は DSD_MULTI と PYTHONPATH を共に設定し直す。配備SHAと起動時の実読込先・共通ソースSHAを照合する。床上走行が別途承認された場合にのみ動力を接続し、次を実行。画面のプリセットと往復数を確認して中立でOptionsを1回押す。

```bash
(cd "$d" && sha256sum -c --quiet SHA256SUMS)
ros2 launch "$d/multi.launch.py" execute:=true
```

4. 終了・中止時は静止、result.jsonのoff、中央・駆動出力無効を確認し24 Vを隔離。OFF未確認時は直ちに物理遮断。中止時はログを保存し、原因を調べる。自動再開・途中からの続行なし。戻すには専用シェルを閉じる。既存のrepeat-guard-88922300、通常install、ファームは変更しない。

## 収録後

mini PCの同じシェルで試験IDを指定。試験ディレクトリごと開発PCのGit外へコピーし、作業ツリー直下で集計する。復号済みなら最後の1コマンドだけ。複数ディレクトリを並べてもよい。

```bash
read -r -p '試験ID multi-a-... ' id
TRIAL="$root/.local/firmware/tests/$id"
f="$PWD/../fullrate-91fa9b2e"
PYTHONPATH="$f/deps:$f:$pp" python3 -m tools.fullrate.decode "$TRIAL"
```

```bash
read -r -p '開発PCの復号済み試験フォルダ ' TRIAL
uv run --no-project --with scipy --with mcap python -m tools.fullrate.multi_review "$TRIAL" > "$TRIAL/multi.json"
```

- /trial/sample は条件名・番号・条件内往復・通算往復・rpm・実R1と生成R1を保存。result.jsonは成立済みrounds、最初の停止理由、逸脱の時刻・局・ピーク・継続・ずれ・復帰秒を保持。完走OFF時だけ十字・LiDARを採点する。
- [集計](../../tools/fullrate/multi_review.py)は[既存定義](../../output/sim-review/stop-hold-20261220/README.md)を使用。発進後のゼロ指令保持で600 ms以降、直前200 msが静穏、両側新着で絶対3 rpm以上が3点連続。始点はホスト監視のみ。停止×局別に直前200 msの操舵I・駆動I・M1/M2指令、事象前200～30 msの平均と開始30 ms前からの角度差を記録。5カウント超の回転と、前後20 rpm未満・中央200 rpm超・角度差5カウント以内の単発飛びを分ける。いずれも機体変位とは区別する。
- 通常は一致ブロック間800 ms以上。中止した最後の保持は短くても停止記録とブロックがあれば打切りとして含める。停止分母は3局共通の停止、時間は最短の局の観測秒、率の分子は局イベント数。局別・条件別・全体の二項正確区間とPoisson区間は参考95%。同一励磁内の保持は独立でない。半速遅れ、寄せ打切り、帰着差、定速部の周波数ピークは脚別。欠測・不連続を無事象に換算しない。
- 中央の許可中の指令は5 msごとの32ビット、駆動のfullrate.hの件数も32ビット。0x19は次epochをOFFで予約し許可終了まで連続送出。許可は新しいcommitで更新し続ける。固定180秒制限は旧ホスト側。688秒で約137,600指令、駆動ブロックのapplied16は2周するので連続性検査後に展開する。ホスト50 Hzで約34,400入力、標本番号32ビット、転送連番は16ビット循環。075512の約379 MiB/75秒に対し12 MiB/sで約8.1 GiBを見込む。実容量・長時間キュー余裕・全局連続性は未検証。

## 既存ログと完走見込み

|試験・局|開始ms／継続ms／最大rpm|新判定の再生|
|---|---|---|
|075512-2f4c38d4 ID1|1991／29／6.58|2往復目帰着、継続。再静止待ちで旧ログ終了。ずれ0.51 mm|
|061605-c79d4f9d ID2|3077／55／15.54|帰着、継続。再静止待ちで旧ログ終了。ずれ1.05 mm|
|065121-f8eeb033 ID3|1189／11／3.98|折返し・帰着とも静止成立（整定期間内）|

10本（発進前中止を含む）で再回転3/20停止、68.08秒、打切り2停止。**新判定で中止になる走行は0本**。旧判定で完走した走行は全て静止成立のまま。旧判定で中止した061605・075512・073715（単発RPM飛び）は継続側で、その後に静止を取り直せたかはログがなく不明。初版は整定中の揺れも回数に数え、正常に完走した065940を中止扱いにしていたため、親レビューで修正した。

中止0件のため完走率は推定しない。20停止で0件でも、1停止あたりの中止率は片側95%で約14%まで否定できない。最初は短い hold から行い、実績を見て all に進む。

## 未確認と8の字

開発PCではROS型・送受信・採点を模擬した。Jazzy実行、DDS・MCAP、mini PCの依存版・点検API・パッド時刻、実際の停止応答と走行は未確認。ホスト停止時の中央試験は [multi_timeout.cpp](../../tools/fullrate/multi_timeout.cpp) をdev1の中央coreにリンク。既存単発・A/Cの180秒版には適用しない。

8の字は調査のみ。ROS planner_node の figure8・sample・chunk、mission_node、通常ブリッジの trajectory_chunk と RUN_TRAJ、中央のキュー評価は既存。現試験はDEV_HOSTのlocal_manualで、roundtripブリッジが軌道送信を許さない。必要なのは①60 rpm以内の時間再設定と実地の外周・停止余裕確認（既存試験は2 m/s）、②通常軌道経路での現地開始・極性・版・世代・中立R1・停止の統合、③時刻同期、先読み、欠落停止と追従偏差の検証、④交差部と帰着の収録・採点。直線の速度表だけの差替えでは実行できない。
