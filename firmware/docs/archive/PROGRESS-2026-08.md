# Firmware progress アーカイブ（2026-08）

## ESP32 Bluetooth→NUCLEO UART ベンチ送信機(2026-08-02)

- MCP2551中央CANベンチ経路を撤去し、ESP32↔NUCLEOを3.3V UART 115200bpsへ変更。
  固定長14byte、sync/type/sequence、steer mdeg、wheel rpm×1000、enable、CRC8を送受信する。
- ESP GPIO17/TX→NUCLEO PC5/USART1_RX（D0/CN10-6）、NUCLEO
  PA9/USART1_TX（CN10-21）→ESP GPIO22/RX、GND共通。
- NUCLEO側はUSART1 FIFOとoverrun自動復帰を実装。指令timeoutを1000ms→200msへ短縮。
- 初期実動では左スティックを操舵角/車輪速度へ変換し、R1をデッドマン、OPTIONSを
  arm切替とした。後に操作性改善のため、左スティックX=操舵（0°基準±90°、実機確認で
  左右符号を反転）、右スティックY=正逆スロットルへ分離した。速度上限は起動時500rpm、
  十字キー上下で250rpm刻み（250〜1300rpm）に変更でき、変更時は短く振動する。
- Bluepad32 Arduino framework 4.1.0（package表示4.0.2）でPlatformIOビルド成功。
- Ubuntuの`brltty-udev`を停止してCH341を再ロードし、ESP32-D0WD-V3へ安全ロック版を
  書き込み・verify・再起動まで成功。
- UART双方向通信成立。NUCLEOで`tgt=1`、`fdbk=1`、ESPでSTATUS 50frame/s受信を確認。
- DualSenseをBluepad32で認識（VID 054c/PID 0ce6）。AMT現在位置raw約3258を0°として
  Flash保存し、電源再投入後の永続化を確認。
- 車輪浮上状態でOPTIONS arm + R1デッドマンを実動確認。約15rpm指令に対し実測
  約14.6rpm、操舵角も目標付近へ追従し、制御挙動は良好。
- 角度乖離停止後にR1保持で再enableを繰り返す問題を修正。センサ/C620 timeout、過温、
  角度乖離、B1停止後はenable=0指令を受けるまで再armしないラッチを追加した。
- ESP側も操舵目標を現在角±90°へ制限。ESP/NUCLEOとも再ビルド・実機書き込み成功。
  現在は浮上試験用として`DSD_MOTOR_ENABLE_ALLOWED=1`。
- 次: 分離した左右操舵・右前後スロットルの符号と操作感を確認し、必要なら軸反転・
  上限値を調整する。

## AMT原点再校正(2026-08-04)

- ユーザー指定位置で`BENCH_SAVE_CURRENT_ZERO_ON_BOOT=1`のワンショット版を実行し、
  AMT raw=331をFlashへ保存。`save=1`、sequence=3、CRC errorなしを確認。
- マクロを0へ戻した通常版を再ビルド・書き込み。再起動後も`zero=331`を保持し、
  現在角は359.824°（0°に対して-0.176°）付近で安定。
- NUCLEOのST-Link仮想ドライブ容量（32KB）に対してHEXが32755byteで収まらなかったため、
  約11KBの`differential_swerve_firmware.bin`をドラッグ&ドロップ相当で書き込んだ。

## ESPラジコン同期ログ・LittleFS記録(2026-08-07)

- ESP32へ20Hz同期TELを追加し、steer/wheelのtarget/actual/error、enable/unit_active、
  UART bad/gap/txFailを1行へ格納。PythonでCSV取得・定常/過渡分離・停止時間・通信品質・
  グラフを自動解析できるようにした。
- 浮上90秒ログ（1801sample）: UART error/gap/txFail=0、定常steer誤差p95=0.439°、
  max=1.170°、定常wheel誤差p95=13.059rpm（相対1.086%）。定常制御は良好。
- 急な左右切返しではESPの直接角度指令により最大90°errorへ到達。次はESPベンチ送信側の
  steer rate/profile整形を検討する（最終構成では中央Teensyの責務）。
- R1解除から30rpm以下はmedian 75ms、max 750ms。maxは解除直前約235rpmのimmediate
  disable後の惰性。通常停止の閉ループ減速と緊急disableは分離して評価する。
- USB拘束をなくすためESP内蔵LittleFSへ20Hz CSVを保存。十字左で開始/停止し、USB再接続後は
  PCから`D`を送って自動dumpする。録画中はUSB TELを止める。
- `capture_radio_telemetry.py`、`analyze_radio_telemetry.py`、`download_offline_log.py`、
  `TELEMETRY.md`を追加。
- PC USBなし録画→USB再接続→自動dump→解析の実機end-to-end試験を完了。
  96.09秒/1920sample、UART bad/gap/txFail=0、定常steer誤差p95=0.264°・max=0.527°、
  定常wheel相対誤差p95=2.928%、R1停止median=25ms・max=350ms。この記録も浮上・無負荷。
- 続けて最新の内蔵ログ79.08秒/1581sampleを回収。UART bad/gap/txFail=0、定常steer誤差
  p95=0.364°・max=0.777°、定常wheel絶対誤差p95=24.129rpm（相対p95=5.539%）、
  R1停止median=75ms・max=1.300s。単輪の定常操舵と通信は3輪試験へ進める水準と判断した。
- 次は3輪を浮上状態で組み、各輪の回転方向・ステア原点・車体指令への対応を確認する。
  成立後、250〜500rpm上限から接地試験へ進み、3輪同時動作時の電源・通信・停止ログを採る。

