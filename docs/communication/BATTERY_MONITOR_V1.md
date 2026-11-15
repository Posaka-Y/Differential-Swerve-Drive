# バッテリー入力2系統のUSB監視

更新: 2026-11-06。状態: 監視専用候補を実装・ビルド・Teensyへ書込み済み。
目的: 理想ダイオード前のMatek I2C-INA-BM 2台から電圧・電流を取得する。
現行: `central-battery-monitor-0.1.0-dev.4` / build `7e7bbf79`、PlatformIO `central_battery_monitor`。
0x45の測定は実機確認済み。0x44はアドレス応答確認後に再び未応答となり、測定確認は未完了。

## 接続と範囲

| 項目 | 設定 |
|---|---|
| MCU | Teensy 4.1 |
| 測定点 | それぞれバッテリー入力・理想ダイオード前（ユーザー指定）。物理BAT番号との対応は未指定 |
| I2C | Wire/I2C0、SDA GPIO18、SCL GPIO19、100kHz |
| アドレス | 0x45=69、0x44=68。2台目の68ジャンパ設定済みを保持 |
| センサー | manufacturer 0x5449、device ID上位12bitでINA228/INA238を識別 |
| シャント | Matek公称200µΩ。実機の抵抗値/ゼロ点/ゲイン校正は未実施 |
| 読取り | 2台を200ms周期で順次読取り、5HzでUSB JSON Lines出力 |
| 鮮度 | 最後の成功したレジスタ読取りから1000msまで。ADCの新規変換完了を検出する指標ではない |
| 出力 | GPIO2/8 LOW固定。CAN/SPI/LED・モーター・コイル・原点保存機能なし |

設定・校正・ADCモード・ALERT・センサー内蔵積算器には書かない。
読取りに必要なレジスタポインタだけを送る。
CONFIG/ADC_CONFIGを測定値の前後に読み、変更中の値を無効にする。
両方の連続変換を含むMODE=0xB/0xFのみ測定有効。未知IC、通信失敗、形式不正、ADC飽和/範囲外は無効。
温度はMODE=0xFかつ温度読取り成功時のみ出す。
バス電圧・シャント電圧・温度は別時点のレジスタ読取りで、同期snapshotではない。

## 換算と監視値

- INA228: VBUS上位20bit × 195.3125µV。VSHUNT上位20bitは2の補数、ADCRANGE=0/1で312.5/78.125nV。
- INA238: VBUS16bit × 3.125mV。VSHUNT16bitは2の補数、ADCRANGE=0/1で5/1.25µV。
- `current_a = shunt_voltage / 0.0002`、`power_w = voltage_v * current_a`。符号はセンサーのIN+/IN−配線に従う。放電/充電と断定する自動符号変更はしない。
- 温度は両型ともレジスタ全体をsigned16として7.8125m℃単位で扱える。INA238は下位4bitが予約、温度データは上位12bit。
- 最小/最大電圧・最大絶対電流は有効読取りだけで更新。
- `net_mah` / `net_wh`は起動後の符号付き台形積分。リセット・書込み・電源断で初期化。残量ではない。
- 通信失敗、設定/IC変更、1000msを超える間隔は積算せず、`unobserved_ms`へ計上。対象期間は`integrated_ms`へ計上。補間で欠測分を埋めない。
- セル数・化学系・容量・充電状態が未指定のため、`battery_percent`と`low_voltage`はnull、`thresholds_configured=false`。低電圧遮断や運転許可に接続しない。

無効値は`valid=false`と理由を出し、電圧/電流/電力/温度をnullにする。
未応答を0Aや0Vとして表示しない。最後の値を正常値として使い続けない。
公称シャントと未校正のゼロ付近電流にはオフセット/ノイズがあり、微小な正負を充電/放電の証明にしない。

## USBとPCツール

115200指定のUSB CDC、`host-usb/1-battery`、JSON Lines。
要求は `{"v":1,"type":"hello","request":"0000000000000001"}` の形。
応答には同じrequest、版/build、motor_en=0/output_permitted=falseを含む。
定期`battery_state`には2台の`valid/status/read_age_ms`、SI測定値、読取り回数、積算/欠測期間を含む。

| 要求 | 動作 |
|---|---|
| hello | 能力/端子/周期/公称シャント/未設定項目 |
| snapshot | 現在の2台の状態 |
| raw | 最新のID/設定/ADC生値 |
| probe | 0x45/0x44へのaddress-only診断 |
| raw_stop | 診断用、ポインタ後にSTOPを入れる読取りとの比較 |
| pause / resume | 取得の一時停止/再開。停止中も状態を出し、1000ms後にSTALE/nullへ遷移 |
| read44 / read45 | 診断用、指定した1台だけを1回読取り |

それ以外はMONITOR_ONLYで拒否。行上限256byte、異常行を破棄する。
PCツールはhello/raw/snapshotのみを送る。モーター/電源/設定/校正要求は送らない。

```sh
.venv/bin/pio run -d central_firmware -e central_battery_monitor
.venv/bin/python tools/usb/battery_monitor.py --port /dev/ttyACM1 \
  --output .local/firmware/tests/battery/monitor.jsonl --seconds 30
```

端末固有ポートは実際のby-id等へ置換する。JSONL、同名`.csv`と`.summary.json`を保存。
`--require-both`で両方の最終有効状態を要求できる。ファイルは既存を上書きしない。
監視はUSBを閉じてもMCUで継続し、GPIO2/8はLOW。フラッシュ/EEPROMへの個体設定保存はしない。

## 検証と未確認

- host C++: INA228/238、正負、両ADCレンジ、温度、無効/飽和、欠測・設定変更・時計wrapの換算/積分試験PASS。
- Python: 重複アドレス・非数・鮮度・無効値・出力許可の検査4test PASS。
- 実機dev.4: 自己診断0、0x45 INA228識別、30秒USB記録152有効表示/復号error0、0x44は152回無効表示。USB drop0。0x45の起動後累積に不良読取り1件あり、記録窓内は0。
- 0x45の30秒観測は約19.913～20.575V、電流約−0.0219～+0.0359A。基準計との比較/既知負荷での校正は未実施。
- その後の追加読取り時点で0x45の累積に502回の不良読取りを確認。途中の配線/給電操作との相関は未記録、継続安定とはしない。欠測積算除外が働き、同時点の欠測期間は約102.5秒。
- start/coil_arm/calibration_commit/config拒否、pause→STALE/null→resume回復、欠測期間の積算除外を実機確認。
- 0x44は先に単独/2台同時でACK確認済み。その後は旧address-only版でもNACK。両LED点灯・68設定済みの申告を保持し、故障/設定ミスと断定しない。
- 生ログ/個体台帳は`.local/firmware/`、候補は`output/firmware/releases/`。公開portable CURRENTを自動更新しない。

## 公式資料・類似報告と切分

一次資料:

1. [Matek I2C-INA-BM](https://www.mateksys.com/?portfolio=i2c-ina-bm): 200µΩ、公称電流範囲、69/68/65、同一I2Cバス3台対応、モジュール5V端子へ4～9V。
2. [TI INA228データシート](https://www.ti.com/lit/ds/symlink/ina228.pdf) §7.5.1/Table7-2/§7.6、[INA238データシート](https://www.ti.com/lit/ds/symlink/ina238.pdf) §6.5.1/Table6-2/§6.6: アドレス端子、読取り手順、ADC単位。
3. [TI公式NACK対策FAQ](https://e2e.ti.com/support/amplifiers-group/amplifiers/f/amplifiers-forum/1626760/faq-ina238-troubleshooting-i2c-communication-failures-nack-in-ti-current-sense-power-monitors): Low電圧不足、プルアップ強弱、容量/ノイズ/タイミングによるACK失敗を説明。
4. [PJRC Wire資料](https://www.pjrc.com/teensy/td_libs_Wire.html): 外部プルアップと配線長/内部弱プルアップの制約。

同型ICの当事者報告（Matek2台の完全一致事例ではない）:

- [INA228のスキャンは通るが読取り不安定](https://forum.arduino.cc/t/i2c-to-read-registers-from-ina228/942401): A0/A1浮き・プルアップ・Wireの読み書き手順が議論されている。単一原因で解決した証明としては使わない。
- [INA228が評価基板では動くが自作基板で動かない](https://electronics.stackexchange.com/questions/706072/ina228-my-i2c-code-works-on-the-dev-board-but-doesnt-on-my-custom-board): 投稿者が16台構成の立上り420nsを235nsへ改善して復旧と報告。今回は配線/台数が異なるため、その抵抗値を無確認で流用しない。

公式表では0x44はA1=VS/A0=GND、0x45はA1=VS/A0=VS。
A0/A1は通信ごとに判定される。**68ジャンパ済みの事実を再確認し直すのでなく、実際の端子電位/接触が安定しているか**を確認対象にする。
0x44が0x45へ変化し同一アドレス重複になった可能性は、0x45のACKだけでは立証できない。
今回はSTOP有無・連続読取り停止・旧版復帰でも0x44 NACKを観測したが、具体的な復帰/消失原因は未確定。
電源表示なしのためCV/CC/実出力は未確認。バッテリー接続時と24V直流電源時の条件差を保持する。
基板部品/配線変更は測定結果に基づき相談して行う。
