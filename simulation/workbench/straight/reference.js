const straightReferences = [
  {
    "schema_version": 2,
    "trials": [
      {
        "name": "roundtrip_35cm",
        "trial": 0,
        "wheel_rpm": 20,
        "leg_m": 0.35,
        "completed": true
      }
    ],
    "straight_evaluation": [
      {
        "trial": 0,
        "name": "roundtrip_35cm",
        "stages": [
          {
            "stage": "outbound",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 345.99992426998415,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.06790823922204936,
              "unit": "deg"
            },
            "lateral": {
              "status": "observed",
              "value": -0.2894903829606649,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observed",
              "value": -0.04881244653850558,
              "unit": "deg"
            }
          },
          {
            "stage": "turnaround",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 343.99992470772986,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.07790823922206869,
              "unit": "deg"
            },
            "lateral": {
              "status": "observed",
              "value": -0.2529158341906257,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observed",
              "value": -0.06809104323437509,
              "unit": "deg"
            }
          },
          {
            "stage": "return",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 4.999998905635609,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.0979082392220505,
              "unit": "deg"
            },
            "lateral": {
              "status": "observed",
              "value": -0.05086323703928919,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observed",
              "value": -0.06162199851502237,
              "unit": "deg"
            }
          },
          {
            "stage": "return_settled",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 2.9999993433813654,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.0979082392220505,
              "unit": "deg"
            },
            "lateral": {
              "status": "observed",
              "value": -0.06109790121144876,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observed",
              "value": -0.05686780077795106,
              "unit": "deg"
            }
          }
        ]
      }
    ],
    "simsync": {
      "source": "PhysX",
      "case": "roundtrip_35cm",
      "runner": "ad76bab70f3cf148cd2a025c12d7f620d64d8e29"
    }
  },
  {
    "schema_version": 2,
    "trials": [
      {
        "name": "one_scan_45cm",
        "trial": 0,
        "wheel_rpm": 20,
        "leg_m": 0.45,
        "completed": true
      }
    ],
    "straight_evaluation": [
      {
        "trial": 0,
        "name": "one_scan_45cm",
        "stages": [
          {
            "stage": "outbound",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 445.99990238269635,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.07790823922206869,
              "unit": "deg"
            },
            "lateral": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "deg"
            }
          },
          {
            "stage": "turnaround",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 448.9999017260777,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.07790823922206869,
              "unit": "deg"
            },
            "lateral": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "deg"
            }
          },
          {
            "stage": "return",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 4.999998905635609,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.08790823922205959,
              "unit": "deg"
            },
            "lateral": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "deg"
            }
          },
          {
            "stage": "return_settled",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 2.9999993433813654,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.08790823922205959,
              "unit": "deg"
            },
            "lateral": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "deg"
            }
          }
        ]
      }
    ],
    "simsync": {
      "source": "PhysX",
      "case": "one_scan_45cm",
      "runner": "ad76bab70f3cf148cd2a025c12d7f620d64d8e29"
    }
  },
  {
    "schema_version": 2,
    "trials": [
      {
        "name": "two_scans_at_turn",
        "trial": 0,
        "wheel_rpm": 20,
        "leg_m": 0.45,
        "completed": false
      }
    ],
    "straight_evaluation": [
      {
        "trial": 0,
        "name": "two_scans_at_turn",
        "stages": [
          {
            "stage": "outbound",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 445.99990238269635,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.07790823922206869,
              "unit": "deg"
            },
            "lateral": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "deg"
            }
          },
          {
            "stage": "turnaround",
            "status": "complete",
            "forward": {
              "status": "observed",
              "value": 447.499902054387,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.07790823922206869,
              "unit": "deg"
            },
            "lateral": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observation_unavailable",
              "value": null,
              "unit": "deg"
            }
          },
          {
            "stage": "return",
            "status": "not_started",
            "forward": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            },
            "lateral": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            }
          },
          {
            "stage": "return_settled",
            "status": "not_started",
            "forward": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            },
            "lateral": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            }
          }
        ]
      }
    ],
    "simsync": {
      "source": "PhysX",
      "case": "two_scans_at_turn",
      "runner": "ad76bab70f3cf148cd2a025c12d7f620d64d8e29"
    }
  },
  {
    "schema_version": 2,
    "trials": [
      {
        "name": "obstacle_ahead",
        "trial": 0,
        "wheel_rpm": 20,
        "leg_m": 0.35,
        "completed": false
      }
    ],
    "straight_evaluation": [
      {
        "trial": 0,
        "name": "obstacle_ahead",
        "stages": [
          {
            "stage": "outbound",
            "status": "leg_incomplete",
            "forward": {
              "status": "observed",
              "value": 150.99996695019541,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "observed",
              "value": -0.057908239222058455,
              "unit": "deg"
            },
            "lateral": {
              "status": "observed",
              "value": -0.25780396824477414,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "observed",
              "value": -0.0245086462475399,
              "unit": "deg"
            }
          },
          {
            "stage": "turnaround",
            "status": "stage_unavailable",
            "forward": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            },
            "lateral": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            }
          },
          {
            "stage": "return",
            "status": "not_started",
            "forward": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            },
            "lateral": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            }
          },
          {
            "stage": "return_settled",
            "status": "not_started",
            "forward": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "relative_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            },
            "lateral": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "mm"
            },
            "wall_yaw": {
              "status": "stage_unavailable",
              "value": null,
              "unit": "deg"
            }
          }
        ]
      }
    ],
    "simsync": {
      "source": "PhysX",
      "case": "obstacle_ahead",
      "runner": "ad76bab70f3cf148cd2a025c12d7f620d64d8e29"
    }
  },
  {
    "schema_version": 2,
    "simsync": {
      "source": "PhysX",
      "case": "surveyed_stock",
      "runner": "ad76bab70f3cf148cd2a025c12d7f620d64d8e29"
    },
    "trials": [
      {
        "trial": 0,
        "wheel_rpm": 20,
        "leg_m": 0.35,
        "completed": true,
        "name": "11/24 計画・標準"
      }
    ],
    "straight_evaluation": [
      {
        "trial": 0,
        "name": "11/24 計画・標準",
        "stages": [
          {
            "stage": "outbound",
            "status": "complete",
            "forward": {
              "value": 345.99999999112435,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 16.045612823263156,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.0004103929723555666,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": -0.010084493305328124,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "turnaround",
            "status": "complete",
            "forward": {
              "value": 348.9999999910474,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 16.210015433952396,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.0004103929723555666,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": -0.012646003224432434,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "return",
            "status": "complete",
            "forward": {
              "value": 4.999999999871739,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 0.6983186393093352,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": -0.00958960702766376,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": -0.010363890099114315,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "return_settled",
            "status": "complete",
            "forward": {
              "value": 2.9999928372144495,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 0.7815395907466716,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": -0.019589607027654665,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": -0.01971758069231555,
              "unit": "deg",
              "status": "observed"
            }
          }
        ]
      }
    ]
  },
  {
    "schema_version": 2,
    "simsync": {
      "source": "PhysX",
      "case": "surveyed_candidate",
      "runner": "ad76bab70f3cf148cd2a025c12d7f620d64d8e29"
    },
    "trials": [
      {
        "trial": 0,
        "wheel_rpm": 20,
        "leg_m": 0.35,
        "completed": true,
        "name": "11/24 計画・候補"
      }
    ],
    "straight_evaluation": [
      {
        "trial": 0,
        "name": "11/24 計画・候補",
        "stages": [
          {
            "stage": "outbound",
            "status": "complete",
            "forward": {
              "value": 345.99999999706637,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 16.015258518020747,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.000235938672346947,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": -0.006815809829390673,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "turnaround",
            "status": "complete",
            "forward": {
              "value": 348.99999999704096,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 16.217887764883308,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.000235938672346947,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": -0.009662732690060238,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "return",
            "status": "complete",
            "forward": {
              "value": 4.999999999957607,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 0.6653347065853434,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.000235938672346947,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.002592959198096878,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "return_settled",
            "status": "complete",
            "forward": {
              "value": 2.999995882067899,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 0.6908123481492723,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.000235938672346947,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": -0.001876430453762623,
              "unit": "deg",
              "status": "observed"
            }
          }
        ]
      }
    ]
  },
  {
    "schema_version": 2,
    "simsync": {
      "source": "PhysX",
      "case": "surveyed_stock_lowered",
      "runner": "ad76bab70f3cf148cd2a025c12d7f620d64d8e29",
      "inverted": true,
      "sensor_mount_body_m": [
        0.275,
        0.0
      ],
      "scan_height_m": 0.039799999999999995
    },
    "trials": [
      {
        "trial": 0,
        "wheel_rpm": 20,
        "leg_m": 0.35,
        "completed": true,
        "name": "低位置反転・標準"
      }
    ],
    "straight_evaluation": [
      {
        "trial": 0,
        "name": "低位置反転・標準",
        "stages": [
          {
            "stage": "outbound",
            "status": "complete",
            "forward": {
              "value": 345.9999999627701,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 15.772591994557052,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.07084051400161684,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.05574603893336416,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "turnaround",
            "status": "complete",
            "forward": {
              "value": 303.99999996728945,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 13.480427755192537,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.07084051400161684,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.06866556414786373,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "return",
            "status": "complete",
            "forward": {
              "value": 4.000014669306335,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": -0.3262183247558754,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.060840514001625934,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.059943514411969545,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "return_settled",
            "status": "complete",
            "forward": {
              "value": 44.000014665002304,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 1.3504068992289397,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.060840514001625934,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.06590740992072597,
              "unit": "deg",
              "status": "observed"
            }
          }
        ]
      }
    ]
  },
  {
    "schema_version": 2,
    "simsync": {
      "source": "PhysX",
      "case": "surveyed_candidate_lowered",
      "runner": "ad76bab70f3cf148cd2a025c12d7f620d64d8e29",
      "inverted": true,
      "sensor_mount_body_m": [
        0.275,
        0.0
      ],
      "scan_height_m": 0.039799999999999995
    },
    "trials": [
      {
        "trial": 0,
        "wheel_rpm": 20,
        "leg_m": 0.35,
        "completed": true,
        "name": "低位置反転・候補"
      }
    ],
    "straight_evaluation": [
      {
        "trial": 0,
        "name": "低位置反転・候補",
        "stages": [
          {
            "stage": "outbound",
            "status": "complete",
            "forward": {
              "value": 345.9999999627701,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 15.863028127822966,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.060840514001625934,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.049279187053684836,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "turnaround",
            "status": "complete",
            "forward": {
              "value": 303.99999996728945,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 13.567484520700113,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.060840514001625934,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.06216936743913948,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "return",
            "status": "complete",
            "forward": {
              "value": 4.000014669306335,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": -0.3404760566782579,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.05084051400163503,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.05204478957557512,
              "unit": "deg",
              "status": "observed"
            }
          },
          {
            "stage": "return_settled",
            "status": "complete",
            "forward": {
              "value": 43.99999999526557,
              "unit": "mm",
              "status": "observed"
            },
            "lateral": {
              "value": 1.3970447213174086,
              "unit": "mm",
              "status": "observed"
            },
            "relative_yaw": {
              "value": 0.05084051400163503,
              "unit": "deg",
              "status": "observed"
            },
            "wall_yaw": {
              "value": 0.057459410380431564,
              "unit": "deg",
              "status": "observed"
            }
          }
        ]
      }
    ]
  }
];
