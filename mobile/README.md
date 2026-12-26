# DSD Monitor · Pixel 5a

コンソールのホルダーにPixel 5aを横向きで取り付けて使うAndroidアプリ。USB端子を左右どちらに向けても駆動3基を横一列に表示する。初版は閲覧専用。舵角と車輪速度を輪ごとに表示し、F405の機体速度と機体バッテリーの対応状況を並べて確認できる。同梱サンプルでは、次に使うシーケンスの候補も選べる。端末だけで試す方法と、同じ画面にmini PCから転送する方法がある。

## Central V3 + ROS 2 をスマホで監視する

mini PC とスマホを信頼できる機体 LAN に接続します。IP は mini PC のアドレスに置き換えます。

```bash
python3 mobile/serve.py --ip 10.42.0.1 --central-v3-api --http-port 8766
```

ブラウザーでは `http://10.42.0.1:8766` を開きます。APK と CA は不要です。HTTP は平文で監視元の切替も可能です。不要なら `--http-port` を省略します。

Pixel 5a では、表示された `DSD-monitor-CA.crt` をアプリ内で読み込み、`https://10.42.0.1:8765` に接続します。監視には既存 v0.5.0 と同じ `GET /api/v1/state` を使います。観察から次の列の候補を出すには [v0.7.0 の開発用APK](../output/mobile/dsd-monitor.apk) を使います。ROS 2 の合算電流はブラウザーで確認できます。

`--central-v3-api [URL]` は既定で `http://127.0.0.1:8780` を参照し、USB を開きません。単体点検には `--central-v3 [DEVICE]`、オフライン確認には `--health-demo` を指定できます。[監視元と自動起動の詳細](../tools/health_monitor/README.md)

## Pixelで最初に開く

1. Ubuntuの `output/mobile/dsd-monitor.apk` をUSBファイル転送などでPixelにコピーする。
2. Pixelの「ファイル」からAPKを開き、必要なら使用中のファイルアプリにインストールを許可する。今回は開発用署名のAPK。
3. ホーム画面からアプリを起動する。同梱サンプルは合成した3輪の測定例。機体もWi-Fiも用意せず表示を試せる。
4. 保存済み実測を見たい場合は、[Teensyモニター](../tools/usb/teensy_monitor.py)形式のJSONLもPixelにコピーし、アプリ内のファイル選択で開く。

## mini PCから配信する

Pixelとmini PCを同じ機体LANに接続する。機体の親機設定とIPは設置時に一度決める。下のIPは例で、mini PCに割り当て済みの機体LANアドレスに置き換える。リポジトリ直下で実行する。

~~~bash
python3 mobile/serve.py --ip 10.42.0.1
~~~

最初は同梱サンプルをHTTPSで配信する。別の記録は `--replay 記録.jsonl` で選べる。起動時に表示される **DSD-monitor-CA.crt** だけをUSBでPixelにコピーし、アプリの接続設定で読み込む。次に表示された接続先（例 `https://10.42.0.1:8765`）を指定する。証明書はアプリ内に保存する。mini PC側の秘密鍵はその端末に保管する。IP変更後は新しいIPを指定して再起動すると、同じCAで新しいサーバー証明書を発行する。

実機では、出力禁止モニターファームのTeensyのUSB CDCデバイスを指定する。公開中の記録配信はCtrl+Cで終了してから切り替える。USBモードにはpyserialが必要。

~~~bash
python3 mobile/serve.py --ip 10.42.0.1 --usb /dev/serial/by-id/対象のTeensy
~~~

Central V2 の正常性監視（CAN バス PSR / E-STOP / INA228 バッテリー電圧・電流 / 駆動 3 ユニットの電流・温度・エラー / F405 ODOM）を Pixel へ配信する場合は以下を使う。

~~~bash
python3 mobile/serve.py --ip 10.42.0.1 --central-v2            # Central V2 USB 自動探索
python3 mobile/serve.py --ip 10.42.0.1 --health-log 記録.jsonl  # テスト中ライブログ追従
python3 mobile/serve.py --ip 10.42.0.1 --health-demo           # 正常性デモ配信
~~~

アプリ単体でも下部の「正常性デモ」ボタンから 3 輪電流・温度・24V バッテリー・CAN 健全性・異常アラートの表示を試せる（再タップで異常シミュレーション切替）。

Androidが「インターネット接続なし」と表示しても機体Wi-Fiの接続を維持する。接続できないときは、Pixelが機体Wi-Fiに参加していること、mini PCが表示したIP、公開証明書、双方の時計、機体側インタフェースへのTCP 8765の到達性を確認する。実機の3輪が途絶した場合はUSBと各輪の更新を確認する。

## 横画面の各項目

- **ホイール**　車輪の回転数と舵角を3基別々に表示する。機体全体の移動速度は別項目。
- **機体速度**　F405の速度推定値を使う。横移動でも前後移動でも単位はm/s。旋回は別の角速度で扱う。ODOMを含まない古い駆動ログも開ける。
- **バッテリー**　対象はロボットの主電源。Central V3 は J511 / J512 の有効な電圧の低い方を表示する。
- **次のシーケンス**　候補選択は端末上の下書き。同梱の候補は操作を試すための例で、選んでもロボットは動かない。

### 相手機の観察

「相手機の観察」を開き、T1〜T4の行で **進入・搭載・接地・手離れ・退出中・退出・不明** を1タップする。1列につき最新の観察と入力時刻を表示する。見えなくなったときは「不明」を使う。「直前を取消」で戻し、「履歴・訂正」から個別の取消・復元ができる。

「かごずれ」から列と方向を記録する。第1側と第4側はフィールドの列番号、手前は自陣側、奥は相手側。直ったら「定位置」を選ぶ。ずれや「作業失敗」を記録しても、各列の相手の状態は変わらない。

進入前に相手が向かいそうな列は右上「相手の狙い」で1列だけ記録する。T番号に黄色の点線が出る。10秒後または進入・搭載を記録した時点で解除される。予想だけで区画を占有扱いにはしない。

上段に次の候補、理由、所要時間、次点を表示する。T番号でかごの現在位置を、右上の自陣名で自機位置、残り搭載権、残り秒を更新する。「権?」は未入力。候補を押すと他の列を見送る理由も分かる。[判断の例と時間の目安](../output/sim-review/match-20261226/advisor.md)

終盤に「持上げ」が出るのは相手の退出・得点、搭載権と残り時間を確認でき、未解決のずれがない場合。「時間勝負」は好条件での見積もり。提案や予想は自機の進入許可を発行しない。

端末内の試合メモはWi-Fi切断やアプリ再起動後にも残る。切替時だけ「新しい試合」を押し、確認する。従来の観察履歴を引き継ぐ。機体には送信せず、[ブラウザー版](../output/sim-review/match-20261226/opponent.html)とも同期しない。

## 開発

Androidのソース・ビルドは `mobile/android/`、ログとUSBの変換は `mobile/bridge.py`、LAN用の証明書・配信起動は `mobile/serve.py`。初版のネットワークAPIは読取専用の `GET /api/v1/state`。地図と作業指示は[基本設計](../docs/software/MOBILE_ROBOT_APPLICATION_DESIGN.md)の後続段階。

APKの再ビルドは `mobile/android/build.sh --setup`。Linux x86_64で必要なツールをユーザーキャッシュへ取得する。2回目からは `mobile/android/build.sh` で更新できる。mini PCの変換処理の回帰試験は `python3 -m unittest mobile.test_bridge`。

観察記録の互換性と訂正のテストにはJDKを使う。末尾はNode.jsでブラウザーとAndroidの判定を12,000盤面で照合する。

~~~bash
classes=$(mktemp -d)
javac --release 8 -encoding UTF-8 -d "$classes" mobile/android/src/org/dsd/monitor/{OpponentBoard,LaneAdvisor}.java mobile/android/test/org/dsd/monitor/{OpponentBoardTest,LaneAdvisorTest}.java
java -ea -cp "$classes" org.dsd.monitor.OpponentBoardTest
java -ea -cp "$classes" org.dsd.monitor.LaneAdvisorTest
node tools/health_monitor/test_lane_advisor.cjs "$classes"
~~~
