# CAN3複数駆動ノードの欠落と再送設定の修正

2026-11-05。駆動FW0.3.0-dev.3/build189f01a4、中央monitor0.1.0-dev.4/build28efc1a1。
出力禁止状態での通信検証。モーター動作/本番運転sessionの検証とは別。

## 原因と修正

G474の共有FDCAN1へ、単体bench用のCCCR.DAR=1（自動再送禁止）が適用されていた。
CANの正常な仲裁に負けても再送されず、送信queueへ入れたSTATEの連番だけが進み、線上へ出ないフレームが生じた。
低いIDのunit1は欠落0、unit2/3は周期的な欠落・最大391ms以上の受信間隔となった。

[ST RM0440のFDCAN/DAR仕様](https://www.st.com/resource/en/reference_manual/dm00355726.pdf)では、仲裁負け/送信エラー後の再送とDARによる禁止を定義する。
仲裁負け自体は通常のCAN動作なので、ECRの瞬時値0だけではこの設定誤りを検出できない。

- `DRIVE_CLOSED_BENCH`専用で中央向けFDCAN1のDARを解除。C620用FDCAN2のbench DAR=1は維持。
- 実機CCCRは旧FDCAN1=0x340→修正後0x300、C620側は0x40を確認。
- STATE/IDENT/DIAGが3枠のTX FIFOへ重なると、後続INFO/bootがqueueへ入らないこともあった。
  INFO送信に成功した時だけ周期/交互状態を進め、満杯なら次tickで再試行する。
- 操舵/速度制御・プロファイル・設定の12ファイルは旧版とhash一致。監視期限・電流上限・開始条件を緩めていない。

## 切分

- ユーザー実測CANH–CANL=61Ω。約60Ωの終端抵抗値と一致。終端不足/過多を原因とする根拠は得られなかった。
- CANableとTeensyの同時受信では、長い欠落区間が共通。例: unit2の生成78frame区間を双方とも2件しか受信せず、unit3の生成88frame区間を双方とも1件しか受信しなかった。
- CANable側はUSB/ASCII転送等による追加欠落もあり、単独の完全な基準器とはしなかった。
- CANable公式FDファームは標準SLCAN `L`を受け付けず、silentは`M1`＋`O`。最初のL方式で受信0だった試行は比較証拠から除外。
- 原点保存時は主に1対象と通信し、3台同時周期送信ほど仲裁しない。原点保存の成功と、今回の複数台での再送設定不具合は両立する。

## 検証結果

| 条件 | 結果 |
|---|---|
| 旧版3台、独立2受信器で15秒比較 | Teensyはunit1欠落0、unit2=170、unit3=174 |
| ID3だけ再送修正版dev.2、20秒 | ID3約4000件/欠落0、旧ID2には欠落が残る |
| ID3のINFO retry修正dev.3、20秒 | ID3欠落0、build tag受信。旧ID2の欠落継続 |
| ID2/3修正、10秒 | 駆動3stream欠落0、最大受信間隔各6ms |
| ID1/2/3をdev.3に統一、最終約1分 | 駆動STATE合計35,248件、3台とも欠落/失効/拒否0。ODOM pose欠落/組立error0 |
| USB protocol同時試験 | 13群PASS。不正JSON/部分行/型/範囲/旧token/再送/150ms期限/開始拒否等 |

最終計数: ID1=11,750、ID2=11,754、ID3=11,744。中央USB出力drop/overrun/TX失敗0、自己test0、motor_en0。
hostログは50Hz状態snapshotであり、受信総数すべてのCAN payloadを保存したものではない。
最大foreground受信時刻間隔はID1=35ms、ID2/3=6ms。専用制御周期/IRQ時刻に基づく本番30ms監視の検証は別途。
ODOMは今回ユーザー指定のCAN2 Classic1Mbps、駆動はCAN3 FD1M/2M/BRS。本番設計のODOM CAN1とは区別する。

## 保存と残件

3枚とも書込み前の全Flashを退避し、HEX/BIN読戻し一致、boot/calibration page保持、原点CRC/sequenceを確認。
各MCU selftest/fault0、active0/current1=0/current2=0。回転指令は出していない。
Teensyは出力禁止monitorのままであり、mini PC DualSense本番操作/電源許可/駆動v2 sessionの接続は次工程。

個体/生ログは`.local/firmware/tests/drive-can-retry-2026-11-05/`、旧試行は`.local/firmware/tests/central-usb-monitor-2026-11-04/`。
成果物は`output/firmware/releases/drive-closed-0.3.0-dev.3/`。旧候補と失敗ログを保持し、全試行PASSにはしていない。
