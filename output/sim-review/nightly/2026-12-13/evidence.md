# 2026-12-13 夜間シム試験

状態 `completed`。元ログ [straight-f405-lab-20261213-night](../../../../tmp/straight-f405-lab-20261213-night/)。

定例レビューAPI 成功 2/2件。朝レポートAPI ok。 Astra診断 ok。F405推定で追従、PhysX真値で採点。現行・#176・#177を固定し、停止数と最大輪速は全ペア、誤差は3設定共通完走で比較。実機ログ再現は未確認。実機への採用判断は保留。

## 解釈と次の実験

実機再現を先に判定：現行の8の字は実機3/3到達（うち2走は終端位置差>6 mm）に対し、シムは8の字の各設定で0/24到達。初秒RMS中央値（位置mm／車輪rpm）は2.6設定で59.545／19.86、2.8設定で58.975／20.95、3.2設定で60.945／20.505。重複時間中央値は1.12–1.14秒で、全区間の再現性は評価できていない。

観測集計（条件｜指標｜単位｜現行｜176｜177）
全96組｜進捗｜%｜3.96｜9.48｜8.69
8の字・設定別停止時中央値の範囲｜PhysX横ずれ｜mm｜2.88–4.075｜227.825｜165.625
8の字・同条件｜F405–PhysX距離｜mm｜220.29–222.32｜489.93｜448.56
8の字・同条件｜F405–計画距離（位置停止判定）｜mm｜151.585–152.41｜153.17｜152.185
直線900 rpm・共通2秒の2組のみ｜横ずれRMS｜mm｜4.902｜7.998｜12.679
直線900 rpm・全条件｜車輪巡航｜秒｜0｜0｜0

各アーム96/96走が位置停止、収束タイムアウト0、共通完走0。進捗増は停止までに進んだ距離の改善で、完走や追従精度の改善ではない。直線の2秒比較は2組に限られ、全条件に一般化できない。F405–PhysX距離は推定と物理真値の差で、約150 mmのF405–計画停止判定距離とは別。プロファイルのヨー10°範囲は全走で開始時から外れており、追従器の15°ヨー差ガードとは別。

未実施の再試験：現行のみで実機・シムの指令開始イベントを同じ定義で同期し、接触形状・物理値・停止条件を変えず、同じログと初秒窓で同期前後の位置・車輪RMSを設定別に比較する。両指標とも縮まらなければ、開始時刻ずれを初秒不一致の説明として棄却する。片方だけ改善しても説明は部分的であり、両方改善しても到達の再現を別に確認する。実機再現が確認できるまで候補採用は保留。

## 比較表

|条件|指標|単位|基準|候補|候補−基準|
|---|---|---|---:|---:|---:|
|eight_2.6・#176（共通完走 0/24）|停止・未収束|回|24.0000|24.0000|+0.0000|
|eight_2.6・#176（共通完走 0/24）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|eight_2.6・#176（共通完走 0/24）|最大輪速|rpm|273.9300|400.9600|+127.0300|
|eight_2.6・#176（共通完走 0/24）|計画進捗|%|3.3700|7.9900|+4.6200|
|eight_2.6・#177（共通完走 0/24）|停止・未収束|回|24.0000|24.0000|+0.0000|
|eight_2.6・#177（共通完走 0/24）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|eight_2.6・#177（共通完走 0/24）|最大輪速|rpm|273.9300|407.4900|+133.5600|
|eight_2.6・#177（共通完走 0/24）|計画進捗|%|3.3700|7.4400|+4.0700|
|eight_2.8・#176（共通完走 0/24）|停止・未収束|回|24.0000|24.0000|+0.0000|
|eight_2.8・#176（共通完走 0/24）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|eight_2.8・#176（共通完走 0/24）|最大輪速|rpm|284.2100|400.9600|+116.7500|
|eight_2.8・#176（共通完走 0/24）|計画進捗|%|3.4200|7.9900|+4.5700|
|eight_2.8・#177（共通完走 0/24）|停止・未収束|回|24.0000|24.0000|+0.0000|
|eight_2.8・#177（共通完走 0/24）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|eight_2.8・#177（共通完走 0/24）|最大輪速|rpm|284.2100|407.4900|+123.2800|
|eight_2.8・#177（共通完走 0/24）|計画進捗|%|3.4200|7.4400|+4.0200|
|eight_3.2・#176（共通完走 0/24）|停止・未収束|回|24.0000|24.0000|+0.0000|
|eight_3.2・#176（共通完走 0/24）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|eight_3.2・#176（共通完走 0/24）|最大輪速|rpm|273.9300|400.9600|+127.0300|
|eight_3.2・#176（共通完走 0/24）|計画進捗|%|3.3800|7.9900|+4.6100|
|eight_3.2・#177（共通完走 0/24）|停止・未収束|回|24.0000|24.0000|+0.0000|
|eight_3.2・#177（共通完走 0/24）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|eight_3.2・#177（共通完走 0/24）|最大輪速|rpm|273.9300|407.4900|+133.5600|
|eight_3.2・#177（共通完走 0/24）|計画進捗|%|3.3800|7.4400|+4.0600|
|straight_900・#176（共通完走 0/24）|停止・未収束|回|24.0000|24.0000|+0.0000|
|straight_900・#176（共通完走 0/24）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|straight_900・#176（共通完走 0/24）|最大輪速|rpm|986.7000|1020.4000|+33.7000|
|straight_900・#176（共通完走 0/24）|計画進捗|%|5.6700|13.9600|+8.2900|
|straight_900・#176（共通完走 0/24）|開始2秒の横ずれRMS|mm|4.9020|7.9980|+3.0960|
|straight_900・#176（共通完走 0/24）|3輪の900 rpm維持時間|秒|0.0000|0.0000|+0.0000|
|straight_900・#176（共通完走 0/24）|巡航維持時間|秒|0.0050|0.0090|+0.0040|
|straight_900・#177（共通完走 0/24）|停止・未収束|回|24.0000|24.0000|+0.0000|
|straight_900・#177（共通完走 0/24）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|straight_900・#177（共通完走 0/24）|最大輪速|rpm|986.7000|990.5200|+3.8200|
|straight_900・#177（共通完走 0/24）|計画進捗|%|5.6700|12.4300|+6.7600|
|straight_900・#177（共通完走 0/24）|開始2秒の横ずれRMS|mm|4.9020|12.6790|+7.7770|
|straight_900・#177（共通完走 0/24）|3輪の900 rpm維持時間|秒|0.0000|0.0000|+0.0000|
|straight_900・#177（共通完走 0/24）|巡航維持時間|秒|0.0050|0.0010|-0.0040|
|all・#176（共通完走 0/96）|停止・未収束|回|96.0000|96.0000|+0.0000|
|all・#176（共通完走 0/96）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|all・#176（共通完走 0/96）|最大輪速|rpm|986.7000|1020.4000|+33.7000|
|all・#176（共通完走 0/96）|計画進捗|%|3.9600|9.4800|+5.5200|
|all・#176（共通完走 0/96）|開始2秒の横ずれRMS|mm|4.9020|7.9980|+3.0960|
|all・#177（共通完走 0/96）|停止・未収束|回|96.0000|96.0000|+0.0000|
|all・#177（共通完走 0/96）|うち終端時間切れ|回|0.0000|0.0000|+0.0000|
|all・#177（共通完走 0/96）|最大輪速|rpm|986.7000|990.5200|+3.8200|
|all・#177（共通完走 0/96）|計画進捗|%|3.9600|8.6900|+4.7300|
|all・#177（共通完走 0/96）|開始2秒の横ずれRMS|mm|4.9020|12.6790|+7.7770|

[試験条件と入力ハッシュ](../../../../tmp/straight-f405-lab-20261213-night/validation-contract.json)・[個別集計](../../../../tmp/straight-f405-lab-20261213-night/runs.json)・[時系列](../../../../tmp/straight-f405-lab-20261213-night/batches/)

## 固定比較の停止診断

**候補176・177の実機採用は保留し、まず現行制御器で「実機は終端に到達するのに、シムは序盤で停止する」差を検証する。**

**測定済み。** 12月11日の実機現行3走はすべて8の字の終端に到達した。横加速度上限2.6、2.8、3.2 m/s²の順に、終了時の**推定位置差**は11.92、2.30、6.92 mmだった。これは外部計測による真の位置誤差ではなく、`done`には収束待ち時間切れも含まれるため、3走すべてが収束したとはいえない。一方、F405推定入力のシムでは、現行・両候補とも8の字は各0/72走の完走で、すべて位置誤差で停止した。現行の各上限での停止時中央値は、F405推定位置と計画位置の距離が約152 mm、F405推定位置とPhysX位置の距離が約220～222 mmだった。後者は**シム内の不一致**であり、これだけでは接触・制御・推定のどれが原因かは決まらない。

**提案する比較は一つ：実機現行3走の同期ログを使った同一入力再生。** 各走を対応する上限・初期状態に合わせ、実機とシムの双方で比較できる開始後1秒を主区間として、次の入出力を同じ時刻で照合する。

| 切り分け対象 | 固定する入力 | 比較する出力 |
|---|---|---|
| 制御 | 実機の計画値、F405推定状態、制御周期 | 現行制御器が再計算した駆動指令と実機の記録指令 |
| 推定 | 実機の時刻付きセンサー入力と推定器初期状態 | シム側F405推定器が再計算した位置・姿勢と実機の記録推定値 |
| 接触を含む機体応答 | 実機の記録駆動指令をシムへ直接入力し、制御・推定の差を伝播させない | 車輪回転数と車体運動。車体運動はF405推定位置ではなく、同期した独立計測とPhysXで比較 |

**反証の基準。** 許容差はログの量子化、時刻同期誤差、計測精度から比較前に定める。同一入力でも指令または推定値が許容差を超えれば、「接触の差だけで説明できる」という仮説は棄却する。逆に両者が一致し、記録指令の再生で車輪回転数は合うのに車体運動がずれれば、接触を含む車輪―路面間の運動変換を優先して調べる。独立した車体計測がなければ、接触要因の判定は保留する。この比較では物理パラメータも150 mm・15°の停止条件も変更せず、完走率ではなく**どの入出力関係で実機との差が現れるか**を判定する。

## 追加実験の履歴

## 並列数の判断履歴

## 機械可読の試験条件と全測定値

summary は予定試験、probes は追加比較。source から条件別の結果を参照できる。

```json
{
  "summary": {
    "task_id": "curve_tracking",
    "profile": "f405_validation",
    "backend": "Isaac Lab CUDA 24",
    "status": "completed",
    "completed_runs": 288,
    "planned_runs": 288,
    "conditions": {
      "drive_contact": "cylinder",
      "friction": [
        0.25,
        0.3,
        0.35,
        0.4,
        0.45,
        0.65
      ],
      "feedback": "F405",
      "scoring": "PhysX",
      "curve_slowdown": true,
      "eight_radius_m": 0.8,
      "straight_m": 18,
      "guard_mm": 150,
      "guard_deg": 15,
      "figure_eight_profile": {
        "radius_limit_m": 3.5,
        "yaw_limit_deg": 10.0,
        "speed_limit_mps": 5.105088062083414,
        "rest_s": 1.5,
        "timeout_s": 34.97
      },
      "cruise_mps": 3.204424506661589,
      "wheel_radius_m": 0.034,
      "contact": "original_odom_convex_hull",
      "model_validation": "Reference only. The current controller must reproduce field logs before candidate selection.",
      "cruise": "longest continuous measured ±5% of planned 900 rpm (body and all 3 wheels separately) during planned >=99%, including stops",
      "scoring_sets": "all triples for stops, progress, cruise and worst rpm; first2_pairs for 2s prefix; common_success for full errors",
      "repeats": "planned: 4 different physical lanes per route and friction, no random seeds"
    },
    "by_friction": {
      "0.25": {
        "eight": {
          "pairs": 12,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 243.74,
              "progress_pct": 2.94
            },
            "176": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 295.33,
              "progress_pct": 4.04
            },
            "177": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 290.01,
              "progress_pct": 4.05
            }
          }
        },
        "straight_900": {
          "pairs": 4,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 458.9,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 4,
                "median": {
                  "s_m": 0.412,
                  "curvature_per_m": 0.0,
                  "lag_mm": 31.59,
                  "cross_mm": 2.35,
                  "odom_mm": 121.015,
                  "speed_mps": 1.151,
                  "planned_mps": 1.11,
                  "estimated_error_mm": 153.605
                }
              },
              "progress_pct": 2.35,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            },
            "176": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 989.0,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 2.738,
                  "curvature_per_m": 0.0,
                  "lag_mm": -372.92,
                  "cross_mm": 9.66,
                  "odom_mm": 531.0,
                  "speed_mps": 3.165,
                  "planned_mps": 2.865,
                  "estimated_error_mm": 155.08
                }
              },
              "progress_pct": 14.31,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            },
            "177": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 987.22,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 2.459,
                  "curvature_per_m": 0.0,
                  "lag_mm": -324.02,
                  "cross_mm": 6.035,
                  "odom_mm": 477.55,
                  "speed_mps": 3.058,
                  "planned_mps": 2.715,
                  "estimated_error_mm": 152.54
                }
              },
              "progress_pct": 12.12,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            }
          }
        }
      },
      "0.3": {
        "eight": {
          "pairs": 12,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 244.06,
              "progress_pct": 3.04
            },
            "176": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 316.03,
              "progress_pct": 5.74
            },
            "177": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 335.88,
              "progress_pct": 5.37
            }
          }
        },
        "straight_900": {
          "pairs": 4,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 475.8,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 4,
                "median": {
                  "s_m": 0.433,
                  "curvature_per_m": 0.0,
                  "lag_mm": 15.85,
                  "cross_mm": 2.05,
                  "odom_mm": 138.04,
                  "speed_mps": 1.228,
                  "planned_mps": 1.14,
                  "estimated_error_mm": 153.5
                }
              },
              "progress_pct": 2.42,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            },
            "176": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 990.39,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 3.093,
                  "curvature_per_m": 0.0,
                  "lag_mm": -513.125,
                  "cross_mm": 16.78,
                  "odom_mm": 667.615,
                  "speed_mps": 3.356,
                  "planned_mps": 3.045,
                  "estimated_error_mm": 154.295
                }
              },
              "progress_pct": 16.54,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            },
            "177": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 985.99,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 3.0,
                  "curvature_per_m": 0.0,
                  "lag_mm": -510.88,
                  "cross_mm": 11.34,
                  "odom_mm": 667.715,
                  "speed_mps": 3.333,
                  "planned_mps": 3.0,
                  "estimated_error_mm": 155.54
                }
              },
              "progress_pct": 13.8,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            }
          }
        }
      },
      "0.35": {
        "eight": {
          "pairs": 12,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 254.31,
              "progress_pct": 3.32
            },
            "176": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 383.43,
              "progress_pct": 10.23
            },
            "177": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 383.29,
              "progress_pct": 9.88
            }
          }
        },
        "straight_900": {
          "pairs": 4,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 464.49,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 4,
                "median": {
                  "s_m": 0.433,
                  "curvature_per_m": 0.0,
                  "lag_mm": 8.705,
                  "cross_mm": 2.04,
                  "odom_mm": 144.885,
                  "speed_mps": 1.264,
                  "planned_mps": 1.14,
                  "estimated_error_mm": 154.8
                }
              },
              "progress_pct": 2.29,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            },
            "176": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 1003.28,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 3.405,
                  "curvature_per_m": 0.0,
                  "lag_mm": -560.945,
                  "cross_mm": 14.245,
                  "odom_mm": 711.785,
                  "speed_mps": 3.37,
                  "planned_mps": 3.147,
                  "estimated_error_mm": 152.43
                }
              },
              "progress_pct": 18.06,
              "cruise_s": 0.005,
              "wheel_cruise_s": 0.0
            },
            "177": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 987.93,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 3.158,
                  "curvature_per_m": 0.0,
                  "lag_mm": -546.885,
                  "cross_mm": 7.39,
                  "odom_mm": 698.105,
                  "speed_mps": 3.356,
                  "planned_mps": 3.072,
                  "estimated_error_mm": 151.65
                }
              },
              "progress_pct": 16.48,
              "cruise_s": 0.005,
              "wheel_cruise_s": 0.0
            }
          }
        }
      },
      "0.4": {
        "eight": {
          "pairs": 12,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 264.15,
              "progress_pct": 3.27
            },
            "176": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 389.69,
              "progress_pct": 11.2
            },
            "177": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 386.2,
              "progress_pct": 11.25
            }
          }
        },
        "straight_900": {
          "pairs": 4,
          "common_success": 0,
          "first2_pairs": 1,
          "arms": {
            "current": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 983.08,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 1,
                "median": {
                  "s_m": 0.6,
                  "curvature_per_m": 0.0,
                  "lag_mm": -15.355,
                  "cross_mm": 3.31,
                  "odom_mm": 167.865,
                  "speed_mps": 1.518,
                  "planned_mps": 1.335,
                  "estimated_error_mm": 152.5
                }
              },
              "first2_cross_rms_mm": 3.014,
              "progress_pct": 7.27,
              "cruise_s": 0.02,
              "wheel_cruise_s": 0.0
            },
            "176": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 990.43,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 3.132,
                  "curvature_per_m": 0.0,
                  "lag_mm": -550.495,
                  "cross_mm": 8.035,
                  "odom_mm": 710.045,
                  "speed_mps": 3.317,
                  "planned_mps": 3.042,
                  "estimated_error_mm": 153.645
                }
              },
              "first2_cross_rms_mm": 7.169,
              "progress_pct": 14.37,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            },
            "177": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 988.04,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 3.437,
                  "curvature_per_m": 0.0,
                  "lag_mm": -596.495,
                  "cross_mm": 30.035,
                  "odom_mm": 748.955,
                  "speed_mps": 3.418,
                  "planned_mps": 3.147,
                  "estimated_error_mm": 151.735
                }
              },
              "first2_cross_rms_mm": 16.147,
              "progress_pct": 19.89,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            }
          }
        }
      },
      "0.45": {
        "eight": {
          "pairs": 12,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 252.06,
              "progress_pct": 3.4
            },
            "176": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 400.96,
              "progress_pct": 12.07
            },
            "177": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 407.49,
              "progress_pct": 8.92
            }
          }
        },
        "straight_900": {
          "pairs": 4,
          "common_success": 0,
          "first2_pairs": 1,
          "arms": {
            "current": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 986.7,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 1.869,
                  "curvature_per_m": 0.0,
                  "lag_mm": -127.73,
                  "cross_mm": 8.33,
                  "odom_mm": 280.07,
                  "speed_mps": 2.341,
                  "planned_mps": 2.19,
                  "estimated_error_mm": 152.52
                }
              },
              "first2_cross_rms_mm": 6.79,
              "progress_pct": 10.24,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            },
            "176": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 996.31,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 2.201,
                  "curvature_per_m": 0.0,
                  "lag_mm": -319.925,
                  "cross_mm": 18.525,
                  "odom_mm": 475.325,
                  "speed_mps": 2.317,
                  "planned_mps": 2.097,
                  "estimated_error_mm": 153.915
                }
              },
              "first2_cross_rms_mm": 8.826,
              "progress_pct": 12.77,
              "cruise_s": 0.01,
              "wheel_cruise_s": 0.0
            },
            "177": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 990.52,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 0.347,
                  "curvature_per_m": 0.0,
                  "lag_mm": -52.245,
                  "cross_mm": 18.29,
                  "odom_mm": 207.91,
                  "speed_mps": 1.269,
                  "planned_mps": 1.02,
                  "estimated_error_mm": 154.575
                }
              },
              "first2_cross_rms_mm": 9.212,
              "progress_pct": 6.63,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            }
          }
        }
      },
      "0.65": {
        "eight": {
          "pairs": 12,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 284.21,
              "progress_pct": 4.38
            },
            "176": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 265.63,
              "progress_pct": 4.67
            },
            "177": {
              "stops": 12,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 12
              },
              "worst_rpm": 285.55,
              "progress_pct": 5.17
            }
          }
        },
        "straight_900": {
          "pairs": 4,
          "common_success": 0,
          "first2_pairs": 0,
          "arms": {
            "current": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 984.23,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 1.365,
                  "curvature_per_m": 0.0,
                  "lag_mm": -113.55,
                  "cross_mm": 18.465,
                  "odom_mm": 269.09,
                  "speed_mps": 2.195,
                  "planned_mps": 1.95,
                  "estimated_error_mm": 152.475
                }
              },
              "progress_pct": 9.42,
              "cruise_s": 0.01,
              "wheel_cruise_s": 0.0
            },
            "176": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 1020.4,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 0.378,
                  "curvature_per_m": 0.0,
                  "lag_mm": -60.345,
                  "cross_mm": 2.835,
                  "odom_mm": 211.7,
                  "speed_mps": 1.296,
                  "planned_mps": 1.065,
                  "estimated_error_mm": 153.175
                }
              },
              "progress_pct": 7.7,
              "cruise_s": 0.04,
              "wheel_cruise_s": 0.0
            },
            "177": {
              "stops": 4,
              "settle_timeouts": 0,
              "reasons": {
                "position error": 4
              },
              "worst_rpm": 982.39,
              "guard": {
                "position_stops": 4,
                "lag_over_abs_cross": 0,
                "median": {
                  "s_m": 0.367,
                  "curvature_per_m": 0.0,
                  "lag_mm": -56.89,
                  "cross_mm": 28.85,
                  "odom_mm": 214.075,
                  "speed_mps": 1.272,
                  "planned_mps": 1.05,
                  "estimated_error_mm": 152.415
                }
              },
              "progress_pct": 5.67,
              "cruise_s": 0.0,
              "wheel_cruise_s": 0.0
            }
          }
        }
      }
    },
    "field_reproduction": {
      "eight_2.6": {
        "runs": 24,
        "arrivals": 0,
        "first1_runs": 24,
        "median_overlap_s": 1.12,
        "median_first1_xy_rms_mm": 59.545,
        "median_first1_wheel_abs_rms_rpm": 19.86
      },
      "eight_2.8": {
        "runs": 24,
        "arrivals": 0,
        "first1_runs": 24,
        "median_overlap_s": 1.14,
        "median_first1_xy_rms_mm": 58.975,
        "median_first1_wheel_abs_rms_rpm": 20.95
      },
      "eight_3.2": {
        "runs": 24,
        "arrivals": 0,
        "first1_runs": 24,
        "median_overlap_s": 1.13,
        "median_first1_xy_rms_mm": 60.945,
        "median_first1_wheel_abs_rms_rpm": 20.505
      }
    },
    "candidate_pairs": {},
    "comparison": {
      "eight_2.6": {
        "pairs": 24,
        "common_success": 0,
        "first2_pairs": 0,
        "arms": {
          "current": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 273.93,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.314,
                "curvature_per_m": 1.141,
                "lag_mm": -70.175,
                "cross_mm": 4.02,
                "odom_mm": 220.81,
                "speed_mps": 0.79,
                "planned_mps": 0.56,
                "estimated_error_mm": 151.585
              }
            },
            "progress_pct": 3.37
          },
          "176": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 400.96,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.801,
                "curvature_per_m": 1.34,
                "lag_mm": -241.98,
                "cross_mm": 227.825,
                "odom_mm": 489.93,
                "speed_mps": 1.162,
                "planned_mps": 0.889,
                "estimated_error_mm": 153.17
              }
            },
            "progress_pct": 7.99
          },
          "177": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 407.49,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.624,
                "curvature_per_m": 1.369,
                "lag_mm": -241.445,
                "cross_mm": 165.625,
                "odom_mm": 448.56,
                "speed_mps": 1.056,
                "planned_mps": 0.79,
                "estimated_error_mm": 152.185
              }
            },
            "progress_pct": 7.44
          }
        }
      },
      "eight_2.8": {
        "pairs": 24,
        "common_success": 0,
        "first2_pairs": 0,
        "arms": {
          "current": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 284.21,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.325,
                "curvature_per_m": 1.249,
                "lag_mm": -71.025,
                "cross_mm": 4.075,
                "odom_mm": 222.32,
                "speed_mps": 0.795,
                "planned_mps": 0.57,
                "estimated_error_mm": 152.41
              }
            },
            "progress_pct": 3.42
          },
          "176": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 400.96,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.801,
                "curvature_per_m": 1.34,
                "lag_mm": -241.98,
                "cross_mm": 227.825,
                "odom_mm": 489.93,
                "speed_mps": 1.162,
                "planned_mps": 0.889,
                "estimated_error_mm": 153.17
              }
            },
            "progress_pct": 7.99
          },
          "177": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 407.49,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.624,
                "curvature_per_m": 1.369,
                "lag_mm": -241.445,
                "cross_mm": 165.625,
                "odom_mm": 448.56,
                "speed_mps": 1.056,
                "planned_mps": 0.79,
                "estimated_error_mm": 152.185
              }
            },
            "progress_pct": 7.44
          }
        }
      },
      "eight_3.2": {
        "pairs": 24,
        "common_success": 0,
        "first2_pairs": 0,
        "arms": {
          "current": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 273.93,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.319,
                "curvature_per_m": 1.033,
                "lag_mm": -67.915,
                "cross_mm": 2.88,
                "odom_mm": 220.29,
                "speed_mps": 0.793,
                "planned_mps": 0.565,
                "estimated_error_mm": 152.22
              }
            },
            "progress_pct": 3.38
          },
          "176": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 400.96,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.801,
                "curvature_per_m": 1.34,
                "lag_mm": -241.98,
                "cross_mm": 227.825,
                "odom_mm": 489.93,
                "speed_mps": 1.162,
                "planned_mps": 0.889,
                "estimated_error_mm": 153.17
              }
            },
            "progress_pct": 7.99
          },
          "177": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 407.49,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 0.624,
                "curvature_per_m": 1.369,
                "lag_mm": -241.445,
                "cross_mm": 165.625,
                "odom_mm": 448.56,
                "speed_mps": 1.056,
                "planned_mps": 0.79,
                "estimated_error_mm": 152.185
              }
            },
            "progress_pct": 7.44
          }
        }
      },
      "straight_900": {
        "pairs": 24,
        "common_success": 0,
        "first2_pairs": 2,
        "arms": {
          "current": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 986.7,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 13,
              "median": {
                "s_m": 0.468,
                "curvature_per_m": 0.0,
                "lag_mm": 4.09,
                "cross_mm": 2.63,
                "odom_mm": 147.97,
                "speed_mps": 1.278,
                "planned_mps": 1.185,
                "estimated_error_mm": 153.425
              }
            },
            "first2_cross_rms_mm": 4.902,
            "progress_pct": 5.67,
            "cruise_s": 0.005,
            "wheel_cruise_s": 0.0
          },
          "176": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 1020.4,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 2.911,
                "curvature_per_m": 0.0,
                "lag_mm": -436.34,
                "cross_mm": 14.245,
                "odom_mm": 590.33,
                "speed_mps": 3.285,
                "planned_mps": 2.955,
                "estimated_error_mm": 153.61
              }
            },
            "first2_cross_rms_mm": 7.998,
            "progress_pct": 13.96,
            "cruise_s": 0.009,
            "wheel_cruise_s": 0.0
          },
          "177": {
            "stops": 24,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 24
            },
            "worst_rpm": 990.52,
            "guard": {
              "position_stops": 24,
              "lag_over_abs_cross": 0,
              "median": {
                "s_m": 2.941,
                "curvature_per_m": 0.0,
                "lag_mm": -474.76,
                "cross_mm": 15.43,
                "odom_mm": 628.855,
                "speed_mps": 3.333,
                "planned_mps": 2.97,
                "estimated_error_mm": 152.415
              }
            },
            "first2_cross_rms_mm": 12.679,
            "progress_pct": 12.43,
            "cruise_s": 0.001,
            "wheel_cruise_s": 0.0
          }
        }
      },
      "all": {
        "pairs": 96,
        "common_success": 0,
        "first2_pairs": 2,
        "arms": {
          "current": {
            "stops": 96,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 96
            },
            "worst_rpm": 986.7,
            "first2_cross_rms_mm": 4.902,
            "progress_pct": 3.96
          },
          "176": {
            "stops": 96,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 96
            },
            "worst_rpm": 1020.4,
            "first2_cross_rms_mm": 7.998,
            "progress_pct": 9.48
          },
          "177": {
            "stops": 96,
            "settle_timeouts": 0,
            "reasons": {
              "position error": 96
            },
            "worst_rpm": 990.52,
            "first2_cross_rms_mm": 12.679,
            "progress_pct": 8.69
          }
        }
      }
    }
  },
  "probes": [],
  "reviews": [
    {
      "at": "2026-12-13T00:05:00.364080+09:00",
      "status": "running",
      "runs": 96,
      "delta_runs": 96,
      "summary_updated": 1797087879.1040673,
      "fingerprint": "8689834044484efef30df3194d41633bcbba81bc521c26d25f80d491821a0a3b",
      "model": "gpt-6.2-sol",
      "review": "現行の実機再現：8の字の各設定で0/6到達（実機は3/3到達、うち2走は終端位置差>6 mm）。初秒の位置RMS中央値59.5–61.3 mm。実機再現まで候補採用保留。\n\n96/288走。摩擦係数0.25–0.65、8の字（半径0.8 m）・直線18 m（900 rpm）。現行/176/177は比較24組で各24件が位置停止、収束タイムアウト0。共通完走・共通2秒走行とも0。全組集計で直線の車輪巡航維持は全設定0秒。8の字の停止例では物理横ずれ中央値が現行1.6–6.4 mmに対し候補120–232 mm、F405–PhysX推定誤差も213–235→399–494 mmに悪化。計画–F405距離は別の停止判定量（約150 mm）。8の字のプロファイルヨー10°は全走で開始時から範囲外で、追従器のヨー差15°とは別。\n\n次の反証：現行の初秒差は時刻ずれか。実機・シムの指令開始を揃え、位置・車輪RMSが縮まらなければ棄却。接触形状・物理値・停止条件は固定。",
      "api": "ok"
    },
    {
      "at": "2026-12-13T00:15:00.380958+09:00",
      "status": "completed",
      "runs": 288,
      "delta_runs": 192,
      "summary_updated": 1797088387.539778,
      "fingerprint": "9a0e25a09497eef589b0c7610de2c842ff6a263aacc2717c63b3d99b0b7bb265",
      "diagnostic_api": "ok",
      "model": "gpt-6.2-sol",
      "review": "現行の実機再現は未達。実機の8の字は3/3到達（2走は終端位置差>6 mm）だが、シムは各設定0/24。初秒RMS中央値は位置59–61 mm、車輪20–21 rpm。\n\n全288走（摩擦係数0.25–0.65、8の字半径0.8 m、直線18 m・900 rpm）。現行/176/177は各96/96走で位置停止、収束タイムアウト0、共通完走0。直線の車輪巡航は全条件0秒。共通2秒は直線2組のみで、横ずれRMSは4.9/8.0/12.7 mm。\n\n8の字の停止例の中央値は、物理横ずれが現行3–4→候補166–228 mm、F405–PhysX推定誤差が220–222→449–490 mmに悪化。停止判定のF405–計画距離（約150 mm）とは別。プロファイルのヨーは全走で開始時から10°範囲外で、追従器のヨー差15°とは別。\n\n候補採用は保留。接触形状・物理値・停止条件を固定し、実機とシムの指令開始を揃えても初秒の位置・車輪RMSが縮まらなければ、時刻ずれ仮説を棄却する。",
      "api": "ok"
    }
  ],
  "cutoff": true,
  "fixed-diagnostic.json": {
    "trigger": "both_candidates_stopped_on_all_eights",
    "model": "gpt-6.2-astra",
    "review": "**候補176・177の実機採用は保留し、まず現行制御器で「実機は終端に到達するのに、シムは序盤で停止する」差を検証する。**\n\n**測定済み。** 12月11日の実機現行3走はすべて8の字の終端に到達した。横加速度上限2.6、2.8、3.2 m/s²の順に、終了時の**推定位置差**は11.92、2.30、6.92 mmだった。これは外部計測による真の位置誤差ではなく、`done`には収束待ち時間切れも含まれるため、3走すべてが収束したとはいえない。一方、F405推定入力のシムでは、現行・両候補とも8の字は各0/72走の完走で、すべて位置誤差で停止した。現行の各上限での停止時中央値は、F405推定位置と計画位置の距離が約152 mm、F405推定位置とPhysX位置の距離が約220～222 mmだった。後者は**シム内の不一致**であり、これだけでは接触・制御・推定のどれが原因かは決まらない。\n\n**提案する比較は一つ：実機現行3走の同期ログを使った同一入力再生。** 各走を対応する上限・初期状態に合わせ、実機とシムの双方で比較できる開始後1秒を主区間として、次の入出力を同じ時刻で照合する。\n\n| 切り分け対象 | 固定する入力 | 比較する出力 |\n|---|---|---|\n| 制御 | 実機の計画値、F405推定状態、制御周期 | 現行制御器が再計算した駆動指令と実機の記録指令 |\n| 推定 | 実機の時刻付きセンサー入力と推定器初期状態 | シム側F405推定器が再計算した位置・姿勢と実機の記録推定値 |\n| 接触を含む機体応答 | 実機の記録駆動指令をシムへ直接入力し、制御・推定の差を伝播させない | 車輪回転数と車体運動。車体運動はF405推定位置ではなく、同期した独立計測とPhysXで比較 |\n\n**反証の基準。** 許容差はログの量子化、時刻同期誤差、計測精度から比較前に定める。同一入力でも指令または推定値が許容差を超えれば、「接触の差だけで説明できる」という仮説は棄却する。逆に両者が一致し、記録指令の再生で車輪回転数は合うのに車体運動がずれれば、接触を含む車輪―路面間の運動変換を優先して調べる。独立した車体計測がなければ、接触要因の判定は保留する。この比較では物理パラメータも150 mm・15°の停止条件も変更せず、完走率ではなく**どの入出力関係で実機との差が現れるか**を判定する。",
    "api": "ok"
  },
  "run-manifest.json": {
    "schema_version": 1,
    "enabled": true,
    "task_id": "curve_tracking",
    "duration_minutes": 360,
    "model_ver": "nominal",
    "fw_ver": null,
    "search_engine": "fixed",
    "follow_up_tasks": [],
    "started_at": "2026-12-13T00:00:00.325228+09:00",
    "deadline": "2026-12-13T06:00:00+09:00"
  }
}
```
