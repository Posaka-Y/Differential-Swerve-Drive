> **2026-10-23構成変更:** XT30入力からテープ24Vとロジック降圧へ分岐。入力はXT30＋CANのGH、テープ出力は3本のはんだ付け穴。ロジック枝に1A F101を追加。旧「テープ電流は基板外」の記述を撤回。[現行接続と保護範囲](LED_SHARED_24V_INPUT_2026-10-23.md)を優先する。

# LED CANノード — 回路・部品選定の更新

2026-10-22。ユーザー指定は「寸法未定・まず回路を仕上げる」。`hardware/led-can-node/led-can-node.kicad_pro`が作業対象。回路と部品表を更新した。PCBは4層の仮配置、外形なし・未配線であり、製造データではない。

## 今回の回路

- STM32F303K8T6、CAN 1Mbps、PA6/TIM3_CH1によるテープ用データ1系統。外部Flashなし。ADC/FAULT LEDはRev.Aで省略し、対象ピンはNC。
- ロジック専用24V入力（想定9–30V）→逆接保護/TVS→LMR51606XDBVR→約5.07V→TLV76133DCYR→3.3V。外部1Aヒューズが前提。0.6Aは降圧ICの定格であり、基板全体の実測供給能力ではない。
- SN74AHCT1G125の5Vデータ出力。PA7→抵抗→MMBT3904→/OEで電圧を分離する。PA7 HIGHで出力許可、リセット/Hi-Zでは禁止。PA7を5Vプルアップへ直結しない。
- テープの24Vと大電流帰路は外部ハーネス。J401はData/GNDのみ。CAN参照GNDをテープ電流の帰路にしない。

## 電源と共通部品

| 対象 | 採用部品・実装 |
|---|---|
| C101/C102 | TDK `C3225X7R2A225K230AB`、各2.2µF/100V/X7R/±10%、1210。旧1206から変更 |
| **追加C105** | Murata `GRM188R72A104KA35D`、100nF/100V/X7R/0603。VIN/GND直近の高周波バイパス |
| C104/**追加C106** | TDK `C3225X7R1E226M250AB`、各22µF/25V/X7R/±20%、1210。公称合計44µF |
| C103等の100nF | TDK `C1608X7R1H104K080AA`、100nF/50V/X7R/0603。回路図に16Vとある箇所は最低要求値、実部品は50V |
| C112/C114/C210 | TDK `C2012X7R1A106K125AC`、10µF/10V/X7R/0805。MCUバルクC210は4.7→10µFへ共通化 |
| C207 | TDK `C1608X7R1E105K080AB`、1µF/25V/X7R/0603 |
| C204/C205 | KEMET `C0603C100J5GACTU`、10pF/50V/C0G/±5%/0603 |
| 抵抗 | Panasonic ERJ-3EKF、0603、1%、0.1W。個別型番はBOMを参照 |
| J501 | Samtec `FTSH-105-01-L-DV-K-P`、VTref付きCortex SWD 10pin。既存V2基板と同じローカルフットプリント |
| J502 | Harwin `M20-9990345`、2.54mm UART 3pin、1=GND/2=TX/3=RX |

TIの入力コンデンサ推奨は2.2µFに加えてVIN直近の100nF。C105で反映した。入力は公称4.4µF＋100nF、出力は公称44µFとした。**公称容量をDCバイアス下の実効容量として扱わない。** TDKの品番別特性資料は参照したが、曲線から温度・公差・DCバイアスを含む保証下限を算定したものではない。負荷過渡・起動・長い入力配線のリンギングは本配置後の確認事項。配線条件によって入力バルク追加を検討する。

部品表は[現行BOM](../../hardware/led-can-node/BOM-circuit.csv)。購入部品のMPN/メーカーを記入済み。TP6個は銅箔パッドなので購入部品なし。旧`BOM-starter.csv`は履歴であり、今回の選定には使わない。在庫・代替・価格の確認は未実施。

## コネクタ配列

| 端子 | 配列・用途 |
|---|---|
| J101 | 上挿しGH2 `BM02B-GHS-TBT`、1=VIN_LED/2=GND_PWR。ロジック給電専用 |
| J301 | 横挿しGH3 `SM03B-GHS-TB`、1=COMM_A/2=COMM_B/3=GND_PWR |
| J401 | 上挿しGH2 `BM02B-GHS-TBT`、1=LED_DATA_5V/2=GND_PWR |
| J501 | 1=3.3V VTref、2=SWDIO、3/5/9=GND、4=SWCLK、6=SWO、7=NCキー、8=NC、10=NRST。VTrefは給電入力ではない |
| SW301 | 上操作 `JS102011SCQN`、120Ω終端の選択。ONは実際のCANバス物理末端のみ |

## 検査結果

- ERC0、回路図/PCB等価性0。
- 63部品、179宣言ピン（NC13を含む）、180物理番号付きパッドのネットを全件照合。TLV761のOUTタブが同番号のため物理パッドが1個多い。
- 元の61部品の位置を維持。新規2部品は仮配置。UUID重複なし、配線/ゾーンなし。
- DRCは外形なし1件、未配線131件。本配置・配線前の結果であり、DRC完了ではない。
- POWER/MCUのSVGを画像化して今回の追加部品・端子表示を確認。Samtecの3Dモデルは未設定で、完全な3D干渉検証は未実施。
- ローカルClaudeへ電源/部品変更のみ独立読取レビュー1回を依頼。明確な新規機能ブロッカーなし。44µFの安定性への懸念はTI §7.3.1/§8.2.2.5を再読し、固定周波数ピーク電流制御と確認。COTとの推測は採用せず、容量のメーカー保証範囲とは主張せず、実機過渡確認を残す。相手は一次資料/回路図本体を未読。拒否なし。詳細`independent-review.md`。
- 証跡: `output/kicad-check/led-circuit-2026-10-22/`。変更前コピーは`before/`、ピン監査は`audit.json`。

## 次の作業

1. 外形・取付穴・コネクタ方向を決め、本配置する。降圧の入力/BOOT/SWループを短くし、FBをSWから離す。デカップリングと水晶はMCU直近。
2. GNDプレーンと配線、機能シルクを作り、通常DRC/未配線/等価性を解消する。
3. SWD実ケーブルのキー/向き、テープ型番と全白電流、外部ヒューズ/給電経路、CAN終端位置を確定する。
4. 初回通電で5V/3.3V、起動/負荷過渡/温度、SWD、CAN、出力禁止動作、低輝度テープの順に確認。発光ファーム/保存形式は別途実装。

## 確認した一次資料

- [TI LMR51606 Rev.B](https://www.ti.com/lit/ds/symlink/lmr51606.pdf): 品番/端子、分圧、入力100nF、出力容量、配置。
- [TDK 入力2.2µF特性資料](https://product.tdk.com/info/en/documents/chara_sheet/C3225X7R2A225K230AB_200123.pdf)、[出力22µF特性資料](https://product.tdk.com/system/files/dam/doc/product/capacitor/ceramic/mlcc/charasheet/c3225x7r1e226m250ab_220216.pdf): 定格・寸法・特性曲線。直接ダウンロードは403、Web閲覧で確認。
- [Murata C105資料](https://search.murata.co.jp/Ceramy/image/img/A01X/G101/ENG/GRM188R72A104KA35-01A.pdf)、[KEMET 10pF資料](https://search.kemet.com/component-documentation/download/specsheet/C0603C100J5GACTU)、[Panasonic ERJ資料](https://industrial.panasonic.com/cdbs/www-data/pdf/RDA0000/AOA0000C304.pdf)。他のTDK品番別ページはBOMの元となる回路図Datasheet欄に記録。
