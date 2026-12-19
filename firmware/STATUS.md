# ファームウェアの現在地

更新 2026-12-19（中央V3書込み）。以下は記録上の到達点。書込み前は [公開リリース台帳](releases/CURRENT.json)、個体の書込み履歴と実機の応答を照合する。[版管理](../docs/software/FIRMWARE_RELEASE_MANAGEMENT.md)

**OB会の再開点**　[既存4版の照合と引き継ぎ](../docs/software/OB_DEMO_HANDOFF.md)を参照。上半身は12/17の `6e8ee084` が直近の実機収録版。下表の12/16以前の上半身記録にある版・サーボ極性は当時のもの。操作切替はSILで確認済み。実機は無励磁の準備段階。

| 対象 | 検証済みの範囲と次の作業 |
|---|---|
| OB会用V3 CAN更新 | 12/19、[未配備候補](../docs/software/V3_CAN_UPDATE.md)は中継付き中央 `11940922`、駆動3枚 `3742ebea`、測位 `b2dd32bf`。mini PCで配布物と4台の導入記録を照合済み。実機は下記の配備版を維持。無励磁の個別照合から再開する。 |
| 上半身・Z試験 | **実機配備済み**: 統合駆動版 `upper_rzs_drive_f405` **`5c09dce8`**（12968 B, CRC32 `7209e63c`, 12/16 安全順自動キャリブ＋3 軸手動操作・かご持ち上げ 180 s 完走）。[記録](PROGRESS.md#2026-12-16-j601サーボ動作固定とr-z-サーボ統合駆動安全順自動キャリブかご持ち上げ成功)<br>**SysID 候補（ビルド＋ホスト検証済み・実機未書込み）**: `upper_rzs_drive_f405` **`ef74ca51`**（16660 B, CRC32 `0b2a1118`, FLASH 25.42%, RAM 100304 B / 76.53%, 作業ツリー `dsd-worktrees/can-maintenance`）。共通 `axis_servo.c`＋Mode 1/4＋96 KiB トレース（250 Hz Z / 1 kHz R）＋`TRDB`/`ZGET`/`RGET` を搭載。次は mini PC で書込み→SysID 収録。[記録](PROGRESS.md#2026-12-17-上半身zrモデル同定基盤の実装と簡素化レビュー候補ef74ca51未書込み) |
| 中央G474 | **12/19、[中央V3 LED版](releases/central-v3-led-20261219/manifest.json) `7e8a5608` を書込み済み**。V2 `8506565f` を一時復元してLEDを更新後、V3へ復帰。両回512 KiB読戻し一致、履歴・校正保持。boot_id 7、定数 `0xcc9ba9fa`、動力OFF・制御世代0、LEDテーマ切替と再接続を実測。HELLOのbuild_idは0、電池電圧は未測定。V2退避はmini PCのGit外 `.local/firmware/central-v3-20261219/flash2/before.bin`。**駆動と測位は旧版でV3の運転条件未成立**。上半身はDM-USB2FDCAN別系統。 |
| 駆動G474 | 12/13に `codex/g474-can-maintenance` で3基にCANブート版 `cbc11e52` を導入。全域読戻し、原点保持、無励磁のゼロ指令各100周期を確認。以後は更新中継に対応した中央のUSB経由で更新。旧配置の汎用書込みを使わない。新版の走行は未評価。舵の位相・輪速追従とID3の停止要因は別途切り分ける。 |
| F405オドメトリ | 12/18、配備記録はdev.14（`378cf82f`、config6、boot127）。dev.12の1 kHzジャイロ積分と20 ms平均配信を継続、dev.13は撤回。横輪J4の計数急減時も姿勢validity 63。次は機構修正後の低速評価とIMU不一致の記録。新しい判定は未配備。版履歴は `claude/odom-imu-1khz` の `10d99bc`。[走行結果](../output/sim-review/odom-recal-20261218/imu-odom.md) |
| LED F303K8 | **12/19、[dev8.2](releases/led-can-xmas-dev8-2/manifest.json) `a61706eb` をCAN配備**。CRC32 `589a04e6`、12段の更新バーとDMA完了96回、STATUS受理0→1→0、再接続後0、拒否0を確認。既定は通常表示。[ROS 2切替](../docs/software/MINIPC_FIRMWARE_HANDOFF.md#led-theme)。実際の色と明るさは別途目視。 |
| 上半身 F405 | 12/15に `codex/g474-can-maintenance` のCANブートと監視版 `9010512e` を導入。J301でアプリ更新2回と全域一致。6接点は押下High、θ・Rの両端が設計と逆。別電源でJ401のZとC610を確認。設定後に監視版へ復帰。Zは受信2／返信18で再給電後も一致。C610は1。θはZを切るとACKなし、設定未変更。**逆接修正後の一括給電でも約3.41秒で電流表示25.275 Aにより停止。原因負荷の切り分け待ち**。[実測記録](PROGRESS.md#2026-12-15-上半身f405のcan更新と動力試験中断) |
| 上半身の出力 | J601はDS3225単体の小幅往復と復帰を確認。リンク接続時は未試験。J801のLEDはMCU側転送250組、目視で発光なし。原因未確定。[試験記録](PROGRESS.md#2026-12-15-上半身j801の低輝度ledテープ試験) |
| 吸引ESC | 機能別の検証／配備履歴は [ファーム履歴](PROGRESS.md) を検索する。基板の仕様と配線は [基板案内](../hardware/README.md)。 |

端末移行は [mini PC引継ぎ](../docs/software/MINIPC_FIRMWARE_HANDOFF.md)、作業制約は [ファーム作業ルール](AGENTS.md)。
