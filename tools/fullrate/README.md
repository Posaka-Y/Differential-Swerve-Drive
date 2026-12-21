# 6モーターの全区間1 kHz収録

現行の中央R10・駆動R4は[正本手順](../../docs/testing/V3_FULLRATE_CANONICAL.md)を使用。以下は12/20のDEV9/DEV6再現手順。

[試験記録](../../docs/testing/V3_FULLRATE.md)。中央DEV9、駆動DEV6。走行には[判断方針](../../docs/testing/TEST_POLICY.md)と前回のROS 2往復環境を使う。次回の実走前にID2静止中の回転を調査する。旧0x18は発進窓、追加の0x19は全区間の収録予約。いずれも運転開始・給電を行わない。

[15・30・45・60 rpmの試験準備と収録後の解析](../../docs/testing/V3_RPM_TRIALS.md)（mini PC配備・模擬試験まで）。

## 読み出し

Python 3とmcapを使用。MCAPは1走・1ファイル、bootとepochは同じ走行のresult.jsonを参照。実走は電源ON中の全時間ではなく、各駆動が出力許可を得た期間を記録する。CSVはbagと同じ試験ディレクトリへ出力。

```sh
python3 -m tools.fullrate.decode "$TRIAL"
python3 -m tools.fullrate.check_stop "$TRIAL"  # 今回の帰着時の停止を再集計
```

- motor_1〜3.csvは駆動別。各行2モーター、drive_msは駆動ローカルの32 bitミリ秒、indexはブロック内位置。block_applied16は先頭の適用番号、block_rx_usは中央でのブロック先頭フレーム受信時刻。各台の原点は異なる。行番号で局間同期せず、遅延を含む中央受信時刻を各サンプルの取得時刻とみなさない。
- cmd1/2はC620電流指令raw、cmd_enqueuedはキュー投入成功、feedback1/2は電流返信raw、rpm1/2は符号付きローターrpm、angle1/2は1回転8192カウント。fresh1/2が0のとき該当モーターの返信3値は保持値。新しい測定値として用いない。新着判定は1 ms枠内の受信に基づき、センサー内部時刻やフレーム損失数は表さない。
- fullrate.jsonのcontinuousは開始印、駆動時刻、分割再結合、終端の件数と最終ms、駆動の欠落・周期不連続を照合する。end配列は件数、最終ms、FIFO破棄点数、周期不連続数、最大待ちブロック数。新着なしと指令投入失敗は別に集計する。旧トピックのburst_check.jsonは今回の判定対象外。

## 形式とビルド

0x17の後、ホスト0x19で中央bootと次epochをLE u64で指定。中央はOFF時に0x5C0へ16 B＋FR01を中継。駆動はidleで予約し、両番号が一致する出力許可中に採取。毎ms取得して5点単位で静的FIFO（256件）に入れ、制御送信後、TX待ちがないときだけ送る。ms%5が1〜3の範囲で局別の通常枠と滞留回収枠を使う。独立ブロックなので分割欠落が後続の復号に波及しない。

- 0x5E1〜3は先頭に長さ1 B。続く8 Bは先頭ms、適用番号下位16 bit、フラグ（2kと2k+1は新着、10+kは投入成功、15は最初のブロック）。5点時は[一階差分方式](../log_competition/drive/codec.c)で8系列、長さ88は生。長さ欄0x81〜84は1〜4点の生データ。63 Bを超えた分は0x5F1〜3に先頭msを添えて送る。DLCは32/48/64、後続は32。終端のみ先頭IDで24 B、LE u32の0xf0とendの5項目。中央はTRACE_CANのまま既存の集約USBに渡す。
- 走行側は前回のmini PCのROS 2環境を保持し、別ディレクトリにコピーしたdsd_ros2へ `python3 tools/fullrate/host.py "$COPY"` を適用してPYTHONPATH先頭に置く。適用元の版をハッシュで確認する。旧ノードでは全区間を要求しない。mini PCの今回のコピーはリポジトリ内 .local/firmware/tests/fullrate-91fa9b2e。MCAPの /trial/usb に圧縮状態で残り、停止後に復号する。新しい運動指令や起動操作は追加しない。

```sh
export ARM_TOOLCHAIN_BIN="$PWD/tmp/arm-toolchain/usr/bin"
export CPLUS_INCLUDE_PATH="$DEPS/c++/13.2.1:$DEPS/c++/13.2.1/arm-none-eabi"
# ROAD_TREE は tools/clock128/build.sh で再現した走行版。DEPには同じ固定依存を指定
python3 tools/fullrate/build.py "$ROAD_TREE" "$DEPS"
# OUT は直前の先頭行。書き込みなし
gcc -Wall -Werror -O2 -fsanitize=address,undefined -no-pie tools/fullrate/test.c "$OUT/firmware/canonical/first.c" -o "$OUT/test"
python3 -m tools.fullrate.test "$OUT/test"
```
