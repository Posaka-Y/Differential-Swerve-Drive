# central-v2-integration — 2026-11-24

## やったこと

統合前は `7363d40`、中央ソースは `codex/central-v2-monitor` の `d60e2d4`、共通祖先は `6c3edbe`。中央側の履歴には旧版の駆動設定、F405実験、基板CADも含まれるため、USBモニターのターゲットと依存だけを選択的に取り込んだ。独立したCAN echo・I2Cプローブ診断はモニターのリンク対象外。

- モニター本体、有限駆動試験アダプター、LEDアダプター、TinyUSB設定、固定3依存のFetchContent定義、Arm C++コンパイラ探索を取り込んだ。LED共通ヘッダーには中央版の自動運転・警告表示とハンドシェイク再試行を反映。中央ターゲットは明示指定でビルドする。
- 中央はFDCAN3と追加モード、USB用割込みベクタ、専用リンカ定義を必要とする。駆動は同名FDCANドライバのRC用受信フィルタを使用するため、中央版を `firmware/central_v2_monitor/` に配置した。駆動のbuild ID算出対象である `firmware/include/**/*.h` に中央専用ヘッダーが入らない構成にした。
- 共通の `sensor_codec.c` と `sensor_v2.py` は両先端で一致。中央側の受信デコーダ試験6件を `scripts/check.sh` に追加した。CRC、符号・単位、分割欠落、boot変更、sequence wrapを含む。

## 状態と再現手順

リポジトリのルートから以下を実行。初回の中央構成時には固定リビジョンのTinyUSB、CMSIS device、CMSIS coreを取得する。

```sh
(cd firmware && cmake --preset debug -B build/central-rc100 \
  -DCENTRAL_V2_USB_MONITOR=ON -DCENTRAL_V2_RC_BENCH=ON \
  -DCENTRAL_V2_RC_POWER_HOLD=ON -DCENTRAL_V2_RC_WHEEL_LIMIT_RPM=100 \
  -DCENTRAL_V2_LED_INDICATOR=ON -DCENTRAL_V2_LED_POWER_OFF=OFF)
cmake --build firmware/build/central-rc100 --target central_v2_monitor.elf
cmp firmware/build/central-rc100/central_v2_monitor.bin \
    firmware/releases/central-v2-rc100-d60e2d4/artifacts/central_v2_monitor.bin
scripts/check.sh
```

Arm GCC 13.2.1、Debug、中央はターゲット指定の `-Os`。中央BIN 25,932 byteは保存済みreleaseと全byte一致。駆動・ODOMは統合前コミットから別ディレクトリに展開して同条件でビルドし、統合後と比較した。

| 対象 | 結果 | BIN SHA-256 |
|---|---|---|
| 中央V2 RC100 | 登録済みBINと一致 | `d2fac3ec8040e470460d67d22d591f73a56edeccd1bdf7ed9c25e50436b1ae84` |
| drive RC | 統合前後一致。3基共通のdev.14 / dffe3202 | `7f2e767ef75eccbcc126467619a699922afaa42e8f613538a1a57bf5b12887c0` |
| ODOM F405 | 統合前後一致 | `342f54d8ac06929cb89dd6ae9c0b38b3eb0e803858a463e673cf72bce5965b53` |

全ARMデフォルトターゲット、firmware-host、central-host、Python 113件、sensor-v2 6件、localization-core 15件、straight-optuna 3件がPASS（スキップなし）。検証はホストと成果物の比較まで。実機接続・書込みなし。

## 未完了・要相談・決定候補

中央V2のsemverはユーザー判断待ち。案は製品系列を `central-v2` として駆動と独立に採番し、次の開発版から `0.1.0-dev.1` を使う。同じリリースに向けた変更ごとにdev番号を進め、安定版を `0.1.0` とする。安定後の互換修正はpatch、互換機能追加はminor、1.0以降の非互換変更はmajorとする。manifestにはsemverと別にcommit、構成、BIN SHA-256を保持する。今回再現した過去の成果物は既存IDのまま追跡する。

作業ブランチ・mainへの統合はレビュー後の別作業。
