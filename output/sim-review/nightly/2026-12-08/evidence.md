# 2026-12-08 夜間シム試験

状態 `completed`。元ログ [straight-f405-lab-20261208-night](../../../../tmp/straight-f405-lab-20261208-night/)。

## 解釈と次の実験

採否はno_candidate。走行失敗0件と採否合格は別で、独立検証は未実施。後退15°/mは25°/m比で平均横ずれRMSも1.66 mm改善したが、最悪ペアではピーク輪速が44.40 rpm増えた。25°/m比の平均ピーク横ずれ改善は後退15が2.96 mm、前進20が0.98 mm、後退0が1.37 mmで、A/A由来の実効閾値（後退73.18 mm、前進38.76 mm）にいずれも未達。後退0の最高輪速は255.75 rpm。第3試行は後退0であり、前進15は未実施。前進15を同じnominalモデル、摩擦0.35～0.80、注入斜行角−0.75°・0°・+0.75°、同一乱数で対比較し、改善閾値と全ガードレールを満たせば『前進ではゲイン変更だけで基準を満たせない』という仮説を反証できる。未達でもゲイン探索全体やモデルの限界とは断定しない。後退ではexplore/1とexplore/13を同条件で再走し、推定横位置をシム真値に置き換えて横ずれ・補正指令・輪速の時系列を比較する。悪化が残れば、推定誤差が主因という仮説は支持されない。注入斜行角はシム外乱であり、実機のアライメント誤差ではない。固定基準を通過した候補だけを未使用の条件・乱数で独立検証する。

## 比較表

|条件|指標|単位|基準|候補|候補−基準|
|---|---|---|---:|---:|---:|

|120 rpm・前進・コース方位補正|平均ピーク横ずれ|mm|25.6123|30.3300|+4.7178|

|120 rpm・前進・コース方位補正|平均横ずれRMS|mm|15.5274|18.7127|+3.1853|

|120 rpm・前進・コース方位補正|平均停止誤差|mm|58.4042|53.4506|-4.9536|

|120 rpm・後退・コース方位補正|平均ピーク横ずれ|mm|26.3903|25.3868|-1.0034|

|120 rpm・後退・コース方位補正|平均横ずれRMS|mm|15.6866|15.3640|-0.3226|

|120 rpm・後退・コース方位補正|平均停止誤差|mm|62.1501|63.3960|+1.2459|

|120 rpm・前進・方位＋横位置補正|平均ピーク横ずれ|mm|25.6123|31.0853|+5.4730|

|120 rpm・前進・方位＋横位置補正|平均横ずれRMS|mm|15.5274|19.3091|+3.7817|

|120 rpm・前進・方位＋横位置補正|平均停止誤差|mm|58.4042|51.8255|-6.5787|

|120 rpm・後退・方位＋横位置補正|平均ピーク横ずれ|mm|26.3903|30.7670|+4.3767|

|120 rpm・後退・方位＋横位置補正|平均横ずれRMS|mm|15.6866|17.8388|+2.1522|

|120 rpm・後退・方位＋横位置補正|平均停止誤差|mm|62.1501|63.1518|+1.0016|

|探索 120 rpm・後退・0→15°/m|平均ピーク横ずれ|mm|25.4327|24.9983|-0.4344|

|探索 120 rpm・後退・0→15°/m|平均横ずれRMS|mm|15.8432|15.1412|-0.7020|

|探索 120 rpm・後退・0→15°/m|平均停止誤差|mm|62.9827|62.4576|-0.5251|

|探索 120 rpm・後退・0→15°/m|平均ピーク輪速|rpm|142.9590|148.6002|+5.6412|

|探索 120 rpm・後退・25→15°/m|平均ピーク横ずれ|mm|27.9550|24.9983|-2.9567|

|探索 120 rpm・後退・25→15°/m|平均横ずれRMS|mm|16.7999|15.1412|-1.6587|

|探索 120 rpm・後退・25→15°/m|平均停止誤差|mm|62.9817|62.4576|-0.5241|

|探索 120 rpm・後退・25→15°/m|平均ピーク輪速|rpm|148.0023|148.6002|+0.5979|

|探索 120 rpm・前進・0→20°/m|平均ピーク横ずれ|mm|26.8584|30.9239|+4.0655|

|探索 120 rpm・前進・0→20°/m|平均横ずれRMS|mm|16.5948|18.5238|+1.9290|

|探索 120 rpm・前進・0→20°/m|平均停止誤差|mm|55.9266|55.3763|-0.5503|

|探索 120 rpm・前進・0→20°/m|平均ピーク輪速|rpm|133.3977|133.5294|+0.1317|

|探索 120 rpm・前進・25→20°/m|平均ピーク横ずれ|mm|31.9040|30.9239|-0.9801|

|探索 120 rpm・前進・25→20°/m|平均横ずれRMS|mm|18.9059|18.5238|-0.3821|

|探索 120 rpm・前進・25→20°/m|平均停止誤差|mm|56.2201|55.3763|-0.8438|

|探索 120 rpm・前進・25→20°/m|平均ピーク輪速|rpm|132.9615|133.5294|+0.5678|

|探索 120 rpm・後退・25→0°/m|平均ピーク横ずれ|mm|27.9550|26.5832|-1.3718|

|探索 120 rpm・後退・25→0°/m|平均横ずれRMS|mm|16.7999|16.1187|-0.6812|

|探索 120 rpm・後退・25→0°/m|平均停止誤差|mm|62.9817|63.0969|+0.1152|

|探索 120 rpm・後退・25→0°/m|平均ピーク輪速|rpm|148.0023|153.6306|+5.6282|

## 追加実験の履歴

判定　探索合格なし。

A/A再現差の採点用ノイズ床　後退 36.59 mm、前進 19.38 mm

### Astra 診断（plateau）

undetermined

cross_trackの平均ピーク横偏差の改善は、後退/15で2.96 mm、前進/20で0.98 mmにとどまり、A/A比較に基づく実効改善閾値（それぞれ73.18 mm、38.76 mm）に届かない。両候補とも両コースで、横偏差・停止誤差・停止時間・車輪RPMの最悪差が契約上限を超えた。ただし、方向とゲインを同時に変えた2候補しかなく、物理モデルもnominalのみなので、探索範囲・物理モデル・制御構造のどれが律速かは特定できない。

残り1枠では前進/15を試し、前進/20と同じ12ケース・乱数条件・nominalモデルで、それぞれを同じ基準制御と対比較する。方向を固定したゲイン変更だけで実効改善閾値と最悪差の全上限を満たせば、「制御構造またはモデルの変更が必須」という仮説は反証される。未達でも探索範囲全体の限界とはせず、次は失敗ケースの横偏差・補正指令・車輪RPMの時系列を実機ログと照合し、モデル応答のずれと実機でも再現する制御応答を切り分ける。採否は変更しない。

### 実験 1（reverse/15）

Optuna TPEが選んだ候補

事前予測　固定契約に従い基準との差を測定する。

[条件・結果・波形の保存先](../../../../tmp/straight-f405-lab-20261208-night/api-probes/round-1/)

探索　見送り。fixed_course: worst_peak_lateral_m、fixed_course: worst_stop_error_m、fixed_course: worst_stop_time_s、fixed_course: worst_peak_wheel_rpm、cross_track: peak_lateral_m、cross_track: worst_peak_lateral_m、cross_track: worst_stop_error_m、cross_track: worst_stop_time_s、cross_track: worst_peak_wheel_rpm

### 実験 2（forward/20）

Optuna TPEが選んだ候補

事前予測　固定契約に従い基準との差を測定する。

[条件・結果・波形の保存先](../../../../tmp/straight-f405-lab-20261208-night/api-probes/round-2/)

探索　見送り。fixed_course: peak_lateral_m、fixed_course: cross_track_rms_m、fixed_course: worst_peak_lateral_m、fixed_course: worst_stop_error_m、fixed_course: worst_stop_time_s、fixed_course: worst_peak_wheel_rpm、cross_track: peak_lateral_m、cross_track: worst_peak_lateral_m、cross_track: worst_stop_error_m、cross_track: worst_stop_time_s、cross_track: worst_peak_wheel_rpm

### 実験 3（reverse/0）

Optuna TPEが選んだ候補

事前予測　固定契約に従い基準との差を測定する。

[条件・結果・波形の保存先](../../../../tmp/straight-f405-lab-20261208-night/api-probes/round-3/)

探索　見送り。cross_track: peak_lateral_m、cross_track: worst_peak_lateral_m、cross_track: worst_stop_error_m、cross_track: worst_peak_wheel_rpm

## 並列数の判断履歴

## 機械可読の試験条件と全測定値

summary は予定試験、probes は追加比較。source から条件別の結果を参照できる。

```json
{
  "summary": {
    "backend": "Isaac Lab CUDA",
    "rpm": 120,
    "distance_m": 3.0,
    "status": "completed",
    "completed_runs": 72,
    "planned_runs": 72,
    "smoke": false,
    "probe": null,
    "validation": false,
    "reference_gains": [
      25.0,
      25.0
    ],
    "phase": "explore",
    "course_comparison": {
      "current": {
        "forward": {
          "runs": 12,
          "failures": 0,
          "mean": {
            "peak_lateral_m": 0.025612252469044475,
            "cross_track_rms_m": 0.0155273832635115,
            "peak_yaw_deg": 0.15026444464690533,
            "stop_error_m": 0.05840423299819997,
            "stop_time_s": 10.108333333333334,
            "peak_wheel_rpm": 134.68602816263834,
            "estimate_peak_error_m": 0.02982581615035967,
            "peak_correction_deg": 0.0
          },
          "worst": {
            "peak_lateral_m": 0.041071925197049,
            "cross_track_rms_m": 0.023706558493751008,
            "peak_yaw_deg": 0.34621116196206003,
            "stop_error_m": 0.06520865111636187,
            "stop_time_s": 10.3,
            "peak_wheel_rpm": 157.57418823242188,
            "estimate_peak_error_m": 0.05439863742361514,
            "peak_correction_deg": 0.0
          }
        },
        "reverse": {
          "runs": 12,
          "failures": 0,
          "mean": {
            "peak_lateral_m": 0.026390257482968246,
            "cross_track_rms_m": 0.015686606646512443,
            "peak_yaw_deg": 0.08031070045289823,
            "stop_error_m": 0.062150125134719215,
            "stop_time_s": 10.2125,
            "peak_wheel_rpm": 154.4123967488607,
            "estimate_peak_error_m": 0.027313507008484186,
            "peak_correction_deg": 0.0
          },
          "worst": {
            "peak_lateral_m": 0.04178250875798617,
            "cross_track_rms_m": 0.02492232290016622,
            "peak_yaw_deg": 0.14017247417100975,
            "stop_error_m": 0.0668248883997351,
            "stop_time_s": 10.4,
            "peak_wheel_rpm": 197.8367156982422,
            "estimate_peak_error_m": 0.05054992202940545,
            "peak_correction_deg": 0.0
          }
        }
      },
      "fixed_course": {
        "forward": {
          "runs": 12,
          "failures": 0,
          "mean": {
            "peak_lateral_m": 0.030330012955037535,
            "cross_track_rms_m": 0.018712689534191865,
            "peak_yaw_deg": 0.13462653888890466,
            "stop_error_m": 0.05345063468563046,
            "stop_time_s": 10.175,
            "peak_wheel_rpm": 132.73103014628092,
            "estimate_peak_error_m": 0.03665080118972516,
            "peak_correction_deg": 0.6275250262705722
          },
          "worst": {
            "peak_lateral_m": 0.060198103973855166,
            "cross_track_rms_m": 0.03727884963386133,
            "peak_yaw_deg": 0.2490371538525551,
            "stop_error_m": 0.06442967496564656,
            "stop_time_s": 10.4,
            "peak_wheel_rpm": 141.35374450683594,
            "estimate_peak_error_m": 0.07575476647727997,
            "peak_correction_deg": 0.9639867526376832
          }
        },
        "reverse": {
          "runs": 12,
          "failures": 0,
          "mean": {
            "peak_lateral_m": 0.02538681003571369,
            "cross_track_rms_m": 0.015364001995556993,
            "peak_yaw_deg": 0.0922561289690312,
            "stop_error_m": 0.06339604622367634,
            "stop_time_s": 10.175,
            "peak_wheel_rpm": 142.33026504516602,
            "estimate_peak_error_m": 0.02577678609409302,
            "peak_correction_deg": 0.4188212757388266
          },
          "worst": {
            "peak_lateral_m": 0.04714327921883088,
            "cross_track_rms_m": 0.02798777418749508,
            "peak_yaw_deg": 0.1513752442850489,
            "stop_error_m": 0.06732653632020158,
            "stop_time_s": 10.3,
            "peak_wheel_rpm": 179.7953643798828,
            "estimate_peak_error_m": 0.05965916647926789,
            "peak_correction_deg": 0.8459443818329081
          }
        }
      },
      "cross_track": {
        "forward": {
          "runs": 12,
          "failures": 0,
          "mean": {
            "peak_lateral_m": 0.031085254530988038,
            "cross_track_rms_m": 0.019309095138158993,
            "peak_yaw_deg": 0.13118940530500112,
            "stop_error_m": 0.051825529948131166,
            "stop_time_s": 10.179166666666667,
            "peak_wheel_rpm": 135.59601020812988,
            "estimate_peak_error_m": 0.03719895334750957,
            "peak_correction_deg": 0.9855365784394329
          },
          "worst": {
            "peak_lateral_m": 0.06098576603696593,
            "cross_track_rms_m": 0.0376736079980732,
            "peak_yaw_deg": 0.22620033602402145,
            "stop_error_m": 0.06534830836880223,
            "stop_time_s": 10.4,
            "peak_wheel_rpm": 161.13902282714844,
            "estimate_peak_error_m": 0.07631197224424131,
            "peak_correction_deg": 1.3964229850094598
          }
        },
        "reverse": {
          "runs": 12,
          "failures": 0,
          "mean": {
            "peak_lateral_m": 0.030766981678058015,
            "cross_track_rms_m": 0.017838825400632474,
            "peak_yaw_deg": 0.08001524845199744,
            "stop_error_m": 0.06315175301825286,
            "stop_time_s": 10.158333333333335,
            "peak_wheel_rpm": 146.89361699422201,
            "estimate_peak_error_m": 0.034962328423395535,
            "peak_correction_deg": 0.6058968204171931
          },
          "worst": {
            "peak_lateral_m": 0.05735085592094502,
            "cross_track_rms_m": 0.032656393180556076,
            "peak_yaw_deg": 0.14160282807085878,
            "stop_error_m": 0.06871308822926814,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 216.9776611328125,
            "estimate_peak_error_m": 0.0700901003820046,
            "peak_correction_deg": 1.2345503990252804
          }
        }
      }
    },
    "paired_conditions": [
      {
        "scenario_id": "explore/0",
        "friction": 0.8,
        "direction": 1,
        "injected_steer_deg": -0.75,
        "measurements": {
          "current": {
            "environment": 0,
            "failed": false,
            "peak_lateral_m": 0.0351965214110419,
            "cross_track_rms_m": 0.022656185658867532,
            "peak_yaw_deg": 0.34621116196206003,
            "stop_error_m": 0.05689847400559289,
            "stop_time_s": 10.05,
            "peak_wheel_rpm": 157.57418823242188,
            "estimate_peak_error_m": 0.05439863742361514,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 0,
            "failed": false,
            "peak_lateral_m": 0.060198103973855166,
            "cross_track_rms_m": 0.03727884963386133,
            "peak_yaw_deg": 0.2490371538525551,
            "stop_error_m": 0.028470056607908134,
            "stop_time_s": 10.4,
            "peak_wheel_rpm": 141.35374450683594,
            "estimate_peak_error_m": 0.07575476647727997,
            "peak_correction_deg": 0.9639867526376832
          },
          "cross_track": {
            "environment": 0,
            "failed": false,
            "peak_lateral_m": 0.05502849071668703,
            "cross_track_rms_m": 0.03412039291278167,
            "peak_yaw_deg": 0.22620033602402145,
            "stop_error_m": 0.03004260422646876,
            "stop_time_s": 10.350000000000001,
            "peak_wheel_rpm": 160.15647888183594,
            "estimate_peak_error_m": 0.0642374035661133,
            "peak_correction_deg": 0.9825893069076422
          }
        }
      },
      {
        "scenario_id": "explore/1",
        "friction": 0.65,
        "direction": -1,
        "injected_steer_deg": 0.0,
        "measurements": {
          "current": {
            "environment": 1,
            "failed": false,
            "peak_lateral_m": 0.0009423992102949308,
            "cross_track_rms_m": 0.0005441554763871685,
            "peak_yaw_deg": 0.0788778114432489,
            "stop_error_m": 0.0641932956324287,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 180.03781127929688,
            "estimate_peak_error_m": 0.007548122810559521,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 1,
            "failed": false,
            "peak_lateral_m": 0.010211293715125191,
            "cross_track_rms_m": 0.004525368962633649,
            "peak_yaw_deg": 0.11245896278336431,
            "stop_error_m": 0.0642941923810052,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 146.7708740234375,
            "estimate_peak_error_m": 0.025517853277808297,
            "peak_correction_deg": 0.7573302012322503
          },
          "cross_track": {
            "environment": 1,
            "failed": false,
            "peak_lateral_m": 0.028473493240995018,
            "cross_track_rms_m": 0.014443229154033822,
            "peak_yaw_deg": 0.11655032184017955,
            "stop_error_m": 0.06526564360979936,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 134.92652893066406,
            "estimate_peak_error_m": 0.049977424286527246,
            "peak_correction_deg": 1.2345503990252804
          }
        }
      },
      {
        "scenario_id": "explore/2",
        "friction": 0.65,
        "direction": -1,
        "injected_steer_deg": 0.75,
        "measurements": {
          "current": {
            "environment": 2,
            "failed": false,
            "peak_lateral_m": 0.03962383976206374,
            "cross_track_rms_m": 0.023880369593013234,
            "peak_yaw_deg": 0.07892160801318937,
            "stop_error_m": 0.06273058469514226,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 138.37472534179688,
            "estimate_peak_error_m": 0.03489637699350905,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 2,
            "failed": false,
            "peak_lateral_m": 0.04197950482967139,
            "cross_track_rms_m": 0.025256480514653984,
            "peak_yaw_deg": 0.08226330483327615,
            "stop_error_m": 0.06431862907209895,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 145.53811645507812,
            "estimate_peak_error_m": 0.03981879521014929,
            "peak_correction_deg": 0.22970198319102625
          },
          "cross_track": {
            "environment": 2,
            "failed": false,
            "peak_lateral_m": 0.03454757310105905,
            "cross_track_rms_m": 0.0196270678640254,
            "peak_yaw_deg": 0.0837125962801224,
            "stop_error_m": 0.06032774553000708,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 172.76229858398438,
            "estimate_peak_error_m": 0.03257312143994912,
            "peak_correction_deg": 0.2857673401161546
          }
        }
      },
      {
        "scenario_id": "explore/3",
        "friction": 0.35,
        "direction": 1,
        "injected_steer_deg": 0.0,
        "measurements": {
          "current": {
            "environment": 3,
            "failed": false,
            "peak_lateral_m": 0.00123791344267285,
            "cross_track_rms_m": 0.0008403589456626701,
            "peak_yaw_deg": 0.07877212272379097,
            "stop_error_m": 0.06520865111636187,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 127.17472076416016,
            "estimate_peak_error_m": 0.0030092134307364137,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 3,
            "failed": false,
            "peak_lateral_m": 0.00835101463104082,
            "cross_track_rms_m": 0.0033477893823553747,
            "peak_yaw_deg": 0.09477626348896706,
            "stop_error_m": 0.06343471540722101,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 125.76152801513672,
            "estimate_peak_error_m": 0.015928582932241114,
            "peak_correction_deg": 0.6612094826511897
          },
          "cross_track": {
            "environment": 3,
            "failed": false,
            "peak_lateral_m": 0.008789515458351382,
            "cross_track_rms_m": 0.004056266376657974,
            "peak_yaw_deg": 0.08302384617542202,
            "stop_error_m": 0.0641842178535339,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 129.9097137451172,
            "estimate_peak_error_m": 0.014185180627113589,
            "peak_correction_deg": 0.813226244460699
          }
        }
      },
      {
        "scenario_id": "explore/4",
        "friction": 0.8,
        "direction": 1,
        "injected_steer_deg": 0.0,
        "measurements": {
          "current": {
            "environment": 4,
            "failed": false,
            "peak_lateral_m": 0.001353336499019142,
            "cross_track_rms_m": 0.0007856118272104072,
            "peak_yaw_deg": 0.07921629496649985,
            "stop_error_m": 0.05912806011507543,
            "stop_time_s": 10.000000000000002,
            "peak_wheel_rpm": 132.45431518554688,
            "estimate_peak_error_m": 0.018687245630406496,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 4,
            "failed": false,
            "peak_lateral_m": 0.009161737460066877,
            "cross_track_rms_m": 0.005034720902796748,
            "peak_yaw_deg": 0.1004136990529787,
            "stop_error_m": 0.05970108445801792,
            "stop_time_s": 10.000000000000002,
            "peak_wheel_rpm": 133.94827270507812,
            "estimate_peak_error_m": 0.02286707420234095,
            "peak_correction_deg": 0.3441474056241434
          },
          "cross_track": {
            "environment": 4,
            "failed": false,
            "peak_lateral_m": 0.02772057534593453,
            "cross_track_rms_m": 0.015270805676883622,
            "peak_yaw_deg": 0.08875291298920729,
            "stop_error_m": 0.05809793402179908,
            "stop_time_s": 9.950000000000001,
            "peak_wheel_rpm": 132.74945068359375,
            "estimate_peak_error_m": 0.04676971885059612,
            "peak_correction_deg": 0.8516523184435618
          }
        }
      },
      {
        "scenario_id": "explore/5",
        "friction": 0.45,
        "direction": 1,
        "injected_steer_deg": -0.75,
        "measurements": {
          "current": {
            "environment": 5,
            "failed": false,
            "peak_lateral_m": 0.035788006053706856,
            "cross_track_rms_m": 0.023204763343500204,
            "peak_yaw_deg": 0.22805694293714396,
            "stop_error_m": 0.03300793824969528,
            "stop_time_s": 10.3,
            "peak_wheel_rpm": 129.5843963623047,
            "estimate_peak_error_m": 0.04774833512017461,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 5,
            "failed": false,
            "peak_lateral_m": 0.04495416679010272,
            "cross_track_rms_m": 0.02824007354346861,
            "peak_yaw_deg": 0.17596509863719234,
            "stop_error_m": 0.02753924797752516,
            "stop_time_s": 10.4,
            "peak_wheel_rpm": 127.59061431884766,
            "estimate_peak_error_m": 0.0499515241770469,
            "peak_correction_deg": 0.8052491542626201
          },
          "cross_track": {
            "environment": 5,
            "failed": false,
            "peak_lateral_m": 0.05291628472327764,
            "cross_track_rms_m": 0.03327347830995439,
            "peak_yaw_deg": 0.13194611474580142,
            "stop_error_m": 0.026863726515850672,
            "stop_time_s": 10.4,
            "peak_wheel_rpm": 127.4319076538086,
            "estimate_peak_error_m": 0.06084390561103399,
            "peak_correction_deg": 1.0466715787740213
          }
        }
      },
      {
        "scenario_id": "explore/6",
        "friction": 0.35,
        "direction": 1,
        "injected_steer_deg": 0.75,
        "measurements": {
          "current": {
            "environment": 6,
            "failed": false,
            "peak_lateral_m": 0.03637058107639668,
            "cross_track_rms_m": 0.02255628589849523,
            "peak_yaw_deg": 0.03492972599008226,
            "stop_error_m": 0.06439559896016211,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 137.70375061035156,
            "estimate_peak_error_m": 0.03767433635975239,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 6,
            "failed": false,
            "peak_lateral_m": 0.041792572993700705,
            "cross_track_rms_m": 0.024616939618582183,
            "peak_yaw_deg": 0.06482264154533368,
            "stop_error_m": 0.0626729526898595,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 140.2081298828125,
            "estimate_peak_error_m": 0.04362152351803084,
            "peak_correction_deg": 0.24244999766832614
          },
          "cross_track": {
            "environment": 6,
            "failed": false,
            "peak_lateral_m": 0.02507943010521796,
            "cross_track_rms_m": 0.017995259948501468,
            "peak_yaw_deg": 0.06439665604673905,
            "stop_error_m": 0.06534830836880223,
            "stop_time_s": 10.3,
            "peak_wheel_rpm": 131.22438049316406,
            "estimate_peak_error_m": 0.022488659708833916,
            "peak_correction_deg": 1.1866263889482498
          }
        }
      },
      {
        "scenario_id": "explore/7",
        "friction": 0.45,
        "direction": -1,
        "injected_steer_deg": -0.75,
        "measurements": {
          "current": {
            "environment": 7,
            "failed": false,
            "peak_lateral_m": 0.03821578899498668,
            "cross_track_rms_m": 0.022355315576388778,
            "peak_yaw_deg": 0.06489353862164648,
            "stop_error_m": 0.0668248883997351,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 148.54188537597656,
            "estimate_peak_error_m": 0.020303408050587772,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 7,
            "failed": false,
            "peak_lateral_m": 0.02198015846346263,
            "cross_track_rms_m": 0.015553192608398261,
            "peak_yaw_deg": 0.10865433652867296,
            "stop_error_m": 0.06274117235947241,
            "stop_time_s": 10.3,
            "peak_wheel_rpm": 132.3442840576172,
            "estimate_peak_error_m": 0.012520259855291264,
            "peak_correction_deg": 0.8459443818329081
          },
          "cross_track": {
            "environment": 7,
            "failed": false,
            "peak_lateral_m": 0.019038635987656427,
            "cross_track_rms_m": 0.013983736037854888,
            "peak_yaw_deg": 0.06339182799354148,
            "stop_error_m": 0.06871308822926814,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 147.1177978515625,
            "estimate_peak_error_m": 0.012530345646804636,
            "peak_correction_deg": 1.0933858070804132
          }
        }
      },
      {
        "scenario_id": "explore/8",
        "friction": 0.8,
        "direction": -1,
        "injected_steer_deg": 0.75,
        "measurements": {
          "current": {
            "environment": 8,
            "failed": false,
            "peak_lateral_m": 0.03941127228882124,
            "cross_track_rms_m": 0.023600280866166883,
            "peak_yaw_deg": 0.09220481863889063,
            "stop_error_m": 0.05594689584443113,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 142.35032653808594,
            "estimate_peak_error_m": 0.03790892064716627,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 8,
            "failed": false,
            "peak_lateral_m": 0.03182397048015628,
            "cross_track_rms_m": 0.020452940529762986,
            "peak_yaw_deg": 0.09312839858682764,
            "stop_error_m": 0.05651994843876018,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 150.5789337158203,
            "estimate_peak_error_m": 0.020548884703520804,
            "peak_correction_deg": 0.3415164754527927
          },
          "cross_track": {
            "environment": 8,
            "failed": false,
            "peak_lateral_m": 0.04635571703419894,
            "cross_track_rms_m": 0.025902756041562943,
            "peak_yaw_deg": 0.0947090104758388,
            "stop_error_m": 0.05793638477496499,
            "stop_time_s": 10.000000000000002,
            "peak_wheel_rpm": 147.6497039794922,
            "estimate_peak_error_m": 0.052379192204334436,
            "peak_correction_deg": 0.5327644110983658
          }
        }
      },
      {
        "scenario_id": "explore/9",
        "friction": 0.8,
        "direction": -1,
        "injected_steer_deg": -0.75,
        "measurements": {
          "current": {
            "environment": 9,
            "failed": false,
            "peak_lateral_m": 0.03690052669431254,
            "cross_track_rms_m": 0.021479638640475623,
            "peak_yaw_deg": 0.07495882598362869,
            "stop_error_m": 0.053998851851261076,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 187.840576171875,
            "estimate_peak_error_m": 0.03803816147416516,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 9,
            "failed": false,
            "peak_lateral_m": 0.032561609405006964,
            "cross_track_rms_m": 0.019611488286937862,
            "peak_yaw_deg": 0.08415908739857514,
            "stop_error_m": 0.06097563250348559,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 141.632568359375,
            "estimate_peak_error_m": 0.030302974235946672,
            "peak_correction_deg": 0.4684308617830177
          },
          "cross_track": {
            "environment": 9,
            "failed": false,
            "peak_lateral_m": 0.05735085592094502,
            "cross_track_rms_m": 0.032656393180556076,
            "peak_yaw_deg": 0.07046588345960458,
            "stop_error_m": 0.056547678393571665,
            "stop_time_s": 10.05,
            "peak_wheel_rpm": 139.79598999023438,
            "estimate_peak_error_m": 0.0700901003820046,
            "peak_correction_deg": 0.5868141190825337
          }
        }
      },
      {
        "scenario_id": "explore/10",
        "friction": 0.35,
        "direction": -1,
        "injected_steer_deg": -0.75,
        "measurements": {
          "current": {
            "environment": 10,
            "failed": false,
            "peak_lateral_m": 0.04178250875798617,
            "cross_track_rms_m": 0.02492232290016622,
            "peak_yaw_deg": 0.14017247417100975,
            "stop_error_m": 0.06495401692705327,
            "stop_time_s": 10.4,
            "peak_wheel_rpm": 132.3159637451172,
            "estimate_peak_error_m": 0.03424247112160621,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 10,
            "failed": false,
            "peak_lateral_m": 0.044135824159621806,
            "cross_track_rms_m": 0.02603931138784396,
            "peak_yaw_deg": 0.1513752442850489,
            "stop_error_m": 0.06556740712743458,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 130.29196166992188,
            "estimate_peak_error_m": 0.0437278481283184,
            "peak_correction_deg": 0.33856129805885143
          },
          "cross_track": {
            "environment": 10,
            "failed": false,
            "peak_lateral_m": 0.0321895902016649,
            "cross_track_rms_m": 0.020027184402570345,
            "peak_yaw_deg": 0.14160282807085878,
            "stop_error_m": 0.06620200383713248,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 128.8045196533203,
            "estimate_peak_error_m": 0.024426230094798627,
            "peak_correction_deg": 0.629546764596487
          }
        }
      },
      {
        "scenario_id": "explore/11",
        "friction": 0.8,
        "direction": 1,
        "injected_steer_deg": 0.75,
        "measurements": {
          "current": {
            "environment": 11,
            "failed": false,
            "peak_lateral_m": 0.041071925197049,
            "cross_track_rms_m": 0.023106611879418825,
            "peak_yaw_deg": 0.3091328029851468,
            "stop_error_m": 0.06006412527657323,
            "stop_time_s": 9.950000000000001,
            "peak_wheel_rpm": 130.83047485351562,
            "estimate_peak_error_m": 0.0258267674100897,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 11,
            "failed": false,
            "peak_lateral_m": 0.01924549872949788,
            "cross_track_rms_m": 0.013584028998382418,
            "peak_yaw_deg": 0.16266900659661587,
            "stop_error_m": 0.06255187741164203,
            "stop_time_s": 9.950000000000001,
            "peak_wheel_rpm": 132.23635864257812,
            "estimate_peak_error_m": 0.010869596073211623,
            "peak_correction_deg": 0.9130067542812369
          },
          "cross_track": {
            "environment": 11,
            "failed": false,
            "peak_lateral_m": 0.02139220110337625,
            "cross_track_rms_m": 0.01473486509573333,
            "peak_yaw_deg": 0.1754999887396309,
            "stop_error_m": 0.05748523462541666,
            "stop_time_s": 10.05,
            "peak_wheel_rpm": 161.13902282714844,
            "estimate_peak_error_m": 0.014144746625610825,
            "peak_correction_deg": 1.0523450109596926
          }
        }
      },
      {
        "scenario_id": "explore/12",
        "friction": 0.35,
        "direction": -1,
        "injected_steer_deg": 0.0,
        "measurements": {
          "current": {
            "environment": 12,
            "failed": false,
            "peak_lateral_m": 0.0006253627296913256,
            "cross_track_rms_m": 0.000345849201378872,
            "peak_yaw_deg": 0.06925480429757158,
            "stop_error_m": 0.06550613850461584,
            "stop_time_s": 10.3,
            "peak_wheel_rpm": 144.2044677734375,
            "estimate_peak_error_m": 0.007268841677644252,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 12,
            "failed": false,
            "peak_lateral_m": 0.011060032965248434,
            "cross_track_rms_m": 0.00645133241200223,
            "peak_yaw_deg": 0.07862550293046411,
            "stop_error_m": 0.0663788179221747,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 130.74644470214844,
            "estimate_peak_error_m": 0.025123988760623828,
            "peak_correction_deg": 0.36273037600419117
          },
          "cross_track": {
            "environment": 12,
            "failed": false,
            "peak_lateral_m": 0.012605437218822402,
            "cross_track_rms_m": 0.005184325666389773,
            "peak_yaw_deg": 0.06066541861753194,
            "stop_error_m": 0.06612714027527744,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 134.322265625,
            "estimate_peak_error_m": 0.023710828721202774,
            "peak_correction_deg": 1.0041173925993852
          }
        }
      },
      {
        "scenario_id": "explore/13",
        "friction": 0.65,
        "direction": -1,
        "injected_steer_deg": -0.75,
        "measurements": {
          "current": {
            "environment": 13,
            "failed": false,
            "peak_lateral_m": 0.0368121566593419,
            "cross_track_rms_m": 0.02167567397670173,
            "peak_yaw_deg": 0.09404627122373199,
            "stop_error_m": 0.06303106393832669,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 197.8367156982422,
            "estimate_peak_error_m": 0.03816358600256547,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 13,
            "failed": false,
            "peak_lateral_m": 0.02458344535736079,
            "cross_track_rms_m": 0.01565773808562032,
            "peak_yaw_deg": 0.09562471708554199,
            "stop_error_m": 0.06216728282399675,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 179.7953643798828,
            "estimate_peak_error_m": 0.011272652952579586,
            "peak_correction_deg": 0.5206688422463628
          },
          "cross_track": {
            "environment": 13,
            "failed": false,
            "peak_lateral_m": 0.042872162226763155,
            "cross_track_rms_m": 0.0260619909936803,
            "peak_yaw_deg": 0.07995479459461308,
            "stop_error_m": 0.06074832135894237,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 216.9776611328125,
            "estimate_peak_error_m": 0.043031377334323315,
            "peak_correction_deg": 0.3468637912992331
          }
        }
      },
      {
        "scenario_id": "explore/14",
        "friction": 0.35,
        "direction": 1,
        "injected_steer_deg": -0.75,
        "measurements": {
          "current": {
            "environment": 14,
            "failed": false,
            "peak_lateral_m": 0.036283350625599176,
            "cross_track_rms_m": 0.02147282405630663,
            "peak_yaw_deg": 0.12170889767838844,
            "stop_error_m": 0.06321464721710335,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 140.28590393066406,
            "estimate_peak_error_m": 0.05378281448150046,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 14,
            "failed": false,
            "peak_lateral_m": 0.05467034855100539,
            "cross_track_rms_m": 0.03412336366782084,
            "peak_yaw_deg": 0.11836493883188837,
            "stop_error_m": 0.03349244913431004,
            "stop_time_s": 10.3,
            "peak_wheel_rpm": 126.21540069580078,
            "estimate_peak_error_m": 0.07448560657712844,
            "peak_correction_deg": 0.9505470747852137
          },
          "cross_track": {
            "environment": 14,
            "failed": false,
            "peak_lateral_m": 0.05942553902468428,
            "cross_track_rms_m": 0.0376736079980732,
            "peak_yaw_deg": 0.0963903760378173,
            "stop_error_m": 0.02961470678801259,
            "stop_time_s": 10.4,
            "peak_wheel_rpm": 126.18624877929688,
            "estimate_peak_error_m": 0.07305631841449507,
            "peak_correction_deg": 1.0731805419012614
          }
        }
      },
      {
        "scenario_id": "explore/15",
        "friction": 0.35,
        "direction": -1,
        "injected_steer_deg": 0.75,
        "measurements": {
          "current": {
            "environment": 15,
            "failed": false,
            "peak_lateral_m": 0.04041459755125604,
            "cross_track_rms_m": 0.024133307630398677,
            "peak_yaw_deg": 0.04508317425327846,
            "stop_error_m": 0.06365578779995129,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 144.28076171875,
            "estimate_peak_error_m": 0.05054992202940545,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 15,
            "failed": false,
            "peak_lateral_m": 0.03623523046595756,
            "cross_track_rms_m": 0.02106991685634116,
            "peak_yaw_deg": 0.055369879511772524,
            "stop_error_m": 0.06313986672711458,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 137.7900390625,
            "estimate_peak_error_m": 0.030690802594253455,
            "peak_correction_deg": 0.28569974266862536
          },
          "cross_track": {
            "environment": 15,
            "failed": false,
            "peak_lateral_m": 0.04315222616085207,
            "cross_track_rms_m": 0.023958378813710268,
            "peak_yaw_deg": 0.06236446948625485,
            "stop_error_m": 0.06471568435435904,
            "stop_time_s": 10.250000000000002,
            "peak_wheel_rpm": 130.29183959960938,
            "estimate_peak_error_m": 0.04779456395992433,
            "peak_correction_deg": 0.7421328855493833
          }
        }
      },
      {
        "scenario_id": "explore/16",
        "friction": 0.45,
        "direction": -1,
        "injected_steer_deg": 0.0,
        "measurements": {
          "current": {
            "environment": 16,
            "failed": false,
            "peak_lateral_m": 0.000593664047644965,
            "cross_track_rms_m": 0.0003746640338950495,
            "peak_yaw_deg": 0.06513444014336756,
            "stop_error_m": 0.06247561631520693,
            "stop_time_s": 10.3,
            "peak_wheel_rpm": 143.38902282714844,
            "estimate_peak_error_m": 0.0014812881416401656,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 16,
            "failed": false,
            "peak_lateral_m": 0.0011912276277389333,
            "cross_track_rms_m": 0.0006626556233433282,
            "peak_yaw_deg": 0.09435704972625558,
            "stop_error_m": 0.06732653632020158,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 134.9517364501953,
            "estimate_peak_error_m": 0.0040210878804984185,
            "peak_correction_deg": 0.3138992725545073
          },
          "cross_track": {
            "environment": 16,
            "failed": false,
            "peak_lateral_m": 0.0052057545282664375,
            "cross_track_rms_m": 0.00321472724739066,
            "peak_yaw_deg": 0.04679675553609286,
            "stop_error_m": 0.06569641930661074,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 133.46922302246094,
            "estimate_peak_error_m": 0.008584835539084918,
            "peak_correction_deg": 0.25960366488601805
          }
        }
      },
      {
        "scenario_id": "explore/17",
        "friction": 0.45,
        "direction": 1,
        "injected_steer_deg": 0.0,
        "measurements": {
          "current": {
            "environment": 17,
            "failed": false,
            "peak_lateral_m": 0.003074051709099912,
            "cross_track_rms_m": 0.0016273750570683363,
            "peak_yaw_deg": 0.15036910937416792,
            "stop_error_m": 0.06188990405171735,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 128.46261596679688,
            "estimate_peak_error_m": 0.012392140282643333,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 17,
            "failed": false,
            "peak_lateral_m": 0.014748299748884475,
            "cross_track_rms_m": 0.007543432203440754,
            "peak_yaw_deg": 0.15860475298887877,
            "stop_error_m": 0.06137210777804647,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 128.34600830078125,
            "estimate_peak_error_m": 0.030564336926924025,
            "peak_correction_deg": 0.6355026249668186
          },
          "cross_track": {
            "environment": 17,
            "failed": false,
            "peak_lateral_m": 0.014294375585473251,
            "cross_track_rms_m": 0.006426997250305269,
            "peak_yaw_deg": 0.16019147565458525,
            "stop_error_m": 0.06115275612819593,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 131.76248168945312,
            "estimate_peak_error_m": 0.025627677129662706,
            "peak_correction_deg": 0.8809002467835416
          }
        }
      },
      {
        "scenario_id": "explore/18",
        "friction": 0.65,
        "direction": 1,
        "injected_steer_deg": -0.75,
        "measurements": {
          "current": {
            "environment": 18,
            "failed": false,
            "peak_lateral_m": 0.03570582172918513,
            "cross_track_rms_m": 0.02219860101291318,
            "peak_yaw_deg": 0.11649845734285691,
            "stop_error_m": 0.05489564878752695,
            "stop_time_s": 10.000000000000002,
            "peak_wheel_rpm": 129.50514221191406,
            "estimate_peak_error_m": 0.05091831371832087,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 18,
            "failed": false,
            "peak_lateral_m": 0.04683263991574449,
            "cross_track_rms_m": 0.028845402969881497,
            "peak_yaw_deg": 0.12527641513233334,
            "stop_error_m": 0.053614678602054155,
            "stop_time_s": 10.000000000000002,
            "peak_wheel_rpm": 134.1214599609375,
            "estimate_peak_error_m": 0.06057905696133775,
            "peak_correction_deg": 0.39407051224780953
          },
          "cross_track": {
            "environment": 18,
            "failed": false,
            "peak_lateral_m": 0.06098576603696593,
            "cross_track_rms_m": 0.03624897536357892,
            "peak_yaw_deg": 0.1407425551868755,
            "stop_error_m": 0.05408384859398074,
            "stop_time_s": 10.000000000000002,
            "peak_wheel_rpm": 130.3280487060547,
            "estimate_peak_error_m": 0.07631197224424131,
            "peak_correction_deg": 0.6409985451808646
          }
        }
      },
      {
        "scenario_id": "explore/19",
        "friction": 0.65,
        "direction": 1,
        "injected_steer_deg": 0.0,
        "measurements": {
          "current": {
            "environment": 19,
            "failed": false,
            "peak_lateral_m": 0.0007546593523072298,
            "cross_track_rms_m": 0.00047181830270188037,
            "peak_yaw_deg": 0.0927967323178791,
            "stop_error_m": 0.06376180249983943,
            "stop_time_s": 10.05,
            "peak_wheel_rpm": 134.00218200683594,
            "estimate_peak_error_m": 0.003247400417245321,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 19,
            "failed": false,
            "peak_lateral_m": 0.010970266287745667,
            "cross_track_rms_m": 0.006402533314413678,
            "peak_yaw_deg": 0.1035360230680169,
            "stop_error_m": 0.06255586808734703,
            "stop_time_s": 10.05,
            "peak_wheel_rpm": 134.73086547851562,
            "estimate_peak_error_m": 0.022161114117118914,
            "peak_correction_deg": 0.3524056646196442
          },
          "cross_track": {
            "environment": 19,
            "failed": false,
            "peak_lateral_m": 0.018857675227957005,
            "cross_track_rms_m": 0.010491140889387933,
            "peak_yaw_deg": 0.10108578498829957,
            "stop_error_m": 0.05703055107527577,
            "stop_time_s": 10.05,
            "peak_wheel_rpm": 128.23724365234375,
            "estimate_peak_error_m": 0.03156320831942738,
            "peak_correction_deg": 0.5872488125051814
          }
        }
      },
      {
        "scenario_id": "explore/20",
        "friction": 0.8,
        "direction": -1,
        "injected_steer_deg": 0.0,
        "measurements": {
          "current": {
            "environment": 20,
            "failed": false,
            "peak_lateral_m": 0.001058259275183271,
            "cross_track_rms_m": 0.0006163438138659174,
            "peak_yaw_deg": 0.08378736259948028,
            "stop_error_m": 0.05815390364639361,
            "stop_time_s": 10.05,
            "peak_wheel_rpm": 151.19189453125,
            "estimate_peak_error_m": 0.006818595721224874,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 20,
            "failed": false,
            "peak_lateral_m": 0.0017361437403834445,
            "cross_track_rms_m": 0.0010998244916511,
            "peak_yaw_deg": 0.05757698233651354,
            "stop_error_m": 0.06179911727190124,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 145.06385803222656,
            "estimate_peak_error_m": 0.006117119050858355,
            "peak_correction_deg": 0.2166914466577172
          },
          "cross_track": {
            "environment": 20,
            "failed": false,
            "peak_lateral_m": 0.002953207771934363,
            "cross_track_rms_m": 0.0019772987320941077,
            "peak_yaw_deg": 0.06715454434083767,
            "stop_error_m": 0.06175533316949444,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 139.09213256835938,
            "estimate_peak_error_m": 0.006369736979459428,
            "peak_correction_deg": 0.23363532407369778
          }
        }
      },
      {
        "scenario_id": "explore/21",
        "friction": 0.45,
        "direction": 1,
        "injected_steer_deg": 0.75,
        "measurements": {
          "current": {
            "environment": 21,
            "failed": false,
            "peak_lateral_m": 0.03976811361196669,
            "cross_track_rms_m": 0.0237016046862421,
            "peak_yaw_deg": 0.12003983129912399,
            "stop_error_m": 0.05923085398840877,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 131.1834259033203,
            "estimate_peak_error_m": 0.032400110720426166,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 21,
            "failed": false,
            "peak_lateral_m": 0.03114556239146088,
            "cross_track_rms_m": 0.021195801290834572,
            "peak_yaw_deg": 0.12514226086327085,
            "stop_error_m": 0.061572903107987464,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 131.44918823242188,
            "estimate_peak_error_m": 0.027579416121672046,
            "peak_correction_deg": 0.712862841610264
          },
          "cross_track": {
            "environment": 21,
            "failed": false,
            "peak_lateral_m": 0.014455921166477037,
            "cross_track_rms_m": 0.011008560136828688,
            "peak_yaw_deg": 0.13833367296015808,
            "stop_error_m": 0.05967545023776921,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 133.9127197265625,
            "estimate_peak_error_m": 0.009096598663052916,
            "peak_correction_deg": 1.3964229850094598
          }
        }
      },
      {
        "scenario_id": "explore/22",
        "friction": 0.65,
        "direction": 1,
        "injected_steer_deg": 0.75,
        "measurements": {
          "current": {
            "environment": 22,
            "failed": false,
            "peak_lateral_m": 0.040742748920489125,
            "cross_track_rms_m": 0.023706558493751008,
            "peak_yaw_deg": 0.12544125618572366,
            "stop_error_m": 0.059155091710342944,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 137.47122192382812,
            "estimate_peak_error_m": 0.01782447880940514,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 22,
            "failed": false,
            "peak_lateral_m": 0.02188994398734534,
            "cross_track_rms_m": 0.014339338884464375,
            "peak_yaw_deg": 0.13691021260882508,
            "stop_error_m": 0.06442967496564656,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 136.810791015625,
            "estimate_peak_error_m": 0.005447016192369357,
            "peak_correction_deg": 0.554862049891916
          },
          "cross_track": {
            "environment": 22,
            "failed": false,
            "peak_lateral_m": 0.014077279877454163,
            "cross_track_rms_m": 0.010408791699221473,
            "peak_yaw_deg": 0.16770914411145554,
            "stop_error_m": 0.058327020942468444,
            "stop_time_s": 10.100000000000001,
            "peak_wheel_rpm": 134.1144256591797,
            "estimate_peak_error_m": 0.008062050409933692,
            "peak_correction_deg": 1.314576961399019
          }
        }
      },
      {
        "scenario_id": "explore/23",
        "friction": 0.45,
        "direction": -1,
        "injected_steer_deg": 0.75,
        "measurements": {
          "current": {
            "environment": 23,
            "failed": false,
            "peak_lateral_m": 0.04030271382403616,
            "cross_track_rms_m": 0.024311358049311158,
            "peak_yaw_deg": 0.07639327604573509,
            "stop_error_m": 0.0643304580620847,
            "stop_time_s": 10.350000000000001,
            "peak_wheel_rpm": 142.58460998535156,
            "estimate_peak_error_m": 0.05054238943173604,
            "peak_correction_deg": 0.0
          },
          "fixed_course": {
            "environment": 23,
            "failed": false,
            "peak_lateral_m": 0.04714327921883088,
            "cross_track_rms_m": 0.02798777418749508,
            "peak_yaw_deg": 0.09348008162206156,
            "stop_error_m": 0.0655239517364703,
            "stop_time_s": 10.15,
            "peak_wheel_rpm": 132.45899963378906,
            "estimate_peak_error_m": 0.05965916647926789,
            "peak_correction_deg": 0.34468042718366887
          },
          "cross_track": {
            "environment": 23,
            "failed": false,
            "peak_lateral_m": 0.04445912674353841,
            "cross_track_rms_m": 0.027028816673721104,
            "peak_yaw_deg": 0.07281453072849331,
            "stop_error_m": 0.06378559337960654,
            "stop_time_s": 10.200000000000001,
            "peak_wheel_rpm": 137.51344299316406,
            "estimate_peak_error_m": 0.04808018449233297,
            "peak_correction_deg": 0.32157994559936454
          }
        }
      }
    ],
    "paired_changes": {
      "current/fixed_course/+1": {
        "valid_pairs": 12,
        "total_pairs": 12,
        "improved_peak": 3,
        "improved_rms": 3,
        "mean_delta": {
          "peak_lateral_m": 0.00471776048599306,
          "cross_track_rms_m": 0.0031853062706803646,
          "peak_yaw_deg": -0.015637905758000652,
          "stop_error_m": -0.004953598312569511,
          "stop_time_s": 0.06666666666666658,
          "peak_wheel_rpm": -1.9549980163574219,
          "estimate_peak_error_m": 0.006824985039365491,
          "peak_correction_deg": 0.6275250262705722
        },
        "worst_delta": {
          "peak_lateral_m": 0.025001582562813263,
          "cross_track_rms_m": 0.014622663974993795,
          "peak_yaw_deg": 0.02989291555525142,
          "stop_error_m": 0.005274583255303611,
          "stop_time_s": 0.34999999999999964,
          "peak_wheel_rpm": 4.6163177490234375,
          "estimate_peak_error_m": 0.021356129053664824,
          "peak_correction_deg": 0.9639867526376832
        }
      },
      "current/fixed_course/-1": {
        "valid_pairs": 12,
        "total_pairs": 12,
        "improved_peak": 5,
        "improved_rms": 5,
        "mean_delta": {
          "peak_lateral_m": -0.001003447447254555,
          "cross_track_rms_m": -0.00032260465095544915,
          "peak_yaw_deg": 0.011945428516132969,
          "stop_error_m": 0.001245921088957121,
          "stop_time_s": -0.03749999999999979,
          "peak_wheel_rpm": -12.082131703694662,
          "estimate_peak_error_m": -0.0015367209143911647,
          "peak_correction_deg": 0.4188212757388266
        },
        "worst_delta": {
          "peak_lateral_m": 0.010434670235557109,
          "cross_track_rms_m": 0.006105483210623357,
          "peak_yaw_deg": 0.04376079790702647,
          "stop_error_m": 0.006976780652224512,
          "stop_time_s": 0.15000000000000036,
          "peak_wheel_rpm": 8.228607177734375,
          "estimate_peak_error_m": 0.017969730467248778,
          "peak_correction_deg": 0.8459443818329081
        }
      },
      "fixed_course/cross_track/+1": {
        "valid_pairs": 12,
        "total_pairs": 12,
        "improved_peak": 5,
        "improved_rms": 5,
        "mean_delta": {
          "peak_lateral_m": 0.000755241575950504,
          "cross_track_rms_m": 0.0005964056039671299,
          "peak_yaw_deg": -0.0034371335839035546,
          "stop_error_m": -0.0016251047374992906,
          "stop_time_s": 0.004166666666666726,
          "peak_wheel_rpm": 2.8649800618489585,
          "estimate_peak_error_m": 0.0005481521577844073,
          "peak_correction_deg": 0.35801155216886077
        },
        "worst_delta": {
          "peak_lateral_m": 0.01855883788586765,
          "cross_track_rms_m": 0.010236084774086874,
          "peak_yaw_deg": 0.030798931502630467,
          "stop_error_m": 0.0026753556789427257,
          "stop_time_s": 0.09999999999999964,
          "peak_wheel_rpm": 28.902664184570312,
          "estimate_peak_error_m": 0.023902644648255172,
          "peak_correction_deg": 0.9441763912799237
        }
      },
      "fixed_course/cross_track/-1": {
        "valid_pairs": 12,
        "total_pairs": 12,
        "improved_peak": 4,
        "improved_rms": 5,
        "mean_delta": {
          "peak_lateral_m": 0.005380171642344324,
          "cross_track_rms_m": 0.002474823405075481,
          "peak_yaw_deg": -0.012240880517033759,
          "stop_error_m": -0.00024429320542348104,
          "stop_time_s": -0.01666666666666646,
          "peak_wheel_rpm": 4.563351949055989,
          "estimate_peak_error_m": 0.009185542329302512,
          "peak_correction_deg": 0.18707554467836646
        },
        "worst_delta": {
          "peak_lateral_m": 0.024789246515938057,
          "cross_track_rms_m": 0.013044904893618214,
          "peak_yaw_deg": 0.009577562004324136,
          "stop_error_m": 0.00597191586979573,
          "stop_time_s": 0.05000000000000071,
          "peak_wheel_rpm": 37.18229675292969,
          "estimate_peak_error_m": 0.03978712614605792,
          "peak_correction_deg": 0.641387016595194
        }
      }
    },
    "fw_ver": null,
    "model_ver": "nominal",
    "ctrl_ver": "6174478f243f"
  },
  "probes": [
    {
      "plan": {
        "action": "explore",
        "choice": "reverse/15",
        "parameters": {
          "direction": "reverse",
          "lateral_gain_deg_per_m": 15
        },
        "trial_number": 0,
        "hypothesis": "Optuna TPEが選んだ候補",
        "prediction": "固定契約に従い基準との差を測定する。"
      },
      "result": {
        "backend": "Isaac Lab CUDA",
        "rpm": 120,
        "distance_m": 3.0,
        "status": "completed",
        "completed_runs": 36,
        "planned_runs": 36,
        "smoke": false,
        "probe": "reverse/15",
        "validation": false,
        "reference_gains": [
          25.0,
          25.0
        ],
        "phase": "explore",
        "course_comparison": {
          "fixed_course": {
            "forward": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            },
            "reverse": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.02543272751694965,
                "cross_track_rms_m": 0.015843188119696313,
                "peak_yaw_deg": 0.0745415259043772,
                "stop_error_m": 0.06298274446853813,
                "stop_time_s": 10.187500000000002,
                "peak_wheel_rpm": 142.9589869181315,
                "estimate_peak_error_m": 0.02587622518112027,
                "peak_correction_deg": 0.39483332231514895
              },
              "worst": {
                "peak_lateral_m": 0.04808101039095436,
                "cross_track_rms_m": 0.027950190425809866,
                "peak_yaw_deg": 0.12322539084033224,
                "stop_error_m": 0.07177008407127339,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 180.99951171875,
                "estimate_peak_error_m": 0.05253802924318825,
                "peak_correction_deg": 0.6891564823007662
              }
            }
          },
          "cross_track": {
            "forward": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            },
            "reverse": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.02795500259737413,
                "cross_track_rms_m": 0.01679990905332916,
                "peak_yaw_deg": 0.09292728303227686,
                "stop_error_m": 0.06298171402635584,
                "stop_time_s": 10.187500000000002,
                "peak_wheel_rpm": 148.00230916341147,
                "estimate_peak_error_m": 0.03042254542283195,
                "peak_correction_deg": 0.6115230366956649
              },
              "worst": {
                "peak_lateral_m": 0.0638636396150119,
                "cross_track_rms_m": 0.03636277135495583,
                "peak_yaw_deg": 0.11655032184017955,
                "stop_error_m": 0.06871308822926814,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 190.0406036376953,
                "estimate_peak_error_m": 0.07931096807003146,
                "peak_correction_deg": 1.2345503990252804
              }
            }
          },
          "probe": {
            "forward": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            },
            "reverse": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.024998347113061408,
                "cross_track_rms_m": 0.015141205709175824,
                "peak_yaw_deg": 0.07852059327750756,
                "stop_error_m": 0.06245760256019698,
                "stop_time_s": 10.204166666666667,
                "peak_wheel_rpm": 148.60016759236655,
                "estimate_peak_error_m": 0.027276812737323023,
                "peak_correction_deg": 0.5052792443051458
              },
              "worst": {
                "peak_lateral_m": 0.05357258166673268,
                "cross_track_rms_m": 0.030852554992425774,
                "peak_yaw_deg": 0.11987407408665263,
                "stop_error_m": 0.06807923377473468,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 189.44717407226562,
                "estimate_peak_error_m": 0.06491490768141085,
                "peak_correction_deg": 1.3302023266553316
              }
            }
          }
        },
        "paired_conditions": [
          {
            "scenario_id": "explore/1",
            "friction": 0.65,
            "direction": -1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 0,
                "failed": false,
                "peak_lateral_m": 0.007551955789389164,
                "cross_track_rms_m": 0.00480353534368501,
                "peak_yaw_deg": 0.11399318436627937,
                "stop_error_m": 0.06491904606080823,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 133.6132049560547,
                "estimate_peak_error_m": 0.015444144884729406,
                "peak_correction_deg": 0.39638629322198765
              },
              "cross_track": {
                "environment": 1,
                "failed": false,
                "peak_lateral_m": 0.028473493240995018,
                "cross_track_rms_m": 0.014443229154033822,
                "peak_yaw_deg": 0.11655032184017955,
                "stop_error_m": 0.06526564360979936,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 134.92652893066406,
                "estimate_peak_error_m": 0.049977424286527246,
                "peak_correction_deg": 1.2345503990252804
              },
              "probe": {
                "environment": 2,
                "failed": false,
                "peak_lateral_m": 0.014714193743269544,
                "cross_track_rms_m": 0.006993590785150456,
                "peak_yaw_deg": 0.09861936614345268,
                "stop_error_m": 0.06259064451094076,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 135.7781219482422,
                "estimate_peak_error_m": 0.025442242767643758,
                "peak_correction_deg": 0.6718600505380303
              }
            }
          },
          {
            "scenario_id": "explore/2",
            "friction": 0.65,
            "direction": -1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 5,
                "failed": false,
                "peak_lateral_m": 0.033048324697312836,
                "cross_track_rms_m": 0.020896317534871853,
                "peak_yaw_deg": 0.09894884148448568,
                "stop_error_m": 0.06254206192666434,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 133.84205627441406,
                "estimate_peak_error_m": 0.028128898365647675,
                "peak_correction_deg": 0.18751617355608874
              },
              "cross_track": {
                "environment": 3,
                "failed": false,
                "peak_lateral_m": 0.038032128118530184,
                "cross_track_rms_m": 0.022264364550489895,
                "peak_yaw_deg": 0.078173912279766,
                "stop_error_m": 0.06326835151316468,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 155.4765167236328,
                "estimate_peak_error_m": 0.03844806530381766,
                "peak_correction_deg": 0.21293154922864488
              },
              "probe": {
                "environment": 4,
                "failed": false,
                "peak_lateral_m": 0.01698715411676499,
                "cross_track_rms_m": 0.013382731775795778,
                "peak_yaw_deg": 0.09025616525897817,
                "stop_error_m": 0.06034547840936044,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 189.44717407226562,
                "estimate_peak_error_m": 0.008988626617754937,
                "peak_correction_deg": 0.790229367225614
              }
            }
          },
          {
            "scenario_id": "explore/7",
            "friction": 0.45,
            "direction": -1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 7,
                "failed": false,
                "peak_lateral_m": 0.026344937550780934,
                "cross_track_rms_m": 0.01789169036390157,
                "peak_yaw_deg": 0.07289561904050856,
                "stop_error_m": 0.06536917056624247,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 130.88638305664062,
                "estimate_peak_error_m": 0.01755091893940583,
                "peak_correction_deg": 0.6794272513540534
              },
              "cross_track": {
                "environment": 8,
                "failed": false,
                "peak_lateral_m": 0.019038635987656427,
                "cross_track_rms_m": 0.013983736037854888,
                "peak_yaw_deg": 0.06339182799354148,
                "stop_error_m": 0.06871308822926814,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 147.1177978515625,
                "estimate_peak_error_m": 0.012530345646804636,
                "peak_correction_deg": 1.0933858070804132
              },
              "probe": {
                "environment": 6,
                "failed": false,
                "peak_lateral_m": 0.0140957369713825,
                "cross_track_rms_m": 0.010726848794078307,
                "peak_yaw_deg": 0.0803634632862611,
                "stop_error_m": 0.06307040998504743,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 131.2815704345703,
                "estimate_peak_error_m": 0.013246825791236639,
                "peak_correction_deg": 1.3302023266553316
              }
            }
          },
          {
            "scenario_id": "explore/8",
            "friction": 0.8,
            "direction": -1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 9,
                "failed": false,
                "peak_lateral_m": 0.03182397048015628,
                "cross_track_rms_m": 0.020452940529762986,
                "peak_yaw_deg": 0.09312839858682764,
                "stop_error_m": 0.05651994843876018,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 150.5789337158203,
                "estimate_peak_error_m": 0.020548884703520804,
                "peak_correction_deg": 0.3415164754527927
              },
              "cross_track": {
                "environment": 10,
                "failed": false,
                "peak_lateral_m": 0.028475966779015316,
                "cross_track_rms_m": 0.01907242184928,
                "peak_yaw_deg": 0.1016814875772809,
                "stop_error_m": 0.057824942664717494,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 136.4847869873047,
                "estimate_peak_error_m": 0.018294242020731016,
                "peak_correction_deg": 0.5038352493931701
              },
              "probe": {
                "environment": 11,
                "failed": false,
                "peak_lateral_m": 0.03492681776828899,
                "cross_track_rms_m": 0.020897153736174345,
                "peak_yaw_deg": 0.08203949706555136,
                "stop_error_m": 0.054308527826173236,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 136.67637634277344,
                "estimate_peak_error_m": 0.03447232338803362,
                "peak_correction_deg": 0.24513692996254347
              }
            }
          },
          {
            "scenario_id": "explore/9",
            "friction": 0.8,
            "direction": -1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 14,
                "failed": false,
                "peak_lateral_m": 0.03307362476661657,
                "cross_track_rms_m": 0.02086262248537693,
                "peak_yaw_deg": 0.10080902075313247,
                "stop_error_m": 0.05750712460401264,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 139.51004028320312,
                "estimate_peak_error_m": 0.021877890366715814,
                "peak_correction_deg": 0.5567929123537668
              },
              "cross_track": {
                "environment": 12,
                "failed": false,
                "peak_lateral_m": 0.020759572970136086,
                "cross_track_rms_m": 0.014721111720090566,
                "peak_yaw_deg": 0.09024275944793203,
                "stop_error_m": 0.05944319786141827,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 188.603515625,
                "estimate_peak_error_m": 0.013082768732407525,
                "peak_correction_deg": 0.9716534553127834
              },
              "probe": {
                "environment": 13,
                "failed": false,
                "peak_lateral_m": 0.05175132325373255,
                "cross_track_rms_m": 0.02996916744404475,
                "peak_yaw_deg": 0.11987407408665263,
                "stop_error_m": 0.06046706999747453,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 140.07518005371094,
                "estimate_peak_error_m": 0.059421841175180304,
                "peak_correction_deg": 0.4422182882511301
              }
            }
          },
          {
            "scenario_id": "explore/10",
            "friction": 0.35,
            "direction": -1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 16,
                "failed": false,
                "peak_lateral_m": 0.042104506860790925,
                "cross_track_rms_m": 0.026171595671723755,
                "peak_yaw_deg": 0.12322539084033224,
                "stop_error_m": 0.06371222878592286,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 138.0865020751953,
                "estimate_peak_error_m": 0.047002465616284086,
                "peak_correction_deg": 0.28014162287067457
              },
              "cross_track": {
                "environment": 17,
                "failed": false,
                "peak_lateral_m": 0.030574669452591907,
                "cross_track_rms_m": 0.019114148085774156,
                "peak_yaw_deg": 0.10443208384953095,
                "stop_error_m": 0.06534259201151649,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 139.0917205810547,
                "estimate_peak_error_m": 0.02578927716050538,
                "peak_correction_deg": 0.44141332405387446
              },
              "probe": {
                "environment": 15,
                "failed": false,
                "peak_lateral_m": 0.04274029936206841,
                "cross_track_rms_m": 0.026121551741215686,
                "peak_yaw_deg": 0.05317522267867503,
                "stop_error_m": 0.06372177700930459,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 132.43309020996094,
                "estimate_peak_error_m": 0.04627117159322747,
                "peak_correction_deg": 0.25776913375319027
              }
            }
          },
          {
            "scenario_id": "explore/12",
            "friction": 0.35,
            "direction": -1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 18,
                "failed": false,
                "peak_lateral_m": 0.004596839153885757,
                "cross_track_rms_m": 0.0029630629972837827,
                "peak_yaw_deg": 0.02610657021742213,
                "stop_error_m": 0.07177008407127339,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 138.1748809814453,
                "estimate_peak_error_m": 0.013535256242665746,
                "peak_correction_deg": 0.1851710974736736
              },
              "cross_track": {
                "environment": 19,
                "failed": false,
                "peak_lateral_m": 0.001908483096378255,
                "cross_track_rms_m": 0.0010477315186482638,
                "peak_yaw_deg": 0.10541642655149985,
                "stop_error_m": 0.06771287755169997,
                "stop_time_s": 10.3,
                "peak_wheel_rpm": 134.86386108398438,
                "estimate_peak_error_m": 0.005135039224449613,
                "peak_correction_deg": 0.4010914352766193
              },
              "probe": {
                "environment": 20,
                "failed": false,
                "peak_lateral_m": 0.0046575489911434564,
                "cross_track_rms_m": 0.0030418725888551293,
                "peak_yaw_deg": 0.02806741189516515,
                "stop_error_m": 0.06807923377473468,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 134.3769989013672,
                "estimate_peak_error_m": 0.011735075599070713,
                "peak_correction_deg": 0.21185898436064982
              }
            }
          },
          {
            "scenario_id": "explore/13",
            "friction": 0.65,
            "direction": -1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 23,
                "failed": false,
                "peak_lateral_m": 0.02340236363137882,
                "cross_track_rms_m": 0.016900509224554664,
                "peak_yaw_deg": 0.0722779051871214,
                "stop_error_m": 0.06257283721085383,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 158.05502319335938,
                "estimate_peak_error_m": 0.021682011945074943,
                "peak_correction_deg": 0.6891564823007662
              },
              "cross_track": {
                "environment": 21,
                "failed": false,
                "peak_lateral_m": 0.051425704369368996,
                "cross_track_rms_m": 0.03051867090014055,
                "peak_yaw_deg": 0.058496288612815306,
                "stop_error_m": 0.06226492563289776,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 137.13369750976562,
                "estimate_peak_error_m": 0.059908821472945656,
                "peak_correction_deg": 0.41629869131025415
              },
              "probe": {
                "environment": 22,
                "failed": false,
                "peak_lateral_m": 0.026109067469465508,
                "cross_track_rms_m": 0.016645136675359808,
                "peak_yaw_deg": 0.0801772214516916,
                "stop_error_m": 0.061523142696256805,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 181.5375518798828,
                "estimate_peak_error_m": 0.01708076929569687,
                "peak_correction_deg": 0.5662712405661839
              }
            }
          },
          {
            "scenario_id": "explore/15",
            "friction": 0.35,
            "direction": -1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 25,
                "failed": false,
                "peak_lateral_m": 0.043613825734027445,
                "cross_track_rms_m": 0.02463391211889799,
                "peak_yaw_deg": 0.026209395291971305,
                "stop_error_m": 0.06420613813689169,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 130.20953369140625,
                "estimate_peak_error_m": 0.04301347696340901,
                "peak_correction_deg": 0.4759960967016002
              },
              "cross_track": {
                "environment": 26,
                "failed": false,
                "peak_lateral_m": 0.04081538645970695,
                "cross_track_rms_m": 0.022560548184178825,
                "peak_yaw_deg": 0.10772928050107566,
                "stop_error_m": 0.061541002200908856,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 130.65625,
                "estimate_peak_error_m": 0.0459978091629735,
                "peak_correction_deg": 0.7290270396133377
              },
              "probe": {
                "environment": 24,
                "failed": false,
                "peak_lateral_m": 0.03610680410580874,
                "cross_track_rms_m": 0.02088936340840113,
                "peak_yaw_deg": 0.10762856447814784,
                "stop_error_m": 0.06771815843314899,
                "stop_time_s": 10.3,
                "peak_wheel_rpm": 139.154296875,
                "estimate_peak_error_m": 0.03560993159132243,
                "peak_correction_deg": 0.3932590183390402
              }
            }
          },
          {
            "scenario_id": "explore/16",
            "friction": 0.45,
            "direction": -1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 27,
                "failed": false,
                "peak_lateral_m": 0.0036965785699075715,
                "cross_track_rms_m": 0.002042951237496603,
                "peak_yaw_deg": 0.04222633142592258,
                "stop_error_m": 0.0647256316891811,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 149.41331481933594,
                "estimate_peak_error_m": 0.01036822006722135,
                "peak_correction_deg": 0.16569074429034933
              },
              "cross_track": {
                "environment": 28,
                "failed": false,
                "peak_lateral_m": 0.0038499974456466246,
                "cross_track_rms_m": 0.0023381445878853336,
                "peak_yaw_deg": 0.10799940751334702,
                "stop_error_m": 0.0634064045869005,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 143.5613555908203,
                "estimate_peak_error_m": 0.00506940491846615,
                "peak_correction_deg": 0.23761521256029114
              },
              "probe": {
                "environment": 29,
                "failed": false,
                "peak_lateral_m": 0.0030230502366637713,
                "cross_track_rms_m": 0.0012112774538094097,
                "peak_yaw_deg": 0.058099597214180676,
                "stop_error_m": 0.06805768313689908,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 158.83189392089844,
                "estimate_peak_error_m": 0.004665608140064794,
                "peak_correction_deg": 0.2563080001783916
              }
            }
          },
          {
            "scenario_id": "explore/20",
            "friction": 0.8,
            "direction": -1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 32,
                "failed": false,
                "peak_lateral_m": 0.007854792578195102,
                "cross_track_rms_m": 0.004548929502990744,
                "peak_yaw_deg": 0.07216549276037654,
                "stop_error_m": 0.056361456602293636,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 180.99951171875,
                "estimate_peak_error_m": 0.018824504835580354,
                "peak_correction_deg": 0.26605417094453815
              },
              "cross_track": {
                "environment": 30,
                "failed": false,
                "peak_lateral_m": 0.008242353633451882,
                "cross_track_rms_m": 0.005172030696617797,
                "peak_yaw_deg": 0.10261155997173432,
                "stop_error_m": 0.06244732611881254,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 190.0406036376953,
                "estimate_peak_error_m": 0.01152637907432354,
                "peak_correction_deg": 0.3108189969911165
              },
              "probe": {
                "environment": 31,
                "failed": false,
                "peak_lateral_m": 0.0012955876714157433,
                "cross_track_rms_m": 0.0009632191147993185,
                "peak_yaw_deg": 0.06702651276296478,
                "stop_error_m": 0.06150384783537799,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 156.7748565673828,
                "estimate_peak_error_m": 0.0054724292072338785,
                "peak_correction_deg": 0.29325899082245965
              }
            }
          },
          {
            "scenario_id": "explore/23",
            "friction": 0.45,
            "direction": -1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 34,
                "failed": false,
                "peak_lateral_m": 0.04808101039095436,
                "cross_track_rms_m": 0.027950190425809866,
                "peak_yaw_deg": 0.052512160898146476,
                "stop_error_m": 0.06558720552955322,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 132.13845825195312,
                "estimate_peak_error_m": 0.05253802924318825,
                "peak_correction_deg": 0.5141505472614963
              },
              "cross_track": {
                "environment": 35,
                "failed": false,
                "peak_lateral_m": 0.0638636396150119,
                "cross_track_rms_m": 0.03636277135495583,
                "peak_yaw_deg": 0.07840204024861919,
                "stop_error_m": 0.058550216335166105,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 138.07107543945312,
                "estimate_peak_error_m": 0.07931096807003146,
                "peak_correction_deg": 0.7856552805021935
              },
              "probe": {
                "environment": 33,
                "failed": false,
                "peak_lateral_m": 0.05357258166673268,
                "cross_track_rms_m": 0.030852554992425774,
                "peak_yaw_deg": 0.07692002300836975,
                "stop_error_m": 0.05810525710764525,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 146.83489990234375,
                "estimate_peak_error_m": 0.06491490768141085,
                "peak_correction_deg": 0.6049786010091849
              }
            }
          }
        ],
        "paired_changes": {
          "fixed_course/cross_track/-1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 6,
            "improved_rms": 6,
            "mean_delta": {
              "peak_lateral_m": 0.0025222750804244818,
              "cross_track_rms_m": 0.0009567209336328476,
              "peak_yaw_deg": 0.018385757127899655,
              "stop_error_m": -1.0304421822852443e-06,
              "stop_time_s": -2.9605947323337506e-16,
              "peak_wheel_rpm": 5.043322245279948,
              "estimate_peak_error_m": 0.004546320241711677,
              "peak_correction_deg": 0.21668971438051593
            },
            "worst_delta": {
              "peak_lateral_m": 0.028023340737990177,
              "cross_track_rms_m": 0.013618161675585886,
              "peak_yaw_deg": 0.08151988520910436,
              "stop_error_m": 0.006085869516518905,
              "stop_time_s": 0.09999999999999964,
              "peak_wheel_rpm": 49.093475341796875,
              "estimate_peak_error_m": 0.03822680952787071,
              "peak_correction_deg": 0.8381641058032927
            }
          },
          "fixed_course/probe/-1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 5,
            "improved_rms": 7,
            "mean_delta": {
              "peak_lateral_m": -0.0004343804038882404,
              "cross_track_rms_m": -0.0007019824105204886,
              "peak_yaw_deg": 0.003979067373130363,
              "stop_error_m": -0.0005251419083411498,
              "stop_time_s": 0.01666666666666646,
              "peak_wheel_rpm": 5.641180674235026,
              "estimate_peak_error_m": 0.00140058755620275,
              "peak_correction_deg": 0.11044592198999685
            },
            "worst_delta": {
              "peak_lateral_m": 0.01867769848711598,
              "cross_track_rms_m": 0.00910654495866782,
              "peak_yaw_deg": 0.08141916918617653,
              "stop_error_m": 0.0051423912330843535,
              "stop_time_s": 0.09999999999999964,
              "peak_wheel_rpm": 55.60511779785156,
              "estimate_peak_error_m": 0.03754395080846449,
              "peak_correction_deg": 0.6507750753012782
            }
          },
          "cross_track/probe/-1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 8,
            "improved_rms": 8,
            "mean_delta": {
              "peak_lateral_m": -0.002956655484312722,
              "cross_track_rms_m": -0.0016587033441533361,
              "peak_yaw_deg": -0.014406689754769294,
              "stop_error_m": -0.0005241114661588645,
              "stop_time_s": 0.016666666666666757,
              "peak_wheel_rpm": 0.5978584289550781,
              "estimate_peak_error_m": -0.0031457326855089274,
              "peak_correction_deg": -0.10624379239051908
            },
            "worst_delta": {
              "peak_lateral_m": 0.030991750283596464,
              "cross_track_rms_m": 0.015248055723954185,
              "peak_yaw_deg": 0.029631314638720596,
              "stop_error_m": 0.006177156232240133,
              "stop_time_s": 0.15000000000000036,
              "peak_wheel_rpm": 44.40385437011719,
              "estimate_peak_error_m": 0.04633907244277278,
              "peak_correction_deg": 0.5772978179969691
            }
          }
        },
        "fw_ver": null,
        "model_ver": "nominal",
        "ctrl_ver": "f530ff64450c",
        "reference_ctrl_ver": "6174478f243f"
      },
      "source": "api-probes/round-1"
    },
    {
      "plan": {
        "action": "explore",
        "choice": "forward/20",
        "parameters": {
          "direction": "forward",
          "lateral_gain_deg_per_m": 20
        },
        "trial_number": 1,
        "hypothesis": "Optuna TPEが選んだ候補",
        "prediction": "固定契約に従い基準との差を測定する。"
      },
      "result": {
        "backend": "Isaac Lab CUDA",
        "rpm": 120,
        "distance_m": 3.0,
        "status": "completed",
        "completed_runs": 36,
        "planned_runs": 36,
        "smoke": false,
        "probe": "forward/20",
        "validation": false,
        "reference_gains": [
          25.0,
          25.0
        ],
        "phase": "explore",
        "course_comparison": {
          "fixed_course": {
            "forward": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.026858395129019885,
                "cross_track_rms_m": 0.016594823460781262,
                "peak_yaw_deg": 0.1245910411970712,
                "stop_error_m": 0.05592662371314002,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 133.3976682027181,
                "estimate_peak_error_m": 0.0301624358358181,
                "peak_correction_deg": 0.6454271922090136
              },
              "worst": {
                "peak_lateral_m": 0.060198103973855166,
                "cross_track_rms_m": 0.03727884963386133,
                "peak_yaw_deg": 0.2490371538525551,
                "stop_error_m": 0.0651301435060061,
                "stop_time_s": 10.4,
                "peak_wheel_rpm": 156.99859619140625,
                "estimate_peak_error_m": 0.07575476647727997,
                "peak_correction_deg": 1.1814396986867908
              }
            },
            "reverse": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            }
          },
          "cross_track": {
            "forward": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.03190401988158972,
                "cross_track_rms_m": 0.018905931697818384,
                "peak_yaw_deg": 0.13440320272163575,
                "stop_error_m": 0.0562201175858679,
                "stop_time_s": 10.0875,
                "peak_wheel_rpm": 132.96150970458984,
                "estimate_peak_error_m": 0.03785782451978665,
                "peak_correction_deg": 0.8196493513546195
              },
              "worst": {
                "peak_lateral_m": 0.06708656820366665,
                "cross_track_rms_m": 0.03902845763369778,
                "peak_yaw_deg": 0.2201694374550982,
                "stop_error_m": 0.0641842178535339,
                "stop_time_s": 10.3,
                "peak_wheel_rpm": 158.12542724609375,
                "estimate_peak_error_m": 0.08789568075249478,
                "peak_correction_deg": 1.089021919987759
              }
            },
            "reverse": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            }
          },
          "probe": {
            "forward": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.03092393253919676,
                "cross_track_rms_m": 0.018523802516877404,
                "peak_yaw_deg": 0.10960566158096441,
                "stop_error_m": 0.055376311903552335,
                "stop_time_s": 10.137500000000001,
                "peak_wheel_rpm": 133.52935918172201,
                "estimate_peak_error_m": 0.03775371899161099,
                "peak_correction_deg": 0.9364760944561197
              },
              "worst": {
                "peak_lateral_m": 0.07045992914938759,
                "cross_track_rms_m": 0.044186821222725076,
                "peak_yaw_deg": 0.19860361195091514,
                "stop_error_m": 0.06472570835178004,
                "stop_time_s": 10.4,
                "peak_wheel_rpm": 145.42312622070312,
                "estimate_peak_error_m": 0.08827521676441098,
                "peak_correction_deg": 1.2235841644278138
              }
            },
            "reverse": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            }
          }
        },
        "paired_conditions": [
          {
            "scenario_id": "explore/0",
            "friction": 0.8,
            "direction": 1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 0,
                "failed": false,
                "peak_lateral_m": 0.060198103973855166,
                "cross_track_rms_m": 0.03727884963386133,
                "peak_yaw_deg": 0.2490371538525551,
                "stop_error_m": 0.028470056607908134,
                "stop_time_s": 10.4,
                "peak_wheel_rpm": 141.35374450683594,
                "estimate_peak_error_m": 0.07575476647727997,
                "peak_correction_deg": 0.9639867526376832
              },
              "cross_track": {
                "environment": 1,
                "failed": false,
                "peak_lateral_m": 0.06312083964512594,
                "cross_track_rms_m": 0.03594834439373125,
                "peak_yaw_deg": 0.18425964745401302,
                "stop_error_m": 0.055942962997522105,
                "stop_time_s": 9.9,
                "peak_wheel_rpm": 127.4011001586914,
                "estimate_peak_error_m": 0.07766518931553609,
                "peak_correction_deg": 0.9939065588593963
              },
              "probe": {
                "environment": 2,
                "failed": false,
                "peak_lateral_m": 0.062408093313411406,
                "cross_track_rms_m": 0.03566825540571753,
                "peak_yaw_deg": 0.16579387810423896,
                "stop_error_m": 0.055158598339728915,
                "stop_time_s": 10.05,
                "peak_wheel_rpm": 128.8247833251953,
                "estimate_peak_error_m": 0.07801782784862869,
                "peak_correction_deg": 0.8757596946842697
              }
            }
          },
          {
            "scenario_id": "explore/3",
            "friction": 0.35,
            "direction": 1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 5,
                "failed": false,
                "peak_lateral_m": 0.010163904421368608,
                "cross_track_rms_m": 0.004736878229727126,
                "peak_yaw_deg": 0.052625190275193745,
                "stop_error_m": 0.0651301435060061,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 125.56260681152344,
                "estimate_peak_error_m": 0.015341773545051564,
                "peak_correction_deg": 0.5958213603231602
              },
              "cross_track": {
                "environment": 3,
                "failed": false,
                "peak_lateral_m": 0.008789515458351382,
                "cross_track_rms_m": 0.004056266376657974,
                "peak_yaw_deg": 0.08302384617542202,
                "stop_error_m": 0.0641842178535339,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 129.9097137451172,
                "estimate_peak_error_m": 0.014185180627113589,
                "peak_correction_deg": 0.813226244460699
              },
              "probe": {
                "environment": 4,
                "failed": false,
                "peak_lateral_m": 0.018840254502801912,
                "cross_track_rms_m": 0.010047838256924438,
                "peak_yaw_deg": 0.04641840324597979,
                "stop_error_m": 0.032099061386018146,
                "stop_time_s": 10.4,
                "peak_wheel_rpm": 140.54466247558594,
                "estimate_peak_error_m": 0.028833319178278936,
                "peak_correction_deg": 1.0589938050109662
              }
            }
          },
          {
            "scenario_id": "explore/4",
            "friction": 0.8,
            "direction": 1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 7,
                "failed": false,
                "peak_lateral_m": 0.014769146806883182,
                "cross_track_rms_m": 0.007483805045711817,
                "peak_yaw_deg": 0.1768030382966117,
                "stop_error_m": 0.0571487614982189,
                "stop_time_s": 10.05,
                "peak_wheel_rpm": 138.23138427734375,
                "estimate_peak_error_m": 0.028711321718382206,
                "peak_correction_deg": 0.7147749744127503
              },
              "cross_track": {
                "environment": 8,
                "failed": false,
                "peak_lateral_m": 0.02567282308693075,
                "cross_track_rms_m": 0.013668132367969422,
                "peak_yaw_deg": 0.16114617581604307,
                "stop_error_m": 0.052399666811626666,
                "stop_time_s": 10.000000000000002,
                "peak_wheel_rpm": 158.12542724609375,
                "estimate_peak_error_m": 0.04362679494972372,
                "peak_correction_deg": 0.9456201253713483
              },
              "probe": {
                "environment": 6,
                "failed": false,
                "peak_lateral_m": 0.017555328695970318,
                "cross_track_rms_m": 0.008196455870552342,
                "peak_yaw_deg": 0.19860361195091514,
                "stop_error_m": 0.051696244592369656,
                "stop_time_s": 10.000000000000002,
                "peak_wheel_rpm": 141.247802734375,
                "estimate_peak_error_m": 0.030193769094746782,
                "peak_correction_deg": 1.1336570410452103
              }
            }
          },
          {
            "scenario_id": "explore/5",
            "friction": 0.45,
            "direction": 1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 9,
                "failed": false,
                "peak_lateral_m": 0.037522354352952925,
                "cross_track_rms_m": 0.021445283003881186,
                "peak_yaw_deg": 0.06700316112537053,
                "stop_error_m": 0.06104748477956745,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 126.5810546875,
                "estimate_peak_error_m": 0.03978663833457069,
                "peak_correction_deg": 0.2761016993787443
              },
              "cross_track": {
                "environment": 10,
                "failed": false,
                "peak_lateral_m": 0.054884493685071645,
                "cross_track_rms_m": 0.030726729592513987,
                "peak_yaw_deg": 0.12660230170249065,
                "stop_error_m": 0.05964983737228202,
                "stop_time_s": 10.05,
                "peak_wheel_rpm": 127.26392364501953,
                "estimate_peak_error_m": 0.06536942276984947,
                "peak_correction_deg": 0.9305029061279592
              },
              "probe": {
                "environment": 11,
                "failed": false,
                "peak_lateral_m": 0.04321742790522359,
                "cross_track_rms_m": 0.026024178644298318,
                "peak_yaw_deg": 0.04885125689438041,
                "stop_error_m": 0.06099816012965853,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 145.42312622070312,
                "estimate_peak_error_m": 0.04490952212215066,
                "peak_correction_deg": 0.3498888193253484
              }
            }
          },
          {
            "scenario_id": "explore/6",
            "friction": 0.35,
            "direction": 1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 14,
                "failed": false,
                "peak_lateral_m": 0.023630899475360234,
                "cross_track_rms_m": 0.01733447935079045,
                "peak_yaw_deg": 0.09775283650162692,
                "stop_error_m": 0.06482493356180985,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 135.5077667236328,
                "estimate_peak_error_m": 0.01283310915523842,
                "peak_correction_deg": 1.1814396986867908
              },
              "cross_track": {
                "environment": 12,
                "failed": false,
                "peak_lateral_m": 0.03507838800345625,
                "cross_track_rms_m": 0.022274157847911657,
                "peak_yaw_deg": 0.08937769969278975,
                "stop_error_m": 0.06329468943786054,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 132.65652465820312,
                "estimate_peak_error_m": 0.03395880805656275,
                "peak_correction_deg": 0.5360949635137875
              },
              "probe": {
                "environment": 13,
                "failed": false,
                "peak_lateral_m": 0.020054565061887686,
                "cross_track_rms_m": 0.014129229662757878,
                "peak_yaw_deg": 0.07777106561144365,
                "stop_error_m": 0.06472570835178004,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 135.55369567871094,
                "estimate_peak_error_m": 0.010553589105480241,
                "peak_correction_deg": 1.188474738731872
              }
            }
          },
          {
            "scenario_id": "explore/11",
            "friction": 0.8,
            "direction": 1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 16,
                "failed": false,
                "peak_lateral_m": 0.01673594523618993,
                "cross_track_rms_m": 0.011619437955503995,
                "peak_yaw_deg": 0.1268699319357438,
                "stop_error_m": 0.058846670139059754,
                "stop_time_s": 10.000000000000002,
                "peak_wheel_rpm": 130.40576171875,
                "estimate_peak_error_m": 0.009378839004532725,
                "peak_correction_deg": 0.8044586665878969
              },
              "cross_track": {
                "environment": 17,
                "failed": false,
                "peak_lateral_m": 0.01677144065762287,
                "cross_track_rms_m": 0.011843864132775838,
                "peak_yaw_deg": 0.2201694374550982,
                "stop_error_m": 0.05732434999994096,
                "stop_time_s": 9.950000000000001,
                "peak_wheel_rpm": 130.7249755859375,
                "estimate_peak_error_m": 0.007314592029026165,
                "peak_correction_deg": 1.089021919987759
              },
              "probe": {
                "environment": 15,
                "failed": false,
                "peak_lateral_m": 0.007820850685094194,
                "cross_track_rms_m": 0.006015329444482217,
                "peak_yaw_deg": 0.11635387467785563,
                "stop_error_m": 0.0585588414567777,
                "stop_time_s": 10.000000000000002,
                "peak_wheel_rpm": 131.17970275878906,
                "estimate_peak_error_m": 0.018202700931184267,
                "peak_correction_deg": 0.9524312150396703
              }
            }
          },
          {
            "scenario_id": "explore/14",
            "friction": 0.35,
            "direction": 1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 18,
                "failed": false,
                "peak_lateral_m": 0.04087486845721289,
                "cross_track_rms_m": 0.022777123393195046,
                "peak_yaw_deg": 0.062092173086455205,
                "stop_error_m": 0.061106703533122975,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 130.1486358642578,
                "estimate_peak_error_m": 0.04691904789675756,
                "peak_correction_deg": 0.5629439245881864
              },
              "cross_track": {
                "environment": 19,
                "failed": false,
                "peak_lateral_m": 0.040044788712298995,
                "cross_track_rms_m": 0.025136548287409653,
                "peak_yaw_deg": 0.0346904476916734,
                "stop_error_m": 0.03292352072650573,
                "stop_time_s": 10.3,
                "peak_wheel_rpm": 131.07229614257812,
                "estimate_peak_error_m": 0.03809903643927982,
                "peak_correction_deg": 0.5032841958792592
              },
              "probe": {
                "environment": 20,
                "failed": false,
                "peak_lateral_m": 0.060642513534082454,
                "cross_track_rms_m": 0.03333576076403027,
                "peak_yaw_deg": 0.03433333666410476,
                "stop_error_m": 0.061000979215020124,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 127.33549499511719,
                "estimate_peak_error_m": 0.07295435740615276,
                "peak_correction_deg": 1.2235841644278138
              }
            }
          },
          {
            "scenario_id": "explore/17",
            "friction": 0.45,
            "direction": 1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 23,
                "failed": false,
                "peak_lateral_m": 0.0026840826093458836,
                "cross_track_rms_m": 0.001603023812975988,
                "peak_yaw_deg": 0.14203179671537214,
                "stop_error_m": 0.06255831654904753,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 128.10812377929688,
                "estimate_peak_error_m": 0.009931017240073153,
                "peak_correction_deg": 0.3427350505698317
              },
              "cross_track": {
                "environment": 21,
                "failed": false,
                "peak_lateral_m": 0.015495893621092383,
                "cross_track_rms_m": 0.007739831101519929,
                "peak_yaw_deg": 0.1862308604541738,
                "stop_error_m": 0.05964132075167505,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 128.46759033203125,
                "estimate_peak_error_m": 0.027925381462574315,
                "peak_correction_deg": 0.7900315552688295
              },
              "probe": {
                "environment": 22,
                "failed": false,
                "peak_lateral_m": 0.01939098969948616,
                "cross_track_rms_m": 0.010160778165561234,
                "peak_yaw_deg": 0.12915443574897267,
                "stop_error_m": 0.06140432580216526,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 131.2901153564453,
                "estimate_peak_error_m": 0.03374275493969592,
                "peak_correction_deg": 0.6858396934240696
              }
            }
          },
          {
            "scenario_id": "explore/18",
            "friction": 0.65,
            "direction": 1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 25,
                "failed": false,
                "peak_lateral_m": 0.05819288172920156,
                "cross_track_rms_m": 0.03727378413401338,
                "peak_yaw_deg": 0.15545624189329033,
                "stop_error_m": 0.02873488113239686,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 129.06463623046875,
                "estimate_peak_error_m": 0.074012475158767,
                "peak_correction_deg": 0.6615207365061013
              },
              "cross_track": {
                "environment": 26,
                "failed": false,
                "peak_lateral_m": 0.06708656820366665,
                "cross_track_rms_m": 0.03902845763369778,
                "peak_yaw_deg": 0.21202120550120185,
                "stop_error_m": 0.056772620135611795,
                "stop_time_s": 10.05,
                "peak_wheel_rpm": 129.77305603027344,
                "estimate_peak_error_m": 0.08789568075249478,
                "peak_correction_deg": 0.9146513454321809
              },
              "probe": {
                "environment": 24,
                "failed": false,
                "peak_lateral_m": 0.07045992914938759,
                "cross_track_rms_m": 0.044186821222725076,
                "peak_yaw_deg": 0.14043318957956785,
                "stop_error_m": 0.02802651532855238,
                "stop_time_s": 10.4,
                "peak_wheel_rpm": 128.4824981689453,
                "estimate_peak_error_m": 0.08827521676441098,
                "peak_correction_deg": 1.1515626647171249
              }
            }
          },
          {
            "scenario_id": "explore/19",
            "friction": 0.65,
            "direction": 1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 27,
                "failed": false,
                "peak_lateral_m": 0.008997615426182826,
                "cross_track_rms_m": 0.004761160056149824,
                "peak_yaw_deg": 0.11176559885123538,
                "stop_error_m": 0.06203440152956485,
                "stop_time_s": 10.05,
                "peak_wheel_rpm": 129.42813110351562,
                "estimate_peak_error_m": 0.015611304318297006,
                "peak_correction_deg": 0.4003736295933942
              },
              "cross_track": {
                "environment": 28,
                "failed": false,
                "peak_lateral_m": 0.01318060172632951,
                "cross_track_rms_m": 0.007383470738344989,
                "peak_yaw_deg": 0.12102989893125482,
                "stop_error_m": 0.05640569748807733,
                "stop_time_s": 10.05,
                "peak_wheel_rpm": 129.08126831054688,
                "estimate_peak_error_m": 0.023691152225291914,
                "peak_correction_deg": 0.5367560857013072
              },
              "probe": {
                "environment": 29,
                "failed": false,
                "peak_lateral_m": 0.008947476363557194,
                "cross_track_rms_m": 0.004791866908414003,
                "peak_yaw_deg": 0.10366458942704071,
                "stop_error_m": 0.063099855040893,
                "stop_time_s": 10.000000000000002,
                "peak_wheel_rpm": 128.19705200195312,
                "estimate_peak_error_m": 0.018336419247826384,
                "peak_correction_deg": 0.4807372819506339
              }
            }
          },
          {
            "scenario_id": "explore/21",
            "friction": 0.45,
            "direction": 1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 32,
                "failed": false,
                "peak_lateral_m": 0.028446720610672604,
                "cross_track_rms_m": 0.01902261407555709,
                "peak_yaw_deg": 0.14099686718708426,
                "stop_error_m": 0.0636663726614457,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 129.38157653808594,
                "estimate_peak_error_m": 0.023041353248378443,
                "peak_correction_deg": 0.5496534436803995
              },
              "cross_track": {
                "environment": 30,
                "failed": false,
                "peak_lateral_m": 0.02965101057327435,
                "cross_track_rms_m": 0.02034178785711176,
                "peak_yaw_deg": 0.09524153028587534,
                "stop_error_m": 0.0601423454752914,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 131.4381103515625,
                "estimate_peak_error_m": 0.027560992470950958,
                "peak_correction_deg": 0.9520222009999015
              },
              "probe": {
                "environment": 31,
                "failed": false,
                "peak_lateral_m": 0.01913036503114307,
                "cross_track_rms_m": 0.01430422129127345,
                "peak_yaw_deg": 0.11347207574470985,
                "stop_error_m": 0.06453017220272939,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 131.68438720703125,
                "estimate_peak_error_m": 0.013933621279295687,
                "peak_correction_deg": 1.159090644919731
              }
            }
          },
          {
            "scenario_id": "explore/22",
            "friction": 0.65,
            "direction": 1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 34,
                "failed": false,
                "peak_lateral_m": 0.020084218449012814,
                "cross_track_rms_m": 0.013801442838007922,
                "peak_yaw_deg": 0.11265850464431537,
                "stop_error_m": 0.05755075905953211,
                "stop_time_s": 10.000000000000002,
                "peak_wheel_rpm": 156.99859619140625,
                "estimate_peak_error_m": 0.010627583932488485,
                "peak_correction_deg": 0.6913163695432241
              },
              "cross_track": {
                "environment": 35,
                "failed": false,
                "peak_lateral_m": 0.013071875205855843,
                "cross_track_rms_m": 0.008723590044176374,
                "peak_yaw_deg": 0.09904538149959308,
                "stop_error_m": 0.055960181980487356,
                "stop_time_s": 10.05,
                "peak_wheel_rpm": 139.62413024902344,
                "estimate_peak_error_m": 0.0070016631390361975,
                "peak_correction_deg": 0.8306741146530066
              },
              "probe": {
                "environment": 33,
                "failed": false,
                "peak_lateral_m": 0.022619396528315572,
                "cross_track_rms_m": 0.015424894565792081,
                "peak_yaw_deg": 0.14041822132236348,
                "stop_error_m": 0.06321728099693491,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 132.5889892578125,
                "estimate_peak_error_m": 0.01509152998148059,
                "peak_correction_deg": 0.9776933701967259
              }
            }
          }
        ],
        "paired_changes": {
          "fixed_course/cross_track/+1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 3,
            "improved_rms": 3,
            "mean_delta": {
              "peak_lateral_m": 0.005045624752569829,
              "cross_track_rms_m": 0.002311108237037122,
              "peak_yaw_deg": 0.009812161524564544,
              "stop_error_m": 0.00029349387272788646,
              "stop_time_s": -0.06250000000000029,
              "peak_wheel_rpm": -0.4361584981282552,
              "estimate_peak_error_m": 0.007695388683968546,
              "peak_correction_deg": 0.17422215914560596
            },
            "worst_delta": {
              "peak_lateral_m": 0.01736213933211872,
              "cross_track_rms_m": 0.009281446588632801,
              "peak_yaw_deg": 0.0932995055193544,
              "stop_error_m": 0.028037739003214934,
              "stop_time_s": 0.15000000000000036,
              "peak_wheel_rpm": 19.89404296875,
              "estimate_peak_error_m": 0.025582784435278783,
              "peak_correction_deg": 0.6544012067492149
            }
          },
          "fixed_course/probe/+1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 4,
            "improved_rms": 4,
            "mean_delta": {
              "peak_lateral_m": 0.004065537410176877,
              "cross_track_rms_m": 0.001928979056096141,
              "peak_yaw_deg": -0.014985379616106798,
              "stop_error_m": -0.0005503118095876817,
              "stop_time_s": -0.01250000000000003,
              "peak_wheel_rpm": 0.13169097900390625,
              "estimate_peak_error_m": 0.007591283155792891,
              "peak_correction_deg": 0.29104890224710606
            },
            "worst_delta": {
              "peak_lateral_m": 0.019767645076869567,
              "cross_track_rms_m": 0.010558637370835223,
              "peak_yaw_deg": 0.027759716678048107,
              "stop_error_m": 0.02668854173182078,
              "stop_time_s": 0.1999999999999993,
              "peak_wheel_rpm": 18.842071533203125,
              "estimate_peak_error_m": 0.0260353095093952,
              "peak_correction_deg": 0.6606402398396274
            }
          },
          "cross_track/probe/+1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 7,
            "improved_rms": 7,
            "mean_delta": {
              "peak_lateral_m": -0.0009800873423929518,
              "cross_track_rms_m": -0.0003821291809409809,
              "peak_yaw_deg": -0.024797541140671342,
              "stop_error_m": -0.0008438056823155682,
              "stop_time_s": 0.050000000000000266,
              "peak_wheel_rpm": 0.5678494771321615,
              "estimate_peak_error_m": -0.00010410552817565529,
              "peak_correction_deg": 0.11682674310150012
            },
            "worst_delta": {
              "peak_lateral_m": 0.02059772482178346,
              "cross_track_rms_m": 0.008199212476620615,
              "peak_yaw_deg": 0.0413728398227704,
              "stop_error_m": 0.028077458488514395,
              "stop_time_s": 0.34999999999999964,
              "peak_wheel_rpm": 18.159202575683594,
              "estimate_peak_error_m": 0.034855320966872945,
              "peak_correction_deg": 0.7202999685485546
            }
          }
        },
        "fw_ver": null,
        "model_ver": "nominal",
        "ctrl_ver": "493490000b9b",
        "reference_ctrl_ver": "6174478f243f"
      },
      "source": "api-probes/round-2"
    },
    {
      "plan": {
        "action": "explore",
        "choice": "reverse/0",
        "parameters": {
          "direction": "reverse",
          "lateral_gain_deg_per_m": 0
        },
        "trial_number": 2,
        "hypothesis": "Optuna TPEが選んだ候補",
        "prediction": "固定契約に従い基準との差を測定する。"
      },
      "result": {
        "backend": "Isaac Lab CUDA",
        "rpm": 120,
        "distance_m": 3.0,
        "status": "completed",
        "completed_runs": 36,
        "planned_runs": 36,
        "smoke": false,
        "probe": "reverse/0",
        "validation": false,
        "reference_gains": [
          25.0,
          25.0
        ],
        "phase": "explore",
        "course_comparison": {
          "fixed_course": {
            "forward": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            },
            "reverse": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.02543272751694965,
                "cross_track_rms_m": 0.015843188119696313,
                "peak_yaw_deg": 0.0745415259043772,
                "stop_error_m": 0.06298274446853813,
                "stop_time_s": 10.187500000000002,
                "peak_wheel_rpm": 142.9589869181315,
                "estimate_peak_error_m": 0.02587622518112027,
                "peak_correction_deg": 0.39483332231514895
              },
              "worst": {
                "peak_lateral_m": 0.04808101039095436,
                "cross_track_rms_m": 0.027950190425809866,
                "peak_yaw_deg": 0.12322539084033224,
                "stop_error_m": 0.07177008407127339,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 180.99951171875,
                "estimate_peak_error_m": 0.05253802924318825,
                "peak_correction_deg": 0.6891564823007662
              }
            }
          },
          "cross_track": {
            "forward": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            },
            "reverse": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.02795500259737413,
                "cross_track_rms_m": 0.01679990905332916,
                "peak_yaw_deg": 0.09292728303227686,
                "stop_error_m": 0.06298171402635584,
                "stop_time_s": 10.187500000000002,
                "peak_wheel_rpm": 148.00230916341147,
                "estimate_peak_error_m": 0.03042254542283195,
                "peak_correction_deg": 0.6115230366956649
              },
              "worst": {
                "peak_lateral_m": 0.0638636396150119,
                "cross_track_rms_m": 0.03636277135495583,
                "peak_yaw_deg": 0.11655032184017955,
                "stop_error_m": 0.06871308822926814,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 190.0406036376953,
                "estimate_peak_error_m": 0.07931096807003146,
                "peak_correction_deg": 1.2345503990252804
              }
            }
          },
          "probe": {
            "forward": {
              "runs": 0,
              "failures": 0,
              "mean": {},
              "worst": {}
            },
            "reverse": {
              "runs": 12,
              "failures": 0,
              "mean": {
                "peak_lateral_m": 0.02658318689319235,
                "cross_track_rms_m": 0.016118711934224813,
                "peak_yaw_deg": 0.0794618384744344,
                "stop_error_m": 0.06309687137948927,
                "stop_time_s": 10.175,
                "peak_wheel_rpm": 153.63055801391602,
                "estimate_peak_error_m": 0.02810365587078634,
                "peak_correction_deg": 0.47933763557426556
              },
              "worst": {
                "peak_lateral_m": 0.052001766529763516,
                "cross_track_rms_m": 0.02940020140127514,
                "peak_yaw_deg": 0.12525619145094424,
                "stop_error_m": 0.07057916408781217,
                "stop_time_s": 10.3,
                "peak_wheel_rpm": 255.74606323242188,
                "estimate_peak_error_m": 0.06263418706961947,
                "peak_correction_deg": 1.0387759366671476
              }
            }
          }
        },
        "paired_conditions": [
          {
            "scenario_id": "explore/1",
            "friction": 0.65,
            "direction": -1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 0,
                "failed": false,
                "peak_lateral_m": 0.007551955789389164,
                "cross_track_rms_m": 0.00480353534368501,
                "peak_yaw_deg": 0.11399318436627937,
                "stop_error_m": 0.06491904606080823,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 133.6132049560547,
                "estimate_peak_error_m": 0.015444144884729406,
                "peak_correction_deg": 0.39638629322198765
              },
              "cross_track": {
                "environment": 1,
                "failed": false,
                "peak_lateral_m": 0.028473493240995018,
                "cross_track_rms_m": 0.014443229154033822,
                "peak_yaw_deg": 0.11655032184017955,
                "stop_error_m": 0.06526564360979936,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 134.92652893066406,
                "estimate_peak_error_m": 0.049977424286527246,
                "peak_correction_deg": 1.2345503990252804
              },
              "probe": {
                "environment": 2,
                "failed": false,
                "peak_lateral_m": 0.006325737069801662,
                "cross_track_rms_m": 0.0030898028465075464,
                "peak_yaw_deg": 0.08911950997909912,
                "stop_error_m": 0.06012877949336204,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 140.78427124023438,
                "estimate_peak_error_m": 0.007771532844261501,
                "peak_correction_deg": 0.3204704748250149
              }
            }
          },
          {
            "scenario_id": "explore/2",
            "friction": 0.65,
            "direction": -1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 5,
                "failed": false,
                "peak_lateral_m": 0.033048324697312836,
                "cross_track_rms_m": 0.020896317534871853,
                "peak_yaw_deg": 0.09894884148448568,
                "stop_error_m": 0.06254206192666434,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 133.84205627441406,
                "estimate_peak_error_m": 0.028128898365647675,
                "peak_correction_deg": 0.18751617355608874
              },
              "cross_track": {
                "environment": 3,
                "failed": false,
                "peak_lateral_m": 0.038032128118530184,
                "cross_track_rms_m": 0.022264364550489895,
                "peak_yaw_deg": 0.078173912279766,
                "stop_error_m": 0.06326835151316468,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 155.4765167236328,
                "estimate_peak_error_m": 0.03844806530381766,
                "peak_correction_deg": 0.21293154922864488
              },
              "probe": {
                "environment": 4,
                "failed": false,
                "peak_lateral_m": 0.02450212910328431,
                "cross_track_rms_m": 0.01626982595595552,
                "peak_yaw_deg": 0.09532632032713195,
                "stop_error_m": 0.06222997683021303,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 151.66261291503906,
                "estimate_peak_error_m": 0.009689649415758788,
                "peak_correction_deg": 0.5598331469472159
              }
            }
          },
          {
            "scenario_id": "explore/7",
            "friction": 0.45,
            "direction": -1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 7,
                "failed": false,
                "peak_lateral_m": 0.026344937550780934,
                "cross_track_rms_m": 0.01789169036390157,
                "peak_yaw_deg": 0.07289561904050856,
                "stop_error_m": 0.06536917056624247,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 130.88638305664062,
                "estimate_peak_error_m": 0.01755091893940583,
                "peak_correction_deg": 0.6794272513540534
              },
              "cross_track": {
                "environment": 8,
                "failed": false,
                "peak_lateral_m": 0.019038635987656427,
                "cross_track_rms_m": 0.013983736037854888,
                "peak_yaw_deg": 0.06339182799354148,
                "stop_error_m": 0.06871308822926814,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 147.1177978515625,
                "estimate_peak_error_m": 0.012530345646804636,
                "peak_correction_deg": 1.0933858070804132
              },
              "probe": {
                "environment": 6,
                "failed": false,
                "peak_lateral_m": 0.0226334758136833,
                "cross_track_rms_m": 0.016970786069853996,
                "peak_yaw_deg": 0.06915422189479159,
                "stop_error_m": 0.06727954662032332,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 139.92269897460938,
                "estimate_peak_error_m": 0.01712341607216166,
                "peak_correction_deg": 1.0387759366671476
              }
            }
          },
          {
            "scenario_id": "explore/8",
            "friction": 0.8,
            "direction": -1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 9,
                "failed": false,
                "peak_lateral_m": 0.03182397048015628,
                "cross_track_rms_m": 0.020452940529762986,
                "peak_yaw_deg": 0.09312839858682764,
                "stop_error_m": 0.05651994843876018,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 150.5789337158203,
                "estimate_peak_error_m": 0.020548884703520804,
                "peak_correction_deg": 0.3415164754527927
              },
              "cross_track": {
                "environment": 10,
                "failed": false,
                "peak_lateral_m": 0.028475966779015316,
                "cross_track_rms_m": 0.01907242184928,
                "peak_yaw_deg": 0.1016814875772809,
                "stop_error_m": 0.057824942664717494,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 136.4847869873047,
                "estimate_peak_error_m": 0.018294242020731016,
                "peak_correction_deg": 0.5038352493931701
              },
              "probe": {
                "environment": 11,
                "failed": false,
                "peak_lateral_m": 0.035685375979700784,
                "cross_track_rms_m": 0.021705349822977282,
                "peak_yaw_deg": 0.08068298643331673,
                "stop_error_m": 0.05606902180956963,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 155.37838745117188,
                "estimate_peak_error_m": 0.032902817300120096,
                "peak_correction_deg": 0.24866000032561644
              }
            }
          },
          {
            "scenario_id": "explore/9",
            "friction": 0.8,
            "direction": -1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 14,
                "failed": false,
                "peak_lateral_m": 0.03307362476661657,
                "cross_track_rms_m": 0.02086262248537693,
                "peak_yaw_deg": 0.10080902075313247,
                "stop_error_m": 0.05750712460401264,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 139.51004028320312,
                "estimate_peak_error_m": 0.021877890366715814,
                "peak_correction_deg": 0.5567929123537668
              },
              "cross_track": {
                "environment": 12,
                "failed": false,
                "peak_lateral_m": 0.020759572970136086,
                "cross_track_rms_m": 0.014721111720090566,
                "peak_yaw_deg": 0.09024275944793203,
                "stop_error_m": 0.05944319786141827,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 188.603515625,
                "estimate_peak_error_m": 0.013082768732407525,
                "peak_correction_deg": 0.9716534553127834
              },
              "probe": {
                "environment": 13,
                "failed": false,
                "peak_lateral_m": 0.03989143002584161,
                "cross_track_rms_m": 0.023873222067025086,
                "peak_yaw_deg": 0.12525619145094424,
                "stop_error_m": 0.05955123553658348,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 135.9921112060547,
                "estimate_peak_error_m": 0.038401597852727676,
                "peak_correction_deg": 0.2586316496270119
              }
            }
          },
          {
            "scenario_id": "explore/10",
            "friction": 0.35,
            "direction": -1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 16,
                "failed": false,
                "peak_lateral_m": 0.042104506860790925,
                "cross_track_rms_m": 0.026171595671723755,
                "peak_yaw_deg": 0.12322539084033224,
                "stop_error_m": 0.06371222878592286,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 138.0865020751953,
                "estimate_peak_error_m": 0.047002465616284086,
                "peak_correction_deg": 0.28014162287067457
              },
              "cross_track": {
                "environment": 17,
                "failed": false,
                "peak_lateral_m": 0.030574669452591907,
                "cross_track_rms_m": 0.019114148085774156,
                "peak_yaw_deg": 0.10443208384953095,
                "stop_error_m": 0.06534259201151649,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 139.0917205810547,
                "estimate_peak_error_m": 0.02578927716050538,
                "peak_correction_deg": 0.44141332405387446
              },
              "probe": {
                "environment": 15,
                "failed": false,
                "peak_lateral_m": 0.02556660319311088,
                "cross_track_rms_m": 0.017450023082331022,
                "peak_yaw_deg": 0.0514589271731154,
                "stop_error_m": 0.0674571628839633,
                "stop_time_s": 10.3,
                "peak_wheel_rpm": 137.17713928222656,
                "estimate_peak_error_m": 0.022767576841632085,
                "peak_correction_deg": 0.728680332428397
              }
            }
          },
          {
            "scenario_id": "explore/12",
            "friction": 0.35,
            "direction": -1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 18,
                "failed": false,
                "peak_lateral_m": 0.004596839153885757,
                "cross_track_rms_m": 0.0029630629972837827,
                "peak_yaw_deg": 0.02610657021742213,
                "stop_error_m": 0.07177008407127339,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 138.1748809814453,
                "estimate_peak_error_m": 0.013535256242665746,
                "peak_correction_deg": 0.1851710974736736
              },
              "cross_track": {
                "environment": 19,
                "failed": false,
                "peak_lateral_m": 0.001908483096378255,
                "cross_track_rms_m": 0.0010477315186482638,
                "peak_yaw_deg": 0.10541642655149985,
                "stop_error_m": 0.06771287755169997,
                "stop_time_s": 10.3,
                "peak_wheel_rpm": 134.86386108398438,
                "estimate_peak_error_m": 0.005135039224449613,
                "peak_correction_deg": 0.4010914352766193
              },
              "probe": {
                "environment": 20,
                "failed": false,
                "peak_lateral_m": 0.014032467753632483,
                "cross_track_rms_m": 0.007757047739845669,
                "peak_yaw_deg": 0.03351689114296619,
                "stop_error_m": 0.07057916408781217,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 129.76925659179688,
                "estimate_peak_error_m": 0.03484791079257291,
                "peak_correction_deg": 0.4127248527685986
              }
            }
          },
          {
            "scenario_id": "explore/13",
            "friction": 0.65,
            "direction": -1,
            "injected_steer_deg": -0.75,
            "measurements": {
              "fixed_course": {
                "environment": 23,
                "failed": false,
                "peak_lateral_m": 0.02340236363137882,
                "cross_track_rms_m": 0.016900509224554664,
                "peak_yaw_deg": 0.0722779051871214,
                "stop_error_m": 0.06257283721085383,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 158.05502319335938,
                "estimate_peak_error_m": 0.021682011945074943,
                "peak_correction_deg": 0.6891564823007662
              },
              "cross_track": {
                "environment": 21,
                "failed": false,
                "peak_lateral_m": 0.051425704369368996,
                "cross_track_rms_m": 0.03051867090014055,
                "peak_yaw_deg": 0.058496288612815306,
                "stop_error_m": 0.06226492563289776,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 137.13369750976562,
                "estimate_peak_error_m": 0.059908821472945656,
                "peak_correction_deg": 0.41629869131025415
              },
              "probe": {
                "environment": 22,
                "failed": false,
                "peak_lateral_m": 0.03163506651617887,
                "cross_track_rms_m": 0.019717652680688928,
                "peak_yaw_deg": 0.08199885237692683,
                "stop_error_m": 0.060530921487949474,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 145.3400115966797,
                "estimate_peak_error_m": 0.0265720372684101,
                "peak_correction_deg": 0.3393577621490984
              }
            }
          },
          {
            "scenario_id": "explore/15",
            "friction": 0.35,
            "direction": -1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 25,
                "failed": false,
                "peak_lateral_m": 0.043613825734027445,
                "cross_track_rms_m": 0.02463391211889799,
                "peak_yaw_deg": 0.026209395291971305,
                "stop_error_m": 0.06420613813689169,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 130.20953369140625,
                "estimate_peak_error_m": 0.04301347696340901,
                "peak_correction_deg": 0.4759960967016002
              },
              "cross_track": {
                "environment": 26,
                "failed": false,
                "peak_lateral_m": 0.04081538645970695,
                "cross_track_rms_m": 0.022560548184178825,
                "peak_yaw_deg": 0.10772928050107566,
                "stop_error_m": 0.061541002200908856,
                "stop_time_s": 10.250000000000002,
                "peak_wheel_rpm": 130.65625,
                "estimate_peak_error_m": 0.0459978091629735,
                "peak_correction_deg": 0.7290270396133377
              },
              "probe": {
                "environment": 24,
                "failed": false,
                "peak_lateral_m": 0.052001766529763516,
                "cross_track_rms_m": 0.02940020140127514,
                "peak_yaw_deg": 0.08751390901863942,
                "stop_error_m": 0.06066443055047088,
                "stop_time_s": 10.3,
                "peak_wheel_rpm": 129.03038024902344,
                "estimate_peak_error_m": 0.06263418706961947,
                "peak_correction_deg": 0.7059299327984366
              }
            }
          },
          {
            "scenario_id": "explore/16",
            "friction": 0.45,
            "direction": -1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 27,
                "failed": false,
                "peak_lateral_m": 0.0036965785699075715,
                "cross_track_rms_m": 0.002042951237496603,
                "peak_yaw_deg": 0.04222633142592258,
                "stop_error_m": 0.0647256316891811,
                "stop_time_s": 10.350000000000001,
                "peak_wheel_rpm": 149.41331481933594,
                "estimate_peak_error_m": 0.01036822006722135,
                "peak_correction_deg": 0.16569074429034933
              },
              "cross_track": {
                "environment": 28,
                "failed": false,
                "peak_lateral_m": 0.0038499974456466246,
                "cross_track_rms_m": 0.0023381445878853336,
                "peak_yaw_deg": 0.10799940751334702,
                "stop_error_m": 0.0634064045869005,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 143.5613555908203,
                "estimate_peak_error_m": 0.00506940491846615,
                "peak_correction_deg": 0.23761521256029114
              },
              "probe": {
                "environment": 29,
                "failed": false,
                "peak_lateral_m": 0.011584896211392803,
                "cross_track_rms_m": 0.00498823177995486,
                "peak_yaw_deg": 0.10038500821448793,
                "stop_error_m": 0.06628922088003764,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 169.27215576171875,
                "estimate_peak_error_m": 0.020217393773588326,
                "peak_correction_deg": 0.613100031376
              }
            }
          },
          {
            "scenario_id": "explore/20",
            "friction": 0.8,
            "direction": -1,
            "injected_steer_deg": 0.0,
            "measurements": {
              "fixed_course": {
                "environment": 32,
                "failed": false,
                "peak_lateral_m": 0.007854792578195102,
                "cross_track_rms_m": 0.004548929502990744,
                "peak_yaw_deg": 0.07216549276037654,
                "stop_error_m": 0.056361456602293636,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 180.99951171875,
                "estimate_peak_error_m": 0.018824504835580354,
                "peak_correction_deg": 0.26605417094453815
              },
              "cross_track": {
                "environment": 30,
                "failed": false,
                "peak_lateral_m": 0.008242353633451882,
                "cross_track_rms_m": 0.005172030696617797,
                "peak_yaw_deg": 0.10261155997173432,
                "stop_error_m": 0.06244732611881254,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 190.0406036376953,
                "estimate_peak_error_m": 0.01152637907432354,
                "peak_correction_deg": 0.3108189969911165
              },
              "probe": {
                "environment": 31,
                "failed": false,
                "peak_lateral_m": 0.010107021275712169,
                "cross_track_rms_m": 0.005200430790378674,
                "peak_yaw_deg": 0.07677664866827172,
                "stop_error_m": 0.061417510198074954,
                "stop_time_s": 10.100000000000001,
                "peak_wheel_rpm": 255.74606323242188,
                "estimate_peak_error_m": 0.015938035432053722,
                "peak_correction_deg": 0.325923420381918
              }
            }
          },
          {
            "scenario_id": "explore/23",
            "friction": 0.45,
            "direction": -1,
            "injected_steer_deg": 0.75,
            "measurements": {
              "fixed_course": {
                "environment": 34,
                "failed": false,
                "peak_lateral_m": 0.04808101039095436,
                "cross_track_rms_m": 0.027950190425809866,
                "peak_yaw_deg": 0.052512160898146476,
                "stop_error_m": 0.06558720552955322,
                "stop_time_s": 10.15,
                "peak_wheel_rpm": 132.13845825195312,
                "estimate_peak_error_m": 0.05253802924318825,
                "peak_correction_deg": 0.5141505472614963
              },
              "cross_track": {
                "environment": 35,
                "failed": false,
                "peak_lateral_m": 0.0638636396150119,
                "cross_track_rms_m": 0.03636277135495583,
                "peak_yaw_deg": 0.07840204024861919,
                "stop_error_m": 0.058550216335166105,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 138.07107543945312,
                "estimate_peak_error_m": 0.07931096807003146,
                "peak_correction_deg": 0.7856552805021935
              },
              "probe": {
                "environment": 33,
                "failed": false,
                "peak_lateral_m": 0.045032273246205845,
                "cross_track_rms_m": 0.02700196897390403,
                "peak_yaw_deg": 0.06235259501352175,
                "stop_error_m": 0.06496548617551134,
                "stop_time_s": 10.200000000000001,
                "peak_wheel_rpm": 153.49160766601562,
                "estimate_peak_error_m": 0.04837771578652973,
                "peak_correction_deg": 0.1999640865967312
              }
            }
          }
        ],
        "paired_changes": {
          "fixed_course/cross_track/-1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 6,
            "improved_rms": 6,
            "mean_delta": {
              "peak_lateral_m": 0.0025222750804244818,
              "cross_track_rms_m": 0.0009567209336328476,
              "peak_yaw_deg": 0.018385757127899655,
              "stop_error_m": -1.0304421822852443e-06,
              "stop_time_s": -2.9605947323337506e-16,
              "peak_wheel_rpm": 5.043322245279948,
              "estimate_peak_error_m": 0.004546320241711677,
              "peak_correction_deg": 0.21668971438051593
            },
            "worst_delta": {
              "peak_lateral_m": 0.028023340737990177,
              "cross_track_rms_m": 0.013618161675585886,
              "peak_yaw_deg": 0.08151988520910436,
              "stop_error_m": 0.006085869516518905,
              "stop_time_s": 0.09999999999999964,
              "peak_wheel_rpm": 49.093475341796875,
              "estimate_peak_error_m": 0.03822680952787071,
              "peak_correction_deg": 0.8381641058032927
            }
          },
          "fixed_course/probe/-1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 5,
            "improved_rms": 5,
            "mean_delta": {
              "peak_lateral_m": 0.0011504593762427056,
              "cross_track_rms_m": 0.00027552381452850005,
              "peak_yaw_deg": 0.004920312570057206,
              "stop_error_m": 0.00011412691095114003,
              "stop_time_s": -0.012500000000000325,
              "peak_wheel_rpm": 10.671571095784506,
              "estimate_peak_error_m": 0.002227430689666067,
              "peak_correction_deg": 0.08450431325911659
            },
            "worst_delta": {
              "peak_lateral_m": 0.009435628599746726,
              "cross_track_rms_m": 0.004793984742561886,
              "peak_yaw_deg": 0.06130451372666812,
              "stop_error_m": 0.005056053595781318,
              "stop_time_s": 0.05000000000000071,
              "peak_wheel_rpm": 74.74655151367188,
              "estimate_peak_error_m": 0.02131265454990717,
              "peak_correction_deg": 0.44853870955772246
            }
          },
          "cross_track/probe/-1": {
            "valid_pairs": 12,
            "total_pairs": 12,
            "improved_peak": 5,
            "improved_rms": 5,
            "mean_delta": {
              "peak_lateral_m": -0.0013718157041817762,
              "cross_track_rms_m": -0.0006811971191043475,
              "peak_yaw_deg": -0.013465444557842451,
              "stop_error_m": 0.00011515735313342527,
              "stop_time_s": -0.01250000000000003,
              "peak_wheel_rpm": 5.628248850504558,
              "estimate_peak_error_m": -0.00231888955204561,
              "peak_correction_deg": -0.13218540112139934
            },
            "worst_delta": {
              "peak_lateral_m": 0.019131857055705526,
              "cross_track_rms_m": 0.00915211034693452,
              "peak_yaw_deg": 0.03501343200301221,
              "stop_error_m": 0.006415269840345239,
              "stop_time_s": 0.049999999999998934,
              "peak_wheel_rpm": 65.70545959472656,
              "estimate_peak_error_m": 0.0297128715681233,
              "peak_correction_deg": 0.37548481881570883
            }
          }
        },
        "fw_ver": null,
        "model_ver": "nominal",
        "ctrl_ver": "b2ecbc8c9921",
        "reference_ctrl_ver": "6174478f243f"
      },
      "source": "api-probes/round-3"
    }
  ],
  "reviews": [
    {
      "at": "2026-12-08T00:05:00.255978+09:00",
      "status": "running",
      "runs": 48,
      "delta_runs": 48,
      "summary_updated": 1796655889.0053763,
      "fingerprint": "3602dc0091fdf1141c76b96a5f905f3a4a70174d66c62066a3f4344c9f6d2f87",
      "review": "**暫定判定：横ずれを優先するなら、現時点では `current` を維持。** `fixed_course` は前進で横ずれが悪化し、後退では平均がわずかに改善したものの、12条件中7条件で悪化しました。一方、後退のピーク輪速は平均・最悪値ともに下がっています。\n\nIsaac Lab CUDA、指令120 rpm、走行距離3.0 m、探索フェーズ（48/72走行完了、失敗0、未検証）の結果です。前進・後退それぞれ12組について、同じ摩擦係数・進行方向・注入斜行角で `current` と `fixed_course` を比較しました。注入斜行角（−0.75°／0°／+0.75°）は**シミュレーション上の外乱**であり、実機の斜行や機械的なずれを示すものではありません。\n\n| 指標 | 前進：`current` → `fixed_course` | 後退：`current` → `fixed_course` |\n|---|---:|---:|\n| ピーク横ずれ［mm］平均／最悪 | 25.6 → 30.3／41.1 → 60.2 | 26.4 → 25.4／41.8 → 47.1 |\n| 横ずれRMS［mm］平均／最悪 | 15.5 → 18.7／23.7 → 37.3 | 15.7 → 15.4／24.9 → 28.0 |\n| 停止誤差［mm］平均／最悪 | 58.4 → 53.5／65.2 → 64.4 | 62.2 → 63.4／66.8 → 67.3 |\n| ピーク輪速［rpm］平均／最悪 | 134.7 → 132.7／157.6 → 141.4 | 154.4 → 142.3／197.8 → 179.8 |\n\n表の最悪値は方式ごとの最大値で、必ずしも同一ペアではありません。同一条件のペアで見ると、次の悪化が目立ちます。\n\n- **前進：** −0.75°の4条件すべてで横ずれが悪化。摩擦係数0.80の `explore/0` では、ピーク横ずれが **+25.0 mm**、RMSが **+14.6 mm**。停止誤差は平均で改善しましたが、摩擦係数0.65・+0.75°では **+5.3 mm**、ピーク輪速は同じ摩擦係数の−0.75°で **+4.6 rpm** 悪化しました。\n- **後退：** 0°の4条件すべてで横ずれが悪化。停止誤差の最大悪化は摩擦係数0.80・−0.75°で **+7.0 mm**。ピーク輪速は平均で **−12.1 rpm** でしたが、摩擦係数0.80・+0.75°では横ずれが **7.6 mm改善**する一方、輪速は **+8.2 rpm**。横ずれ改善と輪速低下は同じ条件で起きるとは限りません。\n\n**後退で推定誤差と補正舵角を確認したい条件：** 外乱0°の `explore/12`（摩擦係数0.35）では、ピーク横ずれが **0.6 → 11.1 mm**、横位置推定のピーク誤差が **7.3 → 25.1 mm**、補正舵角のピークが **0 → 0.363°**。`explore/1`（摩擦係数0.65）でも、それぞれ **0.9 → 10.2 mm**、**7.5 → 25.5 mm**、**0 → 0.757°** でした。ただし、`explore/23`（摩擦係数0.45、+0.75°）では **0.345°** の補正で後退の最悪横ずれ **47.1 mm** に達しており、補正角の大きさだけでは悪化を説明できません。ピーク値だけでは、推定誤差・補正・横ずれの発生順も分かりません。\n\n**次に反証する仮説：** 後退・外乱0°では、横位置の推定誤差に反応した補正が、もともと小さかった実横ずれを増やしている。同じ初期条件と乱数シードで `explore/12` と `explore/1` を再走し、通常の `fixed_course` と、横位置入力だけをシム真値に置き換えた `fixed_course` を比較します。符号付きの推定誤差・補正舵角・実横位置を時系列で記録し、真値入力でも横ずれの悪化が同程度に残るなら、推定誤差を主因とする仮説は支持されません。その場合は、後退時の座標変換と補正符号を次に切り分けます。",
      "api": "ok"
    },
    {
      "at": "2026-12-08T00:15:00.376302+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 24,
      "summary_updated": 1796656033.648847,
      "pdca_status": "exploring",
      "course_probes": 1,
      "fingerprint": "5eaf666e4b51c155405b83781783ecac48b339370fdd1a6935038707b5d47476",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T00:25:00.380574+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "exploring",
      "course_probes": 2,
      "fingerprint": "27d1a6bd620471058286dbf2dde8d325a3ed47119060f8bf88a6e916edbf6898",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T00:35:00.383468+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T00:45:00.378863+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "http_503"
    },
    {
      "at": "2026-12-08T00:55:00.377685+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T01:05:00.377978+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T01:15:00.376890+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T01:25:00.379928+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T01:35:00.380799+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T01:45:00.379367+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T01:55:00.388683+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T02:05:00.380241+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T02:15:00.389211+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T02:25:00.379546+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T02:35:00.380882+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T02:45:00.379748+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T02:55:00.381298+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T03:05:00.373629+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T03:15:00.375764+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "api": "ValueError"
    },
    {
      "at": "2026-12-08T03:25:00.274413+09:00",
      "status": "completed",
      "runs": 72,
      "delta_runs": 0,
      "summary_updated": 1796656033.648847,
      "pdca_status": "no_candidate",
      "course_probes": 3,
      "fingerprint": "5b49a7a39f7c1b834bad08cf97f764ac798cc21fa9b61ac1708cf692613219b4",
      "review": "**判定：候補なし。翌晩のシム基準は現行 `6174478f243f`（参照ゲイン 25/25）を維持する。** Isaac Lab CUDA の nominal モデルで、指令120 rpm・走行距離3.0 mの探索72走行を完了し、走行失敗は0件だった。ただし、追加探索の3候補はすべて固定採否基準で不合格で、独立検証も未実施。走行完了と採用合格は別である。\n\n### 3 m前後進の同一条件ペア比較\n\n各方向12条件で、同じ摩擦係数（0.35～0.80）・同じ注入斜行角（−0.75°／0°／+0.75°）の `current`、`fixed_course`、`cross_track` を比較した。注入斜行角は**シム上の外乱**であり、実機のアライメント誤差を示すものではない。\n\n| 方向 | 現行比 | 平均ピーク横ずれ差 | 平均横ずれRMS差 | 平均停止誤差差 | 平均ピーク輪速差 |\n|---|---|---:|---:|---:|---:|\n| 前進 | `fixed_course` | +4.72 mm | +3.19 mm | −4.95 mm | −1.95 rpm |\n| 前進 | `cross_track` | +5.47 mm | +3.78 mm | −6.58 mm | +0.91 rpm |\n| 後退 | `fixed_course` | −1.00 mm | −0.32 mm | +1.25 mm | −12.08 rpm |\n| 後退 | `cross_track` | +4.38 mm | +2.15 mm | +1.00 mm | −7.52 rpm |\n\n差は比較方式−現行。負値は指標の低下を示す。前進では両方式とも平均停止誤差を縮めたが、平均横ずれは増えた。注入−0.75°では4摩擦条件すべてで両方式のピーク横ずれが悪化した一方、+0.75°では `cross_track` が4条件すべてで改善した。後退の `fixed_course` は平均横ずれをわずかに改善したが、改善は5/12ペアで、最悪ピーク横ずれは現行41.78 mmから47.14 mmに増えた。後退の `cross_track` は平均ピーク輪速が下がっても、最高値は現行197.84 rpmから216.98 rpmに上がった。\n\n### 後退で悪化した条件\n\n- **摩擦0.65、注入0°（`explore/1`）**：現行→`cross_track` でピーク横ずれ **0.94→28.47 mm**、ピーク横位置推定誤差 **7.55→49.98 mm**、ピーク補正舵角 **0→1.23°**。外乱を注入していない後退4条件すべてで、両補正方式のピーク横ずれは現行より増えた。\n- **摩擦0.65、注入−0.75°（`explore/13`）**：`fixed_course`→`cross_track` で推定誤差 **11.27→43.03 mm**、横ずれ **24.58→42.87 mm**、ピーク輪速 **179.80→216.98 rpm**。一方、補正舵角のピークは **0.52→0.35°** に下がった。補正角の大きさだけでは悪化を説明できない。\n- **摩擦0.45、注入−0.75°（`explore/7`）**：現行→`cross_track` で横ずれは **38.22→19.04 mm** に改善したが、停止誤差は **66.82→68.71 mm** に悪化し、`cross_track` の後退最大値となった。\n\nこれらは同一条件での関連であり、ピーク値だけでは推定誤差・補正指令・輪速変動のどれが先行したかは分からない。\n\n### 追加探索の判定と、次に反証する仮説\n\n追加試験の計画欄には「固定基準で差を測る」とあり、改善量の事前予測は記録されていない。停滞診断では、**前進/15を前進/20と同条件で比べ、ゲイン変更だけで実効改善閾値と全ガードレールを満たせるか**を確認する提案だった。しかし実際の第3試行は**後退/0**であり、その前進仮説は未検証である。\n\n| 実施候補 | `cross_track` の平均ピーク横ずれ改善量 | A/A由来の実効改善閾値 | 固定基準判定 |\n|---|---:|---:|---|\n| 後退/15 | 2.96 mm | 73.18 mm | 不合格 |\n| 前進/20 | 0.98 mm | 38.76 mm | 不合格 |\n| 後退/0 | 1.37 mm | 73.18 mm | 不合格 |\n\n3候補とも `cross_track` の改善量が閾値未満で、最悪ペア差の横ずれ・停止誤差・ピーク輪速でも不合格だった。A/Aのばらつきに対して改善量が小さく、この結果だけでゲイン探索の限界やモデルの不備とは断定できない。\n\n**次の探索**では、前進/15を前進/20と同じ12条件・乱数・nominalモデルで試し、同じ参照制御に対して固定基準を適用する。通過すれば「前進ではゲイン変更だけで採否基準を満たせない」という仮説を反証できる。後退の切り分けでは、`explore/1` と `/13` を同条件で再走し、シム真値の横位置を補正器に入力する診断試験を行う。推定誤差を除いても横ずれや輪速の悪化が残れば、「横位置推定誤差が悪化の主因」という仮説は支持されない。補正指令と輪速の時系列も合わせて確認する。\n\nこれらは原因切り分けのための**探索**である。固定基準を通過した候補だけを、探索に使っていない条件・乱数で**独立検証**し、その合格後にシム基準への反映を判断する。",
      "api": "ok"
    }
  ],
  "cutoff": true,
  "run-manifest.json": {
    "schema_version": 1,
    "enabled": true,
    "task_id": "straight_course",
    "duration_minutes": 360,
    "model_ver": "nominal",
    "fw_ver": null,
    "search_engine": "optuna",
    "started_at": "2026-12-08T00:00:00.309309+09:00",
    "deadline": "2026-12-08T06:00:00+09:00",
    "ctrl_ver": "6174478f243f",
    "reference_gains": [
      25.0,
      25.0
    ],
    "rpm": 120,
    "parameters": {},
    "applied_parameters": [],
    "config": {
      "device": "cuda:0",
      "usd": "/home/posaka/Desktop/Differential-Swerve-Drive/output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda",
      "library": "/home/posaka/Desktop/Differential-Swerve-Drive/tmp/isaac-lab-control-build/libdsd_sim_control.so",
      "f405_library": "/home/posaka/Desktop/Differential-Swerve-Drive/tmp/isaac-sim-control-build/libdsd_sim_f405.so",
      "duration_s": 20.0,
      "stop_s": 2.0
    },
    "sha256": {
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/straight_course_night.py": "254f39ac86334369f52360ee1132991b7d8e1e12a0c8988195d95afd000fff1d",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/course_pdca.py": "753ee6e86e47606e106bfa23d4083ca5f41457ef338eb1400d7bb1dcc77df05e",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/night_pdca.py": "476731e66140182631d4ef3c63db65347e9bf869874181e12a905bf9801ff1e6",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/drive.py": "0b1d4852843477aa6e11a0d0b2730dad8e6bb49067e90b41cff801b4acb5fb7b",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/lab_batch.py": "419ec836933fc7113455e15da5203d2de3f8fb1e5c0f1f188fedd4b6fb02874c",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/lab_translation_odometry.py": "495b9568ade4d1824e1982b6937e8f35245baf111d6939a7a50f5d45cd70ebca",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/campaign.py": "08caa1ca38532bb03c30ef80b235c3e2dfbd4f5b7c9968b91cf3e9ea29b0ca7b",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/simulation_process.py": "313ae65cd5549103eedd0f1bfb8bb3169366f483c6666eacc9e9286e1a44e70f",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/night_optuna.py": "d77298759f544f7aedf5c4a2b6c2ae778710922c55e5b24f5da58b37182befda",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/course_evidence.py": "c9c4f47b03c9a2e45b089dac05ae680f0e9052e57176afa864401e13445d92c2",
      "/home/posaka/Desktop/Differential-Swerve-Drive/tools/linux/straight_lateral_control.py": "96010cec7d3d6d21091bc1af303fa348b23b6562d19bc8899c613f62916d50de",
      "/home/posaka/Desktop/Differential-Swerve-Drive/tools/linux/straight_speed_ramp.py": "2d72aecca196ad5eb33f23d78e913b06ac391de507ed18afc59f5819b03358ec",
      "/home/posaka/Desktop/Differential-Swerve-Drive/output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda": "1836e035939718f8362f6fe1d27f7604ed9d019f9880b638affee76c0af81d90",
      "/home/posaka/Desktop/Differential-Swerve-Drive/tmp/isaac-lab-control-build/libdsd_sim_control.so": "51953c648cbca57b7d3a2ff1bd85f9bbd69a5e70da37c3dc03c11ecb3481471a",
      "/home/posaka/Desktop/Differential-Swerve-Drive/tmp/isaac-sim-control-build/libdsd_sim_f405.so": "a79780f6f0d3c23ab1785ba9864fb010303781b99b4b7d773e6b357457aa70db"
    },
    "contract": {
      "exploration_rounds": 3,
      "paired_cases": 12,
      "min_peak_lateral_improvement_m": 0.001,
      "aa_noise_multiplier": 2.0,
      "plateau_rounds": 2,
      "diagnose_after_validation_failures": 2,
      "max_worst_delta": {
        "peak_lateral_m": 0.005,
        "stop_error_m": 0.005,
        "stop_time_s": 0.05,
        "peak_yaw_deg": 0.5,
        "peak_wheel_rpm": 3.0
      }
    },
    "parameter_space": {
      "direction": {
        "type": "choice",
        "values": [
          "forward",
          "reverse"
        ],
        "initial": "forward"
      },
      "lateral_gain_deg_per_m": {
        "type": "integer",
        "min": 0,
        "max": 45,
        "step": 5,
        "initial": 25
      }
    },
    "scenarios": {
      "explore": {
        "seed": 739958,
        "conditions": [
          [
            0.8,
            1,
            -0.75
          ],
          [
            0.65,
            -1,
            0.0
          ],
          [
            0.65,
            -1,
            0.75
          ],
          [
            0.35,
            1,
            0.0
          ],
          [
            0.8,
            1,
            0.0
          ],
          [
            0.45,
            1,
            -0.75
          ],
          [
            0.35,
            1,
            0.75
          ],
          [
            0.45,
            -1,
            -0.75
          ],
          [
            0.8,
            -1,
            0.75
          ],
          [
            0.8,
            -1,
            -0.75
          ],
          [
            0.35,
            -1,
            -0.75
          ],
          [
            0.8,
            1,
            0.75
          ],
          [
            0.35,
            -1,
            0.0
          ],
          [
            0.65,
            -1,
            -0.75
          ],
          [
            0.35,
            1,
            -0.75
          ],
          [
            0.35,
            -1,
            0.75
          ],
          [
            0.45,
            -1,
            0.0
          ],
          [
            0.45,
            1,
            0.0
          ],
          [
            0.65,
            1,
            -0.75
          ],
          [
            0.65,
            1,
            0.0
          ],
          [
            0.8,
            -1,
            0.0
          ],
          [
            0.45,
            1,
            0.75
          ],
          [
            0.65,
            1,
            0.75
          ],
          [
            0.45,
            -1,
            0.75
          ]
        ]
      },
      "validate": {
        "seed": 1739958,
        "conditions": [
          [
            0.6172636160950553,
            1,
            0.622501916221601
          ],
          [
            0.6172636160950553,
            -1,
            -0.5147363054366165
          ],
          [
            0.6172636160950553,
            -1,
            0.622501916221601
          ],
          [
            0.46893635742620815,
            -1,
            -0.5147363054366165
          ],
          [
            0.6172636160950553,
            -1,
            0.00456082676785749
          ],
          [
            0.368024866659926,
            -1,
            -0.5147363054366165
          ],
          [
            0.7046814537026843,
            1,
            0.622501916221601
          ],
          [
            0.46893635742620815,
            -1,
            0.622501916221601
          ],
          [
            0.46893635742620815,
            1,
            -0.5147363054366165
          ],
          [
            0.46893635742620815,
            -1,
            0.00456082676785749
          ],
          [
            0.7046814537026843,
            -1,
            0.622501916221601
          ],
          [
            0.7046814537026843,
            -1,
            0.00456082676785749
          ],
          [
            0.368024866659926,
            1,
            -0.5147363054366165
          ],
          [
            0.7046814537026843,
            1,
            -0.5147363054366165
          ],
          [
            0.46893635742620815,
            1,
            0.00456082676785749
          ],
          [
            0.7046814537026843,
            1,
            0.00456082676785749
          ],
          [
            0.368024866659926,
            1,
            0.622501916221601
          ],
          [
            0.7046814537026843,
            -1,
            -0.5147363054366165
          ],
          [
            0.368024866659926,
            1,
            0.00456082676785749
          ],
          [
            0.6172636160950553,
            1,
            -0.5147363054366165
          ],
          [
            0.368024866659926,
            -1,
            0.622501916221601
          ],
          [
            0.46893635742620815,
            1,
            0.622501916221601
          ],
          [
            0.368024866659926,
            -1,
            0.00456082676785749
          ],
          [
            0.6172636160950553,
            1,
            0.00456082676785749
          ]
        ]
      },
      "fixed_holdout": {
        "seed": 9147,
        "conditions": [
          [
            0.5977040784859086,
            -1,
            0.13929982888478548
          ],
          [
            0.753420602552101,
            -1,
            0.13929982888478548
          ],
          [
            0.49482033022271976,
            -1,
            -0.42682945559639346
          ],
          [
            0.753420602552101,
            1,
            -0.42682945559639346
          ],
          [
            0.3616312080479834,
            1,
            0.4102923896431898
          ],
          [
            0.5977040784859086,
            -1,
            0.4102923896431898
          ],
          [
            0.3616312080479834,
            1,
            0.13929982888478548
          ],
          [
            0.5977040784859086,
            -1,
            -0.42682945559639346
          ],
          [
            0.753420602552101,
            1,
            0.4102923896431898
          ],
          [
            0.753420602552101,
            1,
            0.13929982888478548
          ],
          [
            0.49482033022271976,
            1,
            0.4102923896431898
          ],
          [
            0.49482033022271976,
            1,
            -0.42682945559639346
          ],
          [
            0.3616312080479834,
            1,
            -0.42682945559639346
          ],
          [
            0.753420602552101,
            -1,
            -0.42682945559639346
          ],
          [
            0.5977040784859086,
            1,
            0.4102923896431898
          ],
          [
            0.3616312080479834,
            -1,
            -0.42682945559639346
          ],
          [
            0.3616312080479834,
            -1,
            0.13929982888478548
          ],
          [
            0.5977040784859086,
            1,
            0.13929982888478548
          ],
          [
            0.753420602552101,
            -1,
            0.4102923896431898
          ],
          [
            0.49482033022271976,
            -1,
            0.13929982888478548
          ],
          [
            0.3616312080479834,
            -1,
            0.4102923896431898
          ],
          [
            0.49482033022271976,
            -1,
            0.4102923896431898
          ],
          [
            0.5977040784859086,
            1,
            -0.42682945559639346
          ],
          [
            0.49482033022271976,
            1,
            0.13929982888478548
          ]
        ]
      }
    }
  },
  "course-plan.json": {
    "rpm": 120,
    "distance_m": 3.0,
    "conditions": [
      [
        0.8,
        1,
        -0.75
      ],
      [
        0.65,
        -1,
        0.0
      ],
      [
        0.65,
        -1,
        0.75
      ],
      [
        0.35,
        1,
        0.0
      ],
      [
        0.8,
        1,
        0.0
      ],
      [
        0.45,
        1,
        -0.75
      ],
      [
        0.35,
        1,
        0.75
      ],
      [
        0.45,
        -1,
        -0.75
      ],
      [
        0.8,
        -1,
        0.75
      ],
      [
        0.8,
        -1,
        -0.75
      ],
      [
        0.35,
        -1,
        -0.75
      ],
      [
        0.8,
        1,
        0.75
      ],
      [
        0.35,
        -1,
        0.0
      ],
      [
        0.65,
        -1,
        -0.75
      ],
      [
        0.35,
        1,
        -0.75
      ],
      [
        0.35,
        -1,
        0.75
      ],
      [
        0.45,
        -1,
        0.0
      ],
      [
        0.45,
        1,
        0.0
      ],
      [
        0.65,
        1,
        -0.75
      ],
      [
        0.65,
        1,
        0.0
      ],
      [
        0.8,
        -1,
        0.0
      ],
      [
        0.45,
        1,
        0.75
      ],
      [
        0.65,
        1,
        0.75
      ],
      [
        0.45,
        -1,
        0.75
      ]
    ],
    "arms": {
      "current": [
        false,
        0.0
      ],
      "fixed_course": [
        true,
        0.0
      ],
      "cross_track": [
        true,
        25.0
      ]
    },
    "seed": 739958,
    "reference_gains": [
      25.0,
      25.0
    ],
    "probe": null,
    "validation": false,
    "smoke": false,
    "config": {
      "device": "cuda:0",
      "usd": "/home/posaka/Desktop/Differential-Swerve-Drive/output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda",
      "library": "/home/posaka/Desktop/Differential-Swerve-Drive/tmp/isaac-lab-control-build/libdsd_sim_control.so",
      "f405_library": "/home/posaka/Desktop/Differential-Swerve-Drive/tmp/isaac-sim-control-build/libdsd_sim_f405.so",
      "duration_s": 20.0,
      "stop_s": 2.0
    },
    "sha256": {
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/straight_course_night.py": "254f39ac86334369f52360ee1132991b7d8e1e12a0c8988195d95afd000fff1d",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/course_pdca.py": "753ee6e86e47606e106bfa23d4083ca5f41457ef338eb1400d7bb1dcc77df05e",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/night_pdca.py": "476731e66140182631d4ef3c63db65347e9bf869874181e12a905bf9801ff1e6",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/drive.py": "0b1d4852843477aa6e11a0d0b2730dad8e6bb49067e90b41cff801b4acb5fb7b",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/lab_batch.py": "419ec836933fc7113455e15da5203d2de3f8fb1e5c0f1f188fedd4b6fb02874c",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/lab_translation_odometry.py": "495b9568ade4d1824e1982b6937e8f35245baf111d6939a7a50f5d45cd70ebca",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/campaign.py": "08caa1ca38532bb03c30ef80b235c3e2dfbd4f5b7c9968b91cf3e9ea29b0ca7b",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/simulation_process.py": "313ae65cd5549103eedd0f1bfb8bb3169366f483c6666eacc9e9286e1a44e70f",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/night_optuna.py": "d77298759f544f7aedf5c4a2b6c2ae778710922c55e5b24f5da58b37182befda",
      "/home/posaka/Desktop/Differential-Swerve-Drive/simulation/isaac_sim/course_evidence.py": "c9c4f47b03c9a2e45b089dac05ae680f0e9052e57176afa864401e13445d92c2",
      "/home/posaka/Desktop/Differential-Swerve-Drive/tools/linux/straight_lateral_control.py": "96010cec7d3d6d21091bc1af303fa348b23b6562d19bc8899c613f62916d50de",
      "/home/posaka/Desktop/Differential-Swerve-Drive/tools/linux/straight_speed_ramp.py": "2d72aecca196ad5eb33f23d78e913b06ac391de507ed18afc59f5819b03358ec",
      "/home/posaka/Desktop/Differential-Swerve-Drive/output/isaac-sim-2026-11-28-full/differential_swerve_grounded_physx.usda": "1836e035939718f8362f6fe1d27f7604ed9d019f9880b638affee76c0af81d90",
      "/home/posaka/Desktop/Differential-Swerve-Drive/tmp/isaac-lab-control-build/libdsd_sim_control.so": "51953c648cbca57b7d3a2ff1bd85f9bbd69a5e70da37c3dc03c11ecb3481471a",
      "/home/posaka/Desktop/Differential-Swerve-Drive/tmp/isaac-sim-control-build/libdsd_sim_f405.so": "a79780f6f0d3c23ab1785ba9864fb010303781b99b4b7d773e6b357457aa70db"
    },
    "phase": "explore",
    "fw_ver": null,
    "model_ver": "nominal",
    "ctrl_ver": "6174478f243f"
  },
  "pdca.json": {
    "status": "no_candidate",
    "rounds": [
      {
        "plan": {
          "action": "explore",
          "choice": "reverse/15",
          "parameters": {
            "direction": "reverse",
            "lateral_gain_deg_per_m": 15
          },
          "trial_number": 0,
          "hypothesis": "Optuna TPEが選んだ候補",
          "prediction": "固定契約に従い基準との差を測定する。"
        },
        "evaluation": {
          "passed": false,
          "reasons": [
            "fixed_course: worst_peak_lateral_m",
            "fixed_course: worst_stop_error_m",
            "fixed_course: worst_stop_time_s",
            "fixed_course: worst_peak_wheel_rpm",
            "cross_track: peak_lateral_m",
            "cross_track: worst_peak_lateral_m",
            "cross_track: worst_stop_error_m",
            "cross_track: worst_stop_time_s",
            "cross_track: worst_peak_wheel_rpm"
          ],
          "runs": 36,
          "comparisons": {
            "fixed_course": {
              "valid_pairs": 12,
              "total_pairs": 12,
              "improved_peak": 5,
              "improved_rms": 7,
              "mean_delta": {
                "peak_lateral_m": -0.0004343804038882404,
                "cross_track_rms_m": -0.0007019824105204886,
                "peak_yaw_deg": 0.003979067373130363,
                "stop_error_m": -0.0005251419083411498,
                "stop_time_s": 0.01666666666666646,
                "peak_wheel_rpm": 5.641180674235026,
                "estimate_peak_error_m": 0.00140058755620275,
                "peak_correction_deg": 0.11044592198999685
              },
              "worst_delta": {
                "peak_lateral_m": 0.01867769848711598,
                "cross_track_rms_m": 0.00910654495866782,
                "peak_yaw_deg": 0.08141916918617653,
                "stop_error_m": 0.0051423912330843535,
                "stop_time_s": 0.09999999999999964,
                "peak_wheel_rpm": 55.60511779785156,
                "estimate_peak_error_m": 0.03754395080846449,
                "peak_correction_deg": 0.6507750753012782
              }
            },
            "cross_track": {
              "valid_pairs": 12,
              "total_pairs": 12,
              "improved_peak": 8,
              "improved_rms": 8,
              "mean_delta": {
                "peak_lateral_m": -0.002956655484312722,
                "cross_track_rms_m": -0.0016587033441533361,
                "peak_yaw_deg": -0.014406689754769294,
                "stop_error_m": -0.0005241114661588645,
                "stop_time_s": 0.016666666666666757,
                "peak_wheel_rpm": 0.5978584289550781,
                "estimate_peak_error_m": -0.0031457326855089274,
                "peak_correction_deg": -0.10624379239051908
              },
              "worst_delta": {
                "peak_lateral_m": 0.030991750283596464,
                "cross_track_rms_m": 0.015248055723954185,
                "peak_yaw_deg": 0.029631314638720596,
                "stop_error_m": 0.006177156232240133,
                "stop_time_s": 0.15000000000000036,
                "peak_wheel_rpm": 44.40385437011719,
                "estimate_peak_error_m": 0.04633907244277278,
                "peak_correction_deg": 0.5772978179969691
              }
            }
          },
          "aa_noise_floor_m": 0.036591282950808934,
          "effective_min_improvement_m": 0.07318256590161787,
          "objective": 0.9970433445156873,
          "fw_ver": null,
          "model_ver": "nominal",
          "ctrl_ver": "f530ff64450c",
          "reference_ctrl_ver": "6174478f243f",
          "aa": {
            "reverse": {
              "fixed_course": {
                "pairs": 12,
                "p95_abs_delta_m": 0.008931180132358552
              },
              "cross_track": {
                "pairs": 12,
                "p95_abs_delta_m": 0.036591282950808934
              }
            }
          }
        },
        "source": "api-probes/round-1"
      },
      {
        "plan": {
          "action": "explore",
          "choice": "forward/20",
          "parameters": {
            "direction": "forward",
            "lateral_gain_deg_per_m": 20
          },
          "trial_number": 1,
          "hypothesis": "Optuna TPEが選んだ候補",
          "prediction": "固定契約に従い基準との差を測定する。"
        },
        "evaluation": {
          "passed": false,
          "reasons": [
            "fixed_course: peak_lateral_m",
            "fixed_course: cross_track_rms_m",
            "fixed_course: worst_peak_lateral_m",
            "fixed_course: worst_stop_error_m",
            "fixed_course: worst_stop_time_s",
            "fixed_course: worst_peak_wheel_rpm",
            "cross_track: peak_lateral_m",
            "cross_track: worst_peak_lateral_m",
            "cross_track: worst_stop_error_m",
            "cross_track: worst_stop_time_s",
            "cross_track: worst_peak_wheel_rpm"
          ],
          "runs": 36,
          "comparisons": {
            "fixed_course": {
              "valid_pairs": 12,
              "total_pairs": 12,
              "improved_peak": 4,
              "improved_rms": 4,
              "mean_delta": {
                "peak_lateral_m": 0.004065537410176877,
                "cross_track_rms_m": 0.001928979056096141,
                "peak_yaw_deg": -0.014985379616106798,
                "stop_error_m": -0.0005503118095876817,
                "stop_time_s": -0.01250000000000003,
                "peak_wheel_rpm": 0.13169097900390625,
                "estimate_peak_error_m": 0.007591283155792891,
                "peak_correction_deg": 0.29104890224710606
              },
              "worst_delta": {
                "peak_lateral_m": 0.019767645076869567,
                "cross_track_rms_m": 0.010558637370835223,
                "peak_yaw_deg": 0.027759716678048107,
                "stop_error_m": 0.02668854173182078,
                "stop_time_s": 0.1999999999999993,
                "peak_wheel_rpm": 18.842071533203125,
                "estimate_peak_error_m": 0.0260353095093952,
                "peak_correction_deg": 0.6606402398396274
              }
            },
            "cross_track": {
              "valid_pairs": 12,
              "total_pairs": 12,
              "improved_peak": 7,
              "improved_rms": 7,
              "mean_delta": {
                "peak_lateral_m": -0.0009800873423929518,
                "cross_track_rms_m": -0.0003821291809409809,
                "peak_yaw_deg": -0.024797541140671342,
                "stop_error_m": -0.0008438056823155682,
                "stop_time_s": 0.050000000000000266,
                "peak_wheel_rpm": 0.5678494771321615,
                "estimate_peak_error_m": -0.00010410552817565529,
                "peak_correction_deg": 0.11682674310150012
              },
              "worst_delta": {
                "peak_lateral_m": 0.02059772482178346,
                "cross_track_rms_m": 0.008199212476620615,
                "peak_yaw_deg": 0.0413728398227704,
                "stop_error_m": 0.028077458488514395,
                "stop_time_s": 0.34999999999999964,
                "peak_wheel_rpm": 18.159202575683594,
                "estimate_peak_error_m": 0.034855320966872945,
                "peak_correction_deg": 0.7202999685485546
              }
            }
          },
          "aa_noise_floor_m": 0.019380750312385286,
          "effective_min_improvement_m": 0.03876150062477057,
          "objective": 0.999019912657607,
          "fw_ver": null,
          "model_ver": "nominal",
          "ctrl_ver": "493490000b9b",
          "reference_ctrl_ver": "6174478f243f",
          "aa": {
            "forward": {
              "fixed_course": {
                "pairs": 12,
                "p95_abs_delta_m": 0.01816167351834047
              },
              "cross_track": {
                "pairs": 12,
                "p95_abs_delta_m": 0.019380750312385286
              }
            }
          }
        },
        "source": "api-probes/round-2"
      },
      {
        "plan": {
          "action": "explore",
          "choice": "reverse/0",
          "parameters": {
            "direction": "reverse",
            "lateral_gain_deg_per_m": 0
          },
          "trial_number": 2,
          "hypothesis": "Optuna TPEが選んだ候補",
          "prediction": "固定契約に従い基準との差を測定する。"
        },
        "evaluation": {
          "passed": false,
          "reasons": [
            "cross_track: peak_lateral_m",
            "cross_track: worst_peak_lateral_m",
            "cross_track: worst_stop_error_m",
            "cross_track: worst_peak_wheel_rpm"
          ],
          "runs": 36,
          "comparisons": {
            "fixed_course": {
              "valid_pairs": 12,
              "total_pairs": 12,
              "improved_peak": 5,
              "improved_rms": 5,
              "mean_delta": {
                "peak_lateral_m": 0.0011504593762427056,
                "cross_track_rms_m": 0.00027552381452850005,
                "peak_yaw_deg": 0.004920312570057206,
                "stop_error_m": 0.00011412691095114003,
                "stop_time_s": -0.012500000000000325,
                "peak_wheel_rpm": 10.671571095784506,
                "estimate_peak_error_m": 0.002227430689666067,
                "peak_correction_deg": 0.08450431325911659
              },
              "worst_delta": {
                "peak_lateral_m": 0.009435628599746726,
                "cross_track_rms_m": 0.004793984742561886,
                "peak_yaw_deg": 0.06130451372666812,
                "stop_error_m": 0.005056053595781318,
                "stop_time_s": 0.05000000000000071,
                "peak_wheel_rpm": 74.74655151367188,
                "estimate_peak_error_m": 0.02131265454990717,
                "peak_correction_deg": 0.44853870955772246
              }
            },
            "cross_track": {
              "valid_pairs": 12,
              "total_pairs": 12,
              "improved_peak": 5,
              "improved_rms": 5,
              "mean_delta": {
                "peak_lateral_m": -0.0013718157041817762,
                "cross_track_rms_m": -0.0006811971191043475,
                "peak_yaw_deg": -0.013465444557842451,
                "stop_error_m": 0.00011515735313342527,
                "stop_time_s": -0.01250000000000003,
                "peak_wheel_rpm": 5.628248850504558,
                "estimate_peak_error_m": -0.00231888955204561,
                "peak_correction_deg": -0.13218540112139934
              },
              "worst_delta": {
                "peak_lateral_m": 0.019131857055705526,
                "cross_track_rms_m": 0.00915211034693452,
                "peak_yaw_deg": 0.03501343200301221,
                "stop_error_m": 0.006415269840345239,
                "stop_time_s": 0.049999999999998934,
                "peak_wheel_rpm": 65.70545959472656,
                "estimate_peak_error_m": 0.0297128715681233,
                "peak_correction_deg": 0.37548481881570883
              }
            }
          },
          "aa_noise_floor_m": 0.036591282950808934,
          "effective_min_improvement_m": 0.07318256590161787,
          "objective": 0.9986281842958182,
          "fw_ver": null,
          "model_ver": "nominal",
          "ctrl_ver": "b2ecbc8c9921",
          "reference_ctrl_ver": "6174478f243f",
          "aa": {
            "reverse": {
              "fixed_course": {
                "pairs": 12,
                "p95_abs_delta_m": 0.008931180132358552
              },
              "cross_track": {
                "pairs": 12,
                "p95_abs_delta_m": 0.036591282950808934
              }
            }
          }
        },
        "source": "api-probes/round-3"
      }
    ],
    "aa_noise_floor_m": {
      "reverse": 0.036591282950808934,
      "forward": 0.019380750312385286
    },
    "diagnostics": [
      {
        "trigger": "plateau",
        "model": "gpt-6.2-astra",
        "round": 2,
        "classification": "undetermined",
        "reason": "cross_trackの平均ピーク横偏差の改善は、後退/15で2.96 mm、前進/20で0.98 mmにとどまり、A/A比較に基づく実効改善閾値（それぞれ73.18 mm、38.76 mm）に届かない。両候補とも両コースで、横偏差・停止誤差・停止時間・車輪RPMの最悪差が契約上限を超えた。ただし、方向とゲインを同時に変えた2候補しかなく、物理モデルもnominalのみなので、探索範囲・物理モデル・制御構造のどれが律速かは特定できない。",
        "next_check": "残り1枠では前進/15を試し、前進/20と同じ12ケース・乱数条件・nominalモデルで、それぞれを同じ基準制御と対比較する。方向を固定したゲイン変更だけで実効改善閾値と最悪差の全上限を満たせば、「制御構造またはモデルの変更が必須」という仮説は反証される。未達でも探索範囲全体の限界とはせず、次は失敗ケースの横偏差・補正指令・車輪RPMの時系列を実機ログと照合し、モデル応答のずれと実機でも再現する制御応答を切り分ける。採否は変更しない。"
      }
    ]
  },
  "pdca-contract.json": {
    "exploration_rounds": 3,
    "paired_cases": 12,
    "min_peak_lateral_improvement_m": 0.001,
    "aa_noise_multiplier": 2.0,
    "plateau_rounds": 2,
    "diagnose_after_validation_failures": 2,
    "max_worst_delta": {
      "peak_lateral_m": 0.005,
      "stop_error_m": 0.005,
      "stop_time_s": 0.05,
      "peak_yaw_deg": 0.5,
      "peak_wheel_rpm": 3.0
    }
  }
}
```
