# 中央電源シートの描き直し（2026-10-18）

ユーザー指定: 電源系はラベル接続が多く追いづらいため描き直す。CANは分かりやすいため維持する。

## 反映先・表示方針

- 現行 `hardware/central-board/central-board/power_input.kicad_sch` を更新。
- 上段左に外部5V入力・U101、上段右にUSB入力・U102を配置。両OUTから中央の共通5Vバスへ連続配線し、下段のF201〜F206へ分配する。
- F205→D101→VINとVUSB→D102→VINを線で描き、USB→U102→共通5Vの経路と区別する。
- U101/U102の図形を入力左・出力右へ統一。電気的ピン属性・番号は維持し、専用ローカルライブラリ `CentralPowerReadable.kicad_sym` と `sym-lib-table` に登録。共有ライブラリは変更しない。
- GND記号の重複する名前表示は非表示とし、全てGND_CTRLであることを凡例に明記。シート間端子、各枝のネット名、離れた外部5V検出にはラベルを残す。
- CAN3枚・トップ/Teensy・安全回路・I/O・PCB・プロジェクトERC設定は変更なし。

## 確認

- 変更前後の全128ネットで、ネット名とRefDes/pin接続集合が一致。
- 全152実部品のValue・Footprint・識別子が一致。電源シートの実部品50個を維持。
- 現行プロジェクトの最終ERC: error 0 / warning 0。除外設定は変更しない。
- KiCad SVGをPNG化して表示確認。KiCad直接出力の全7ページPDFも保存。
- 証跡: `output/kicad-check/central-power-redraw-2026-10-18/`（変更前退避、candidate、verification.json、final/のERC・SVG・PDF、power-after.png）。
- 作業環境のPowerShell実行ポリシーでcheck.ps1が実行できなかったため、同スクリプト内と同じkicad-cliのERC/PDFコマンドを直接実行した。CLIのレジストリ設定保存警告は出たが、コマンドは成功し出力を確認した。

## 現在の状態・次の作業

今回の変更は回路図の表示整理。F401/F402の保護選定、C101/C104の正式品、J102のVUSB引出し、コネクタの正式品照合、実測・PCB帰路検証は残件。部品採用や電源動作の再設計は実施していない。

生成スクリプト `tools/kicad/redraw-central-power-2026-10-18.py` は今回の退避版から比較用candidateを作る専用スクリプト。今後ユーザーが編集した現行版へそのまま再適用しない。
