# 中央基板 V2 回路図初稿

2026-11-07。既存駆動V2のG474最小回路・CAN・LDOと、旧中央基板のeFuse・分配・コイル駆動を参考にした**接続済みのレビュー用回路図**。

入口は `central-board-v2.kicad_pro` / `central-board-v2.kicad_sch`。親仕様は [中央V2仕様](../../docs/electrical/CENTRAL_BOARD_V2_SPEC.md)。既存基板のファイルは変更していない。

仕様の設計先はEasyEDA。ローカルEasyEDA Proはアクティベーション画面で停止しており、本フォルダーは接続を検証するためのKiCad 10中間成果物である。EasyEDAへの取り込み・ネイティブ保存は未実施。PCB、配線、製造データ、実機検証は含まない。

## 内容と検査

- 親ページ＋9機能ページ、99部品。`parts.csv` / `parts.json` は暫定実装一覧であり、発注確定BOMではない。
- GHとSTDC14は `Owned=yes` とし、手持ち使用。GHのフットプリントは暫定の上挿し品で、手持ちの方向・極数に照合する。STDC14、外部5 V入力、24 V補助入力のフットプリントは未確定のまま明示した。
- ERCはエラー0・警告0。出力ネットリストと61ネット・287接続ピンを照合し、USB/CAN/I²C/STDC14/コイル駆動/電源分離の独立検査もPASS。ERCは定格や製造適合を保証しない。
- 検査証跡は `output/kicad-check/central-v2-2026-11-07/`。`preview/` に各ページPNGを保存。

| ページ | 内容 |
| --- | --- |
| mcu | G474RET6、8 MHz HSE、NRST、STDC14、独立UART |
| power_logic | USBからeFuse、5 Vロジック、TLV76133による3.3 V |
| decoupling | VDD各対、VDDA/VREF+フィルタ、USB側5 V監視 |
| usb | USB4085-GF-A、独立CC抵抗、USBLC6-2SC6 |
| can1 / can2 | TCAN1051VDRQ1、CAN専用TVS、切替終端 |
| distribution_i2c | 独立5 V分配5枝、枝PPTC、独立MATEK I²C×2 |
| safety | 外部ヒューズ・NCループの接続境界、オプト監視、AHCT /OE、MOSFET、TVS |
| indicators | RUN/COMM/ERR、サービス用測定点 |

## 初稿のピン割当

| 用途 | GPIO / LQFP64 pin |
| --- | --- |
| USB D− / D+ | PA11 / 45、PA12 / 46 |
| FDCAN1 RX / TX（足回り） | PB8 / 61、PB9 / 62 |
| FDCAN2 RX / TX（Classic） | PB12 / 34、PB13 / 35 |
| I²C1 SCL / SDA | PB6 / 59、PB7 / 60 |
| I²C2 SCL / SDA | PA9 / 43、PA8 / 42 |
| SWDIO / SWCLK / SWO | PA13 / 49、PA14 / 50、PB3 / 56 |
| NRST | PG10-NRST / 7 |
| 励磁要求 / ループ正常Low入力 | PC6 / 38、PC7 / 39 |
| RUN / COMM / ERR | PA5 / 19、PB10 / 30、PB11 / 33 |
| 診断UART TX / RX | PA2 / 14、PA3 / 17 |

**PB8はBOOT0と共用する。** CAN RXDでブート先が変わらないよう、nSWBOOT0・nBOOT0・nBOOT1を機種のリファレンスマニュアルに従い確定する。既存駆動FWやブート設定をそのまま転用しない。STDC14は3=VTref、4=SWDIO、5/7/11=GND、6=SWCLK、8=SWO、12=NRST。1/2/9は予約、10と13/14は今回未使用。

## 製造前に残る照合

1. 手持ちGH/STDC14の実物とランド。外部5 V入力と24 V入力は誤挿入を防ぐ型式・表示を選ぶ。現時点で空フットプリントはJ201/J501/J601の3部品。
2. コイルの吸引・保持電流、インダクタンスまたは吸収エネルギー、最大補助電圧。外部共通ヒューズ2 A、IRLML0100、SMBJ33CAの成立と解放時間を確認。コイルの大電流帰路はMCU/USB帰路に流さない。
3. 非常停止ループ開放は物理経路で遮断し、オプトがAHCTの /OEも禁止する。解除後の再許可ラッチは新中央FWで実装・試験が必要。回路図だけで解除後の自動再励磁防止を検証済みとはしない。GNDは共通であり、オプト採用をシステム絶縁とは呼ばない。
4. eFuseは旧中央の外部5 V優先切替を削除し、OVLOをUSB入力へ変更。R103/R104=365k/100k（約5.58 V）、R105=6.65k（約0.50 A）は初期値。閾値公差、下流部品の定格、USB列挙前後の許容電流・突入・サスペンドを照合し、必要な負荷制御を確定する。TPS259470Lはラッチオフ型で、現回路の復帰はUSB電源再投入になる。
5. 5V_DISTと5V_USBは別ネット。GNDだけ共通。MATEKはUSB側からの供給案。実負荷、5枝各電流・PPTC温度特性、LDO実効容量・熱、ミニPCのポート/ケーブル電圧を確認する。
6. MATEK GH4の仮ピン順は1=5 V、2=GND、3=SCL、4=SDA。現物の配列に照合するまで配線しない。各4.7kプルアップはDNPで、既存プルアップ電圧・合成抵抗を確認して決定する。
7. USB-C図面とランド、シールド/GND帰路、CC/VBUS保護、USB/CAN差動配線。CAN終端は初稿ではジャンパ式で、最終操作部品・取り付け条件を決める。
8. 新規IC、保護部品、0805受動部品のDigiKey価格と入手性、実装費・送料・税を含む15,000円枠。今回の図面は発注の許可や予算内の確認ではない。

作成スクリプトは `tools/kicad/create-central-v2-draft.py`、接続監査は `tools/kicad/audit-central-v2-draft.py`。再生成は手編集を上書きするため、通常起動では既存フォルダーを拒否する。`--refresh-generated` は生成直後の未手編集データを修正する作業用であり、手編集開始後は使わない。

Claude Codeへ読み取り専用の事前照合を依頼したが、サーバー再起動を挟んで実行セッションが失われ、結果を取得できなかった。独立レビュー完了とは扱わず、上記検査はCodexで実施したもの。
