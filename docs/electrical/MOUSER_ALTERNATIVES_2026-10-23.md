# Mouser欠品6型番の代替候補

2026-10-23、ユーザーの依頼で公式資料・製造固定版netlist・Mouser日本向けUSD画面を照合。以下を発注用Excel/CSVへ反映し、元のCAD/製造データは変更していない。数量/選定の正本は `output/fabrication/pcb-batch-2026-10-23/BOM/Mouser発注用/order-data.json`。必要部品のCAD元型番は親フォルダcurrent-bom-data.jsonに保持。実機での電源・リレー動作・ESD試験は未実施。

| 元型番 | 発注候補 | Mouser品番 | 購入数 | 確認在庫 |
|---|---|---|---:|---:|
| RC0603FR-071KL | ERJ-3EKF1001V | 667-ERJ-3EKF1001V | 10 | 1861516 |
| ESDS452DBZR | ESDS452DBZRQ1 | 595-ESDS452DBZRQ1 | 3 | 3269 |
| IRLML0100TRPBF | PMV280ENEAR | 771-PMV280ENEAR | 1 | 125259 |
| PESD5V0V1BA-Q | PESD5V0V1BA,115 | 771-PESD5V0V1771-BA | 3 | 11 |
| PMEG2010EA,115 | CDBFN140-HF | 750-CDBFN140-HF | 2 | 2593 |
| MMBT3904,215 | MMBT3904VL | 771-MMBT3904VL | 10 | 5410 |

## 照合根拠

- 抵抗: [Panasonic公式仕様](https://industrial.panasonic.com/jp/products/pt/general-purpose-chip-resistors/models/ERJ3EKF1001V)で1kΩ/1%/0.1W/1.6×0.8mm/±100ppm/K一致。
- ESD: [元ESDS452](https://www.mouser.com/datasheet/2/405/1/esds452-3451033.pdf)と[ESDS452-Q1](https://www.ti.com/tw/lit/gpn/esds452-q1)で5.5V双方向2ch、3pF、18A、DBZ SOT23、1/2=IO・3=GND一致。車載版は-55～150℃、元品は-40～125℃。
- MOSFET: [PMV280ENEA](https://assets.nexperia.com/documents/data-sheet/PMV280ENEA.pdf)は100V Nch SOT23、1=G/2=S/3=D。中央固定版netlistでQ401のピン1=COIL_GATE、2=GND_RETURN、3=COIL_NEG、U402=SN74AHCT1G125DBVR・電源5V、出力4→R414→Gateを確認。4.5VでRds最大432mΩ、75～80mAコイルで約2.8mW。元品と全電流・スイッチング条件で互換という意味ではない。33V TVSクランプと動作波形は実機確認を継続する。
- LEDデータESD: [元-Q](https://assets.nexperia.com/documents/data-sheet/PESD5V0V1BA-Q.pdf)と[非-Q](https://assets.nexperia.com/documents/data-sheet/PESD5V0V1BA.pdf)で5V、11pF典型/13pF最大、45W、4.8A、SOD323・双方向ピン一致。AEC-Q101指定は外れる。個人試作LED基板用の調達候補。
- USB diode-OR: [元PMEG2010EA](https://assets.nexperia.com/documents/data-sheet/PMEG2010EA.pdf)と[Comchip CDBFN140-HFデータシート](https://www.mouser.jp/datasheet/3/819/1/CDBFN140-HF%20Thru970133.%20CDBFN160-HF%20RevD.pdf)を照合。1A、Vf最大0.55V@1A、JEDEC SOD323、帯側カソードが一致。候補は40V耐圧、漏れ規格0.5mA@40V/25℃、接合温度上限125℃。元品の漏れ規格は50µA@15V/25℃、接合温度上限150℃であり完全同一特性ではない。今回は5V USB/VIN OR用。メーカー図面総長2.3～2.7mm・端子幅0.4mm典型をKiCad D_SOD-323のパッド中心±1.05mm・0.6×0.45mmと照合。Comchip PDFは公式ページがリダイレクトしたため、Mouser掲載のメーカー原本をブラウザから保存しpypdfで確認した。
- BJT: [MMBT3904メーカー資料](https://assets.nexperia.com/documents/data-sheet/MMBT3904.pdf)。MouserのVL品も同じ資料へリンク。40V/200mA/SOT23/1=B・2=E・3=C一致。LED Q401の現行接続と一致。

販売ページ・確認価格・在庫は `output/procurement/mouser-2026-10-23/alternatives.json` に記録。検索エンジンの在庫表示と当日の日本向け画面に差があったため、表はブラウザで確認した数字を採用。PMEG2010EAZは同系でもNon-Stockedだったので採用しない。PMEG1020EA-QXは10Vへ耐圧低下するため採用しない。

## 10個カットテープ方針

ユーザー指定で、抵抗全種、および旧見積単価USD0.20以下のC/LED/FB/小信号素子は10個未満なら10個へ。高価なICやCは必要数、TCANは指定10個。これは単価未再照会の暫定基準であり、必ず10個で総額が最安とは主張しない。25/100個の一律大量予備には戻さない。全67型番の最新在庫・価格段階/MOQをMouser取込後に確認する。購入済みコネクタ/ヒューズ/TVSおよび手持ちMCU/Teensyは追加しない。
