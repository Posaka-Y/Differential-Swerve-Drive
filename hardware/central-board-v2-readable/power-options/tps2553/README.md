# 手実装用 power_logic 比較案

2026-11-07。ユーザーの「手実装優先で簡素化案を比較」という指定を受けた独立比較回路。中央基板本体には未採用。入口は `power_logic.kicad_pro` / `power_logic.kicad_sch`。

## 比較

| 項目 | 現案 TPS259470LRPWR | 比較案 TPS2553DBVR-1 |
| --- | --- | --- |
| 実装 | 小型RPW 10端子、底面端子あり | 外に足が出たSOT-23-6、露出パッドなし |
| 保護回路＋LDOの実装点数 | 12点（TP除外） | 7点（TP除外） |
| 過電流・短絡 | 電流制限・fault | 電流制限・fault、過電流時ラッチOFF |
| 逆流の扱い | true reverse-current blocking | 出力が入力を超えると比較器で遮断。判定遅延中の逆電流はある |
| 入力過電圧遮断 | 外部分圧で設定 | なし。動作入力2.5～6.5V、絶対最大7V |
| fault信号 | PC2へ | 同じUSB_PWR_FAULT_Nを利用可能 |
| 3.3V LDO | TLV76133DCYR / SOT-223 | 同品を維持 |
| DigiKey掲載CT単価・1個税抜 | 321円 | 173円 |
| 取得時の掲載在庫 | 0、11/10入荷予定表示 | 3,952個 |

価格・在庫は今回取得した掲載値。引当や注文ではなく、発注前に再確認する。カットテープを使いDigi-Reel手数料を避ける。価格差148円は保護IC単体だけの比較で、基板・送料等の総額ではない。

**手実装優先の第一候補はTPS2553DBVR-1**。ただし現eFuseの過電圧耐性をそのまま持つ差し替えではない。大きな入力異常も検討する場合はこの候補だけでは成立を保証しない。新パッケージ・ランドの設計が必要。部品の正式採用と発注BOM更新は未実施。

## 接続と部品

SOT-23のDBVピン割当は1=IN、2=GND、3=EN、4=FAULT、5=ILIM、6=OUT。WSON品のピン割当は別なので混同しない。ENはUSB入力へ接続。R105=52.3k 1%で電流制限は公称約0.50A、メーカー式と抵抗公差から約0.45～0.56A。500mA以下を保証する設定ではない。R106=10kでFAULTを3.3Vへpullup。

| Ref | 候補部品 / 値 | 実装 |
| --- | --- | --- |
| U101 | TPS2553DBVR-1 | SOT-23-6 |
| U102 | TLV76133DCYR | SOT-223 |
| R105 | 52.3k 1% | 0805、MPN未確定 |
| R106 | 10k | 0805、MPN未確定 |
| C101 | 1uF 25V | 0805、実効容量/MPN未確定 |
| C103 / C104 | 各10uF 10V X7R | 0805、実効容量/MPN未確定 |

ラッチした過電流/逆電圧faultの復帰は電源再投入またはEN切替が必要。ENを入力へ直結した本図ではUSB電源再投入になる。過熱時など全異常を同じ復帰と断定しない。保護動作でMCU自身の給電も失うため、FAULT配線だけで原因保存や停止ログの継続を保証しない。

USB列挙前・サスペンド中の電流、MATEKとCANを含む実負荷、立上り/突入、LDO熱、正常復帰とモーター許可OFFの実機確認は残件。MCU・中央制御の自動再始動禁止は別途FWで成立させる。

## 検査

単独ERC 0件、7部品のpin-to-net照合PASS。画像は `output/kicad-check/central-v2-readable-2026-11-07/preview/power-option-tps2553.png`。主回路や実機に組み込んだ試験ではない。Claude監査の結果は取得後に検査フォルダへ保存する。

## 参照

- [TI公式データシート Rev.G](https://www.ti.com/lit/ds/symlink/tps2553.pdf)：DBVピン表、電流制限式、逆電圧応答、動作定格。
- [TPS2553DBVR-1 DigiKey](https://www.digikey.jp/ja/products/detail/texas-instruments/TPS2553DBVR-1/5143331)：価格・在庫。
- [TPS259470LRPWR DigiKey](https://www.digikey.jp/ja/products/detail/texas-instruments/TPS259470LRPWR/14124014)：現案の価格・在庫。

生成元は `tools/kicad/create-central-power-hand-option.py`。既存の出力先は上書きしない。新規手実装案への比較資料であり、現案を黙って置き換えない。

監査完了: Claudeが実際の3枚の図面画像と端子座標を読み、主回路の実線化および比較案のピン割当/配線に重大な欠陥なしと報告。軽微な版表示漏れは修正した。一次資料の定格/式および掲載価格はCodexでの確認であり、Claudeが独立確認したとは扱わない。結果は検査フォルダのpower-redraw/CLAUDE_REVIEW.md。

## 採用状況の更新
2026-11-07ユーザー承認により、中央V2本体D0.4へこの案を採用済み。本ファイルと独立図は比較時点の資料として保管している。本文の未採用という表現は比較時点の状態を示す。現行の回路・BOM・残件は [本体README](../../README.md) と本体power_logic.kicad_schを参照する。
