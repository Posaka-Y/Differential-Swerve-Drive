# CAN更新を機体のテープと基板3灯に表示

2026-12-13。動力24 Vを物理的に切り、USBを使う他のツールを止める。通常の[Classic CAN手順](CLASSIC_CAN_MAINTENANCE.md)と[駆動手順](DRIVE_CAN_MAINTENANCE.md)の対象照合を維持する。

## 現在の動作

中央V2（8506565f）とLED dev7（cbd9aac1）を使用。駆動ID1〜3、ODOM、LED自身のどれを更新しても、機体のテープは準備中に青い光が流れ、転送に合わせて下から12段の青バーが伸び、照合中は再び流光になる。白い呼吸は動力OFFの通常表示。非常停止・通信断・重大エラー・警告が優先される。

満タンは最後のデータを中央が送信キューへ入れた状態を表す。成功は配信ツールの `flash_verified` と `application_hello` の両方で確認する。中断でも通常表示に戻ることがある。中央自体をUSB DFUで更新している間、LEDの常駐ローダーでの復旧中、再起動の待受中はテープの動的表示を保証しない。

## mini PCでの操作

mini PCは次のディレクトリに展開済み。公開キットは `output/handoff/can-update-display-20261213.zip`。個体記録は同梱せず、既存の初回導入時の退避記録を使う。

```bash
ROBOT="$HOME/Desktop/Differential-Swerve-Drive"
PY="$ROBOT/.venv/bin/python"
cd "$ROBOT/.local/firmware/can-update-display-20261213/update-display-kit"
sha256sum -c SHA256SUMS
REL=firmware/releases/led-can-tape-dev7
# 版の照合だけ
"$PY" tools/linux/led_can_update.py "$REL" --robot-root "$ROBOT" --motor-power-off
# 各宛先の表示を順番に確認。INFOだけを送り、Flashには書かない
"$PY" tools/linux/can_update_indicator_check.py --robot-root "$ROBOT" --motor-power-off
```

表示確認は任意。`--node 1`、`--node 2`、`--node 3`、`--node 4`（ODOM）、`--node 6`（LED）で限定できる。対応済みのアプリはINFO照会で再起動しない。実際の更新時は表示専用の操作をせず、これまでの配信ツールを1つだけ使う。

```bash
# LEDを書き換えるときだけ。動力24 V切断を実機で確認した状態で実行
"$PY" tools/linux/led_can_update.py "$REL" --robot-root "$ROBOT" --motor-power-off --install-from ../records/led
```

LED用の新ツールは、現在動いているアプリのタグと同梱manifestを照合し、WAV1対応版には自動でRAM方式を選ぶ。dev6からの初回は3灯のみで、dev7が起動した後の配信からテープも動く。`--wave` はWAV1を必須にする指定。いったん選んだ方式で失敗しても自動で別方式を試さない。`--resident` は元のローダーを使う復旧指定。常駐待機中や対応不明の版は従来のBOOT経由。同梱していない新しい版を使う場合は、対応する配布元のmanifestも確認する。初版classic-canキットのLEDはdev5なので旧版へ戻す目的以外では書き込まない。

駆動とODOMは従来の配信手順のままでテープに表示される。これらの実機は3灯のRAM版を入れていないため、`--wave` を付けずに使う。

アプリが動かないときは既存ローダーで同じ個体に通常配信する。必要なら開始後8秒の間に対象ロジックを再起動して起動窓を捕捉する。旧版への自動復元はない。常駐ローダー、原点・履歴専用領域をアプリ更新で書き換えない。個体記録と生ログはGit外に置く。

## 通信と実装

- UPD1のWAVEは非ゼロのセッション、引数0、UID 12 Bと末尾WAV1を照合する。配布アプリに組み込んだ固定の処理だけをSRAMにコピーして、割込みを禁止しベクタとスタックを移す。駆動は既存の休止条件を満たす場合だけ入り、C620側を停止する。駆動のIWDGは継続する。
- INFO(0)は常駐版が1、SRAM版が2。同じセッションのBEGN・DATA・DONE・RUN!を使い、書込み前に全体CRC・ベクタ・マーカー、書込み後にFlashからCRCを再検証する。有効印は最後。DONE成功前は無通信5秒、成功後はACK再送を考慮して26秒でリセットし、常駐ローダーが再検証する。
- 3灯間を約1.05秒で往復。LEDはPA2/3/5、駆動はPA5/PB10/PB11、ODOMは実装順にPA5/PB11/PB10。INFO(1)はGPIO入力のHigh/Low観測とFlash待機中の変化数を返す。変化数は目で見える点滅回数とは異なる。dev6の自己更新時はテープ出力を止める。
- ARM GCC 13.2.1、各manifestのCMake設定で作成。`APP_UPDATE_WAVE=ON` は明示時のみ有効。ホストの単体試験に加え、Unicorn 2とpyelftoolsで `python3 firmware/scripts/test-wave-arm.py firmware/build/wave` を実行すると、ARM命令の引継ぎ、Flash実行禁止、対象外領域、ACK再送、異常時の動作を模擬確認できる。電断・実時間は模擬試験で検証できない。

## LED dev7の自己更新

`LED_CAN_MAINTENANCE=ON`、`APP_UPDATE_WAVE=ON`、`LED_WAVE_TAPE=ON` を同時指定する。F303K8のCCMに更新処理をコピーし、通常SRAMに8 KiBの受信領域、TIM3/DMAの全64区画とリセット区間、スタックを置く。使用中のLED制御セッションと連番だけを引き継いで、更新中もSTATEを受信しSTATUSを返す。Flashの消去・書込み待ちでも3灯とテープを処理する。元の常駐ローダーはdev5のまま。メモリ構成は[STのF303x6/x8データシート](https://www.st.com/resource/en/datasheet/stm32f303k8.pdf)、DMAの転送幅は[RM0316 §13.4.5](https://www.st.com/resource/en/reference_manual/rm0316-stm32f303xbcde-stm32f303x68-stm32f328x8-stm32f358xc-stm32f398xe-advanced-armbased-mcus-stmicroelectronics.pdf#page=278)を参照。

INFO(1)のbits 12〜15が10のときだけINFO(2)を追加する。`wave_tape` の `completed` はDMA完了を確認した回数、`bar_lengths` は完了した長さの集合、`flow` は流光の送信、`busy` はFlash待ち中のDMA完了観測、`dma_error` はDMAエラーまたは期限内に終わらなかったことを示す。テープそのものからの返答や明るさの測定は含まない。

中央は `bash firmware/central_odom_relay/build.sh <依存ディレクトリ> --indicator` で再現する。オプションを省くと旧a2e11ebdになる。PCの結合試験は `bash firmware/central_odom_relay/test-display.sh`、CCM版の命令試験は `python3 firmware/scripts/test-wave-arm.py firmware/build/wave-tape --board led` を使う。

## 試験の区別

駆動dev17（e866ed3c）とODOM dev11（31c90e1b）は模擬確認のみ。実機はdev16とdev10を維持。LED dev6に続きdev7も実際に再配信し、2回ともバー12段すべてとFlash待機中のDMA完了を確認した。駆動・ODOM経路はINFOのみで動作を確認し、実際の転送中の進捗は模擬試験で確認した。実測と未確認事項は[履歴](../PROGRESS.md)に記録した。
