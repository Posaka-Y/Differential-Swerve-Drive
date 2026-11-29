# カメラ映像による残留振動推定

停止直後から静止姿勢を十分に保つまでを切り出した固定fps動画を入力する。床やかごなど、静止した対象の特徴が画面の大半を占める区間で使う。Python 3、NumPy、OpenCV、imageio-ffmpeg を使用する。Isaac Simの起動は不要。

```bash
python tools/vision/camera_vibration.py --video stopped.mp4 --tolerance-px 0.5 --output tmp/vibration.json
python tools/vision/camera_vibration.py --demo
python tools/vision/camera_vibration.py --demo --image basket.png
```

標準出力に概要、指定したJSONに各フレームの時刻・先頭画像からの水平／垂直変位（右・下が正、px）・追跡点数を出す。往復追跡が一致する特徴点の変位の中央値を使う。特徴点が不足した区間はエラー終了する。

- `dominant_hz` は平均を引いた水平・垂直変位にHann窓をかけ、合計パワーが最大になる非DC周波数。分解能は fps / 枚数。平均からの最大変位が0.05 px未満なら null。ドリフトや単発の動きでもピークは出るため、周期性は変位時系列と合わせて読む。対象周波数の2倍を超える撮影fpsが必要。
- `settled_s` は末尾0.25秒（最低2枚）の位置中央値からの距離が許容値以内に収まり、そのまま録画終了まで続いた最初の時刻。確認区間が末尾窓より短ければ null。停止指令からの秒数として使うには動画の先頭を指令に合わせる。
- `--demo` は静止画に60 fps・2秒、初期振幅2 px・5 Hz・減衰率1.5/sの水平移動を与え、真値とのRMSEを出す。画像を省略すると固定乱数の模様で再現できる。

出力は画面上の相対変位。車体とアームの振動源の切り分け、回転角・実長への換算は対象外。
