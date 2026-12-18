# Firmware progress アーカイブ（2026-10）

## 2026-10-22 駆動V2回路レビューからのファーム引継ぎ

- 回路のClaudeレビューに関連して読み取り確認。main.c:46はUNIT_ID=1U固定、board_io_init()はPC13入力のみで、V2のDIP PC6/PC7/PC8の内部PU/反転読取は見当たらない。同じファーム3台でのID衝突を避ける対応が必要。基板変更は不要。
- DIP読取/不正ID処理を実装するか、個体別IDを明示してビルドする。V2の5V監視は33k/22k・比0.4。既存のV1/Matek用設定・個体を混同しない。
- 今回はFWコード変更/ビルド/書込/通電試験なし。詳細はdocs/electrical/UNIT_ODOMETRY_V2_FINAL_REVIEW_2026-10-22.md。

