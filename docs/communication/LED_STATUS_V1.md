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

### 中央V2の電圧連動とUSB読取り（2026-12-07）

`CENTRAL_V2_BATTERY=ON` の中央G474は、J511 / I2C3 / `0x45` と J512 / I2C4 / `0x41` から約200 ms周期で電圧・電流を読む。INA228とINA238を識別し、VSHUNTをMatek公称200 µΩで換算する。センサーに送るデータは読取り用ポインタ。各サンプルの設定が整合し、連続変換中のときに測定値を採用する。

中央は各入力の電圧を係数1/4で平滑化し、有効な正電圧が複数あるときは低い方を表示に使う。6Sの暫定表示範囲は20.0 Vで0%、25.2 Vで100%の線形換算。両端は中央のCMake設定 `CENTRAL_V2_BATTERY_LED_EMPTY_MV` / `CENTRAL_V2_BATTERY_LED_FULL_MV` で変更できる。有効な正電圧が無いときはCANに255を送る。残容量推定や低電圧遮断のしきい値には使わない。既存の非常停止、異常、AUTOなどの表示優先順位はLEDノードの仕様に従う。中央とLEDはmini PCを介さず動作する。

両入力は6S LiPo。低い方の有効な正電圧を約200 msごとに判定する。警告側の継続時間は2秒、復帰はしきい値＋0.3 V。判定には直近に成功した未平滑の測定値を最大1秒使い、短いI²C再試行中も警告を維持する。

| 警告 | 発報 | 解除 | LED |
|---|---|---|---|
| 交換目安 | 21.6 V以下が2秒 | 21.9 V以上 | 黄のゆっくり点滅、ID09 |
| 停止して点検 | 21.0 V以下が2秒 | 21.3 V以上 | 赤の高速点滅、ID08 |

赤を黄より優先する。黄では既存LEDファームのID09を選ぶため、STATEにBATTERY_LOWとWARNINGを設定する。赤ではBATTERY_CRITICALを設定する。非常停止は既存の赤2連点滅（ID12）。正電圧の有効入力が無いときは警告レベルも欠測扱いとする。

中央のUSB CDCへASCIIの `battery\n` を送ると、`battery_v: 1` のJSONを1行返す。通常のmonitor行と共存するため、受信側は `battery_v` で識別する。

| JSONフィールド | 意味 |
|---|---|
| `ms` | 中央起動時からのミリ秒。32bitで周回 |
| `battery[].port`, `address`, `die` | 基板コネクタ、10進7bit I²Cアドレス、16進のデバイスID文字列 |
| `voltage_mv`, `current_ma` | 最新の実測電圧mV、符号付き電流mA。無効時はnull |
| `valid`, `status`, `age_ms` | 有効性、失敗理由、最終成功からの経過時間。成功歴がなければageはnull |
| `samples`, `errors`, `consecutive_errors` | 起動後の成功数、失敗数、連続失敗数 |
| `led_voltage_pct` | 中央が送る電圧ベースのバー値（0〜100）。欠測はnull |
| `voltage_warning` | `normal` / `low` / `critical`。判定できる入力がないときはnull |

I²C応答無し、バス異常、タイムアウト、未対応IC、ADC設定の不整合は個別ステータスとして取得できる。最後の読取りから1秒以上経過した値は無効。測定の鮮度はレジスタ読取り時刻を基準とする。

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

flags: bit0 ESTOP、1 MAJOR_ERROR、2 BATTERY_CRITICAL、3 COMM_LOST（中央が検出した他リンク断）、4 WARNING、5 BATTERY_LOW、6 UPDATING、7 CALIBRATING、8 UNHOMED、9 BOOTING、10 AUTO。bit11〜15予約0。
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
