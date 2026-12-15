# J601 サーボ単体試験

2026-12-15。上半身F405の[CAN更新](UPPER_CAN_MAINTENANCE.md)で一時的に導入する無負荷試験アプリ。グリッパーのリンクを外したDS3225 180°版を対象とする。R・Z・θの運転、グリッパーの端点探索、物を挟む動作には使用しない。

## 給電と開始条件

- 機体の動力コンタクタ、独立したモーター電源、ファンをOFFにする。θの不具合と機体側の電流異常の調査は別に行う。上半身の5 VはJ101からJ601へ直接分岐し、中央OFFでもサーボに電源が入る。中央の接点を開くだけではサーボを遮断できない。すぐに5 Vを切れる状態で行う。
- J601は1 GND、2 共通5 V、3 PWM。初版の部品表はR602（100 Ω）未実装。今回の実機は実装済みとの現地確認。抵抗の変更や短絡は行わない。[配線と給電](../../hardware/upper-body-board/README.md)
- [DS3225のメーカー仕様](https://www.dsservo.com/d_file/DS3225%20datasheet.pdf#page=2)は中立1500 µs、5 V時の拘束電流1.9 A。リンクを外し、軸やホーンに触れない。最初の中立移動は初期角度に依存する。無信号はトルクOFFや開放を保証しない。
- 中央のUSBを占有する操縦・監視プログラムを終了。中央のidle・motor_en=0・非常停止入力とUSBの状態を照合し、J401の受信がないことを確認。ホストは中央へコマンドを送らない。電源の現物確認は別途必要。

## 方式

F405は上半身J301からの要求だけで動作する。起動時PA8は入力。ファンPB6とLEDテープPA6/PA7には触れず、J401は受信とACKだけ。通常監視版と同じPING、STAT、LIMT、DIAG、BOOTを備える。ID変更やJ401データ送信は含まない。実測に基づくリミット表示はPC2=Z下、PC3=Z上、PC5=R収納、PC4=R伸展のHighを表示する。開路もHighになる。

- [TIM1](https://www.st.com/resource/en/reference_manual/dm00031020-stm32f405-415-stm32f407-417-stm32f427-437-and-stm32f429-439-advanced-arm-based-32-bit-mcus-stmicroelectronics.pdf#page=554)を48 MHzから1 MHzに分周し、PA8 AF1のCH1をPWM2、単発動作で使用する。周期カウントは10,000、ソフトが次の周期を起動しない限りLowのまま。出力後はPA8をプルダウン入力へ戻す。
- centerは1500 µsを45パルス。sweepは中立→1600→1400→1500 µsと4 µs刻みで遷移し、静止区間を含め240パルス。公称100 Hzで約2.4秒。名目角は中立±9°。PWM幅を任意指定するコマンドは設けていない。
- 新規Options押下だけで開始。スティック中立、R1解放。○、入力途絶、非中立、通信異常などは中止。USB-CAN経由の中止要求は信号停止用で、物理非常停止の代替ではない。ホストが止まっても最終の有効な継続要求から120 msで打切り、進行中の1パルスを終えて入力に戻る。マイコンが進行しなくてもTIM1は1周期で停止。
- 1起動1回。開始失敗や中止後の再開はない。各パルスでGPIO入力レジスターのHighとLowを標本化する。PA8内部読戻しであり、J601端の電圧・正確なパルス幅・サーボ軸角・把持力は別途測定する。

## 通信

上半身の既存5分割とCRCを使用。要求0x6B5、応答0x6D5。UPD1のpayloadはF405のUID 12 BとSV01。通常は照会のみ。開始待ちの時点ではSARMも送らない。

| 要求 | 条件と扱い |
|---|---|
| SARM | 引数は1＝中立、2＝小幅往復。未使用の起動・正常な通信中だけ照合値と状態を返し、600 ms以内に限定 |
| SGO! | SARMのトークンと照合値が両方一致した場合だけ開始 |
| SKEY | トークンは照合値、引数は1からの連続番号。重複・欠落で期限を延長しない |
| SOFF | 停止。再開なし |
| SOBS | 動作中以外の照会。状態、完了数、High数とLow数、開始間隔の最大値（µs）、継続番号とプロファイルと端子レベル |

## R・Zの入力だけを見る

`tools/linux/upper_rz_inputs.py` は上半身のUIDとビルドタグを確認し、J301のPING、STAT、LIMTだけを使用する。通常監視版とこの試験版の両方に対応。モーターやサーボへの出力はない。各軸の接点状態、両端同時High、観測区間に増えた立上りと立下りの件数が分かる。接点のカウンターは同時取得ではないため、操作は開始記録から終了前までに行う。片側のHighのみで実際の到達を確定しない。

```bash
python3 tools/linux/upper_rz_inputs.py firmware/releases/upper-can-dev1 "$ENROLL" --sdk "$SDK" --seconds 10
```

## 再現

通常の監視版を配布するキットに追加し、ファーム全体とSDKのハッシュ、既存のSWD登録記録を使用する。機械側の動きは別に目視で確認する。

```bash
cmake -S firmware -B firmware/build/upper-can -G Ninja -DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi-gcc.cmake -DUPPER_CAN_MAINTENANCE=ON -DODOM_CAN_MAINTENANCE=ON
cmake --build firmware/build/upper-can --target upper_boot_f405.elf upper_monitor_f405.elf upper_servo_f405.elf odom_can_f405.elf
python3 firmware/scripts/test-upper-servo.py firmware/build/upper-can
PYTHONPATH=tools/linux python3 -m unittest test_upper_servo test_upper_rz_inputs test_upper_can_update
```

通常のツールによる監視版への復帰には `upper_can_update.py` の `--install --motor-power-off` を使う。一時アプリは `upper_servo.py` の `--stage` で導入し、操作オプション省略時は読出しのみ。入力確認は `--check-pad`。手動試験は `--run sweep` または `--run center` に `--free-horn --motor-power-off` が必要。機体のバッテリーを入れる操作は含まない。
