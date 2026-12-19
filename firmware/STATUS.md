# ファームウェアの現在地

更新 2026-12-19（中央V3書込み）。以下は記録上の到達点。書込み前は [公開リリース台帳](releases/CURRENT.json)、個体の書込み履歴と実機の応答を照合する。[版管理](../docs/software/FIRMWARE_RELEASE_MANAGEMENT.md)

**OB会の再開点**　[既存4版の照合と引き継ぎ](../docs/software/OB_DEMO_HANDOFF.md)を参照。上半身は12/17の `6e8ee084` が直近の実機収録版。下表の12/16以前の上半身記録にある版・サーボ極性は当時のもの。操作切替は次回実装する。

| 対象 | 検証済みの範囲と次の作業 |
|---|---|
| 上半身・Z試験 | **実機配備済み**: 統合駆動版 `upper_rzs_drive_f405` **`5c09dce8`**（12968 B, CRC32 `7209e63c`, 12/16 安全順自動キャリブ＋3 軸手動操作・かご持ち上げ 180 s 完走）。[記録](PROGRESS.md#2026-12-16-j601サーボ動作固定とr-z-サーボ統合駆動安全順自動キャリブかご持ち上げ成功)<br>**SysID 候補（ビルド＋ホスト検証済み・実機未書込み）**: `upper_rzs_drive_f405` **`ef74ca51`**（16660 B, CRC32 `0b2a1118`, FLASH 25.42%, RAM 100304 B / 76.53%, 作業ツリー `dsd-worktrees/can-maintenance`）。共通 `axis_servo.c`＋Mode 1/4＋96 KiB トレース（250 Hz Z / 1 kHz R）＋`TRDB`/`ZGET`/`RGET` を搭載。次は mini PC で書込み→SysID 収録。[記録](PROGRESS.md#2026-12-17-上半身zrモデル同定基盤の実装と簡素化レビュー候補ef74ca51未書込み) |
| 中央G474 | **12/19、正本V3 `central-v3-usb-20261219`（最終 SHA-256 `aac8c4ee`、水晶16 MHz、LED表示対応）を書込み済み**。Astraレビュー2回分を反映（足回り・上半身の確認付きインタロック、DFU対象のUSBパス固定・ジャーナル保持、コイル端子確認）とTIME_SYNC打刻修正を含む。2・3回目はV3自身の1200 bps DFU入口で書込み、全域読戻し一致。HELLO・定数ハッシュ一致、`op_state 0 / motor_en 0`、boot_id 6。LED F303への状態表示（V2のled-bench/1、LEDファーム変更なし）を含む。LEDの実表示は未確認。R1解放ラッチ・NMI安全停止・水晶喪失通知（degraded 0x4000）を含む。上半身の排他は再レビューで上半身側の適用確認が必要と判明し、上半身はUSB-CAN別系統で動かす方針（12/19）。HSIでは時刻同期が悪化（速度差114 ppm）したため水晶Y201由来の16 MHzに変更し、同期残差は72 s間0〜526 µs。ARM・通電は未試験、駆動・測位・上半身は旧版。V2 `8506565f` の全Flash退避はmini PCの `.local/firmware/central-v3-20261219/flash2/before.bin`（戻すときは `flash_central_dfu.sh --restore`）。 |
| 駆動G474 | 12/13に `codex/g474-can-maintenance` で3基にCANブート版 `cbc11e52` を導入。全域読戻し、原点保持、無励磁のゼロ指令各100周期を確認。以後は中央USB経由で更新。旧配置の汎用書込みを使わない。新版の走行は未評価。舵の位相・輪速追従とID3の停止要因は別途切り分ける。 |
| F405オドメトリ | 12/18、配備記録はdev.14（`378cf82f`、config6、boot127）。dev.12の1 kHzジャイロ積分と20 ms平均配信を継続、dev.13は撤回。横輪J4の計数急減時も姿勢validity 63。次は機構修正後の低速評価とIMU不一致の記録。新しい判定は未配備。版履歴は `claude/odom-imu-1khz` の `10d99bc`。[走行結果](../output/sim-review/odom-recal-20261218/imu-odom.md) |
| LED F303K8 | 12/13にdev7（cbd9aac1）をCANで配備。基板3灯に加えて機体テープを全5宛先の更新表示に使用。LED自身の再配信2回で青バー全12段、DMA、CRCと表示15復帰を確認。上記ブランチの `firmware/docs/CAN_UPDATE_WAVE.md` を参照。 |
| 上半身 F405 | 12/15に `codex/g474-can-maintenance` のCANブートと監視版 `9010512e` を導入。J301でアプリ更新2回と全域一致。6接点は押下High、θ・Rの両端が設計と逆。別電源でJ401のZとC610を確認。設定後に監視版へ復帰。Zは受信2／返信18で再給電後も一致。C610は1。θはZを切るとACKなし、設定未変更。**逆接修正後の一括給電でも約3.41秒で電流表示25.275 Aにより停止。原因負荷の切り分け待ち**。[実測記録](PROGRESS.md#2026-12-15-上半身f405のcan更新と動力試験中断) |
| 上半身の出力 | J601はDS3225単体の小幅往復と復帰を確認。リンク接続時は未試験。J801のLEDはMCU側転送250組、目視で発光なし。原因未確定。[試験記録](PROGRESS.md#2026-12-15-上半身j801の低輝度ledテープ試験) |
| 吸引ESC | 機能別の検証／配備履歴は [ファーム履歴](PROGRESS.md) を検索する。基板の仕様と配線は [基板案内](../hardware/README.md)。 |

端末移行は [mini PC引継ぎ](../docs/software/MINIPC_FIRMWARE_HANDOFF.md)、作業制約は [ファーム作業ルール](AGENTS.md)。
