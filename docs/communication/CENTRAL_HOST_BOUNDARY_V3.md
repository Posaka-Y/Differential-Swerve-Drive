# 中央リアルタイム制御・ホスト境界仕様 v3（正本ファーム削減＋ROS 2ハイブリッド）

**試験・判定変更前に必読**　[試験を進めるための判断方針](../testing/TEST_POLICY.md)。

作成: 2026-12-19  
状態: **設計契約書（初版・実装前レビュー対象）**  
上位正本: [運転・通信ライフサイクル](OPERATION_AND_SIM_CONTRACT.md) / [データ仕様v2](DATA_MODEL_V2.md) / [確定事項](../ARCHITECTURE_DECISIONS.md)

本書は、以下2つの目的を同時に固定する**実装前契約書**である。

1. 現行の断片化・過剰化した4基板ファームウェアとPC側制御を整理し、**中央G474を200 Hzリアルタイム制御の主役とする正本アーキテクチャ**へ移行する。
2. 中央G474とmini PCの間に**単一のクリーンな境界（時刻同期・軌道チャンク・状態配信）**を切り、mini PC側の上位処理（LiDAR `urg_node2_nl`・カメラ・定位・計画・`rosbag2`・Foxglove）を**薄いROS 2 Jazzyブリッジ1本**で接続可能にする。

---

## 1. レイヤー責務とリアルタイム境界

**原則: マイコン側（STM32群）は非ROS 2（ベアメタル C/C++ + FDCAN/USB）を維持し、micro-ROSは導入しない。**  
**mini PC側（ROS 2 Jazzy）は非リアルタイムの上位処理に徹し、200 Hz追従や安全停止の責務を持たない。**

```mermaid
flowchart LR
  subgraph Host["mini PC (Ubuntu / ROS 2 Jazzy 非RT)"]
    Lidar["urg_node2_nl (/scan)"]
    Cam["camera / perception"]
    Loc["dsd_localization (map→odom)"]
    Plan["dsd_planner (20-50Hz チャンク生成)"]
    Teleop["dsd_teleop (DualSense入力のみ)"]
    Bag["rosbag2 / Foxglove / RViz2"]
    Bridge["dsd_central_bridge (薄いROS2アダプタ)"]
    SDK["dsd_link (純C++/Python バイナリ通信・TIME_SYNC)"]
  end

  subgraph RT["リアルタイム制御層 (STM32 ベアメタル・非ROS 2)"]
    Central["中央 V2 G474 (200Hz主役)\n時刻基準 / 状態機械 / 再ARMコイル\nチャンク評価 / Twist+dTwist IK\n3輪FK+ODOM+IMU整合監視・縮退融合"]
    Drive["駆動 G474 ×3 (1kHz)\nモード座標PI / FF受容 / 局所保護"]
    Odom["測位 F405 (1kHz計測)\n軽量CAN1配信 (帯域~13%)"]
    Upper["上半身 F405 (250Hz-1kHz)\naxis_servo / 安全順ホーミング / 干渉ガード"]
  end

  Lidar --> Loc
  Lidar --> Cam
  Loc --> Plan
  Cam --> Plan
  Plan -->|"/cmd/trajectory_chunk"| Bridge
  Teleop -->|"/cmd/teleop_twist /mode_req /upper_goal"| Bridge
  Bridge <--> SDK
  Bridge -->|"/odom TF /imu /drive /upper /safety"| Bag
  Bridge -->|"/odom TF"| Loc

  SDK <==>|"USB CDC (host-bin/3)\nCOBS + CRC16"| Central
  Central <==>|"CAN3 FD (DATA_MODEL_V2)"| Drive
  Central <==>|"CAN1 Classic (Compact v2b)"| Odom
  Central <==>|"CAN1 Classic (Compact v2b)"| Upper
```

### 責務分離の鉄則（禁止事項）
- **mini PC（ROS 2 / Python）でやってはいけないこと**
  - 200 Hzの位置・速度フィードバック追従（`trajectory_follower.py` のPC側制御は廃止し中央へ移管）
  - 3輪IK、輪ごとの舵角プロファイル生成、輪ごとのcos補償（`canable_rc_bridge.cpp` 相当は廃止）
  - PC受信時刻（`time.time()`）をセンサー取得時刻として扱うこと
  - 複数プロセスがUSB・CANを同時オープンすること（ハードウェア窓口は `dsd_link` / `dsd_central_bridge` 1本のみ）
- **駆動G474でやってはいけないこと**
  - 軌道形状の独自変更・独自ランプ・中央と重複するcos補償（駆動側は安全閾値超過による停止保護のみ）
  - CAN自動再送で回復するTEC+1回での即時 `JOG_BUS` 停止

---

## 2. 単一正本定数（WP0: `config/robot_constants.json`）

車輪径（32.5 / 33.6 / 34.0 mm）や座標向きの分裂を根絶するため、機体物理定数の唯一の正本を **`config/robot_constants.json`** に置く。C/C++ヘッダ（`generated/robot_constants.h`）およびPythonモジュール（`dsd_constants.py`）はここから生成または単一検証し、ソース直書きを禁止する。

### 座標系基準（REP-103 統一）
- **`base_link`（制御・ROS 2・中央コア共通）**: `+X` 前、`+Y` 左、`+Z` 上、`+yaw` 反時計回り（右手系）。
- 旧設計図の座標（`+Y` 前、`+X` 左）やURDF内部オフセットとの変換は `config/robot_constants.json` のみに定義し、各ファーム・ノードに散在させない。

### 正本に含める必須項目
| グループ | 項目 | 備考 |
|---|---|---|
| `frame_convention` | `rep103` (`+X fwd, +Y left, +Z up`) | バージョン・ハッシュ付き |
| `drive` | 3モジュール座標 `(x_m, y_m)`、公称車輪半径 `0.0325 m`、ギア比（`drive_ratio`, `steer_ratio`）、計画モータ上限 `rpm`、各輪実効半径補正（デフォルト `1.0`） | 接地実測での個別校正は別ファイル `calibration_override` として分離 |
| `odometry` | J4/J5/J6 座標（制御座標へ変換済み）、公称径 `0.058 m`、`8192 count/rev`、各輪符号、`imu_link` 位置（`base_link` 基準）と軸回転（IMU `+X=左, +Y=前, +Z=下` → `base_link`） | [ODOMETRY_GEOMETRY.md](../control/ODOMETRY_GEOMETRY.md) 2026-12-18確定値に準拠 |
| `upper_body` | Z/R/θストローク、安全順ホーミング順（`Z_max → R_min → Z_min`）、Z-R干渉ガード曲線、J601サーボ極性（`close=500 us`, `open=1600 us`）、リミット極性 | 実測値をファーム初期値へ直結（ホスト `SPAR` 上書き廃止） |
| `safety_limits` | 通信期限（操作入力 `150 ms`、COMMIT `50 ms`、チャンク枯渇減速）、過速度、過電流、TEC異常閾値 | 設定構造体で差し替え可能（骨格と分離） |

---

## 3. 中央 ⇄ ホスト USB 境界仕様（`host-bin/3`）

### 3.1 物理・フレーミング
- **トランスポート**: USB CDC（中央V2既存USB）
- **フレーミング**: **COBS（0x00区切り）＋ Header（8 B）＋ Payload（可変、最大240 B）＋ CRC-16/CCITT-FALSE（2 B）**
  - テキストJSON Lines（`MINIPC_USB_CONTROL_V1`）のパース負荷・浮動小数点桁落ち・行バッファ破綻を排除。
  - パース失敗・CRC不一致はカウントのみ記録し、制御状態を変えない。

```c
// 8-byte common header (little-endian)
typedef struct __attribute__((packed)) {
    uint8_t  version;      // 3 (host-bin/3)
    uint8_t  msg_type;     // enum HostMsgType
    uint16_t seq;          // sender monotonic sequence
    uint16_t payload_len;  // bytes (<= 240)
    uint16_t flags;        // bit0: requires_ack
} host_hdr_t;
```

### 3.2 時刻同期契約（`TIME_SYNC`）
- **時刻のマスターは中央G474の単調時計 `central_time_us`（`uint64_t`、1 µs分解能）**。
- ホストは起動時および1 Hz周期で `TIME_SYNC_REQ(host_tx_ns)` を送り、中央が `TIME_SYNC_RESP(host_tx_ns, central_rx_us, central_tx_us)` を即返答する。
- ホスト側 `dsd_link` は最小RTTサンプルを用いたアフィンフィルタ（オフセット＋微小ドリフト補正）で `central_time_us ↔ host_monotonic_ns`（およびROS 2 `Time`）を変換する。
- **合格条件**: USB往復の非対称・ジッタ下で同期残差 **1 ms以下**（4.27 m/s走行時でも4.3 mm未満）。

### 3.3 メッセージ一覧（最小集合）

| `msg_type` | 方向 | 周期 | 役割 |
|---|---|---|---|
| `0x01 HELLO` | 双方向 | 接続時 | 役割・FWビルドID・`constants_hash`・`central_boot_id`・`control_epoch` 照合 |
| `0x02 TIME_SYNC_REQ / RESP` | 双方向 | 1 Hz | 4タイムスタンプ時刻同期 |
| `0x10 MODE_REQ` | Host → Central | イベント | `ARM` / `RUN_TELEOP` / `RUN_TRAJ` / `STOP` / `CLEAR_FAULT` / `RUN_PROBE=6`（床上試験限定、Ready・中立から旋回のみ、静止後に有効な軌道とR1でRUN_TRAJへ移行可）（エッジ要求のみ、押しっぱなし・再接続自動開始禁止） |
| `0x11 TELEOP_INPUT` | Host → Central | 50 Hz | 手動操作の最新サンプル（`sample_seq`, `connected`, `r1`, `l1`, `options`, `circle`, `neutral`, `vx`, `vy`, `omega`）。150 ms途絶で減速停止 |
| `0x12 TRAJECTORY_CHUNK` | Host → Central | 20〜50 Hz | **時刻つき軌道チャンク**（中央時刻 `t0_us` 起点で50〜150 ms先までをカバーする2〜4区間多項式） |
| `0x13 UPPER_GOAL` | Host → Central | 20 Hz/イベント | 上半身目標（Z/R/θ位置・速度上限・グリッパー開閉・ホーミング要求） |
| `0x14 LED_THEME` | Host → Central | 有効時5 Hz、変更時 | 独立したseq u32とtheme u8（0 通常、1 クリスマス）。HELLO成立後、連番は1始まりで単調増加。重複・不正値・予約フラグを拒否。更新から600 msまたは再結合で解除。走行、上半身、入力期限に影響しない |
| `0x16 POLARITY_SET` / `0x8d POLARITY_ACK` | Host ↔ Central | 静止時 | boot・epoch・state_us（各LE u64）とmask（u8、0〜7）。Readyで照合し、受理時は同じ組を返信。電源OFFで消失するため、床上試験では検証済みの値も毎回再送し、今回のACK後に試験原点を取得する。 |
| `0x80 STATE_FAST` | Central → Host | 100 Hz | `central_time_us`、融合pose/twist（odom基準）、状態機械、`motor_en`、異常/縮退フラグ、適用中チャンクseq |
| `0x81 DRIVE_STATE` | Central → Host | 50 Hz | 駆動3輪の舵角・輪速・指令電流（符号付きmA）・状態・異常理由・CANエラー統計（TEC/REC/Bus-Off） |
| `0x17 TRACE_ENABLE` / `0x18 TRACE_STARTS` | Host → Central | 1回 | R11。中央bootのみで詳細記録、boot・次epochで発進窓予約。給電しない。 |
| `0x19 TRACE_FULL` | Host → Central | 1回 | OFFで中央boot・次epoch各LE u64を指定。運転開始なし。 |
| `0x91 TRACE_TICK` / `0x95 TRACE_SHORT` | Central → Host | 計200 Hz | R11。詳細200 B、短縮128 B。制御出力・適用番号と実測を記録。 |
| `0x93 TRACE_POWER` / `0x96 TRACE_STATUS` | Central → Host | 10 Hz | R11。INA状態と低優先USB FIFO統計。 |
| `0x94 TRACE_GROUP` | Central → Host | 可変 | R11。最大240 B、種別・長さ・データの繰り返し。 |
| `0x97 TRACE_TX` | Central → Host | 失敗時・成功最大更新時 | yaw6r6tx以降。記録専用、単独またはTRACE_GROUP内の60 B。CAN3の送信結果。 |
| `0x92 TRACE_CAN` | Central → Host | 可変 | R10。中央受信µs u64、標準CAN ID u16、長さu8、FR01データ。詳細は[正本収録](../testing/V3_FULLRATE_CANONICAL.md)。 |
| `0x8E MOTOR_FEEDBACK` | Central → Host | 最大50 Hz | R9で追加。新規CAN標本のある周期のみ。対応する0x81と中央時刻が同一。 |
| `0x8F CONTROL_DIAG` | Central → Host | 2 Hz | R14から。LE 40 B（`<QI7f`）。time_us、gains_hash、kp_xy、kp_yaw、kd_xy、kd_yaw、max_corr_v_mps、max_corr_omega_rad_s、feedback_taper_mps の順。HELLOと既存フレームは変更なし。正本のハッシュと7値を照合し、1.5秒以上未受信または旧版は未報告。不一致・未報告は表示のみで始動判定には使わない。 |
| `0x82 IMU_ODOM_RAW` | Central → Host | 50〜100 Hz | ODOM 3輪速度・IMU生加速度/角速度・品質フラグ・3者整合残差（影モード検証＆rosbag解析用） |
| `0x83 UPPER_STATE` | Central → Host | 50 Hz | Z/R/θ実測・リミット・グリッパー・干渉ガード状態 |
| `0x84 POWER_DIAG` | Central → Host | 10 Hz | INA228 2系統V/I、USB/CANドロップ数、各ノードFW版・稼働率 |
| `0x85 LED_DIAG` | Central → Host | 10 Hz | 時刻µs u64、LEDタグ u32、session・確認済みSTATE連番・STATUS経過ms 各u16、表示ID・link flags・拒否数・要求テーマ 各u8。受信不明は表示255、経過65535、タグ不明は0。ホストはUSB診断停止分も含めSTATUSから500 msで受理表示を失効させる。詳細は[LED仕様](LED_STATUS_V1.md) |

#### 2026-12-19　V3の任意ビルド `--can-relay`

| type | 内容（LE） |
|---|---|
| 0x20 CAN_MAINT | Host→中央、54 B。central_boot u64、key・request・subscription 各u32、unit・op 各u8、UPD1 32 B。Open 1、Keep 2、Identify 3、Transfer 4、Close 5。 |
| 0x90 CAN_MAINT_RX | 中央→Host、時刻µs u64、key・request u32、CAN ID u16、unit・長さ u8、dataは通常0〜64 B。中継r2以降のID 4・0x304に限り、14断片から復元した68 Bを転送する（同一連番・順序・20 ms未満・CRC32一致、最大10 Hz、ホストでもCRC照合）。ID 0・長さ0はコイル解放確認を伴う応答。 |
| 0x86 PEER_DIAG | 中央→Host、10 Hz、57 B。時刻µs u64、boot u64×4、tag u32×4、照合mask u8。順に駆動1〜3、測位。 |

- HELLO成立、運転世代0、当該起動で操作入力なし、Off、クロック・停止回路正常、コイルODR/IDRともLowが前提。非ゼロkeyと宛先を固定し、requestは1から増加。Keepは200 ms、1,200 msで中継失効。異常・宛先変更・運転入力・終了後は再HELLO。整備中は推定に測位フレームを流さず、新たな有効ペアを待つ。既存の推定器異常は保持する。
- 駆動ID 1〜3は標準FD+BRSの0x410+ID（PREPAREと共有、末尾UPD1）と0x5D0+ID、測位ID 4はClassicの0x6B4と0x6D4。測位は32 B＋CRC32下位3 Bを0xE0〜E4で分割する。旧版の識別購読JG1/OD2を除き、転送はINFO、BOOT、BEGN、DATA、DONE、RUN!のみに限定。各フレームの送信完了を確認し、端子異常やタイムアウト時はその送信スロットに取消要求を出す。送信済みフレームを取り消すことはできない。
- 駆動HELLO 0x400+IDはboot、tag、版3、定数ハッシュ、ID、校正/AMT/休止、自己検査。測位は0x6C4にtag、版3、config8（旧版7）、WHO_AM_I、自己検査、0x6F4にboot u64。250 ms周期で1秒未満を要求。駆動STATEのboot、測位の新しい有効サンプルと合わせて照合する。[配信・復旧](../software/V3_CAN_UPDATE.md)

#### 2026-12-19　中央の受信と駆動3局の診断（中継r7）

中央G474は論理CAN1（測位、FDCAN3のIRQ 88）と論理CAN3（駆動、FDCAN2のIRQ 86）のFIFO0を別々の割込みで読む。ハードウェアのFIFOは各3枠。各割込みでは最大3件を読み、取り出した時点の中央時刻と一緒に各系統の16枠のキューに入れる。アプリは割込み時刻で鮮度を判定し、10 ms以上滞留したものを破棄する。欠落の指標はRF0Lの検出回数・キュー満杯による破棄・期限切れ破棄の合計で、CAN上の全欠落数は分からない。[ST RM0440のFIFO](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=1972)・[割込みの割当て](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=2001)

中央から10 Hzで `0x8a DRIVE_LINK_DIAG`（51 B）を送る。時刻µs u64、駆動側の受信消失指標u32、各輪の状態連番の抜け累計u32×3、正常なHELLOからの経過µs u32×3、状態からの経過µs u32×3、不一致理由u8×3。順番は各配列ともU1・U2・U3。未取得の経過はUINT32_MAX。不一致のビットは1がHELLO未取得／形式異常、2がHELLO期限切れ（1秒）、4がタグ相違、8が起動番号未確定／相違、16が状態期限切れ（30 ms）。連番の抜けだけで物理層や原因局を特定しない。

#### 2026-12-19　旋回試験の選択（実機の動力試験は未実施）

USB `0x15 ROTATION_SETUP` は54 B。中央boot、開始前epoch、駆動3局と測位のbootを順にu64、試験nonceをu32、段階と反転マスクを各u8で渡す。中央OFF・全4局一致のときに選択する。選択だけでは電源は入らない。`0x89 ROTATION_STATUS` は32 B。中央時刻µs u64、nonce u32、段階・進行状態・反転マスク・異常番号を各u8、接線のローカル角度3つと基準輪速rpmを各f32で返す。詳細は[旋回試験](../testing/V3_ROTATION_TRIAL.md)。

#### 2026-12-19　初回の送信破棄（未配備の中継r8・測位config8 r4）

配備済みのr7・r3との差分。測位の自動再送は無効。同一の計測枠の同じ8 Bだけを再要求する。最初の送信要求からの時間を使い、仲裁負けだけなら440 µs未満で最大2回、送信エラーを含めば350 µs未満で最大1回とする。警告・パッシブ・バスオフ、メールボックス使用中、取消中、次枠への移行後は再要求しない。600 µsでの取消要求、100 Hz配信、中央の30 ms判定、ホストの20 ms上限を維持する。440 µsは取消前に160 µs以上を残す設計値で、実バスでの成功を保証しない。[ST RM0090の送信状態](https://www.st.com/resource/en/reference_manual/dm00031020-stm32f405-415-stm32f407-417-stm32f427-437-and-stm32f429-439-advanced-arm-based-32-bit-mcus-stmicroelectronics.pdf#page=1105)

- `0x374` の4個の起動累計は各65535で飽和し、周回で0件に戻らない。中央は照合済みの起動世代で受けた1秒未満の診断を要求する。未受信・期限切れ・最終破棄ありでは始動できず、動力投入中の異常は停止する。再接続や同じ起動番号のゼロ報告で破棄を解除しない。
- F405は初回破棄時だけ記録を固定する。次の空き枠から `0x375`（Classic CAN、DLC 8）で約250 msごとに再掲する。0〜1 Bは最初の送信要求から失敗確認までのµs（u16、65535で飽和。未投入は0）、2 BはXYから始まる組の連番、3 Bは上位4ビットが理由、次の2ビットが再要求回数、下位2ビットがIDから0x300を引いた値。4〜7 BはTSR下位8ビット、ESR下位8ビット、TEC、RECの順。理由は1が使用中、2がバス状態、3が取消、4が次枠、5が失敗種別不明、6が回数上限、7が時間上限。
- 中央からの `0x8b ODOM_TX_FAULT`（24 B）はその通知の中央初受信時刻µsと測位起動番号（各u64）、続いて上記8 B。時刻は送信失敗の発生時刻とは異なる。中央が後から起動した場合にも測位の保持内容を取得できる。ホストの診断名は `odom_tx_fault_*`。IMUまたは測位の推定異常 `0x87` と区別する。
- 測位で前回送信後に新しいIMU標本がない、または10 ms以上古い場合、`0x303` の角速度をINT16_MINとする。中央は直前のWHEELS以前のXY・YAW・IMUを次の組に使用しない。連番255から0への遷移は有効。

#### 2026-12-19　測位の送受信診断（中継r5〜r7・測位config8 r3）

- 測位は1 kHzの標本間で送信完了を確認する。自動再送は無効のまま。計測4種（0x300〜303）で送信失敗が確定し、送信開始から350 µs未満で、メールボックスが空かつ警告・パッシブ・バスオフの各フラグが0の場合のみ、同じ内容を1回再送する。600 µs以上の未完了要求は取り消す。送信中の取消は完了を保証しない。版通知・整備・動作指令は再送対象外。[ST RM0090の送信完了と取消](https://www.st.com/resource/en/reference_manual/dm00031020-stm32f405-415-stm32f407-417-stm32f427-437-and-stm32f429-439-advanced-arm-based-32-bit-mcus-stmicroelectronics.pdf#page=1087)
- CAN1の標準ID `0x374`、DLC 8を250標本ごとの空き枠で送る。先頭から仲裁負け、送信エラー、再送要求、最終破棄の計4個の起動累計（各u16、下位16ビット、リトルエンディアン）。1件の最終破棄に複数の送信エラーを含み得る。
- 中央は `0x88 ODOM_LINK_DIAG`（20 B）で中央受信時刻µs（u64）、上記8 B、中央CAN1の受信消失指標（u32）を送る。r5はRF0Lのみ、r6以降は割込み後のキュー満杯と期限切れも含める。RF0Lは複数件をまとめて示し得る。
- ホストは1秒で診断を失効させる。各値は同じ起動番号の中で差を比較する。再送による回復と最終破棄を区別する。これだけで全CANの欠落数や線上の異常箇所は決められない。測位の鮮度・連番照合・初回異常保持は変更しない。

#### 2026-12-19　初回の測位異常の記録（中継r4以降）

`0x87 ODOM_FAULT` は最初の異常の中央時刻・直前WHEELSからの経過µs（各u64）、YAW・IMUの経過µs（各u32、不明時UINT32_MAX）、原因・YAW連番・WHEELS連番・YAWフラグ・車輪quality（各u8）。原因は1=測位無効、2=IMU無効、4=30 ms超過、8=その他。再接続後も初回記録を送る。中央r3以前はこの通知を持たない。YAWフラグは中央での判定値。XYが無効または10 ms以上古い場合や、YAW角が無効の場合にも0となる。

### 3.4 時刻つき軌道チャンク（`TRAJECTORY_CHUNK`）と FF 一本化
- ホスト（`dsd_planner`）は、機体実現可能性モデル（各輪差動rpm包絡・操舵角加速度上限）を満たす軌道を生成し、**中央基準時刻 `t_start_us` 付きの多項式セグメント列**として送る。
- 各セグメントは `(duration_us, x, vx, ax, jx, y, vy, ay, jy, yaw, omega, alpha)`（または基準点＋3次/5次係数）を持ち、50〜150 ms先まで重なりを持たせて送信する。
- **中央G474（200 Hz）の処理手順（一本化された制御鎖）**:
  1. 現在の中央時刻 `t_now` で有効セグメントを評価し、厳密な参照 `(pose_ref, twist_ref, dtwist_ref)` を得る。
  2. 推定器から得た `(pose_est, twist_est)` との偏差から、**中央内の閉ループ補正**（初期段階はゲイン0で開ループFF単体検証可能）を加えて指令 `(twist_cmd, dtwist_cmd)` を作る。
  3. `swerve_coordinator` へ **`twist_cmd` と `dtwist_cmd` の両方**を渡し、3輪の `(steer, steer_rate, steer_accel, wheel_rpm, wheel_accel)` と機体共通の `common_scale` を算出する。
  4. **二重プロファイル・二重cos補償を行わず**、そのまま3輪へ `TRAJECTORY_V2`（48 B）＋ `COMMIT_V2`（24 B）を発行する。
  5. チャンクが枯渇した場合、最後の有効状態から中央が規定減速度で安全減速停止（ステア角保持・輪速0）へ移行する。

---

## 4. 正本4ファームの削減・刷新仕様（過剰排除ルール）

Astra 6.3 の実装後、正本昇格前に以下の基準で過剰コードを削減する。

### 4.1 中央 V2 G474（正本: `central_main.cpp`）
- **廃止**: `firmware/central_odom_relay/*.patch`（4枚のパッチ適用ビルド）、7個の `-DCENTRAL_V2_*` 条件コンパイル、`canable_rc_bridge.cpp` の二重プロファイル/二重cos、`bringup/*_main.cpp` の正本混在。
- **実装する骨格**:
  1. `OPERATION_AND_SIM_CONTRACT.md` 準拠の状態機械（`IDLE → ARMED → RUN_TELEOP / RUN_TRAJ → STOPPING → IDLE` / `FAULT`）。
  2. **再起動不要な再ARMコイル制御**：通常停止完了または安全条件回復後の明示的エッジ要求（`MODE_REQ(ARM)`）で再投入可能。再接続・押しっぱなしでは絶対投入しない。
  3. 200 Hz制御ループ（チャンク評価＋`swerve_coordinator`＋`TRAJECTORY_V2`/`COMMIT_V2`）。
  4. **整合監視＆縮退融合推定（WP4）**：ODOM 3輪・IMU・駆動3輪FKの残差を常時計算。まずは**影モード（制御非介入）**で記録し、12/18 J4事例の検知100%・正常誤検知0%を確認後に縮退切替（IMU＋駆動FKで100〜300 msつなぎ、全体破綻時のみ停止）を有効化。

### 4.2 駆動 G474（正本: `drive_main.c`）
- **廃止**: `main.c` (53 KB) / `drive_jog_main.c` / `drive_jig_main.c` の重複、`#ifdef DRIVE_RC_VARIANT` / `SIMSYNC_*` 乱立、**TEC+1回での即時 `JOG_BUS` 停止**、**駆動側の二重cos補償**、`c->wheel_accel_reference = 0` のハードコード。
- **変更**:
  1. CAN異常停止は「Bus-Off」または「TEC ≥ エラーパッシブ閾値（例: 96〜128）が規定ms継続」または「COMMIT 50 ms期限切れ」に適正化。一過性の再送（TEC小増加）は診断カウンタに記録し、制御を止めない。
  2. `TRAJECTORY_V2` の `wheel_accel_rpm_milli_s` をドライブモード加速度FFへ接続。
  3. 駆動側の過大舵角ガードは「安全限界超過時の停止保護」のみ残し、通常の速度スケーリングは中央の `common_scale` に一元化。

### 4.3 測位 F405（正本: `odom_main.c`）
- **維持**: 1 kHzジャイロ積分（`odom_gyro.c`）、1 kHzエンコーダ読取、静止バイアス分散チェック。
- **廃止**: 1サンプル14フレーム分割（帯域約49%占有）と `ODOM_SWING_LOGGER` 等の試験マクロ。
- **刷新（Compact CAN1 v2b）**:
  - 周期フレームは8バイトClassic CAN固定レイアウトへ圧縮（例：Pose/Twist 2〜3フレーム @100 Hz、IMU 2フレーム @50〜100 Hz、3輪生速度＋品質 1フレーム @50 Hz → **バス占有率 ~13〜15%へ圧縮**）。
  - 起動時識別・設定ハッシュ・更新プロトコルのみ低頻度／オンデマンド送信。

### 4.4 上半身 F405（正本: `upper_main.c`）
- **維持**: [axis_servo.c](../../firmware/upper_body/axis_servo.c)（Z軸0.57 mm同定コア）、安全順ホーミング（`Z_max → R_min → Z_min`）、Z-R干渉ガード、DM3519/C610/J601ドライバ。
- **廃止**: 単発試験用 `upper_*_main.c` 8本の正本混在、J601初期極性逆転（ホスト `SPAR` 上書き依存）、本番バイナリへの96 KiB SysIDトレース常駐（オプトイン化）。
- **統合**: 軽量化したCAN1バス経由で中央V2と `UPPER_GOAL` / `UPPER_STATE` を交換し、DM-USB2FDCAN直結依存（`upper_dm_bus.py`）から脱却。

---

## 5. mini PC 側 ROS 2 Jazzy ハイブリッド構成

境界（`host-bin/3` ＋ `dsd_link`）を先に固めたうえで、現行ランナー群を以下の最小構成へ置き換える。
カメラ／LiDAR・知覚3層分離・`dsd_msgs`・QoS・時刻規約・`rosbag2`録画プロファイル・`arm_r → camera_link` TFの詳細正本は [ROS 2 ノード構成・入出力インターフェース契約書 v3](ROS2_NODE_CONTRACT_V3.md) を参照。

### TF2 ツリー（REP-103統一・`config/robot_constants.json` 由来）
```text
map
 └─ odom            (dsd_localization: urg_node2_nl + /odom、影モード比較トピック併設)
     └─ base_link   (dsd_central_bridge: 中央時刻同期済み /odom)
         ├─ lidar_link   (static TF: 反転取付 roll=π)
         ├─ imu_link     (static TF)
         └─ arm_theta → arm_z → arm_r → camera_link / catcher_link / gripper_link (robot_state_publisher)
```

### ノード構成（Sim ⇄ 実機で完全同一トピック）
1. **`dsd_central_bridge`**（唯一のハードウェアUSB窓口、`dsd_link` の薄いラッパー。Sim時は **`dsd_sim_bridge`** に差し替え）
2. **`dsd_teleop`**（DualSense evdev読取・OB会切替仕様・心拍のみ）
3. **`dsd_localization`**（`urg_node2_nl` の `/scan` ＋ `/odom` → `map→odom`）
4. **`dsd_perception`**（LiDAR/カメラ床球・かご検出）
5. **`dsd_planner`**（経路・競技シーケンス・試験パターン → `/cmd/trajectory_chunk`, `/cmd/upper_goal`）
6. **標準ツール**：`urg_node2_nl`、`ros2 bag record -s mcap`、Foxglove Studio / RViz2

> **開発PCでのオフライン検証互換**: 開発PC（`colcon`なし・Isaac Sim Jazzy `rclpy`）でも全ノードを単体・結合テストできるよう、ロジック本体は純Python/C++ライブラリへ分離し、ROS 2ノードは標準メッセージ（`nav_msgs/Odometry`, `sensor_msgs/Imu`, `geometry_msgs/TwistStamped`, `sensor_msgs/JointState`, `diagnostic_msgs/DiagnosticArray` 等）中心の薄いアダプタとする（カスタム `dsd_msgs` は実機mini PCの `colcon` ビルド時に有効化可能な薄層とする）。

---

## 6. オフライン検証ゲート（3段階＋4成分誤差バジェット）

「総合位置誤差だけを見てゲインをいじる」ことを禁止し、全検証で誤差を4成分に分解する。

| 誤差成分 | 定義 | 主な支配要因 |
|---|---|---|
| **① 時刻・遅延誤差** | 時刻同期ずれ・タイムスタンプ非整合による見かけ位置差 | `TIME_SYNC` 残差、受信時刻扱い |
| **② 推定誤差** | 物理真値 vs 推定pose | ODOM滑り・J4浮き・IMUバイアス・外部定位遅れ |
| **③ 計画／配分歪み** | 理想軌道 vs ユニットへ渡った参照軌道 | FF欠落、二重プロファイル、二重cos、実現不能計画 |
| **④ ユニット追従誤差** | ユニット参照 vs 実舵角・実輪速 | モード座標PI、輪加速度FF、C620飽和 |

### 3段の検証階段（すべて実機なしで通過必須）
- **Stage 1（決定論的 C++ SIL・数秒）**：実機と同一C/C++コア＋理想数値プラント。**FBゲイン=0（開ループFFのみ）** で③と④の骨格性能をサブmm検証。異常注入（TEC増加、通信断、チャンク枯渇、再ARM、片輪浮き）を100%網羅。
- **Stage 2（実機ログリプレイ）**：12/13・12/17・12/18実走ログ（特に12/18 J4急減）で新推定器・異常検知を再生。**事故事例検知100%・正常誤検知0%**。
- **Stage 3（Isaac Sim A/B比較）**：同一物理外乱下で「旧PC構成 vs 新中央＋ROS 2構成」を比較。**旧PC追従ゲインの夜間Optuna探索は凍結**する。

---

## 7. Work Package 分割と分業（私＝設計・削減レビュー ↔ Astra 6.3＝実装）

| WP | 実装対象（Astra 6.3） | 完了ゲート（私による削減レビュー含む） |
|---|---|---|
| **WP0** | `config/robot_constants.json` 作成＋C/Python生成・検証テスト（3系統の車輪径・座標統一） | 定数不一致0件、既存ホストテスト全通過 |
| **WP2** | 4成分誤差分解スコアラー付き C++ SIL ベンチ（Stage 1）＋現行ベースライン計測 | 現行制御の①〜④誤差内訳を数秒で再現出力 |
| **WP3** | `host-bin/3` コーデック＋`dsd_link`＋中央G474正本コア（200 Hzチャンク・IK/FF一本化・状態機械・再ARMコイル）＋駆動G474正本修正（TEC・輪加速度FF・二重cos廃止） | Stage 1 **開ループFFのみ** で③④が大幅改善、状態機械/異常注入全通過、ARMクロスビルド通過、**過剰コード削減レビュー合格** |
| **WP4** | Compact CAN1 v2b（測位F405軽量化）＋中央側3輪FK/IMU/ODOM整合監視＆縮退推定＋上半身 `upper_main.c` 正本1本化 | Stage 2（12/18ログ）検知100%・誤検知0%、CAN1占有≤15%、ARMビルド通過、**過剰コード削減レビュー合格** |
| **WP5** | `ros2_ws/` 最小ノード群（`dsd_central_bridge`, `dsd_sim_bridge`, `dsd_teleop`, `dsd_planner`, `dsd_localization`, `dsd_perception`）＋Stage 3 Isaac Sim A/B検証 | `run_ros2.sh` で結合＋`ros2 bag`記録確認、Isaac Sim A/B優位確認、mini PC `colcon` 導入手順完成 |

### Astra 6.3 実装に対する削減レビューチェックリスト（正本昇格ゲート）
- [ ] 二重の補間・二重のプロファイル・二重のcos補償・重複安全ロジックが残っていないか
- [ ] `#ifdef` による試験用バリアント・単発bringupコード・`.patch` 依存が正本に入っていないか
- [ ] `config/robot_constants.json` 以外の直書き物理定数が増えていないか
- [ ] 1つの構造課題に対し、対象外ファイルの無関係なリファクタや過剰抽象化が混ざっていないか
- [ ] 削減後も Stage 1 / Stage 2 テストと ARM クロスビルドが全通過しているか


### 2026-12-21 中央R9のモーター診断

0x8EはLE 104 B。中央の送出基準時刻（µs、u64）に続き、ID順に32 B×3。各局は中央受信時刻µsと駆動boot（u64各1）、駆動時刻µs（u32、周回あり）、指令M1/M2とC620返信M1/M2（符号付きi16 raw）、ローターM1/M2（u16、8192カウント/回転）。boot=0は欠測。中央受信時に給電中で直近10 ms未満の同一世代STATEが両モーター有効、送出時に受信後30 ms未満のときのみ採用。V2_CURRENTには個別の新着ビットがなく、駆動が保持した直近の返信を含み得る。中央と駆動の時計を直接減算しない。追加通信量はUSBで最大5,800 B/s、CAN変更なし。

ROSは同じ中央時刻の /sysid/telemetry に motor_feedback を加える。専用旋回試験では samples.jsonl の motor_frames に保存し、停止確認時にも残りを回収する。従来の motor_current_a と peak_a は2モーター分の指令絶対値和。診断の指令・返信の最大値は独立で、比を電流追従率として扱わない。過去のR8以前のログでは返信をゼロ扱いしない。

### CAN3 送信診断 0x97（2026-12-24）

詳細・全周期・発進窓の記録中、既存の低優先FIFOへ追加する。LE `<Q4IH4B2x7I`。中央判定時刻µs (u64)、指令番号（軌道なしは0）、先頭受付からの経過µs、先頭受付→初回を含む最大poll間隔µs、HELLO以降の記録中の成功最大µs（各u32）、標準ID (u16)、理由・1始まりの枚目・枚数・slotビットマスク（各u8）、予約2 B、TXBRP/TXBTO/TXBCF/TXFQS/PSR/ECR/TXBAR（各u32、成功時0）。同期投入拒否では拒否分までを枚数とする。

理由0は成功最大更新、1は3 msで保留または後続未送信、2は保留解除後BTOなし、3は投入不可、4は非常停止、5はbus-off、6は最終BTO確認時に3 ms以上、7は次tickに残存。6でも失敗判定を維持。値は順次読出しで同時標本ではない。PSRのLEC等は先行読出しで更新され得る。USB欠落・FIFO破棄時には全件性を保証しない。既存の0x91/95のstaged・committedはソフトウェア受付を示す。


#### yaw6r6fifo の送信順と診断

[RM0440 Rev 9 pp.1973–1975](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=1974) の Tx FIFO と Transmit cancellation、[§44.4.26–32](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=2007) に従う。中央FDCAN2のTFQM=0、空き3枠を確認し、TFQPIから循環順に軌道0x231〜233をコピーする。非常停止・bus-off・3 msを再確認し、一度のTXBAR=7で要求する。FIFO先頭が調停に参加し、他局の送信中は割り込めない。調停負けでも自動再送（DAR=0）で先頭を維持する。全枠のBAR消去（scan待ち解消）→BRP消去→BTO全ビット成立を確認して初めて、優先度の高いCOMMIT 0x021を単独で要求する。その完了後、許可があれば0x431〜433を同様にまとめる。PREPARE等は従来どおり単発。

RMはFIFOでの個別取消しを想定せず、先頭以外の取消しだけではget index・空き数は進まない。中止時は未投入分を捨て、組のBAR・BRPに残る全枠へTXBCRを要求する。BARからBRPへの遅延に備え再pollし、BAR・BRP・BCRが消えるまで次の要求を出さない。ESTOPは通常組を破棄し空き次第先に送る。送信開始済みの1枚は取り消せない場合があり、成功時はBTOとBCFが両方立ち得る。中止済みの組はその場合も再開しない。BTO・BCFは次の同枠のBARでクリアされる。BCF単独は成功でも取消し完了の待ち条件でもない。

0x97の配置は不変。slotは従来の単一ビットに加え3枚同時要求で0x07。枚目・IDは組内の先頭からBAR・BRP残存またはBTO未成立の最初、全完了なら組の最終。要求前は次の先頭とslot=0。レジスタ採取との時間差があり、pendingはBARとBRPの論理和をslotでマスクした参考値。成功最大だけの記録から全周期の分位点は復元できない。
