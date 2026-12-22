# 2026-12-12 夜間シム試験

状態 `deadline_reached`。元ログ [straight-f405-lab-20261212-night](../../../../tmp/straight-f405-lab-20261212-night/)。

## 解釈と次の実験

【測定済み】シム集計。各行は条件｜指標｜単位｜基準（試行0）｜候補（試行177）の順。
全コース｜平均位置RMS誤差｜mm｜65.47｜21.84
全コース｜平均位置ピーク誤差｜mm｜152.11｜45.09
全コース｜平均ヨーRMS誤差｜°｜0.658｜0.514
全コース｜平均終点誤差｜mm｜16.41｜11.42
全コース｜最大車輪回転数｜rpm｜982.3｜1,073.4
速度設定3.06｜平均位置ピーク誤差｜mm｜172.80｜48.95
177の目的関数0.045903は基準0.130201より64.7%低い。仮基準内の既報候補176は0.046076／987.0 rpm。追加72ランは失敗0件で、仮基準内の追加最良197（0.047254／997.9 rpm）は176を更新しなかった。
【未実施の仮説・判定】試行193のkp_yawだけを3.7から3.9に上げれば、回転数の仮基準内で追従精度を改善できる。他の設定・3コース・2速度・各3シードを揃え、3.7／3.9／4.2を各18ラン比較。再測定した3.7に対して3.9の全体平均ヨーRMSと速度設定3.06の平均位置ピーク誤差がともに低下し、3.9の全18ランで失敗0件かつ最大車輪回転数が各ラン1,000 rpm以下なら支持する。一つでも満たさなければ支持しない。両速度で回転数ピークのコース・シード・発生時刻を記録する。
【検証限界】1,000 rpmは比較用で機器の許容上限ではない。有限のシードでのシム結果であり、実機の安全性や未試験条件への一般化は確認していない。

## 比較表

|条件|指標|単位|基準|候補|候補−基準|
|---|---|---|---:|---:|---:|

|全コース集計|平均位置RMS誤差|mm|65.4700|21.8400|-43.6300|

|全コース集計|平均位置ピーク誤差|mm|152.1100|45.0900|-107.0200|

|全コース集計|平均ヨーRMS誤差|°|0.6580|0.5140|-0.1440|

|全コース集計|平均終点誤差|mm|16.4100|11.4200|-4.9900|

|全コース集計|最大輪速|rpm|982.3000|1073.4000|+91.1000|

|速度 2.04 m/s|平均位置RMS誤差|mm|57.3900|19.6600|-37.7300|

|速度 2.04 m/s|平均位置ピーク誤差|mm|131.4100|41.2400|-90.1700|

|速度 2.04 m/s|平均ヨーRMS誤差|°|0.6750|0.4820|-0.1930|

|速度 2.04 m/s|平均終点誤差|mm|15.8000|11.1200|-4.6800|

|速度 2.04 m/s|最大輪速|rpm|889.7000|1073.4000|+183.7000|

|速度 3.06 m/s|平均位置RMS誤差|mm|73.5500|24.0200|-49.5300|

|速度 3.06 m/s|平均位置ピーク誤差|mm|172.8000|48.9500|-123.8500|

|速度 3.06 m/s|平均ヨーRMS誤差|°|0.6400|0.5460|-0.0940|

|速度 3.06 m/s|平均終点誤差|mm|17.0200|11.7200|-5.3000|

|速度 3.06 m/s|最大輪速|rpm|982.3000|977.4000|-4.9000|

|high_speed_oval|平均位置RMS誤差|mm|67.2500|21.7600|-45.4900|

|high_speed_oval|平均位置ピーク誤差|mm|159.2800|44.9300|-114.3500|

|high_speed_oval|平均ヨーRMS誤差|°|0.6070|0.4100|-0.1970|

|high_speed_oval|平均終点誤差|mm|16.5700|11.6900|-4.8800|

|high_speed_oval|最大輪速|rpm|971.9000|927.7000|-44.2000|

|high_speed_spin_loop|平均位置RMS誤差|mm|68.2400|21.7900|-46.4500|

|high_speed_spin_loop|平均位置ピーク誤差|mm|151.3200|44.4300|-106.8900|

|high_speed_spin_loop|平均ヨーRMS誤差|°|0.8800|0.6850|-0.1950|

|high_speed_spin_loop|平均終点誤差|mm|17.6700|10.3300|-7.3400|

|high_speed_spin_loop|最大輪速|rpm|982.3000|1073.4000|+91.1000|

|high_speed_s_curve|平均位置RMS誤差|mm|60.9200|21.9700|-38.9500|

|high_speed_s_curve|平均位置ピーク誤差|mm|145.7200|45.9200|-99.8000|

|high_speed_s_curve|平均ヨーRMS誤差|°|0.4860|0.4460|-0.0400|

|high_speed_s_curve|平均終点誤差|mm|15.0000|12.2400|-2.7600|

|high_speed_s_curve|最大輪速|rpm|901.4000|869.9000|-31.5000|

## 追加実験の履歴

## 並列数の判断履歴

## 機械可読の試験条件と全測定値

summary は予定試験、probes は追加比較。source から条件別の結果を参照できる。

```json
{
  "summary": {
    "status": "deadline_reached",
    "task_id": "curve_tracking",
    "backend": "Isaac Lab CUDA 18",
    "completed_trials": 201,
    "completed_runs": 3618,
    "runs_per_hour": 601.1,
    "elapsed_seconds": 21667.2,
    "baseline": {
      "trial": 0,
      "is_baseline": true,
      "params": {
        "lead_time_s": 0.075,
        "kv_accel_ff_s": 0.015,
        "kp_xy": 2.0,
        "kp_yaw": 2.5,
        "damping_ratio": 0.75,
        "speed_gain_schedule": true
      },
      "metrics": {
        "runs": 18,
        "failures": 0,
        "objective": 0.130201,
        "mean_xy_rms_mm": 65.47,
        "mean_xy_peak_mm": 152.11,
        "mean_yaw_rms_deg": 0.658,
        "mean_end_xy_mm": 16.41,
        "max_wheel_rpm": 982.3,
        "by_preset": {
          "high_speed_oval": {
            "runs": 6,
            "failures": 0,
            "mean_xy_rms_mm": 67.25,
            "mean_xy_peak_mm": 159.28,
            "mean_yaw_rms_deg": 0.607,
            "mean_end_xy_mm": 16.57,
            "max_wheel_rpm": 971.9
          },
          "high_speed_spin_loop": {
            "runs": 6,
            "failures": 0,
            "mean_xy_rms_mm": 68.24,
            "mean_xy_peak_mm": 151.32,
            "mean_yaw_rms_deg": 0.88,
            "mean_end_xy_mm": 17.67,
            "max_wheel_rpm": 982.3
          },
          "high_speed_s_curve": {
            "runs": 6,
            "failures": 0,
            "mean_xy_rms_mm": 60.92,
            "mean_xy_peak_mm": 145.72,
            "mean_yaw_rms_deg": 0.486,
            "mean_end_xy_mm": 15.0,
            "max_wheel_rpm": 901.4
          }
        },
        "by_speed": {
          "2.04": {
            "runs": 9,
            "failures": 0,
            "mean_xy_rms_mm": 57.39,
            "mean_xy_peak_mm": 131.41,
            "mean_yaw_rms_deg": 0.675,
            "mean_end_xy_mm": 15.8,
            "max_wheel_rpm": 889.7
          },
          "3.06": {
            "runs": 9,
            "failures": 0,
            "mean_xy_rms_mm": 73.55,
            "mean_xy_peak_mm": 172.8,
            "mean_yaw_rms_deg": 0.64,
            "mean_end_xy_mm": 17.02,
            "max_wheel_rpm": 982.3
          }
        }
      },
      "elapsed_s": 113.18,
      "at": "2026-12-12T00:02:07.825724+09:00"
    },
    "best": {
      "trial": 177,
      "is_baseline": false,
      "params": {
        "lead_time_s": 0.08,
        "kv_accel_ff_s": 0.05,
        "kp_xy": 5.0,
        "kp_yaw": 4.2,
        "damping_ratio": 0.55,
        "speed_gain_schedule": true
      },
      "metrics": {
        "runs": 18,
        "failures": 0,
        "objective": 0.045903,
        "mean_xy_rms_mm": 21.84,
        "mean_xy_peak_mm": 45.09,
        "mean_yaw_rms_deg": 0.514,
        "mean_end_xy_mm": 11.42,
        "max_wheel_rpm": 1073.4,
        "by_preset": {
          "high_speed_oval": {
            "runs": 6,
            "failures": 0,
            "mean_xy_rms_mm": 21.76,
            "mean_xy_peak_mm": 44.93,
            "mean_yaw_rms_deg": 0.41,
            "mean_end_xy_mm": 11.69,
            "max_wheel_rpm": 927.7
          },
          "high_speed_spin_loop": {
            "runs": 6,
            "failures": 0,
            "mean_xy_rms_mm": 21.79,
            "mean_xy_peak_mm": 44.43,
            "mean_yaw_rms_deg": 0.685,
            "mean_end_xy_mm": 10.33,
            "max_wheel_rpm": 1073.4
          },
          "high_speed_s_curve": {
            "runs": 6,
            "failures": 0,
            "mean_xy_rms_mm": 21.97,
            "mean_xy_peak_mm": 45.92,
            "mean_yaw_rms_deg": 0.446,
            "mean_end_xy_mm": 12.24,
            "max_wheel_rpm": 869.9
          }
        },
        "by_speed": {
          "2.04": {
            "runs": 9,
            "failures": 0,
            "mean_xy_rms_mm": 19.66,
            "mean_xy_peak_mm": 41.24,
            "mean_yaw_rms_deg": 0.482,
            "mean_end_xy_mm": 11.12,
            "max_wheel_rpm": 1073.4
          },
          "3.06": {
            "runs": 9,
            "failures": 0,
            "mean_xy_rms_mm": 24.02,
            "mean_xy_peak_mm": 48.95,
            "mean_yaw_rms_deg": 0.546,
            "mean_end_xy_mm": 11.72,
            "max_wheel_rpm": 977.4
          }
        }
      },
      "elapsed_s": 107.99,
      "at": "2026-12-12T05:20:00.410069+09:00"
    },
    "recent_trials": [
      {
        "trial": 191,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.065,
          "kv_accel_ff_s": 0.045,
          "kp_xy": 4.9,
          "kp_yaw": 3.8,
          "damping_ratio": 0.55,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.048328,
          "mean_xy_rms_mm": 22.11,
          "mean_xy_peak_mm": 51.03,
          "mean_yaw_rms_deg": 0.531,
          "mean_end_xy_mm": 11.4,
          "max_wheel_rpm": 994.8,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.81,
              "mean_xy_peak_mm": 50.2,
              "mean_yaw_rms_deg": 0.471,
              "mean_end_xy_mm": 11.52,
              "max_wheel_rpm": 941.8
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.53,
              "mean_xy_peak_mm": 51.81,
              "mean_yaw_rms_deg": 0.676,
              "mean_end_xy_mm": 10.71,
              "max_wheel_rpm": 994.8
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.99,
              "mean_xy_peak_mm": 51.08,
              "mean_yaw_rms_deg": 0.446,
              "mean_end_xy_mm": 11.98,
              "max_wheel_rpm": 875.4
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 19.75,
              "mean_xy_peak_mm": 45.15,
              "mean_yaw_rms_deg": 0.55,
              "mean_end_xy_mm": 11.46,
              "max_wheel_rpm": 764.4
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.47,
              "mean_xy_peak_mm": 56.91,
              "mean_yaw_rms_deg": 0.512,
              "mean_end_xy_mm": 11.34,
              "max_wheel_rpm": 994.8
            }
          }
        },
        "elapsed_s": 107.47,
        "at": "2026-12-12T05:45:11.199078+09:00"
      },
      {
        "trial": 192,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.08,
          "kv_accel_ff_s": 0.035,
          "kp_xy": 5.0,
          "kp_yaw": 3.6000000000000005,
          "damping_ratio": 0.45,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.047804,
          "mean_xy_rms_mm": 21.86,
          "mean_xy_peak_mm": 49.87,
          "mean_yaw_rms_deg": 0.552,
          "mean_end_xy_mm": 11.45,
          "max_wheel_rpm": 1000.1,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.35,
              "mean_xy_peak_mm": 47.89,
              "mean_yaw_rms_deg": 0.488,
              "mean_end_xy_mm": 10.31,
              "max_wheel_rpm": 933.4
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.81,
              "mean_xy_peak_mm": 48.69,
              "mean_yaw_rms_deg": 0.735,
              "mean_end_xy_mm": 11.74,
              "max_wheel_rpm": 985.1
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.43,
              "mean_xy_peak_mm": 53.02,
              "mean_yaw_rms_deg": 0.434,
              "mean_end_xy_mm": 12.31,
              "max_wheel_rpm": 1000.1
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 19.63,
              "mean_xy_peak_mm": 45.6,
              "mean_yaw_rms_deg": 0.563,
              "mean_end_xy_mm": 10.88,
              "max_wheel_rpm": 1000.1
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.09,
              "mean_xy_peak_mm": 54.14,
              "mean_yaw_rms_deg": 0.541,
              "mean_end_xy_mm": 12.03,
              "max_wheel_rpm": 985.1
            }
          }
        },
        "elapsed_s": 108.04,
        "at": "2026-12-12T05:46:59.338141+09:00"
      },
      {
        "trial": 193,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.08,
          "kv_accel_ff_s": 0.05,
          "kp_xy": 5.0,
          "kp_yaw": 3.7,
          "damping_ratio": 0.55,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.046509,
          "mean_xy_rms_mm": 21.81,
          "mean_xy_peak_mm": 45.37,
          "mean_yaw_rms_deg": 0.547,
          "mean_end_xy_mm": 12.16,
          "max_wheel_rpm": 988.5,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.92,
              "mean_xy_peak_mm": 45.34,
              "mean_yaw_rms_deg": 0.455,
              "mean_end_xy_mm": 11.26,
              "max_wheel_rpm": 924.1
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.75,
              "mean_xy_peak_mm": 45.37,
              "mean_yaw_rms_deg": 0.752,
              "mean_end_xy_mm": 12.36,
              "max_wheel_rpm": 988.5
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.77,
              "mean_xy_peak_mm": 45.4,
              "mean_yaw_rms_deg": 0.434,
              "mean_end_xy_mm": 12.88,
              "max_wheel_rpm": 869.2
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 19.55,
              "mean_xy_peak_mm": 39.68,
              "mean_yaw_rms_deg": 0.531,
              "mean_end_xy_mm": 11.98,
              "max_wheel_rpm": 940.4
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.08,
              "mean_xy_peak_mm": 51.06,
              "mean_yaw_rms_deg": 0.562,
              "mean_end_xy_mm": 12.35,
              "max_wheel_rpm": 988.5
            }
          }
        },
        "elapsed_s": 107.94,
        "at": "2026-12-12T05:48:47.383859+09:00"
      },
      {
        "trial": 194,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.07,
          "kv_accel_ff_s": 0.04,
          "kp_xy": 4.9,
          "kp_yaw": 4.6000000000000005,
          "damping_ratio": 0.45,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.047602,
          "mean_xy_rms_mm": 22.02,
          "mean_xy_peak_mm": 50.65,
          "mean_yaw_rms_deg": 0.473,
          "mean_end_xy_mm": 10.98,
          "max_wheel_rpm": 989.2,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.57,
              "mean_xy_peak_mm": 50.09,
              "mean_yaw_rms_deg": 0.424,
              "mean_end_xy_mm": 10.35,
              "max_wheel_rpm": 953.6
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.63,
              "mean_xy_peak_mm": 49.75,
              "mean_yaw_rms_deg": 0.605,
              "mean_end_xy_mm": 10.24,
              "max_wheel_rpm": 989.2
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.87,
              "mean_xy_peak_mm": 52.1,
              "mean_yaw_rms_deg": 0.39,
              "mean_end_xy_mm": 12.35,
              "max_wheel_rpm": 874.6
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 19.73,
              "mean_xy_peak_mm": 43.89,
              "mean_yaw_rms_deg": 0.461,
              "mean_end_xy_mm": 10.76,
              "max_wheel_rpm": 840.9
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.31,
              "mean_xy_peak_mm": 57.41,
              "mean_yaw_rms_deg": 0.485,
              "mean_end_xy_mm": 11.19,
              "max_wheel_rpm": 989.2
            }
          }
        },
        "elapsed_s": 107.18,
        "at": "2026-12-12T05:50:34.670967+09:00"
      },
      {
        "trial": 195,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.075,
          "kv_accel_ff_s": 0.04,
          "kp_xy": 4.9,
          "kp_yaw": 3.7,
          "damping_ratio": 0.55,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.047857,
          "mean_xy_rms_mm": 22.11,
          "mean_xy_peak_mm": 49.05,
          "mean_yaw_rms_deg": 0.562,
          "mean_end_xy_mm": 11.55,
          "max_wheel_rpm": 981.8,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.68,
              "mean_xy_peak_mm": 49.18,
              "mean_yaw_rms_deg": 0.538,
              "mean_end_xy_mm": 11.68,
              "max_wheel_rpm": 928.3
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.54,
              "mean_xy_peak_mm": 47.59,
              "mean_yaw_rms_deg": 0.664,
              "mean_end_xy_mm": 11.31,
              "max_wheel_rpm": 981.8
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 23.1,
              "mean_xy_peak_mm": 50.39,
              "mean_yaw_rms_deg": 0.484,
              "mean_end_xy_mm": 11.65,
              "max_wheel_rpm": 871.6
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 19.8,
              "mean_xy_peak_mm": 43.59,
              "mean_yaw_rms_deg": 0.534,
              "mean_end_xy_mm": 11.27,
              "max_wheel_rpm": 789.9
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.41,
              "mean_xy_peak_mm": 54.51,
              "mean_yaw_rms_deg": 0.59,
              "mean_end_xy_mm": 11.83,
              "max_wheel_rpm": 981.8
            }
          }
        },
        "elapsed_s": 107.2,
        "at": "2026-12-12T05:52:21.978117+09:00"
      },
      {
        "trial": 196,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.09,
          "kv_accel_ff_s": 0.045,
          "kp_xy": 5.0,
          "kp_yaw": 4.9,
          "damping_ratio": 0.55,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.046281,
          "mean_xy_rms_mm": 22.17,
          "mean_xy_peak_mm": 44.8,
          "mean_yaw_rms_deg": 0.501,
          "mean_end_xy_mm": 11.84,
          "max_wheel_rpm": 1289.4,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.04,
              "mean_xy_peak_mm": 44.91,
              "mean_yaw_rms_deg": 0.413,
              "mean_end_xy_mm": 12.0,
              "max_wheel_rpm": 972.3
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.57,
              "mean_xy_peak_mm": 43.11,
              "mean_yaw_rms_deg": 0.696,
              "mean_end_xy_mm": 10.52,
              "max_wheel_rpm": 1289.4
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.91,
              "mean_xy_peak_mm": 46.39,
              "mean_yaw_rms_deg": 0.395,
              "mean_end_xy_mm": 12.99,
              "max_wheel_rpm": 869.1
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 19.92,
              "mean_xy_peak_mm": 39.22,
              "mean_yaw_rms_deg": 0.516,
              "mean_end_xy_mm": 12.39,
              "max_wheel_rpm": 920.0
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.43,
              "mean_xy_peak_mm": 50.39,
              "mean_yaw_rms_deg": 0.486,
              "mean_end_xy_mm": 11.29,
              "max_wheel_rpm": 1289.4
            }
          }
        },
        "elapsed_s": 108.11,
        "at": "2026-12-12T05:54:10.194090+09:00"
      },
      {
        "trial": 197,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.085,
          "kv_accel_ff_s": 0.05,
          "kp_xy": 4.9,
          "kp_yaw": 5.0,
          "damping_ratio": 0.55,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.047254,
          "mean_xy_rms_mm": 22.69,
          "mean_xy_peak_mm": 46.99,
          "mean_yaw_rms_deg": 0.487,
          "mean_end_xy_mm": 11.37,
          "max_wheel_rpm": 997.9,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.53,
              "mean_xy_peak_mm": 45.46,
              "mean_yaw_rms_deg": 0.415,
              "mean_end_xy_mm": 11.49,
              "max_wheel_rpm": 930.5
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.57,
              "mean_xy_peak_mm": 43.93,
              "mean_yaw_rms_deg": 0.657,
              "mean_end_xy_mm": 9.66,
              "max_wheel_rpm": 997.9
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.96,
              "mean_xy_peak_mm": 51.57,
              "mean_yaw_rms_deg": 0.39,
              "mean_end_xy_mm": 12.97,
              "max_wheel_rpm": 868.6
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 20.74,
              "mean_xy_peak_mm": 44.51,
              "mean_yaw_rms_deg": 0.486,
              "mean_end_xy_mm": 11.43,
              "max_wheel_rpm": 799.0
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.64,
              "mean_xy_peak_mm": 49.47,
              "mean_yaw_rms_deg": 0.488,
              "mean_end_xy_mm": 11.31,
              "max_wheel_rpm": 997.9
            }
          }
        },
        "elapsed_s": 108.0,
        "at": "2026-12-12T05:55:58.298661+09:00"
      },
      {
        "trial": 198,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.06,
          "kv_accel_ff_s": 0.05,
          "kp_xy": 4.8,
          "kp_yaw": 4.0,
          "damping_ratio": 0.45,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.04922,
          "mean_xy_rms_mm": 22.36,
          "mean_xy_peak_mm": 52.71,
          "mean_yaw_rms_deg": 0.482,
          "mean_end_xy_mm": 11.99,
          "max_wheel_rpm": 984.0,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.08,
              "mean_xy_peak_mm": 51.11,
              "mean_yaw_rms_deg": 0.417,
              "mean_end_xy_mm": 11.49,
              "max_wheel_rpm": 981.8
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.41,
              "mean_xy_peak_mm": 49.79,
              "mean_yaw_rms_deg": 0.611,
              "mean_end_xy_mm": 12.06,
              "max_wheel_rpm": 972.8
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 23.6,
              "mean_xy_peak_mm": 57.24,
              "mean_yaw_rms_deg": 0.42,
              "mean_end_xy_mm": 12.42,
              "max_wheel_rpm": 984.0
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 20.07,
              "mean_xy_peak_mm": 47.09,
              "mean_yaw_rms_deg": 0.468,
              "mean_end_xy_mm": 11.79,
              "max_wheel_rpm": 984.0
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.66,
              "mean_xy_peak_mm": 58.34,
              "mean_yaw_rms_deg": 0.496,
              "mean_end_xy_mm": 12.19,
              "max_wheel_rpm": 981.8
            }
          }
        },
        "elapsed_s": 107.41,
        "at": "2026-12-12T05:57:45.814930+09:00"
      },
      {
        "trial": 199,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.07,
          "kv_accel_ff_s": 0.05,
          "kp_xy": 5.0,
          "kp_yaw": 5.0,
          "damping_ratio": 0.55,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.047382,
          "mean_xy_rms_mm": 21.84,
          "mean_xy_peak_mm": 49.24,
          "mean_yaw_rms_deg": 0.509,
          "mean_end_xy_mm": 11.53,
          "max_wheel_rpm": 1296.7,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.45,
              "mean_xy_peak_mm": 47.13,
              "mean_yaw_rms_deg": 0.429,
              "mean_end_xy_mm": 10.98,
              "max_wheel_rpm": 984.4
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 21.17,
              "mean_xy_peak_mm": 46.19,
              "mean_yaw_rms_deg": 0.691,
              "mean_end_xy_mm": 10.91,
              "max_wheel_rpm": 1296.7
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.9,
              "mean_xy_peak_mm": 54.4,
              "mean_yaw_rms_deg": 0.406,
              "mean_end_xy_mm": 12.7,
              "max_wheel_rpm": 943.3
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 19.37,
              "mean_xy_peak_mm": 40.77,
              "mean_yaw_rms_deg": 0.534,
              "mean_end_xy_mm": 11.56,
              "max_wheel_rpm": 1296.7
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 24.31,
              "mean_xy_peak_mm": 57.7,
              "mean_yaw_rms_deg": 0.483,
              "mean_end_xy_mm": 11.51,
              "max_wheel_rpm": 990.0
            }
          }
        },
        "elapsed_s": 107.89,
        "at": "2026-12-12T05:59:33.811769+09:00"
      },
      {
        "trial": 200,
        "is_baseline": false,
        "params": {
          "lead_time_s": 0.065,
          "kv_accel_ff_s": 0.055,
          "kp_xy": 4.8,
          "kp_yaw": 4.9,
          "damping_ratio": 0.45,
          "speed_gain_schedule": true
        },
        "metrics": {
          "runs": 18,
          "failures": 0,
          "objective": 0.04864,
          "mean_xy_rms_mm": 22.57,
          "mean_xy_peak_mm": 49.93,
          "mean_yaw_rms_deg": 0.467,
          "mean_end_xy_mm": 12.52,
          "max_wheel_rpm": 958.5,
          "by_preset": {
            "high_speed_oval": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.56,
              "mean_xy_peak_mm": 50.03,
              "mean_yaw_rms_deg": 0.401,
              "mean_end_xy_mm": 12.67,
              "max_wheel_rpm": 946.1
            },
            "high_speed_spin_loop": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 22.03,
              "mean_xy_peak_mm": 48.53,
              "mean_yaw_rms_deg": 0.602,
              "mean_end_xy_mm": 11.45,
              "max_wheel_rpm": 958.5
            },
            "high_speed_s_curve": {
              "runs": 6,
              "failures": 0,
              "mean_xy_rms_mm": 23.13,
              "mean_xy_peak_mm": 51.23,
              "mean_yaw_rms_deg": 0.397,
              "mean_end_xy_mm": 13.43,
              "max_wheel_rpm": 937.1
            }
          },
          "by_speed": {
            "2.04": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 20.0,
              "mean_xy_peak_mm": 43.25,
              "mean_yaw_rms_deg": 0.47,
              "mean_end_xy_mm": 12.25,
              "max_wheel_rpm": 692.6
            },
            "3.06": {
              "runs": 9,
              "failures": 0,
              "mean_xy_rms_mm": 25.15,
              "mean_xy_peak_mm": 56.61,
              "mean_yaw_rms_deg": 0.463,
              "mean_end_xy_mm": 12.78,
              "max_wheel_rpm": 958.5
            }
          }
        },
        "elapsed_s": 107.81,
        "at": "2026-12-12T06:01:21.721151+09:00"
      }
    ]
  },
  "probes": [],
  "reviews": [
    {
      "at": "2026-12-12T00:05:00.361782+09:00",
      "status": "running",
      "runs": 36,
      "delta_runs": 36,
      "summary_updated": 1797001437.5342515,
      "fingerprint": "f640c5bb3bb49d31ad6306d50a6af9f255220614c7a9d7865c187b7587ceddc7",
      "review": "**試行1は暫定ベストです。** Isaac Lab CUDA 18の曲線追従試験で、ベースライン（試行0）に比べて目的関数が **48.6%低下**し、XY追従誤差は全プリセット・両速度条件で改善しました。一方、最大車輪回転数は **982.3 → 1014.2 rpm** に上昇しました。探索は継続中で、完了は2試行・計36ランです。\n\n### 試験条件と比較\n\n各試行は18ラン（3プリセット × 2速度設定 × 各3ラン）。速度設定は **2.04／3.06** で、入力データに速度の単位は記載されていません。両試行とも失敗は0/18です。\n\n| 指標 | ベースライン（試行0） | 試行1 | 変化 |\n|---|---:|---:|---:|\n| 目的関数 | 0.130201 | 0.066870 | −48.6% |\n| 平均XY RMS誤差 [mm] | 65.47 | 35.21 | −46.2% |\n| 平均XYピーク誤差 [mm] | 152.11 | 66.55 | −56.2% |\n| 平均ヨーRMS誤差 [°] | 0.658 | 0.616 | −6.4% |\n| 平均終点XY誤差 [mm] | 16.41 | 10.58 | −35.5% |\n| 最大車輪回転数 [rpm] | 982.3 | 1014.2 | +3.2% |\n\nXY RMS誤差の改善は、速度設定3.06で **73.55 → 38.01 mm**、2.04で **57.39 → 32.41 mm** でした。試行1では、先読み時間を75→60 ms、加速度フィードフォワード係数を15→80 ms、`kp_xy`を2.0→3.9、`kp_yaw`を2.5→3.3、減衰比を0.75→0.55とし、速度ゲインスケジューリングを無効にしています。複数の設定を同時に変えており、どの変更が改善をもたらしたかはまだ切り分けられません。\n\n### 悪化条件\n\n最大車輪回転数の悪化はS字プリセットで顕著で、**901.4 → 1014.2 rpm（+12.5%）**。速度別では2.04で **889.7 → 1014.2 rpm** に上がる一方、3.06では **982.3 → 977.2 rpm** に下がりました。高速側だけを確認すると、この悪化を見落とします。許容回転数と飽和ログがないため、上限超過や飽和の有無は判断できません。\n\n### 次に反証できる仮説\n\n**「加速度フィードフォワードの増加が、追従誤差の改善とS字での回転数上昇の両方に寄与した」**。試行1を対照に、他の設定は固定し、`kv_accel_ff_s`だけを0.080→0.015 sに戻して、同じプリセット・速度・シードで比較します。仮説が正しければ、S字・速度設定2.04で最大回転数が下がり、XY RMSまたはピーク誤差が増えるはずです。回転数だけ下がって追従誤差が再現ばらつきの範囲に収まるなら、少なくとも試行1の他の設定下では、強いフィードフォワードは追従改善に必要ではないと判断できます。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T00:15:00.359469+09:00",
      "status": "running",
      "runs": 144,
      "delta_runs": 108,
      "summary_updated": 1797002098.696901,
      "fingerprint": "bd8e0bdace13e074f3eb53a0a047191b9ebfe1d72b2d9e5e1d18bb178528eeac",
      "review": "**暫定ベストは試行1から試行5に更新されました。** 試行5の目的関数は **0.065815** で、ベースライン比 **49.5%低下**、前回ベストの試行1比では **1.6%低下**です。試行5は平均XY RMS誤差と最大車輪回転数で試行1を上回る一方、平均XYピーク誤差・ヨーRMS誤差・終点XY誤差では試行1の方が良好です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で曲線追従試験を継続中です。完了は **8試行・144ラン、失敗0件**。各試行は18ラン（オーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ラン）です。速度設定の単位は入力に記載されていません。\n\n| 指標 | ベースライン（試行0） | 前回ベスト（試行1） | 暫定ベスト（試行5） | 試行5の対ベースライン変化 |\n|---|---:|---:|---:|---:|\n| 目的関数 | 0.130201 | 0.066870 | **0.065815** | −49.5% |\n| 平均XY RMS誤差 [mm] | 65.47 | 35.21 | **30.87** | −52.8% |\n| 平均XYピーク誤差 [mm] | 152.11 | **66.55** | 72.02 | −52.7% |\n| 平均ヨーRMS誤差 [°] | 0.658 | **0.616** | 0.757 | +15.0% |\n| 平均終点XY誤差 [mm] | 16.41 | **10.58** | 11.91 | −27.4% |\n| 最大車輪回転数 [rpm] | 982.3 | 1014.2 | **963.8** | −1.9% |\n\n試行5の平均XY RMS誤差は、全プリセットおよび両速度設定でベースラインより改善しました。速度別では **2.04で57.39 → 27.36 mm、3.06で73.55 → 34.38 mm** です。試行5の設定は、先読み **95 ms**、加速度フィードフォワード係数 **0 ms**、`kp_xy=3.4`、`kp_yaw=1.5`、減衰比 **0.50**、速度ゲインスケジューリング **有効**です。複数の設定が同時に異なるため、改善要因はまだ切り分けられません。\n\n### 悪化した条件\n\n- **ヨー追従：** ベースライン比でオーバルはわずかに改善しましたが、スピンループは **0.880 → 1.069°**、S字は **0.486 → 0.612°** に悪化しました。\n- **試行1に対するピーク・終点誤差：** 平均XYピーク誤差は **66.55 → 72.02 mm**、平均終点XY誤差は **10.58 → 11.91 mm** に悪化しました。目的関数の差は小さいため、ピーク誤差や姿勢精度を重視するなら試行1も候補です。\n- **別候補の回転数スパイク：** 試行3・7では、S字でそれぞれ **1535.0 rpm**（速度設定3.06）、**1444.1 rpm**（2.04）を記録しました。失敗は記録されていませんが、許容回転数と飽和ログがないため、上限超過や飽和の有無は判断できません。\n\n### 次に反証できる仮説\n\n**「試行5の `kp_yaw` を1.5から2.5に上げれば、XY追従の改善を維持したまま、スピンループのヨー誤差を減らせる」**。試行5を対照に、`kp_yaw` だけを変更し、同じプリセット・速度設定・シードで比較します。主指標はスピンループのヨーRMS（現状 **1.069°**）、副指標は全体のXY RMS・ピーク誤差と最大車輪回転数です。ヨーRMSの低下が再試行のばらつきに収まる、または低下してもXY誤差が再現ばらつきを超えて悪化するなら、仮説は支持されません。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T00:25:00.362299+09:00",
      "status": "running",
      "runs": 234,
      "delta_runs": 90,
      "summary_updated": 1797002644.8287861,
      "fingerprint": "e644ee1c62b7d5e0ba167e952e29666a41a4446fa937f6c3574fcbd7f113c9a6",
      "review": "**暫定ベストは試行5から試行8に更新されました。** 目的関数は **0.050293** で、ベースライン比 **61.4%低下**、前回ベストの試行5比 **23.6%低下**です。試行5より表中の誤差指標はすべて改善しましたが、最大車輪回転数は **963.8 → 1103.0 rpm** に上昇しました。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で曲線追従試験を継続中です。**13試行・234ラン完了、失敗0件**。各試行は18ラン（オーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ラン）です。速度設定と目的関数の単位は入力に記載されていません。\n\n| 指標 | ベースライン（試行0） | 前回ベスト（試行5） | 暫定ベスト（試行8） | 試行8の対ベースライン変化 |\n|---|---:|---:|---:|---:|\n| 目的関数 | 0.130201 | 0.065815 | **0.050293** | −61.4% |\n| 平均XY RMS誤差 [mm] | 65.47 | 30.87 | **23.10** | −64.7% |\n| 平均XYピーク誤差 [mm] | 152.11 | 72.02 | **54.10** | −64.4% |\n| 平均ヨーRMS誤差 [°] | 0.658 | 0.757 | **0.545** | −17.2% |\n| 平均終点XY誤差 [mm] | 16.41 | 11.91 | **11.07** | −32.5% |\n| 最大車輪回転数 [rpm] | 982.3 | 963.8 | 1103.0 | +12.3% |\n\n試行8の平均XY RMS誤差は、全プリセット・両速度設定で試行5より改善しました。速度別では **2.04で27.36 → 20.64 mm、3.06で34.38 → 25.55 mm** です。試行8の設定は、先読み **105 ms**、加速度フィードフォワード係数 **5 ms**、`kp_xy=4.8`、`kp_yaw=3.5`、減衰比 **0.55**、速度ゲインスケジューリング **有効**です。試行5から複数の設定が変わっているため、どの変更が改善に効いたかはまだ切り分けられません。\n\n### 悪化した条件と代替候補\n\n- **最大車輪回転数：** 試行8の **1103.0 rpm** は、速い方の速度設定3.06ではなく、**S字・速度設定2.04** で記録されました。許容回転数や飽和ログがないため、上限超過や飽和の有無は判断できません。\n- **S字のヨー追従：** 試行5の **0.612°** から **0.494°** に改善したものの、ベースラインの **0.486°** よりわずかに悪化しました。この差が再現するかは、集計値だけでは判断できません。\n- **回転数を重視するなら試行12も候補：** 目的関数は **0.055635**（試行8より10.6%高い）ですが、平均XYピーク誤差は **54.08 mm** と試行8の **54.10 mm** とほぼ同じで、最大車輪回転数は **998.3 rpm** に収まりました。\n\n### 次に反証できる仮説\n\n**「試行8の `kp_xy` だけを4.8から4.2に下げると、XY追従の改善をほぼ維持したまま、S字・速度設定2.04の回転数ピークを抑えられる」**。試行8を対照に、同じプリセット・速度設定・シードで両設定を再試験します。判定基準の例は、**S字・2.04の最大車輪回転数が1000 rpm以下、全体の平均XY RMS誤差が25.4 mm以下（試行8比で悪化10%以内）**です。どちらかを満たさない、または回転数の低下が再試験のばらつきと区別できないなら、仮説は支持されません。なお、1000 rpmは比較用の仮基準であり、機器の許容上限ではありません。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T00:35:00.360146+09:00",
      "status": "running",
      "runs": 342,
      "delta_runs": 108,
      "summary_updated": 1797003287.0501735,
      "fingerprint": "83336c4d258c418aa5b05ed6a30cbbe293b1e5c6203c7b77d71822203208c8cf",
      "review": "**暫定ベストは試行8から試行18に更新されました。** 目的関数は **0.048676** で、試行8より **3.2%低く**、ベースラインより **62.6%低い**値です。試行8に比べて平均XYピーク誤差とヨーRMS誤差が改善し、最大車輪回転数も下がりました。一方、平均XY RMS誤差と平均終点XY誤差はわずかに悪化しています。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で曲線追従試験を継続中です。前回の13試行・234ランから、**19試行・342ラン**まで進みました。各試行は、オーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランです。試行18は**失敗0件／18ラン**。速度設定と目的関数の単位は入力に記載されていません。\n\n| 指標 | ベースライン（試行0） | 前回ベスト（試行8） | 現ベスト（試行18） |\n|---|---:|---:|---:|\n| 目的関数 | 0.130201 | 0.050293 | **0.048676** |\n| 平均XY RMS誤差 [mm] | 65.47 | **23.10** | 23.18 |\n| 平均XYピーク誤差 [mm] | 152.11 | 54.10 | **49.64** |\n| 平均ヨーRMS誤差 [°] | 0.658 | 0.545 | **0.486** |\n| 平均終点XY誤差 [mm] | 16.41 | **11.07** | 11.38 |\n| 最大車輪回転数 [rpm] | **982.3** | 1103.0 | 1025.7 |\n\n試行8→18の設定変更は、先読み **105→95 ms**、加速度フィードフォワード係数 **5→25 ms**、`kp_xy` **4.8→4.7**、`kp_yaw` **3.5→4.6**、減衰比 **0.55→0.45** です。速度ゲインスケジューリングは引き続き有効です。複数の設定が同時に変わっているため、今回の改善を特定の変更に帰属させることはできません。\n\n### 悪化した条件と代替候補\n\n- **XY RMSと終点誤差：** 試行8に対し、XY RMSは速度設定2.04で **20.64→20.76 mm**、3.06で **25.55→25.60 mm** と両方で微増し、平均終点XY誤差も **0.31 mm** 増えました。ランごとのばらつきがないため、これらの差が再現するかは不明です。\n- **車輪回転数：** 最大値は試行8より **77.3 rpm低下**しましたが、ベースラインより **43.4 rpm高い**ままです。ピークを記録した条件は、試行8の **S字・2.04** から試行18の **スピンループ・3.06** に変わりました。許容回転数や飽和ログがないため、上限超過や飽和の有無は判断できません。\n- **回転数を重視するなら試行15：** 最大 **940.7 rpm**、平均XYピーク誤差 **50.07 mm** で、ピーク誤差は試行18の **49.64 mm** に近い値です。ただし、目的関数は **0.053089** と試行18より **9.1%高く**、ヨーRMS誤差も **0.623°** と大きくなります。\n\n### 次に反証できる仮説\n\n**「試行18の `kp_yaw` だけを4.6から4.2に下げると、XY追従をほぼ維持しながら、スピンループ・3.06の車輪回転数ピークを抑えられる」**。試行18を対照に、同じプリセット・速度設定・シードで両設定を再試験します。判定基準の例は、**全条件の最大車輪回転数が1000 rpm以下、全体の平均XY RMS誤差が25.50 mm以下（試行18比で悪化10%以内）、平均ヨーRMS誤差が0.55°以下**です。いずれかを満たさない、またはピーク低下が再試験のばらつきと区別できない場合は、仮説を支持しません。1000 rpmは比較用の仮基準であり、機器の許容上限ではありません。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T00:45:00.259959+09:00",
      "status": "running",
      "runs": 432,
      "delta_runs": 90,
      "summary_updated": 1797003821.6783147,
      "fingerprint": "295201aee3af28dce68d579e41b277a017317276ee08e5e29fe3eaf0aa3a022a",
      "review": "**暫定ベストは試行18から試行23に更新されました。** 目的関数は **0.047409** で、試行18より **2.6%低く**、ベースラインより **63.6%低い**値です。平均XY RMS誤差と終点誤差は改善しましたが、試行18に比べて平均XYピーク誤差、平均ヨーRMS誤差、最大車輪回転数は悪化しました。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で曲線追従試験を継続中です。前回の19試行・342ランから、**24試行・432ラン**まで進みました。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランです。下表の3試行はいずれも **失敗0件／18ラン**。速度設定と目的関数の単位は入力に記載されていません。\n\n| 指標 | ベースライン（試行0） | 前回ベスト（試行18） | 暫定ベスト（試行23） |\n|---|---:|---:|---:|\n| 目的関数 | 0.130201 | 0.048676 | **0.047409** |\n| 平均XY RMS誤差 [mm] | 65.47 | 23.18 | **22.05** |\n| 平均XYピーク誤差 [mm] | 152.11 | **49.64** | 51.13 |\n| 平均ヨーRMS誤差 [°] | 0.658 | **0.486** | 0.506 |\n| 平均終点XY誤差 [mm] | 16.41 | 11.38 | **9.87** |\n| 最大車輪回転数 [rpm] | **982.3** | 1025.7 | 1071.4 |\n\n試行18→23では、先読み時間を **95→100 ms**、加速度フィードフォワード係数を **25→5 ms**、`kp_xy` を **4.7→5.0**、`kp_yaw` を **4.6→4.0**、減衰比を **0.45→0.50** に変更しました。速度ゲインスケジューリングは両方で有効です。複数の設定が同時に変わっているため、改善や悪化を個別の設定に帰属させることはできません。\n\n### 悪化した条件\n\n- **XYピーク誤差は両速度設定で増加。** 2.04では **44.27→45.09 mm**、3.06では **55.02→57.18 mm**。プリセット別ではスピンループの増加が最も大きく（**50.12→53.32 mm**）、S字では逆に改善しました（**50.66→49.39 mm**）。\n- **ヨーRMS誤差は全体で0.020°増加。** ラン別のばらつきが示されていないため、この差が再現するかは不明です。\n- **最大車輪回転数は45.7 rpm増加。** 全体の最大値が出た条件は、試行18の **スピンループ・3.06** から試行23の **S字・3.06** に移りました。試行23の **1071.4 rpm** はベースラインより **89.1 rpm高い**値ですが、機器の許容上限や飽和ログがないため、上限超過や飽和とは判断できません。比較用に1000 rpm以下を優先するなら、提示された最近の試行では **試行15（940.7 rpm、目的関数0.053089）** が候補です。\n\n### 次に反証できる仮説\n\n**「試行23の `kv_accel_ff_s` だけを5 msから25 msに戻すと、XY追従の改善を保ちながら、S字・3.06の回転数ピークを抑えられる」**。試行23の設定を対照として、同じプリセット・速度設定・シードで両設定を再試験します。\n\n判定基準の例は、**S字・3.06で対照より回転数ピークが低下し、全条件の最大車輪回転数が1050 rpm以下、全体の平均XY RMS誤差が23.18 mm以下（試行18と同等以上）**になることです。いずれかを満たさない、またはピーク低下が再試験のばらつきと区別できない場合は、仮説を支持しません。1050 rpmは比較用の仮基準であり、機器の許容上限ではありません。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T00:55:00.366659+09:00",
      "status": "running",
      "runs": 540,
      "delta_runs": 108,
      "summary_updated": 1797004458.6391816,
      "fingerprint": "a5d90d77f9d267cf96c7f07aff7897b9ed8dadd656fc15e3b1bb202d0ed0044a",
      "review": "**30試行・540ランを完了し、試験は継続中です。暫定ベストは試行23（目的関数 0.047409）のままです。** 前回から追加された6試行のうち、目的関数が最も低かったのは試行25（0.049878）ですが、最大車輪回転数は試行23より304.2 rpm高くなりました。比較用に**1000 rpm以下**を条件とするなら、今回の追加試行では**試行29**が最良です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランです。下表の各試行は失敗0件でした。速度設定と目的関数の単位は入力に記載されていません。\n\n| 試行 | 目的関数（低いほど良い） | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **23（暫定ベスト）** | **0.047409** | **22.05** | **51.13** | **0.506** | 9.87 | 1071.4 |\n| 24 | 0.058966 | 28.67 | 61.90 | 0.519 | 12.07 | 1097.4 |\n| 25 | 0.049878 | 22.86 | 56.00 | 0.596 | 8.87 | 1375.6 |\n| 26 | 0.057160 | 27.72 | 68.06 | 0.530 | **5.93** | 1016.5 |\n| 27 | 0.054678 | 27.06 | 54.46 | 0.506 | 12.06 | **967.9** |\n| 28 | 0.058857 | 28.29 | 68.59 | 0.589 | 7.22 | 990.6 |\n| **29（追加試行の1000 rpm以下で最良）** | **0.052452** | 24.48 | 59.15 | 0.507 | 9.47 | 977.8 |\n\n### 悪化が目立った条件\n\n- **試行25：オーバル・速度設定2.04で1375.6 rpm。** 目的関数は試行23より5.2%高いにとどまりますが、回転数ピークは低い方の速度設定で発生しました。機器の許容上限や飽和ログがないため、上限超過や飽和とは判断できません。\n- **試行29：回転数は抑えられた一方、速度設定3.06でXYピーク誤差が悪化。** 試行23より最大車輪回転数が93.6 rpm低く、終点誤差も0.40 mm小さい一方、目的関数は10.6%高くなりました。平均XYピーク誤差の増加は、2.04では2.54 mm（45.09→47.63 mm）、3.06では13.50 mm（57.18→70.68 mm）でした。\n\n### 次に反証できる仮説\n\n**試行29の先読み時間 `lead_time_s` だけを75→90 msに延ばすと、最大車輪回転数を1000 rpm以下に保ちながら、速度設定3.06の平均XYピーク誤差を下げられる。** 試行23と29では先読み時間以外に `kp_xy` と加速度フィードフォワード係数も異なるため、既存結果だけでは先読み時間の効果を切り分けられません。\n\n試行29の75 ms設定を対照に、同じプリセット・速度設定・シードで90 ms設定とペア比較します。判定基準の例は、**3.06での平均XYピーク誤差が対照より5 mm以上低下、全体の平均XY RMS誤差が対照以下、全条件の最大車輪回転数が1000 rpm以下、失敗0件**です。いずれかを満たさないか、ピーク誤差の改善が再試験のばらつきと区別できなければ、仮説は支持されません。1000 rpmは比較用の仮基準であり、機器の許容上限ではありません。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T01:05:00.368848+09:00",
      "status": "running",
      "runs": 630,
      "delta_runs": 90,
      "summary_updated": 1797004997.2127118,
      "fingerprint": "9ec32cbb6ebca5a4e55ecfec6b21b50a5836eaefb6cf26b9edd826c657aa9727",
      "review": "**35試行・630ランを完了し、試験は継続中です。暫定ベストは試行23から試行31に更新されました。** 目的関数は **0.047409 → 0.047172（0.50%改善）** と僅差ですが、平均XYピーク誤差は **51.13 → 46.01 mm**、最大車輪回転数は **1071.4 → 966.2 rpm** に低下しました。試行31は、比較用の仮基準である **1000 rpm以下**も満たしています。\n\n### 試験条件と新規結果\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、表の各試行は失敗0件でした。速度設定と目的関数の単位は入力に記載されていません。1000 rpmは機器の許容上限ではありません。\n\n| 試行 | 目的関数（低いほど良い） | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| 23（前回ベスト） | 0.047409 | 22.05 | 51.13 | 0.506 | 9.87 | 1071.4 |\n| 30 | 0.056280 | 26.03 | 62.19 | 0.542 | 11.55 | 1019.6 |\n| **31（暫定ベスト）** | **0.047172** | **22.58** | **46.01** | **0.509** | **11.90** | **966.2** |\n| 32 | 0.049466 | 24.37 | 46.17 | 0.582 | 12.05 | 996.8 |\n| 33 | 0.052467 | 25.14 | 52.38 | 0.546 | 12.52 | 975.2 |\n| 34 | 0.055837 | 27.46 | 54.10 | 0.642 | 12.46 | 981.8 |\n\n### 悪化が目立った条件\n\n- **試行31はピーク誤差を抑えた一方、終点精度は試行23より悪化。** 平均終点XY誤差は2.03 mm、平均XY RMS誤差は0.53 mm増えました。目的関数の差は小さく、ランごとのばらつきが示されていないため、順位の再現性はまだ判断できません。\n- **試行31でも、速度設定3.06とスピンループに改善余地があります。** 平均XYピーク誤差は3.06で50.16 mm、2.04で41.85 mmでした。プリセット別では、スピンループの平均ヨーRMSが0.720°で、オーバルの0.412°、S字の0.395°より大きくなりました。\n- **新規試行では、試行30のオーバルで1019.6 rpm**と仮基準を超えました。試行34では**スピンループの平均ヨーRMSが0.955°**で、試行31の同条件より0.235°悪化しました。\n\n### 次に反証できる仮説\n\n**試行31の先読み時間 `lead_time_s` だけを105 msから95 msに短縮すると、速度設定3.06でのピーク誤差と最大車輪回転数をほぼ維持しながら、終点誤差を減らせる。** 新規試行では複数のパラメータが同時に変わっており、前回提案した試行29の75→90 msの単独比較も未検証です。\n\n試行31の105 ms設定を対照として再実行し、同じプリセット・速度設定・シードで95 ms設定とペア比較します。判定基準は、**平均終点XY誤差が対照より1 mm以上減少、3.06での平均XYピーク誤差の増加が2 mm以内、最大車輪回転数が1000 rpm以下、失敗0件**です。いずれかを満たさなければ仮説は支持されません。基準を満たしても、終点誤差の改善が再試験のばらつきと区別できなければ、結論は保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T01:15:00.358294+09:00",
      "status": "running",
      "runs": 738,
      "delta_runs": 108,
      "summary_updated": 1797005639.5148406,
      "fingerprint": "ed7e7cc0efbf0a1325932fa72b4655263b4283d44d9c4c6e877b75c1f3368bb1",
      "review": "**41試行・738ランを完了し、試験は継続中です。追加の6試行（35〜40）で暫定ベストは更新されず、試行31が目的関数0.047172で首位です。** 追加分で最も近かった試行40は0.048243（試行31より2.27%高い）で、平均ヨー誤差は改善したものの、平均XYピーク誤差と最大車輪回転数は増えました。\n\n### 試験条件と新規結果\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、表に示す試行はいずれも失敗0件でした。速度設定と目的関数の単位は入力に記載されていません。1000 rpmは比較用の仮基準で、機器の許容上限ではありません。\n\n| 試行 | 目的関数（低いほど良い） | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **31（暫定ベスト）** | **0.047172** | 22.58 | 46.01 | 0.509 | 11.90 | 966.2 |\n| 35 | 0.052112 | 25.66 | 48.23 | 0.610 | 13.04 | 951.9 |\n| 36 | 0.048509 | 22.73 | 50.94 | 0.491 | 10.99 | 1040.6 |\n| 37 | 0.049011 | 22.91 | 53.59 | 0.455 | 10.14 | 979.1 |\n| 38 | 0.049096 | 22.50 | 52.85 | 0.479 | 11.40 | 1156.7 |\n| 39 | 0.058123 | 28.33 | 60.70 | 0.512 | 11.98 | 964.4 |\n| 40 | 0.048243 | 22.76 | 49.30 | 0.489 | 11.56 | 1016.5 |\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、追加6試行すべてで平均XYピーク誤差が試行31の50.16 mmを上回りました。** 試行37は全体の平均終点XY誤差を1.76 mm、平均ヨーRMSを0.054°改善し、1000 rpm以下にも収まりましたが、3.06での平均XYピークは60.78 mm（+10.62 mm）でした。\n- **最大車輪回転数は3試行で1000 rpmを超えました。** 試行36と38ではスピンループでそれぞれ1040.6、1156.7 rpm、試行40ではオーバルで1016.5 rpmを記録しました。特に試行38は、平均XY RMSが試行31よりわずかに小さい一方、最大回転数は190.5 rpm高く、RMSだけでは見えない悪化がありました。\n\n### 次に反証できる仮説\n\n**試行31の先読み時間 `lead_time_s` だけを105 msから95 msに短縮すると、速度設定3.06でのピーク誤差と最大車輪回転数を抑えつつ、終点誤差を減らせる。** 試行37では90 msで終点誤差が減りましたが、ゲインや加速度フィードフォワードも同時に変わっているため、先読み時間単独の効果は未検証です。\n\n105 msの対照と95 msの候補を、同じプリセット・速度設定・シードでペア比較します。支持条件は、**平均終点XY誤差が対照より1 mm以上減少、3.06での平均XYピーク誤差の増加が2 mm以内、最大車輪回転数が1000 rpm以下、失敗0件**のすべてを満たすことです。一つでも外れれば仮説は支持されず、基準を満たしても改善が再試験のばらつきと区別できなければ結論は保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T01:25:00.365595+09:00",
      "status": "running",
      "runs": 846,
      "delta_runs": 108,
      "summary_updated": 1797006280.856736,
      "fingerprint": "8970d14ac1924058e611e2b1d9fe4a3ebfc999a298e31aaba8f37ff886bca720",
      "review": "**47試行・846ランを完了し、試験は継続中です。追加の6試行（41〜46）で暫定首位は更新されず、試行31が目的関数0.047172で首位です。** 試行45は0.047196で、差はわずか0.000024（約0.051%）でした。試行45は平均終点XY誤差で優れましたが、試行31は速度設定3.06での平均XYピーク誤差と最大車輪回転数を低く抑えました。\n\n### 試験条件と新規結果\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、表の試行はいずれも失敗0件でした。速度設定と目的関数の単位は入力に記載されていません。1000 rpmは比較用の仮基準で、機器の許容上限ではありません。\n\n| 試行 | 目的関数（低いほど良い） | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **31（暫定首位）** | **0.047172** | 22.58 | 46.01 | 0.509 | 11.90 | 966.2 |\n| 41 | 0.051023 | 23.77 | 54.35 | 0.493 | 11.54 | 1009.2 |\n| 42 | 0.050179 | 23.11 | 56.46 | 0.500 | 9.61 | 974.8 |\n| 43 | 0.048700 | 23.39 | 48.70 | 0.513 | 11.39 | 1335.0 |\n| 44 | 0.068881 | 33.43 | 78.90 | 0.499 | 10.68 | 993.5 |\n| **45（追加分の最良）** | **0.047196** | 22.21 | 50.94 | 0.497 | 9.35 | 1026.6 |\n| 46 | 0.053705 | 24.89 | 61.21 | 0.485 | 9.93 | 992.6 |\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、追加6試行すべてで平均XYピーク誤差が試行31の50.16 mmを上回りました。** 試行45は全体の平均終点XY誤差を2.55 mm減らし、3.06での平均XY RMSも試行31とほぼ同じでした（24.80対24.81 mm）。一方、同じ速度設定での平均XYピークは60.29 mm（+10.13 mm）でした。追加分で最も悪かった試行44は90.79 mmでした。\n- **最大車輪回転数は試行41・43・45で1000 rpmを超えました。** 試行41はオーバルで1009.2 rpm、試行43と45は速度設定2.04のスピンループでそれぞれ1335.0 rpm、1026.6 rpmを記録しました。回転数の突出を見逃さないため、再試験には速度設定2.04も残します。\n\n### 次に反証できる仮説\n\n**試行45の先読み時間 `lead_time_s` だけを80 msから105 msへ延ばすと、終点誤差の利点をほぼ保ちながら、3.06でのピーク誤差と最大車輪回転数を抑えられる。** 試行31と45ではヨーゲインと減衰比も異なるため、今回の結果だけでは先読み時間の効果を切り分けられません。\n\n80 msの対照と105 msの候補を同じプリセット・速度設定・シードでペア比較します。支持条件は、**3.06での平均XYピークが対照より5 mm以上減少、全体の平均終点XY誤差の増加が1 mm以内、最大車輪回転数が1000 rpm以下、失敗0件**のすべてです。一つでも満たさなければ仮説は支持されず、基準を満たしても改善が再試験のばらつきと区別できなければ結論は保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T01:35:00.361668+09:00",
      "status": "running",
      "runs": 936,
      "delta_runs": 90,
      "summary_updated": 1797006816.228275,
      "fingerprint": "b2759099a26027b4076d7a60bb82df36235ca9040308aa945055ae3af9fb5934",
      "review": "**52試行・936ランを完了し、試験は継続中です。追加の5試行（47〜51）で、試行50が暫定首位を更新しました。** 目的関数は前回首位の試行31より **0.000338低下（0.72%改善）** し、ベースライン比では64.0%改善しました。ただし、試行31に対しては平均XYピーク誤差、終点誤差、最大車輪回転数がわずかに悪化しており、全指標での改善ではありません。\n\n### 試験条件と結果\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、表の試行はいずれも失敗0件でした。速度設定と目的関数の単位は入力に記載されていません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| 31（前回首位） | 0.047172 | 22.58 | 46.01 | 0.509 | 11.90 | 966.2 |\n| 47 | 0.048973 | 22.72 | 50.41 | 0.587 | 11.35 | 973.2 |\n| 48 | 0.058271 | 27.45 | 64.03 | 0.503 | 11.79 | 1011.3 |\n| 49 | 0.048036 | 22.57 | 49.27 | 0.568 | 10.77 | 970.6 |\n| **50（暫定首位）** | **0.046834** | **22.21** | **46.38** | **0.475** | **12.04** | **967.1** |\n| 51 | 0.048240 | 22.33 | 50.73 | 0.453 | 11.78 | 985.7 |\n\n試行50の設定は、先読み100 ms、加速度フィードフォワード係数 `kv_accel_ff_s` が30 ms、`kp_xy` と `kp_yaw` がともに5.0、減衰比0.50、速度ゲインスケジュール有効です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の平均XYピーク誤差は、追加5試行すべてで試行31の50.16 mmを上回りました。** 試行50は50.36 mm（+0.20 mm）とほぼ同等で、同じ速度での平均XY RMSは24.81から24.41 mmに改善しました。一方、試行48の平均XYピークは75.25 mm（+25.09 mm）でした。\n- **試行48は速度設定3.06のスピンループで1011.3 rpm**を記録し、追加5試行で唯一、比較用の仮基準である1000 rpmを超えました。1000 rpmは機器の許容上限ではありません。前回は速度設定2.04でも突出があったため、再試験には両速度を残します。\n\n### 次に反証できる仮説\n\n**試行45の先読み時間だけを80 msから105 msに延ばすと、終点精度をほぼ維持しながら、速度設定3.06でのピーク誤差と最大車輪回転数を下げられる。** 試行50は試行45よりピーク誤差と最大回転数が低い一方、平均終点XY誤差は9.35から12.04 mmに増えました。先読み以外の設定も異なるため、今回の首位更新ではこの仮説を検証できていません。\n\n試行45の他の設定を固定し、同じプリセット・速度・シードで80 msと105 msをペア比較します。支持条件は、**3.06での平均XYピークが80 ms対照より5 mm以上減少、全体の平均終点XY誤差の増加が1 mm以内、最大車輪回転数が1000 rpm以下、失敗0件**のすべてです。一つでも満たさなければ仮説は支持されず、基準を満たしても改善が再試験のばらつきと区別できなければ結論は保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T01:45:00.372237+09:00",
      "status": "running",
      "runs": 1044,
      "delta_runs": 108,
      "summary_updated": 1797007466.6300304,
      "fingerprint": "82e9079d2eed94648f881fb05d1991c69dab4e3c8ee4e65f77b645e565074300",
      "review": "**58試行・1,044ランを完了し、試験は継続中です。追加の6試行（52〜57）で首位更新はなく、試行50が目的関数0.046834で暫定首位を維持しました。** 追加試行で最良の試行52は0.047991で、試行50より2.47%高い値でした。ただし、全体の平均XYピーク誤差では試行52が46.20 mmと、試行50の46.38 mmをわずかに下回りました。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、下表の試行はいずれも失敗0件でした。速度設定と目的関数の単位は入力に記載されていません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **50（暫定首位）** | **0.046834** | **22.21** | 46.38 | 0.475 | 12.04 | 967.1 |\n| 52 | 0.047991 | 22.94 | 46.20 | 0.536 | 12.40 | 967.5 |\n| 53 | 0.054584 | 25.11 | 59.59 | 0.510 | 12.14 | 977.0 |\n| 54 | 0.050191 | 24.60 | 48.21 | 0.534 | 12.10 | 967.3 |\n| 55 | 0.057085 | 26.54 | 64.09 | 0.467 | 11.56 | 1116.6 |\n| 56 | 0.049860 | 24.06 | 48.35 | 0.491 | 12.84 | 1104.9 |\n| 57 | 0.058422 | 28.51 | 60.30 | 0.534 | 12.27 | 1007.7 |\n\n試行50はベースライン比で目的関数を64.0%、平均XY RMSを66.1%低減しています。設定は先読み100 ms、`kv_accel_ff_s` 30 ms、`kp_xy`／`kp_yaw` ともに5.0、減衰比0.50、速度ゲインスケジュール有効です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、追加6試行すべてで平均XYピーク誤差が試行50の50.36 mmを上回りました。** 試行52は2.04で40.33 mm（試行50比 −2.07 mm）に改善した一方、3.06では52.07 mm（+1.71 mm）に悪化しました。全体平均だけでは、この速度による違いが見えません。\n- **比較用の仮基準1000 rpmを3試行が超えました。** 試行55は速度設定2.04のS字で1116.6 rpm、試行56は3.06のオーバルで1104.9 rpm、試行57は3.06のスピンループで1007.7 rpmでした。1000 rpmは機器の許容上限ではありませんが、回転数の突出は両速度で起きており、再試験には両方を残すべきです。\n\n### 次に反証できる仮説\n\n**試行45の他の設定を固定し、先読みだけを80 msから105 msに延ばすと、終点精度をほぼ維持しながら、速度設定3.06でのピーク誤差と最大車輪回転数を下げられる。** 今回の追加試行は複数の設定が異なるため、この仮説は未検証です。\n\n同じプリセット・速度・シードで80 msと105 msをペア比較します。支持条件は、**3.06での平均XYピーク誤差が5 mm以上減少、全体の平均終点XY誤差の増加が1 mm以内、最大車輪回転数が80 ms対照より低く、かつ1000 rpm以下、失敗0件**のすべてです。一つでも満たさなければ仮説は支持されず、満たしても差が再試験のばらつきと区別できなければ判定を保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T01:55:00.360830+09:00",
      "status": "running",
      "runs": 1134,
      "delta_runs": 90,
      "summary_updated": 1797008007.322061,
      "fingerprint": "b2b3aeaf088e0fa1c745b6605628f747017adc2e1c49c41f0db4ed1497d47153",
      "review": "**63試行・1,134ランを完了し、試験は継続中です。前回から追加された5試行（58〜62）で首位更新はなく、試行50が目的関数0.046834で暫定首位を維持しました。** 追加分の最良は試行61の0.047887で、試行50より2.25%高い値です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、表中の試行はいずれも失敗0件でした。速度設定と目的関数の単位はログに記載されていません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **50（暫定首位）** | **0.046834** | 22.21 | 46.38 | 0.475 | 12.04 | 967.1 |\n| 58 | 0.051127 | 23.53 | 55.05 | 0.500 | 11.66 | 958.7 |\n| 59 | 0.047894 | 23.03 | **46.13** | 0.524 | 12.21 | 1077.4 |\n| 60 | 0.050435 | 24.27 | 48.23 | 0.557 | 13.01 | 981.2 |\n| 61 | 0.047887 | **22.03** | 51.03 | 0.493 | **11.06** | 1053.2 |\n| 62 | 0.049536 | 23.10 | 49.95 | 0.604 | 11.87 | 1491.0 |\n\n試行50はベースライン比で目的関数を64.0%、平均XY RMSを66.1%低減しています。設定は先読み100 ms、`kv_accel_ff_s` 30 ms、`kp_xy`／`kp_yaw` ともに5.0、減衰比0.50、速度ゲインスケジュール有効です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、追加5試行すべてで平均XYピークが試行50の50.36 mmを上回りました。** 試行59は全体平均では46.13 mmと試行50を0.25 mm下回りましたが、3.06では50.68 mmと0.32 mm上回りました。試行61も全体の平均XY RMSと終点誤差は改善した一方、3.06の平均XYピークは58.16 mm（+7.80 mm）でした。\n- **比較用の仮基準1000 rpmを追加5試行中3試行が超えました。** 試行59は速度設定2.04のS字で1077.4 rpm、試行61と62は3.06のスピンループでそれぞれ1053.2 rpm、1491.0 rpmでした。失敗0件でも回転数の突出は起きており、1000 rpmは機器の許容上限を示すものではありません。\n\n### 次に反証できる仮説\n\n**試行61の先読みだけを80 msから100 msに延ばすと、終点精度をほぼ維持しながら、速度設定3.06での平均XYピークと最大車輪回転数を下げられる。** 試行50と61では先読み以外の設定も異なるため、現時点では先読みの効果を切り分けられません。前回の試行45を基準とした80→105 msの仮説も未検証です。\n\n試行61の他の設定を固定し、同じプリセット・速度・シードで80 msと100 msを比較します。支持条件は、**3.06の平均XYピークが5 mm以上減少、全体の平均終点XY誤差の増加が1 mm以内、全18ランでの最大車輪回転数が80 ms対照より低く、かつ1000 rpm以下、失敗0件**のすべてです。一つでも満たさなければ支持せず、差が再試験のばらつきと区別できなければ判定を保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T02:05:00.365886+09:00",
      "status": "running",
      "runs": 1242,
      "delta_runs": 108,
      "summary_updated": 1797008657.6302512,
      "fingerprint": "9ebb7dc0fdce67a7788df4be10f0694817db0e3a4753b911bc697f8b1be2ad80",
      "review": "**69試行・1,242ランを完了し、試験は継続中です。前回から追加された6試行（63〜68）では首位更新はなく、試行50が目的関数0.046834で暫定首位を維持しました。** 追加分の最良は試行65の0.049199で、試行50より5.05%高い値です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、表中の試行はすべて失敗0件でした。速度設定と目的関数の単位はログに記載されていません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **50（暫定首位）** | **0.046834** | **22.21** | **46.38** | 0.475 | 12.04 | **967.1** |\n| 63 | 0.049270 | 23.02 | 56.69 | **0.445** | **8.36** | 1020.1 |\n| 64 | 0.052008 | 25.16 | 52.45 | 0.477 | 12.22 | 980.6 |\n| 65（追加分の最良） | 0.049199 | 22.48 | 53.05 | 0.517 | 11.14 | 1165.4 |\n| 66 | 0.053858 | 26.07 | 54.48 | 0.478 | 12.65 | 970.8 |\n| 67 | 0.049290 | 23.70 | 47.84 | 0.528 | 12.41 | 1182.9 |\n| 68 | 0.054972 | 26.84 | 55.31 | 0.537 | 12.17 | 968.7 |\n\n試行50はベースライン比で目的関数を64.0%、平均XY RMSを66.1%低減しています。設定は先読み100 ms、`kv_accel_ff_s` 30 ms、`kp_xy`／`kp_yaw` ともに5.0、減衰比0.50、速度ゲインスケジュール有効です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、追加6試行すべてで平均XYピークが悪化しました。** 試行50の50.36 mmに対し、追加分は52.70〜66.78 mm（+2.34〜16.42 mm）でした。試行63は平均終点XY誤差を12.04→8.36 mm、平均ヨーRMSを0.475→0.445°に改善した一方、3.06での平均XYピークは66.78 mmと追加分で最大でした。\n- **比較用の仮基準1000 rpmを試行63・65・67が超えました。** 特に試行65と67は、いずれも速度設定3.06のオーバルで、それぞれ1165.4 rpm、1182.9 rpmを記録しました。1000 rpmは比較の目安であり、機器の許容上限ではありません。\n\n### 次に反証できる仮説\n\n**試行61の先読みだけを80 msから100 msに延ばすと、終点精度をほぼ維持しながら、速度設定3.06での平均XYピークと最大車輪回転数を下げられる。** 今回の追加試行には、この一因子比較に該当するものがなく、仮説は未検証です。試行63も先読み以外の設定が異なるため、終点誤差の改善を先読みだけに帰すことはできません。\n\n試行61の他の設定を固定し、同じプリセット・速度・シードで80 msと100 msを再比較します。支持条件は、**3.06での平均XYピークが5 mm以上減少、全体の平均終点XY誤差の増加が1 mm以内、全18ランでの最大車輪回転数が80 ms対照より低く、かつ1000 rpm以下、失敗0件**のすべてです。再試験のばらつきと差を区別できなければ、判定は保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T02:15:00.363782+09:00",
      "status": "running",
      "runs": 1332,
      "delta_runs": 90,
      "summary_updated": 1797009199.9459007,
      "fingerprint": "877961f761ba0925920833911d731bd8b7d2c98dca04658a94f8ea7f5c2ebf1a",
      "review": "**74試行・1,332ランを完了し、試験は継続中です。追加5試行（69〜73）で首位更新はなく、試行50が目的関数0.046834で暫定首位です。** 追加分の最良は試行72の0.047518で、試行50より1.46%高い値でした。\n\n### 試験条件と結果\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、表中の試行はすべて失敗0件でした。速度設定と目的関数の単位はログに記載されていません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **50（暫定首位）** | **0.046834** | 22.21 | **46.38** | **0.475** | 12.04 | **967.1** |\n| 69 | 0.049561 | 23.16 | 52.30 | 0.534 | 10.86 | 1015.7 |\n| 70 | 0.053872 | 26.84 | 52.09 | 0.524 | 12.36 | 971.0 |\n| 71 | 0.054263 | 26.33 | 55.26 | 0.524 | 11.94 | 1022.7 |\n| **72（追加分の最良）** | **0.047518** | **22.07** | 49.19 | 0.506 | 11.39 | 975.5 |\n| 73 | 0.049655 | 23.77 | 49.21 | 0.486 | 12.47 | 1207.5 |\n\n試行72は試行50より平均XY RMSが0.14 mm、平均終点XY誤差が0.65 mm小さい一方、平均XYピークは2.81 mm、平均ヨーRMSは0.031°大きく、目的関数では及びませんでした。試行50はベースライン比で目的関数を64.0%、平均XY RMSを66.1%低減しています。\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、追加5試行すべてで平均XYピークが悪化しました。** 試行50の50.36 mmに対し、追加分は55.47〜63.06 mm（+5.11〜12.70 mm）でした。全体の平均XY RMSがわずかに改善した試行72でも、3.06での平均XYピークは55.47 mmでした。\n- **試行69・71・73は比較用の仮基準1000 rpmを超えました。** 最大は試行73の1207.5 rpmで、速度設定**2.04**のオーバルで発生しました。回転数の確認は3.06だけでは不十分です。1000 rpmは比較の目安であり、機器の許容上限ではありません。\n\n### 次に反証できる仮説\n\n**試行73の減衰比だけを0.60から0.50に下げると、速度設定3.06での平均XYピークと、全18ランでの最大車輪回転数が下がる。** 試行50と73は減衰比だけでなく `kp_yaw`（5.0対4.9）も異なるため、今回の差を減衰比だけに帰すことはできません。\n\n試行73の他の設定を固定し、同じプリセット・速度・シードで減衰比0.60と0.50を再比較します。支持条件は、**3.06での平均XYピークが3 mm以上減少、全18ランの最大車輪回転数が対照より低く1000 rpm以下、平均終点XY誤差の増加が1 mm以内、失敗0件**です。差が再試験のばらつきと区別できなければ判定は保留します。前回の先読み80→100 msの一因子仮説も、今回の追加分では未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T02:25:00.361644+09:00",
      "status": "running",
      "runs": 1440,
      "delta_runs": 108,
      "summary_updated": 1797009848.0096831,
      "fingerprint": "a3eebcd55808849d01b1c1f307dcd4b77b379e6c2e91126ffc752dd9378298fb",
      "review": "**80試行・1,440ランを完了し、試験は継続中です。追加6試行（74〜79）で試行75が暫定首位となり、目的関数は0.045982でした。** 前回首位の試行50より1.82%、ベースラインより64.7%低い値です。ただし、試行74は目的関数で試行75より約1.0%高いだけで、平均XYピークと最大車輪回転数は試行75より低く、回転数を重視する場合の有力候補です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18での曲線追従試験です。各試行はオーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ランの計18ランで、表中はすべて失敗0件でした。速度設定と目的関数の単位はログに記載されていません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| 50（前回首位） | 0.046834 | 22.21 | 46.38 | 0.475 | 12.04 | 967.1 |\n| 74 | 0.046456 | 21.93 | 44.78 | 0.534 | 12.37 | 971.0 |\n| **75（暫定首位）** | **0.045982** | **21.51** | 46.26 | 0.505 | **11.52** | 1053.7 |\n| 76 | 0.047691 | 22.94 | 45.59 | 0.552 | 12.07 | 1419.7 |\n| 77 | 0.047468 | 22.86 | 44.55 | 0.572 | 12.31 | 984.6 |\n| 78 | 0.048859 | 22.64 | 49.84 | 0.524 | 12.32 | 975.4 |\n| 79 | 0.054287 | 25.58 | 56.78 | 0.534 | 12.34 | 983.6 |\n\n試行75の設定は、先読み70 ms、`kv_accel_ff_s` 0.050 s、`kp_xy` 5.0、`kp_yaw` 4.0、減衰比0.55、速度ゲインスケジュール有効です。試行50に対し、平均XY RMSは0.70 mm、平均終点XY誤差は0.52 mm改善しましたが、平均ヨーRMSは0.030°、最大車輪回転数は86.6 rpm増えました。\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、総合首位の試行75でも平均XYピークが悪化しました。** 試行50の50.36 mmに対して試行75は52.64 mm（+2.28 mm）でした。一方、試行74・76・77は49.03〜49.95 mmで、前回首位を下回りました。\n- **最大回転数は速度設定2.04でも跳ねました。** 試行75は3.06のオーバルで1053.7 rpm、試行76は2.04のスピンループで1419.7 rpmを記録しました。追加分で比較用の仮基準1000 rpmを超えたのはこの2試行です。1000 rpmは機器の許容上限ではなく、最大値だけでは高回転がどれだけ続いたかは分かりません。\n\n### 次に反証できる仮説\n\n**試行75の先読みだけを70→80 msに延ばすと、速度設定3.06での平均XYピークと最大車輪回転数が下がり、目的関数の悪化は小幅に収まる。** 試行74はこの方向の結果を示していますが、`kp_yaw` と減衰比も異なるため、先読み単独の効果はまだ分かりません。\n\n試行75のほかの設定を固定し、同じプリセット・速度・シードで70 msと80 msを比較します。支持条件は、**3.06での平均XYピークが2 mm以上低下、全18ランでの最大車輪回転数が1000 rpm以下、目的関数の悪化が2%以内、失敗0件**です。差が再試験のばらつきと区別できなければ判定を保留します。前回提案した試行73の減衰比だけを変える比較も、今回の追加分では未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T02:35:00.260315+09:00",
      "status": "running",
      "runs": 1548,
      "delta_runs": 108,
      "summary_updated": 1797010497.6710603,
      "fingerprint": "d869f0432d25d8e0a5f0e21f9efb845afc4148214fe9a26fe3ece8cd52efe378",
      "review": "**曲線追従試験は86試行・1,548ランを完了し、継続中です。追加6試行（80〜85）では首位の更新はなく、試行75が目的関数0.045982で暫定首位です。** 追加分では試行84が目的関数で最良（首位比+2.64%）、試行83が最大車輪回転数で最小（951.9 rpm）でした。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、オーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ラン、計18ラン／試行です。表中の試行はいずれも失敗0件でした。速度設定と目的関数の単位はログに記載されていません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | **21.51** | 46.26 | **0.505** | **11.52** | 1053.7 |\n| 80 | 0.049292 | 23.53 | 47.46 | 0.588 | 12.41 | 1102.8 |\n| 81 | 0.048290 | 23.04 | 46.90 | 0.564 | 12.03 | 1180.8 |\n| 82 | 0.051342 | 23.90 | 52.76 | 0.599 | 11.95 | 1180.7 |\n| 83 | 0.047253 | 22.23 | **45.48** | 0.565 | 12.56 | **951.9** |\n| 84 | 0.047198 | 22.62 | 46.27 | 0.514 | 11.64 | 995.7 |\n| 85 | 0.048879 | 23.66 | 46.74 | 0.562 | 12.10 | 1065.4 |\n\n試行84は試行75に比べ、平均XY RMSが1.11 mm悪化した一方、最大車輪回転数が58.0 rpm低下し、速度設定3.06での平均XYピークも52.64→50.91 mmに改善しました。試行83は最大回転数を101.8 rpm下げましたが、平均ヨーRMSは0.060°、平均終点XY誤差は1.04 mm悪化しました。回転数と目的関数の両方を重視するなら、前回の試行74（0.046456、971.0 rpm）も比較候補です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の位置追従：** 試行82の平均XYピークは60.17 mmで、試行75より7.53 mm悪化しました。試行82のプリセット別集計では、S字の平均XYピークが57.05 mmと最も大きくなりました（両速度を含む集計）。\n- **速度設定2.04の回転数：** 追加6試行のうち4試行（80・81・82・85）が比較用の仮基準1000 rpmを超え、いずれも最大値は2.04で発生しました。最高は試行81のスピンループで1180.8 rpmです。1000 rpmは機器の許容上限ではなく、最大値だけでは高回転の持続時間は分かりません。\n\n### 次に反証できる仮説\n\n**試行75の先読み時間だけを70→80 msに延ばすと、速度設定3.06での平均XYピークと全体の最大車輪回転数が下がり、目的関数の悪化は2%以内に収まる。** 試行80は先読み80 msですが、加速度フィードフォワード・ヨーゲイン・減衰比も異なるため、この仮説の検証にはなっていません。\n\n試行75の他の設定を固定し、同じプリセット・速度・シードで70 msと80 msを比較します。支持条件は、**3.06での平均XYピークが2 mm以上低下、全18ランの最大回転数が1000 rpm以下、目的関数の悪化が2%以内、失敗0件**です。試行75の今回値を基準にすると、平均XYピークは50.64 mm以下、目的関数は0.046902以下が目安です。差が再試験のばらつきと区別できなければ、判定は保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T02:45:00.362275+09:00",
      "status": "running",
      "runs": 1638,
      "delta_runs": 90,
      "summary_updated": 1797011038.7434924,
      "fingerprint": "7d5d76c9cbec74015abc38a59a4f05ae52cbb8339c98d44ba12dea0c1197cd33",
      "review": "**曲線追従試験は91試行・1,638ランを完了し、継続中です。追加5試行（86〜90）で首位の更新はなく、試行75が目的関数0.045982で暫定首位です。** 追加分で最も近かった試行86は、目的関数が首位比でわずか0.43%悪化した一方、平均ヨーRMS、速度設定3.06での平均XYピーク、最大車輪回転数が改善しました。\n\n### 試験条件と結果\n\nIsaac Lab CUDA 18で、オーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ラン、計18ラン／試行です。表中の試行はすべて失敗0件でした。速度設定と目的関数の単位はログに記載されていません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | **21.51** | 46.26 | 0.505 | 11.52 | 1053.7 |\n| **86（追加分の最良）** | 0.046180 | 21.95 | **45.44** | 0.486 | 11.79 | 1007.8 |\n| 87 | 0.047870 | 21.86 | 50.62 | 0.560 | **10.99** | 1040.0 |\n| 88 | 0.049815 | 24.40 | 46.49 | 0.580 | 12.49 | 1025.3 |\n| 89 | 0.051623 | 25.24 | 49.79 | 0.540 | 12.51 | **937.9** |\n| 90 | 0.050453 | 23.97 | 52.67 | **0.456** | 11.53 | 967.2 |\n\n試行86は試行75に比べ、平均XY RMSが0.44 mm悪化した一方、速度設定3.06での平均XYピークが **52.64→50.40 mm**、全18ランの最大車輪回転数が **1053.7→1007.8 rpm** に低下しました。ただし、比較用の仮基準1000 rpmは7.8 rpm超過しています。1000 rpm以下を選定条件にするなら、前回の試行74（目的関数0.046456、971.0 rpm）も再比較候補です。なお、1000 rpmは機器の許容上限ではありません。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の位置追従：** 試行90は追加分で最も低い平均ヨーRMS（0.456°）を記録しましたが、3.06での平均XYピークは58.35 mmで、試行75より5.71 mm悪化しました。試行87も57.79 mm（+5.15 mm）で、終点誤差の改善は走行中のピーク誤差の改善にはつながっていません。\n- **スピンループのヨー追従：** 試行88の両速度を合わせた平均ヨーRMSは0.884°で、試行75の0.689°より0.195°悪化しました。\n- **低い速度設定でも回転数ピークが発生：** 試行86の最大値1007.8 rpmは速度設定2.04で発生し、3.06での最大値は955.0 rpmでした。最大値だけでは高回転がどれだけ続いたかは分かりません。\n\n### 次に反証できる仮説\n\n**試行75の先読み時間だけを70→80 msに延ばせば、速度設定3.06での平均XYピークが2 mm以上低下し、全18ランの最大車輪回転数が1000 rpm以下になり、目的関数の悪化は2%以内に収まる。**\n\n他の設定を固定し、同じプリセット・速度・シードで70 msと80 msを比較します。試行75の今回値を基準にした判定目安は、**3.06での平均XYピーク50.64 mm以下、最大車輪回転数1000 rpm以下、目的関数0.046902以下、失敗0件**です。試行86はピーク誤差と目的関数の目安を満たしましたが、回転数は未達で、先読み以外の設定も異なるため、この仮説の検証にはなりません。再試験のばらつきで閾値をまたぐ場合は、判定を保留します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T02:55:00.364135+09:00",
      "status": "running",
      "runs": 1746,
      "delta_runs": 108,
      "summary_updated": 1797011682.976305,
      "fingerprint": "57bd35201cc972adbd6956bea566f3b89b2474f9e5c7f232e9f0cf2be5a8d733",
      "review": "**曲線追従試験は97試行・1,746ランを完了し、継続中です。前回レビュー以降の6試行（91〜96）で首位の更新はなく、試行75が目的関数0.045982で暫定首位です。** ただし、最大車輪回転数に比較用の仮基準1000 rpmを置くなら、追加分では**試行91が最有力**です。目的関数は首位比で0.93%悪化にとどまり、最大車輪回転数は1053.7→967.4 rpmに低下しました。\n\n### 試験条件と結果\n\nIsaac Lab CUDA 18で、オーバル・スピンループ・S字の3プリセット × 速度設定2.04／3.06 × 各3ラン、計18ラン／試行です。表中の試行はいずれも失敗0件でした。速度設定と目的関数の単位はログに記載されていません。1000 rpmは比較用の仮基準であり、機器の許容上限ではありません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | **21.51** | 46.26 | 0.505 | 11.52 | 1053.7 |\n| **91（追加分の最良）** | 0.046410 | 22.01 | 46.16 | 0.511 | 11.38 | 967.4 |\n| 92 | 0.046611 | 21.91 | 48.26 | 0.510 | 10.52 | 962.5 |\n| 93 | 0.049102 | 23.16 | 49.55 | 0.522 | 11.98 | 1044.7 |\n| 94 | 0.047253 | 22.23 | **45.48** | 0.565 | 12.56 | **951.9** |\n| 95 | 0.048273 | 22.39 | 52.54 | **0.458** | **10.40** | 1037.3 |\n| 96 | 0.049583 | 23.29 | 50.26 | 0.573 | 11.67 | 1333.6 |\n\n試行91は速度設定3.06での平均XYピークも **52.64→51.32 mm** に改善しました。前回の1000 rpm以下の候補だった試行74（0.046456、971.0 rpm）も両指標でわずかに上回っていますが、目的関数差は0.000046なので、再試験で順位が入れ替わるか確認する価値があります。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の位置追従：** 試行95は追加分で平均ヨーRMSと平均終点XY誤差が最良でしたが、3.06での平均XYピークは **61.86 mm** と、試行75より **9.22 mm悪化**しました。\n- **スピンループのヨー追従：** 試行94は追加分で平均XYピークと最大車輪回転数が最小でしたが、スピンループの平均ヨーRMSは **0.791°** で、試行75より **0.102°悪化**しました。\n- **オーバルの回転数ピーク：** 試行96は失敗0件でも、最大車輪回転数が **1333.6 rpm** に達しました。速度別集計ではこの最大値は低い方の速度設定2.04で記録されており、3.06だけを確認すると見落とします。\n\n### 次に反証できる仮説\n\n**試行75の先読み時間だけを70→80 msに延ばすと、速度設定3.06での平均XYピークが2 mm以上下がり、最大車輪回転数が1000 rpm以下になり、目的関数の悪化は2%以内に収まる。**\n\n他の設定を固定し、同じプリセット・速度・シードで70 msと80 msを比較します。今回の試行75を基準にした判定目安は、**3.06での平均XYピーク50.64 mm以下、全18ランの最大車輪回転数1000 rpm以下、目的関数0.046902以下、失敗0件**です。試行91は回転数と目的関数の目安を満たしましたが、3.06でのピークは目安より0.68 mm高く、先読み以外の設定も異なります。試行96は80 msですが、こちらも他の設定が異なるため、今回の追加分では仮説を採否できません。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T03:05:00.368020+09:00",
      "status": "running",
      "runs": 1836,
      "delta_runs": 90,
      "summary_updated": 1797012221.8139029,
      "fingerprint": "bd2c5bdfaa70d829f0643106ef9cafea3b81be8b51feca5591fba5895e9ea743",
      "review": "**曲線追従試験は102試行・1,836ランを完了し、継続中です。前回レビューからの追加5試行（97〜101）で首位の更新はなく、試行75が目的関数0.045982で暫定首位です。** 追加分の最良は試行99（0.048187、975.6 rpm）でした。比較用の仮基準1000 rpmを下回りましたが、前回候補の試行91（0.046410、967.4 rpm）には目的関数・最大車輪回転数の両方で及びませんでした。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、3プリセット（オーバル・スピンループ・S字）× 速度設定2.04／3.06 × 各3ラン、計18ラン／試行です。表中の試行はすべて失敗0件でした。速度設定と目的関数の単位はログに記載されていません。1000 rpmは比較用の仮基準であり、機器の許容上限ではありません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 0.505 | 11.52 | 1053.7 |\n| 91（前回候補） | 0.046410 | 22.01 | 46.16 | 0.511 | 11.38 | 967.4 |\n| 97 | 0.056357 | 27.60 | 57.10 | 0.518 | 12.36 | 1086.3 |\n| 98 | 0.051186 | 23.63 | 55.73 | 0.524 | 10.87 | 983.6 |\n| **99（追加分の最良）** | **0.048187** | 22.16 | 52.17 | 0.513 | 10.39 | 975.6 |\n| 100 | 0.048996 | 23.15 | 49.86 | 0.506 | 11.72 | 1066.5 |\n| 101 | 0.048561 | 22.92 | 48.08 | 0.539 | 12.25 | 1001.1 |\n\n### 悪化が目立った条件\n\n- **速度設定3.06の位置追従：** 追加5試行すべてで、平均XYピークが試行75の52.64 mmを上回りました。追加分で最も近い試行101でも53.28 mm、試行98では66.67 mm（首位比 **+14.03 mm**）でした。\n- **試行99は終点精度と走行中のピークで明暗：** 平均終点XY誤差は10.39 mmで、試行75より1.13 mm改善しました。一方、速度設定3.06での平均XYピークは59.96 mm（**+7.32 mm**）で、目的関数は**4.80%悪化**しました。\n- **減衰比0.65の試行97は追加分で最も悪化：** 平均XY RMSは27.60 mm、目的関数は0.056357で、ともに追加分で最悪でした。ただし、試行75とは複数の設定が異なるため、減衰比だけが原因とは判断できません。\n\n### 次に反証できる仮説\n\n**試行75の先読み時間だけを70→80 msに延ばせば、速度設定3.06での平均XYピークが2 mm以上下がり、最大車輪回転数が1000 rpm以下になり、目的関数の悪化は2%以内に収まる。**\n\n他の設定を固定し、同じプリセット・速度・シードで70 msと80 msを再比較します。今回の試行75を基準にした判定値は、**3.06での平均XYピーク50.64 mm以下、全18ランの最大車輪回転数1000 rpm以下、目的関数0.046902以下、失敗0件**です。今回の追加5試行には先読み時間だけを変えた対照ペアがないため、この仮説は未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T03:15:00.359773+09:00",
      "status": "running",
      "runs": 1944,
      "delta_runs": 108,
      "summary_updated": 1797012870.7093642,
      "fingerprint": "02ac7dc9a6ecfc36298341334ec7afd5c66d82f9053de9ca70935edadfc2affc",
      "review": "**曲線追従試験は108試行・1,944ランを完了し、継続中です。** 前回からの追加6試行（102〜107）で首位の更新はなく、試行75が目的関数 **0.045982** で暫定首位です。追加分の最良は**試行104（0.046180、首位比+0.43%）**でした。最大車輪回転数は試行75より45.9 rpm低いものの、比較用の仮基準1000 rpmを7.8 rpm上回りました。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、3プリセット（オーバル・スピンループ・S字）× 速度設定2.04／3.06 × 各3ラン、計18ラン／試行です。表中の試行はすべて失敗0件でした。速度設定と目的関数の単位はログに記載されていません。1000 rpmは比較用の仮基準であり、機器の許容上限ではありません。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 0.505 | 11.52 | 1053.7 |\n| 91（前回候補） | 0.046410 | 22.01 | 46.16 | 0.511 | 11.38 | 967.4 |\n| 102 | 0.048268 | 22.50 | 48.61 | 0.521 | 12.31 | 1046.5 |\n| 103 | 0.046905 | 22.69 | 44.72 | 0.522 | 11.90 | 969.2 |\n| **104（追加分の最良）** | **0.046180** | 21.95 | 45.44 | 0.486 | 11.79 | 1007.8 |\n| 105 | 0.052154 | 25.53 | 49.42 | 0.570 | 12.96 | 934.0 |\n| 106 | 0.048472 | 22.78 | 51.58 | 0.460 | 10.67 | 1508.2 |\n| 107 | 0.049733 | 24.05 | 48.00 | 0.491 | 12.86 | 969.6 |\n\n1000 rpm以下を比較条件にするなら、追加分では**試行103**が目的関数で最良です。速度設定3.06での平均XYピークも49.35 mmと、試行75より3.29 mm改善しました。ただし、前回候補の試行91は、目的関数と最大車輪回転数の両方でなお試行103を上回ります。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の位置追従：** 追加6試行すべてで平均XY RMSが試行75の23.84 mmを上回りました。一方、平均XYピークは試行103・104で改善しており、ピークの低下がRMSの改善にはつながっていません。\n- **試行106の車輪回転数：** 最大1508.2 rpmは速度設定2.04のオーバルで記録され、試行75の全体最大値を454.5 rpm上回りました。失敗0件でも見逃せない差です。該当ランの時系列で、単発のスパイクか持続的な高回転かを確認する価値があります。\n- **試行105の追従精度：** 最大回転数は追加分で最も低い934.0 rpmでしたが、目的関数は追加分で最も悪く、首位比+13.42%でした。先読み時間は125 msでしたが、他の設定も異なるため、先読み時間だけが原因とは判断できません。\n\n### 次に反証できる仮説\n\n**試行104の先読み時間だけを100→110 msに延ばすと、速度設定3.06での平均XYピークを50.40 mm以下に保ちつつ、最大車輪回転数を1000 rpm以下に下げられる。** 目的関数の悪化は試行104比で1%以内（**0.046642以下**）、失敗は0件を合格条件とします。\n\n他の設定を試行104に固定し、同じプリセット・速度・シードで100 msと110 msを対比較します。試行103は110 msで49.35 mm・969.2 rpmを記録しましたが、加速度フィードフォワード、ヨーゲイン、減衰比も試行104と異なるため、先読み時間単独の効果は未検証です。前回の「試行75の70→80 ms」仮説についても、今回の追加分には直接の対照試験がありません。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T03:25:00.361301+09:00",
      "status": "running",
      "runs": 2034,
      "delta_runs": 90,
      "summary_updated": 1797013410.812654,
      "fingerprint": "36c78823b7ea95f6984c29aec9f3a5e8efec9fccbaaf3075bb6b3cdef21fc16c",
      "review": "**曲線追従試験は113試行・2,034ランを完了し、継続中です。** 前回からの追加5試行（108〜112）で首位の更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加分の最良は**試行112（0.046638、首位比+1.43%）**でした。試行112は目的関数ではわずかに劣りますが、最大車輪回転数を試行75より93.3 rpm抑え、平均XYピーク誤差も2.01 mm改善しました。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、3プリセット（高速オーバル・高速スピンループ・高速S字）× 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。表中の試行はすべて失敗0件です。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準であり、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 0.505 | 11.52 | 1053.7 |\n| 91（前回候補） | 0.046410 | 22.01 | 46.16 | 0.511 | 11.38 | 967.4 |\n| 104（前回追加分の最良） | 0.046180 | 21.95 | 45.44 | 0.486 | 11.79 | 1007.8 |\n| 108 | 0.053085 | 25.49 | 53.41 | 0.539 | 12.41 | 994.2 |\n| 109 | 0.048578 | 23.64 | 46.22 | 0.583 | 11.70 | 1013.8 |\n| 110 | 0.050504 | 23.58 | 54.43 | 0.487 | 10.88 | 994.8 |\n| 111 | 0.049159 | 22.72 | 53.01 | 0.542 | 10.36 | 1011.0 |\n| **112（今回追加分の最良）** | **0.046638** | 21.98 | 44.25 | 0.570 | 12.64 | 960.4 |\n\n1000 rpm以下を比較条件にすると、今回の追加分では試行112が最良です。前回候補の試行91と比べると、目的関数は0.49%高い一方、最大車輪回転数は7.0 rpm低く、平均XYピークも1.91 mm小さくなりました。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の位置追従：** 追加5試行すべてで平均XY RMSが試行75の23.84 mmを上回りました。試行112は24.10 mmまで迫り、同条件の平均XYピークは52.64→48.26 mmに改善しています。ピーク誤差は抑えられましたが、RMSでは首位を更新していません。\n- **試行108の高速S字：** 平均XYピークは64.11 mmで、試行75の44.68 mmより19.43 mm悪化しました。試行108の目的関数も追加分で最も悪い0.053085でした。\n- **試行112のヨー・終点精度：** 試行75に対し、平均ヨーRMSは0.505→0.570°、平均終点XY誤差は11.52→12.64 mmに悪化しました。低回転と小さいピーク誤差を維持しながら、まずヨー誤差を詰める余地があります。\n\n### 次に反証できる仮説\n\n**試行112のヨーゲイン `kp_yaw` だけを3.6→4.0に上げると、低回転とピーク誤差の利点を維持しながら、平均ヨーRMSを0.570°から0.530°以下に下げられる。**\n\n先読み80 ms、加速度フィードフォワード係数0.055 s、`kp_xy=5.0`、減衰比0.50、速度ゲインスケジュール有効を固定し、同じプリセット・速度・シードで3.6と4.0を対比較します。合格条件は、**平均ヨーRMS ≤0.530°、最大車輪回転数 ≤1000 rpm、速度設定3.06での平均XYピーク ≤50.0 mm、目的関数 ≤0.046638、失敗0件**です。今回の追加分にはこの一変数比較も、前回提案した試行104の先読み100→110 msの一変数比較もなく、どちらの仮説も未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T03:35:00.250694+09:00",
      "status": "running",
      "runs": 2142,
      "delta_runs": 108,
      "summary_updated": 1797014056.8561594,
      "fingerprint": "ef2b870faf3b8588900bca1e57b6c6ccdb8974e589f9354e1c6fdc4d2df8cd1f",
      "review": "**曲線追従試験は119試行・2,142ランを完了し、継続中です。** 前回からの追加6試行（113〜118）で首位の更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加分で最良の試行116は0.047083（首位比+2.39%）でしたが、最大車輪回転数は1273.2 rpmと、首位より219.5 rpm高くなりました。回転数を重視するなら、今回の追加分よりも**試行112の方が有力な再検証候補**です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。表中の試行はすべて失敗0件です。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 0.505 | 11.52 | 1053.7 |\n| 112（前回の低回転候補） | 0.046638 | 21.98 | 44.25 | 0.570 | 12.64 | 960.4 |\n| 113 | 0.049996 | 24.23 | 48.96 | 0.547 | 11.79 | 1012.1 |\n| 114 | 0.049248 | 23.83 | 47.37 | 0.515 | 12.52 | 1062.0 |\n| 115 | 0.049238 | 22.50 | 53.89 | 0.492 | 10.84 | 1189.5 |\n| **116（追加分の最良）** | **0.047083** | 22.62 | 46.53 | 0.517 | 11.18 | 1273.2 |\n| 117 | 0.047680 | 21.97 | 49.40 | 0.572 | 11.13 | 1119.5 |\n| 118 | 0.048919 | 23.42 | 47.71 | 0.535 | 12.25 | 963.6 |\n\n追加分で1000 rpm以下だったのは試行118のみです。試行112に比べてヨーと終点の誤差は小さいものの、目的関数は4.89%高く、平均XYピークも3.46 mm大きく、最大車輪回転数も3.2 rpm高い結果でした。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の位置追従：** 追加6試行すべてで平均XY RMSが試行75の23.84 mmを上回りました。最も近い試行117でも24.23 mmでした。一方、試行116の同条件での平均XYピークは51.96 mmで、試行75の52.64 mmをわずかに下回りました。\n- **試行115の高速S字：** 平均XYピークは55.76 mmで、試行75の44.68 mmより11.08 mm悪化しました。速度別集計でも、設定3.06の平均XYピークは63.72 mmと、追加6試行で最大でした。\n- **試行116の車輪回転数：** 1273.2 rpmは高速側の3.06ではなく、速度設定2.04で記録されました。プリセット別では高速オーバルで同じ最大値が出ています。回転数の確認を高速側だけに絞ると、このピークを見落とします。\n\n### 次に反証できる仮説\n\n**試行112の `kp_yaw` だけを3.6から4.0に上げると、低回転とXYピーク誤差の利点を保ちながら、平均ヨーRMSを0.570°から0.530°以下に下げられる。** 追加6試行にはこの一変数比較がなく、仮説は未検証です。\n\n先読み80 ms、加速度フィードフォワード係数0.055 s、`kp_xy=5.0`、減衰比0.50、速度ゲインスケジュール有効を固定し、同じプリセット・速度・シードで両設定を再実行します。判定は、**平均ヨーRMS ≤0.530°、最大車輪回転数 ≤1000 rpm、速度設定3.06での平均XYピーク ≤50.0 mm、目的関数 ≤0.046638、失敗0件**のすべてを満たすかどうかです。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T03:45:00.363689+09:00",
      "status": "running",
      "runs": 2232,
      "delta_runs": 90,
      "summary_updated": 1797014593.721643,
      "fingerprint": "5145f69bd59008b8f37624b5021723d6af538ad2ee2da957759d1ed9bd4a16ce",
      "review": "**曲線追従試験は124試行・2,232ランを完了し、継続中です。** 前回からの追加5試行（119〜123）で首位の更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加分の最良は**試行122**で、目的関数は首位より1.24%高い一方、最大車輪回転数は78.9 rpm低い974.8 rpmでした。1000 rpmを比較の目安にするなら、試行122が今回の有力な再検証候補です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。表中の試行はすべて失敗0件です。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 0.505 | 11.52 | 1053.7 |\n| 112（前回の低回転候補） | 0.046638 | 21.98 | 44.25 | 0.570 | 12.64 | 960.4 |\n| 119 | 0.046593 | 21.87 | 51.13 | 0.461 | 9.04 | 1038.6 |\n| 120 | 0.047974 | 22.61 | 48.04 | 0.511 | 11.99 | 976.1 |\n| 121 | 0.050282 | 23.21 | 57.78 | 0.495 | 8.74 | 1025.5 |\n| **122（追加分の最良）** | **0.046550** | 21.84 | 48.16 | 0.493 | 10.78 | 974.8 |\n| 123 | 0.047902 | 22.29 | 51.23 | 0.476 | 10.61 | 972.4 |\n\n試行122は試行112より目的関数が0.19%低く、ヨーRMSと終点誤差も小さい一方、平均XYピークは3.91 mm大きく、最大車輪回転数は14.4 rpm高くなりました。**ピーク誤差と回転数を優先するなら112、総合スコアとヨー・終点精度を優先するなら122**です。目的関数の差は小さく、再試験で順位が再現するかは未確認です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の位置追従：** 追加5試行すべてで、平均XY RMS・平均XYピークともに試行75を上回りました。最も近い試行122でも、RMSは23.84→24.13 mm、ピークは52.64→52.99 mmでした。\n- **試行121のピーク誤差：** 平均終点XY誤差は追加分で最小の8.74 mmでしたが、速度設定3.06の平均XYピークは66.20 mmで、試行75より13.56 mm悪化しました。プリセット別では高速S字の62.54 mmが最大でした。\n- **試行119のトレードオフ：** 平均ヨーRMSは追加分で最小の0.461°でしたが、速度設定3.06の平均XYピークは58.57 mm、最大車輪回転数は1038.6 rpmでした。\n\n### 次に反証できる仮説\n\n**試行122の加速度フィードフォワード係数 `kv_accel_ff_s` だけを0.020 sから0.025 sに上げると、1000 rpm以下を維持しながら、速度設定3.06の平均XYピークを試行75並みまで下げられる。**\n\n先読み95 ms、`kp_xy=5.0`、`kp_yaw=4.7`、減衰比0.55、速度ゲインスケジュール有効を固定し、同じプリセット・速度・シードで両設定を再実行します。変更後が **速度設定3.06の平均XYピーク ≤52.64 mm、全条件の最大車輪回転数 ≤1000 rpm、目的関数 ≤0.046550、失敗0件**をすべて満たすかで判定します。今回の追加分にはこの一変数比較がなく、前回の試行112に対する `kp_yaw` 単独変更の仮説も未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T03:55:00.251010+09:00",
      "status": "running",
      "runs": 2340,
      "delta_runs": 108,
      "summary_updated": 1797015243.2406275,
      "fingerprint": "d25ac5ab76fdb4486425edae8a8ed41219dd541e348a1df31ed3a88e6c28a021",
      "review": "**曲線追従試験は130試行・2,340ランを完了し、継続中です。** 追加6試行（124〜129）で首位更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加分の最良は**試行128（0.046673）**。目的関数は首位より1.50%高い一方、最大車輪回転数は83.9 rpm低く、速度設定3.06の平均XYピークも52.64→49.68 mmに改善しました。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。表中はすべて失敗0件です。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 11.52 | 1053.7 |\n| 122（前回の再検証候補） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 10.78 | 974.8 |\n| 124 | 0.047610 | 22.77 | 44.67 | 49.68 | 0.639 | 12.03 | 1007.3 |\n| 125 | 0.047219 | 22.09 | 47.73 | 53.99 | 0.471 | 12.13 | 996.2 |\n| 126 | 0.050003 | 23.67 | 50.32 | 56.48 | 0.483 | 12.60 | 1034.1 |\n| 127 | 0.048819 | 22.52 | 53.98 | 62.49 | 0.461 | 10.22 | 978.6 |\n| **128（追加分の最良）** | **0.046673** | 22.56 | 45.12 | **49.68** | 0.517 | 11.48 | **969.8** |\n| 129 | 0.052865 | 26.19 | 50.79 | 56.16 | 0.539 | 12.41 | 982.3 |\n\n**122と128の使い分け：** 1000 rpm以下を比較条件にするなら、122は総合スコア・ヨー・終点精度で優位です。128は122より目的関数が0.26%高いものの、速度設定3.06の平均XYピークが3.31 mm小さく、最大回転数も5.0 rpm低いため、高速時のピーク誤差を優先する場合の再検証候補です。この小さな目的関数差が再試験でも再現するかは未確認です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06のXY RMS：** 追加6試行すべてで試行75の23.84 mmを上回りました。128もピークは改善しましたが、RMSは24.73 mmに悪化しており、走行全体の位置誤差まで改善したわけではありません。\n- **高速スピンループのヨー：** 128の平均ヨーRMSは0.758°で、75の0.689°、122の0.664°より悪化しました。124は高速側のXYピークで128と並びましたが、同プリセットのヨーRMSは0.839°で、最大回転数も仮基準を超えました。\n- **試行127の高速ピーク：** 全体の平均ヨーRMSは追加分最小の0.461°でしたが、速度設定3.06の平均XYピークは62.49 mmで、75より9.85 mm悪化しました。\n\n### 次に反証できる仮説\n\n**試行122の `kv_accel_ff_s` だけを0.020 sから0.025 sに上げれば、最大車輪回転数を1000 rpm以下に保ちつつ、速度設定3.06の平均XYピークを試行75以下にできる。**\n\n先読み95 ms、`kp_xy=5.0`、`kp_yaw=4.7`、減衰比0.55、速度ゲインスケジュール有効を固定し、同じプリセット・速度・シードで両設定を再実行します。変更後の判定基準は、**速度設定3.06の平均XYピーク ≤52.64 mm、全条件の最大車輪回転数 ≤1000 rpm、目的関数 ≤0.046550、失敗0件**です。128はピークと回転数の基準を満たしましたが、122から複数のパラメータが変わっているため、この一変数仮説はまだ未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T04:05:00.364014+09:00",
      "status": "running",
      "runs": 2448,
      "delta_runs": 108,
      "summary_updated": 1797015889.714496,
      "fingerprint": "6de1e8db0ee97743502dc7a60756d1eef5197e4a77c847b7f0812123270678b1",
      "review": "**曲線追従試験は136試行・2,448ランを完了し、継続中です。** 今回追加された6試行（130〜135）で首位更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加分の最良は**試行132（0.046901）**でしたが、目的関数は75より2.00%高く、最大車輪回転数も123.9 rpm高いため、現時点では再検証候補を入れ替える根拠はありません。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。表中の全試行で失敗は0件です。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 速度設定3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 11.52 | 1053.7 |\n| 122（前回の再検証候補） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 10.78 | 974.8 |\n| 128（前回の追加分最良） | 0.046673 | 22.56 | 45.12 | 49.68 | 0.517 | 11.48 | 969.8 |\n| 130 | 0.049947 | 23.08 | 51.44 | 57.72 | 0.508 | 12.64 | 984.7 |\n| 131 | 0.049817 | 23.65 | 49.58 | 55.78 | 0.567 | 11.95 | 1411.6 |\n| **132（今回の追加分最良）** | **0.046901** | 22.08 | 47.18 | 52.56 | 0.487 | 11.74 | 1177.6 |\n| 133 | 0.047150 | 22.54 | 47.21 | 52.37 | 0.487 | 11.30 | 1089.1 |\n| 134 | 0.053337 | 25.62 | 53.73 | 60.85 | 0.539 | 12.44 | 1076.4 |\n| 135 | 0.048745 | 22.84 | 50.04 | 55.31 | 0.561 | 11.16 | 1015.7 |\n\n1000 rpm以下を条件にすると、今回の追加分で該当するのは130だけです。ただし、目的関数と速度設定3.06の平均XYピークはいずれも122・128より悪く、**総合スコア重視なら122、高速側のピーク誤差重視なら128**が引き続き再検証候補です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の平均XY RMSは、追加6試行すべてで75の23.84 mmを上回りました。** 132と133は同速度の平均XYピークをそれぞれ0.08 mm、0.27 mm抑えましたが、RMSは24.45 mm、24.82 mmに悪化しました。ピーク差も小さく、再現性は未確認です。\n- **最大車輪回転数の突出は、最高速度設定ではなく2.04の高速オーバルで発生しました。** 131は1411.6 rpm、132は1177.6 rpmで、いずれも試行内の最大値です。原因や継続時間は集計値だけでは分からないため、該当ランの回転数時系列を確認する価値があります。\n- **134は速度設定3.06の平均XYピークが60.85 mm**で、75より8.21 mm悪化し、目的関数も今回の追加分で最も高くなりました。\n\n### 次に反証できる仮説\n\n**試行122の `kv_accel_ff_s` だけを0.020 sから0.025 sに上げると、最大車輪回転数を1000 rpm以下に保ちながら、速度設定3.06の平均XYピークを52.64 mm以下にできる。**\n\n先読み95 ms、`kp_xy=5.0`、`kp_yaw=4.7`、減衰比0.55、速度ゲインスケジュール有効を固定し、同じプリセット・速度・シードで両設定を再試験します。採用基準は、**速度設定3.06の平均XYピーク ≤52.64 mm、全条件の最大車輪回転数 ≤1000 rpm、目的関数 ≤0.046550、失敗0件**です。132も `kv_accel_ff_s=0.025 s` ですが、先読み・ヨーゲイン・減衰比が異なるため、その回転数超過だけではこの一変数仮説を反証できません。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T04:15:00.256992+09:00",
      "status": "running",
      "runs": 2538,
      "delta_runs": 90,
      "summary_updated": 1797016427.3684266,
      "fingerprint": "ded474c04c0976667080cdb24680b381f8cb57a087836bdb6fde515c18b23387",
      "review": "**曲線追従試験は141試行・2,538ランを完了し、継続中です。** 前回から追加された5試行（136〜140）で首位更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加分の最良は**試行139（0.046917）**で、目的関数は75より2.03%高い一方、**速度設定3.06の平均XYピークは48.95 mmと75より3.69 mm小さく、最大車輪回転数も992.0 rpmに収まりました。**\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。表中の各試行は失敗0件です。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 11.52 | 1053.7 |\n| 122（総合スコア重視の既存候補） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 10.78 | 974.8 |\n| 128（高速側ピーク重視の既存候補） | 0.046673 | 22.56 | 45.12 | 49.68 | 0.517 | 11.48 | 969.8 |\n| 136 | 0.047723 | 23.25 | 45.42 | 50.01 | 0.548 | 11.68 | 944.6 |\n| 137 | 0.051894 | 24.28 | 55.41 | 62.49 | 0.477 | 11.67 | 1017.9 |\n| 138 | 0.047021 | 22.28 | 47.34 | 52.94 | 0.486 | 11.49 | 994.2 |\n| **139（追加分最良）** | **0.046917** | 21.98 | 45.72 | **48.95** | 0.550 | 12.37 | 992.0 |\n| 140 | 0.049691 | 22.72 | 55.86 | 64.59 | 0.504 | 9.80 | 1008.0 |\n\n1000 rpm以下の追加試行は136・138・139です。**総合スコア重視なら122を維持し、高速側のピーク重視なら128と139を同条件で再検証**するのが妥当です。139は128より速度設定3.06の平均XYピークが0.73 mm小さい一方、目的関数・ヨーRMS・終点誤差では128に劣り、仮基準までの回転数の余裕も8.0 rpmと小さくなっています。0.73 mmの差の再現性は未確認です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の平均XY RMSは、追加5試行すべてで75の23.84 mmを上回りました。** 高速側ピークが最も小さい139でも24.05 mmで、ピーク低下とRMS改善は両立していません。\n- **140は終点誤差が9.80 mmまで改善した一方、速度設定3.06の平均XYピークは64.59 mm**と75より11.95 mm悪化しました。137も同条件で62.49 mm（75比＋9.85 mm）でした。\n- **139の平均ヨーRMSは0.550°で、75の0.505°より悪化しました。** プリセット別では高速スピンループの0.731°が139内で最も大きく、次の比較で確認すべき条件です。\n\n### 次に反証できる仮説\n\n**試行139の `kp_yaw` だけを3.8から4.0に上げると、高速側のピーク誤差と回転数を抑えたまま、平均ヨーRMSを0.505°以下にできる。**\n\n`lead_time_s=0.075`、`kv_accel_ff_s=0.055`、`kp_xy=5.0`、減衰比0.45、速度ゲインスケジュール有効を固定し、同じプリセット・速度・シードで両設定を比較します。判定基準は、**平均ヨーRMS ≤0.505°、速度設定3.06の平均XYピーク ≤49.68 mm（128の実績）、最大車輪回転数 ≤1000 rpm、目的関数 ≤0.046917（139の実績）、失敗0件**です。どれか一つでも満たさなければ、この変更は採用しません。前回の122を起点とする加速度フィードフォワードの一変数仮説は、今回も対応する比較がないため未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T04:25:00.367593+09:00",
      "status": "running",
      "runs": 2646,
      "delta_runs": 108,
      "summary_updated": 1797017072.3687007,
      "fingerprint": "76caa0528007952f63730a7b6df4bc32061ad67ce755078df7941ee3e2ff3a98",
      "review": "**曲線追従試験は147試行・2,646ランを完了し、継続中です。** 前回から追加された6試行（141〜146）で首位更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加分の最良は**試行145（0.046315、75比+0.72%）**でした。75より平均XYピークが0.55 mm小さく、最大車輪回転数も32.6 rpm低い一方、比較用の1000 rpmは超えています。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。表中の各試行は失敗0件です。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 11.52 | 1053.7 |\n| 122（既存・総合スコア重視） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 10.78 | 974.8 |\n| 128（既存・高速側ピーク重視） | 0.046673 | 22.56 | 45.12 | 49.68 | 0.517 | 11.48 | 969.8 |\n| 139（前回の追加分最良） | 0.046917 | 21.98 | 45.72 | 48.95 | 0.550 | 12.37 | 992.0 |\n| 141 | 0.047765 | 22.67 | 47.15 | 54.37 | 0.526 | 11.92 | 1072.1 |\n| 142 | 0.048297 | 22.35 | 51.55 | 59.08 | 0.483 | 10.98 | **1342.4** |\n| 143 | 0.047705 | 23.14 | 46.03 | 51.60 | 0.523 | 11.68 | 992.2 |\n| 144 | 0.046932 | 22.33 | 46.26 | 52.35 | 0.530 | 11.52 | 980.1 |\n| **145（今回の追加分最良）** | **0.046315** | 21.62 | 45.71 | 51.91 | 0.509 | 12.30 | 1021.1 |\n| 146 | 0.050926 | 24.65 | 49.06 | 54.44 | 0.570 | 12.51 | 983.3 |\n\n追加分で1000 rpm以下だったのは143・144・146で、その中では**144が総合スコア最良**です。ただし、既存の122は144より目的関数が低く、最大回転数も低いため、**1000 rpm以下で総合スコアを重視するなら122を維持**します。速度設定3.06の平均XYピークを重視するなら、今回の追加分では143の51.60 mmが最良ですが、既存の128（49.68 mm）と139（48.95 mm）には届いていません。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の平均XY RMSは、追加6試行すべてで75の23.84 mmを上回りました。** 最も近い145でも23.99 mmで、高速側のピーク改善とRMS改善は両立していません。\n- **142は速度設定3.06の高速スピンループで最大1342.4 rpm**を記録し、75の全条件最大値を288.7 rpm上回りました。同速度の平均XYピークも59.08 mm（75比+6.44 mm）です。集計値だけでは回転数上昇の持続時間や原因は分からないため、該当ランの車輪回転数の時系列を確認します。\n- **146は追加分で平均ヨーRMSが最も大きく（0.570°）**、高速スピンループでは0.829°でした。最大回転数が仮基準内でも、追従性能は改善していません。\n\n### 次に反証できる仮説\n\n**試行144の `kp_xy` だけを4.9から5.0に上げると、最大車輪回転数を1000 rpm以下に保ちつつ、目的関数を122の0.046550以下にできる。**\n\n`lead_time_s=0.075`、`kv_accel_ff_s=0.055`、`kp_yaw=4.3`、減衰比0.50、速度ゲインスケジュール有効を固定し、144の元設定と変更設定を同一プリセット・速度・シードで比較します。採用条件は **目的関数 ≤0.046550、速度設定3.06の平均XYピーク ≤52.35 mm（144の実績）、最大車輪回転数 ≤1000 rpm、失敗0件**です。一つでも外れれば採用しません。145は144と比べてリード時間と減衰比も異なるため、この一変数仮説の検証には使えません。前回の139を起点とする `kp_yaw` 単独変更も、今回の追加分では未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T04:35:00.361059+09:00",
      "status": "running",
      "runs": 2736,
      "delta_runs": 90,
      "summary_updated": 1797017609.3127441,
      "fingerprint": "6ec92090907f9dfbe5e8ad9f2805767606740c3034248d17338de7a7e8f6e24a",
      "review": "**曲線追従試験は152試行・2,736ランを完了し、継続中です。** 前回から追加された5試行（147〜151）では首位更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加分は全試行で失敗0件、最大車輪回転数も1000 rpm以下でした。追加分の総合最良は**試行147（0.047197、75比+2.64%）**ですが、1000 rpm以下で総合スコアを重視するなら、既出の**試行122（0.046550、974.8 rpm）**が引き続き有力です。\n\n### 条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 11.52 | 1053.7 |\n| 122（既出・総合スコア重視） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 10.78 | 974.8 |\n| 139（既出・3.06のピーク重視） | 0.046917 | 21.98 | 45.72 | 48.95 | 0.550 | 12.37 | 992.0 |\n| **147（追加分の総合最良）** | **0.047197** | 22.02 | 47.08 | 52.85 | 0.538 | 12.02 | 974.0 |\n| 148 | 0.051696 | 24.08 | 55.07 | 64.79 | 0.496 | 11.72 | 985.8 |\n| 149 | 0.048205 | 23.64 | 45.84 | **50.32** | 0.534 | 11.72 | **959.0** |\n| 150 | 0.048050 | 22.89 | 46.56 | 52.21 | 0.551 | 12.22 | 997.9 |\n| 151 | 0.048691 | 22.97 | 48.14 | 52.92 | 0.495 | 12.79 | 967.5 |\n\n試行149は追加分で**速度設定3.06の平均XYピークと最大車輪回転数がともに最小**でした。75より3.06の平均XYピークを2.32 mm抑えましたが、ピーク重視の既出候補139（48.95 mm）には1.37 mm届きませんでした。\n\n### 悪化が目立った条件\n\n- **速度設定3.06の平均XY RMSは、追加5試行すべてで75の23.84 mmを上回りました。** 最も近い147でも24.36 mm、ピークを改善した149でも25.71 mmでした。\n- **148は速度設定3.06の平均XYピークが64.79 mm**で、75より12.15 mm悪化しました。プリセット別では高速S字の平均XYピークが58.85 mmと、148の3プリセット中で最大でした。\n- **149は高速スピンループのヨーRMSが0.808°**で、75の同プリセット（0.689°）より0.119°悪化しました。回転数とXYピークの改善は、ヨー追従の改善にはつながっていません。\n\n### 次に反証できる仮説\n\n**試行144の `kp_xy` だけを4.9→5.0に上げれば、最大車輪回転数を1000 rpm以下に保ちながら、目的関数を122の0.046550以下にできる。** 追加5試行にこの一変数比較はなく、仮説は未検証です。\n\n144の元設定と変更設定を同じプリセット・速度・シードで再実行し、`lead_time_s=0.075`、`kv_accel_ff_s=0.055`、`kp_yaw=4.3`、減衰比0.50、速度ゲインスケジュール有効を固定します。**目的関数 ≤0.046550、速度設定3.06の平均XYピーク ≤52.35 mm（144の実績）、最大車輪回転数 ≤1000 rpm、失敗0件**をすべて満たした場合のみ、変更設定を採用候補とします。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T04:45:00.364666+09:00",
      "status": "running",
      "runs": 2844,
      "delta_runs": 108,
      "summary_updated": 1797018254.121901,
      "fingerprint": "b994f2568cb5fb5bb985eb59fcff8f9238701843bb535b73dde1c28d8607764b",
      "review": "**曲線追従試験は158試行・2,844ランを完了し、継続中です。** 前回から追加された6試行（152〜157）では首位更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加6試行はすべて失敗0件（各18ラン）で、最大車輪回転数は1000 rpm未満でした。\n\n追加分の総合最良は**試行157（0.046698）**です。75に対して平均XY RMSは21.51→21.53 mmとほぼ同じで、最大車輪回転数は1053.7→958.9 rpmと94.8 rpm低下しました。一方、目的関数は75より1.56%高く、1000 rpm以下で総合スコアを重視するなら、既出の**試行122（0.046550、974.8 rpm）**が引き続き有力です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 平均終点XY誤差 [mm] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 16.41 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 11.52 | 1053.7 |\n| 122（既出・総合スコア重視） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 10.78 | 974.8 |\n| 139（既出・3.06のピーク重視） | 0.046917 | 21.98 | 45.72 | 48.95 | 0.550 | 12.37 | 992.0 |\n| 152 | 0.046906 | 22.33 | **44.71** | **49.76** | 0.569 | 12.17 | 990.3 |\n| 153 | 0.047490 | 22.36 | 47.23 | 51.67 | 0.544 | 11.76 | 961.9 |\n| 154 | 0.047172 | 21.92 | 47.75 | 54.93 | 0.514 | 11.95 | **954.8** |\n| 155 | 0.049714 | 23.54 | 48.45 | 51.93 | 0.568 | 12.76 | 980.2 |\n| 156 | 0.048487 | 23.31 | 46.97 | 52.96 | 0.510 | 12.37 | 966.1 |\n| **157（追加分の総合最良）** | **0.046698** | 21.53 | 47.91 | 55.13 | 0.512 | 11.68 | 958.9 |\n\n### 悪化が目立った条件\n\n- **速度設定3.06の平均XY RMSは、追加6試行すべてで75の23.84 mmを上回りました。** 最も近い157でも23.97 mmで、3.06の平均XYピークは55.13 mmと追加分で最も大きく、75より2.49 mm悪化しました。全体のRMSが同等でも、高速側のピークは同等ではありません。\n- **試行152はピークを抑えた一方、高速スピンループでヨー追従が悪化しました。** 3.06の平均XYピークは49.76 mmで、75より2.88 mm改善しましたが、139の48.95 mmには0.81 mm届きませんでした。高速スピンループのヨーRMSは0.819°で、75の0.689°より0.130°悪化しました。\n\n### 次に反証できる仮説\n\n**試行157の `lead_time_s` だけを0.065→0.070 sに延ばせば、回転数を1000 rpm以下に保ちながら、3.06の平均XYピークを75並みに抑え、目的関数で122に並べる。**\n\n157の元設定と変更設定を同じプリセット・速度・シードで再実行します。`kv_accel_ff_s=0.050`、`kp_xy=5.0`、`kp_yaw=4.2`、減衰比0.50、速度ゲインスケジュール有効は固定します。変更設定が **目的関数 ≤0.046550、3.06の平均XYピーク ≤52.64 mm、最大車輪回転数 ≤1000 rpm、失敗0件**をすべて満たせば採用候補とし、ひとつでも外れれば今回の仮説は支持されません。前回提案した試行144の `kp_xy` 単独変更は、今回の追加分では未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T04:55:00.364912+09:00",
      "status": "running",
      "runs": 2952,
      "delta_runs": 108,
      "summary_updated": 1797018898.6358988,
      "fingerprint": "b270c0a0224a14114f7b3ae610b09a56b7875cf0a74d395ffdb7ab11cb86d6d1",
      "review": "**曲線追従試験は164試行・2,952ランを完了し、継続中です。** 前回から追加された6試行（158〜163）では首位更新はなく、**試行75が目的関数0.045982で暫定首位**です。追加108ランは失敗0件でしたが、6試行中4試行で最大車輪回転数が比較用の1000 rpmを超えました。\n\n追加分で目的関数が最も良かった**試行158**は、75より平均XY RMSと平均ヨーRMSがわずかに改善した一方、速度設定3.06での平均XYピークは2.43 mm悪化し、最大車輪回転数も73.6 rpm上昇しました。**1000 rpm以下を比較条件とするなら、総合スコア重視では既出の122、3.06でのピーク重視では既出の139が引き続き有力**です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 1053.7 |\n| 122（既出・総合スコア重視） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 974.8 |\n| 139（既出・3.06のピーク重視） | 0.046917 | 21.98 | 45.72 | 48.95 | 0.550 | 992.0 |\n| 157（前回の追加分で最良） | 0.046698 | 21.53 | 47.91 | 55.13 | 0.512 | 958.9 |\n| **158（今回の追加分で最良）** | **0.046217** | **21.39** | 48.07 | 55.07 | **0.484** | 1127.3 |\n| 159 | 0.047813 | 23.14 | **44.90** | **49.48** | 0.546 | 980.8 |\n| 160 | 0.052521 | 25.56 | 52.82 | 60.23 | 0.488 | 1017.1 |\n| 161 | 0.046763 | 21.59 | 48.91 | 55.71 | 0.532 | 1287.6 |\n| 162 | 0.049006 | 24.44 | 45.25 | 49.76 | 0.557 | 988.2 |\n| 163 | 0.049700 | 22.71 | 53.70 | 60.03 | 0.512 | 1100.9 |\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、試行160と163の平均XYピークが60 mmを超えました。** 75よりそれぞれ7.59 mm、7.39 mm悪化しています。一方、159は49.48 mmに抑えましたが、全体の平均XY RMSは75より1.63 mm悪化し、3.06のピークでも139に0.53 mm届きませんでした。\n- **高速スピンループでは、近い設定でも最大車輪回転数に大きな差が出ました。** 記録上、`kp_yaw` だけが異なる157（4.2）、158（4.3）、161（4.1）の同プリセットでの最大値は、それぞれ958.9、1127.3、1287.6 rpmでした。ゲイン順に増減しておらず、集計値だけでは設定差による再現性のある変化か、特定ランの一過性ピークかは判別できません。\n\n### 次に反証できる仮説\n\n**試行157の `lead_time_s` だけを0.065→0.070 sに延ばすと、最大車輪回転数を1000 rpm以下に保ちながら、3.06の平均XYピークを75並みに抑え、目的関数で122に並べる。** 今回の追加分にはこの単独変更がなく、仮説は未検証です。\n\n157の元設定と変更設定を、同じプリセット・速度・シードで再実行します。`kv_accel_ff_s=0.050`、`kp_xy=5.0`、`kp_yaw=4.2`、減衰比0.50、速度ゲインスケジュール有効は固定します。変更設定が **目的関数 ≤0.046550、3.06の平均XYピーク ≤52.64 mm、最大車輪回転数 ≤1000 rpm、失敗0件**をすべて満たせば採用候補とし、一つでも外れれば仮説は支持されません。回転数はラン別の最大値と発生時刻も残し、どの条件で閾値を超えたか確認します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T05:05:00.365114+09:00",
      "status": "running",
      "runs": 3042,
      "delta_runs": 90,
      "summary_updated": 1797019434.6596878,
      "fingerprint": "9c1f43ae6d7e44f49f203ded2dc73b1e22103aabf753d137f3750be64f5b7d30",
      "review": "**曲線追従試験は169試行・3,042ランを完了し、継続中です。** 前回から追加された5試行（164〜168）の90ランでは失敗0件で、**試行75が目的関数0.045982で暫定首位**のままです。追加分では164が目的関数で最良でしたが、最大車輪回転数は1133.9 rpmでした。比較用の1000 rpm以下に収まった追加試行では168が最良です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 1053.7 |\n| 122（既出・総合スコア重視） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 974.8 |\n| 139（既出・3.06のピーク重視） | 0.046917 | 21.98 | 45.72 | 48.95 | 0.550 | 992.0 |\n| **164（追加分で最良）** | **0.046544** | 21.46 | 48.96 | 56.84 | 0.496 | 1133.9 |\n| 165 | 0.048118 | 22.17 | 51.93 | 60.28 | 0.473 | 1066.1 |\n| 166 | 0.048906 | 22.84 | 49.35 | 54.27 | 0.499 | 1030.2 |\n| 167 | 0.047307 | 22.34 | 46.95 | 53.48 | 0.495 | 981.0 |\n| **168（追加分・1000 rpm以下で最良）** | **0.046753** | 21.75 | 48.56 | 55.82 | 0.499 | 977.6 |\n\n168は75に対して最大車輪回転数を**76.1 rpm**下げ、目的関数の悪化は**約1.7%**にとどまりました。ただし、1000 rpm以下の既出候補と比べると、目的関数では122に0.000203届かず、3.06の平均XYピークでは139より6.87 mm悪化しています。167は168より3.06のピークを2.34 mm抑えましたが、目的関数では168に及びませんでした。\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、追加5試行すべてで平均XYピークが75より悪化**しました。165が最も悪く、60.28 mm（75比 **+7.64 mm**）でした。一方、165の平均ヨーRMSは0.473°で、追加分では最良でした。\n- **最大車輪回転数は164〜166の3試行で1000 rpmを超過**しました。164の最大値1133.9 rpmは、高速スピンループの速度設定**2.04**で記録されています。回転数の確認を3.06だけに絞ると、このピークを見落とします。\n\n### 次に反証できる仮説\n\n**試行157の `lead_time_s` だけを0.065→0.070 sに延ばすと、最大車輪回転数を1000 rpm以下に保ちながら、3.06の平均XYピークと目的関数を改善できる。** 今回もこの単独変更は未検証です。168は同じ0.070 sですが、157とはヨーゲインと減衰比も異なります。\n\n157の元設定と変更設定を、同じプリセット・速度・シードで各18ラン再試験します。`kv_accel_ff_s=0.050`、`kp_xy=5.0`、`kp_yaw=4.2`、減衰比0.50、速度ゲインスケジュール有効は固定します。変更設定の判定基準は **目的関数 ≤0.046550、3.06の平均XYピーク ≤52.64 mm、最大車輪回転数 ≤1000 rpm、失敗0件**です。一つでも外れれば仮説は支持されません。回転数はラン別の最大値と発生時刻を記録し、両速度設定で超過の有無を確認します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T05:15:00.365588+09:00",
      "status": "running",
      "runs": 3150,
      "delta_runs": 108,
      "summary_updated": 1797020077.4129941,
      "fingerprint": "3df6ff2b2e164078914deb31fc8f367f4ba78562ddfd5faa6cf8584098928e16",
      "review": "**曲線追従試験は175試行・3,150ランを完了し、継続中です。** 前回から追加された6試行（169〜174）の108ランでは失敗0件でした。**試行75が目的関数0.045982で暫定首位**のままです。追加分では172が目的関数で最良、比較用の1000 rpm以下では171が最良でした。\n\n### 試験条件と結果\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 982.3 |\n| **75（暫定首位）** | **0.045982** | 21.51 | 46.26 | 52.64 | 0.505 | 1053.7 |\n| 122（既出・目的関数重視） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 974.8 |\n| 139（既出・3.06のピーク重視） | 0.046917 | 21.98 | 45.72 | 48.95 | 0.550 | 992.0 |\n| 169 | 0.048726 | 22.78 | 49.28 | 56.08 | 0.474 | 957.2 |\n| 170 | 0.050038 | 22.86 | 54.91 | 67.27 | 0.476 | 1008.4 |\n| **171（追加分・1000 rpm以下で最良）** | **0.047948** | 21.85 | 51.64 | 59.52 | 0.499 | 966.9 |\n| **172（追加分で最良）** | **0.047283** | 21.94 | 50.62 | 57.28 | 0.461 | 1016.7 |\n| 173 | 0.049691 | 22.61 | 53.83 | 61.06 | 0.492 | 978.6 |\n| 174 | 0.048253 | 23.04 | 47.69 | 53.16 | 0.482 | 1049.3 |\n\n172は75より平均ヨーRMSを0.044°、最大車輪回転数を37.0 rpm抑えましたが、目的関数は約2.8%悪化し、1000 rpmも超えました。171は122より最大車輪回転数を7.9 rpm下げた一方、目的関数は0.001398、3.06の平均XYピークは6.53 mm悪化しました。**1000 rpm以下で目的関数を重視するなら、今回の171より既出の122が有力です。**\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、追加6試行すべてで平均XYピークが75より悪化**しました。最も悪かった170は67.27 mm（75比 **+14.63 mm**）。最も近かった174でも53.16 mm（**+0.52 mm**）で、最大車輪回転数は1049.3 rpmでした。\n- **170・172・174が1000 rpmを超過**しました。172は3.06では978.5 rpmでしたが、**2.04で1016.7 rpm**に達しました。高速側だけを確認すると、この超過を見落とします。\n\n### 次に反証できる仮説\n\n**試行157の `lead_time_s` だけを0.065 sから0.070 sに延ばすと、最大車輪回転数を1000 rpm以下に保ちながら、目的関数と3.06の平均XYピークを改善できる。** 今回の追加6試行には、この単独変更を検証する比較はありません。\n\n157の元設定と変更設定を、同じプリセット・速度・シードで各18ラン再試験します。`kv_accel_ff_s=0.050`、`kp_xy=5.0`、`kp_yaw=4.2`、減衰比0.50、速度ゲインスケジュール有効は固定します。変更設定が元設定に対して両指標を改善し、かつ **目的関数 ≤0.046550、3.06の平均XYピーク ≤52.64 mm、両速度で最大車輪回転数 ≤1000 rpm、失敗0件**をすべて満たせば、仮説を支持します。一つでも外れれば支持しません。回転数はランごとの最大値と発生時刻を記録します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T05:25:00.360333+09:00",
      "status": "running",
      "runs": 3240,
      "delta_runs": 90,
      "summary_updated": 1797020615.6126328,
      "fingerprint": "609098f2cb9d024845b2c44af2d5261651002756f8005b23623ac61d4aa53be1",
      "review": "**曲線追従試験は180試行・3,240ランを完了し、継続中です。** 前回から追加された試行175〜179の90ランは失敗0件でした。**試行177が目的関数0.045903で暫定首位**を更新しました。ただし、旧首位75との差は0.17%と小さく、最大車輪回転数は1073.4 rpmに上がっています。**比較用の1000 rpm以下で選ぶなら、追加分では試行176が最有力**です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準であり、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 982.3 |\n| 75（旧首位） | 0.045982 | 21.51 | 46.26 | 52.64 | 0.505 | 1053.7 |\n| 122（既出・1000 rpm以下） | 0.046550 | 21.84 | 48.16 | 52.99 | 0.493 | 974.8 |\n| 139（既出・3.06のピーク重視） | 0.046917 | 21.98 | 45.72 | 48.95 | 0.550 | 992.0 |\n| 175 | 0.046644 | 21.78 | 46.61 | 51.69 | 0.540 | 979.5 |\n| **176（追加分・1000 rpm以下で最良）** | **0.046076** | 21.78 | 45.28 | 49.83 | 0.486 | **987.0** |\n| **177（暫定首位）** | **0.045903** | 21.84 | **45.09** | **48.95** | 0.514 | 1073.4 |\n| 178 | 0.048131 | 22.02 | 51.10 | 61.13 | 0.488 | 1171.7 |\n| 179 | 0.049830 | 22.57 | 54.75 | 65.07 | 0.512 | 1239.8 |\n\n177は75より速度設定3.06の平均XYピークを**3.69 mm**改善した一方、平均XY RMSと平均ヨーRMSはわずかに悪化しました。176は177より目的関数が**0.38%高い**だけで、最大車輪回転数は**86.4 rpm低く**、平均ヨーRMSも良好でした。既出の122に対しても、176は目的関数を約1.0%、3.06の平均XYピークを3.16 mm改善しています。一方、3.06の平均XYピークだけなら、既出の139が176より0.88 mm小さく、177と同値です。\n\n### 悪化が目立った条件\n\n- **速度設定3.06では、175〜177は75より平均XYピークを改善しましたが、178は+8.49 mm、179は+12.43 mm悪化**しました。\n- **177と178の最大回転数は、どちらも速度設定2.04の高速スピンループで発生**しました（1073.4／1171.7 rpm）。3.06だけを見ると両試行とも1000 rpm未満なので、超過を見落とします。179は両速度で1000 rpmを超え、全体最大は高速S字の1239.8 rpmでした。\n\n### 次に反証できる仮説\n\n**試行176の `lead_time_s` だけを0.075 sから0.080 sに延ばすと、最大車輪回転数を1000 rpm以下に保ちながら、目的関数と速度設定3.06の平均XYピークを改善できる。** 176と177では加速度フィードフォワード、ヨーゲイン、減衰比も異なるため、今回の結果だけでは先読み時間の効果を切り分けられません。\n\n176の元設定と変更設定を、同じプリセット・速度・シードで各18ラン再試験します。`kv_accel_ff_s=0.055`、`kp_xy=5.0`、`kp_yaw=4.8`、減衰比0.50、速度ゲインスケジュール有効は固定します。変更設定が再試験した元設定より両指標を改善し、かつ **目的関数 ≤0.046076、3.06の平均XYピーク ≤48.95 mm、両速度で最大車輪回転数 ≤1000 rpm、失敗0件**をすべて満たせば仮説を支持します。一つでも外れれば支持しません。回転数はランごとの最大値と発生時刻を記録し、特に2.04の高速スピンループを確認します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T05:35:00.365982+09:00",
      "status": "running",
      "runs": 3348,
      "delta_runs": 108,
      "summary_updated": 1797021263.8922107,
      "fingerprint": "187e49b22b130786c6c815d7f10021f82bb60889e9fa28c4fbba76a02394b0ac",
      "review": "**曲線追従試験は186試行・3,348ランを完了し、継続中です。** 前回から追加された試行180〜185の108ランは失敗0件でした。**目的関数の暫定首位は試行177（0.045903）のまま**です。比較用の1000 rpm以下では、追加分の最良は**試行182（0.046456、979.6 rpm）**ですが、前回の**試行176（0.046076、987.0 rpm）**には届きません。一方、回転数の余裕を重視するなら、追加分では**試行184（952.1 rpm）**が候補です。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 982.3 |\n| 176（前回の1000 rpm以下候補） | 0.046076 | 21.78 | 45.28 | 49.83 | 0.486 | 987.0 |\n| **177（暫定首位）** | **0.045903** | 21.84 | 45.09 | **48.95** | 0.514 | 1073.4 |\n| 180 | 0.050158 | 24.79 | 47.18 | 52.80 | 0.555 | 1022.4 |\n| 181 | 0.046718 | 22.38 | **43.80** | 49.19 | 0.577 | 1027.0 |\n| **182（追加分・1000 rpm以下で最良）** | **0.046456** | 21.89 | 45.95 | 50.83 | 0.489 | 979.6 |\n| 183 | 0.048390 | 22.82 | 48.51 | 52.63 | **0.480** | 1001.0 |\n| **184（追加分・最大回転数が最低）** | 0.046825 | 21.88 | 47.17 | 51.83 | 0.541 | **952.1** |\n| 185 | 0.046718 | **21.48** | 49.09 | 55.49 | 0.483 | 1102.1 |\n\n176に対し、182は最大回転数を**7.4 rpm**下げましたが、目的関数は**0.82%悪化**し、3.06の平均XYピークは**1.00 mm増加**しました。184は最大回転数を**34.9 rpm**下げた代わりに、目的関数が**1.63%悪化**し、3.06の平均XYピークが**2.00 mm増加**しました。\n\n### 悪化が目立った条件\n\n- **短い先読みの試行185では、平均XY RMSだけでは悪化を見落とします。** 平均XY RMSは追加分で最小の21.48 mmでしたが、3.06の平均XYピークは55.49 mmで、176より5.66 mm悪化しました。また、最大1102.1 rpmは3.06ではなく、**2.04の高速スピンループ**で発生しました。\n- **試行180は、高速スピンループで特に悪化しました。** 同プリセットの平均XY RMSは26.15 mm、平均ヨーRMSは0.834°で、177の21.79 mm、0.685°をともに上回りました。180と185はいずれも複数の設定が異なるため、この悪化を先読み時間だけに帰すことはできません。\n\n### 次に反証できる仮説\n\n**試行176の `lead_time_s` だけを0.075 sから0.080 sに延ばすと、最大車輪回転数を1000 rpm以下に保ちつつ、目的関数と3.06の平均XYピークを改善できる。** 今回の182は0.080 sかつ979.6 rpmでしたが、176から `kv_accel_ff_s` と `kp_yaw` も変更されているため、この仮説はまだ直接検証されていません。\n\n176の元設定と先読み時間だけを変えた設定を、同じプリセット・速度・シードで各18ラン比較します。`kv_accel_ff_s=0.055`、`kp_xy=5.0`、`kp_yaw=4.8`、減衰比0.50、速度ゲインスケジュール有効は固定します。変更設定が再試験した元設定より両指標を改善し、かつ **目的関数 ≤0.046076、3.06の平均XYピーク ≤48.95 mm、両速度で最大車輪回転数 ≤1000 rpm、失敗0件**をすべて満たせば仮説を支持します。一つでも外れれば支持しません。回転数はランごとの最大値と発生時刻を記録し、特に2.04の高速スピンループを確認します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T05:45:00.360109+09:00",
      "status": "running",
      "runs": 3438,
      "delta_runs": 90,
      "summary_updated": 1797021803.6267216,
      "fingerprint": "2a64d169702f771ce3192446e76baaf84bdac5741d8224463ba9e5c8b852e33b",
      "review": "**曲線追従試験は191試行・3,438ランを完了し、継続中です。** 前回から追加された試行186〜190の90ランは失敗0件でした。**目的関数の暫定首位は試行177（0.045903）のまま**です。追加分では試行189（0.046563）が最良でしたが、177より目的関数が1.44%高く、最大車輪回転数も17.5 rpm高くなりました。比較用の**1000 rpm以下**でも、追加分の最良は試行187（0.047533、979.8 rpm）で、前回の候補176（0.046076、987.0 rpm）を更新していません。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行です。速度設定と目的関数の単位はログに記載されていません。**1000 rpmは比較用の仮基準で、機器の許容上限ではありません。**\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 982.3 |\n| 176（前回の1000 rpm以下候補） | 0.046076 | 21.78 | 45.28 | 49.83 | 0.486 | 987.0 |\n| **177（暫定首位）** | **0.045903** | 21.84 | 45.09 | 48.95 | 0.514 | 1073.4 |\n| 184（前回の低回転候補） | 0.046825 | 21.88 | 47.17 | 51.83 | 0.541 | 952.1 |\n| 186 | 0.048620 | 23.71 | 45.46 | 50.05 | 0.541 | 957.0 |\n| 187（追加分の1000 rpm以下で最良） | 0.047533 | 22.59 | 45.99 | 50.31 | 0.508 | 979.8 |\n| 188 | 0.047945 | 23.01 | 45.37 | 50.99 | 0.522 | 1172.1 |\n| **189（追加分の目的関数最良）** | **0.046563** | 21.76 | 46.76 | 51.42 | 0.491 | 1090.9 |\n| 190 | 0.047547 | 22.02 | 47.22 | 52.87 | 0.589 | 1133.1 |\n\n### 悪化が目立った条件\n\n- **試行186：先読み0.105 sの設定では、高速スピンループの追従誤差が増加。** 同プリセットの平均XY RMSは24.72 mmで、177の21.79 mmより2.93 mm悪化しました。最大957.0 rpmは追加分で最低ですが、184より4.9 rpm高く、目的関数も184より悪化しています。\n- **試行188：最大回転数は速い側ではなく、2.04の高速スピンループで発生。** 最大1172.1 rpmに対し、3.06での最大は978.1 rpmでした。3.06だけを確認すると、この回転数超過を見落とします。\n- **試行189：平均XY RMSの微改善は、ピーク誤差の改善につながりませんでした。** 177より平均XY RMSは0.08 mm小さい一方、3.06の平均XYピークは2.47 mm大きくなりました。試行間では複数の設定が異なるため、これらの差を単一パラメータの効果とは判断できません。\n\n### 次に反証できる仮説\n\n**試行176の `lead_time_s` だけを0.075 sから0.080 sに延ばすと、最大車輪回転数を1000 rpm以下に保ちながら、目的関数と3.06の平均XYピークを改善できる。** 今回の追加試行には、この一変数比較に該当する設定がないため、仮説は未検証です。\n\n176の元設定と先読みだけを変更した設定を、同じプリセット・速度・シードで各18ラン比較します。`kv_accel_ff_s=0.055`、`kp_xy=5.0`、`kp_yaw=4.8`、減衰比0.50、速度ゲインスケジュール有効は固定します。変更設定が再試験した元設定より両指標を改善し、かつ **目的関数 ≤0.046076、3.06の平均XYピーク ≤48.95 mm、両速度で最大車輪回転数 ≤1000 rpm、失敗0件**をすべて満たせば仮説を支持します。一つでも外れれば支持しません。最大回転数とその発生時刻はランごとに記録し、特に2.04の高速スピンループを確認します。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T05:55:00.369534+09:00",
      "status": "running",
      "runs": 3546,
      "delta_runs": 108,
      "summary_updated": 1797022450.1955707,
      "fingerprint": "3f3aa4d1a6ec245b0738276b52b72b21b8cb854009cf7874a908cdf3a2f407b1",
      "review": "**曲線追従試験は197試行・3,546ランを完了し、継続中です。** 前回から追加された試行191〜196の108ランは失敗0件でした。**目的関数の暫定首位は試行177（0.045903）のまま**です。追加分で最良の試行196は最大車輪回転数が1,289.4 rpmに上昇しました。比較用の**1,000 rpm以下**では試行193が追加分の最良でしたが、前回の候補176を更新していません。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン＝18ラン／試行です。速度設定と目的関数の単位はログに記載されていません。**1,000 rpmは比較用の仮基準で、機器の許容上限ではありません。** 試行176の値は前回レビューからの引用です。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 982.3 |\n| 176（前回の1,000 rpm以下候補） | 0.046076 | 21.78 | 45.28 | 49.83 | 0.486 | 987.0 |\n| **177（暫定首位）** | **0.045903** | 21.84 | 45.09 | 48.95 | 0.514 | 1,073.4 |\n| 191 | 0.048328 | 22.11 | 51.03 | 56.91 | 0.531 | 994.8 |\n| 192 | 0.047804 | 21.86 | 49.87 | 54.14 | 0.552 | 1,000.1 |\n| **193（追加分の1,000 rpm以下で最良）** | **0.046509** | 21.81 | 45.37 | 51.06 | 0.547 | 988.5 |\n| 194 | 0.047602 | 22.02 | 50.65 | 57.41 | 0.473 | 989.2 |\n| 195 | 0.047857 | 22.11 | 49.05 | 54.51 | 0.562 | 981.8 |\n| **196（追加分の目的関数最良）** | **0.046281** | 22.17 | 44.80 | 50.39 | 0.501 | 1,289.4 |\n\n### 悪化が目立った条件\n\n- **試行196：全体の平均XYピークは改善しましたが、3.06では悪化しました。** 試行177比で全体は0.29 mm改善、3.06では1.44 mm悪化しています。最大回転数は3.06の高速スピンループで記録され、177より216.0 rpm高くなりました。177では最大回転数が2.04側で出ているため、片方の速度だけでは回転数を評価できません。\n- **試行194：ヨー精度の改善と引き換えに、位置のピーク誤差が増えました。** 平均ヨーRMSは追加分で最小の0.473°でしたが、3.06の平均XYピークは57.41 mmで、追加分で最も大きく、177より8.46 mm悪化しました。\n- **試行193：回転数を抑えた有力候補ですが、176には及びません。** 目的関数は176より0.94%高く、3.06の平均XYピークは1.23 mm大きくなりました。一方、177と193はログ上の設定差が `kp_yaw`（4.2→3.7）だけで、193では最大回転数が84.9 rpm下がる一方、平均ヨーRMSは0.033°悪化しました。この差が再現するかは、同一シードで確認が必要です。\n\n### 次に反証できる仮説\n\n**試行193の `kp_yaw` だけを3.7から3.9に上げると、最大車輪回転数を1,000 rpm以下に保ちつつ、平均ヨーRMSと3.06の平均XYピークを改善できる。**\n\n`lead_time_s=0.080`、`kv_accel_ff_s=0.050`、`kp_xy=5.0`、減衰比0.55、速度ゲインスケジュール有効を固定し、`kp_yaw=3.7／3.9／4.2` を同じプリセット・速度・シードで各18ラン比較します。3.9が再試験した3.7より**平均ヨーRMSと3.06の平均XYピークの両方を改善**し、**全18ランで最大車輪回転数1,000 rpm以下・失敗0件**なら仮説を支持します。一つでも外れれば支持しません。最大回転数の発生時刻と条件はランごとに記録します。\n\nなお、前回提案した**試行176の先読みだけを0.075 sから0.080 sに変える比較**は、今回の追加試行には含まれておらず、未検証です。",
      "api": "ok"
    },
    {
      "at": "2026-12-12T06:05:00.388361+09:00",
      "status": "deadline_reached",
      "runs": 3618,
      "delta_runs": 72,
      "summary_updated": 1797022881.7239957,
      "fingerprint": "ca224d35f4f880e620a4499cf85ec7de9046b2aa9679ddf5768600a8062e5332",
      "review": "曲線追従試験は期限に達し、**201試行・3,618ランで終了**しました。前回レビュー以降に追加された試行197〜200の72ランは失敗0件でした。**目的関数の最良は試行177（0.045903）のまま**で、ベースラインより64.7%低下しました。比較用の**最大車輪回転数1,000 rpm以下**では、追加分の最良は試行197（0.047254）でしたが、前回の候補176（0.046076）は更新しませんでした。\n\n### 試験条件と比較\n\nIsaac Lab CUDA 18で、高速オーバル・高速スピンループ・高速S字の3プリセット × 速度設定2.04／3.06 × 各3ラン、計18ラン／試行です。速度設定と目的関数の単位はログに記載されていません。**1,000 rpmは比較用の仮基準で、機器の許容上限ではありません。** 試行176の値は前回レビューからの引用です。\n\n| 試行 | 目的関数 ↓ | 平均XY RMS [mm] | 平均XYピーク [mm] | 3.06の平均XYピーク [mm] | 平均ヨーRMS [°] | 最大車輪回転数 [rpm] |\n|---|---:|---:|---:|---:|---:|---:|\n| 0（ベースライン） | 0.130201 | 65.47 | 152.11 | 172.80 | 0.658 | 982.3 |\n| 176（1,000 rpm以下の既報候補） | 0.046076 | 21.78 | 45.28 | 49.83 | 0.486 | 987.0 |\n| **177（目的関数の最良）** | **0.045903** | 21.84 | 45.09 | 48.95 | 0.514 | 1,073.4 |\n| **197（追加分の最良）** | **0.047254** | 22.69 | 46.99 | 49.47 | 0.487 | 997.9 |\n| 198 | 0.049220 | 22.36 | 52.71 | 58.34 | 0.482 | 984.0 |\n| 199 | 0.047382 | 21.84 | 49.24 | 57.70 | 0.509 | 1,296.7 |\n| 200 | 0.048640 | 22.57 | 49.93 | 56.61 | 0.467 | 958.5 |\n\n### 悪化が目立った条件\n\n- **197：3.06のピーク誤差は176より0.36 mm小さい一方、全体では劣ります。** 平均XY RMSは0.91 mm大きく、目的関数は2.56%高くなりました。最大回転数は仮基準を下回りましたが、余裕は2.1 rpmでした。\n- **198：速度設定3.06で位置のピーク誤差が悪化しました。** 平均XYピークは58.34 mmで追加4試行中最大、177より9.39 mm大きくなりました。プリセット別でも、高速S字の平均XYピークは57.24 mmで、177の45.92 mmを上回りました。\n- **199：平均XY RMSだけでは回転数の悪化を見落とします。** 平均XY RMSは177と同じ21.84 mmでしたが、最大回転数は**2.04の高速スピンループで1,296.7 rpm**に達し、177より223.3 rpm高くなりました。\n- **200：回転数とヨー精度は改善しましたが、位置のピーク誤差は悪化しました。** 最大回転数958.5 rpmと平均ヨーRMS 0.467°はいずれも追加4試行中で最小でしたが、3.06の平均XYピークは177より7.66 mm大きくなりました。\n\n### 次に反証できる仮説\n\n**試行193の `kp_yaw` だけを3.7から3.9に上げると、最大車輪回転数を1,000 rpm以下に保ちつつ、平均ヨーRMSと3.06の平均XYピークを両方改善できる。** 追加4試行にはこの単独変更が含まれていないため、仮説は未検証です。\n\n試行193の他の設定を固定し、`kp_yaw=3.7／3.9／4.2` を同じプリセット・速度・シードで各18ラン比較します。**3.9が再試験した3.7より両指標で改善し、18ランすべてで失敗0件・最大車輪回転数1,000 rpm以下**なら支持し、いずれかを満たさなければ支持しません。199では低い方の速度設定で最大回転数が出たため、両速度で回転数ピークの発生条件と時刻を記録します。",
      "api": "ok"
    }
  ],
  "cutoff": true,
  "run-manifest.json": {
    "schema_version": 1,
    "enabled": true,
    "task_id": "curve_tracking",
    "duration_minutes": 360,
    "model_ver": "nominal",
    "fw_ver": null,
    "search_engine": "optuna",
    "follow_up_tasks": [],
    "started_at": "2026-12-12T00:00:00.322271+09:00",
    "deadline": "2026-12-12T06:00:00+09:00"
  }
}
```
