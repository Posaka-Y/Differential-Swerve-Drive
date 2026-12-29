# Project progress アーカイブ（2026-08）

## 2026-08-01 (DualSense Bluetooth復旧・mini PC入力preview実装)

### やったこと

- Sony DualSense(`4C:B9:9B:8A:C3:07`、VID/PID `054c:0ce6`)をmini PCのRealtek Bluetoothへ
  接続した。保存済みbondの不整合でBlueZがHID接続を`!bonded device`として拒否していたため、
  古いdeviceを削除して新規pair/trust/connectし直した。
- Bluetooth接続後にLinux入力`/dev/input/event19`、`/dev/input/js2`が生成され、triggerを含む
  実イベントを確認した。DualSenseはmini PCへBluetooth/USB直結、ESP32-C3/MCP2515は入力中継に
  使わない構成を確定し、アーキテクチャ決定へ追記した。
- `tools/linux/dualsense_control.py`を追加。VID/PIDとgamepad capabilityによる自動検出、
  Bluetooth/USB共通mapping、radial deadzone、応答curve、R2速度倍率、R1 deadman、切断時zero化を
  モータ/CAN/serial非接続の独立層として実装した。
- `tools/linux/dualsense_web_ui.py`を追加し、接続状態、stick/trigger/button、生成した車体
  `vx/vy/omega`を表示するpreview GUIをport8766で起動した。offline self-checkとunit test 7件は全PASS。

### 現在の状態

- DualSenseは`Paired=yes / Trusted=yes / Connected=yes`、Bluetooth evdev入力も認識済み。
- preview GUIは`http://localhost:8766`で起動中。R1解放時の指令は0で、CAN・USBシリアル・
  モータ出力は未実装のため機体は動かない。
- 既存の単ユニットCAN bench GUIと新previewは別プロセスであり、指令sourceの競合はない。

### 次の作業

1. mini PC-Teensy間のUSB-CDC command/status frameを固定し、sequence/CRCとTeensy受信timeoutを実装する。
2. Teensyへarm/standby/stop状態機械、R1解放時の通常zero、通信断時disable、再接続後の再arm要求を実装する。
3. Teensy CAN3の3輪CAN FD配信とcentral coordinator coreを接続後、主電源OFFでend-to-end試験し、
   接地はハードE-stopを有効にした低速・低加速から開始する。

## 2026-08-07 (ラジコン操作による走行動作を確認)

### やったこと

- ユーザー実施のラジコン試験で、無線操作から機体の走行動作まで成立したことを確認した。
- 操作入力から走行系までの統合経路が実機でつながったため、開発段階を単体・空走中心の確認から、接地状態の安全性・再現性・負荷評価へ進める。
- 試験結果の扱いと次段階の確認項目を`docs/testing/RC_DRIVE_TEST_2026-08-07.md`へ記録した。

### 現在の状態

- ラジコン操作による走行成立は確認済み。ただし、速度、走行時間、試験路面、battery条件、実施maneuver、電圧・電流・温度の定量logは未記録であり、性能または安全の受入試験完了とは扱わない。
- 高速走行・急制動へ進む前に、通信断、送信機停止、CAN timeout、E-stop、再起動時の不意再始動防止を確認する必要がある。

### 次の作業

1. 低速で前後・左右・旋回・斜行・並進旋回を正逆実施し、再現性とunit方向／steer反転を確認する。
2. battery A/B電圧・電流、contactor後motor bus電圧、C620 rpm/current/temperature、指令値、停止時刻を同一時系列で記録する。
3. 通常減速、送信機断、CAN断、E-stop、電源再投入を分けて試験し、安全状態遷移を確認する。
4. 25%から段階的に速度を上げ、急制動時の回生energyからbrake resistorとchopper要件を決める。

## 2026-08-06 (主電源遮断方式の再確認)

### やったこと

- C620主電源の遮断をMOSFET式solid-state switchへ置換する案を比較した。
- 回生時にOFF状態で双方向遮断するにはback-to-back MOSFET、high-side gate driver、並列均流、熱・SOA・短絡保護が必要になるため、Rev.Aの主遮断は機械式コンタクタを継続すると再確認した。
- `POWER_DISTRIBUTION_AND_ESTOP.md`に残っていたKILIGEN E228の採用／不採用の矛盾を、2026-07-26の実績根拠付き採用決定へ統一した。

### 現在の状態

- 主遮断はKILIGEN E228、コイル駆動はTeensy制御のlow-side MOSFETとする。
- prechargeと回生brake chopperは独立MOSFET回路として検討を続け、主遮断機能は担わせない。
- E228には正式なDC負荷遮断datasheetがないため、約83Aの過去実績を超えないこと、接点状態、実負荷時の温度確認が残る。

### 次の作業

1. E228主接点の摩耗・ピッティング・溶着兆候を目視確認する。
2. 負荷試験logから最大・連続電流を確認し、E228の約83A実績範囲内か判定する。
3. 独立precharge／brake chopper基板の回路要件と抵抗定格を確定する。

## 2026-08-05 (中央Teensy基板 I/O・回生制動仕様の再検討を保存)

### やったこと

- 中央基板の通信port、汎用GPIO、battery監視、contactor後監視、回生brake chopperについて対話で整理した。
- 旧I/O案を確定仕様として進めず、`SCHEMATIC_DESIGN_OPEN_ITEMS.md`のCTR-16を再オープンし、CTR-21〜25へ検討内容を保存した。
- 現時点の候補として、CAN1/2/3各GH3 x1、I2C x2、UART x1、USB-CDC、2信号単位のGH4 GPIO port、load側bus電圧監視、独立analog comparator式chopperを記録した。
- battery A/Bの市販I2C sensor x2、部室在庫`BM14270AMUV-LBE2`、chopper用既製current sensor moduleの案を記録した。

### 現在の状態

- 上記はすべて未確定の検討メモ。中央基板requirements、Teensy pin assignment、architecture decisions、KiCad回路図には反映していない。
- 特にCAN connector数、I2C sensor型番/address、UART/SPI/GPIO port数、INA238を残すか、chopperをRev.Aへ含めるかが未確定。

### 次の作業

1. 対話を再開し、中央基板の外部接続機器一覧から通信port数を1項目ずつ確定する。
2. battery sensorとchopper current sensor moduleの型番を確認する。
3. 全項目の合意後にrequirements、pin assignment、architecture decisions、回路図を一括更新する。

## 2026-08-05 (Teensy socket pinの階層ラベル／未使用pin整理)

### やったこと

- `hardware/central-board/central-board/modules/200-teensy.kicad_sch`で、使用する44 socket pinの信号名を階層ラベルとしてJ1/J2のpin端へ直接接続した。
- 未使用のTeensy pin 33/37/38/39（socket pad 25/29/30/31）はtest pointへ出さず、回路図上でNo Connect（×）を付けた。
- 再生成用の`tools/kicad/annotate-teensy-hierarchical-pins.ps1`を追加し、pin割当正本とarchitecture decisionsも同じ方針へ更新した。
- KiCad 10 CLIでchild PDF出力、root netlist出力、ERC実行を行い、Teensy sheet内のpin未接続、label dangling、No Connect danglingが各0件であることを確認した。

### 現在の状態

- Teensy socket sheet単体では、使用pinと未使用pinを回路図上で直接判別できる。
- root sheet symbolにはTeensy childの階層pinをまだ配置していないため、root ERCには41種類の`hier_label_mismatch`が残る。他moduleを含む正式な親子sheet接続/ERC収束は未完了。

### 次の作業

1. rootのTeensy sheet symbolへ階層pinを取り込み、CAN・電源・安全・拡張module側の同名netへ接続する。
2. 他moduleも正式symbol／階層labelへ揃え、module単体からroot全体の順でERC 0へ収束させる。

## 2026-08-04 (中央基板 参照回路図＋簡易BOM PDFへ作り直し)

### やったこと

- 前回のKiCad階層sheet PDFは配線表を分割しただけで、人間が回路を追うreview資料として不適切だったため正本扱いをやめた。
- `UNIT_BOARD_SCHEMATIC_WITH_BOM`と`ODOMETRY_BOARD_SCHEMATIC_WITH_BOM`のA3横templateを再確認し、同じ「1機能=1ページ、大きな簡易回路図、重要caption、簡易BOM、page footer」構成で中央基板版を作成した。
- `docs/electrical/CENTRAL_BOARD_SCHEMATIC_WITH_BOM.html`をsource、`output/pdf/CENTRAL_BOARD_SCHEMATIC_WITH_BOM.pdf`をreview PDFとして作成した。全7ページ:
  1. 5 V input/eFuse/star distribution
  2. Teensy socket/pin function/mechanical keepout
  3. CAN interface x3
  4. E-stop hardware loop/contactor driver
  5. isolated E-stop monitor/rearm/24 V sense
  6. INA238/external Kelvin shunt
  7. expansion I/O/test access/review gates
- HTML各pageを1600x1051 PNGへrenderし、全ページを目視確認した。右端clip、CAN bus assignment欠け、Teensy socket label重なり、safety page下端labelを修正後、PDFを再出力した。

### 現在の状態

- オドメトリ／駆動module基板の既存PDFと同じ読み方で、中央基板を機能単位にreviewできる。
- KiCad階層sheetは転記/ERC用の下位資料。人間reviewの正本は新しい`SCHEMATIC_WITH_BOM` PDF。

### 次の作業

1. 新PDFをpage 1から順に人間reviewし、eFuse threshold、24 V protection、coil TVS、shunt source fuse、rearm位置を確定する。
2. 確定内容をKiCad正式symbolへ転記し、module単体からERC 0へ収束させる。

## 2026-08-04 (中央基板回路図を責務別moduleへ再構成)

### やったこと

- A3 1枚へ全回路を詰めた初版は人間reviewに不向きだったため廃止し、`central-board.sch`をroot index、以下6枚をchild sheetとする階層構成へ作り直した。
  - 100 Power input/eFuse/star distribution
  - 200 Teensy socket/pin map/safety GPIO default
  - 300-500 CAN communication x3
  - 600 E-stop/contactor/isolated monitor/motor bus sense
  - 700 INA238/external Kelvin shunt interface
  - 800-900 expansion/test access
- `tools/kicad/generate-central-board-modules.ps1`を追加し、詳細回路generatorから責務別sheetを再現可能にした。
- KiCad CLIでroot＋6 child sheetsの読込み、7ページPDF、netlist、各sheet SVG出力を確認し、全ページを画像renderして目視確認した。

### 現在の状態

- 担当者はroot sheetから自分の機能sheetだけを開いて、部品、pin、保護、TBD gateを独立してreviewできる。
- sheet間はglobal labelで接続している。現段階は引き続きreview draftであり、正式symbol化とERC 0件化は次工程。

### 次の作業

1. 各担当moduleでdatasheet対照reviewを行い、TBDとpin mappingを閉じる。
2. legacy child sheetsを現行KiCad形式へ変換し、正式symbol/pin type/footprintへ置換する。
3. module単体→root全体の順でERC 0件へ収束させる。

## 2026-08-04 (Teensy中央基板 人間レビュー用回路図作成)

### やったこと

- `hardware/central-board/central-board.sch`へA3横1枚のflat schematicを作成した。100=5V/eFuse、200=Teensy socket、300/400/500=CAN1/2/3、600=E-stop/contactor、700=INA238、800/900=expansion/testの機能blockに分け、pin番号・net名・TBD事項を図面上で追えるようにした。
- `output/pdf/central-board-review.pdf`をKiCad CLIから出力し、SVG/PNG renderでA3全体のblock配置、文字欠け、title blockを目視確認した。生成元は`tools/kicad/generate-central-board-schematic.ps1`へ保存した。
- Teensy 4.1はPJRC推奨24x1 socket x2を使い、Teensy直下面を部品/test point/露出copper禁止keepoutとする方針へ修正した。
- review中に判明した設計修正をrequirements、schematic reference、architecture decisions、open itemsへ反映した。
  - Micro-Fitはsingle-row `43650-0600` / `43645-0600`へ修正。旧`43025-0600`はdual-rowで嵌合しない。
  - LTV-847S入力を6.8kΩ x2から2.2kΩ x2、約5mAへ修正。
  - contactor clampを1N4007単独からdiode+TVSの実測選定へ変更。
  - TPS259470 OVLO、24V input reverse/surge保護、shunt sense source fuseを未確定gateとして明示。
- `hardware/central-board/README.md`へ回路図の開き方、review手順、`.kicad_sch`移行後にERC 0件をPCB開始条件とすることを記録した。

### 現在の状態

- 部品、pin番号、net、安全経路を人が照合できるRev.A review draftとPDFがある。KiCad 10で回路図/PDF/netlistを読み出せる。
- 現回路図はpin-explicit generic symbolとlegacy `.sch` labelを含むため、ERC acceptance対象ではない。正式symbolへ置換し現行`.kicad_sch`へ保存した後のERC 0件がPCB着手条件。
- PCBは未作成。Teensy socket方式は確定したが、stacking高さと機体内サービス空間はCAD照合が必要。

### 次の作業

1. KiCad GUIで`central-board.sch`を開いて現行`.kicad_sch`へ変換し、TPS259470/TCAN1051/INA238/LTV-847S/Teensyの正式symbolとpin typeへ置換する。
2. eFuse threshold worst-case計算、24V reverse/surge部品、contactor TVS、shunt source fuse、rearm button配置を確定し、図中TBDを閉じる。
3. No Connect/PWR_FLAGを整理してERC 0件へ収束させ、人間cross-check後にPCB placementへ進む。

## 2026-08-04 (Teensy 4.1中央基板 Rev.A 要件・回路入力固定)

### やったこと

- 中央基板のP0未解決事項を整理し、PJRC公式pinoutに基づくCAN1/2/3、安全I/O、I2C、SPI、UART、ADC、GPIOの全ピン割当を`docs/electrical/TEENSY41_CENTRAL_PIN_ASSIGNMENT.md`へ固定した。
- Teensy 4.1はSamtec `SSQ-124-03-G-S` x2のsocket実装、VUSB-VIN pad切断、CAN3=Drive FD、CAN1=Sensor、CAN2=Expansionとした。
- 5V主入力を`XT30PW-M`+`TPS259470LRPWR`へ確定し、逆接・逆流・突入・過電流・過熱を保護する方針、`RILM=750Ω` typ 4.45A、Teensy枝`1206L075/16YR`を決めた。
- E-stop監視を`LTV-847S`、contactor driverを`IRLML0100TRPBF`+1N4007、操作panelをMicro-Fit 3.0 6pin、物理再アームbutton必須へ固定した。
- バッテリー監視を`INA238AIDGSR`+外付け100A/75mV Kelvin shuntとし、83A級主電流を中央PCBへ流さない構成へ決めた。
- 回路block、接続値、connector pin、PCB配置配線制約、bring-up試験を`docs/electrical/CENTRAL_BOARD_SCHEMATIC_REFERENCE.md`へ記録し、architecture decisions・中央要件・open items・document indexを更新した。
- `git diff --check`で文書差分にwhitespace errorがないことを確認した。

### 現在の状態

- 中央基板Rev.Aの電気要件とKiCad転記入力は固定済み。KiCad回路図・PCBはまだ未作成。
- PCBは4層、暫定100mm x 80mm、四隅M3として開始できる。最終外形・取付穴・connector引出方向は機体CADとの照合が必要。
- 外付けshuntは電気仕様100A/75mV、Kelvin端子まで固定し、正式型番は分電盤の機械寸法確認待ち。

### 次の作業

1. `hardware/central-board/`へKiCad projectとA3 flat schematicを作成し、power、Teensy、CAN x3、安全I/O、battery monitor、expansionの順にERCを収束させる。
2. BOMとfootprintを正式発注型番へ紐付け、Teensy socket列間・XT30極性・Micro-Fit pin 1を現物/図面で二重照合する。
3. 機体CADから基板許容外形、取付穴、USB/CAN/5V/24V harnessの引出方向を確定し、placement/routing、DRC、製造出力へ進む。

## 2026-08-02 ESP32 Bluetooth→UART ベンチ受信機

- ESP32-C3 Super MiniのWi-Fi経路は切り上げ、通常ESP32（30ピン、CH340）へ
  DualSenseをBluetooth直結するベンチ構成へ変更。
- MCP2551中央CANベンチ配線は5V RXDレベルと物理層切り分けの手間から撤去し、
  ESP32↔NUCLEO間を3.3V UART 115200bps、固定長14byte+CRC8へ変更。
- 配線はESP GPIO17/TX→NUCLEO D0=PC5/RX、NUCLEO CN10-21=PA9/TX→
  ESP GPIO22/RX、GND共通。NUCLEOのUSBデバッグPA2/PA3は維持。
- `brltty-udev`停止とCH341ドライバ再ロード後、CH340を`/dev/ttyUSB0`で認識。
  ESP32-D0WD-V3へ安全ロック版を書き込み・verify・再起動まで成功。
- NUCLEO USART1のFIFO/overrun復帰を追加。ESP→NUCLEOは約690byte/s、
  NUCLEO→ESPはSTATUS 50frame/sで連続通信し、`tgt=1`、`fdbk=1`を確認。
- DualSenseをBluepad32で認識（VID 054c/PID 0ce6）。AMT現在位置（raw約3258）を
  0°としてFlash保存し、再起動後もゼロ点が維持されることを確認。
- 車輪浮上状態でOPTIONS arm + R1デッドマンを実動確認。約15rpm指令で車輪速度が
  14.6rpm付近へ追従し、操舵も目標付近へ追従する良好な挙動を確認。
- 安全停止中もR1を保持すると20msごとに再enableしていたため、NUCLEO側に
  「異常停止後はenable=0受信まで再arm禁止」のラッチを追加。ESP側の操舵指令も
  現在角との差を最大±90°へ制限した。
- 操作系をラジコン型へ変更。左スティックX=操舵（中央0°、端±90°。実機確認後に
  左右符号を反転）、右スティックY=正逆スロットル。速度上限は起動時500rpm、十字キー
  上下で250rpmずつ変更（250〜1300rpm、変更時に短く振動）。OPTIONS armとR1デッドマンは維持。
- ESP/NUCLEOともビルド・書き込み成功。現在は車輪浮上試験用として
  `DSD_MOTOR_ENABLE_ALLOWED=1`。
- 次: 新しい分離操作で左右・前後の符号と操作感を確認し、必要なら軸反転・最大速度・
  操舵範囲を調整する。

## 2026-08-04 AMT原点再校正

- ユーザー指定の機械位置を新しい0°として、AMT raw=331をSTM32 Flashへ保存。
- 校正ワンショット版で`save=1`、`zero=331`、sequence=3、CRC errorなしを確認。
- ワンショット設定を無効へ戻した通常版を再ビルド・書き込みし、再起動後も
  `zero=331`が保持され、現在角が359.824°（0°に対して-0.176°）付近であることを確認。
- ST-Link仮想ドライブはHEXが容量を超えたため、同内容のBIN（約11KB）で書き込んだ。

## 2026-08-07 ラジコン同期ログ・PCなし記録

- ESP32へ20Hz同期テレメトリを追加。ESP指令とNUCLEO返信を同じ行へ記録する。
  steer/wheelのtarget/actual/error、enable/unit_active、速度上限、UART bad/gap/txFailを含む。
- `capture_radio_telemetry.py`、`analyze_radio_telemetry.py`を追加し、CSV保存、定常/過渡の
  分離集計、R1停止時間、通信品質、target/actualグラフ、Markdownレポート生成を自動化。
- 車輪浮上状態の90秒ラジコンログ（20Hz、1801sample）を取得。
  - UART bad/gap/txFail=すべて0、enable指令1388sample中active成立1387sample。
  - 定常ステア絶対誤差p95=0.439°、max=1.170°。
  - 定常wheel絶対誤差p95=13.059rpm、相対p95=1.086%。
  - 急な左右切返しではsteer errorが最大90°（ESP側command clamp）へ達するが、保持後の
    定常追従は良好。直接角度指令のrate/profile整形が次の改善候補。
  - R1解除後の30rpm以下到達はmedian 75ms、最大750ms。最大値は解除直前約235rpmで、
    immediate disable後の惰性停止。通常停止の閉ループ減速と緊急disableの分離が候補。
- ユーザー指摘どおりUSB接続・浮上試験だけでは実走評価にならないため、ESP内蔵LittleFSへ
  PCなしで20Hz CSV保存する機能を追加。十字左で開始/停止、走行後USB接続時にPCから
  `D`コマンドを送って自動dumpする。
  録画中はUSB TEL出力を止め、Flashへ保存する。新規録画時は`/radio.csv`を上書き。
- `download_offline_log.py`を追加。USB再接続後の`D`送信、dump受信、自動解析に対応。
- LittleFS mount成功（`LittleFS=1`）、ESP↔NUCLEO UART返信正常、ビルド・ESP書き込み成功。
- PC USBを外した状態で録画し、再接続後に自動回収・解析するend-to-end試験が成立。
  96.09秒/1920sampleを回収し、UART bad/gap/txFail=0、定常steer誤差p95=0.264°・
  max=0.527°、定常wheel相対誤差p95=2.928%、R1停止median=25ms・max=350ms。
  この記録も車輪浮上の無負荷基準であり、接地性能の判定には使わない。
- 最新の内蔵ログ79.08秒/1581sampleも回収。UART bad/gap/txFail=0、定常steer誤差
  p95=0.364°・max=0.777°、定常wheel絶対誤差p95=24.129rpm（相対p95=5.539%）、
  R1停止median=75ms・max=1.300s。単輪の定常操舵と通信は3輪試験へ進める水準と判断した。
- 次: 3輪浮上状態で回転方向・ステア原点・指令mappingを確認し、成立後は250〜500rpm上限から
  接地試験へ進む。3輪同時動作時の電源・通信・停止ログを採り、profileと通常停止を調整する。

