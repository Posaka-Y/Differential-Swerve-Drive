2026-11-06: [バッテリー監視の実装・USB仕様](communication/BATTERY_MONITOR_V1.md)。dev.4書込み確認、0x45実測あり・0x44未応答、未校正。

> 2026-10-23購入完了報告あり: [Mouser65品種の発注前照合](electrical/MOUSER_FINAL_ORDER_RECHECK_2026-10-23.md)。発注前カート税込20340円、注文番号/決済明細は未照合。次は入荷後の数量・型番照合と組立。購入状況はBOM/Mouser発注用/purchase-status.json、購買内容は65品種Excel/CSV/order-data.json。[代替6品種の仕様差](electrical/MOUSER_ALTERNATIVES_2026-10-23.md)。

> 2026-10-23部品BOM: [補充各1台＋中央/LED各3台、MCU/Teensy手持ち](electrical/PCB_BATCH_BOM_2026-10-23.md)。製造ZIPと同じフォルダのBOM/に集約。

> 2026-10-23製造ZIP4種を集約: [中央・駆動V2・ODOM V2・LED](electrical/PCB_BATCH_FABRICATION_2026-10-23.md)。

> 2026-10-23中央の再生成版: [仕様シルク・QR更新の製造データ](electrical/CENTRAL_FABRICATION_2026-10-23.md)。今回のZIPを10/22版より優先。

> 2026-10-23 LED回路図/PCB: [可読性整理・片面60×30mm配線案](electrical/LED_LAYOUT_READABILITY_2026-10-23.md)。ERC/DRC/未配線/等価性0、実機/発注前レビュー未了。

> 2026-10-23 LED現行: [XT30共通入力・3線はんだ出力](electrical/LED_SHARED_24V_INPUT_2026-10-23.md)。旧テープ外部直給電案を更新。

> 2026-10-22 駆動/ODOM V2: [Claude最終レビュー・独立検査](electrical/UNIT_ODOMETRY_V2_FINAL_REVIEW_2026-10-22.md)。両方のERC/DRC/未配線/等価性0、新規の接続ブロッカー検出なし。駆動FWの固定UNIT_IDとDIP読取対応は別途必要。

> 中央発注データ作成済み: [製造ZIP・最終Claudeレビュー](electrical/CENTRAL_FABRICATION_2026-10-22.md)。ERC/未配線/等価性0、了承済みクリアランス2件。元データ不変。実機試験は組立時に実施する。

> 中央最新保存版: 素子番号はFabへ移行済み。[シルク記録](electrical/CENTRAL_LABELS_2026-10-22.md)と[発注前確認の履歴](electrical/CENTRAL_PREORDER_REVIEW_2026-10-22.md)を参照。

> 2026-10-22中央発注前: [レビュー・未確定項目](electrical/CENTRAL_PREORDER_REVIEW_2026-10-22.md) / [コネクタ配線表](electrical/CENTRAL_BOARD_CONNECTOR_PINOUT.md)。裏面QR化・表通信表示を強調済み。DRC/ERC/未接続/等価性すべて0。電源近接配置・実物極性・製造条件の確認が残る。

> 2026-10-22中央ラベル: [用途シルクの作業記録](electrical/CENTRAL_LABELS_2026-10-22.md)。

> 2026-10-22中央配線: [4層ルーティング初稿・検証/残件](electrical/CENTRAL_ROUTING_TRIAL_2026-10-22.md)。同日のラベル作業でシルク仕上げ済み。

> 2026-10-22中央CAN: [固定120Ω・各バス1ポート化](electrical/CENTRAL_FIXED_CAN_ENDPOINTS_2026-10-22.md)。

> 2026-10-22 LED基板: [KiCadスターター](../hardware/led-can-node/README.md) / [実装差分・次作業](electrical/LED_CAN_NODE_STARTER_2026-10-22.md)。

> 2026-10-21中央追加更新: [SPI/XH上挿し・Teensy3D/かさ上げ/全48pin・VUSB1穴](electrical/CENTRAL_SPI_TEENSY_MECHANICS_2026-10-21.md)。

> 2026-10-21中央CAN終端: [スイッチ上操作化](electrical/CENTRAL_TOP_SWITCH_2026-10-21.md)。

> 2026-10-21中央電源分配更新: [1枝追加・上挿しGH2化](electrical/CENTRAL_POWER_EXTENSION_2026-10-21.md)。現行KiCad反映、ERC/等価性0。

> **作業先訂正 2026-09-29:** 現行は `hardware/central-board/central-board/central-board.kicad_pro`。22:45保存版へ移行済みで、クランプD405も `safety-1.kicad_sch` に反映済み。ERC0件。下記のcentral-board-placement対象/既存CAN4件という記載は以前の作業履歴。

> 2026-09-29中央KiCad配線の現在地：[電源・CAN以外の配線記録](electrical/CENTRAL_NONPOWER_WIRING_2026-09-29.md)。既存PDFと現在のKiCadの差、TBD境界、ERC残件を記載。

# Differential Swerve Drive ドキュメント構成

- [QF1611ファン用ESC単体試験（2026-11-25）](testing/QF1611_ESC_BENCH_2026-11-25.md)。24 Vの6ステップ実績と、センサレスFOCの始動切り分け。
- [QF1611のFOC始動・切り替え試験（2026-11-26）](testing/QF1611_FOC_STARTUP_2026-11-26.md)。12 Vの反復試験、モーター定数の再評価、一括試験の再開手順。
- [QF1611の高速6ステップ・ボール吸着試験（2026-11-26）](testing/QF1611_SUCTION_BENCH_2026-11-26.md)。30,000 rpm指令での吸着、35,000 rpmの追従、電圧・過熱による停止ログ。

- **2026-11-18設計案:** [センサーモジュールから自己位置制御への接続](control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md)。F405の融合odomと生値CANは実験済み。中央G474の位置制御、mini PC外部補正は次段階。

## 春ロボ2027 追加基板設計（2026-11-07）

- [上半身のサーボ無負荷試験とR・Z入力](../firmware/docs/UPPER_SERVO_BENCH.md)　上半身5 Vのみでの手順と停止条件。
- [上半身CANブートと6入力の診断](../firmware/docs/UPPER_CAN_MAINTENANCE.md)　J301直結、J401モーター監視、現物の端割当と試験中断の記録。
- [上半身基板 設計仕様](electrical/UPPER_BODY_BOARD_SPEC.md) / [KiCad回路図初稿](../hardware/upper-body-board/README.md)：F405仮置き、独立2バスCAN、θ/Z/R、リミット6入力、サーボ・ファン・LED。安価で入手しやすい部品を優先。9シート、製造前の未確定条件あり。
- [中央基板V2設計仕様](electrical/CENTRAL_BOARD_V2_SPEC.md)：STM32G474RE中央V2と上半身基板の暫定仕様、DigiKey優先の部品候補。旧Teensy中央基板の製造仕様とは別。

## 必読のソフトウェア設計（2026-11-03追加）

- [CAN3複数ノード欠落の原因と修正](communication/CAN3_RETRANSMISSION_FIX_2026-11-05.md): DAR/仲裁再送、独立受信比較、全3枚同時の通信検証と本番運転との差。

- [mini PC–Teensy USB操作通信の実装案](communication/MINIPC_USB_CONTROL_V1.md): DualSenseをmini PCに接続しUSBで操作。役割分担/開始停止/将来の自律走行への共通境界。

- [前回の空走制御を自作基板で再開](communication/DRIVE_CLOSED_BENCH_V1.md): 既存制御core/Flash既定を共有する最新の動作試験。raw pulseから移行済み。
- [Isaac Sim向け駆動同定ログ](communication/DRIVE_IDENT_DATASET_V1.md): 200Hz同時snapshot、SI CSV、生encoder、時刻・欠測・単位とモデル化上の限界。

- [駆動単体の有限パルス試験](communication/DRIVE_JOG_V1.md): 支持台上のwheel/steer初動、1起動1回の電流・時間制限。本番運転とは分離。

- [ソフトウェア設計ガイド](software/README.md): 公開向けの入口、仕様と実装状況。
- [運転・通信ライフサイクル](communication/OPERATION_AND_SIM_CONTRACT.md): 開始/停止、再接続、Sim-to-Realの共通契約。
- [制御・センサーデータv2](communication/DATA_MODEL_V2.md) / [機械可読台帳](communication/schemas/protocol-v2.json): 周期データの単位・時刻・有効性・分割転送とbyte配置。関連作業時必読。
- [ファームウェアと実機構成の管理](software/FIRMWARE_RELEASE_MANAGEMENT.md): 版、互換性、成果物、書込み履歴。

ユーザー指定により上記はセッション開始時の必読資料。共通開発ガイドにも登録済み。

このドキュメント群は、差動ステアユニットを「機構モジュール」「制御モジュール」「電源・安全」「基板」「ソフトウェア」のレイヤーに分けて管理する。

## 読む順番

- [Teensy USB/CANモニター・継続原点設定・CAN3単独診断](communication/TEENSY_USB_MONITOR_V1.md): USB校正と出力ロック、CAN3内部ループバック/外部比較。CAN3内部61/61・CAN2内部20/20、外部未疎通。ODOMはCANable直結で通信正常、現行I2C単独診断で0x45 ACK3/3。中央CANは未復旧。
- [駆動 原点ジグ初版](communication/DRIVE_COMMISSION_V1.md): 本番CAN FD 1M/2M/BRS・64byte状態、出力禁止の原点保存、boot/重複要求拒否とCANable FD更新。

- [ODOM推定初版](communication/ODOMETRY_STATE_V1.md) / [寸法・軸対応](control/ODOMETRY_GEOMETRY.md): 58mm輪、3輪の設計位置/実機符号、推定式、IMU、異常値・浮き/滑り疑い、v2データ出力。

- [春ロボ2027 LEDステータス表示・CAN v1](communication/LED_STATUS_V1.md): 2026-11-04ユーザー提示v0.3を優先。19表示、優先度、通信途絶/非常停止、初版書込み内容と試験CAN契約。

| 順番 | ファイル | 内容 |
|---:|---|---|
| 1 | `SYSTEM_ARCHITECTURE.md` | 全体構成、大筋、責務分担 |
| 2 | `ARCHITECTURE_DECISIONS.md` | 現時点の確定事項と未解決論点 |
| 3 | `modules/DIFFERENTIAL_STEER_MODULE.md` | 1ユニットの機構・モーター・エンコーダ構成 |
| 4 | `control/KINEMATICS_AND_RPM.md` | ギア比、rpm、トルク、順/逆運動学 |
| 5 | `control/DYNAMIC_CONTROL_PLAN.md` | 静的配分から動的配分へ進める制御計画 |
| 5.5 | `control/CALIBRATION_AND_ADAPTATION_PLAN.md` | 将来計画: CALフェーズの機構自己同定(接地対応)とLESO/LADRC負荷適応 |
| 5.7 | `control/CENTRAL_COORDINATED_CONTROL.md` | 車体協調制御: 中央ツイストプロファイラ、車体IK+FF、デサチュレーション、反転ポリシー、段階導入 |
| 5.75 | `../central_firmware/README.md` | Teensy中央制御の実装入口: ハード非依存3輪IK・共通デサチュレーション・全輪settled集約 |
| 5.8 | `control/LOAD_ADAPTIVE_CONTROL_ROADMAP.md` | 負荷適応制御: mode PIを土台にFF、摩擦補償、mode-space DOB、状態推定、必要時MPCへ進めるロードマップ |
| 5.8a | `control/UNIT_ROBUST_REDUNDANT_CONTROL.md` | 駆動ユニット基板の堅牢・冗長制御設計案（カスケード、2自由度＋規範モデル、個体同定、解析的冗長監視、WARN/STOP/TRIP）。2026-11-16、監視coreは未実装 |
| 5.85 | `control/HIGH_SPEED_STEER_GAIN_SCHEDULING_PLAN.md` | 100rpm超のステア追従: 速度帯連続gain schedule、anti-windup、モデルFF、電流引上げ条件 |
| 5.86 | `control/HIGH_SPEED_STEER_HANDOFF_2026-07-31.md` | P0 telemetry/P1 back-calculation実装、実機Kaw予備A/B、現在値と次作業の引継ぎ |
| 5.87 | `control/RESPONSE_IMPROVEMENT_PLAN_2026-09-12.md` | 組付け後の高応答化: 現行UARTと高速CANベンチの差、周期計測、軌道/FF整合、段階実装チケット |
| 6 | `communication/COMMUNICATION_NAMING_AND_IDS.md` | 中央-ユニット通信、ネット名、ID、メッセージ |
| 7 | `electrical/POWER_DISTRIBUTION_AND_ESTOP.md` | 6S LiPo x2、分電、降圧、非常停止 |
| 8 | `electrical/CARRIER_BOARD_REQUIREMENTS.md` | ユニット基板(STM32G474自作基板)の設計要件 |
| 9 | `electrical/CENTRAL_BOARD_REQUIREMENTS.md` | 中央制御ボード(Teensy 4.1)の設計要件 |
| 9.05 | `electrical/CENTRAL_BOARD_REV1_CONSTITUTION.md` | **中央基板Rev.1の最上位設計方針**。24V+USB共存、5V Logic、CAN、E-stop、24V汎用出力、発注終了条件 |
| 9.06 | `electrical/ACTUATOR_CAN_NODE_REQUIREMENTS.md` | **24VアクチュエータCANノードRev.Aの正本**。コンタクタ、汎用24V出力、保護付き小型DCモーターHブリッジの境界・部品・安全条件 |
| 9.065 | `../output/pdf/ACTUATOR_CAN_NODE_REV_A_BLOCK_DIAGRAM_AND_BOM_2026-09-17.pdf` | **24VアクチュエータCANノードA3人間レビュー図+暫定BOM**。全体電力/制御、4ch low-side MOS、DRV8251A H bridge、breakaway contactor、STOP項目を9ページで可視化（発注用ではない） |
| 9.066 | `../output/pdf/ACTUATOR_CAN_NODE_REV_A_SCHEMATIC_2026-09-17.pdf` | **24VアクチュエータCANノードA3人間レビュー回路図(部品・ピン番号付き、9ページ)**。S01全体/訂正一覧、S02電源、S03 F303K8全ピン(TIM AF付き)、S04 CAN、S05 OUT2-4、S06 DRV8251A、S07 分離式CONTACTOR_DRIVER、S08 KiCad割当/BOM、S09 ERC非検出・未確定(発注用ではない)。生成: `tmp/actuator-node/build_actuator_rev_a_schematic.py` |
| 9.07 | `electrical/LED_CAN_NODE_REQUIREMENTS.md` | **24VアドレサブルLED CANノードRev.Aの正本**。F303K、CAN、12〜24V自己給電、WS2811互換テープのローカル波形生成、電力注入境界 |
| 9.071 | `electrical/LED_ARM_CAN_NODES_INITIAL_SPEC_2026-10-18.md` | **LED/直交アームCANノードの初期仕様**。LED1m×2・データ1系統、アームのリミット6入力/PWM4出力、6S動力分配と制御/サーボ降圧の構想・未確定事項 |
| 9.08 | `electrical/LED_CAN_NODE_PART_SELECTION.md` | LED CANノードのデータシート照合済み部品と、推測禁止の未確定部品・選定停止条件 |
| 9.09 | `electrical/LED_CAN_NODE_KICAD_ENTRY_REFERENCE.md` | **LED CANノードKiCad機械転記用正本**。RefDes/ネット名/1ピン1ネット、DNP/STOP、ERC非検出の人手レビュー表 |
| 9.10 | `../output/pdf/LED_CAN_NODE_REV_A_HUMAN_SCHEMATIC_2026-09-14.pdf` | LED CANノードA3ブロック図(旧版)。9.11の回路図PDFに置き換え |
| 9.11 | `../output/pdf/LED_CAN_NODE_REV_A_SCHEMATIC_2026-09-17.pdf` | **LED CANノードA3人間レビュー回路図(部品・ピン番号付き、6ページ)**。S01全体/訂正一覧、S02電源(LMR51606/TLV761)、S03 F303K8 LQFP-32全ピン、S04 CAN+AHCTデータ出力、S05ハーネス/TP/ライブラリ割当、S06 ERC非検出・未確定(発注用ではない)。生成: `tmp/led-node/build_led_rev_a_schematic.py` |
| 9.1 | `electrical/TEENSY41_CENTRAL_PIN_ASSIGNMENT.md` | 中央Teensyの全ピン割当、socket pad対応、起動時安全状態 |
| 9.2 | `electrical/CENTRAL_BOARD_SCHEMATIC_REFERENCE.md` | 中央基板Rev.Aの責務別階層sheet、正式部品、接続、PCB制約、試験条件 |
| 9.25 | `electrical/CENTRAL_BOARD_REV1_KICAD_ENTRY_REFERENCE.md` | **中央基板Rev.1のKiCad転記用リファレンス**。シート構成・RefDes・ピン番号付き接続表・symbol/footprint・ERC非検出注意・未確定事項を具体化。2026-09-17にコンタクタを別体`CONTACTOR_DRIVER`へ分離し、中央`MOTOR_PWR_EN` 3.3V直結へ訂正 |
| 9.255 | `../hardware/lib/TEENSY41_SOCKET_FOOTPRINT.md` | Teensy 4.1一体48padソケット、列中心間15.24mm、USB側pad1/48、1mm穴と実物適合の確認条件 |
| 9.257 | `../output/pdf/CENTRAL_BOARD_REV1_SCHEMATIC_2026-09-29.pdf` | **最新・人間参照回路図（A3横15ページ、ベクター版）**。電源2〜4、Teensy5〜6、CAN7、E-stop8〜10、I/O11〜14、未確定15。GPIO4pin×4組の転記案、ボタン現物/LED実測を反映。生成: `tmp/pdfs/build_central_readable.py` |
| 9.258 | `electrical/CENTRAL_BOARD_REV1_PDF_CHANGELOG_2026-09-23.md` | 改訂PDFの変更点・出典・未確定事項。旧転記表のCAN/安全境界との差分正本 |
| 9.259 | `../hardware/central-board-placement/README.md` | 中央基板の新規KiCad階層回路図。機能別シンボル配置のみ、配線はユーザーが実施。既存中央プロジェクトとは別 |
| 9.26 | `../output/pdf/CENTRAL_BOARD_REV1_SCHEMATIC_2026-09-14.pdf` | **旧版。9.257へ更新済み。**  9.25の接続表を人が読む回路図にしたA3横8ページ。2026-09-17改訂版は3.3V ON/OFF→別体gate buffer/MOSFET→E228 24V coilの境界を明記。生成は`tmp/pdfs/build_central_board_rev1_schematic.py` |
| 9.3 | `electrical/CENTRAL_BOARD_SCHEMATIC_WITH_BOM.html` / `../output/pdf/CENTRAL_BOARD_SCHEMATIC_WITH_BOM.pdf` | オドメトリ／駆動基板資料と同形式の、中央基板1機能1ページ回路図＋注意点＋簡易BOM |
| 9.44 | `electrical/PCB_BATCH_V2_CENTRAL_PLAN.md` | 次回3基板一括発注方針、横挿しGH3 CAN、中央コイルdriver搭載案、共通部品予備数量方針 |
| 9.45 | `electrical/UNIT_ODOMETRY_V2_REQUIREMENTS.md` | **駆動/ODOM V2改版要件**。共通SWD（VTref付き）、TP、V1修正台帳、段階実装、回収/在庫、発注前接続監査。V2作業プロジェクトあり、製造未完了 |
| 9.5 | `electrical/ODOMETRY_BOARD_REQUIREMENTS.md` | オドメトリ基板(AMT102 A/B相 x3、STM32F405RGT6)の設計要件。ピン割当は`electrical/STM32F405_ODOMETRY_PIN_ASSIGNMENT.md` |
| 9.55 | `electrical/ODOMETRY_BOARD_SCHEMATIC_REFERENCE.md` | F405オドメトリ基板をA3横1枚へ転記するための配置、RefDes、接続表、ERCチェック |
| 9.56 | `electrical/ODOMETRY_BOARD_SCHEMATIC_WITH_BOM.html` / `.pdf` | unit board資料と同形式のブロック別簡易回路図＋部品名・値・KiCad Footprint・接続先BOM |
| 9.7 | `electrical/SCHEMATIC_DESIGN_OPEN_ITEMS.md` | 3基板の回路設計前に解消する未確定事項、優先度、ブロック作成順、PCB配置配線の役割分担 |
| 9.8 | `electrical/CAN_COMMON_BLOCK_PART_SELECTION.md` | 全基板共通CANブロックの正式部品、比較、回路・配置配線制約、実機確認 |
| 9.9 | `electrical/POWER_5V_COMMON_BLOCK_PART_SELECTION.md` | 5V枝保護、G474入力逆接保護、3.3V LDO、GH2、枝LEDの正式部品と熱・配置条件 |
| 9.95 | `electrical/STM32G474_MINIMUM_CIRCUIT_PART_SELECTION.md` | G474の8MHz HSE、負荷容量、VDDA/VREF+、デカップリング正式部品と配置条件 |
| 9.97 | `electrical/UNIT_BOARD_SCHEMATIC_REFERENCE.md` | ユニット基板回路図のKiCad転記用リファレンス(階層シート案、接続表、RefDes割当、ERC非検出注意点、未確定事項) |
| 9.98 | `../output/pdf/BOARD_ASSEMBLY_PROCEDURE_2026-09-21.pdf` | **駆動(unit)基板・ODOM基板の実装作業手順書(A4横9ページ)**。着手前チェック3件(ODOM U3/U7/U9の電源未接続、有鉛HASLでの印刷ブリッジ、置換部品)、Sn63Pb37(183℃)リフロープロファイル+LQFP64ドラッグはんだ、チェックリスト式実装手順、ジャンパ施工図、通電bring-up順、配置図2枚。生成: `tmp/assembly/build_assembly_procedure.py` |
| 9.985 | `../output/pdf/BOARD_FLAT_NETLIST_2026-09-21.pdf` | **駆動基板・ODOM基板のフラット結線表(5ページ)**。階層シートを潰し、製造された`.kicad_pcb`のネットリストからMCU全ピン→ネット、ネット→接続ピン、部品一覧、未接続パッド検出を出力。RefDes/ピン番号は実基板シルクと一致。生成: `tmp/assembly/build_flat_netlist.py` |
| 9.986 | `../output/pdf/UNIT_BOARD_SCHEMATIC_KICAD_2026-09-21.pdf` / `../output/pdf/ODOMETRY_BOARD_SCHEMATIC_KICAD_2026-09-21.pdf` | KiCad実回路図のPDF出力(6ページ / 5ページ)。`kicad-cli sch export pdf`。正確だが階層構成のため追いづらい。読みやすさ優先なら9.985 |
| 10 | `electrical/CARRIER_BOARD_BUILD_PLAN.md` | 基板製作の進め方、検証順序 |
| 11 | `testing/NUCLEO_BENCH_TEST_PLAN.md` | CAN-G474主試験機、CAN-L431対向ノード、NUCLEO予備での通信・差動制御実証手順 |
| 11.2 | `testing/SINGLE_MODULE_LOAD_EVALUATION_PLAN.md` | 単一モジュールの負荷ロバスト性評価: 4隅従動輪治具方針、動作包絡線、3基の個体差/搭載荷重の切分、CANableログ比較ツールと反復手順 |
| 11.3 | `testing/ODOMETRY_IMU_EVALUATION_PLAN.md` | オドメトリ+IMUモジュール評価: 6 m直動治具の記録・解析、回頭ピボット試験、センサフュージョン重み付け方針 |
| 11.31 | `../experiments/2026-11-19_swing/EXPERIMENT_CONDITIONS.md` | RS02スイング治具の旧条件: J4半径480mm、振幅25deg、速度/加速度独立比較、カスケード制御・MCU記録・実機確認済み範囲と未確認範囲 |
| 11.32 | `../experiments/2026-11-19_swing/HANDOFF.md` | **スイング次回再開入口**。低速19セット/最終OFF0A/停止ラッチ、未達項目、本番速度の再設計、剛性優先の短腕化方針 |
| 11.3a | `testing/ODOMETRY_1M_TRUST_TEST.md` | オドメトリ1m信用度テスト（ラジコン走行、判定規則固定、`odom_capture.py`/`odom_leg_analysis.py`） |
| 11.3b | `software/RUN_LOG_FORMAT.md` | 走行ログ形式v1（ランディレクトリ: 生ログ・信号CSV・AI用要約、`tools/linux/runlog.py` convert/summary/query） |
| 11.3c | `testing/AUTO_STRAIGHT_LOOP.md` | 監視付き自動直進ループ（壁＋LiDAR評価、安全条件、セッション手順、Codex引継ぎ） |
| 11.3d | `testing/TEST_SESSION_REVIEW_2026-11-22.md` | 2026-11-22直動試験の振り返りと終了記録。ID1の極性修正、40 rpm往復完走、50 rpm停止位置と次回の再開手順 |
| 11.3e | `testing/SIM_REAL_GAP_EXPERIMENT_PLAN.md` | Sim–Realギャップ縮小の実験計画（2026-12-03提案）: 接地ログの現状、方策の出力層（L1）、用途別の忠実度、段階A〜Iの試験とSim側で決める事項 |
| 11.4 | `testing/UNIT_AUTO_TUNER.md` | 単一ユニットの粗→細実機パラメータ探索、応答倍率、CSV/SVG出力、空走→接地の再探索手順 |
| 11.5 | `../firmware/docs/MATEK_CAN_G474_PORT.md` | CAN-G474へのファーム移植、ST-LINK書込み、ArduPilot参照範囲 |
| 11.6 | `testing/RC_DRIVE_TEST_2026-08-07.md` | ラジコン操作による走行成立の記録、未評価項目、次回の安全・負荷試験順序 |
| 12 | `software/MINIPC_GUI_AND_TEENSY.md` | mini PC GUI、Teensy、ユニットMCUの役割 |
| 12.2 | `software/ESP32_DUALSENSE_CAN_GATEWAY.md` | DualSense→mini PC UDP→ESP32-C3 TWAI→Teensy CAN2の配線、プロトコル、起動・試験 |
| 12.5 | `software/HOKUYO_LIDAR_SETUP.md` | mini PC上のHokuyo USB LiDARのROS 2/RViz設定と復旧手順 |
| 12.5a | software/ROS2_LOCALIZATION_AND_TRAJECTORY.md | ROS 2自己位置推定の入力・時刻・TFと始動原点XYビューアの設計 |
| 12.5b | `software/ROBOT_TF_REFERENCE.md` | 既存URDF、機体・センサーの固定TF、地図始点とODOMの座標変換、取付採寸と配信担当 |
| 12.6 | [機体中心とLiDARのTF](control/ROBOT_TRANSFORMS.md) | 全体URDFの座標変換とLiDAR移設後の高さ |
| 13 | `checklists/REVIEW_CHECKLIST.md` | 回路・制御・実装レビュー用チェックリスト |

## レイヤー構造

```text
機体全体
  |
  |-- mini PC
  |     |-- GUI
  |     |-- ログ
  |     |-- キャリブレーション操作
  |
  |-- 中央制御基板 / Teensy
  |     |-- リアルタイム制御
  |     |-- 安全I/O
  |     |-- E-stop監視
  |     |-- 各ユニットへの目標値配信
  |
  |-- 電源・安全系
  |     |-- 6S LiPo x2
  |     |-- 24V分配
  |     |-- 12V mini PC
  |     |-- 5V制御系
  |     |-- メインリレー / DCコンタクタ
  |
  |-- 差動ステアユニット x3
        |-- ユニット基板(STM32G474自作)
        |-- M3508 x2
        |-- C620 x2
        |-- AMT22 x1
        |-- 差動ステア機構
```

## 既存ファイルとの関係

過去に作成した以下のファイルは、詳細メモとして残す。

| 既存ファイル | 新体系での主な移行先 |
|---|---|
| `STEER_DRIVE_RPM_FUNCTIONS.md` | `control/KINEMATICS_AND_RPM.md` |
| `DYNAMIC_CONTROL_PLAN.md` | `control/DYNAMIC_CONTROL_PLAN.md` |
| `DIFFERENTIAL_STEER_CARRIER_BOARD_REQUIREMENTS.md` | `electrical/*`, `software/*`, `checklists/*` |

今後は新しい階層構造側を正本として更新する。

- 2026-10-21 駆動/ODOM V2発注前修正・BOM: [修正と検証記録](electrical/UNIT_ODOMETRY_V2_PREORDER_FIX_2026-10-21.md)。駆動20/ODOM30 TP、ODOM直近C・横挿しCAN、全静的検査0、各1枚分BOM。

- LED CANノード現行回路・正式部品表・検査: [LED_CAN_NODE_CIRCUIT_2026-10-22.md](electrical/LED_CAN_NODE_CIRCUIT_2026-10-22.md)。寸法は後決め、配線前。
- LED CANノード50×30mmユーザー配置の配線・検査: [LED_ROUTING_USER_LAYOUT_2026-10-23.md](electrical/LED_ROUTING_USER_LAYOUT_2026-10-23.md)。未配線/等価性/電気的DRC0、シルク等180件残。

## ファイル管理と公開

- [ファイル管理・公開ルール](FILE_MANAGEMENT.md): 保存先、命名、mini PCのローカル情報、端末切替。
- [公開前チェックリスト](checklists/PUBLIC_RELEASE_CHECKLIST.md): 配布対象、権利、履歴、manifest、検証範囲。

- [CANable暫定手動運転](communication/CANABLE_RC_V2_BENCH.md): 既存v2軌道/COMMIT、直結bench handshake、外部電源・50Hzの範囲。

- [直進試験の最適化と制御レビュー](testing/STRAIGHT_CONTROL_OPTIMIZATION.md) — Optuna、独立評価、エージェントレビュー
