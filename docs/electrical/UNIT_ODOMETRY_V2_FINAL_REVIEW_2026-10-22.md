# 駆動・オドメトリーV2 最終静的レビュー — 2026-10-22

ユーザー依頼により、現行の駆動V2（STM32G474RET6）とオドメトリーV2（STM32F405RGT6）を別々のClaude Proセッションでレビューした。**どちらも静的接続確認で、新規の機能的ブロッカーは検出されなかった。** 実機の発振・熱・波形・通信・統合制御を保証する結論ではない。

## Codexの独立検査

| 項目 | 駆動V2 | ODOM V2 |
|---|---:|---:|
| 対象 | `hardware/unit-board-v2/unit-board` | `hardware/odometry-board-v2/Oddom board` |
| ERC errors/warnings | 0/0 | 0/0 |
| DRC（ベタ再充填して判定） | 0 | 0 |
| 未配線 / 回路図等価性 | 0/0 | 0/0 |
| 回路図ユニーク電気ピン | 248 | 278 |
| 照合した物理電気パッド | 249 | 279 |
| ネット不一致 | 0 | 0 |
| フットプリント数 | 87 | 99 |
| 銅層数 | 4 | 4 |

物理パッド数が1多いのはSOT-223の同番号出力タブを含むため。KiCadの`{slash}`表記を正規化した上で、XMLの各pinが対応するPCB padを持つことも確認した。既存の検査設定を使用し、除外/ルールを変更していない。

## レビューの内容と照合

### 共通電源

- LM66100のCE=VOUT接続はTI §8.3.2の逆流防止構成と一致。CEをGNDへ変更する必要はない。
- TLV761のpin1=GND、pin2/Tab=3.3V出力、pin3=5V入力がメーカー表と一致。両基板に出力10µFと100nFがある。定格1Aを基板全体の熱保証にはしない。
- 5V/3V3起動、実負荷の電圧降下/温度、電源の過渡応答はベンチ確認として残す。

### 駆動V2

- MCUの電源/VDDA/VREF+/BOOT0/NRST、SWD J8、UART J9、FDCAN1=PA11/PA12・FDCAN2=PB12/PB13、SPI3=PC10/PC11/PC12・CS=PD2を現行接続と照合。
- J6の1=CS、2=MISO、3=GND、4=MOSI、5=SCLK、6=+5VはV2の最新指定。センサー側とは番号が反転する意図的なハーネス。旧ストレート配列表を使わない。
- ADCはR13=33kΩ上側、R14=22kΩ下側、分圧比0.4。5V時のADCノードは理想値2.0V。旧V1換算係数を流用しない。
- ClaudeのTCAN1051V電源順序の懸念について、CodexがTI §8.3.3/Table 8-2と§10を確認。VCC/VIOのどちらかが低電圧なら保護状態となる仕様。5V供給からLDOで3.3Vを作る当該構成を起動不能とする根拠は見つからず、実際のランプ/波形は通電時に確認する。
- IDスイッチはPC6/PC7/PC8をGNDへ落とす方式で、内部プルアップを設定してから読む必要がある。Claude原文の「フリーズしたらHi-Zになる」は一般には成り立たない。フリーズだけでGPIO設定が消えるわけではない。
- **現行ファームの具体的残件:** `firmware/src/main.c:46`は`UNIT_ID=1U`固定。確認した`board_io_init()`はPC13入力のみで、PC6〜8のID読取処理は見当たらない。同じファームを3台へ書けばIDが重複する。DIP反転/内部PU/不正ID処理を実装するか、個体ごとのIDを明示してビルドする必要がある。今回コードは変更していない。
- 水晶R3=0Ω・C3/C4=10pFは接続上の欠落ではない。発振開始/ドライブレベルは未実測。実測前に任意の抵抗値へ変更しない。
- 配置余裕の補足: U4 pin28–C12 pin1は中心間10.547mm、pin29–C13 pin1は13.914mm。これは配線長/帰路ループそのものではないが、アナログ基準のノイズ評価で注視する。直ちに起動不能と判定していない。U2出力とC204も直近配置とは言い切れず、3.3V過渡波形を確認する。

### ODOM V2

- F405のVDD/VSS/VBAT/VDDA、VCAP1/2各2.2µF（C20/C21）、HSE/BOOT0/NRST、SWD J3、UART J9が整合。LQFP64に独立VREF+端子はない。
- U3/U7/U9は3.3V給電、GND接続済み。各バッファのA/Bはpin1→6・pin3→4。TI SN74LVC2G17は入力5.5V許容を明記しており、AMT102の5V信号を3.3V給電で受ける構成は整合。
- C29/C30/C31は既に裏面に追加済みで、VCCパッドとの中心間距離は0.788/0.362/0.362mm。VCAPとC20/C21は2.407/2.573mm。ノイズ/帰路/熱の実測保証ではない。
- J4/J5/J6=1A/2+5V/3B/4GND、PA0/PA1=TIM2、PA6/PA7=TIM3、PB6/PB7=TIM4を確認。旧コネクタ番号表にはV2指定を優先する。
- 通常UART J9はアプリのUSART2デバッグ用。ROMブートローダ対応UARTやUART書込保証とは区別する。今回はSWDの静的配列を確認した。

## 終端・組立・実機チェック

- Claude駆動原文の「中央側SW1=ON」を無条件の指示として使わない。中央COMMの終端は**物理両端だけ**ON、中間ノードはOFF。C620バスはESC①―基板―ESC②でESC両端120ΩをON、基板側終端なしという既決方式を維持する。
- SWDのキー/実ケーブルpin1、センサーの相手側ハーネス配列、裏面C/TPと取付板の高さを現物照合する。
- 外部負荷を外して5V→3.3Vを確認し、SWDでID/Flashを確認。その後CAN 1Mbps、AMT22単独読出し、AMT102の各輪手回しで正逆カウントを確認する。
- ADC換算、DIP IDの初期化と読取、HSE発振、温度・エッジ/ノイズは実機試験で確認する。完成済みファーム/実機統合検証済みという意味ではない。

## 証跡・実施範囲

`output/kicad-check/v2-final-review-2026-10-22/unit/` と `odom/` に保存版、ERC/DRC、XML、全接続表、照合JSON、Claude原文とCodex照合を保存。

- 駆動Claude session: `167ac113-d32e-433d-bafa-e0f3c38e82a4`
- ODOM Claude session: `98ee7d2d-f2da-4885-b18e-ecfb97d7ccdc`
- 各1回の読み取り専用レビュー、subscription Pro、ツール拒否0。
- ClaudeはWeb/シェル/実測を行えず、CodexがCLIと必要なメーカー一次資料で補完。元の両プロジェクトはSHA256で不変確認。新しいGerber/発注ZIPは今回作成していない。

一次資料: [TI LM66100](https://www.ti.com/lit/ds/symlink/lm66100.pdf)、[TI TLV761](https://www.ti.com/lit/ds/symlink/tlv761.pdf)、[TI TCAN1051-Q1](https://www.ti.com/lit/ds/symlink/tcan1051-q1.pdf)、[TI SN74LVC2G17](https://www.ti.com/product/SN74LVC2G17)、[ST STM32G474](https://www.st.com/resource/en/datasheet/stm32g474re.pdf)、[ST STM32F405](https://www.st.com/resource/en/datasheet/stm32f405rg.pdf)。
