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
  }
];
