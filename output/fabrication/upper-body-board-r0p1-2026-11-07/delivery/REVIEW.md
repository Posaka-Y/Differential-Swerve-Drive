# 上半身基板 r0.1 初回試作 製造レビュー

判定：**初回試作の裸基板製造として通過。外部負荷の通電・完成機能は未検証。**

## 実データ検査

- 45×60mm/R2.5、φ2.7 NPTH穴4個は各辺から中心3mm。2層/1.6mm。取付穴・外形ロック維持。
- 回路93部品、初期実装90/DNP3。ERC Errors0/Warnings0、251接続pin照合、未配線0/回路図等価性0。PCB内MPN/値とBOMも一致。
- DRC Errors0。Warnings7はライブラリ表現差で、全padと図形の1µm精度での同等性を確認。1nm級の座標丸め、矩形/同一四角ポリゴン、Fabの参照文字の180度回転であり、形状・ピン配置の取り違えではない。除外登録で隠していない。
- 出力Gerber8層とExcellonを別パーサで読み、外形中心線45×60、PTH73/NPTH4と穴座標/径を確認。表裏の実CAM表示を目視確認。表はERR/RUN/COMM、裏は用途/極性表示。全CADソースはハッシュ固定。
- ExcellonのG90位置にパーサの書式警告が出たが、KiCad標準出力の絶対座標として正常解釈し、全穴数と取付穴座標を確認済み。

## 接続・部品レビュー

| 回路 | 確認した内容 | 根拠 |
|---|---|---|
| MCU | 手持ちSTM32F405RGT6/LQFP64はユーザー確認。電源/接地、VCAP各2.2µF、NRST/BOOT0/SWDとピン割当を照合 | [ST DS8626](https://www.st.com/resource/en/datasheet/stm32f405rg.pdf) |
| クロック | 8MHz、CL8pF、C0最大3pF、ESR最大500Ω。公称gmcrit約0.611mA/V、MCU起動gm5mA/Vに対し公称margin約8.18。実寄生/駆動電力/起動試験は未実施 | [Fox FC3BA](https://abracon.com/datasheets/Fox/FC3BA.pdf)、[ST DS8626](https://www.st.com/resource/en/datasheet/stm32f405rg.pdf) |
| ロジック電源 | LM66100のCEをVOUTへ接続、サーボはVIN側で分岐。TLV76133は1=GND/2=OUT/3=IN/タブOUT。汎用1117シンボルでも実装品はTLV76133固定。陶器出力C使用に適合 | [LM66100](https://www.ti.com/lit/ds/symlink/lm66100.pdf)、[TLV761](https://www.ti.com/lit/ds/symlink/tlv761.pdf) |
| CAN | VIO型を3.3Vへ、VCCは5V。SはGND、TXDはプルアップ。上位とモータの信号ネット独立。終端は120Ω＋開閉ジャンパ。TVSの2ライン/共通GNDを照合 | [TCAN1051-Q1](https://www.ti.com/lit/ds/symlink/tcan1051-q1.pdf)、[ESD2CAN24](https://www.ti.com/lit/ds/symlink/esd2can24-q1.pdf) |
| LED出力 | AHCTを5V給電し、NPNでOE_Nを操作。デフォルトOFF、データ/出力のプルダウンあり。出力R803は検証までDNP | [AHCT1G125](https://www.ti.com/lit/ds/symlink/sn74ahct1g125.pdf)、[MMBT3904](https://assets.nexperia.com/documents/data-sheet/MMBT3904.pdf) |
| リミット | 無電圧接点、1k直列/10kプルアップ/100nF。接点閉で公称GPIO約0.3V、接点電流約0.3mA。接点種/最低濡れ電流、配線長と耐ノイズは未検証 | 現ネットリスト・BOM。外部5V/24V入力は不可 |
| コネクタ | XH/GHの型、ピッチ、pad順とシルク対応を照合。GH横挿し型はユーザー手持ち確認。XHの3A表記はAWG22条件で、任意の細線やサーボ容量保証に流用しない | [JST XH](https://www.jst-mfg.com/product/pdf/eng/eXH.pdf)、[JST GH](https://www.jst-mfg.com/product/pdf/eng/eGH.pdf) |
| 汎用部品 | 抵抗は0805/1%/1/8W、MLCCはX7RまたはC0G。LEDは0805 Kingbrightの緑/黄/赤で確定。全31 MPNと仕様/データシートはparts-catalog/BOMに記録 | BOM内のメーカー資料リンク |

## 初回組立・通電の保留条件

1. **R602/R702/R803は買っても初期実装しない。** サーボ/ESC/LED入力閾値、実ハーネス、機器電源OFF時の逆給電を検証してから実装する。現状は外部出力が切り離されている。
2. サーボは4.8〜6.8Vとのユーザー申告のみ。型番/拘束電流/共通5V電源定格は未確認。**J601にサーボを接続する前に容量と末端電圧を確認する。** 5V入力の上限をサーボ単体の6.8Vに引き上げない。
3. 共通5V方式はサーボの短絡・電圧低下でMCUが影響を受け得る。サーボ枝の逆接/過電流保護・単独遮断を実装済みとはしない。1.5mmパターンだけで容量合格とは判定しない。
4. 初回は外部負荷を接続せずに電源/MCU/SWD/CANを確認。熱、HSE起動、実際のPWM/停止・再起動、リミット接点/ノイズを試作機で確認する。CAN終端ジャンパは物理端に必要なものだけ使用。

## 独立レビューの実施状況

ローカルClaudeへ読み取り専用の最終レビューを1回依頼したが、600秒でタイムアウトし、使用できる回答は得られなかった。自動再送なし。独立合格とは数えない。今回の通過判定はCodexの接続/メーカー資料/DRC/CAMの実施結果に基づく。以前の配線レビューは完了記録があるが、最終独立レビューの代用とはしない。
