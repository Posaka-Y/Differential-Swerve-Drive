# 中央V2 回路図 D0.4 — 手実装用USB電源を採用

2026-11-20実機状況: USB DFU書込みとRUN LED起動、CAN1/CAN2のClassic CAN 1 Mbps個別疎通を確認済み。CAN FD・MATEKのI²C ID応答は未確認。経緯は [試験記録](../../firmware/PROGRESS.md) を参照。

2026-11-07、ユーザー承認によりTPS2553DBVR-1案を本体のpower_logicへ採用した。入口は `central-board-v2.kicad_pro` / `central-board-v2.kicad_sch`。KiCad 10。元の `hardware/central-board-v2` とは別フォルダで作業し、そちらの回路図は変更していない。

## 現在の設計と確認

- USB入力 → **TPS2553DBVR-1（SOT-23-6）** → 5V_USB → **TLV76133DCYR（SOT-223）** → 3.3V。
- 本体power_logicに採用済み。独立比較図だけの状態から統合した。R101/R102/R103/R104/C102を除去し、R105を52.3k 1%へ変更。R106 10kと3つのコンデンサは維持。7回路部品＋既存TP101/TP102の2測定パッド。
- 全体は**100部品、親＋9機能ページ**。最新ERCエラー0/警告0、61ネット・295接続ピン照合PASS。USB入力/出力の分離、IN/EN、FAULT→PC2、ILIM抵抗、LDO、両テストパッドを独立した端子番号チェックでも確認。
- `parts.csv` / `parts.json` / `expected-nets.json` を採用版へ同期。前2つは未確定の受動部品MPN等を含む暫定BOMで、発注確定版ではない。
- `CentralPower.kicad_sym` とプロジェクトのsym-lib-tableに採用品を収録。比較フォルダを参照しないので、比較図を閉じても本体は開ける。
- FDCAN2/3、I2C3/4、USB、SWD/SWO、BOOT0専用化は維持。5V_DISTと5V_USBは別ネット、GND共通。
- 全9機能ページで、同一ページの同一ネットを実線で接続。フラグ/ラベルを接続扱いにしない幾何検査で分断0。別ページポートは各ネットにつきページ内1個、ページ内専用ネット名は通常ラベル1個に整理。

## 保護機能と未検証の境界

TPS2553DBVR-1は電流制限・短絡・過熱保護とfault出力を持つ。過電流/逆電圧faultはラッチOFFし、本図のEN直結ではUSB電源再投入で復帰する。全異常が同じ復帰になるとは断定しない。

**現版には設定式の入力過電圧遮断はない。** 動作入力上限6.5V、絶対最大7V。逆電圧比較器は遮断まで遅延があり、その間の逆電流はある。旧eFuseのtrue reverse-current blockingと同等ではない。これらを比較してユーザーが採用した案であり、24V入力用保護への流用はしない。

52.3k 1%の電流制限は公称約0.50A、メーカー式と抵抗公差から約0.45～0.56A。500mA以下の保証設定ではない。USB列挙前/サスペンド/実負荷/突入・LDO熱・復帰手順は実機で確認が必要。MCUへの給電も落ちるため、FAULT配線だけで故障原因を保存できるとはしない。
## MCU割当

| 用途 | GPIO / LQFP64 pin | 機能 |
| --- | --- | --- |
| USB D− / D+ | PA11 / 45、PA12 / 46 | USB専用 |
| 駆動CAN FD RX / TX | PB12 / 34、PB13 / 35 | FDCAN2 AF9 |
| 上位Classic CAN RX / TX | PA8 / 42、PA15 / 51 | FDCAN3 AF11 |
| MATEK 1 SCL / SDA | PC8 / 40、PC9 / 41 | I2C3 AF8 |
| MATEK 2 SCL / SDA | PC6 / 38、PC7 / 39 | I2C4 AF8 |
| 非常停止監視Low / 励磁要求 | PC0 / 8、PC1 / 9 | GPIO。要求に100k pulldown |
| USB電源fault Low | PC2 / 10 | GPIO。10k pullup |
| SWDIO / SWCLK / SWO | PA13 / 49、PA14 / 50、PB3 / 56 | AF0 |
| BOOT0 | PB8 / 61 | 専用10k pulldown |
| NRST | PG10-NRST / 7 | Reset |
| RUN / COMM / ERR | PA5 / 19、PB10 / 30、PB11 / 33 | GPIO |
| UART TX / RX | PA2 / 14、PA3 / 17 | LPUART1 AF12候補、FW時に再照合 |

J511/J512の外部ピン順は旧初稿のまま1=5V_USB、2=GND、3=SCL、4=SDAの仮割当。MATEK現物の確認前にハーネスを作らない。MCUへの旧FWの流用はこのpin mapへの対応が必要。

## 残件

- GHの現物・極数・方向・ランド、コネクタの挿抜/電流条件。MATEKの実ピン順とpullup電圧。受動部品MPNと実効容量。
- コイル電流・エネルギー、MOSFET/TVS/ヒューズ定格、釈放時間。NCによる物理遮断と主接点の実動作確認。
- 非常停止解除後の再許可ラッチ、通信断時停止、USB電源管理とfault監視を新中央FWで実装・検証する。旧FWをこのpin mapの確認なしで書き込まない。
- LTV-817Sは維持。手持ち543P785BL相当TLP785(BL)は代替候補で、採用必須ではない。
- 中央＋上半身の追加発注15,000円（送料等込み）へ集計する。今回、発注・実装・PCB作成・ファーム書込み・実機検証はしていない。

## 証跡と更新方法

検査・画像は `output/kicad-check/central-v2-readable-2026-11-07/`。採用前バックアップは `tps2553-adoption/before/`。`power-design.json`に採用状態を記録する。

- 採用処理: `tools/kicad/adopt-central-tps2553.py`（一回限り、上書き拒否）
- 検査: `tools/kicad/audit-central-v2-readable.py`
- 描画: `tools/kicad/render-central-v2-readable.py`（uv + resvg-py）

過去の全体生成/旧eFuse再描画スクリプトは、採用記録があると拒否する。手編集した本体を再生成で戻さない。比較用 `power-options/tps2553/` は採用前の独立図として保存しているが、本体のシンボル依存先ではない。

Claudeの事前・初稿・実線化/比較監査は実施済み。採用統合の監査結果は `tps2553-adoption/CLAUDE_REVIEW.md` へ保存する。メーカー資料/価格の照合（Codex）と、配線/画像/メタデータの独立監査（Claude）は区別する。

参照: [TI TPS2553公式資料](https://www.ti.com/lit/ds/symlink/tps2553.pdf)、[DigiKey採用品](https://www.digikey.jp/ja/products/detail/texas-instruments/TPS2553DBVR-1/5143331)、[ST G474 DS12288](https://www.st.com/resource/en/datasheet/stm32g474vb.pdf)。

採用統合監査完了: Claudeが端子座標・TP接続・親project/シンボル参照・BOM・上書き防止を確認し重大指摘なし。未使用の旧eFuse埋め込み定義を整理して再検査した。94部品59ネット277接続ピンPASS、ERC0。BOMの表示名/ランドも全94点で回路図とCSV/JSONの一致を確認。

2026-11-07 全ページ実線化: `tools/kicad/complete-central-local-wires.py --check` がラベル名による仮想接続を使わず全ページの配線グラフを検査する。修正前退避/追加配線/幾何検査は `local-wire-completion/`。旧フラグ方向整理スクリプトを再適用しない。
全ページ実線化のClaude監査: local-wire-completion/CLAUDE_REVIEW.md。誤接続の指摘なし。ClaudeはMCU/I2C分配/安全の3枚、Codexは9機能ページを画像確認。MCUの長い外周経路は配置改善の余地あり。配線補助スクリプトは現単一ユニット部品向けで、将来multi-unitを使う際はunit絞込みが必要。

## PCB外形（2026-11-07）

`central-board-v2.kicad_pcb`に95×60mm、角R3mm、四隅M3用φ3.2 NPTHを作成。穴縁から端まで2mm、穴中心は各辺から3.6mm、ピッチ87.8×52.8mm。外形/穴はロック済み。回路図の100部品とネットをPCBへ取込み済み（固定穴4個を含め104フットプリント）。基板内配置はユーザー作業中。未配置部品は基板右側に仮置きし、配線は未着手。検査と画像は `output/kicad-check/central-v2-outline-95x60-2026-11-07/`。

2026-11-07 PCBへの取り込み: J201は前の駆動基板と同じFTSH-105-01-L-DV-K-P（Cortex10、1=VTref/2=SWDIO/3=GND/4=SWCLK/5=GND/6=SWO/7,8=NC/9=GND/10=NRST）へ変更。J501は旧中央XT30PW-M（1=GND、2=5V_DIST）、J601は旧中央同様B2B-XH-A（1=24V_AUX_FUSED、2=GND）。既存ランドをCentralBoard.prettyへ複製。全94部品の値/ランド/DNP/回路図UUIDパスと329番号付きpadのnetを照合、未指定ランド0。監査は `output/kicad-check/central-v2-pcb-import-2026-11-07/`。旧外形のみのPCBはbefore.kicad_pcbへ退避。

取込み最終確認: KiCad標準の回路図等価性の問題0。MPN等のフィールド/BOM属性も同期。Claudeによる3端子の集中監査は指摘なし。DRC28件（ランド内クリアランス）と未配線222件は配置・配線/製造ルール確認段階の残件で、製造合格ではない。

2026-11-07 切り欠き: 保存された上辺下描きの中心付近（左端から28.3～58.3mm）に幅30×深さ5mm、左辺中央（上端から23～37mm）に高さ14×深さ3mmのUSB-Cくぼみ。内側R1。USB4085を左向き-90度、口が元左辺から約0.49mm内側になる位置へ仮配置。外形95×60/R3、四隅M3穴、他97部品/net/配線0は維持。コネクタ前方silkは切り欠きに合わせ短縮（ランド/穴は変更なし、ライブラリ差分1）。回路図等価性0、外形/穴/パッドと端の新規DRC違反0。既存クリアランス28/未配線222は残る。ケーブル樹脂/筐体/抜差し余白の実物照合は未了。検査/画像/保存前退避はoutput/kicad-check/central-v2-notches-2026-11-07/。参照GCT https://gct.co/connector/usb4085 とKiCad10 USB4085 F.FabのPCB端線（local y=6.1mm）。

2026-11-07 上辺切り欠きの追加訂正: 右への移動指示は幅拡張の意味だったため、元の左壁位置を維持し、右壁を10mm広げた壁間40×深さ5mmへ修正。壁位置は左端から18.3～58.3mm。上辺との入口交点にもR1を追加（丸み込みの上辺開口42mm）、底のR1は維持。左USBくぼみ/全部品配置/netは不変。

2026-11-07 連携/ライブラリ復旧: 回路図とPCBを単独exeで別起動していたため相互選択が無効だった。以後はこのフォルダのkicad_proを開き、同じプロジェクトマネージャーから回路図/PCBを起動する。標準フットプリントのグローバル登録が1件のみだったため、必要な標準16ライブラリをプロジェクトfp-lib-tableへ登録（KICAD10_FOOTPRINT_DIR参照、グローバル設定不変）。配置変更を保存しプロジェクトから両エディターを再起動。94実装部品のランド未指定/PCB欠落/ライブラリ実ファイル欠落は0。空欄のPWR_FLAG4個は非実装仮想シンボル。記録output/kicad-check/central-v2-link-check-2026-11-07/。

2026-11-07 USB-C手実装の実例確認: ユーザーの「やっている人がいるなら使う」という条件に対し、shabaz氏の2022-02-17の記事「Building a USB-C USB-UART Board」で同一型番USB4085-GF-Aを採用した完成写真と、はんだごて/細線はんだ/フラックス/吸取り線で組立て、リフロー不要だったとの本人報告を確認。記事は1mm以下のこて先とφ0.38mmはんだ（またはペースト）を挙げている。本基板での実装試験は未実施。既存USB4085採用を維持。出典: https://community.element14.com/technologies/open-source-hardware/b/blog/posts/building-a-usb-c-usb-uart-board

## 上半身向け5V分配（2026-11-07追加）

J507=B2B-XH-A、上挿し2極、1=5V_UPPER・2=GND_CTRL。外部XT30 J501→F506から上半身共通5Vへ給電。GHはJ502〜J505の4口でF501を共用（5V_GH）。F501/F506とも20mm管＋FUC-03A×2で、合計4クリップ。本体容量/型番はTBD、購入数はfuse-procurement.csvを参照。

回路図は実線配線、95部品/59ネット/279接続ピン照合PASS、ERC0。同ページ物理分断0。PCBにはJ507だけ追加し、既存の全オブジェクト/ユーザー配置は同一、基板右上(207.5,90)mmへ仮置き。回路図等価性0、未配線224。検査/追加前退避はoutput/kicad-check/central-v2-upper-xh-2026-11-07/。参照[JST XH公式資料](https://www.jst-mfg.com/product/pdf/eng/eXH.pdf)。

J507のClaude集中監査完了: 接続/USB分離/上半身J101とのピン順/PCB照合に指摘なし。追加前後のPCBオブジェクト完全一致検査もPASS。実機・給電電流の合格を示すものではない。結果central-v2-upper-xh-2026-11-07/CLAUDE_REVIEW.md。

## USB DFU操作用BOOT/RESET（2026-11-07追加）

SW201=BOOT、SW202=RESET。どちらもB3F-1000（6mm角、スルーホール、常開）。BOOTは3.3V→SW201→R202 1k→PB8/BOOT0へ接続し、既存R201 10kプルダウンを維持（押下時公称3.0V）。RESETはNRST→SW202→GNDで既存C203 100nFとSWD接続を維持。図面は全て実線で接続。

ROMブート条件を満たすオプションバイト設定で、USBを接続しBOOTを押したままRESETを押して放し、その後BOOTを放してSTM32CubeProgrammerのUSB DFUから書く運用を想定。ROMブートローダ対応はメーカー資料で確認したが、本基板での列挙/書込みは未検証。今回オプションバイト/Flash/FWは変更していない。PCBでは新3部品だけ基板外右上に仮置き、既存配置は維持。98回路部品＋穴4、60ネット285接続pin照合PASS、ERC0、回路図等価性0、配線0/未配線233。

保存されていたJ507のSCH/PCBランドはユーザーにより上挿しB2B-XH-Aへ変更されていたため、位置/ランドは維持し、残っていたS2B表記とBOM/MPNをB2Bへ整合。

3本目のCANは未追加。現在のG474RE/LQFP64のFDCAN1候補PA11/12はUSBと、PB8/9はBOOT0と競合する。USBと専用ハードBOOT操作を両立する方針ではSPI外付CANコントローラー等の追加検討が必要。ROS2 PCとのUSBブリッジは案で、中央V2の通信FW/ROS2ノードは未実装。

検査/変更前退避: output/kicad-check/central-v2-boot-reset-2026-11-07/。参照[Omron B3F](https://omronfs.omron.com/en_US/ecb/products/pdf/en-b3f.pdf)、[ST AN2606](https://www.st.com/resource/en/application_note/an2606-introduction-to-system-memory-boot-mode-on-stm32-mcus-stmicroelectronics.pdf)。

BOOT/RESETのClaude集中監査完了: 実pad/net、重複接点、R201/C203維持、分圧値、J507整合に指摘なし。CAN候補ピン競合の説明も確認。生成スクリプト全体と実機DFUは未監査。両エディターを同じプロジェクトから再起動し、新部品のPCB表示を確認済み。結果central-v2-boot-reset-2026-11-07/CLAUDE_REVIEW.md。

## 2026-11-07 交換式ヒューズホルダー
F501〜F505のPTCをDevice:Fuse＋Littelfuse 56000001009へ変更し、XH枝へF506を追加。ホルダー初回実装後は本体を差し替えて交換する。BOMはホルダー99回路部品を数え、本体6個はfuse-inserts-TBD.csvで別管理（まだ購入確定不可）。メーカー図面φ9.5/ピッチ5.08/リードφ0.5、標準ランド穴φ1.0を照合。
既存外形・取付穴・ユーザー配置は保持。大きくなる6個だけ基板外の2×3列へ仮置き。PCBから欠落していたJ506も基板外へ復元。最終配置・抜き差し空間・配線は未完了。検査はoutput/kicad-check/central-v2-socket-fuses-2026-11-07/、ERC0、回路図等価性0、61ネット287接続pin照合PASS。

## 過去の6本案（2026-11-07、後続の2本案へ更新済み）
F501〜F506は20mm管＋FUC-03A×2/枝へ変更。MPNはクリップのみ、parts.csvは6組の組立参照であり、購入数はfuse-procurement.csvの**12クリップ**を使う。本体6本＋任意予備6本は型番/定格TBD。メーカー図面の6.7mmピッチ・穴φ1.7でローカルランドを作成。ペア外側穴間隔20.8mmは仮値で、ストッパー/ヒューズ管実物による嵌合確認が必要。Library Loaderの接続先CSEではKangYang FUC-03Aモデル未提供、別販社表記も継続調査。
ネット変更なし、99回路部品/103ランド、61ネット287pin、355番号付きpad/317schematic nodes一致、ERC0/回路図不一致0。6組のみ基板外へ28mm横ピッチで移動。外形・穴・他部品を構造比較で保持。基板内配置/配線/本体容量は未完了。さらに安い部品候補を比較中のため、このローカルランドは製造確定データではない。

## 現在の分配構成：GH4口・交換式ヒューズ2本（2026-11-07、過去6本案を更新）
ユーザーの省スペース指定により、GH4口J502〜J505をF501共通、上半身XH J507をF506専用へ簡素化。F502〜F505とJ506を削除。回路図は4GHを1本の実線バスで分配し、フラグによる仮想結線を使用しない。供給元はユーザー申告5V5A、型番/短絡保護特性と線径は未確認。両ヒューズ容量はTBDで、5Aヒューズ採用ではない。共通F501が最細枝を保護できる条件と負荷合計との整合は要確認。
FUC-03A計4クリップ＋20mm管2本。fuse-procurement.csvは160円の価格例、任意予備2本込み240円（本体定格未選定・送料別）。F501(163,138)とF506(172.5,142.5)を90°で基板内へ配置、2組合計courtyard約364mm²/外接基板約6.4%。今回2組に関するDRC違反なし、その他の既存配置と外形/穴は保持。現基板全体DRC135/未配線228/配線0で製造可ではない。クリップ間隔/実物嵌合・抜き差し空間・線材/容量条件は未検証。
ERC0/回路図不一致0、94回路部品＋穴4=98ランド、57ネット277接続pin、335番号付きpad/307schematic nodes照合PASS。検査と変更前バックアップはoutput/kicad-check/central-v2-two-fuses-2026-11-07/。

## 現在：配置整列＋分配5Vスイッチ/通電LED（2026-11-07）
ユーザー配置を保存して、CAN2をCAN1の相対座標+14mmで整列（既存部品を移動し回路/参照を複製しない）。GH4口は2×2、I2C/pullup/LED列も統一。MCU45°と位置・USB/SWD/XT30の嵌合・95×60外形/切欠き/穴を維持。参照名は水平0.8mm、シルクの部品/文字干渉を整理。
SW501 SS-12D00G3（30V0.3A、3穴φ0.8/2.5ピッチ）はQ501 Vishay Si4491EDY-T1-GE3のゲートだけを操作し、GH4口と上半身XHの外部5VをまとめてON/OFF。J501.2=5V_DIST_IN、Q501 S1/2/3=input、G4=DIST_GATE、D5/6/7/8=5V_DIST。R50147kはS-G pullup、R5021kはG-SWcommon(pin2)、pin1GNDでON、pin3NCでOFF。USB/中央ロジックの電源は別。2026-11-20にQ501を変更。DigiKey発注品番はSI4491EDY-T1-GE3CT-ND（[Si4491EDY-T1-GE3](https://www.digikey.jp/en/products/detail/vishay-siliconix/SI4491EDY-T1-GE3/4496233)）。
D501 LTST-C170KGKT緑0805をR5031.5k経由でスイッチ後・ヒューズ前の5V_DISTに接続。DIST PWRは主幹電圧の表示で、各ヒューズの健全性表示ではない。新6部品を基板内に配置。MOSFETの12mΩ@VGS−4.5Vはメーカー確認、5A導通損失目安0.30Wは25℃参考。実銅面積での熱/突入/5A/停止復帰の検証は未実施。逆流遮断/過電流保護をMOSFETスイッチの機能とみなさない。
最終100回路部品＋穴4=104、61net295接続pin/354番号付きpad/326schematic nodes照合PASS、ERC0/回路図不一致0。同一ページは実線接続。DRC48（J101内clearance28、既存lib mismatch20）、未配線242/配線0。courtyard/edge/silk violations0。検査・プレビュー・データシートはoutput/kicad-check/central-v2-tidy-switch-2026-11-07/。ヒューズ容量・実物嵌合は従来どおり未検証。


## 2026-11-07 配線反映（2層・実機未検証）
固定配置を基に2層で配線。未配線0、回路図PCB等価性0、ERC0。921配線セグメント・109ビア（うち18個GNDスティッチ）・表裏GNDベタ2面。信号幅は基本0.20mm、細ピッチ逃げ0.15mm、標準クリアランス0.15mm。USB4085の実ランド間隔0.15mmに合わせた設計値で、ランド縮小やDRC除外は行っていない。外部5V主幹2～3mm、S/D端子は並列接続、主電流の層移動はφ0.6mm穴の並列ビア。GH端子直近は0.5mmの短い逃げを用いる。実電流/温度上昇の保証ではない。
水晶Y201とC201/C202だけ+3mm X、NRSTのC203だけ(-0.6,+3mm)移動し、HSEは表面・ビアなしで先行配線。HSE_IN合計5.52mm、HSE_OUT合計13.62mm（分岐を含む）。他の100ランドは位置/向き維持、外形/切欠き/取付穴/ネット/部品番号は維持。
USBはFull Speed用の接続で、制御インピーダンスの保証や480Mbps動作を主張しない。後段DM36.32mm/DP43.62mm（経路合計）・各2ビア、実機列挙/DFU/EMIは未検証。
最終DRCの残り20件は従来からのlib_footprint_mismatchのみ。対象20個を実ライブラリと独立照合し、パッド番号/位置/寸法/穴/形状/層に差分なし。短絡・クリアランス・銅箔端・部品外形・配線幅・シルク・thermal違反0。比較/検査/候補/退避はoutput/kicad-check/central-v2-routing-2026-11-07/。5A熱/突入、ヒューズ容量/最細線材との協調、クリップ実物嵌合は引続き未確認。配線済みでも製造承認/発注データではない。


## 2026-11-07 表シルクを用途名へ変更
ユーザー指示で104個のReferenceをF.Fabへ移し、表の部品番号表示を0にした。コネクタ用途（USB/SWD/UART/CAN1/2/I2C3/4/外部5V/GH4口/上半身/24V補助/ESTOP/COIL）、TPの測定先（USB5V/3V3/NRST/PWR_EN/EST_OK_N/GND）、LED意味（RUN/COMM/ERR/5V ON）、BOOT/RESET/分配SW・ON/OFF・2本のヒューズ用途、ESTOP端子順を計36箇所に表示。文字0.8～0.9mm、端子本体/ランドを避けて配置し、旧番号はFabで組立確認可能。
配線921線分/109ビアのUUID・ネット・座標・幅、全pad/部品位置は変更前と独立照合で同一。ベタ再計算後も未配線0/回路図等価性0、シルク違反0。DRC残りは既存ライブラリ差分20件。検査/退避/対応表/表面プレビューはoutput/kicad-check/central-v2-functional-silk-2026-11-07/。回路/ファーム変更・発注はない。

## 2026-11-07 初回試作製造データ
保存済み配線/用途シルクから、初回試作用Gerber・穴あけZIPを作成。裸基板受付用は ../../output/fabrication/central-v2-r0p1-2026-11-07/delivery/central-v2-r0p1-gerber-drill.zip 。製造条件と残る実機/嵌合確認は同フォルダREADME.txt参照。ERC0/DRCエラー0/未配線0/等価性0、既知ライブラリ警告20件は形状照合済みで残す。元CAD変更なし、発注未実施。
