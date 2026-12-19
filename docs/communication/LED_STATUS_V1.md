# 春ロボ2027 LEDステータス表示・CAN v1

更新: 2026-11-04。ユーザー提示「LEDステータス表示仕様書 v0.3（暫定）」を優先基準とする。
以下の表示一覧・目的はユーザー仕様。具体的な時間・通信配置は今回のv1実装用設計値で、視認性の実機評価前。
本番中央への統合前の初版。ビルド・書込み・実測結果はfirmware/PROGRESS.mdとrelease manifestを参照。

## 採用する前提

- Z軸2040フレーム内のRGBテープ1本で全体状態を通知。通常は電池バー、異常/処理/イベントで切替。
- 既存のコンタクタ上流の専用ヒューズ付きLED分岐を維持し、非常停止後も基板・テープへ給電する。配線変更要求ではない。
- 非常停止は赤2連点滅、通信断は橙の奇数/偶数区画交互点灯（2026-11-04ユーザー実機確認後の変更指定）。v0.3の両端→中央をこの追加指定で置き換える。旧LED要件書の「装飾専用」「ESTOP/timeoutで消灯」も置き換える。安全停止機構と独立表示は維持。
- STM32F303K8、Teensy CAN2側Classic CAN 1Mbps、標準11bit、node=6。FDは使用しない。
- 現物は24V WS2811系600mm、RGB順は実機確認済み。630灯/mは制御区画数ではない。dev.2の暫定9区画では末端未点灯とのユーザー報告により、dev.3では点灯対象を暫定12区画へ拡張。
- 波形はPA6 TIM3/DMA、PA7 HIGHでbuffer許可。40fps。ローカル描画し、CANで画素列を配信しない。
- Rev.Aは電圧ADC省略。残量と電池警告の判断は中央が担当。未測定値を正常値で補わない。

## 状態選択

継続状態と一時イベントを分離。P0→P1→P2→P3→通常の順で選ぶ。
同順位は以下の左側を優先し、時間交替はしない。下位状態も保持し、上位解除後に再評価する。

| 順位 | 順序 |
|---|---|
| P0 | 非常停止 |
| P1 | 重大エラー → 電池危険 |
| P2 | 通信途絶 → 一般警告 → 電池低下 |
| P3 | ファーム更新 → 校正中 → 原点復帰未完了 |
| P4 | 起動 → 自動動作 → 通常バー |

P5演出は通常バー/自動動作に対する一時的な上書きとして扱う。P4が存在するため永久にP5を表示できない解釈は採用しない。
起動中・P0〜P3ではイベントを破棄。イベントキューなし、割込後の再生なし。
イベント同士は校正失敗→校正完了→操作可能→勝利→得点→カゴ→ボールの順。同順位以下の新イベントは捨てる。
新しいイベント番号のみ一回受理。同じ番号の再送で演出を再開始しない。終了時は最新の継続状態へ戻る。
校正失敗は短い演出とは別に中央が一般警告/重大エラーへ反映する。異常の原因解除判定をLED側へ移さない。

## 表示一覧・v1時間

| ID | 種別 | 内容 | 初期時間 |
|---|---|---|---|
| 00 | 状態 | 緑の残量バー | 継続 |
| 01 | イベント | シアン全体 | 500ms |
| 02 | 状態 | 紫の往復光点 | 往復2s |
| 03 | 状態 | 青が下→上へ順次点灯 | 1.5sで反復 |
| 04 | 状態 | 白い校正光点 | 往復3s |
| 05 | イベント | 緑全体1回 | 250ms |
| 06 | イベント | 黄3連点滅 | ON150/OFF150ms×3 |
| 07 | 状態 | 橙の残量バー脈動 | 2s、25〜100% |
| 08 | 状態 | 赤の残量バー高速点滅 | ON150/OFF150ms |
| 09 | 状態 | 黄のゆっくり点滅 | ON500/OFF500ms |
| 10 | 状態 | 黄/赤交互 | 各250ms |
| 11 | 状態 | 橙の奇数/偶数区画交互点灯 | 各500ms、1sで一巡 |
| 12 | 状態 | 赤2連点滅 | ON100/OFF100/ON100/OFF700ms |
| 13 | 状態 | 青い進捗バー、unknownなら流光 | 流光1s |
| 14 | イベント | 高速虹＋明暗ストロボ | 5s、明暗2Hz、全白フラッシュなし |
| 15 | 状態 | 白い呼吸 | 3s |
| 16 | イベント | 緑の下→上流光 | 600ms |
| 17 | イベント | シアン2回 | ON150/OFF150ms×2 |
| 18 | イベント | 虹 | 1.5s |

色はR/G/B各0〜255の比率で定義し、最終出力はRGB合計64以下に比例縮小する初期profile。
緑=(0,255,0)、シアン=(0,255,255)、紫=(160,0,255)、青=(0,0,255)、白=(255,255,255)、黄=(255,180,0)、橙=(255,64,0)、赤=(255,0,0)。
この上限とストロボ設定は調整可能な初期値で、最大電流/熱/視認性の合格値ではない。
論理index0=下、N-1=上。取付方向はprofileで反転。送信64区画中、N以降は消灯。
v1のN=12は仮のため全長と移動範囲の一致は実機確認が必要。64区画分の波形送信数は維持し、12区画以降は消灯。

2026-11-04 dev.3目視確認: ユーザーが末端まで点灯したことを確認し、12区画をこの600mmテープの運用設定として採用。物理区画総数の厳密な計数とは区別する。

校正対象detail: 0=ステア（全長往復）、1=Z（下行）、2=R（上行）、3=θ（中央範囲往復）、4=IMU（複数光点）、5=一括（連続複数光点）。
校正完了/失敗は対象別にID05/06。詳細進捗・原因はGUI等へ。

## 電池・更新の意味

残量0〜100%、255=unknown。電圧→残量の実測テーブル、低下/危険閾値、ヒステリシス、電圧フィルタは中央側の別設定。v1へ仮電圧閾値を埋め込まない。
6S×2並列の共通バス値から個々の電池を識別しない。電圧換算を正確なSOCと呼ばない。
通常バーは四捨五入N×残量/100。低下/危険時は0%でも最低1区画を表示し警告を消さない。
残量unknownの通常表示は暗い白の中央1区画（点滅なし）。警告中unknownは全長の該当警告。0%と欠測を区別する。
更新表示は他ノードの更新に使える。LED自身のSWD書込み中の動的表示は保証しない。
勝利は中央が安全状態を確認した新しいイベントのみ送る。v1のCANableは視覚確認用の試験送信元である。

## v1 CAN試験契約（led-bench/1）

本番のcentral/node boot_id・control_epoch付きhandshakeとは別。診断ID 0x6E4〜6E6を転用しない。
全フレームDLC8、little endian。送信元は中央またはCANableの一方だけ。周期STATE=20Hz、STATUS=10Hz、描画40Hz。

| ID | 方向 | byte配置 |
|---|---|---|
| 0x626 OPEN | host→LED | 0..3 host_nonce u32（非0）、4=1、5..7=0 |
| 0x696 CHALLENGE | LED→host | 0..3 host_nonce、4..7 challenge u32 |
| 0x636 BIND | host→LED | 0..3 host_nonce、4..7 challenge |
| 0x606 STATE | host→LED | 0..1 session u16、2..3 sequence u16、4..5 flags u16、6=battery、7=detail |
| 0x616 EVENT | host→LED | 0..1 session、2..3 event_sequence u16、4=表示ID、5..7=0 |
| 0x686 STATUS | LED→host | 0=1、1=active表示ID、2..3 session、4..5 last_state_sequence、6=link flags、7=reject count（飽和） |
| 0x6A6 IDENT | LED→host | 0..3 build_tag u32、4=major、5=minor、6=patch、7=profile revision |

flags: bit0 ESTOP、1 MAJOR_ERROR、2 BATTERY_CRITICAL、3 COMM_LOST（中央が検出した他リンク断）、4 WARNING、5 BATTERY_LOW、6 UPDATING、7 CALIBRATING、8 UNHOMED、9 BOOTING、10 AUTO。bit11 MOTOR_POWER_OFF（中央のコンタクタOFF指令、主接点の実測ではない。LED dev.4以降）、bit12〜15予約0。
detailはCALIBRATING時0〜5、UPDATING時0〜100/255、不使用時0。両方立つ場合UPDATINGの解釈を優先。
link flags: bit0 STATE_FRESH、1 ESTOP_LATCHED、2 LOCAL_TIMEOUT、3 SESSION_BOUND。sessionはhost_nonce下位16bit（0禁止）。
OPENはsessionがboundの間は拒否。challengeは局所cycle/timeに基づき発行し200msで失効、BIND完全一致で一度だけ使用。session確立だけでは通常表示へ戻らず新STATEが必要。
STATE/EVENTのsequenceはそれぞれ1から開始し65535まで単調増加、巻戻り/重複を拒否。尽きたらSTATE送信を止め再接続。重複やEVENT、OPEN、BINDはSTATE期限を延長しない。
新STATEから500ms以上経過したらsession失効、イベント破棄、ローカル通信断へ。復旧は新OPEN/BIND/STATE。古いSTATEだけでは戻らない。
非常停止を受けた後の通信断では赤2連点滅を保持。解除は接続確立後の新STATEでESTOP=0を明示したときだけ。LEDの解除は駆動の再始動許可ではない。
起動は青、最初の有効STATEが無ければ2sで通信断。通常状態を推測しない。
STATEのESTOPは次の描画更新で反映。周期受信で位相を毎回リセットしない。STATUS/IDENTは接続中のみ送信し、CAN自動再送なし。

このbench handshakeは永続boot識別を持たず、再起動を跨ぐchallenge/sessionの非再利用を保証しない。第三者送信の認証もない。
そのため本番通信v2適合を宣言しない。統合時に64bit boot_idと接続世代を含む共通方式へ移行し、別protocol major/IDを割り当てる。

## ファーム管理と確認

- 初版呼称v1、FW=0.1.0-dev.3（dev.2の奇数/偶数交互を維持し点灯対象9→12区画、profile revision=2）、purpose=bench、role=led、protocol=led-bench/1。基板製造版は現物確認までunknown。
- 既存led_diag/tape_test/can_testターゲットは保存。新led_status_f303ターゲットを使う。
- release manifestにソースsnapshot・dirty状態・build tag・設定hash・ELF/HEX/BIN/MAPのhash・検証範囲を保存。
- 個体、接続先、旧Flash、書込み/読戻しログは.local/firmwareへ分離。公開資料へ個体識別情報を追加しない。
- host: 優先度、重複/逆行/不正値、timeout境界、ESTOP保持、イベント破棄、画素上限、全ID描画を確認。
- 実機: ID/容量→旧Flash退避→build→write/verify→実行marker/build tag→CANable状態/イベント/途絶/再接続を確認。
- 目視、温度、電流、長時間、中央/非常停止実入力との統合は別の確認項目。CAN応答だけで光の見え方まで合格にしない。

クロック/レジスタ照合資料: [ST公式F303x8 CMSIS定義](https://github.com/STMicroelectronics/cmsis-device-f3/blob/master/Include/stm32f303x8.h)。HSE PLL×8、APB1 /2、CAN BTRの各bit位置を照合。実波形のオシロ確認は別途。

## 2026-11-04 書込みと目視記録

- dev.1: SWD write/verify、SRAM実行/build tag一致、CANableで19表示状態・重複拒否・ESTOP保持・通信復帰を確認。試験中のCANable errorFrames=0。
- dev.2: LED_11を奇数/偶数区画交互に変更してwrite/verify、SRAM実行/build tag=5ca4715fを確認。ユーザーが目視でこちらを採用。
- ユーザー報告: この交互点灯で約0.04A。計器/測定点/供給電圧は未記録。全白や他表示の最大消費電流とは区別。
- 保存先: `output/firmware/releases/led-v1-0.1.0-dev.1/` と `led-v1-0.1.0-dev.2/`。前版を上書きしない。
- hostテストは途中版PASS。最終の起動timeout周回ラッチ・交互区画の追加テストはWindowsアプリケーション制御によるnative exeブロックで未実行。ARMビルドと実機試験は別記録。

## 2026-11-06 mini PCからの応答確認

ユーザーが接続先をCAN2と訂正。中央monitor dev.6（出力禁止）のClassic CAN2からOPEN→nonce一致CHALLENGEを2回確認。BIND/STATE/EVENTは送らず表示を変えていない。LED自身の追加書込みなし、build識別と目視/長時間検証は今回未実施。証拠はfirmware/PROGRESS.md。

2026-11-06追加: ユーザー依頼で中央monitor dev.7からESTOP表示を送信し、STATUSのactive12/session/sequence/ESTOP latch一致を確認。通信途絶後も赤2連点滅を保持する仕様。目視確認は未報告、物理非常停止入力との連携は未実装。モーター出力許可なし。

2026-11-06物理入力連携: 中央dev.8/9でTeensy pin3のループ開放を自動検出し、CAN2へESTOP STATEを継続送信。解除のみではLED ESTOP latchを解除せず、明示コイル開始受理時に解除する。ユーザー押下とactive12応答・目視報告を確認。USB監視faultが先にコイル許可を落としたため、励磁中の非常停止遮断試験は未完了（firmware/PROGRESS.md参照）。

2026-11-06追加ユーザー指定: 物理非常停止だけでなく、中央Teensyがコンタクタ許可をOFFにした場合も同じID12の赤2連点滅を表示・保持する。dev.12で10秒試験期限→GPIO2 OFF→active12を確認。停止原因の詳細は中央ログで区別する。

2026-11-07ユーザー指定で11/06のOFF指令時赤表示を変更: コンタクタON指令中は通常表示、OFF指令中はID15白い呼吸。非常停止はID12赤2連点滅を優先し、解除だけでラッチを解除せず明示的な再アームで戻す。MOTOR_POWER_OFFはP3以下・P4より上、重大エラー/通信断等は引き続き優先。旧LED dev.3はbit11を拒否するため中央とLEDを組で更新する。電池残量unknownは255を維持する。

## 2026-11-22 中央V2のセンサーCAN統合

6 m直動治具の構成では、STM32G474中央V2のJ401（FDCAN3、Classic CAN 1 Mbps）に
F405とLED node 6を接続する。中央V2はOPEN/BINDと最大50 ms周期のSTATEを管理し、
USBのODOM購読を終了してもLED表示を継続する。中央のUSB状態に
`led_fresh` と `led_display` を追加し、応答失効時の表示IDは255とする。
非常停止入力を検出すると赤2連点滅をラッチする。RC版では非常停止ループ正常かつ
明示的な再アームで解除する。出力無効版では中央の再起動後にループ状態を読み直す。

中央ファームのソースは `codex/central-v2-monitor` にある。
`CENTRAL_V2_USB_MONITOR=ON`、`CENTRAL_V2_LED_INDICATOR=ON`、
`CENTRAL_V2_RC_BENCH=OFF` で出力無効の記録版をビルドする。
LED dev.3互換を選ぶ場合は `CENTRAL_V2_LED_POWER_OFF=OFF` とする。
LED dev.4以降を照合できた場合に限り、この設定をONにしてコンタクタOFF指令を白い呼吸へ反映できる。

出力無効版の実機でLEDの `led_fresh=1`・表示ID 0とF405の同時受信を確認。
表示ID 0は通常表示で、電池残量unknown時は暗い白の中央1区画。
目視、非常停止表示、通信断表示、RC版の動作は今後の確認項目。

### 自動直進試験中の表示

対応する中央V2 RC保持版はUSBで `led_auto_capable=1` を通知する。自動直進ランナーの
開始時、対応版に `power-hold-auto` を送り、従来の励磁条件を満たし、軌道中継が
150 ms以内に更新されている間はAUTO bitで紫の往復光点（ID02）にする。停止または
中継失効でAUTOを解除する。非常停止と通信断の優先順位は従来のLED仕様に従う。
待機時は既存の表示に戻る。旧中央版では、従来の励磁コマンドと待機表示を使用する。


2026-11-22追記。対応版は `led_test_result_capable=1` を通知する。正常終了または
操作者による中止で `test-end` を送り、待機表示へ戻す。試験中のガード停止や
実行エラーは `test-fault` を送り、励磁を落として黄色のゆっくりした点滅（ID09）をラッチする。
自動試験中のUSB切断や励磁ウォッチドッグ失効でも、中央が異常表示を保持する。
黄色は次の自動試験のアームが受理されたとき、または中央の再起動時に解除する。
駆動24 V OFFの実機でID00からID09への切替と、USB試験終了後の保持を確認した。

## 2026-12-13 J401のCAN保守

LED dev5（79f7e366）ではprofile 2、表示条件、テープの12区画を維持し、保守用に0x6B6と0x6D6を追加。通常表示への復帰は0x6A6と0x686で確認する。[手順](../../firmware/docs/CLASSIC_CAN_MAINTENANCE.md)

2026-12-13。LED dev6（936c9801）はCAN自己更新時に[WAV1](../../firmware/docs/CAN_UPDATE_WAVE.md)を選べる。動作中は基板3灯を往復点灯し、テープのDMAと出力バッファを停止する。通常時のprofile 2と優先順位は維持する。

## 2026-12-13 機体のテープをCAN更新の共通表示にする

中央V2（8506565f）はJ301の駆動ID1〜3、J401のODOMとLEDのUPD1要求を送信キューに入れた時点で、既存STATEのUPDATINGを立てる。USBの購読開始やIDENTの読取りだけでは点けない。実際の更新経路のINFO(0)は照会だけでも表示できる。常駐ローダーやアプリとは別に、中央が表示専用の対象・セッション・送信位置を保持する。通信ID、操作許可、警報の優先順位は変えない。

- 準備・Flash検証中はdetail=255で青い流光。連続したDATAの送信量から割合を求め、下から上へ12区画の青バー。最初の区画が見えるよう送信開始時は最低5%とする。同一DATAの再送は二重加算しない。満タンは最後のデータを中継した状態で、書込み成功はCRCと再起動後の応答で判定する。
- RUN!、中継終了、動力ON、非常停止入力で更新表示を解除。最終対象フレームから通常1200 ms、DONE後は6500 msで失効。別途、USBの保守リースが失効した場合も解除。LEDの500 ms通信監視とP0〜P2の優先順位を維持する。
- LED dev7（cbd9aac1）はWAV1での自己更新時も確立済みのsession・sequenceを引継ぎ、0x606を読み0x686を送る。更新中の表示はID13と上位警報に限定。表示リンクの失効時は古い番号で復帰させず、再起動後に再接続する。CCM動作中の電池警告は全長の警告色を使用する。受信断よりも直前の非常停止ラッチを優先する。正常起動のローダー窓・旧ローダーでの復旧・中央自体のUSB DFU中は動的な更新表示の対象外。
- LED基板の3灯は別に往復点灯する。駆動とODOMは既存版のままでもテープに表示できる。[実測と操作](../../firmware/docs/CAN_UPDATE_WAVE.md)

## 2026-12-19　LED dev8.2 のクリスマス表示

中央V3とLED F303の間では従来のSTATEをそのまま使い、テーマを別送する。dev4以降はSTATEのbit 11が動力OFF（接点の実測値ではない）、bit 12〜15は予約0。以下は上記初版からの追加分。

| ID | 方向 | データ（標準ID、DLC8、リトルエンディアン） |
|---|---|---|
| 0x646 THEME | 中央→LED | session u16、独立したsequence u16（1〜65535）、theme u8（0 通常、1 クリスマス）、末尾3バイトは0 |
| 0x686 STATUS | LED→中央 | byte 6のbit 4はテーマ1の有効期間中に1。active表示IDはそのまま。受理の通知であり実際の発光の計測ではない。 |

- 初期値は通常。結合済みで有効なSTATEがあるときだけ同じsessionの新しいTHEMEを受ける。再送や逆行、不正値、予約ビットでは期限を延長しない。THEMEはSTATEの期限を延長しない。テーマ0、最終THEMEから1秒、STATEの失効（500 ms）、再結合で通常に戻る。
- 表示ID 0の残量不明の白1点と、ID 15の動力OFF単独の白呼吸に限り、2区画ずつの赤緑を512 msごとに1区画流し、各区画を約2秒ごとに128 ms白く光らせる。12区画、RGB合計上限64。既知の残量バー、原点未完了、非常停止、故障、通信断、警告、更新、校正、起動、自動走行、イベントは元の描画を維持する。
- 受信設定は[ST RM0316 p.1030](https://www.st.com/resource/en/reference_manual/rm0316-stm32f303xbcde-stm32f303x68-stm32f328x8-stm32f358xc-stm32f398xe-advanced-armbased-mcus-stmicroelectronics.pdf#page=1030)に従う。アプリだけbank 1を32 bitのIDリストにし、0x6B6と0x646を完全一致で許可する。bank 0は0x606、0x616、0x626、0x636用のまま。旧候補 `f09bb930` は0x646が届かないため撤回し、`a61706eb` を使う。
