# 試験プロファイル（変数だけで実機試験を切り替える）

2026-12-11 から、実機試験の条件を1つのJSONファイル（試験プロファイル）で指定する。試験ごとにランナーのパッチや起動スクリプトを作ったり、ゲイン変更のたびに駆動ファームを書き込んだりする必要はなくなる。

## 何がどこで変わるか

| 区分 | プロファイルの節 | 反映先 | 反映のしかた |
|---|---|---|---|
| ランナーの起動オプション | `args` | `canable_rc.py` | コマンドライン引数に変換 |
| ランナーの定数 | `runner` | ランプ・整列・DriveMode・制動 | 起動時に`setattr` |
| C++ブリッジの制限 | `bridge` | `libcanable_rc_bridge.so` | `rc_set_tuning()`。`.so`の再ビルドは不要 |
| 方位保持ゲイン | `heading_hold`、`heading_hold_ext` | 共通yaw core | `set_hold()`、`set_hold_ext()` |
| 駆動G474のゲイン | `drive` | 3基の駆動基板のRAM | CANのPARAMフレーム（PARAM対応版のみ） |

名前と受理範囲の一覧は[`tools/linux/tuning.py`](../../tools/linux/tuning.py)にある。未知の名前や範囲外の値はハードウェアに触れる前にエラーになる。輪速上限、ガード、COMMITの期限、電流上限などの安全上の上限は、意図的に変更できないようにしている。

## 使い方（mini PC）

```bash
# 中身と実行コマンドを確認するだけ（ハードウェアには触れない）
.venv/bin/python tools/linux/run_profile.py tools/linux/profiles/manual_rc_600.json --dry-run

# その回だけ値を変える（ファイルは編集しない）
.venv/bin/python tools/linux/run_profile.py tools/linux/profiles/manual_rc_600.json \
    --set args.central_v2_wheel_rpm=300 --set runner.manual_ramp.accel_rpm_s=500

# 中央V2の再起動と無励磁チェックだけ
.venv/bin/python tools/linux/run_profile.py tools/linux/profiles/manual_rc_600.json --check
```

`--dry-run`と通常起動ではランナー引数・組み合わせ・ブリッジの範囲を起動前に検証する。`--check`は`launcher.dry_check=false`でも無励磁チェックを実行し、その結果で終了する。`--dry-run`との併用はできない。

起動の流れは従来の`manual_rc_session.sh`、`float_bench_session.sh`と同じ。

1. ランナーの多重起動を防ぐロックを取る。
2. 中央V2をソフト再起動する（書込みなし）。
3. 無励磁チェックで3基の駆動タグを照合する。
4. LiDAR記録を開始する（`launcher.lidar`を指定した場合）。
5. ランナーを起動する。
6. 終了後にfloatレポートを作る（`launcher.float_report`を指定した場合）。

操作者はこれまでどおりOptionsで有効化し、○または非常停止で止める。

ログは`.local/manual-rc/<日時>-<name>-XXXX/`に出力される。

| ファイル | 内容 |
|---|---|
| `profile.json` | `--set`を反映した最終版 |
| `run_config.json` | Gitコミット、未コミット変更の有無、主要ファイルとブリッジのSHA-256、実行コマンド |
| `manual.jsonl.zst` | 走行ログ（zstd圧縮。[ログ形式](RUN_LOG_FORMAT.md#8-圧縮ログ2026-12-11)） |
| `console.log` | ランナーの画面出力 |

ランナーはログの先頭付近に`test_profile`イベントを1行書く。このイベントには、プロファイル全体とそのSHA-256、変更前後のランナー定数、ブリッジの実効値、各駆動基板のdigest・上書き数・build tagが入る。これで、どの値で走ったかを後から照合できる。

## 例（`tools/linux/profiles/`）

| ファイル | 内容 |
|---|---|
| `manual_rc_600.json` | 2026-12-11の手動RC構成（600 rpmリミッター、手動速度ランプ400/800 rpm/s、PI方位保持）。現行の`a9ee42c4`でそのまま使える |
| `grounded_float_profile.json` | 接地プラン＋LiDAR記録＋floatレポート。`--set args.float_profile="…json"`でプランを選ぶ |
| `drive_gains_template.json` | 駆動ゲイン調整のひな形。値は現行の`0.1.0-dev.14-simsync.3`のコンパイル済み値。PARAM対応版のタグに置き換えて使う |

試験の目的ごとにファイルをコピーし、変える項目だけを残す。`drive`節を空にすると、駆動基板はコンパイル済みの設定で動く。

## 駆動ゲイン（PARAM）の安全設計

- 受け付けるのはセッション前、出力なしのときだけ。値はRAMにだけ置き、リセットで消える。Flashは書き換えない。
- 通電運転の開始ごとに、ランナーは全基で「全消去→指定値→照会」を行う。プロファイル側で計算したdigestと基板の答えが一致しなければ、運転を始めない。プロファイルを使わない従来の起動でも全消去するため、前の試験の値は持ち越されない。
- PARAM消去への応答がない場合は、`drive`節が空で、かつSTATEと同じbootのHELLOが指定タグと一致する既知のPARAM非対応版（`a9ee42c4`など）と確認できた場合だけ続行する。ほかの版では消去応答と上書き集合の照会結果が必須で、空の集合もdigestと件数を照合する。
- フレームの形式と受理範囲は[CANABLE_RC_V2_BENCH.md](../communication/CANABLE_RC_V2_BENCH.md#実行時チューニングparam2026-12-11)と`protocol-v2.json`の`RC_BENCH_PARAM_SET`、`RC_BENCH_PARAM_ACK`を参照。

## 導入手順（未実施）

1. mini PCでこのブランチを取得し、`.venv/bin/pip install zstandard`を実行する。LiDARも圧縮する場合はROS側のPythonにも入れる。
2. `cmake --build central_firmware/build/canable-rc --target canable_rc_bridge`でブリッジを再ビルドする。既定値は従来と同じ。
3. `scripts/check.sh`を通す。
4. 駆動ゲインもプロファイルで変える場合は、PARAM対応の駆動イメージを作る。従来と同じ`SIMSYNC_STEER_CANDIDATE=ON`、`RC_DRIVE_COULOMB_FF=450`に、`RC_VARIANT_VERSION=0.1.0-dev.15-simsync.1`を加えてビルドする。[版管理](FIRMWARE_RELEASE_MANAGEMENT.md)の手順でリリースとして記録し、3基に1回だけ書き込む。以後のゲイン変更に書込みは要らない。

現在の状態は次のとおり。

- **実装済み**：ホスト試験は駆動ファーム10/10、中央とブリッジ9/9、Python 228件。Pythonで落ちる4件は統合前の`claude/trajectory-stack`でも落ちる既存の失敗。
- **未実施**：ARMクロスビルド（この開発PCにツールチェーンがない）、書込み、実機確認。
