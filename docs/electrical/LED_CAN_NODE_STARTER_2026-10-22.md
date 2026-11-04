# LED CANノード — KiCadスターター作成記録

ユーザー依頼「たたき台というかベースになるようなやつ作っといて」に基づき、独立した`hardware/led-can-node/led-can-node.kicad_pro`を作成した。61部品、接続済み回路図（トップ＋4機能ページ）、4層PCBの部品仮配置、暫定BOM。**外形/配線未完、製造データ未出力。** この記録はスターター実装と旧転記表の差分であり、未確認事項の採用確定ではない。

## 実装した範囲

- 外部1Aヒューズを前提とするJ101ロジック入力、D101 B160S1F-7、D102 SMBJ33A。
- TI LMR51606XDBVR（DBV、1=CB/2=GND/3=FB/4=EN/5=VIN/6=SW）、33uH、118k/22.1kの公称5.07V、TLV76133DCYRの3.3V。
- STM32F303K8T6 LQFP32、8MHz HSE、VDD×2の100nF、アナログレールのFB/100nF/1uF、NRST、BOOT0、RUN/COMM/PWRのGPIO LED。
- TCAN1051V、ESD2CAN24、120Ω＋スイッチ。J301は既定の横挿しGH3 SM03B-GHS-TB、1=COMM_A/2=COMM_B/3=GND_PWR。
- AHCT 5Vバッファ、33Ω、データESD、出力100kプルダウン。J401はData/GNDのみ。J101/J401のGH2は上挿しを初期配置案とし、ハーネス/配置確認は残す。
- SWDは既存V2規約のCortex Debug 10pin/VTref付き。UARTは独立した2.54mm 1×3（GND/MCU TX/MCU RX）。PB3をSWOへ割当。ピン7/8はNC、ケーブル機械キーは未確定。
- パッケージとピン配置はKiCad標準を優先。TCAN/ESDは既存SamacSys配布シンボルをピン再配置せず使用。LMR51606はTIが互換対象として挙げるLMR16006の標準図形を基に、確認済みDBV番号を維持してEN表記/型番だけ訂正した。GH固定ランドは番号なし。終端スイッチは中央と同じ上操作JS102011SCQNを初期案とした。

## 旧仕様から修正・保留した点

### MCUの5V逆印加を避ける出力許可

旧転記表の`PA7 -> /OE`直結と5Vプルアップは採用しない。[ST DS9866 Table13](https://www.st.com/resource/en/datasheet/stm32f303c8.pdf)でPA7はTTaであり、5V tolerantのFTではない。出力禁止中/MCU未給電時の5V直結を避ける。

Q401=Nexperia MMBT3904（1=B/2=E/3=C）、R405=10k（PA7→B）、R406=100k（B→GND）、R401=100k（5V→/OE）とした。[Nexperia資料](https://assets.nexperia.com/documents/data-sheet/MMBT3904.pdf)の端子番号と耐圧/電流を確認。[TI AHCT資料](https://www.ti.com/lit/ds/symlink/sn74ahct1g125.pdf)の電源投入時/OFF時のOE→VCCプルアップ推奨を保持。

MCU側名は`LED_DATA_EN`、AHCT側は`LED_DATA_OE_N`。**PA7=HIGHで出力許可**へ極性が変わる。起動/Hi-ZではNPNがOFFとなり、/OEが5Vへ上がる。概算のベース電流は約0.25mA、/OEプルアップ電流は約0.05mA。トランジスタを挟んだ別ネットであることを自動照合した。未給電/ブラウンアウト時の実波形は実機確認事項。

### MCUピンと未実装機能

ST DS9866のFigure4とTable13（LQFP32列）を読み、標準STM32F303K8Txの32ピン対応、PA6 TIM3_CH1、PA11/PA12 CAN RX/TXを照合。旧LQFP48誤転記は使用しない。ピン1/17=VDD、5=VDDA/VREF+、16/32=VSS、31=BOOT0。別VBAT/VSSA/VREF+端子はない。C208/C209は存在させず、C206/C207へ統合。

PA0のVIN ADCは保護方式未確定、PA1の5V ADCも電源断時注入を含む保護が未決のため、スターターでは両方NC。PB0のFAULT LEDは未確定案のためNC。これらを搭載済みと扱わず、未実装機能として次版で追記する。旧資料の人手レビュー完了を意味しない。

### 電源

[TI LMR51606 Rev.B](https://www.ti.com/lit/ds/symlink/lmr51606.pdf)でENは推奨VINまで、絶対最大VIN+0.3V。EN=保護VINの既定動作を維持。R103/R104の未確定UVLOオプションは今回省略し、短絡された分圧を置かない。

旧C101/C102の50V定格はSMBJ33Aの記載最大クランプ53.3Vを下回るため、スターターの要求値を2.2uF/100V/X7R/1206へ上げた。**実MPN/実効容量は未選定**。C104はTIの5V例と同じ22uF/25Vへ変更、これも実MPN/DC-bias確認待ち。抵抗/他コンデンサもBOM空欄は未選定を示す。外部ヒューズ・サージ波形/配線条件は確定していない。

### バス・コネクタ

旧GH2 CANを既定のGH3へ更新。電力帰路は電源ハーネスとし、CAN参照GNDをテープ電流帰路にしない。SW301のON/OFF方向は本配置時に表示し、物理末端以外は終端OFF。GH2の上挿し案/終端上操作品は、既存中央基板との使い勝手/部品共通化を考慮したスターター案であり、他基板の確定コネクタを変更していない。

## 検証・独立レビュー

- ERC0、回路図/PCB等価性0。61部品/175ピン（うちNC13）を宣言したピンネット表と全件照合し、全PCB端子のネットも一致。
- DRCは外形未定による`invalid_outline`1件と未配線127件。隠して0件扱いにはしない。配線/ゾーンなし、4銅箔層、機能別の整列仮配置。
- UUID重複なし、54個のPCB 3D参照が実在。テストポイント等と終端スイッチには未設定モデルがある。
- 回路図PDF5ページを画像化して全ページ目視。枠外に出た注記、端子ラベルと部品値の重なりを修正。
- ローカルClaude Codeへ既存3文書の独立読取レビューを1回依頼。GH3、VTref、PA7/OE、ADC、FAULT LEDの残件を確認。サブスクPro認証、ツール拒否なし、相手によるファイル変更なし。証跡は出力フォルダ内の`independent-review.md`。
- レビュー内の「3.3VはAHCTのVIHに不足する」という説明は採用していない。AHCTはTTL入力で3.3V HIGHを受けられる（TI資料）。今回の修正根拠は、PA7が5V tolerantではなく、5Vプルアップへ直接接続されていた点。独立レビューの主張を無検証で取り込んでいない。

検査資料/Pinネット宣言/暫定部品表/PDFは`output/kicad-check/led-base-2026-10-21/`。生成/監査スクリプトは`tools/kicad/create-led-node-base-2026-10-21.py`と`audit-led-node-base-2026-10-21.py`。生成スクリプトは初回配置用であり、GUI手編集後に再実行しない。

## 次の作業

1. 機体の取付け、外形、J101/J301/J401/SWD/UARTの引出し方向を決める。
2. 入力コンデンサ/U101/C103/L101/C104のループ、MCUデカップリング/水晶、CAN/データ保護を本配置する。
3. 配線とGNDプレーン、シルク/端子名を整え、DRC0を達成する。
4. MLCCの実MPN/実効容量、外部ヒューズと実テープの全白電流、CAN終端、ハーネス/信号波形を照合する。
5. 電源→SWD→CAN→低輝度LEDの順でbring-up。発光パターン/設定保存は未実装で、外部Flashなしの内蔵Flash案から別途ファームを作る。
