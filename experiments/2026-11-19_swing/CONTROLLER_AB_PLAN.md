# RobStride RS02 ベンチ制御 改善候補とA/B試験計画（2026-11-18 Claude）

状態: **実装済み・オフライン試験済み・実機未検証**。改善はrootのA/B実機試験後にのみ主張する。
対象: `tools/experiments/robstride_swing.py`（変更前の版はroot保存の
`.local/firmware/tests/odom-swing-2026-11-18/robstride_swing-before-claude.py`）。

## 単位

角度rad（モーター報告の出力軸角。治具角=(報告角-原点)/(direction*ratio)）、速度rad/s、
加速度rad/s²、`current_a`=0x701A iqf（フィルタ後q軸電流A）、`fb_torque_nm`=type2帰還の
トルク推定（スケール未検証）、温度°C。時刻はhost `perf_counter`（MCU時計とは非同期）。

## 既存ログからの証拠（`analysis/robstride_ripple.py`、平滑化条件はファイル冒頭に明記）

| run | 巡航速度 rad/s | 速度リップルrms rad/s | 時間ピーク Hz | 角度ピーク cyc/rad | gyroリップル rad/s / Hz |
|---|---:|---:|---:|---:|---|
| fixture-5deg-2a-01 (CSP) | 0.048 | 0.0099 | 2.72 | 57 | 0.0121 / 2.72 |
| fixture-pp-5deg-01 (PP) | 0.044 | 0.0100 | 3.04 | 56 | 0.0155 / 2.60 |
| fixture-25deg-01 (CSP) | 0.086 | 0.0123 | 2.72 | 27 | 0.0092 / 2.72 |
| free-swing-01 (無負荷, 0.5A, 旧版) | 0.063 | 0.0068 | 2.37 | 104 | — |

事実:
- 速度が約1.8倍になっても時間ピークは約2.7Hzのまま。角度ピークは一致しない
  → 角度周期（コギング・ギア噛合い・エンコーダ誤差）とは考えにくい。
- hostが端点を1回しか送らないPPでも同程度に出る → host指令の時刻揺れは主因ではない。
  50Hz周期はp50 20.0ms / p95 21.5〜21.8ms。
- 停止中のリップルは0.0013rad/sと小さく、動いている間だけ出る。
- モジュールのgyroでも同じ周波数が見える → 実際にモジュールが動いている。
- 無負荷でも小さく出る → 駆動側に要因の少なくとも一部がある。

仮説（未確定）: 低速時の駆動側速度ループ（spd_kp=5, spd_ki=0.02, loc_kp=30）と摩擦の相互作用に、
治具の弾性・接地摩擦が加わっている。機械共振のみ、ループのみとは断定しない。
J5≈0は既に方向確認済みの別課題であり、制御失敗の証拠ではない。

## 実装した候補（既定値は従来動作と同じ）

- `--telemetry lean`: ノイズの大きい0x701Bを読まない。速度はtype2帰還から得て、1周期あたりの往復を4回から3回にする。
- `--control-hz 100`: 参照の段差を半分にする。hostタイミング仮説の切り分け用。
- 全run: type2帰還をデコードして記録（`fb_position_rad`/`fb_velocity_radps`/`fb_torque_nm`/`fb_mode`）。
  運転中にmode≠2になったら中断する。指令時刻`command_perf_ns`と`target_time_s`も記録する。
- `--temp-gain spd_kp=7.5 --gain-baseline config/motor-gains-readonly.json`:
  - 対象はloc_kp/spd_kp/spd_kiのみ。基準値の0.5〜1.6倍、振幅5°以下、2A以下に限る。
  - 変更前に実機の値が基準値と一致することを確認し、出力OFF中に書いてreadbackする。
  - 終了時は3回DISABLEを送った後、ACKでmode 0を確認できた場合だけ基準値へ戻してreadbackする。
  - 確認できない、または戻せない場合は`raw/GAIN_RESTORE_REQUIRED.json`を作り、
    同じ`raw/`での次のrunを拒否する。
  - 速度フィルタ値はindex（0x7021/0x7027）が資料間で食い違うため対象外。
- `read-gains`（読み出しのみ）と`restore-gains --execute`（ACK付きDISABLE→基準値を書き込みreadback、成功時に上記ファイルを解除）を追加。
- 送信できるフレームは3/4/17/18のみ。ゼロ点設定(6)・ID変更(7)・Flash保存(22)などはコード上で拒否する。
- 電流上限が2.0Aを超える設定は拒否する。`--return-only`の自動原点復帰は従来どおり。
- 未実装: MITモード（kp/kd＋トルクFF）。mode0でのトルク制限挙動が一次資料で未確認のため。

## 次の実機試験（±5°、2A、CSP、vmax .05、amax .1、motor-speed-limit .1。基準run=5deg-2a-01と同じ条件）

各試験はF405の記録を50Hzで同時に取る。各条件を2回、A B B Aの順で行い、ドリフトと区別する。
原点から外れて止まった場合は`--return-only`で戻す。共通引数:

```powershell
$C = '--port COM13 --motor-id 1 --model rs-02 --ratio 1 --direction 1 --current-limit 2 --travel-deg 7 --amplitude-deg 5 --vmax .05 --amax .1 --motor-speed-limit .1 --capture-hz 50 --origin-json experiments/2026-11-19_swing/config/fixture-zero-02.json --execute'
python tools/experiments/robstride_swing.py read-gains --port COM13 --motor-id 1 --output experiments/2026-11-19_swing/raw/gains-pre-ab-01
# A: 新コードで従来条件を再実行（回帰確認と再現性）
python tools/experiments/robstride_swing.py run @($C -split ' ') --output experiments/2026-11-19_swing/raw/motor-ab-base-01
# H: hostタイミング要因の切り分け
python tools/experiments/robstride_swing.py run @($C -split ' ') --telemetry lean --control-hz 100 --output experiments/2026-11-19_swing/raw/motor-ab-lean100-01
# G: 速度ループ仮説（一時RAMゲイン、終了時に自動復元）
python tools/experiments/robstride_swing.py run @($C -split ' ') --temp-gain spd_kp=7.5 --gain-baseline experiments/2026-11-19_swing/config/motor-gains-readonly.json --output experiments/2026-11-19_swing/raw/motor-ab-spdkp75-01
python tools/experiments/robstride_swing.py read-gains --port COM13 --motor-id 1 --output experiments/2026-11-19_swing/raw/gains-post-spdkp75-01
# 評価（raw不変、processedは上書きしない）
python experiments/2026-11-19_swing/analysis/robstride_ripple.py experiments/2026-11-19_swing/raw/motor-ab-spdkp75-01 --sensor experiments/2026-11-19_swing/raw/sensor-ab-spdkp75-01 --output experiments/2026-11-19_swing/processed/ripple-ab-spdkp75-01.json
```

判定:
- **改善**: 2回とも、モーター速度リップルrmsとgyroリップルrmsが基準2回の範囲を下回る。
  かつ最大誤差が悪化せず、ピーク電流も2A未満。
- **ゲインで周波数・振幅が変わる** → ループ要因。**変わらない** → 機械・摩擦要因が主。
  次の候補は spd_kp 3.5（0.7倍）または spd_ki。一度に1つだけ変える。
- **即中止**: 新しい高周波振動・異音、ガードで停止、`GAIN_RESTORE_REQUIRED.json`の出現。

## 戻し方

- ゲインは自動で戻る。`read-gains`の結果が`config/motor-gains-readonly.json`と一致することを確認する。
- 戻らない場合は出力OFFのまま`restore-gains --gain-baseline ... --execute --output raw/gain-restore-NN`を実行する
  （出力先は`raw/`の直下にすると停止ファイルが解除される）。
  それも失敗したらモーターの電源を入れ直す。Flash保存（type22）は送っていないので、電源再投入で既定値に戻る見込み（仮説）。電源投入後に`read-gains`で確認する。
- スクリプトを戻す場合は上記の`robstride_swing-before-claude.py`を使う。既存CLIの既定動作は変えていない。
