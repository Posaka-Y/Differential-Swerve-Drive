# LED CAN node — 接続済み回路・部品選定

2026-10-23更新。`led-can-node.kicad_pro`をKiCad 10で開く。

STM32F303K8T6で24V WS2811テープ（暫定1m×2、データ1系統）を制御するためのベース。**PCBはユーザー配置の50×30mm・表面58部品・4層で配線済み。素子番号はFab層のみ。ERC/電気的DRC/未配線/等価性0。既存ライブラリ差分2件と実機検証は未了。**

| ページ | 内容 |
|---|---|
| root | 機能別ページへの入口 |
| POWER | XT30共通24V入力、ロジック1Aヒューズ、逆接/TVS、LMR51606XDBVR→5V、TLV761→3.3V |
| MCU | F303K8最小回路、8MHz、デカップリング、BOOT0、状態LED、Cortex SWD 10pin、UART |
| CAN | TCAN1051V、ESD、共通GH3、選択式120Ω終端 |
| LED | PA6→AHCT 5Vデータ、PA7→NPN→/OE、ESD、24V/Data/GNDの3穴はんだ出力 |

PCBは4層、実装は表面だけ。内層2枚はGND面とし信号を通さず、テープ24Vは裏の2.5mm幅経路へまとめた。部品値/採用部品/フットプリントは維持。生成スクリプトをGUI手編集後へ再実行しない。

次はシルク/端子表示・ライブラリ差分を整理し、コネクタ実物/固定方法/テープ実電流を確認する。温度・電源負荷過渡・保護協調・HSE起動・CAN/LED信号の試験とファームは未実施。

J101はXT30共通24V入力（1=GND/2=＋）。テープ電流はJ401の3穴（1=＋24V/2=Data/3=GND）へ基板上で直通させる。ロジック枝だけF101 1A→D101→降圧へ分岐。外部5A以下のヒューズは必要。テープは生24Vで、ロジック枝の逆接/TVS保護の対象外。

外部Flashと発光ファームは含めていない。パターン生成と設定保存は、まずF303内蔵Flashを使う想定。保存形式/件数/書込み方式は今後のファーム設計事項。

検証: 58部品・177物理番号付きパッドを照合。ERC/電気的DRC/未配線/回路図PCB等価性0。部品ラベルをシルクから外した後、DRCはD401/Q401のライブラリ差分2件のみ。最小線幅0.2mm/間隔0.2mm/基板端0.5mmを維持。`BOM-circuit.csv`が現行。TP6個はPCBから省略し、回路図の測定点注記はPCB/BOM対象外。

詳細と既存仕様からの差分: [スターター記録](../../docs/electrical/LED_CAN_NODE_STARTER_2026-10-22.md)。検査/PDFは`output/kicad-check/led-base-2026-10-21/`。

現行の回路選定・接続表・残件: [回路更新記録](../../docs/electrical/LED_CAN_NODE_CIRCUIT_2026-10-22.md)。検査資料は`output/kicad-check/led-circuit-2026-10-22/`。

**現行給電構成:** [XT30共通給電・テープ出力](../../docs/electrical/LED_SHARED_24V_INPUT_2026-10-23.md)。旧記録よりこの接続表を優先する。

**現行回路図・PCB:** [60×30mm片面配置配線と検証](../../docs/electrical/LED_LAYOUT_READABILITY_2026-10-23.md)。

**最新PCB:** [ユーザー配置50×30mmの配線と検査](../../docs/electrical/LED_ROUTING_USER_LAYOUT_2026-10-23.md)。上記60×30mm案は過去の記録。
