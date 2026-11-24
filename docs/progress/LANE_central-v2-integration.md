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

## LED基板の追加比較（2026-11-24）

統合前 `7363d40` の展開先と統合後 `38e2e45` のそれぞれで、`firmware` から次を実行した。

```sh
cmake --preset debug -B build/led-review
cmake --build build/led-review --target led_status_f303.elf
```

Arm GCC 13.2.1。両方の `build/led-review/led_status_f303.bin` を `cmp` で比較し、4,592 byteすべて一致。SHA-256は `29eaed67f74b66cfdff9dcacc75673b8c144a09afcf4ddd24e46cfaf949e453a`、LED版は `0.1.0-dev.4`、build tagは `4b199493`。変更した `led_safety_link.h` は中央が表示指令を生成・再送する側で使う。F303受信側のコンパイル入力とbuild ID算出対象には含まれない。

## 決定候補

**2026-11-24 ユーザー承認・確定。** 正本への転記は本線統合時に行う。以下は `docs/software/FIRMWARE_RELEASE_MANAGEMENT.md` §1 への追記案。

> 中央V2は製品系列 `central-v2` として駆動と独立に採番する。次の開発版は `0.1.0-dev.1`、最初の安定版は `0.1.0` とする。同じ安定版に向けた開発版はdev番号を進め、以降はSemVerに従う。manifestには版とともにソースcommit、ビルド構成、成果物のSHA-256を記録する。現行の `central-v2-rc100-d60e2d4` はsemver導入前の版として既存のrelease IDで保持する。

## FDCAN・startupの共通化案（未実装）

- FDCANは送受信要素・メッセージRAM操作を共通側に置き、バスとピンの対応、モード設定、受信フィルタはターゲット別に保持する。駆動のRCフィルタと中央のFDCAN3・one-shotをそれぞれ現行値と照合する。
- startupは共通例外ハンドラをアセンブラのincludeに切り出し、ベクタ表とReset経路はターゲット別に残す。中央のUSB・EXTI・タイマ・FDCAN割込み位置とSystemInit前のEarlyBoot呼出し、駆動の既定ベクタと起動順は各ELFの逆アセンブルで照合する。
- 共通化は別変更としてレビューする。駆動はソース内容からbuild IDを算出するため、再配置だけでもタグが変わり得る。比較時は識別情報の差と命令・データの差を分けて記録する。

## 本線担当向けマージ手順（未実施）

1. 直動試験の区切りでClaudeが統合時期を決める。本線の統合直前HEADを控え、そこから検証用ブランチを切る。ローカルで確認した本線 `89736d5` とレーンには共通祖先以降の変更パスの重複はない。直前に両側の `git diff --name-only <共通祖先>..<先端>` で再確認する。
2. 検証用ブランチで `git merge --no-ff origin/codex/lane-central-v2-integration`。後続変更との衝突候補は `firmware/CMakeLists.txt`、Armツールチェーン設定、LED送信ヘッダー、`scripts/check.sh`。CMakeでは両側のターゲットとinclude探索順、試験では両側の試験登録を照合する。
3. マージ後は上記RC100構成で中央を再ビルドし、登録済みBINと `cmp`。統合直前の本線とマージ結果を同じArm GCC・Debug構成でビルドし、駆動RC、ODOM、LEDのBINをそれぞれ `cmp` する。本線側に新しい版があれば比較基準はその先端。差異はbuild tag・入力・設定まで追跡する。`scripts/check.sh` で全ARMターゲットと全ホスト試験のPASS・スキップ件数を確認する。
4. 確認後、本線担当が版管理文書・設計判断へ確定事項を転記し、本線への反映を判断する。

## 状態・未完了・要相談

レーン内の統合、追加検証、版番号決定を完了。残件は本線担当によるマージ時期の判断と正本への転記。ドライバ共通化は案のみ。実機接続・書込みは行っていない。

レビュー引継ぎ：統合コミットは `38e2e45`。LED比較・確定事項・マージ手順は `adb6b2b` としてレーンのoriginへpush済み。

## F405ジャイロ融合版の照合（2026-11-24、レビュー #2）

現行F405を `odom-swing-0.1.0-dev.8`、build tag `4d284207`、config 5と特定した。台帳のodometryをこのポータブルreleaseへ更新。根拠は次の通り。

| 時点 | 既存の証跡 | 確認できたこと |
|---|---|---|
| 11月18日 | `7fe3700:firmware/PROGRESS.md` の「現F405」節、同commitの配布manifest | dev.8を書込み、画像一致、sector 1–10保持、boot後selftest 0。元の個体配備記録の所在も記載。mini PCのdeploymentsにはこの日付の個体記録・読戻し原本は見当たらず、11月6日のodom-onlyは中央の記録。 |
| 11月23日 | 保存済み `2026-11-23_210436-f405-swd-can/swd.log` | F405の診断配列20回すべてで要素4（build tag）が0x4d284207、要素40（config）が5。前日の記録やファイル名からの推定に頼らず、稼働中の識別値を照合できた。 |
| 11月24日 | 床印帰着01・02・03の保存済み `drive.jsonl` | ODOM_STATE (0x304) は順に6,975・6,089・6,663件。全件config 5、flags 0x0f（GYRO_USEDのbit 1がセット）。この観測はPCの融合前提との整合を示す。版の識別には上のbuild tagを使用。 |

### ソースと検証範囲

`7fe3700` から実機用 `odom_swing_f405.elf`、融合・品質・RAM収録コード、native試験、元のmanifest・config・BIN・HEXを選択的に取り込んだ。配布manifestの `source_commit=6c3edbe, dirty=true` は配布時点の記録。新しいF405専用ヘッダー、従来版と内容が異なる起動・推定・基板実装は `firmware/odom_swing/` に置いた。旧ターゲット `odom_state_f405.elf` も再ビルド可能。実機版の再現には `odom_swing_f405.elf` を指定する。

配布版のbuild IDはソースの改行も含めたハッシュから生成されていた。元ソース15入力を照合し、odom_main.c、odom_gyro.c、odom_quality.cの3件をCRLF、残りをLFとして計算すると64桁すべて一致することを確認した。この規則をswingターゲットだけに適用。配布BIN、HEX、configは元のSHA256SUMSで全件OK。

直前の `f3c167e` を作業ツリー内の一時ディレクトリに展開し、同じGCC 13.2.1、Debug、中央RC100設定で駆動RC・中央・LEDを再ビルド。3件とも変更後と `cmp` 一致（SHA-256は上表・LED節と同じ）。`scripts/check.sh` は融合・品質のnative自己試験を加えて全PASS、スキップなし。

### 本線マージ時の追加確認

本線で `firmware/releases/CURRENT.json` を変更していた場合は役割ごとに照合し、今回のodometry参照と本線の他の役割を保持する。F405は、従来ターゲットの統合前後比較に加え、新しいswingターゲットを配布済みdev.8のBINと比較する。ハードウェア作業は不要。

### 配布BINの再現結果・引継ぎ

`9a2595b` をレーンのoriginへpush後、配布時と同じArm GNU Toolchain 14.2.Rel1（Linux x86_64、配布元のSHA-256照合済み）でビルド。次の手順で **16,096 byteすべて一致**。SHA-256は `75c1b425c30c86e825b94b982b7f1df51ec6658ca2ef08f1821a0af8c7c30e8f`。同じソース・設定でもmini PC標準の13.2.1では15,752 byteとなるため、配布BINの再現には14.2.Rel1を使用する。

```sh
# Arm GNU Toolchain 14.2.Rel1 の bin を PATH の先頭に設定して実行
cd firmware
cmake --preset debug -B build/odom-swing-14
cmake --build build/odom-swing-14 --target odom_swing_f405.elf
cmp build/odom-swing-14/odom_swing_f405.bin releases/odom-swing-0.1.0-dev.8/artifacts/*.bin
```

F405の版特定・ソース統合・再現確認・台帳更新は完了。実機接続や書込みはなく、この版の特定に追加の読戻しは不要。本線へのマージ時期は引き続き本線担当が判断する。
