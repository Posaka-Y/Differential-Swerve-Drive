# V3試験終了後の自動診断

開発PCのリポジトリ直下で、終了した試験フォルダを指定する。MCAPとホストの記録をオフラインで照合する。制御判定や自動再始動には使わない。mini PCの既存コピーを使う場合は、更新した [decode.py](../fullrate/decode.py) とこのパッケージを同じPython環境に置く。

```sh
# 通常の1 kHzログ復号後に自動実行。復号の標準出力はJSONのまま、要約は標準エラー。
uv run --no-project --with mcap python -m tools.fullrate.decode "$TRIAL"
# 既存の復号結果を再利用して診断だけを再実行
uv run --no-project --with mcap python -m tools.trial_diagnostics "$TRIAL"
# コード一覧
python3 -m tools.trial_diagnostics --codes
```

診断だけの場合は result.json が必要。原因の時刻がある中止走で fullrate.json がなければMCAPを作業用一時フォルダに復号する。診断の出力先は試験フォルダ内の diagnostics。別の場所へ出す場合は単独コマンドの --output-root で指定する。親フォルダの過去走は result.json の主コードだけを参照。封印走は診断・履歴の対象外。

- summary.txt は現地向けの短い説明。report.json は試験条件、primary、secondary、drives、similar、warnings を含む。先頭コードはホストが報告した停止理由。後続の出力OFF未確認や記録異常を別に表示する。同じコードでも物理原因が同じとは限らない。
- E1xxは通信・入力、E2xxは計測、E3xxは駆動・静止、E4xxは経路、E5xxは出力状態、E6xxはセッション・操作条件、E7xxは記録。STOPは操作による中止。OKは記録上の完走と出力OFF。解析コマンドの終了0はレポート作成成功のみ。診断を付加しても復号コマンドの終了判定は変えない。
- 中止時は host.csv と motor_1〜3.csv に停止前後最大2秒の範囲を保存する。停止後の収録が短い場合は実在する点だけ。MCAPの試験ID、boot、epoch、first_stop.tを照合し、中央の駆動状態と同時刻の0x91から各駆動の32 bit µs時計を照合する。短縮0x95では適用連番が一意な5点ブロックの先頭を代用し block_approx と明示。対応が曖昧なら推定を保留する。
- E321は静止条件不成立。該当局の新着3点で中央1点の絶対値が200 rpm超、前後20 rpm未満、前後角度差が5カウント以内なら単発変化候補。中心±25 msから最寄りの候補を採用。別途±150 msの隣接新着区間で角度変化と速度積分を比較する。角度は8192カウントで折返し補正、電流はraw単位。上位・下位バイトの組合せ一致は発生箇所の特定には使えない。これらは解析用の目安。RPMの置換・停止閾値の変更は行わない。

## 検証

```sh
DSD_DIAGNOSTIC_LOGS=.local/firmware/tests uv run --no-project --with mcap python -m unittest discover -s tools/trial_diagnostics
```

2026-12-20。073715はE321・ID2 M1の単発変化、061605はE321・ID2 M2の角度変化とRPM積分が整合、065121はOK。統合試験はMCAPを一時ディレクトリから参照し、現用の試験ファイルを変更しない。
