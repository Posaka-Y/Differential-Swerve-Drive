# 駆動・オドメトリーV2 発注前修正（2026-10-21）

対象は `hardware/unit-board-v2` と `hardware/odometry-board-v2`。ユーザーの修正依頼に基づく局所修正で、中央基板・ファームウェアは変更していない。修正前の保存データは `output/kicad-check/v2-fix-2026-10-21/before/` に保全。

## 実施内容

- ODOMのU3/U7/U9へC29/C30/C31（100nF、0603）を追加。各IC直下の裏面へ置き、pin5–GND pin2に短い配線・viaで接続。U3/U7に遠方の共用Cしかなかった状態を是正。[TI SN74LVC2G17 §11](https://www.ti.com/lit/ds/symlink/sn74lvc2g17.pdf)を確認。
- ODOM J8を上挿しBM03Bから横挿しSM03B-GHS-TBへ変更。下辺へハーネスを引き出す向き、位置は(71.925,111.675)mm。H/Lの最終枝を引き直し、固定ランドの基板端離隔違反を解消。信号1=COMM_A、2=COMM_B、3=GNDを維持。[JST GH図面](https://www.jst-mfg.com/product/pdf/eng/eGH.pdf)。
- 駆動20点／ODOM30点の専用TPを裏面へ追加。直径1.5mm、B.Mask開口、pasteなし。既存同一ネットのvia/配線から接続し、SWD・電源・CAN・センサ信号を測定可能にした。TPのRefDes/信号/実座標/シルク有無は同監査フォルダの `unit-testpoints.csv` / `odom-testpoints.csv` が台帳。新規TPは購入部品ではない。
- 駆動SWD J8とODOM CAN J8のPCB側DNPを解除し、回路図と一致させた。SWDは駆動J8／ODOM J3、UARTは両方J9。
- 配布由来SamacSysシンボル/footprintを各プロジェクトへ保全し、ライブラリを登録。既存PCBの銅箔を変えないローカル派生footprintを保存。U7は標準SOT-23-6とpad位置・寸法・形状を照合し、1nmの丸め差以外の銅箔変更なしで標準へ整合。
- ODOM GND孤立島をrefill時に除去。ODOMのシルク検査を有効化し、重なり・基板端切れを解消。測定点と干渉する裏面の大型説明・QR/ロゴはFab側へ移した。一部のTP RefDesは印刷可能な余白がなく、座標台帳と全点番号入り配置図を併用する。
- ODOMの自動生成CANネットをCOMM_A/B、バッファ前入力を各階層のENC_A_IN/ENC_B_INへ命名。測定点追加に伴う別名変更を含めても、既存信号のピン集合は不変。

## 検証結果

| 検査 | 駆動 | ODOM |
|---|---:|---:|
| KiCad 10.0.6 ERC errors/warnings | 0/0 | 0/0 |
| DRC errors/warnings（zone再充填・除外表示込み） | 0/0 | 0/0 |
| 未配線 / 回路図等価性指摘 | 0/0 | 0/0 |
| XML pin→PCB pad照合 | 248 pin、不一致0 | 278 pin、不一致0 |
| 旧信号の接続集合 | 不変 | 不変（旧J8機械固定pin4/5を除く） |

個別DRC除外は空。既存のcourtyard未定義・via中心・tuning・footprint filter/typeのignoreは残る。元のV1、旧NOT_RELEASED ZIPは変更していない。新しい製造ZIPは発行していない。

## BOMと調達

駆動1枚＋ODOM1枚、購入部品126個を38型番へ集約。抵抗・コンデンサーは余裕を確保し、100nF/0Ω/1kΩは100個、他のR/Cは原則25～50個。ICは1枚ずつの必要数を基本とする。前回BOMの提案数量を現在庫として差し引いていない。

- 横挿しGH3はユーザー現物確認15個。今回5個を使い、追加購入0、残10個。
- GH2のSM02B-GHS-TBとXH4のB4B-XH-AMはDigiKey欠品。必要数は2個／3個。MCUとともに手持ち確認欄へ置き、自動発注CSVから除外。
- 同定格・同外形の調達代替として、10k/22k/33k/100ΩのPanasonic ERJ-3EKF1002V/2202V/3302V/1000Vを選択可能にした（0603、1%、0.1W）。抵抗値と回路・ファーム定数は変更しない。[メーカー仕様](https://industrial.panasonic.com/cdbs/www-data/pdf/RDA0000/AOA0000C304.pdf)。元のYAGEO良品残品も使用可。
- 駆動C12の10nF C0G 50Vは、欠品のC1608C0G1H103J080AAに対しC1608NP01H103J080AAを調達候補へ追加。0603、10nF、50V、±5%、NP0を維持。[TDK正式特性表](https://product.tdk.com/system/files/dam/doc/product/capacitor/ceramic/mlcc/charasheet/c1608np01h103j080aa.pdf)。X7Rへの置換は行わない。
- UART J9の調達候補はHarwin M20-9990345。2.54mm、3極、0.64mm角ピン、3mm tail、7.62×2.54mm、標準1mm穴との組合せ。[Harwin製品仕様](https://www.harwin.com/products/M20-9990345)。

BOMの在庫表示・製品リンクは取得時点のもの。手持ち数と方針をExcelで編集すると購入数を再計算できる。生成済CSVは生成時点のスナップショットで、Excel編集後に自動更新されるものではない。

## 発注前に残る現物確認

SWDヘッダはFTSH-105-01-L-DV-K-Pを維持。-K keyingと実ケーブル/アダプタのpin1・嵌合・逆挿し防止は現物未確認。裏面にC29～C31と測定点を追加したため、取付板・スペーサとの高さ、裏面アクセスを実寸で確認する。基板外形・固定穴は変更していない。実機の温度・発振・ノイズ・CAN動作は別工程。静的検査0を現物確認済みとは扱わない。
