# DualSense 手動RC 構成（600 rpm上限）

| 項目 | 確認内容 |
|---|---|
| 駆動G474 | ステア加減速FF増量版 `0.1.0-dev.14-simsync.3` / `a9ee42c4`。再ビルドしたBINは書込み済み配布物とバイト一致 |
| mini PC | `50894b2` 作業ツリーの実機試験用RCランナー、F405方位保持PI、C++ブリッジ。再ビルドしたブリッジは稼働ファイルとバイト一致 |
| 中央V2 | 現在のUSB中継版。読戻したリミッター上限1200 rpm |
| RC設定 | 車輪指令上限600 rpm。起動は15 rpm、十字キーで段階切替。Optionsで有効化、R1で走行、○で駆動電源OFF |

mini PCの既存チェックアウトから実行します。校正ファイルと仮想環境は機体側にあります。

```bash
bash .local/manual-rc/extension-config-20261210/manual_rc_600.sh --check
bash .local/manual-rc/extension-config-20261210/manual_rc_600.sh
```

起動時にRCランナーとC++ブリッジのSHA-256を照合します。無励磁チェックでは駆動3基の同一タグと各100周期のゼロ指令適用、F405姿勢166件・復号エラー0、motor_en=0を確認しました。中央側8件、RCとDualSenseの合計45件のホストテストはすべて通過。今回はビルドと無励磁確認までです。
