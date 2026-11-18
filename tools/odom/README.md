# F405 ODOM / IMU CAN表示

既存sensor-v2/Classic CAN 1Mbpsを使う。送信するのは0x6B4の診断購読OD2だけ（100ms周期、終了後500msで失効）。モーター指令、原点変更、Flash書込みはしない。

現行config5/4d284207はF405内でgyro yaw＋wheel translationを計算しCAN配信。実機CAN/GUI確認済み。静止輪判定でyaw保持とbias更新、gyro欠測時はinvalidラッチ。生値配信は独立に維持する。

## 起動

CANableがslcan firmwareの場合、実際のCOM番号を指定する。

```powershell
pwsh -NoProfile -File tools/odom/start-viewer.ps1 -Port COM11
# 初回は有限・画面なしで通信だけ確認できる
pwsh -NoProfile -File tools/odom/start-viewer.ps1 -Port COM11 -Seconds 10 -NoGui
```

COM11は例。BluetoothポートをCANableとして開かない。candlelight/gs_usbの場合は`-Interface gs_usb -Serial <USB serial>`を使う。USBドライバ/実際のfirmwareを確認し、viewerのためだけにCANableを勝手に再書込みしない。

保存先はGit外`.local/firmware/can-view/can-日時/`。`raw-can.jsonl`に生CAN（受信と購読送信）、`decoded.jsonl`にCRC・世代・連番検証後のサンプル、`session.json`と`summary.json`に設定とエラーを保存する。既存フォルダへの上書きは拒否する。

## 表示と制限

- 3輪raw count（表示開始時からの差分、50Hz）
- F405推定の機体速度/位置（100Hz配信を描画時にまとめる）
- 推定yaw rate・独立wheel-only100ms rateと、qualityのbias有効時だけ補正した`−gyro Z`（gyro50Hz）
- センサー固有軸gyro XYZ、重力を含むaccel XYZ
- 各ストリームのage、MISSING/STALE、health、rejected、配信連番gap、CRC/組立エラー

位置は機体基準の未校正ODOMであり、治具回転中心の位置や真値ではない。IMU yawをposeへ融合する。整数IMU生値は通常10Hz、`--raw-imu-hz 50`で診断50Hz。400mmは試験の回転中心〜J4距離で、ファーム内の機体中心〜J4=200mmを置換しない。間欠的な輪の低応答を補間/係数合わせで消さない。

同じログの再生:

```powershell
.local/firmware/can-viewer-venv/Scripts/python.exe tools/odom/can_viewer.py --replay .local/firmware/can-view/RUN/decoded.jsonl
```

再生画面にはFILE REPLAYと表示する。受信エラーや欠測のある記録を「正常な受信」とは扱わない。

## 環境

今回の専用環境は`.local/firmware/can-viewer-venv`（system-site-packagesあり）。追加パッケージはpython-can4.6.1、gs-usb0.3.1、libusb-package1.0.30.1。matplotlib/pyserial/Tkは既存Pythonから利用。再作成時は既存依存の有無も確認する。

```powershell
python -m venv --system-site-packages .local/firmware/can-viewer-venv
.local/firmware/can-viewer-venv/Scripts/python.exe -m pip install python-can==4.6.1 gs-usb==0.3.1 libusb-package==1.0.30.1
python -m unittest discover -s tools/odom -p test_sensor_v2.py
```
