# 高速旋回の測距偏りとF405欠測

2026-12-02。前回の比較で未使用の乱数1907・3373・6047で、F405の高速取得・配送欠落・最大減速時の追加欠測を再生した。推定器の調整には走行真値を使用していない。左旋回・後退は前回の保存ログ、右旋回はJ4の1%滑りを0.5秒入れた保存ログ。斜入射15〜30度の直交リブ反射を半数欠測させ、残ったビームの距離に一定の偏りを加えた。

| 模擬偏り | 推定器の距離補正 | 左旋回の最大 | 後退の最大 | 右旋回＋滑りの最大 | 右旋回の20 mm超過 |
|---:|---:|---:|---:|---:|---:|
| −10 mm | 0 | 15.801 mm | 15.388 mm | 16.586 mm | 0/36 |
| −10 mm | −10 mm | 13.643 mm | 15.388 mm | 21.239 mm | 4/36 |
| 0 | 0 | 13.779 mm | 15.388 mm | 22.395 mm | 8/36 |
| +10 mm | 0 | 15.865 mm | 15.388 mm | 28.620 mm | 30/36 |
| +10 mm | +10 mm | 13.752 mm | 15.388 mm | 22.395 mm | 8/36 |

各セルは3乱数 × 3走査設定（20 Hzの2位相、40 Hz）× 250 ms全走査欠測の有無 × 処理遅延50/100 ms。右は高速旋回中、後退は最大減速時にLiDARを欠測させた。全走行を1 msごとに採点し、表は各条件群の最悪値。各行の補正前後は同じ測距列を再利用している。

## ピークの内訳

最大28.620 mmの例は乱数3373、20 Hz・位相0、全走査欠測あり、補正遅延100 ms。発進後3899 msの同じ地図補正を使って誤差を分解すると、3880 msの取得時点の誤差は地図XYで（−27.206, −8.320）mm、その後19 msの変位誤差は（−0.120, −0.189）mm。ベクトル和が全誤差に一致した。その時点で受領済みの走査のうち、独立な2方向の壁面を採用した最後の走査は2400 ms、1方向を採用した最後の走査は3750 msだった。[ピークの数値](../../tmp/localization-envelope/bias-10/peak-detail.json)

既存の近距離短面の採用を有効にしても、+10 mm・未補正の右旋回は30/36超過、最大28.620 mm。帯域の測距偏り10 mmを面観測の不確かさに加えた候補は最大28.046 mmになったが、超過が32/36に増えた。偏りゼロでも8→14件に増えたため既定設定は維持した。対象走査を計測すると、2400 msの直後から3800 msまでで照合に渡った21走査のうち、X方向の位置を測る各面で有限反射が12本に届かなかった走査が19件。残る2件は2800 msで面上の観測幅206 mmが基準250 mmに届かず、2950 msで幾何条件適用後に11本となった。3050〜3500 msの連続10走査ではX方向の候補面に対応する有限反射が0本だった。同じ21走査でY方向の面は15件が観測条件を通った。[走査別・面別の観測数](../../tmp/localization-envelope/bias-10/visibility.json)

## ログ変換と採点の欠測回帰

模擬CANから5連続フレームを除いて取得間隔を60 msとし、ROS CDR走査286件を再生。短欠測許可時に、ログ変換器が1.000秒の走査を欠測両側の線形補間で受理していた。オンライン推定器と同じ50 msの履歴境界を適用し、その1件を除外した。他285走査の測距・姿勢・利用可能時刻は配列一致。走査が空白をまたぐ場合と、両端の有効フレームにちょうど接する場合もROSシリアライズ経由で試験した。

独立基準との採点では、受信時刻モードの欠測直後に欠測前の位置差を使っていた箇所を修正。基準時刻モードでは取得年齢100 msを超えた照会を除外し、未来時刻・期限切れ・基準欠測をそれぞれ件数で報告する。

## 再現

リポジトリ直下で、前回と同じ保存ログ・測量地図・校正データ、NumPyとSciPyの入ったPythonを使う。

```bash
export PYTHONPATH=.:tools/odom:simulation/isaac_sim/nav2:tmp/rib-calibrated:tmp/scan-phase:tmp/mixed-cadence
export LEAD=10 SEEDS=1907,3373,6047 BRAKE_GAP=1 OPENBLAS_NUM_THREADS=1
for BIAS_MM in -10 0 10; do
    export BIAS_MM SOURCE="tmp/localization-envelope/bias-$BIAS_MM"
    mkdir -p "$SOURCE/scans" "$SOURCE/data"
    python3 tmp/localization-envelope/generate.py || exit 1
    for CORRECTION_MM in 0 "$BIAS_MM"; do
        export CORRECTION_MM
        SHORT_FACE=0 python3 tmp/localization-envelope/score.py || exit 1
        if [ "$BIAS_MM" = 0 ]; then break; fi
    done
    CORRECTION_MM=0 SHORT_FACE=1 python3 tmp/localization-envelope/score.py || exit 1
    CORRECTION_MM=0 python3 tmp/localization-envelope/score_uncertain.py || exit 1
done
SOURCE=tmp/localization-envelope/bias-10 CORRECTION_MM=0 python3 tmp/localization-envelope/diagnose.py
SOURCE=tmp/localization-envelope/bias-10 CORRECTION_MM=0 python3 tmp/localization-envelope/visibility.py
python3 tmp/localization-envelope/summary.py
```

[試験スクリプトと全採点](../../tmp/localization-envelope/) · [欠測を注入した収録と変換結果](../../tmp/localization-gap/) · [前回の同一条件比較](localization-left-braking.md)
