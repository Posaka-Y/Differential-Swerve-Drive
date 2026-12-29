# M3508とC620の位置検出・速度推定　2026-12-20

[再現誤差の比較](response.html) · [全候補・局別結果](estimates.json) · [再現コード](../../../tools/fullrate/c620_estimator.py) · [実走条件](../../../docs/testing/V3_RPM_TRIALS.md) · [次数と位相の集計](../four-speeds-20261220/README.md)

## 確認できた構成

- [DJI M3508 P19 User Guide V1.0、pp.2–7](https://cdn-hz.robomaster.com/robomasters/public/document/RoboMaster%20M3508%20P19%20Brushless%20DC%20Gear%20Motor%20V1.0.pdf) は三相駆動、内蔵の位置・温度センサー、校正情報の保存、7極対、減速比3591/187（約19.2032）を明記。24 V、相抵抗0.194 Ω、相インダクタンス0.097 mH、機械時定数49 ms。L/Rは約0.5 ms。これは巻線の単純な電気時定数で、速度推定や電流ループの応答時間とは異なる。カタログのトルク定数0.3 N·m/Aをローターの定数として再度減速比倍しない。接地状態の慣性・摩擦は別途同定する。
- [DJI C620製品説明](https://store.dji.com/product/rm-c620-brushless-dc-motor-speed-controller?vid=32491) は32ビット制御チップとFOC。[C620 User Guide V1.01、pp.13–17](https://cdn-hz.robomaster.com/robomasters/public/document/RoboMaster%20C620%20Brushless%20DC%20Motor%20Speed%20Controller%20V1.01.pdf) は交換時の位置センサー校正、CAN指令0x200/0x1FF、±16384とトルク電流±20 Aの対応、返信0x200＋IDを示す。返信バイト0–1はローター機械角0〜8191、2–3はローターrpm、4–5はトルク電流、6は温度、7は未使用。送信既定1 kHz、変更可能。角度コード幅は約0.044°。物理角度精度や内部ADCのビット数はこれだけでは分からない。
- 一般的なFOCではローター電気角に沿って電流を磁束方向とトルク方向に分解し、電流制御から三相駆動を得る。本機は駆動G474側で速度PI・加速度FF・電流制限を実行し、C620へ電流指令を送る。C620のPWM入力モードの速度特性をここに転用しない。電流返信の尺度、内部PWM・ADC周期、電流制御ゲイン、MCU・センサー品番、スロット数、速度演算式は今回の公式資料では確定できなかった。

## 位置センサーについての証拠と限界

[ODrive利用者による波形観察](https://discourse.odriverobotics.com/t/odrive-with-dji-rm-m3508-p19/2702)と[同機の信号についての報告](https://discourse.odriverobotics.com/t/sin-cos-encoder/711)には2本のアナログ信号と1回転中に7回交差するという記述がある。交差数だけで周期数は決めない。[Kdrive V2の実機記事](https://knepi.com/2026/12/13/%E3%80%90jlcpcb-%E6%8F%90%E4%BE%9B%E3%80%91%E3%83%AD%E3%83%9C%E3%82%B3%E3%83%B3%E7%94%A8foc%E3%83%A2%E3%82%BF%E3%83%89%E3%83%A9%E3%80%8Ckdrive-v2%E3%80%8D%E3%82%92pcba%E3%81%A7%E4%BD%9C%E3%81%A3/)はM3508内蔵SIN/COSをADCで直接読み、別ドライバで無負荷駆動したと報告。[RoboMotor](https://github.com/baoqi-zhong/RoboMotor)のM3508用基板もSin/Cos対応。これらはM3508のセンサー信号に関する第三者証拠。純正C620の実装を公開したものではない。7ピンの全割当、磁石の配置やホール素子数を確定できる分解資料は得られず、他型式の構成は流用していない。

仮に電気角 φ=7θ に対応する直交波形から atan2 で角度を得る場合、角度誤差の一次近似は cosφ·δsin − sinφ·δcos。オフセットで電気1次、振幅差で2次、3次の波形歪みは位相や極性により2次や4次に現れ得る。例えばsin側だけに εsin(3φ) が加われば角度誤差は ε[sin(4φ)+sin(2φ)]/2。機械角では7、14、28次に対応する。電気角だけでは7つの磁極対のどれかは決まらず、起動時の機械角決定法は未確認。[Kuntzほか、角度演算の高調波解析](https://www.sciencedirect.com/science/article/pii/S0924424722002230)と[エンコーダ信号誤差のオンライン推定](https://www.mdpi.com/2075-1702/5/1/1)参照。

機械角の誤差を A sin(kθ) rad とすると、微分由来の速度誤差は A k ω cos(kθ)。角度の小さな歪みが高次ほど速度に強く出る。実際の回転むらや電流制御によるトルク変動も区別が必要。[コギングの基本周期](https://2022.help.altair.com/2022.2/FluxMotor/pdfUserGuides/MotorFactory_2022.1_SMPM_IOR_3PH_Test_Characterization.pdf#page=11)には極数とスロット数が関係する。14極だけで14次・28次の原因をコギングと特定できない。

## CANの角度から返信rpmを再現する

DEV6の[全区間ログ](../../../tools/fullrate/fullrate.h)では1 ms枠内の角度とrpmを同じモーターごとに取り出せる。駆動基板のローカル時刻を使い、13点すべて新着で1 ms連続の窓だけ採用。1回転8192カウントで折返しを補正。4速度各1走の定速部で6台×往復を集計した。比較は窓幅1〜8 ms、追加遅れ0〜4 ms、両端差分と等間隔直線回帰。窓幅1、2では両方式の傾きは一致する。各速度の全有効点をまとめたRMSEであり、同じローターの重複窓が含まれる。真の速度に対する誤差は測っていない。

| 車輪指令 | 有効点 | 1 ms差分 | 5 ms差分 | 6点直線 | 7点直線 |
|---|---:|---:|---:|---:|---:|
| 15 | 173592 | 22.79 | 5.79 | 5.65 | 6.60 |
| 30 | 78466 | 41.33 | 10.79 | 10.36 | 11.92 |
| 45 | 44153 | 60.12 | 16.08 | 14.89 | 17.52 |
| 60 | 27535 | 72.65 | 21.12 | 18.85 | 21.20 |
| 別走30 | 90575 | 39.49 | 10.36 | 10.01 | 11.64 |

単位はローターrpm。別走は[061605の中止走](../../../docs/testing/V3_FULLRATE.md)のうち過去12 msの角度由来平均速度が絶対30ローターrpm超の点。発進・減速も含む。試験の合否は維持する。全速度で追加遅れなし6点直線が最小だが、個別では48系列中35系列。5 ms差分や7点直線が勝る系列もあった。JSON中のfit_fir_12は同一データ内での参考係数で候補選択には含めない。

最新から過去の1 ms角度差分をrpm化した列を d[k] と置く。6点直線近似の速度は (5d[k]+8d[k−1]+9d[k−2]+8d[k−3]+5d[k−4])/35。6点が覆う幅は5 ms、重心は2.5 ms前。[SciPyのSavitzky–Golay係数](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.savgol_coeffs.html)とテストで照合。前回の28次帯域で観測した角度中央差分に対する位相差を公称周波数で換算すると2.37〜2.65 ms。6点モデルと整合するが、他のフィルタや内部推定器も同様の動作を示し得る。

特に60 rpmの公称182.875 Hzでは、角度中央差分に対する振幅比は5 ms両端差分で約0.117、6点直線で約0.303。前回の同帯域RMS比は0.32〜0.41。純音での理論値と帯域の実測は直接一致を要求できない。5 ms両端差分だけを仮定するとこの帯域を過度に弱める。

## 制御設計への反映案

- 既存の[換算規約](../../../docs/control/KINEMATICS_AND_RPM.md)は19固定。仮にCAN速度が真のローターrpmと一致し公称歯数比どおりなら、19で割った出力軸rpmは約1.07%高い。歯車比はCAN角度と返信rpmの同一軸上の差を説明しない。既存の校正、速度指令、FF、シムをまとめて照合するまで変更しない。
- まずSILの観測モデルだけで6点回帰と2〜3 ms遅れの感度を比較する。実機で受信したrpmに同じフィルタを重ねない。駆動側の既存2 ms時定数LPFも別に含める。CAN時刻は受信枠なのでC620の内部演算周期や物理遅延とは区別する。
- 同じ信号源から得た角度とrpmの一致だけで実軸の振動を確定できない。次は角度同期成分の位相が正逆でどう変わるか、停止時の片側再回転と保持電流の切替が一致するかを調べる。停止近傍では回転次数がゼロに近づくため、巡航用補償とは別に評価する。

### 再現

リポジトリ直下、各試験ディレクトリに復号CSVと4速度のspeed-spectrum.jsonを用意。

```sh
OPENBLAS_NUM_THREADS=1 uv run --no-project --with scipy --with mcap python -m tools.fullrate.c620_estimator .local/firmware/tests
uv run --no-project --with scipy --with mcap python -m unittest tools.fullrate.test_c620_estimator tools.fullrate.test_spectrum
```
