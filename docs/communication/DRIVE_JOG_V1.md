# 駆動単体の有限パルス試験

2026-11-04 / FW 0.1.0-dev.1 / purpose=bench / drive-jog/1。
ユーザーの「動作まで」指定による、支持・浮かせた単体の符号/初動確認。
本番PREPARE/permission/軌道/中央電源制御とは別の試験。通常運転には使用しない。
初版監視イメージと原点保存領域を維持し、この版に原点保存要求は設けない。

中央CANはFD1M/2M/BRS。既存JG1購読/BOOT/INFOとv2 STATE/DIAGを使用。
STATE bit0はこの試験のパルス出力中のみ1、central_boot/epochは0。
本番受信側でこれを本番RUNとして扱わない。wheel/steer速度は未算出invalid。
DIAGのmode電流は実際に最後にqueueしたC620指令値。物理電流はfeedbackで別表示。

| ID（unit1〜3） | 要求/応答 |
|---|---|
| 0x670+id | FD16byte START: node_boot u64、直近JG1 host_sequence u32、signed current i16、mode u8、duration/10ms u8、全LE |
| 0x680+id | 停止ラッチ。標準data frame、任意合法長、Classic/FD。0x010も同じ停止優先 |
| 0x690+id | FD16byte結果: boot u64、受理sequence u32、reason u8、used u8、mode u8、active u8 |

mode1は(motor1,motor2)=(I,-I)のwheel差動、mode2は(I,I)のsteer共通。
符号はこの実機で観測する。currentはC620 raw単位、絶対値1000上限、時間10〜300ms。
1起動1回、受理前に消費。重複/古いboot/seq不一致/長さ/範囲違反を拒否。
購読は増加sequenceだけで150ms更新、重複再送は延長しない。
開始時にAMT正常・CRC付き校正・両C620 fresh20ms未満/60℃未満・静止rotor±19rpm以内を要求。
動作中はAMT10ms、C62020ms、購読150ms、両bus-off/TX error/FIFO lostを監視。
rotor絶対760rpm以上、開始角から114count（約10度）、周期遅れ5ms超でも停止ラッチ。
時間終了・異常・停止でpending非ゼロを取消し、両motor0を1kHz送信。3/4番も0。
停止後の再購読/再要求で再出力しない。再試験は明示resetと新boot照合が必要。

IWDGをLSI/4・reload799（公称約100ms）に設定。ループでSysTick進行時だけreload。
CPU/時計停止時はresetして新boot/出力禁止へ。LSIばらつきと物理停止時間は未測定。
bus断やMCU停止時のゼロ配送/物理静止を保証するものではなく、非常停止は既存ハード回路。
接触器の操作や他基板への指令は行わない。

reason: 0idle/1active/2時間終了/3link/4sensor/5speed/6angle/7STOP/8bus/9周期。
MCU起動自己testは有限時間/重複/上限/時計wrap/故障ラッチを共通coreで検証。
実機試験は監視→小電流wheel→小電流steer。記録はmanifest/deployment/ログへ分ける。
