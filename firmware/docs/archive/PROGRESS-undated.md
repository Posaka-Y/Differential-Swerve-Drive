# Firmware progress アーカイブ（undated）

## 現在の実機状態

- Flashには本プロジェクトのB1→LD2ファーム(Debugビルド)が書き込み済み。ベリファイ・リセットまで確認。
- 人手での実機動作確認(B1を押している間だけLD2点灯、RESET後も維持)が未実施。

## 未完了・次の作業

1. RESET後もB1を押している間だけLD2が点灯することを実機で確認する(人手)。
2. エンコーダはAMT22で確定(絶対値SPI、5V、Mode 0、≤2MHz、バイト間2.5µs/リード間40µs/CS解放前3µs、上位2bitチェックビット)。詳細は `docs/electrical/CARRIER_BOARD_REQUIREMENTS.md` 参照。全信号3.3V直結でよい。
3. AMT22のSPI読み取りを実装する(`docs/BOARD_BRINGUP.md`の段階テスト準拠)。
4. ~~搭載ボードを確定する~~ → **2026-07-02時点ではNUCLEO-G474RE、2026-07-06に主試験機をMatek CAN-G474へ変更。** 中央通信の2バスCAN構成は維持し、NUCLEOは予備とする。startupファイルは `startup_stm32g4xx.s` にリネームし、CMakeLists更新済み。
5. FDCAN1/FDCAN2のピン割当をCubeMXで確定し、morphoに出ていることを確認する(`docs/electrical/CARRIER_BOARD_REQUIREMENTS.md`参照)。

## 環境上の注意

- 現セッションでは`.git/index`が読み取り専用で、Gitコミットを作成できなかった。
- firmware、`.vscode`、`.gitignore`の変更はワークツリーへ保存済み。
- CADや既存docsの別作業変更は今回のfirmware作業へ含めないこと。

