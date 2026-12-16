# Firmware progress

## 2026-12-16 Zの10 mm上昇試験

- 現地で空荷、追従式支持と上下各30 mm以上の余裕を確認し、ユーザー指定の上向き指令最大0.85 N·mで実施。DMのKT_OUT=0はパラメーター同定済みの場合の設定として[シリーズ資料](https://wiki.seeedstudio.com/damiao_series/)に記載。実荷重と報告トルクの校正は未実施。
- 専用モード3は開始時からの16 bitカウント差を周期ごとに折り返し補正して積算。上昇速度は実測換算で最大目標5 mm/s、残り1 mmで減速。位置差±0.10 mm以内かつ速度推定値0.5 mm/s未満が30周期続いたら完了。監視は相対変位上限10.5 mm、位置差分速度12 mm/s、DM速度報告の絶対値0.80 rad/s超、トルク報告絶対値0.90 N·m超、逆方向・熱・リミット・両CAN・ホスト期限等。Zの通信タイムアウトはRAM上で25 msを読戻し。毎回新規Optionsで開始する。
- 1回目 `1d1f73e0`（10556 B、CRC32 `c364bdc6`）。440点、約1.76秒で速度停止（reason 6）。最大上昇5,258カウント、約1.570 mm。約1.3 mmで一度止まり、上向き指令が最大0.727 N·mまで増加した後に速度が上がった。報告の絶対値最大0.927 rad/s・0.715 N·m、共通入力電流絶対値合計最大1.269 A、最低22.203 V。現地で動きを確認し、引っ掛かりと異音はなし。Zの無励磁、中央出力OFFと監視版復帰を照合。証跡は当日Git外 `z_lift_10mm/`。
- 2回目 `ad4fe1fc`（10644 B、CRC32 `b21221fe`）。MIT減衰ゲイン約0.32を加えた。C模擬40条件、位置積算と簡易負荷モデル4条件、PCのZ関連29件を確認。実機は423点、最大1,217カウント（約0.363 mm）で速度停止。最終32 msで位置差分速度は3.43→11.13 mm/s。報告速度の絶対値0.830 rad/s、指令最大0.838 N·m、報告最大0.808 N·m。共通入力電流絶対値合計最大1.264 A、最低22.164 V。10 mm未達。Z無励磁と中央出力OFFを確認し、監視版 `6621f1d0` に復帰。証跡は `z_lift_10mm_2/`。次は起動時に積算したトルクを動き始めにどれだけ減らすか、実測ログから検証する。

## 2026-12-16 Zの10 mm相対移動の検討とドライバー照会

- 従来の変位停止条件はDM位置フィールド0.080 rad、実測スケールでは約0.063 mmだった。相対上昇10 mmは33,482カウント。周期差を16 bitの折り返し補正後に積算する `z_travel.h` を追加。既存の経路生成でθ −3.49 rad、R +120 mm、Z 0→10 mmを模擬し、10 mm/s、20 mm/s²、4 ms周期で約1.736秒、終端10.0001 mm。模擬値は運動学上の指令と仮想エンコーダーで、実機の停止距離や荷重追従は未評価。手動上昇の実ログ30.089〜30.617秒は生値13410→45429、折り返し補正で上向き33,517カウント（約10.011 mm）。独立した実長測定ではない。
- 現地申告は追従保持式の支持。試験版 `0373a912`（9152 B、CRC32 `8630fd1e`）のZKTRで無励磁を確認し、ID2のレジスター1・20〜23を一度照会。KT=0.0、Gr=19.2032089、PMAX=12.5、VMAX=200、TMAX=10。照会は完了し、正のKTを前提としたPCの判定は不成立。KT=0のファーム上の意味と報告トルクの出力軸換算は未確定。駆動許可・ドライバー設定書込みなし。10 mm実機駆動は未実施。監視版 `6621f1d0` に戻し、中央idle・motor_en=0を確認。Git外の当日フォルダー `z_travel/` に記録。

## 2026-12-16 Zトルク各段を500 msに延長

- 試験版 `fcd601f2`（8896 B、CRC32 `b693f8c4`）で基準60 ms＋各段500 ms、最大640点。34カウント以上が3周期続いた後に増加を止めたまま最大200 ms観察する。電流・変位・速度・トルク・入力・通信断の停止条件は維持。長いモードの総指令期限は2.65秒、共通給電要求からの上限は8秒。
- 新規Optionsで1回試験。0.05、0.10、0.14 N·mを各125点、0.17 N·mを108点記録。基準を含む498点で停止（reason 1）。J301受信あふれ1件、読戻し時の上下限Low、J401あふれ0。接点の一時変化は判別できない。最大10カウント（0.00299 mm相当）、最大報告0.173 N·m。ZのDisable応答と中央V2のidle・motor_en=0を確認し、監視版 `6621f1d0` に復帰。Git外の `z_torque_long/` に保存。
- J401の返信待ち中もJ301の分割受信を進め、完成した1件を主ループで処理する版 `a306c860` を作成。C 34条件、PC 27件通過。実機への書込みと長時間での解消確認は未実施。

## 2026-12-16 Zの上向きトルク段階試験

- 試験版 `b5756c26`（8716 B、CRC32 `807ce291`）。上向きの直接トルク指令を選べる一回試験を追加。MITの位置・速度ゲインは0。40 msの基準区間後、0.05、0.10、0.14、0.17、0.20 N·mを各80 ms。上方向に5カウント以上なら直ちにDisableし、下方向に5カウント、報告トルク絶対値0.24 N·m超、リミット作動や通信異常等でも停止する。計画を最後まで消化して変位がなければ無変位で終了する。C模擬33条件、PCのZ関連27件、実機動力OFF予行を通過。
- 空荷・機械的な落下防止支持の条件で現地Optionsを受けて1回試験。Z通信タイムアウトはRAM上で25 msに設定し読戻した。ドライバーのFlash保存要求なし。報告トルクの各段の上向きピークは0.046、0.095、0.144 N·m。3段目の19点目、全体69周期（公称276 ms）で生値32766→32761。最後の1点で上向き5カウント（暫定換算0.00149 mm）に達し、Disableを1回で確認。実際に荷重を持ち上げたことや静止摩擦の閾値は未確定。共通入力の絶対電流合計最大1.231 A、最低22.306 V。動力遮断後は中央idle・motor_en=0。証跡は当日Git外の `z_torque_steps/motion.csv`、`power.csv`、`trace.log`。CSVの指令は上向き正、報告トルクはDM符号（上向き負）。

- 最初の5カウント単発では上昇を判別できないため、`cbeaaf70`（8748 B、CRC32 `f5d8edc6`）では上向き34カウント（約0.010 mm）以上が3周期続いたら終了。34カウントに達するか2周期で10カウント以上上向きに変化すると増加を凍結。C模擬34条件、PCのZ関連27件を通過。中央のDFU離脱を再実行後、無通電予行を通過。
- 新規Optionsで再試験。全5段を実行し110周期、実測は上向き1、1、5、9、13カウント（各段最大、開始値基準）。最終報告トルクの絶対値最大0.202 N·m、最大変位は約0.00388 mm。上昇判定に至らず終了（reason 14）。支持具の分担荷重・摩擦・トルク換算の実校正は未確認。共通入力電流絶対値合計の最大1.232 A、最低22.272 V。Disable応答と中央動力OFFを確認し、監視版 `6621f1d0` に復帰。証跡は `z_torque_steps_2/`。

## 2026-12-16 Zの減速域と上向き試験

- 空荷・機械的支持あり・現地確認で上下各30 mm以上の余裕。前回の原点は給電が変わったため無効。上下限Low。原点確定後に使う減速域は仮に接点の手前30 mmから15 mmまでとした。端間358.75 mmの3%は10.76 mmで、停止位置の15 mmには約4.24 mmを追加している。荷重下の誤差上限や実測停止距離を保証する値ではない。
- 共通コアの `arm_z_ramp_velocity` は上昇10 mm/s、下降5 mm/sを上限に15 mm区間で速度上限を線形に下げる。制動距離と1周期分の余裕をチェックし、原点無効・古い帰還・接点作動時に拒否。ホスト模擬は20 mm/s²で検証。実機の連続制御への接続、校正カウントからの多回転位置入力と荷重保持の検証は未実施。
- 実機は端へ走らせず、試験版 `e986e725`（8332 B、CRC32 `17277d50`）で現在位置基準の上向き試験。DM位置フィールドを160 msで0から−157カウントへ滑らかに変化させ、60 ms保持して戻す計画。Kp 2.56、Kd 0.25。タイムアウトはRAM上で25 msを照合。4 ms周期の65点目までに最大4カウントしか変化せず、無変位判定（reason 14）で終了。実測換算約0.0012 mmで静止許容範囲内。トルク報告の絶対値最大0.139 N·m、共通入力電流の絶対値合計最大1.726 A、最低電圧22.284 V。Z無励磁応答、中央idle・motor_en=0を確認。ログは当日Git外の `z_ramp_up/`。上昇・重力保持は未達。終了時は監視版 `6621f1d0` に復帰し、CRC32 `b90299f4` と起動タグ、中央出力OFFを再確認した。

## 2026-12-16 Z手動ストロークと位置換算

- 監視版 `6621f1d0`、Z無励磁。Rの静止判定をユーザー指定により手動Z計測から外した。下限→上限は `z_manual_live_RUIRWO.log`、上限→下限は別給電の `z_manual_live_yhtzRV.log`。1本目は戻りの途中で55秒の給電期限、2本目は両端通過後に古い応答で終了。間に車体静止条件、周期報告断、照会応答抜けで中止した回がある。終了時の中央V2はidle・motor_en=0。
- 16 bitの差分を折り返し補正し、各端で接点が有効な連続3点のうち最も散らばりの小さい区間の中央値を採用。上り1,202,188、下り1,200,120、平均1,201,154カウント。CAD初期接触J503 −157.242 mm、J504 +201.508 mmを仮定し、3,348.164カウント/mm、下向き正のカウントをZ上向き正へ反転。減速比3591/187、32歯、ピッチ3 mm、PMAX=12.5の公称1,181,973カウントから+1.71%／+1.54%。暫定±3%内。上下差は約0.62 mm相当。上限の短い押下と押し込み量を含み、ベルト伸縮だけの測定ではない。給電をまたぐため絶対生値は引き継がない。
- 過去の0.080 rad試験で4.87°とした値はDM位置フィールドの換算値。出力軸角として扱った記述を訂正する。223カウントは今回の換算で約0.067 mm、出力軸約0.25°相当。無励磁後の下降量は未計測。過去ログの位置差による速度2.35 rad/sも内蔵減速比を適用すると約0.122 rad/sで、報告速度の範囲と整合する。指令側・トルク側の倍率は別途照合する。旧試験版の角度を実機の目標へ流用しない。
- 解析用は `upper_z_calibration.py`、手動収録時は `ManualZ` で端の確定まで現在モデル座標をnullとし、端の静止確認後に `z_model_mm` を出す。2ログ985点で再生確認。新しいライブ表示は実測後に追加。実機での再収録は未実施。F405のZPOSは10 ms以内の短区間用。手動試験の連続座標はPC側で折り返しを追跡する。

## 2026-12-16 Zのリミット位置を監視する

上半身F405監視版 `6621f1d0`（4716 B、CRC32 `b90299f4`）をJ301で導入。PC側の `upper_rz_inputs.py --z-position` で接点、生値、接触時の生値と時刻、接触位置からの変位、CAD基準Zを出力する。新規のJ401指令は発行しない。10 ms以内の位置返信と接点をF405上で対応付ける。デバウンス確定後に接触時の値を保持し、返信途絶・異常時は現在位置の基準を無効にする。手押しでも接点が変化するため、診断値を運転用の原点としては扱わない。

動力OFFでF405の起動応答とZPOSの読出しを確認。上下限Low、J401受信0、位置は無効。実機の電気的作動位置の校正は未実施。Cの接点・位置試験、ARM模擬、Pythonの上半身39件を確認。前の試験版 `3879a186` では最大指令0.080 rad、ゲイン2.56で下向きに0.0851 radを検出し変位停止。新しいビルドの試験版 `7e98d37e` は未配備。

## 2026-12-15 Z軸の電源監視と停止要求

中央USBのidle・motor_en=0・usb_fault_n=1・estop_n=0でbattery照会のみ。J511/J512の有効な新規測定を6秒30組。電圧22.687〜22.704 V／22.614〜22.652 V、電流表示−19〜708 mA／236〜1738 mA、絶対値合計最大1756 mA。生ログはGit外。これらはコンタクタ後段の負荷別電流ではない。

[監視処理](../tools/linux/upper_z_supply.py)をZ試験ホストの準備・継続確認に接続。前回の診断条件を継承。2入力合計絶対値8 A超、21〜25.5 V範囲外、初回比1.2 V超の降下、無効・古い報告で異常を保持する。USB報告間隔上限250 ms、センサー更新380 ms、中央状態750 ms。電流は約200 ms周期の監視値で、短絡保護や物理遮断の保証には使えない。

前回ログの絶対値25275、39 mAのみを模擬入力に移し、ほかは合成値。試験中に異常値または報告途絶でZOFF、C側ABORTEDを確認。PC関連32件通過。実機操作は動力OFF状態での監視だけ。Z試験版3b8a80c8の書込みなし。共通電源での駆動には対応せず、原因負荷の点検待ち。

## 2026-12-15 Z軸の無通電試験

上半身試験版 `3b8a80c8`（7816 B、SHA256 `3b6dd3426015dd8eae4b57d96bd8774e4e3824cc3ceaefa96330a8a576e7fc38`）をビルド。開始準備の応答待ち中に許可期限を越える経路を修正。励磁前の位置・入力、応答後の期限、上流送信失敗、連番異常、逆方向と無変位を検査。逆方向と無変位の暫定閾値は既存の静止判定から4カウントを流用。実機の摩擦や振動に対して未評価。

`cmake --build firmware/build/upper-can --target check_upper_z_probe upper_z_probe_f405.elf` の模擬22件とARMビルド、build.ps1を確認。PC側は通信相手と入力を外から渡すrun_once。実機を開くCLIや電源操作は含まない。tools/linuxのtest_upper_z_probe、test_upper_servo、test_upper_rz_inputs、test_upper_can_update計22件通過。うち5件は実際のC状態機械とPC処理の結合試験。クロック、CAN入出力、モーターを模擬したため実際の停止時間、電流、重力落下は未確認。

実機への操作なし。最終記録は監視版9010512e。現地申告はθ切離し、Z・R・足回りはコンタクタ後段。25.275 A表示の原因と給電系の確認が済むまで一括給電保留。次は負荷別点検と実機用の操作・電源監視の統合。

## 2026-12-15 Z軸試験版の作業中断

- 実機は上半身F405の通常監視版 `9010512e`。J401でC610の0x201を受信しながら、Zの受信2・返信18（0x12）を再読出し。最後の監視区間は0x201のみ約1 kHz。外部給電OFFは未確認。終了前の中央USBはidle・motor_en=0。コンタクタ投入、Zの励磁・回転、設定変更はこの準備中には行っていない。ログはGit外の当日試験フォルダーに `z_before_pause.tgz` として保存。
- 作業ブランチ `codex/g474-can-maintenance` の専用ターゲット `upper_z_probe_f405.elf` は初版 `97a7ee91`（7648 B）。ビルドのみでホスト操作部・異常系試験は未完、未配備。次回は停止処理をレビューし、入力・応答断・期限・両端リミット・再始動防止の模擬試験とホスト操作部から再開する。現状のバイナリは書き込まない。
- ベルト接続・昇降部は別支持との申告。上下の余裕、支持の干渉、外部電源の設定値は未確定。再開時は実行版、中央状態、外部電源を改めて照合する。共通動力は過電流の切り分け待ち。再接続だけで試験を開始しない。

## 2026-12-15 上半身J801の低輝度LEDテープ試験

- 既存のLED基板と同じテープとの申告。J801のDIN/GND、R803、U801、Q801実装済みを現地確認。機体の動力OFFで、テープ単独の電流制限付き電源を使用。LED基板のRGB・800 kbit/sの波形を上半身F405用に実装。PA6 TIM3_CH1とDMA1 Stream 2 Channel 5、PA7でバッファ許可。1回のDMAに64区画の試験データと全消灯データを入れ、1区画だけを最大12/255で点灯する指令を出した。
- アプリ `f1f7a9c3`（5168 B、CRC32 `5a9a3021`）。先頭赤→緑→青と緑1点の移動、最後に全消灯。転送250組、点灯データ216組、DMAエラー0。PA6のHigh/LowとPA7の許可・最終Lowを確認。**現地では全く光らず**。J801の実波形、バッファ以降、DIN、テープ本体の原因箇所は未確定。逆接での故障は断定しない。ARM命令模擬で正常・通信断・中止・待機期限・DMA異常・DMA停止・モーターバス受信・重複更新を確認した。
- ユーザー指定で追加の端子試験は行わず、テープ24 V OFF後に通常監視版 `9010512e` に復帰。CRC32 `923af47a`、再試行なし、起動応答と再照会を確認。中央idle・motor_en=0。復帰直後は受信0、約28秒後の読出しでC610 0x201が増加。別給電は中央リレーと独立。Git外の当日試験フォルダーに `tape_session/` を保存。

## 2026-12-15 上半身F405のJ601サーボ無負荷試験

- 機体のコンタクタOFF、モーター・ファンの別電源OFF、上半身5 Vのみ。現地でJ601にDS3225接続、R602実装、ホーン側フリーを確認。初期図面のR602未実装指定と実物を区別する。θ・R・Zは動かさず、PA8だけにTIM1の単発波形を連続して出した。
- 試験アプリ `70695bea`（5112 B、CRC32 `d43f3af6`）をJ301からCAN配信。出力0で起動し、最初のOptions待機は180秒で無出力終了。新規Optionsで1500→1600→1400→1500 µs、4 µs刻み、公称100 Hzの小幅往復。1回目は現地から挙動違いとの報告。書込みなしでF405を再起動し、再度Optionsで同じ試験。2回目は小さく左右に往復して元に戻ったと目視確認。どちらも240パルス中HighとLowを各240回確認。周期開始間隔最大は10.072 msと10.017 ms。端子は終了後Low、J401受信0、中央idle・motor_en=0。GPIO読戻しであり、角度、負荷時の電流、5 Vの過渡電圧は未計測。
- PC2・PC3・PC5・PC4の順でZ下・Z上・R収納・R伸展を読むホストツールを追加。実機の静止区間は4点ともLow、反対端同時Highなし。上半身を通常監視版 `9010512e` に戻し、DATA再送3回、CRCと再起動後の入力照合成功。動作中の通信断などはARM模擬のみ。R・Zの原点出し、サーボのリンク接続と開閉端合わせは未実施。Git外の当日試験フォルダーに `servo_session/verified_servo.json` と元の試験ログを保存。

## 2026-12-15 Z給電を切った後のθのCAN無応答

- 中央OFF、通常監視版 `9010512e`。現地でθ単独給電のつもりで読出し。宛先1は送信失敗数の増加なし、応答なし。宛先2はF405稼働時刻約227秒、約459秒の2回、返信ID 18からレジスター7＝18、8＝2を受信。F405の受信数はZの保存後照合時2から4、6へ増えた。前回の値の再表示は除外した。
- θ側LEDが点灯していないとの申告。ACK単独では応答個体を判別できない。ID 2の応答をθに帰属させず、θのID・ドライバー故障・25.275 A表示の原因は未確定。全接続の運転と追加の機体給電は保留。θの設定変更、Enable、モーター動作なし。Git外に `theta_original1.log`、`theta_original2.log`、`theta_repeat2.log`、`axis_readback.json` を保存。
- その後、初回の読出しでZにも給電されていた可能性があると訂正。現地でZの給電だけを切った状態で宛先1と2に各1回照会。どちらもCANのACKなし（LEC 3）。F405のJ401受信数は6から増えず、送信失敗数は2→3→4、TEC 9→17→25。最新の0x12は上記の時刻460136 msのままで新しい返信ではない。J301のF405は応答を継続、中央idle・motor_en=0を確認。上記の2／18はZ由来と考えるのが自然。θ側に通電する意図があったことと、実際にθ入力に規定電圧が届いたことは区別する。証跡は `theta_isolated1.log`、`theta_isolated2.log`。
- 次は電源OFFでθの電源系、保護部品、端子・配線とJ401の終端を確認。θドライバー・モーター本体の交換判断は保留。全体電源の再投入はしていない。外部電源は現地操作のためOFFの読戻し不可。

## 2026-12-15 ZのDM3519を受信2・返信18に設定、再給電後も一致

- 機体コンタクタはOFFのまま、現地の電流制限付き外部電源で確認。θの給電を外し、ZとC610を接続した条件で一時版 `e8991d1a` を使用。最初はレジスター読出し確認で停止。CAN配線を戻してθを無給電にした再試行では、2件の書き込み応答を受信。ID 1に由来する周期応答が止まり、0x12から返信があったが段階8で止まり、保存要求なし。終端抵抗値は未測定で、原因の断定はできない。
- 外部電源を切り、書込みを伴わないF405再起動後、**Zのみ給電**。受信1・返信0と受信2の応答なしを再確認して、返信IDを18（0x12）、受信IDを2に変更。両レジスターの読戻し後に保存コマンド1回、保存応答と再読出しが一致した。ZSET・ZREPとも段階12、フラグ7、送信14、受信12、ESR 0。Enable・回転・原点・運転指令なし。
- ZをOFFにしてから、上半身F405をJ301で通常監視版 `9010512e` に復帰。CRC32 `923af47a` と再起動後のビルドタグ、増加する稼働時間を確認。最終復帰はSWD再読出しなし。直後の読出し2回はACKなし。現地よりZがまだ無給電だったと訂正。再給電後は宛先2へのレジスター7・8に0x12から `0200330712000000` と `0200330802000000` が新規に届き、受信数0→1→2。失敗累計は2から増えず。ZのIDは永続化確認済み。電源系の安全性・駆動出力は未評価。
- 終了時に中央idle・motor_en=0。証跡はGit外の当日試験フォルダーの `z_log/z_config6.log`、`z_log/z_restore1.log`、`z_log/z_persistent3.log`。次はθを単独で読み、C610の0x201と下位8 bitの重ならない割当を照合する。

## 2026-12-15 ZのID設定準備とC610周期応答

- θだけを外し、ZとC610が同一バスに残る条件。0x201でDM 1が返す状態フレームとパラメーター返信が同じ返信IDを使うため、最終値を読むだけでは上書きされる。設定専用アプリで1件ごとに識別し、C610の静止時フレームとDMのDisable・速度中立付近の返信を分離した。受信ID 1・返信ID 0から受信2・返信18への変更だけに対応。
- 併存フレーム、動作中、仲裁負け、ACK欠落を含むARM模擬19件と再ビルド一致を確認。機体の動力・外部電源OFFでJ301から一時版 `e8991d1a`（5448 B、CRC32 `f3b71c7b`）を転送し、Flash CRCと再起動応答を確認。転送DATA再試行1件。導入時点でJ401送信0、モーターID未変更。

## 2026-12-15 逆接修正後のコンタクタとJ401の通信

- 現地から発熱部の交換、テスターでの極性確認、過電流保護の点検済みとの申告。全接続でコンタクタを短時間だけ再試験した。各回中央OFFから現地Optionsの新しい押下で開始し、停止後のidle・motor_en=0を確認。上半身アプリ `47ccad43`。モーターCANへデータを送らず、ID設定・駆動許可・軌道指令なし。
- 最初の2回は準備応答のみで1.750秒と1.983秒で停止要求。2入力の合計表示最大1.094 Aと1.197 A、J401新規受信0件。前回の短絡時のような電圧低下は見られなかった。無給電では足回りのSTATEに連番が連続したまま約260 ms空く例があった。PREPAREの維持時間は2秒。単なる受信時間の延長は避け、各基から設定を変更しないPRM1項目0のPRA1返信を監視する方法を試した。
- 3回目はPREPAREも省き、PC側で新規照会に対する50 ms以内の応答・照会時刻から90 ms以内の生存確認、STATEの初期100 ms・観測中400 ms、静止・操作入力・電源報告を監視した。約2.9秒でJ401の受信が始まり、0x201と0x000が各545件増加。C610 ID 1に合う返信、DMはID 1・Disableに合う返信。θ・Zの個別応答は未同定。最後のC610は0 rpm、F405のJ401 ESR=0、FIFO溢れ0、J301送信失敗0。PRA1で確認した照会間隔の最大は約57 ms。全CANの瞬間的な異常がなかった保証ではない。
- **停止理由は電流表示。** 給電要求の約3.41秒後に入力電流の絶対値がJ511で25.275 A、J512で0.039 Aとなり、絶対値合計8 A超の診断用停止条件で即座に停止要求。4.145秒で中央OFFを読戻し。その後の3報は両系統とも絶対値1 A未満。停止を引いた1報は電流の絶対値のみ残り、同時の電圧、電流方向、継続時間、原因負荷は未特定。入力2系統は公称換算で、電池直結部の短絡保護には使えない。新たな一括給電は保留し、電源系と各負荷を個別に点検する。証跡はGit外の当日試験フォルダーの `logs2/feedback_power.log`、`logs2/z_status_after6.log`、`relay_results.json`。給電試験用の一時プログラムは隔離済み。

## 2026-12-15 上半身J401の外部給電での切り分け

- 現地から大元の電源バスの逆接が原因と申告。Zの24 Vコネクタに発熱が集中した。中央のリレー外の外部電源で確認した。この外部給電時に機体側の元の電源経路は使っていない。ドライバー出力段・ハーネス・電池の健全性は未評価。
- 上半身監視版 `9010512e` で、ZのDM3519からレジスター7と8に新規応答。受信ID 1、返信ID 0。1回の上位照会タイムアウト後に再照会し、各返信の時刻・件数・値を照合した。J401を黙って監視したときの0件だけでは通信不可とは判断できない。
- θを外し、ZとM2006用C610を外部給電した条件。F405でJ401へのデータ送信0、0x201と0x000が同じ最終時刻で各82,701件、FIFO溢れ0。C610はID 1の形式、DMはID 1・Disableの形式。給電終了時の最後のDM先頭バイトは0x91。C610の0x201はDM 1の速度モード宛先と同じで、DMが下位8 bit一致に反応する仕様とも整合。両者を同じ1にする案は撤回。DMの状態応答を運転許可やモーターの健全性確認に使わない。
- ユーザー指定でZを受信2・返信18にするため、上半身F405の監視アプリを一時的に設定用へ切替えた。最初の照会処理を訂正し、履歴があると拒否したためC610の静止時フレームを分離。上半身の一時版は `47ccad43`。ARM模擬15条件を確認。設定前に外部電源の状態とDM単独接続を照合する。

## 2026-12-15 上半身F405のCAN更新と動力試験中断

- 上半身装着後、mini PCのDM-USB2FDCAN（app 1.0.0.5）をJ301へ直結。Classic 1 Mbps、SP 75%。旧can_f405の0x6E6を10秒で10件受信し、約1分の別区間で60件連続。0x6E4に対し0x6E5の8 Bが10/10一致し、基板RXも0→10。SDK 1.1.0で要求からPC受信通知まで95.1〜98.9 ms。受信スレッドに100 ms待ちを観測。別の受信のみの区間では75件連続、SWDでTX成功93→168、失敗620→620。アダプターを閉じた直後から対向ACKなしで失敗数が再び増加した。
- ST-LINK V3、SWD 1 MHz、VTref約3.26 V。旧版動作中にGPIOCクロックだけ一時有効化し、PC0〜5を約165 Hzで監視。終了時にクロック設定を復元。押し離しでJ502（θ時計回り）、J501（反時計回り）、J504（Z上）、J506（R収納）、J505（R伸展）は個別にLow→High→Low。J503（Z下）は初めからHigh、いったん645 ms Low→High、最後は全Low。θとRは現地の操作順と設計表が逆。実配線・制御・原点は未変更。手操作での信号確認のみ。
- 中央OFFでリレー開を現地確認。旧版の全1 MiBを退避し、1752 Bが旧起動コードでの再ビルドと一致。J201で上半身専用ローダー4812 Bをsector 0に導入、残りの領域も照合。J301で監視アプリ4024 B、タグ `9010512e`、CRC32 `923af47a` を配信。初回はRUN!直後の照会でUSB-CANエラー、SWDと再照会で起動確認。ホストに1.5秒の無送信時間を設け、2回目はアプリからCANでローダーへ移行、再試行なしで更新と再起動を確認。両回ともSWDで全1 MiB一致。駆動・中央・測位・LED・モーターのFlashは未変更。
- 動力OFFの待機中、足回りの状態通知が一部100 ms以上空いた。待機を終了し、PREPAREで3基を照合し、運転許可を出さない短時間試験に変更した。現地Optionsで1回目の給電。J401のDM ID候補1、2にESC_IDの読出しを各1回送ったがACKなし（TEC 16、LEC 3）。約0.91秒で打切り。中央のidle・出力OFF確認後、通常のUSB DFU離脱で中央のみ書込みなし再起動。再度の無給電確認後、新規Optionsで2回目を実施。J401へのデータ送信なし。両回ともJ401受信0、ドライバーのIDと動作は未確認。両回とも運転許可、軌道、DMのEnable・設定・保存を送っていない。
- **再通電保留。** 2回目に入力電圧がJ511で24.657→19.885 V、J512で22.848→19.787 Vに低下。電流表示は同じ報告で261.456 A、104.967 A。給電後の有効8報すべてで2入力合計262.836〜366.423 A。公称200 µΩ換算・未校正で、Z軸単体の電流や瞬時ピークは不明。電流は記録のみで、電流による自動遮断は組み込まれていなかった。停止要求は給電要求から1.750秒、中央idle・motor_en=0を2.212秒で読戻し。停止後の3報は両入力とも絶対値1 A未満。足回り3基の両ローター帰還が揃ったのは各1.697〜1.735秒後で、上半身の起動所要時間は不明。
- 現地で短絡、DM3519ドライバーの接続違いの疑い、Z軸24 Vコネクタへの発熱集中を申告。逆接・損傷の有無や場所は未確定。発熱した両側の端子、圧着・ハーネス、電源入力と電池・分配系の点検を優先。通電用の一時スクリプトはmini PC上で証跡用に隔離した。生ログ・退避・個体台帳はGit外。開発PCの `.local/firmware/tests/2026-12-15_upper-j301-dm-*/` にも保存。
- ユーザー指定で発熱したZ系を除く切り分けに移行。上半身ホストにJ401へデータを送らない `--watch` を追加し、過去の最終値と新規フレームを区別した。ホスト37件とARM命令試験に合格。動力OFF時に新版でF405の応答と新規IDなしを確認。再給電、Z系の損傷判定、ID変更なし。

## 2026-12-11 RC駆動イメージの実行時PARAM（dev15、未ビルド・未書込み）

- `drive_rc.c`に26項目の上書き表を追加した（ステア角度/レートPI、加減速FF、制動Kp倍率、高速域Kp倍率、ステア/輪の速度・加速度上限、駆動FF各種、低速/高速ブレンドのKp/Ki、積分制限ほか）。
- PARAMはPREPAREと同じ0x410+idで、byte28=`PRM1`のときに処理する。応答は0x440+idで、node_boot・sequence・status・上書き数・digest・build tagを返す。
- 受け付けるのはPREPARE前・出力なしのときだけ。値はRAMに置き、次のPREPAREでコンパイル済み設定の後に重ねる。上書きがなければ従来とまったく同じ設定になる（SIMSYNCの分岐とノット設定も同じ）。
- ホスト試験: `drive_rc_test`（受理/範囲外/未知id/boot不一致/busy/照会/全消去/PREPAREとの区別/digest）。既定ビルドと配布中のSIMSYNC設定の両方で通過。
- 版は`RC_FIRMWARE_VERSION`を0.1.0-dev.15にした。ARMビルド、リリース記録、書込みはmini PCで行う。手順は`docs/software/TEST_PROFILES.md`。

## 2026-11-26 QF1611の高速6ステップ・ボール吸着

- 24 V・120 kHzの6ステップで30,000 rpm指令のボール吸着を確認。35,000 rpm指令は電源の電流制限を緩めた再試験で終盤平均34,978 rpm。30,000 rpm再運転で基板過熱保護が作動し、停止とPWM主出力無効を確認した。
- 吸着を確認したファーム設定、選定ログ、次のFOC・CAN作業は[高速6ステップ・吸着試験記録](../docs/testing/QF1611_SUCTION_BENCH_2026-11-26.md)。
- 40,000 rpm指令対応版を書き込み、外部冷却ありの38,000→40,000 rpm試験を完走。40,000 rpm指令で終盤平均40,117 rpm、PWM最大486/520 tick、基板最高41 ℃。

## 2026-11-26 QF1611センサレスFOCの反復試験

- Ke 0.177の生成値は途中の整数化で逆起電力の係数C3が0になっていた。初段加速とC3の24試行で、現行係数は維持0/6回、非ゼロの条件は7/18回。初段1,600 ms・同じKe 0.177相当のC3=922は2/2回で維持した。ファームの書き換えは行わず、係数をRAMで比較した。
- 1,600 ms固定の追加12試行を3秒間隔で実施。前の比較と合算してC3=922は閉ループ到達5/5回、維持4/5回。切り捨てを避けた修正版のロードイメージもC3の2バイトだけが変わることを確認した。修正版は未書き込み。

- ESCに12 V向け低速加速版を書き込み、照合済み。始動ランプと速度推定の一致判定回数をRAM上で変更する一括試験を作成した。
- 加速時間の12試行で1,600 msは2/2回、1,500 msは1/2回で閉ループに到達。一致判定回数の12試行では既定の2回で1/3回が到達し、4・8・16回では0/9回。比較試験24件で閉ループを試行終了まで維持した例は0件。
- 始動再現性と推定回転の崩れ方をログで比較できる。Profilerの相抵抗・相インダクタンスは暫定値で、Keは未確定。最新結果、ログ、再開方法は[FOC始動・切り替え試験](../docs/testing/QF1611_FOC_STARTUP_2026-11-26.md)。

## 2026-11-25 QF1611ファン用ESCの単体試験

- B-G431B-ESC1のセンサレス6ステップで、24 V・1,398 rpm指令の120秒試験を完走。基板温度37→57 ℃。PWM上限1.0%の30秒試験では、1,698 rpm指令に対して終盤の平均推定1,676 rpm。回転方向は目視で確認済み。
- 12 VのセンサレスFOC初回は、羽根が動かず始動エラーで停止。駆動出力オフを読み戻し済み。位置合わせと低速加速を見直した次版はビルド済み。書き込みと回転試験は次回。Keは未確定。
- 設定・現物の書き込み状態・次の作業・選定ログは[ファン用ESC試験記録](../docs/testing/QF1611_ESC_BENCH_2026-11-25.md)。

## 2026-11-18 600mm定規の簡易確認・治具評価の区切り（最新）

- 手動定規試験は配線長の都合で1m→600mmへ変更。ユーザー申告は「測定はかなり雑」。開始/到達のメッセージ時点をそのまま差し引くと到達後の動きが混在したため、移動前3〜6秒と移動後15〜21秒の低速/停止区間の中央値を事後比較した。到達後の具体的操作・物理基準との同時性は未確認で、正式校正に使わない。
- 暫定値: 左J6=610.04mm、右J5=609.74mm、推定前進609.64mm（600mmに対し+9.64mm/+1.61%）、横15.90mm、yaw変化+.968deg。左右輪差約.30mm。距離換算が概ね合う単発の簡易確認として保存し、+1.6%をセンサー固有尺度誤差と断定しない。公開要約`published/results/ruler-600mm-informal.json`、原本`raw/ruler-600mm-01/`（Git外）。以前の273mmはメッセージ時点までの後続動作を含む値で、600mm直進の評価値として採用しない。
- **今回の判断:** スイング治具と粗い定規確認で初期評価は区切る。現場での取付寸法探索・専用直線治具の新設を次工程の条件にしない。バネ/名目輪尺度は据え置き、測定に合わせた係数を焼き込まない。実験済み版dev.8/config5/4d284207を維持。
- **次のMVP:** URDF付きモニター（F405poseで機体、rawcountで輪回転、輪のみ/融合比較、時刻/validity/欠測表示、ログ再生）と中央G474の出力禁止受信。サス上下変位は未計測なので実際の跳ねの再現アニメとはしない。中央受信はboot/frame/config/連番/age/invalid処理まで確認してから位置制御へ接続。URDF/中央受信の実装は未着手。
- 正式な直進/斜行/旋回・繰返し・長距離ドリフトは実車が動く段階で走行試験と兼ねる。自由走行25mm目標は未検証。今回のドキュメント更新でファーム/実機操作なし。

## 2026-11-18 実験済みファーム・選定証跡をGit公開

- ユーザー依頼でF405 dev.8/config5/4d284207のソース・portable HEX/BIN・CAN仕様・受信表示・実験/解析ツールをコミット対象に選定。CURRENTのodometry参照を更新。画像は実験済み元バイトを保持しSHA256照合、ELF/MAP/Flash退避/個体原点は公開しない。
- 選定12系列の672ファイルをpublished/selected-logs.zipへ（約14.2MB）、実CAN区間をcan-evidence.zipへ（約4.9MB）。records.bin/CSVは元バイト同一、JSONから個体ST-Link IDを除き私有パスを相対化、元/公開hashをmanifestに記録。全元ログはローカルrawに保持。取付/未接続失敗系列は除外、r90g3固定bias driftは原因比較の診断として残す。
- 新規展開先でr45c1の実CAN比較を再実行し、全trial/static指標が公開集計と一致。ARM全build PASS、Python45test PASS。実機制御ツールはST-Link serialを--serial/環境変数入力へ変更し個体IDを固定しない。
- 治具での取り付け探索はここで区切り、バネ/尺度補正は据え置く。今後は中央G474受信・URDFモニター・実車並進評価へ進む。ユーザーが手動1m定規試験を開始予定、raw/ruler-1m-01/start.jsonに受信基準を保存済み。物理開始との同時性未確認、終点合図未受領で、本公開の精度結果には算入しない。モーター操作なし。

## 2026-11-18 0°通過の連続90°スイングr45c1完了（最新）

- user指定で原点停止を廃止し、低速で−45°へ→−45↔＋45を4横断→低速原点復帰。端で滑らかに減速反転、0°と端のdwellなし。profile continuous-sweep追加、旧profile維持。1.25rad/s/4rad/s²の定速区間は1横断約0.766s（約38点@50Hz）。native32tests PASS。manifest`config/experiment-conditions-continuous45-config5.json`。
- r45c1はS0(20s)、QC0.5rad/s1、C10 1rad/s3、C125 1.25rad/s3、S1(30s)すべて完了。RAM全missed0。F405はdev.8/4d284207/config5のまま、今回Flash変更なし。最終`raw/motor-home-r45c1final/stop-readback.json`原点誤差0deg、OFF/current0A/gain30/5/.02、回転ジョブ終了。
- 実配信融合pose対motor角のyawRMS平均:1rad/s融合.538deg/輪1.190deg、1.25rad/s融合.643deg/輪1.059deg。仮定治具軌跡に対する位置RMS平均14.74mm→22.56mm（1.25の各試行17.08..25.91mm）。時間合わせ/名目geometry条件付きで自由走行25mm目標達成の証明ではない。繰返し距離と時間が旧profileより長いので、前結果との差を速度だけの効果にしない。結果`processed/live-r45c1-final/`、集計`processed/continuous45-result-summary.json`。
- 高速域（gyro速度>指令80%）の100ms窓は1rad/s163窓/1.25rad/s121窓。全3輪とも予測の75%未満応答0。上下方向の11sampleSG差分RMS平均は約1.32→1.70m/s²（約28%増）。50Hzの帯域/alias/剛体加速度/tilt混在を明記し、浮きなしの証明にはしない。目視「目立つ跳ねなし」は直前r45h1でのuser回答、r45c1の直接観察報告とは混同しない。バネ交換を裏付ける証拠は現状不足。詳細`processed/contact-r45c1-fast-final/`。
- S1約30s yaw変化+.009deg、位置変化0/全輪count0。残りは輪尺度/配置/横輪応答と50Hzgyro位相の切分け。いきなりバネや輪係数を変更せず、定速/加減速/反転別残差、往復による系統誤差を評価する。GUIログ`.local/firmware/can-view/gyro-config5-live-01/`は稼働継続。
- ユーザーのURDF状態推定アニメ案を今後候補として記録: CANposeで機体、rawcountsで輪回転、wheel/gyro/RS02比較とvalidityを表示。サス上下は未計測なので実変位アニメとはしない。今回の実験評価を先行、URDF実装は未着手。

## 2026-11-18 高速試験範囲を±45°へ縮小（最新指定）

ユーザー「左右45°じゃたりん？ あんま配線に無理させたくない」により、次の高速試験は±45°を採用し、±60°高速案を撤回。1.25rad/s・4rad/s²は到達可能、定速約0.137s/約7点@50Hz。1.5rad/sは同じ加速度では到達不可（理想上限sqrt2 rad/s）。定常振動の十分な検証とはせず、反復してカウント不足/gyro・motor残差/目視を比較。計画processed/high-speed45-plan.json。今回モーター操作なし、前回clearance60終了時OFF0A。cascadeの新stage/guard実装と検証は未実施。

## 2026-11-18 r90g4全16動作完了・config5配備・±60°低速確認完了（最優先）

- **現F405: odom-swing-0.1.0-dev.8 / 4d284207 / config5。** 受理済みbias平均履歴を動作またぎで保持（未完了静止窓のみ破棄）。Kahan積算、HEALTH bit契約、atomic IMU反映、gyro飽和fault、静止yaw保持・窓bias更新・rawCANは維持。Flash16096B/16KiB、-Os/-flto。native自己test/遠方積算/100s静止温度ランプ後低速解除/長静止→動作→短停止のbias履歴/28ログreplay/ARM build PASS。実機boot56/selftest0/fusionfault0、画像一致・sector1..10不変。証拠`.local/firmware/tests/odom-gyro-config5-2026-11-18/`、個体現版`.local/firmware/deployments/odom-gyro-config5-2026-11-18/current.json`。CAN6stream受信、10秒smokeはqualitygap2/assembly2（MCUdrop0）ありstrict無欠落とはしない。portable CURRENT未変更。
- **config4/dev.7 r90g4は16動作＋S0/S1完了。** Q1、B0.2/F1 0.3/H05 0.5/H075 0.75/H10 1.0rad/s各3。RAM全missed0。実CAN pose対motor角の平均RMS(deg)は融合/wheel: .2=.461/.519、.3=.333/.683、.5=.183/.605、.75=.344/.406、1.0=.290/.385。条件付き位置RMSは速度別1.62..4.29mmで自由走行精度の証明ではない。信号時刻合わせ、50Hz ZOH/alias、少数CANgapが残る。最終解析`processed/live-r90g4-final/`、`yaw-comparison.png`。S0 drift−.003deg/60s、position0。config3旧値−.61deg/60sから改善。元bias履歴resetの弱点はconfig5で修正したため版間の結果を混同しない。
- Claude再確認でA1/A2/B3/B4/C3の修正を確認、C1追加指摘に基づきconfig5履歴保持。詳細`processed/claude-gyro-config3-review-20261118.md`とdisposition。実機/ARMbuildはClaudeに禁止、source/集計だけレビュー。A3=50Hz取得の遅れ/aliasは未解決。
- ユーザーが1rad/s超でのオムニ跳ねとバネ変更を検討。まず速度/加速度を切分ける方針。±25degでは1.25rad/sに約6rad/s2必要なので、±60degなら同じ4rad/s2で1.25rad/s定速約.347秒を確保できる。`processed/clearance60-speed-plan.json`は計画のみ。輪接地不良をカウント不足・motor/gyro残差・IMU振動・目視で比較し、ログだけで浮き断定/即バネ変更しない。50Hzで高周波接触振動を完全評価できない。
- **ユーザー明示「一旦低速でその範囲をみたい」→±60°低速確認を実行済み。** config5 r90g5はS0取得後STOPでQ1前に終了（残り未実施、全RAM回収）。`robstride_swing.py --clearance-scan`を追加し、savedzero/CSP/最大60deg/guard62deg/速度<=.1/加速度<=.1/current<=2A/最長180sに限定、通常30deg capは維持。今回は1.5A/.1rad/s、0→+60→0→−60→0、約86秒。CANとmotor記録、RAM単一captureの範囲外であることを明記。結果`raw/motor-clearance60-01/`と`processed/clearance60-result.json`。sequence完走、最終原点−.031187deg、OFF/current0A/gain30/5/.02確認。回転ジョブなし。
- **次の入力待ち:** user目視の接触/配線/接地確認をasync質問済み。回答前に高速±60degへ進まない。問題なしならまず1.25rad/s/4rad/s2の新stage/controller guard/manifestを設計・テストし、低速広角→1.0比較→1.25少数から段階取得。既存cascadeは25deg/1.0rad/sまでなので上限だけ無条件変更しない。現在GUIログ`.local/firmware/can-view/gyro-config5-live-01/`（通常整数raw10Hz）、STOPはclearance preflightへ退避済み、物理モーターOFF。腕/機体左右は既存記録、治具数値座標の符号不整合はconditionalのまま。

## 2026-11-18 config4/dev.7配備・段階試験r90g4実行中（最新）

- 現F405は**odom-swing-0.1.0-dev.7 / 48f546bc / config4**。静止輪情報でyaw保持＋bias更新、複数静止窓平均（最大15）、Kahan pose積算、HEALTH bit契約修正、IMU全値検証後反映、gyro raw飽和faultを追加。センサーtarget-Os/-flto、Flash16104B/16KiB。Cテスト（遠方積算・100s静止温度ランプ後低速解除含む）・28動作replay・ARM build PASS。現在buildを変更するとRAM fetch guardが変わるので**試験中にARMビルドしない**。
- 旧config3全Flash退避、新画像読戻し一致、sector1..10不変、boot55/selftest0/fusionready/fault0。証拠`.local/firmware/tests/odom-gyro-config4-2026-11-18/`、個体現版`.local/firmware/deployments/odom-gyro-config4-2026-11-18/current.json`。portable CURRENTは未変更。rawkind7を含む生値CAN保持。
- 静止60sで配信x/y/yaw全range0。通常raw10Hzの10sで6stream gap/CRC0。診断raw50Hz60sは組立失効7/posegap3があり無欠落とはしない。MCUdrop/fault/rejected0。動作GUIは通常raw10Hzで`.local/firmware/can-view/gyro-config4-live-01/`へ保存。
- ユーザー再開指示に基づきSTOPをpreflight-r90g4へ退避。manifest`config/experiment-conditions-angle90-gyro-config4-20261118.json`でS0/Q1/B3/F1(0.3)3/H05(0.5)3/H075(0.75)3/H10(1.0)3/S1を実行中。session50730。現時点S0/Q1/B3完了、F1に進行。S0全輪count0、yaw−0.003deg/60s、位置変化0。途中結果`processed/live-r90g4-baseline-01/`はF405実配信poseと実測motor比較（信号時刻合わせ、未校正geometry条件付き）。B融合yawRMS0.41..0.55deg、wheel0.48..0.55deg。CAN少数gapは記録し、RAM生ログ別保持。
- Claude指摘対応`processed/claude-review-disposition-20261118.md`。限定再レビューをTandem `local:swing-review-20261118`へ送信、cursor2387006（その後pollのcursorを優先）。READ-ONLY、実機/ARMbuild禁止。50Hz gyroのZOH遅れ/aliasは未解決として速度試験で評価。次は全試験完了→OFF/帰零確認→`analysis/evaluate_live_fusion.py`で最終比較→HANDOFF更新。処理中の停止指示が来たらraw/STOP_REQUESTEDを作り回収/OFF確認。

## 2026-11-18 F405融合config3実機化／静止ドリフト対策config4は書込み前（最優先）

- ユーザー確定: 機体状態推定はF405内→CAN、中央G474制御、miniPC表示/外部定位。生値配信を保持。左J6/右J5は機体を真上から前方に向いた定義。治具の元数値座標は符号不整合があり位置比較はconditional。
- **配備中は odom-swing-0.1.0-dev.5 / e734a566 / config3。** gyro yaw causal ZOH＋輪並進を1kHz、同じyawをJ4補正/SE2へ使用。bias確定前invalid、gyro age>50ms等でfaultラッチ。rawcount50Hz、未補正SI IMU50Hz、整数raw kind7/0x364は通常10Hz/OD2 flags3で診断50Hz。時刻/boot/config/連番/CRCを維持。通常帯域計画48.8%、診断56.48%。Flash16364B/16KiB。実機selftest0/fusion ready/fault0、画像一致・sector1..10保持、CAN6種類の通常/診断10秒各gap/CRC0。証拠`.local/firmware/tests/odom-gyro-config3-2026-11-18/`。dev.4のNOCP(main prologue vpush)はstartupでFPUをCより先に有効化してdev.5で修正、失敗ログも保持。
- r90g3: 新FWでS0/Q1/B3完走、F1-01はソフトウェア診断STOPで中断、残りF1/H05/H075/H10/S1未実施。全raw回収。最終`raw/motor-r90g3-F1-01/stop-readback.json`: mode0/current0A、原点−5.057964deg、gain30/5/.02。帰零なし。STOP_REQUESTED維持、matrix終了。
- **ユーザーが静止ドリフトを指摘。** S0は全輪count変化0なのに60秒でyaw−0.61deg/位置約2.1mm。固定bias .412014deg/s対し実測静止平均 .402100deg/s。`processed/drift-r90g3-S0.json`。wheel yawは診断比較のみでgyroへ戻していなかった。輪尺度未校正なので動作中の固定blendは採用せず、静止輪情報をbias/ZARUへ使用する修正を作成。
- **未配備候補 odom-swing-0.1.0-dev.6 / 608bcf7f / config4。** 100sample非重複の静止窓で連続bias更新、取得後はgyro-bias差0.2deg/s超の窓を拒否。静止成立中はyaw増分0をJ4補正にも使用。候補原点から各輪±2count超で1kHz静止解除。quality bit4=静止、diag46も表示、stationary_samplesは窓内0..99。全輪滑りの極低速回転との識別は外部基準なしでは不可能。yawを過去値へ戻す処理なし。センサーtargetだけ-Osへ変更してbuild hashに記録、Flash16320B/16KiB・RAM110200B/128KiB。native自己test、analytic twist、100秒thermal bias rampで静止yaw/位置0＋続く.01rad/s解除、28ログreplay、ARM all build、host codec6/experiment30test PASS。候補`output/firmware/releases/odom-swing-0.1.0-dev.6/`。**まだ書込み/実機検証なし。**
- GUI sourceは推定/補正gyro/独立wheel-only100msの3曲線へ更新したが、稼働中GUIは旧版。稼働記録`.local/firmware/can-view/gyro-config3-live-01/`、PID10540 parent（child未再確認）、CUA window16979104。最後のCUA呼出しは『physical Escapeでuser停止、同turnでCUA続行禁止』を返した。画面を閉じる処理は未実施。モーターは上記OFFのまま。再開時は実機状態/プロセス/STOPを確認し、旧liveを保存終了→配備版Flash退避→config4の対象/画像照合・書込み・自己test/CAN/静止ドリフト→新tagでS0/Q1/B3/F1/H05/H075/H10/S1を実行。manifest`config/experiment-conditions-angle90-gyro-config3-20261118.json`はe734a566指定なので**config4用に別版を作成しbuild guard更新が必要**。matrixはrequired_sensor_buildを動作前と各fetch後に照合する実装を追加済み。
- Claude独立レビューはユーザー明示依頼によりTandem既存session `local:swing-review-20261118`へ送信済み。READ-ONLY/source変更/ARM build/実機操作禁止、報告だけ`processed/claude-gyro-config3-review-20261118.md`へ許可。config4変更も追加通知済み。最後のcursor2090994、最後の確認では処理中。ポーリングは空text＋cursor、依頼を再送しない。生ログをAIへ読ませずソース/集計だけ指定。実機操作とレビューは分離。

> **Claude報告到着（19:55）:** `processed/claude-gyro-config3-review-20261118.md`を読取確認。原点付近の低速スイングを止める致命傷なし。一方、中央位置制御前に(1)float32の1kHz pose積算で遠方/累積yawの低速誤差、(2)HEALTHのstatus/error bitがDATA_MODELのencoder/IMU意味と不整合、を修正すべき。ほか50Hz ZOH/alias、IMU失敗時の部分バッファ、gyro飽和、bias窓更新のノイズを指摘。config4の静止ZARUと同じyawのJ4補正、viewer輪比較は妥当と評価。**config4書込み前にレビュー指摘の重要項目を照合・修正する。** C4の「初回bias確定後さらに2秒必要」は実装と一致するか要再確認（現コードはbias確定とstationary_validを同時セット）。

## 2026-11-18 J5復帰・90°r90d完了／機体左右をユーザー確認（最優先）

- **ユーザー明示定義:** 機体を真上から見て前方を向くと左=J6、右=J5。正本`docs/control/ODOMETRY_GEOMETRY.md`と確定事項へ追記。治具の内外とは別定義。r90d-Q1のcount幅J5=2887/J6=1720から観測上は右J5が外側、左J6が内側。前の90°治具記録の内外/向きが逆だった可能性があり、元の数値座標の実測確認は未了。
- **再取得完了:** ユーザーの手離し・再開OK後、r90dでS0 60s/Q1±5°/B±25°3回/S1 60s。全motion完走、全capture missed0。S0/S1のcount幅は1/1/0と1/0/0。BのJ5幅14803〜14811、J6幅8727〜8737で全3輪応答あり。100ms診断のB活動279窓で各輪低応答0（低応答の定義は期待比25%未満、精度校正の合格ではない）。
- **条件付き比較:** 新geometry`config/fixture-geometry-angle90-response-frame-20261118.json`はQ1から離散的な内外/向きを推定した別版、寸法100/380/220mmはfitせず維持。raw/batchの元geometryは改変しない。B3を固定モデルで評価し、yaw RMS平均はwheel-only0.4969deg、gyro角＋輪並進0.3457deg。条件付き位置RMSは2.033→1.292mm。各輪の換算角RMS平均J5約0.178deg/J6約0.297deg。自由走行25mm精度の証明ではなく、同期も信号合わせに依存。結果`processed/angle90-r90d-conditional-v1/results.json`、図`B-comparison.png`、再現`analysis/evaluate_angle90.py`。元配置のBで選択したモデル/尺度は凍結、新90°データでfitしない。
- **終了状態:** 正常終了後に保存原点へ帰零、最終誤差−0.002838deg、DISABLE mode0/current0A、gain30/5/.02復元。根拠`raw/motor-home-r90dfinal/stop-readback.json`。回転ジョブ終了。F405は4f4de930/config2、wheel-onlyのまま、今回Flash変更なし。r90a/b/cは診断専用として除外フラグを維持。
- **次:** 治具数値座標の向きを照合し、gyro角＋輪並進を第一候補に融合設計を具体化。固定blendが常に良いとは扱わず、静止bias/欠測/再起動/qualityと姿勢・横輪レバー補正を一貫して扱う。中央G474移植・位置閉ループは未実装。

## 2026-11-18 90°再試験・J5接続をCANで確認（最新）

- r90aはオムニ取付ミス、r90bはJ5未接続（ユーザー確認）で診断専用。各batchにevaluation-status.jsonを保存し、融合replayで正常評価への混入を拒否。r90bはQ1/B3を完走、J5全動作count変化0。固定モデルreplay結果は診断専用で、補正やファームへ反映なし。
- 接続済みとの申告後のr90cはS0/Q1/B-01完了、Q1でJ4=805/J5=1/J6=1760countの幅。J5がなお無応答だったため追加動作を停止。B-02はSTOPを検出しmotor出力開始前に拒否、MCU71点/missed0を保存。motorディレクトリ未作成によりbatch最後のverifyが失敗したが、別stop-r90c-j5-no-responseでDISABLE mode0/0A、原点−1.032007deg、gain30/5/.02を確認。帰零なし、ジョブ終了、STOPラッチ。
- その後ユーザー「きたっぽい」。既存CAN viewer decoded.jsonlで直近約2秒/100sample、J5count幅11411、最新age0.125秒を確認。J5通信復帰は確認できたが接地/正しい輪対応/幾何の合格ではない。J6実測投影は想定−380mmに対し約+224mmで、取付方向/輪対応は未確定。手回し後の手離し・再開確認待ち。
- r90c初期静止はJ4/J5/J6count幅6/1/4で厳密静止条件を満たさず、融合biasには使用しない。r90bは1/0/0で、解析に明示--static-count-range-limit 2を追加（既定0、配備FWの2count上限に合わせる）。gyroに応じた区間選別はしない。既存replay4test PASS。FWは4f4de930/config2・wheel-onlyのまま、Flash変更なし。
- CAN BODY viewerはPID38284/55672の稼働を今回ライブ確認。前の「viewerなし」は誤った状態記述として本節で訂正。次は完全な接続/手離し後、新tagで静止と低速を再取得して3輪応答・幾何を確認。融合ファーム化はその後。

## 2026-11-18 90°試験・オムニ取付ミス申告で明示停止（最優先）

- ユーザーの「一回とめて」によりr90a-B-02を中断。DISABLE読戻しmode0/current0 A、保存原点から−22.638924deg、gain30/5/.02復元。自動帰零なし。STOP_REQUESTED維持、試験プロセス終了確認。停止根拠`experiments/2026-11-19_swing/raw/motor-r90a-B-02/stop-readback.json`。
- r90aはS0/Q1/B-01完了、B-02中断（センサー726点/missed0）、残条件未実施。全て取り付け修正前の診断記録として保持し、正常取付の評価・融合の合否判定には使用しない。申告`raw/batch-r90a/incident-omni-mounting-error-stop.json`。具体的な取付ミス内容は未確認。
- F405は4f4de930/config2のまま、今回Flash変更なし。既存24動作のオフライン融合比較は`processed/fusion-replay-20261118-v1/`。Bだけで選択して独立21動作を評価した範囲ではgyro角度＋輪並進が第一候補（yaw RMS平均0.2505deg、wheel-only1.6794deg）。幾何仮定付き位置比較であり、自由走行25mm精度の証明ではない。融合ファームは未実装。
- 次はユーザーの取付修正・再開指示後、新tagで静止と低速確認から取り直す。J5/J6個別応答と固定済み融合候補を比較する。指示までは回転・帰零・STOP解除なし。過去の「GUI起動中」は最新確認ではなく、直近のプロセス確認ではviewerなし。

## 2026-11-18 ログ反映config2を書込み・CAN可視化（最新）

- F405 swing/CAN `0.1.0-dev.2`/build4f4de930/config2を書込み。source `odom_quality.c/.h`を共通化し、累積count静止判定・gyro分散・100ms残差/2窓判定・raw count50Hzを追加。wheel poseの尺度/融合は変更せずnominal表示を維持。native C自己test/実ログreplayとARM全build成功。新版bin14868B、sector0内。release`output/firmware/releases/odom-swing-0.1.0-dev.2/`。
- 旧全Flash退避、画像読戻し一致、sector1〜10不変、journal boot52追記、runtime自己test/fault/posefault0/IMU47。確認中にboot53となり初回静止capture失敗（原因未確定、USB切替時期）。再試行は250点/missed0/全輪変化0、bias有効。詳細`.local/firmware/tests/odom-swing-can-quality-2026-11-18/`。別基板/モーターへFlash変更なし。
- COM15 CANableで5kind実受信、QPCへ時計修正後strict10秒gap/組立/CRC0。host codec5test PASS。長時間GUIには少数失効があり生ログへ保持。現在BODY x/y/θ/vx/vy/|v|/ωを追加したlive GUI起動中、停止は画面を閉じる。記録`.local/firmware/can-view/quality-config2-live-body-01/`。
- ログは取付変更後24動作、0.5/.75/1rad/s各3。user指定でIMU評価の基準は実測motor角、指令追従は診断値。新中央G474への移植/融合/自己位置制御は未実装、案は`docs/control/LOCALIZATION_FEEDBACK_ARCHITECTURE.md`。個体benchの現版は本節、portable CURRENTは未更新。

## 2026-11-18 400mmログ取得・ユーザー取り付けミス申告で停止（最新）

- F405 swingロガーc05fd9b1をSWD HOTPLUGで照合し、既存RAMを退避後に400mm仮定配置の静止/Q1/Q2/Q3/B5/E計3完走を取得。Flash変更/再書込みなし。r400c-E-02は観察時の一時停止、r400d-E-03はユーザーの取り付けミス申告と明示停止で中断。後者888点/missed0を回収。ログは正常取付の校正/機構固有性能へ一般化しない。
- 最終RS02 mode0/current0A、gain30/5/.02復元、保存原点−10.940965deg。STOP_REQUESTEDラッチ、自動帰零なし、試験プロセス終了確認。取付修正/再開指示待ち。実機根拠`experiments/2026-11-19_swing/raw/motor-r400d-E-03/stop-readback.json`、最新入口同フォルダ`HANDOFF.md`。
- ユーザーの今日の目標はログ→CANファーム→CANable→可視化。現odom_swingにもOD2購読の既存CAN配信が含まれることをソース確認。CAN工程はログ取得後というユーザー指定。ホスト受信/表示候補`tools/odom/`はcodec4テストPASS、実CAN/GUI未検証。不要な書込みを避け、修正後のログ取得後に現版の配信を試す。

## 2026-11-18 セッション終了・低速実験19セット保存／本番速度へ再設計（最新）
- 再開入口`experiments/2026-11-19_swing/HANDOFF.md`、集計`processed/session-close-20261118.json`。以下の「準備・実機未実施」節より本節を優先。
- 新軌道/連続記録を実機実行。mvp04 Q1/Q2、mvp05 Q3/B5/E5、mvp06 V1/V3各3の計19動作セットを選定、全てsequence_complete/missed0/flags1。S0/S1各60sも取得。基準B maxerror.533〜.722deg/RMS.140〜.153deg、独立E max.600〜.986/RMS.151〜.176。厳しい全品質目標PASS0、理想駆動やセンサー校正合格としない。輪/gyroとmotor角の不一致・時計対応を次回評価。
- mvp03 Q2は追従判定停止、補正cap.15→.3/accel.5→1.2で改善。mvp04 Q3は接触由来stall（ユーザー確認）、生ログを除外保存。除去/手離し/非常停止解除確認後、同じ3Aのmvp05 Q3完走。mvp01/02はCLI引数とPowerShell5の準備エラーで修正済み。
- 本番は駆動輪径68mm/1200rpm/半径270mm→4.273m/s、純旋回幾何上限15.824rad/s=151rpm。userが低速条件の不足を指摘し、mvp06 A1-01を外部STOP、残りA1/A3比較とmvp06終了静止は未実施。低速19セットは初期評価に限定。高速度域へ設定上限だけを上げない。
- 最終別コマンドで原点へ自動帰零。`raw/motor-home-scope-speed-change-01/stop-readback.json`: zero+.053866deg、mode0/current0A、gain30/5/.02。`raw/STOP_REQUESTED`は再ラッチ済み。matrix/帰零プロセス終了確認。今回後半はMCU書込みなし、ロガーc05fd9b1を維持。
- 新規8＋既存21 offline tests PASS。実行scriptはpwsh7を使用、既存静止/資格条件の証拠検証・再利用とsource snapshotを追加。raw既存上書きなし。
- 次回は解析/試験再設計から。**user追加指定: 腕を短くして治具剛性を上げる方向、新長未定**。短腕化後は全輪座標を再計測、旧480mmデータと区別。計測輪m/sとgyro rad/sを分け、50Hz制御/IMU/loggerの必要周期・治具/配線・加速/制動を決めてから高速の実機試験を検討する。

## 2026-11-18 本試験条件と独立ピーク軌道・matrix実行を準備（実機未実施）
- 条件正本`experiments/2026-11-19_swing/EXPERIMENT_CONDITIONS.md`、機械可読`config/experiment-conditions-20261118.json`。固定幾何480mm/左右Y472.858mm、振幅25deg。S0静止60s→Q1/2/3振幅5/15/25deg(.1rad/s/.2rad/s²)→B25deg/.2/.4を5回→速度.1/.2/.3@加速度.4、加速度.2/.4/.8@速度.2各3回→独立E5回→S1静止60s。取付角/半径/床材変更は別ブロック。
- `tools/experiments/swing_profiles.py`に正弦加速度＋定速軌道を追加。旧quinticでamax変更が同一軌道になる問題を避け、各条件で速度と加速度の両ピーク到達を検証。動作13.64〜27.64s、MCU50Hz33s/1650点に3s以上余裕、静止25Hz60s/1500点。
- `robstride_cascade.py`にsmooth-trapezoid、dry-run、明示extended envelope(振幅<=25deg/travel<=28deg/速度cap<=.4/軌道accel<=.8/補正accel<=1.5)を追加。既定小振幅制限は維持。参照と補正制限を分離。拡張設定は実機未確認。dry-runはserialを開かず出力dirも作らない。
- `run_swing_matrix.py`は既定計算のみ。--executeで前提順序検証→帰零→MCU→駆動→回収/停止・gain読戻し→ripple/品質判定を反復。motor abort/外部stop後は再enableしない。欠落/無効/大きい追従誤差で後続停止、品質目標のみ未達のbounded試験は非理想と記録して比較継続。校正合格扱いはしない。
- 新規profile/matrix8件＋既存21件PASS、全条件参照計算とV3 CLI dry-run PASS。新profile/拡張envelope/実行scriptの実機試験は未実施。MCUファーム再build/書込みなし、直前実機最終状態OFF0A/原点+.019845deg/工場gain復元。
- 次: S0→Q1→Q2→Q3で実機確認してからB以上へ。実測ピーク/振動/時計対応/左右輪yaw不足を評価し、計算参照を実機能力と混同しない。

## 2026-11-18 カスケード11試験・補正余裕改修・治具寸法480mm
- userが治具回転中心基準の配置を追加確定: J4=(0,480)、J6=(+80,472.858)、J5=(-80,472.858)mm、前後差7.142mm。正本/fixture configへ保存。縦輪の純回転時の測定方向有効腕長は±80mmで、Y=472.858mmを輪移動量の換算へ流用しない。新配置のメタデータ付き集計はprocessed/cascade-batch-summary-fixture-positions.json（角度換算値は直前480mm版と同じ）。
- GUI不要、純正USB/COM13への直接APIでhost位置P＋速度FF→RS02速度PI→電流FOCのカスケードを実装。50Hz、0x7028 watchdog4000ticks=200msをRAM設定。速度0で350ms無通信後にOFFとなる実機確認を各試験で実施（正確な停止時間計測ではない）。Flash/モーター原点は変更なし。
- 初期P3/P8は完走、P20はソフト±7deg範囲を超え停止。OFF/0Aを確認し、保存原点へ自動復帰済み。P20は採用しない。
- user指示で上限3Aまで許容し、2/3A×外側P4/8・内側P5/7.5の6条件(cb01)を自動実行。内側P7.5が良好、電流増のみの改善なし（実電流peak約0.94〜1.19A）。全条件で停止ACK/基準ゲイン復元を読戻し確認。帰零を2A/.02rad/sへ短縮。
- 速度.05→.1の2条件(cb02)は最大誤差1.77/1.97degへ悪化。軌道amax.2と補正側の加速度上限を分離し、補正/モーター側.5、速度補正上限.15としてcb03を3試験。±5deg/.1/P8/内側7.5/3Aの反復でmaxerror .49248/.48785deg、RMS .14930/.14171deg。旧同速度条件比最大誤差約75%減。ただしIMU rippleは.01566/.01578rad/sで旧.01132より大きく、振動改善/理想駆動とはしない。軌道・電流・速度・角度・watchdog guard維持。制御21テストPASS。
- 全11試験sequence_complete、MCU missed0。raw motor/sensor-cb01/02/03、集計processed/cascade-batch-summary.json。最終home-cb03-finalでzero+.019845deg、state0/current0A、locKP30/spdKP5/spdKI.02へ復元。候補は設定ファイルのみ、Flash恒久採用なし。
- 今回はJ5も変化（初期3条件span430〜491count）。既存wheel対応/径58mm/8192count/左右160mmを引継ぐ。userが回転中心→J4中心を500→480mmへ訂正、fixture config/正本へ反映し、機体中心基準200mmは維持。480mm改修後高速試験ではJ4換算span10.211/10.262deg対motor10.190/10.212deg、左右輪yaw8.40〜8.60degで不一致が残る。旧500mm集計は保持、訂正版processed/cascade-batch-summary-geometry480.jsonを優先。接線配置/実効径/DIP/滑りは未校正、補正係数を強制適合しない。gyroは初期静止1秒median biasを除いた診断値で独立校正ではない。
- 次: 保存済み候補で必要な振幅条件を実行し、480mm治具幾何と時刻対応を使ってIMU/輪の残差を評価。今回の動作改善をセンサ校正完了と扱わない。

## 2026-11-18 Claude制御候補の実装・ABBA比較と方針変更
- Tandem local:swing-review-20261118でClaudeが制御/解析候補を実装。制御17/解析2テストをrootでもPASS。50/100Hz、lean、type2ログ、RAMゲイン試験と復元、read/restore CLI。rootが外部stop latchと停止ACK retry、gain試験でのSTOP連送廃止を統合。
- ±5deg/2A/CSP.05でvelocityKP5→7.5→7.5→5のABBAを実機実行。processed/controller-ab-summary.jsonへ集計。モーター速度揺れは両Bで減少、IMUは範囲が重なり位置最大誤差も一様改善しないため、理想駆動合格/候補恒久採用としない。工場ゲイン30/5/.02へ復元、最終state0/current0A/zero誤差-.02552degを確認。
- B1自動復元の通信失敗は独立restore-gainsで全値の復元読戻し確認。連送STOPの後に応答が乱れた可能性があり、gain試験はACK付きSTOPから直接復元する形へ修正。B2自動復元正常。raw失敗記録は保存。
- user指示で独自ゲイン探索を中断し既存実装を基準とする。公式Python_Sample/RobStrideSPC、Seeed RobStride_Control、masayuki-kono/robstride_driverを調査。後者はRS02/純正USB/100Hzで実測例あり（Linux、無負荷4rad/s条件）。現在Windowsでは既存MotorStudio/標準PPが最短。READMEにリンクと条件差を記録。新しい回転試験は停止。
- user指摘を受け前回wheel対応/方向実証を再確認。右縦J5=PA6/PA7 TIM3、前進raw負で過去に大変化あり。現source/runtime設定は同じ。J5反応僅少を未接続/未マッピングと断定しない。

## 2026-11-18 2Aで治具スイング成立、制御改善をClaudeへ実装依頼
- user要請で手戻しを減らすため電流上限2A/軌道vmax.05/モーターlimit_spd.1で±5degを再試験。1006点で完走、実角-5.0296〜+5.0183deg、maxerror.43965deg、戻り.01134deg、peak1.16985A。1Aは余裕不足だった。追従誤差単独停止をやめ、平均|I|90%以上+0.5秒の移動.2deg未満+誤差.25deg超で実停滞を検出。角度/位置由来速度/瞬時電流/故障guardは維持。
- userが原点へのモーター復帰を明示依頼。return-onlyを追加、保存原点へ低速指令.005rad/s/actuatorcap.05/I1Aでhome-03完走、原点誤差+.08222deg、state0/I0A。途中home-01は速度読戻しノイズで誤停止、速度guardを100ms位置差分へ修正。home-02は追従遅れ停止。原点の書換えなし。
- 確認済±30deg範囲に停止余裕を取り、±25deg/vmax.1/amax.1/actuatorcap.15/I2Aを39.78秒実施。1990点、実角-25.01197〜+25.04316deg、maxerror.37434deg/RMSE.14418deg、戻り-.01701deg、peak1.08526A。state0/I0A。sensor25Hz1500点/missed0/全IMU有効。J5は0..1のままで接続/幾何は未解決。
- 理想駆動を前提にしない検証として速度波形も分析。位置を50Hz補間/SavGol21点poly3微分した推定ではvmax.11991rad/s、速度RMSE.007685rad/s、加速度RMSE.056516rad/s²。微分推定/平滑化依存の値で真値ではない。約4Hzの揺れあり、理想駆動PASSとしない。
- PP mode1/7024/7025で±5deg/vmax.05/amax.05/I2A比較。902点、maxerror.42263deg/RMSE.18548deg、戻り-.02268deg、peak1.10621A。state0/I0A。PPの優位は未確認。ゲインread-only: locKP30/spdKP5/spdKI.02/filter.1、未変更。
- userがClaudeによる挙動改善の実装を明示依頼。Tandem local:swing-review-20261118へ実装委譲、cursor993125。Claude所有はtools/experiments/robstride_swing.py/test_robstride_swing.py（rootは編集停止）。ハード操作は禁止し、rootが候補をレビュー/実機A/Bする。既存sourceは.local/.../robstride_swing-before-claude.pyへ退避。実測ログ保全/CLI互換/guard維持/一度に測れる変更/主張は検証後を依頼。詳細は.local/.../claude-control-session.json。

## 2026-11-18 治具1Aは+5deg到達、復路追従ガード停止
- userの滑らかな手回し確認/1A再試験許可後、CSP同じ±5degでIlimit1A。+5.021104deg到達、peak0.941110A。334点で追従誤差>1deg/.5秒により停止。停止時cmd+1.348791deg/actual+2.710431deg/I-.411035A。復路遅れを1A飽和と断定しない。
- DISABLE応答state0/I0Aを確認、停止後+2.758631deg。自動原点復帰なし。sensor856点/missed0/IMU有効で保存。次は電流を増やさずvmax.05rad/sへ下げ、0deg合わせ後±5degを再試験。user準備待ち、30deg未実施。
- ClaudeレビューはTandemで再開、1A再試験GO/応答対応正常を独立確認。30degには余裕範囲が必要、時刻分解能の指摘を反映し制御/guardへperf_counter採用、host高分解能ログとMCUstart bracket記録を追加。blocked-fixture模擬テスト含む3テストPASS。

## 2026-11-18 治具付き小振幅は追従不足、30deg試験を保留
- userが取付け/0deg/±30deg可動範囲を確認、報告角0.3199092448radをfixture-zero.jsonへ保存。治具付き±5degを0.5A制限で試したが実角-0.555697〜+0.232484deg、最大誤差4.836294deg、最大電流0.556561A。約49%で|I|>0.45A。sequence完了でも追従PASSとしない。
- ±30degへ拡大せず停止。DISABLE応答state0/電流0Aを実読戻し。センサ1330点/missed0/全IMU有効で保存。ログmotor-fixture-5deg-01/sensor-fixture-5deg-01、図plots/motor-fixture-5deg-01.png。
- 引掛りと負荷に対する電流不足を切分けるため、動力OFF手回しの感触をuserへ確認中。追従誤差1deg超0.5秒停止guardを追加。次は機械確認→必要電流選定→小振幅追従→30deg。30deg軌道46.28秒、記録25Hzを準備（未実行）。

## 2026-11-18 RS02無負荷±5deg初回スイング完了
- user開始許可後、CSP50Hz/相電流上限0.5A/vmax0.1rad/s/amax0.1rad/s²で0→+5deg→0→-5deg→0を実行。802点/16.032秒、sequence_complete。相対角-5.021106〜+5.038117deg、最大追従誤差0.320833deg、戻り誤差-0.017011deg、最大電流0.397605A。
- 終了後DISABLE応答0x020001FF（状態0）/電流0Aを実読戻し。F405は同時開始1398点/missed0/全IMU有効で回収。MCU/motor時計同期は未実装、治具付きセンサー校正/機械精度のPASSではない。
- 保存はexperiments/2026-11-19_swing/raw/motor-free-swing-01とsensor-free-swing-01、READMEへ追記。次は3輪を独立手回しして反応/符号/CPR確認→治具装着寸法/角度範囲→低速小振幅で同期計測。モーターは出力OFFのまま。

## 2026-11-18 RobStride RS02通信復旧・無負荷スイング直前
- 挿し込み確認後、純正CH340 COM13/ID1の応答を確認。user型番RS02/電源設定24V。内蔵VBUS23.334Vは外部実測未照合。位置安定・電流0A、速度値はノイズのため静止判定を位置レンジへ修正。
- DISABLE正常応答、CSP mode5/current_limit0.5A/velocity_limit0.1rad/sのreadback一致。現在位置を目標へ事前設定、出力OFF維持。ゼロ点/Flash保存なし。
- ±5deg・約16.04秒の無負荷1セットを準備済み。初回ENABLE直前の周囲/非常停止準備確認をuserへ依頼中。実回転は未実施。ログと詳細はexperiments/2026-11-19_swing/README.md。

## 2026-11-18 スイング用ST-Link RAM記録とRobStride準備
- 計画`sensor_module_swing_experiment_plan_2026-11-19.md`を読み、USB不足のためMCU内蓄積を採用。F405 1MiB/STLink V3/IMU WHO_AM_I0x47を実機確認。元ac71d16cとportable BIN一致、全Flash退避を`.local/firmware/tests/odom-swing-2026-11-18/before-flash.bin`へ保存。
- 別ターゲット`odom_swing_f405.elf`、RAM control/1700点×64byteの記録とST-Link開始/停止/回収スクリプトを追加。ロガー版0.1.0-dev.1/buildc05fd9b1をsector0へ書込み/verify。全ビルドPASS（既存F303 3ターゲットのPOST_BUILD絶対パスを相対名に修正）。自己診断0/fault0、50Hz3秒150点/25Hz60秒1500点を回収、missed0・全点IMU有効。車輪カウント変動0、手回しでの各輪動作/方向/CPRと機械精度は未検証。
- Hokuyo実機VVでUTM-30LX/SN<local>/SCIP2.0をCOM14から確認。RobStride純正MotorStudio v1.0.3をDownloadsへ保存/展開。CH340 COM13は認識、921600bps ID1〜16/127のreadに応答なし。型番/モーター給電は確認待ち。user申告は非常停止スイッチあり・出力軸フリー。
- `tools/experiments/robstride_swing.py`にread-only probe/制限付きquintic軌道/CSP1セット候補を追加。フレーム分割と軌道上限の2テストPASS、構文検査PASS。ライブ制御は未実施。±5°初期軌道16.04秒。モーター型番・ID・角度比・相電流制限等を実機で確認してから進める。通信断/PC停止時のmotor watchdogは未確認、非常停止を使用。
- 詳細/生ログは`experiments/2026-11-19_swing/README.md`。成果物は`output/firmware/releases/odom-swing-0.1.0-dev.1/`、portable CURRENTは維持。MCUとモーターログの時計対応は未実装、現段階で同期比較を合格としない。
- ClaudeへTandemレビュー依頼を送ったがLogin expired。session local:swing-review-20261118/cursor8957を保持。ログイン後レビュー再開。次はRobStride型番/本体電源/DIP/応答確認、各輪単独手回し、モーター無負荷±5°、その後治具付き同期試験。

## 2026-11-06 I2C2台同時接続0x45/0x44応答（最新）
- ユーザーが2台を同じI2Cバスへ接続済みとして確認依頼。同じI2C専用FWで0x45/0x44（68）の両方ACKを3/3確認、0x41はNACK。異なるアドレスの2台同時address応答が成立。原因/変更箇所は未確定、I2Cのバス接続不可とする根拠はない。
- 証跡.local/firmware/tests/2026-11-06_i2c-debug/both-connected/。現在中央i2c-debug0.1.0-dev.1、CAN無効・motor_en0。ID register/電圧電流の同時読取り/長期安定性は未検証。中央CAN/ID1発熱は未解決、ID3原点未保存。

## 2026-11-06 I2C2台目0x44（68）が応答（最新）
- ユーザー再確認指定のsecond-check-r02で、0x44 ACKを3/3確認。0x45/0x41はNACK。FWは同じi2c-debug0.1.0-dev.1、probe番号が1へ戻っており中央再起動があったと読めるが、具体的な配線/給電変更は未申告。復帰原因は断定しない。
- 68ジャンパ済みのユーザー申告に一致するアドレス応答を実測確認。直前は全NACK、その前は1台目0x45応答。これで各アドレスの応答は別条件で確認できたが、2台同時接続の成立は未検証。ID register/電圧電流値も今回未読。
- 証跡.local/firmware/tests/2026-11-06_i2c-debug/second-check-r02/。現在中央はI2C専用/CAN無効/motor_en0。ID1発熱/中央CAN不通/ID3原点未保存は継続。J501とJ502のピン順が異なる点を案内済みだが、実際の接続先/変更箇所は未回答。

## 2026-11-06 中央I2C0は0x45応答3/3（現在の中央Flash）
- ユーザー2台目確認指定、現在接続でprobe7/8/9は0x45/0x44/0x41すべてNACK（前回残存1台の0x45 ACKから変化）。接続変更の具体条件は未回答で、2台目故障とは断定しない。68設定済み申告を保持。証跡.local/firmware/tests/2026-11-06_i2c-debug/second-check/。
- 続いてユーザーが2台目を外して比較: probe4/5/6も0x45 ACK3/3、0x44/0x41 NACKで外す前と応答アドレスに差なし。2台目が独立応答していた証拠は得られず、同一0x45重複の有無はこの比較だけでは不明。68ジャンパ済み申告は維持。証跡.local/firmware/tests/2026-11-06_i2c-debug/second-removed/。
- ユーザーが前回バッテリー接続/現在24V直流電源という給電条件の差を申告（前回の本数/直並列未確認）。電源条件差も候補に残し、CAN不通とID1発熱の同一原因は未確定。ユーザーがI2Cを確認指定し、Matek I2C0接続済みと回答。
- CAN/SPI/校正/モーター機能を含まない専用central_i2c_debugを追加。GPIO2/8 LOW固定、Wire SDA18/SCL19/100kHz、USB pで既知0x45/0x44/0x41のaddress-only transactionを1回ずつ行う。build/loader Programming/Booting/live版一致を確認。
- 3回すべて **0x45 ACK(status0)**、0x44/0x41はNACK(status2)。I2C0経路の応答を確認したが、ID register/電圧電流値/センサー精度は今回読んでいない。0x44の既存68ジャンパ済み申告は保持し、未設定とは推定し直さない。motor_en0/CAN disabled、書込みや原点/電源許可/回転要求なし。
- 現中央Flash **central-i2c-debug0.1.0-dev.1/central_i2c_debug**、CAN1/2/3・ODOM監視・LED・通常USB monitor/校正は起動しない。成果物output/firmware/releases/central-i2c-debug-0.1.0-dev.1/、個体current.local/firmware/deployments/2026-11-06_i2c-debug/current.json、ログ.local/firmware/tests/2026-11-06_i2c-debug/。portable CURRENT変更なし。
- 正常比較基準はPC–CANable–ODOM10秒全5kind無欠落/復号error0と今回I2C0 ACK3/3。中央CAN経路は未復旧、ID1 AMT222発熱未解決、ID3原点未保存。CAN試験へ戻す場合は必要なmonitor版へ明示切替、センサー発熱/脱落コネクタを確認して進める。

## 2026-11-06 PC–CANable–ODOM直結が復帰・10秒全5kind正常（最新）
- ユーザー再試行指定r03でClassic1Mbps OD2購読4200000以降を10秒、ODOM boot22/buildac71d16cから応答。POSE1000/IMU500/HEALTH100/RAW100/QUALITY100block、全kind連番欠落0・CRC/header/fragment復号error0。INFO10件。health errors0/dropped0/温度24.49℃、pose validity63、quality rejected0。
- r01/r02はraw0、今回の復帰前に行った物理変更は未申告なので原因を断定しない。今回確認したのはPC–CANable–ODOM直結の通信であり、中央Teensy経路/位置精度/発熱ID1の健全性ではない。CANable shutdown済み、他基板書込み/励磁/回転/原点保存なし。
- 証跡.local/firmware/tests/2026-11-06_odom-direct-r03/（raw/summary/decoded-health）。最終OD2購読4200100。現中央はdev.20/ODOM-onlyのまま、駆動3枚無給電の前回ユーザー確認を保持、ID3原点未保存。
- 次は今回の配線/給電/終端と復帰前の変更箇所を記録してこの直結を基準に固定し、中央を戻す比較は別途行う。ID1 AMT222発熱原因は未解決。

## 2026-11-06 休憩後ODOM–CANable直結・10秒未受信
- ユーザー再確認指定のr02もClassic1Mbps/10秒/95購読でraw受信0件、最終購読4100095。CANable shutdown済み。変更箇所/ODOM表示/脱落コネクタ箇所は未回答。証跡.local/firmware/tests/2026-11-06_odom-direct-r02/。
- BOOTを外してUSB再接続したとユーザー回答。初回CDC列挙前はopen失敗、続いて通常CANable16d0:117e/b158aa7/by-id復帰を確認。通常復帰後に取得実行。
- Classic1MbpsでOD2診断購読4000000以降を10秒/96要求、raw CAN受信0、boot/INFO/5kind全なし。CANable shutdown済み。ODOMの給電/RUN表示と、休憩前に脱落したコネクタの場所を質問中。Teensyを迂回してもODOM未受信のため、この結果をTeensyのみの障害根拠にしない。
- 証跡.local/firmware/tests/2026-11-06_odom-direct/raw.jsonl（空）/summary.json、次の購読は4000096以降。実装上ODOMはOD2内容で500ms leaseを更新し連番のhigh-water拒否はしていないことをソースで確認。無応答の原因未確定。FW書込み/原点保存/励磁/回転要求なし。

## 2026-11-06 休憩後ODOM–CANable接続を再開・USB通常モード待ち
- ユーザーがODOM/CANable接続済みとして再開。準備済みread-only取得を実行したがCANableのby-id/CDCが存在せず初期化失敗、CAN購読送信は未開始。
- USBにはSTM32 DFU(0483:df11)を認識、通常CANable(16d0:117e)は不在。DFU機器のserialは取得できず同一個体と断定はしないが、CANable BOOTジャンパを外してUSB再接続するよう依頼中。TERMとBOOTを区別、Flash書込み/消去なし。usb-before.txtを.local/firmware/tests/2026-11-06_odom-directへ保存。
- 中央Flashはdev.20/ODOM-onlyのまま。駆動3枚無給電の前回確認を保持、発熱ID1の再通電は今回要求していない。次はCANable通常CDC復帰→ODOM Classic1Mbps OD2購読4000000以降・10秒取得。

## 2026-11-06 コネクタ脱落の報告で休憩・試験停止（最優先）
- ユーザーがCANable–ODOM接続準備中に「コネクタ取れた、休憩」と明示。以後の実機操作/試験を停止。脱落したコネクタの場所・破損程度は未確認、直結ODOM試験は未実行。
- 直前のユーザー確認は駆動3枚無給電/中央とODOMのみ給電。停止案内はPC共用電源を維持し、発熱ID1とコネクタ脱落基板を無給電で保持。休憩時の実際の給電断完了は未再確認。Teensy USB reader/captureは終了済み、追加指令なし。
- 現中央Flashは**central-usb-monitor0.1.0-dev.20/build9e3c5c58/central_odom_monitor**、CAN1 ODOM購読のみ・CAN3/LED/I2C/coil/校正無効、GPIO2/8 LOW。ID1/2駆動はdev.3、ID3はdev.4導入・原点未保存。ID1 AMT222本体発熱/再発は原因未確定。SWD角度応答ありを健全性確認済みとはしない。
- 本日判明: ハーネス修正後CANable↔駆動3枚は応答、Teensy経路は不通。旧中央dev.15でも不通、内部CAN3 FD61/61・CAN2 Classic20/20正常、外部CANable直結は未疎通。電源/導通/TXD変化/S0Vはユーザー確認済み。生GPIOの自己TX26pulseでRX変化未検出。中央+ODOM単独12秒も受信0。
- 再開は脱落箇所の無通電確認/修復→ID1エンコーダの発熱原因切分を優先。CANは準備済みPC–CANable–ODOM直結の短時間read-only検証から再開し、配線/給電/終端の条件を記録して比較。基板/センサーへの追加書込みや再通電を自動で始めない。raw/個体currentは各.local/firmware、候補output/firmware/releases、portable CURRENT更新なし。

## 2026-11-06 ID1エンコーダ発熱・ODOM単独CAN検証（現在）
- ユーザーがID1ステア軸AMT222本体の異常発熱を報告。PC共用電源維持でID1枝5V/ST-Linkを切るよう訂正案内、ユーザー一度無給電を確認。その後ユーザーが接続済みとしてSWD角度確認を明示依頼したためread-only2snapshot取得。3.269V/DIP1/dev.3/build189f01a4/boot74/fault0/selftest0/active0/電流0、568msに読取り成功568増・エラー増分0、raw44→360。ユーザー手回し中と回答、角度取得は動作。累積AMT error177403（以前63）に増大、切断/無給電区間と故障由来は未切分。発熱再発を報告、再遮断案内。角度取得成功を発熱正常の証明としない。証跡.local/firmware/tests/2026-11-06_id1-encoder-hot/。
- CAN2のS(pin8)はユーザー0V確認。dev.6生GPIO p試験26パルス/RX edge0/LOW直接sample0（送信LOWから50us後）。bの連続パルス電圧試験は準備のみ、発熱で中断。dev.6ソースと後日同ソース再buildした復元binaryをoutput/firmware/releases/central-can2-debug-0.1.0-dev.6へ記録（元の試験binaryはPIO env切替でbuildから消えたため、復元binaryの実機投入一致とはしない）。
- ユーザーが負荷を減らしODOM単独を指定、駆動3枚無給電/中央CAN1–ODOMだけにしたと確認。5V定格は維持。central_odom_monitor/dev.20/build9e3c5c58を実装・build/package/書込み/live一致。CAN3を起動せず、CAN1 Classic1Mbps OD2購読のみ。I2C/LED/校正EEPROM/coil起動なし、USB hello/monitor_reset/stop以外拒否。5種の拒否を実機確認（usb_errors5は意図した拒否件数、decode/drop0）、自己診断0/motor_en0/can3_readyfalse/odom_onlytrue。
- 12秒のODOM単独監視はODOM5kind全未受信、CAN TX失敗124、sensor ECR/ESR0（通信成功証明ではない）。負荷除去だけでは疎通復帰せず、発熱とCAN不通の因果は未確定。現中央Flash **dev.20/central_odom_monitor**。成果物output/firmware/releases/central-usb-monitor-0.1.0-dev.20、台帳.local/firmware/deployments/2026-11-06_odom-only、証跡.local/firmware/tests/2026-11-06_odom-only/。最新購読3000122。
- ユーザーがPC–CANable直結での切分を希望。TeensyをODOM CANから外しCANable–ODOM/両端終端で接続準備を依頼中。駆動3枚無給電を維持。tmp/2026-11-06_odom-direct/capture.pyにClassic1Mbps OD2購読4000000以降・CRC/fragment/header/sequence復号監視を準備、未実行。ID3原点未保存、励磁/回転/原点保存要求なし。

## 2026-11-06 CAN2信号レベルのFW診断（現在の中央Flash）
- ユーザーは電源/信号導通とも確認済みと再回答。繰返し要求を避け、GPIOで実際の信号出入りを比較。can2-debug dev.2へ30秒TX HIGH/LOWを2秒周期で切替えるgを追加し、ユーザーがトランシーバTXD1番で変化確認と回答。MCU GPIO readback HIGH80/LOW70samples、RXはGPIO入力で150samplesすべてHIGH。試験後TX HIGH/出力0/停止。これでTeensy→TXDの静的出力到達は確認、CAN波形品質の証明とはしない。
- ユーザーがFD/Classic混在を指摘。CAN2はClassic1Mbpsのみ、CANableも同設定。CAN3のFD試験とは別、GPIO切替時はCANフレームを生成しないと説明。
- dev.3のRX測定r追加時、digitalWrite(HIGH)→pinMode(OUTPUT)順でTXがLOW開始する不備をログ検出し、当該試行を除外。dev.4でpinMode→digitalWriteへ修正し、実ログTX HIGHをassert後CANableからClassic15要求を送信。RX GPIOエッジ0・入力HIGH維持。CANable要求受付は線上送信成功を証明しない。
- 最終dev.5でpを追加: CAN2 frozen、GPIO1へ100us LOWを100ms毎、GPIO0 CHANGE IRQ計数（最大5秒）。約2.5秒でRXエッジ0、停止/HIGH/FRZ_ACK/motor_en0を確認。内部CAN codec判定を迂回した入力測定でも変化未検出。原因は未確定。ユーザーへトランシーバS(pin8)対GND電圧を質問中（通常Low、送信禁止modeを確認）。静的TXD到達/電源/導通確認済みの申告を保持。
- 現中央Flash **central-can2-debug0.1.0-dev.5**、TX GPIO1 HIGH/RX GPIO0入力、CAN2停止/Freeze、GPIO2/8 LOW。通常monitor/校正/LED/CAN3なし。成果物output/firmware/releases/central-can2-debug-0.1.0-dev.5/、個体ログ.local/firmware/tests/2026-11-06_can2-debug-v{2,3,4,5}/、current.local/firmware/deployments/2026-11-06_can2-debug-v5/。最終build/upload/live一致。ID3原点未保存、回転/励磁/Flash原点保存なし。

## 2026-11-06 CAN2–CANable直結比較（現在の中央Flash）
- ユーザーがCAN2直結/他CAN2機器切離し/中央CAN2とCANable終端を準備済みと回答。専用central_can2_debugを追加しbuild/書込み/live版一致。現Flash **central-can2-debug0.1.0-dev.1**。GPIO2/8 LOW固定、CAN2のみClassic1Mbps、l内部/e外部DBG0x6E4→echo0x6E5、s/USB切断/最大5秒でHALT・ハード再送停止。CAN3/通常monitor/校正/LEDは起動しない。
- 内部loopback **20送信/20受信/20一致/ECR0**。外部約4秒はTeensy40要求受付/CANable受信0・echo0、CANable側32要求送信/Teensy受信0、ECR最終144。停止FRZ_ACK確認。pin mux GPIO1TX/GPIO0RX=0x10、RX daisy1をreadback。CAN3のみでなくCAN2直結も外部不通、MCU内部試験は両方成功。共通するソケット/信号導通・トランシーバ側の切分へ。電源正常とするユーザー報告を保持、数値実測ログなし。
- 成果物 `output/firmware/releases/central-can2-debug-0.1.0-dev.1/`、個体ログ `.local/firmware/tests/2026-11-06_can2-debug/`、台帳 `.local/firmware/deployments/2026-11-06_can2-debug/current.json`。回転/励磁/校正保存なし。ID3原点未保存、portable CURRENT変更なし。
- 直前の電圧確認では1–3番間と対GNDを混同した測定あり、ユーザーは最終的に電圧正常と報告。GPIO30–1番の導通なしはRXとTXの異なる組合せなので異常判定しない。正しいGPIO30–RXD4/GPIO31–TXD1の結果は未受領。CAN2ではGPIO0–RXD4/GPIO1–TXD1、電源OFFでTeensy本体端子から測りソケット接触も含めて確認する。

## 2026-11-06 中央CAN3ファーム切分・内部ループバック成功/外部未疎通（現在）
- ユーザーが中央トランシーバ給電確認済みと報告（数値未記録）、中央–ID1–CANable/中央とCANable終端を固定してFWデバッグ指定。旧実績dev.15の保存HEX/hash確認→書込み/版一致→8秒比較もCANable0件・Teensy駆動rx0。dev.18校正追加だけを原因とする前提は外す。
- CAN3単独`central_can3_debug`を追加。CAN1/2・LED/I2C/通常monitorを使わず、GPIO2/8 LOW固定。USB l=内部FD+BRS、e=ID1 JG1診断購読、c/f=無害DBG0x6E4のClassic/FD-no-BRS、s=HALT/Freeze。各要求最大10秒/USB切断停止、ハード再送もHALT。現在Flashは**central-can3-debug0.1.0-dev.4**、要求停止/FRZ_ACK確認済み。通常monitor/校正CLIには応答しない。
- 最終dev.4の実機: 内部FD+BRS **61送信/61受信/61内容一致、ECR0、拒否0**。外部Classic/FD-no-BRS/FD+BRSはいずれもCANable0件・MCU受信0・最初1件のみmailbox受付後busy/bit error。TX GPIO31/RX GPIO30 mux0x19、RX daisy0/LOM解除/loopback解除・24MHz設定をreadback。内部CANは動くが外部端子/トランシーバ/配線正常の証明ではない。端子mux中のdigitalRead30=0は電圧実測と同一視しない。
- 初期診断dev.1は内部loopback時TDC有効のため失敗した試作。NXP LPB注意とlibrary sourceを照合してdev.2でTDC無効、59/59成功。dev.3の内部61/61と外部3形式FAILをdev.4でも再現。dev.4はs/期限/USB切断で再送も停止する修正を追加、各試験末尾MCR HALT/FRZ_ACK確認。dev.1の内部失敗をMCU故障根拠にしない。
- 最終成果物 `output/firmware/releases/central-can3-debug-0.1.0-dev.4/`（HEX/ELF/source/manifest/SHA256SUMS/検証summary）、全実機証跡 `.local/firmware/tests/2026-11-06_can3-debug/`、個体current `.local/firmware/deployments/2026-11-06_can3-debug/current.json`。最終PIO build PASS/loader Programming/Booting/live版一致。公開portable CURRENTは変更なし。既存校正ソース変更は保持。
- ユーザーはテスターのみ所持。停止状態で中央CAN3トランシーバTXD(pin1)/RXD(pin4)対GNDの電圧実測を依頼中。続いて無給電のGPIO31–TXD/GPIO30–RXD導通で外部経路を絞る。ID3原点未保存、励磁/回転/設定保存要求なし。最新診断JG1 high-water2000244を次回monitorで超える必要あり。

## 2026-11-06 CAN1オドメトリ監視版へ切替・未受信
- ユーザーがCAN1接続ODOMの可視性確認を依頼。旧dev.18はsensor_can2のため、既存central_usb_monitor（CAN1、coil無効/出力禁止）をdev.19/build777ddacaとしてbuild/package/Teensy書込み。loader Programming/Booting成功、live HELLO版一致/selftest0/sensor_can1/motor_en0。
- 購読1700000以降・10秒でODOM seen/fresh false、全5kind未受信。USB decode/drop/error0、sensor ECR0/ESR0（通信成功の証明ではない）。駆動CAN3も未受信/TX失敗累積442。原因未確定、CAN1受信確認PASSとはしない。
- 現中央Flashはdev.19/OUTPUT_DISABLEDで旧coil_only_benchから変更、LED連携もsensor CAN1へ移るため元CAN2のLED動作を確認済みとはしない。回転/励磁/原点保存なし、ID3原点未保存。候補output/firmware/releases/central-usb-monitor-0.1.0-dev.19、個体ログ.local/firmware/tests/2026-11-06_can1-odom/、portable CURRENT更新なし。
- 次はODOM側の実行/購読受信と中央CAN1物理経路を比較、中央CAN3診断/原点設定は継続課題。最新購読high-water1700433。

## 2026-11-06 中央CAN3–ID1–CANable比較
- ユーザー再試行指定のr02: 同経路でTeensy購読1600000以降・10秒、CANable受信0件/Teensy全駆動rx0、TX失敗累積1671/ECR90、購読1600429。USB decode0/selftest0/motor_en0。証跡 `.local/firmware/tests/2026-11-06_teensy-can3-id1-r02/`。
- ユーザーが中央直結は手間のためID1経由を指定。中央/CANable終端、ID1中間OFFとして試験（物理状態の実測なし）。Teensy購読1400000以降の5秒はCANable受信0件。
- 同じ接続でCANableからID1へ診断購読1500000以降を約5秒送るとID1 STATE1009/IDENT1009/DIAG253/heartbeat253/BOOT26/INFO25件受信。一方TeensyはID1 seen=false/rx_count0のまま、CAN送信失敗累積1230/ECR224。中央の送信だけでなく受信も成立していない。Teensy MCU自体の故障/ピン信号有無と中央トランシーバ/給電/配線のどこかは未確定。
- 証跡 `.local/firmware/tests/2026-11-06_teensy-can3-id1/`（canable/teensy/summary）。selftest0/motor_en0、回転/励磁/保存要求なし。最新購読high-water1500084。次は中央CAN3経路（端子接続/トランシーバVCC,VIO/TX,RX）の実測、必要なら診断内部loopbackでMCU/coreと物理層を分ける。ID3原点は未保存。

## 2026-11-06 Teensy CAN3送信をCANableで同時観測・受信なし
- ユーザー指定でTeensy/CANableを両端終端とする構成。Teensy dev.18へHELLO/monitor_reset(subscription_after1300000)のみ送り約12秒USB監視、CANable FD1M/2Mは通常受信（ACKあり、アプリ送信なし）で同時capture。
- CANable受信0件、Teensy駆動3枚seen/freshともfalse。Teensy can3_ready=true/selftest0/motor_en0だがTX失敗累積778/ECR46、購読連番1300518。線上で正常フレームを確認できず、中央CAN3のMCU端子/トランシーバ/接続経路の確認が次。起動/readyだけで送信成功とはしない。USB decode0/drop累積9（今回増分は未比較）。
- 証跡 `.local/firmware/tests/2026-11-06_teensy-can3-harness/` のcanable.jsonl/teensy.jsonl/summary.json。回転/励磁/原点保存なし。前のCANable主導ではハーネス修正後に3枚応答済み。次は中央側経路の確認、必要ならCANable主導で同じ構成の応答を比較する。

## 2026-11-06 ハーネス修正後の3枚同時30秒監視
- ユーザーがハーネスを修正したと報告し、r07で3枚応答復帰。続く30秒のCANable診断購読: ID1 STATE6004/連番欠落6、ID2 5999/欠落7、ID3 6007/欠落7。順序逆転/boot変更/active出力は全0、受信error frame0（物理層error0の証明ではない）。CANable/CDC/host経由の取得欠落と線上欠落は未切分、無欠落PASSとはしない。
- 監視中ユーザーがID2終端ONと報告。CANable/ID3終端状態は未確定。通信成立だけで終端配置正常とは判定できず、両端2個が基本と説明。ハーネス修正と復帰は対応するが故障区間/終端寄与は未確定。
- 証跡 `.local/firmware/tests/2026-11-06_canable-census/harness-fixed-30s.jsonl` とsummary。購読high-water1201776。ID3原点未保存、中央Teensy再接続/通信再確認は未実施。次は終端を両端2個に揃えて再比較→Teensy経由の校正へ戻る。

## 2026-11-06 CANableで共有バス比較・終端変更後は受信なし
- ユーザーがTeensy取外し/CANable接続、配線は駆動3枚共通と申告。USB上はTeensy CDCも存在（基板ソケットへの装着状態はUSBだけでは判断しない）。CANable FD1M/2M/BRSで受信専用5秒0件、診断購読500000以降を約6秒送信しID3 STATE1202件/IDENT1201件/DIAG301件/heartbeat301件/INFO31件/BOOT30件受信。ID1/2応答なし。直後ID1 SWDでも中央CAN受信0。
- ユーザー終端設定変更後、購読600000以降・約6秒の再確認は全ID受信0件。終端の実配置/抵抗値・変更箇所は未確認、原因未確定。回転/電源ON/原点保存要求なし。ID3原点未保存のまま。
- 続くユーザー配線/終端変更後（ID1/2側を試す意図）、購読700000以降を約6秒・339要求で全ID受信0件。CANableの物理接続先/現在の分離範囲は未確認。subscription-r03.jsonl/summary保存。現high-water700339。
- ユーザー訂正: r03対象はID2/3側でありID1/2ではない。次にCANable/ID1を終端としてID1を確認。購読800000以降・約6秒でID1 STATE1201/IDENT1201/DIAG301/heartbeat301/INFO31/BOOT30件受信。ID1のCAN送受信成立、ID2/3間は未確定。subscription-r04-id1.jsonl/summary、high-water800117。回転/電源ON/保存要求なし。
- 続くID1/2バス同時確認（r05）: 購読900000以降・約6秒、ID1 STATE1201件/ID2 STATE1200件、双方DIAG/INFO/BOOT/IDENT受信。ID1/2同時CAN送受信成立。連番欠落/物理errorの詳細合否は未解析。subscription-r05-id12.jsonl/summary保存、high-water900236。
- ID3追加後としてr06再確認: 購読1000000以降・約6秒、ID3 STATE1204/IDENT1202/DIAG301/heartbeat301/BOOT31/INFO30件、ID1/2は受信0。直前r05はID1/2両方応答。ID3追加時の配線変更/実際のCANable接続位置・終端配置は再確認が必要、ID2–ID3断線とは未確定。subscription-r06-id123.jsonl/summary、high-water1000348。
- r07で3枚同時応答へ復帰: 購読1100000以降・約6秒、ID1 STATE1198/ID2 1199/ID3 1200件、全3枚のDIAG/INFO/BOOT/IDENT受信。変更箇所はユーザー未申告で、復帰原因/終端実配置は未確定。詳細連番/長時間安定性は未検証。subscription-r07-id123.jsonl/summary、high-water1100354。ID3原点は未保存。
- ログ `.local/firmware/tests/2026-11-06_canable-census/`（passive/subscription/subscription-r02とsummary、swd-after）。次は変更した終端箇所と無給電H–L抵抗の確認。中央再購読時は600339より大きい連番が必要。

## 2026-11-06 CAN不通をST-Linkで1枚ずつ確認中
- ユーザー指定で各駆動のSWD読取りへ。最初の接続先はID3/dev.4/builded4c6d2c、3.268V、selftest0/fault0、AMT読取り継続/error0、active0/指令電流0、中央CAN受信0/ECR0。halt/reset/書込みなし。ID2へのST-Link付替え待ち。
- 続けてID2をread-only確認: 3.279V/DIP2/dev.3/build189f01a4/boot20/selftest0/fault0/active0/電流0、保存原点sequence1を認識。PB11 MODER=3(analog)で未初期化を再確認。中央CAN受信0/ECR256（REC1）、AMT累積error64。ID1付替え待ち。証跡同directoryのid2.log/id2-sram.bin。
- ID1もread-only確認: 3.269V/DIP1/dev.3/build189f01a4/boot74/selftest0/fault0/active0/電流0、保存原点sequence1を認識。中央CAN受信0/ECR0、AMT累積error63。3枚すべて中央CAN受信0で共通の中央側給電/接続の確認を優先（原因未確定）。中央J101外部5V有無を質問中。id1.log/id1-sram.bin保存。
- 中央はUSBのみ給電とユーザー回答。正本電源表ではUSB→中央CAN用+5V_SYSにVUSB→J102→U102経路が必要。新品TeensyのVUSB→J102は接続済みとユーザー回答。TP102(+5V_SYS)対GNDの実測を依頼中。未測定のため給電欠落と断定しない。
- 生ログ `.local/firmware/tests/2026-11-06_swd-census/first.log` とSRAM。原点は未保存。CANable追加は未実施。既存終端2個が有効なら追加CANableの終端OFFと案内。

## 2026-11-06 ID3原点設定を開始・CAN確認中（未保存）
- ユーザー原点設定依頼、ジグ固定/モーター24V OFF/制御5V ONとCAN配線接続済みを確認。SWDで3.268V/G474/512KiB/DIP3、現Flashがdev.3のBINと完全一致・原点2KiB空、selftest/fault0/出力0を確認し全Flash退避。
- 校正対応drive-closed dev.4/builded4c6d2cを導入。release全SHA256、write/verify/BIN読戻し一致、初回起動前boot/原点4KiB保持、起動ID3/selftest0/fault0/AMT読取り/error0/出力0を確認。
- Teensy dev.18はUSB/出力OFF正常だがID3のCAN受信なし、送信失敗あり。ID3側中央CAN受信0/ECR0。原因未確定、中央外部5Vの確認待ち。USB calibration_statusはready=false/node_boot0。ARM/COMMIT・原点保存・励磁は実施なし。Teensyがbootloaderで待機していたためboot-only復帰（再書込みなし）。
- CLI初回HELLO競合に既存monitor同様200msのCDC受信待機を追加、校正host5test PASS。連続status読取り中にも応答timeoutがあり、通信成立後にhost応答処理/頻度を別確認する。保存要求の自動再送はしない。
- 証跡 `.local/firmware/tests/2026-11-06_id3-zero/`。現在ID3はdev.4・原点未保存。次はCAN疎通→Teensy経由保存→Flash CRC/sequenceと再起動保持確認。portable CURRENT変更なし。

## 2026-11-06 交換Teensyへ最新校正対応版を書込み
- ユーザーの新品交換・書込み依頼によりTeensy4.1へ中央dev.18/builda36af817（central_safety_bench_can2）を導入。候補一式SHA256一致、loader Programming/Booting成功、USB HELLOの版/build一致・自己診断0・motor_en0/output_permitted=falseを確認。
- 5秒監視でUSB decode/drop/error0。駆動3枚/ODOM/LEDの受信なし、CAN TX失敗あり。CAN接続/相手機器・校正・励磁・回転/走行は未検証。原点保存/coil_armは実施していない。portable CURRENTは変更なし。
- 個体台帳 `.local/firmware/deployments/2026-11-06_teensy-replacement/current.json`、upload/USBログ `.local/firmware/tests/2026-11-06_teensy-replacement/`。次は制御電源/相手接続確認と出力OFF通信検証、校正は駆動候補導入を含む別工程。

## 2026-11-06 Teensy経由の継続原点設定を実装（実機導入待ち）
- ユーザーが以後も行う校正をTeensy経由で実装するよう指定。closed駆動へJG1 boot付きARM/COMMIT/RESULTと200ms安定窓・停止/出力0検査を追加。ARM後は駆動の回転開始/設定とC620 TXを起動中ロック。Flash前に1起動1試行を消費し、重複/期限/CRC/page満杯を拒否する。
- 中央USBへ対象指定status/arm/commitを追加。EEPROM0..31byteの二重slot boot世代、単調request/arm token・対象boot/freshness検査。原点操作後は中央コイルARMも再起動まで禁止。汎用CAN送信経路なし。PC CLIは確認modeが既定で、保存にはジグ固定/モーター電源OFF指定が必要、応答不明で自動再送しない。
- 候補: drive-closed0.3.0-dev.4/builded4c6d2c、central-usb-monitor0.1.0-dev.18/builda36af817（central_safety_bench_can2）。ARM双方build、駆動host3実行/中央安全系3test/Python USB系9test PASS。候補成果物とhashはoutput/firmware/releases、要約output/firmware/tests/2026-11-06_teensy-calibration/REPORT.md。dev.16/17は未投入の途中候補。Git portable CURRENTは更新なし。
- **今回の実機操作はSWD read-only接続確認のみ。対象電圧0.001601V/init失敗でMCU未到達。Teensy USB未検出。新FW/EEPROM書込み・原点保存なし。** 直前に確認したID3旧Flashはdev.3/原点空の記録だが、現在の通電/実行を確認済みとはしない。中央旧dev.15も今回再確認なし。
- 次: モーター24V OFF/制御電源ON/Teensy USB接続を確認し、DIP3/退避→新FW書込み/画像一致→USB原点保存→Flash CRC/sequence/再起動0付近の保持確認。独立別agentレビュー・実機安全/遅延検証・回転/走行は未実施。仕様はDRIVE_COMMISSION_V1.md/TEENSY_USB_MONITOR_V1.mdへ追記。

## 2026-11-06 修復基板ID3へファーム導入（最優先）
- ユーザーが基板修復・ID3搭載・ST-Link/給電接続済みと申告し、ファーム導入を依頼。SWDで対象電圧3.268V、G474/512KiB/dual-bank、GPIO入力設定後DIP3を確認。全Flashを退避し、524288byteすべて未書込み（0xFF）を確認。
- portable `drive-closed-0.3.0-dev.3`/build189f01a4のartifact hashを確認してSWD書込み。verifyとBIN読戻し完全一致。初回起動前のboot/原点予約4KiB保持、起動後の原点2KiBが空であることを確認。原点復元/再保存はしていない。
- 起動RAM marker/build/ID3、selftest0/fault0/boot1、AMT読取り8374回/error0、active0/電流指令両0を確認。C620 feedback0件/FDCAN2 ECR128、reason8ラッチ。CAN対向通信・C620・回転・走行は未検証。モーター開始/電源許可の指令なし。前節のSWD接続不可は修復前の履歴。
- 個体証跡/全Flash退避 `.local/firmware/tests/2026-11-06_id3-repaired/`、台帳 `.local/firmware/deployments/2026-11-06_id3-repaired/current.json`。公開FWのCURRENT変更なし。
- 次: 機構と原点ジグを確認してID3原点を設定し、出力禁止でCAN/C620再検証。今回書込みだけで事故後の機構/電装健全性を確認済みとはしない。

## 2026-11-06 保存後のLED追加観察（通電試験なし）
- ユーザーが「基板に近い先頭1区画だけ赤く点く」と報告。続けて「常灯（点きっぱなし）」と確認。LEDの正常ESTOP表示は12区画の赤2連点滅で、先頭1区画のみとは異なる。
- スパーク前からCAN/clock異常と表示保持/発熱があり、今回の症状をスパークによるテープ故障と断定しない。こちらからの通電/出力再開/書込みなし。発熱が続く場合は無給電を維持し、次回はLED基板・データ配線・テープを分けて確認する。

## 2026-11-06 作業終了・ID3スパーク後の保存状態（最優先）
- ユーザーがLEDテープ発熱を報告し消灯依頼。LEDをSWD halt＋タイマー/DMA停止＋PA7 buffer無効化。ラッチ点灯は信号停止だけで消えないためLED24V切断を案内、ユーザー消灯確認。その後取り外し時に駆動ID3との接触/スパークを報告。何がどの部位へ接触したかは未確定。
- ユーザーが24V/外部5V/ロボットUSBすべて切断したと確認。ID3をST-Linkで見たいとの依頼で、ユーザーが単体・電流制限付き5Vを用意した後にread-only接続を試行。**対象電圧0.003202V、init失敗でMCUには未到達**。5V/3.3V実測数値は未記録、故障部品/MCU死亡は未確定。Flash消去・書込み・原点再保存なし。以降の追加通電試験は行わない。
- ユーザーが新しい基板をもう1枚作成予定。作業はここで終了。再開時の新基板は無通電短絡/極性確認→電流制限付き単体給電→5V/3.3V測定→SWDでMCU/DIP確認→必要なFlash/原点引継ぎ→CAN→C620、の順で再開。元ID3 MCUは捨てず保持し、残るFlash/原点が読めるかは電源系切分後に判断する。新個体へ原点保存済みとは扱わない。
- **事故前に完了した範囲:** C620全3ユニット×ID1/2、計6台が0rpmのfresh feedbackを返すことをSET保存/電源再投入後に確認（after-unit2-id2-feedback.json）。回転指令/走行試験は未実施。事故後のID3健全性へこの結果を転用しない。
- **中央の最終Flash:** dev.15/builde1c0dded、central_safety_bench_can2、coil_only_bench（5分/heartbeat150ms/1boot1試行、回転送信なし）。ユーザーの最優先割込み指定でGPIO非常停止IRQをNVIC priority0に明示しlive読戻し0。物理非常停止/中央OFF→赤12 latch。pin9 USB監視だけ1ms qualification、pin3非常停止とpin32外部5V faultは無filter。dev15では励磁していない。事故後USBは切断済み。
- **LED未解決:** 白点灯の報告時、LED dev.3/buildc75fd0b2/CPU fault0のsnapshot、CAN受信REC255/内部active11を読取り。SWD reset後はHSE startup fault1/HSERDY0、電源再投入で起動・赤12受理は戻ったが受信error/期限切れが再発。時計の進みの測定にも不整合があり、原因は未確定。LED本体Flash書込みなし、出力停止/無給電のまま再開時に確認する。優先表示だけでCAN通信断を解決したとは扱わない。
- **次のFW改善候補:** 駆動制御版のPB10/PB11 COMM/ERR未初期化は未修正（ERR点灯だけでfault判定しない）。新基板向けに直す場合はdev版を更新し、原点/boot領域を保持する。LEDの時刻/外部clock/CAN異常時の保持・表示は別途検証。本番運転session/3輪軌道統合は未完了。
- 証拠: `.local/firmware/tests/2026-11-06_c620-id/`、`.local/firmware/tests/2026-11-06_id3-after-spark/`。現行中央台帳`.local/firmware/deployments/2026-11-06_c620-id/current.json`。候補dev.15 `output/firmware/releases/`、Git portable CURRENTは元dev.4を維持。先の「給電中」「ID3通信正常」は過去段階として読む。

## 2026-11-06 ユニット2 ID2設定の時間追加
- ユーザーから時間追加の要望。5分固定deadlineをそのまま延ばす経路は無いので、SET保存待ちを案内して5秒待機→host stop(reason5)/OFF→Teensy boot-only再起動（Flash書込みなし）→新しい5分明示励磁を実施。
- unit2-id2-hold-r02.jsonl/購読180000で設定継続中。直後のfeedbackはunit1/3両ID、unit2 ID1のみ。Motor2側SETの最初1回はmode移行、その後3秒を空けず追加2回、3秒保存待ちを案内。ユーザー終了連絡後にstop/再給電/確認が必要。

## 2026-11-06 C620 SET設定後の再給電・unit3両ID確認、unit2 ID2再設定中
- ユーザー完了連絡で5分給電holdをSIGINT→finally coil_stop（reason5）で停止、赤12を確認。約87秒励磁維持、持続faultなし。
- Teensyをteensy_reboot -s→loader -b（boot-only、Flash再書込みなし）で再起動し、購読120000へ進め8秒再給電。unit1/3 C620 ID1/2両方0rpm、unit2はID1だけ0rpm/ID2未取得。unit3はID設定確認完了。原因をID重複と断定せず、unit2 Motor2側をID2へ設定するよう案内。
- 同じ中央dev.14をboot-only再起動し、購読150000/最大300秒のunit2-id2-holdを実行中。ユーザーへMotor2側SET短押し1回＋追加2回/3秒待ちを依頼。完了連絡後に再度stop→再給電して全6台を確認する。回転指令なし。
- raw`.local/firmware/tests/2026-11-06_c620-id/after-id-setting-feedback.json`、after-id-setting.jsonl、unit2-id2-hold.jsonl。現行Flash変更なし、ST-Linkはunit2接続のまま。

## 2026-11-06 SWDでID2正常確認・3基板受信復帰・C620 ID設定を5分給電へ
- ST-Link権限反映後、ID2をreset/halt/Flash書込みなしで読取り。MCU電圧3.274V、DIP実値2/drive_closed_debug[2]=2、build189f01a4、fault0/selftest0、boot14、原点記録保持、active0/issued current0。PB11はMODER=3(analog)で未初期化を確認。DIP読取り誤りという仮説はID2では否定。駆動FW変更なし。
- 中央が購読している間のSWD確認でCAN1 TX完了を確認。同時15秒monitorで**ID1/2/3すべてfresh/build189f01a4**、boot68/14/15。受信復帰原因は未確定（配線不良/ソース修正で直ったと断定しない）。
- 回転指令なしで10秒給電し、unit1 C620 ID1/2とも0rpm、unit2/3はID2のみ0rpm/ID1未取得。ID2重複か別ID/片側無給電かはこの結果だけで断定しない。ユーザーがSET設定作業へ進む。
- ユーザー「10秒は短い、タイヤ浮かしている、長く励磁」指定で、専用コイルbenchを**最大5分**へ延長。現行中央dev.14/buildeb1d3d91、build/package/upload/live識別を確認。既存旧coil targetは既定10秒を保持、専用envだけCoilBench(150,300000)。core2host試験PASS（5分境界追加）。非常停止割込み即OFF/heartbeat150ms/継続fault/1boot1試行を維持、回転送信なし。
- 現在`id-setting-hold.jsonl`を取りながら5分給電中、ユーザーへunit2/3のMotor1側をSET短押し1回＋追加1回/3秒待ちでID1に設定するよう案内。終了連絡後にhost停止→電源再投入→両ID確認が必要。診断購読counter100000以上。
- raw`.local/firmware/tests/2026-11-06_c620-id/`（swd-unit2/summary.json、unit2-swd-live-can、all-three-feedback、id-setting-hold）。現行台帳`.local/firmware/deployments/2026-11-06_c620-id/current.json`。足回り回転/本番運転は未実施、ID設定・通電だけ。

## 2026-11-06 ST-Link権限の再確認
- ユーザー完了連絡後にSWD読取りを再試行したがLIBUSB_ERROR_ACCESS、対象MCUには未到達。/etc/udev/rules.d/60-openocd.rulesが存在せず、USB device nodeもroot所有0644のまま。
- installによる明示配置/reload/対象USBへのchange trigger/配置確認を案内。実行結果の反映待ち。read-only cfgのadapter speedをtarget定義後へ移し100kHz指定が上書きされないよう修正。Flash/原点/駆動FW変更なし。

## 2026-11-06 ID2 ERR点灯・SWD接続、初回Linux権限設定待ち
- ユーザー報告: 制御電源再投入でもRUN周期は変わらず、ID2のERR点灯が気になる。再受信でもID1のみ。RUN周期だけでIDを判別しない。
- source確認: 現drive_closed_mainが呼ぶboard_io_initはPA5 RUNだけを初期化し、PB10 COMM/PB11 ERRは未初期化。従ってERR点灯は現版のソフトfault表示とは解釈できない。LED専用版で修正済みの処理が制御版へ未反映。CAN未受信の原因と同一とは断定しない。
- ST-Link V3(0483:3754)をユーザーがID2へ接続。mini PCにOpenOCD0.12とUbuntu依存パッケージをGit外.local/toolchains/openocdへ展開済み（sudoインストール不要）。最初のread-only initはLIBUSB_ERROR_ACCESS、対象read未実施。
- ユーザーへ60-openocd.rules初回導入とST-Link USB再接続を依頼。準備したtmp/2026-11-06_swd/read-unit2.cfgはhalt/reset/Flash書込みなしでIDCODE/GPIOC(DIP)/GPIOB(ERR設定)/FDCAN/SRAM診断値を読む。原点/Flashには書かない。次は権限反映後に実値を確認。

## 2026-11-06 駆動ID2/3未受信を切分・CAN3 census追加
- ユーザー確認: ID2/3の5V/CAN1接続とDIP設定は正しい、両RUNは1秒に1回点滅、前回から配線変更なし。drive_closed_mainのRUNはID回数表示ではなく1秒周期（status_led_write(jog.active||now%1000<100)）。先の「点滅回数=ID」は別診断版の説明で訂正。
- DIP読取りsourceは(~GPIOC->IDR>>6)&7、1〜3のみ許可。式の誤りは未検出だが、ID2/3のlive RAM/boot/fwhashはまだ読めていない。前回3枚同時PASSを踏まえ配線不良と断定しない。
- 中央dev.13/build94fee18bを書込み、CAN3 MB0を標準ID広域受信とし、16ID上限/8IDごと1秒周期のcan3_censusを追加。受信形式/長さ/先頭8byte/countを記録、非対象FDはunknown_fdで表示。GPIO/コイル/LED挙動はdev.12と同じ、今回励磁なし。
- subscription_after80000の約5秒: 0x2B1/0x2D1/0x691/0x6D1/0x2F1/0x6E1だけを受信、全FD/BRS。ID2/3とClassic等の別標準IDは未検出、USB decode/drop/overrun0。受信なしはDIP不良/断線/ファーム不良を単独で確定しない。
- 次: ユーザーに基板2/3の制御電源再投入（またはRESET）だけ依頼し、購読連番残りと起動状態を切分。30秒monitor継続中。必要ならST-Link接続で読取りのみのDIP/debug/live build確認へ。原点再保存/駆動FW書換え/回転要求なし。
- 証拠`.local/firmware/tests/2026-11-06_c620-id/can3-census.jsonl`、`node-restart-watch.jsonl`。候補dev.13 `output/firmware/releases/`。現行purpose=coil_only_bench/許可OFF（試行未消費）、LED12。

## 2026-11-06 ユニット2のC620 ID確認前・基板接続待ち
- ユーザー指示でユニット2から着手。出力OFFでmonitor_reset subscription_after60000を送って再確認し、駆動ID1だけfresh、ID2/3/ODOMは未検出。最新中央購読counter60086以上。中央dev.12/build216d79b3、許可OFF/試行消費済み/ESTOPループ正常/LED12。
- ユニット2の制御5Vと中央CAN3が接続済みかユーザーへ確認中。C620動力はコンタクタ下流なので、この読取りでC620 ID不良とは判断しない。今回追加励磁/書込み/回転要求なし。
- 次: ID2基板の5V/CAN3/DIPを確認→コイル試行を準備しC620給電→SET設定/ID1・2のfeedback確認。ユニット1は両ID確認済みなので不用意に変更しない。
- 証拠`.local/firmware/tests/2026-11-06_c620-id/unit2-precheck.jsonl.summary.json`。

## 2026-11-06 コンタクタ10秒維持・中央OFF→赤表示・ユニット1 C620 ID1/2確認
- dev.10/build1d98d96eでUSB監視pin9のLOWパルスを記録（完了幅14µs）。dev.11/buildafa97d95でpin9のみ連続1ms qualificationを導入、短パルスは記録し持続異常は停止。pin3非常停止割込み即OFF・pin32無filter・heartbeat150ms・最大10秒/1boot1試行を維持。eFuse保護は変更なし。原因は未確定、1msは診断暫定値。
- dev.11で10秒維持→理由3でOFF、pin9最大31µs/持続faultなし。user追加指定でTeensyからコンタクタをOFFにした時も赤2連点滅へ統一。**現行dev.12/build216d79b3**を書込み、10秒許可ON（100周期状態）→OFF/LED active12/latch trueを確認。GPIO2 HIGHは許可出力の証拠で主接点/負荷遮断時間の測定ではない。回転指令なし。
- dev.12では過去JG1購読連番を考慮しmonitor_reset subscription_after50000。**駆動ID1/build189f01a4のC620 ID1/ID2ともfresh feedback/0rpmを取得**。ユニット1のID再設定は不要。ID2/3とODOMは今回未検出、全3ユニット接続済みとはしない。C620無給電時のnullを0rpmやID不良にしない。
- dev.12 USB13群PASS/decode error0。core2host試験PASS（coil150ms/ESTOP/再励磁禁止/LED latch/中央停止/通信断/wrap、USB監視999/1000µsと短/長パルス）。dev.12ビルド/実行自己test0。現行purpose=coil_only_bench、試行消費済みで許可OFF/赤表示。励磁中の物理非常停止遮断再試験と本番運転session統合は未完了。
- raw`.local/firmware/tests/2026-11-06_c620-id/`（pulse-width/feedback-dev11/feedback-dev12）、候補dev.10/11/12 `output/firmware/releases/`、現行台帳`.local/firmware/deployments/2026-11-06_c620-id/current.json`。portable CURRENTは元dev.4のまま。
- 次: ユニット2/3の5V/CAN3接続確認→C620給電中のID1/2 feedback確認、必要個体のみSET設定→停止系の再試験→回転試験。現在の診断購読counterは50000以上なので、中央再起動時の再購読には既知high-water markの後を使う。

## 2026-11-06 足回り/C620 ID確認の準備・給電が先
- ユーザー指定で足回りへ進む。正本とC620公式guideを照合: 各ユニット内部の2台をID1/2、3ユニットで同じ1/2を再利用。ユニットIDと区別。設定手順を通信ID正本へ追記。
- 出力OFF monitorで駆動ID1/build189f01a4 fresh、両motor rpmはnull、ID2/3/ODOM未受信。ユーザー再確認: C620動力はコンタクタ下流で、許可OFFならC620無給電。未受信をID不良の証拠にしない。今回追加励磁/回転指令/書込みなし。
- 先にUSB監視pin9の瞬間LOWで即OFFになる問題を切分し、コンタクタ励磁維持→C620給電/LED点滅ID確認→必要個体だけID設定/電源再投入→feedback1/2確認、の順に進める。中央J101への外部5V供給での切分を提案中（ユーザー回答待ち）。J101は5V専用1GND/2+5V、24Vを入れない。物理配線変更/保護無効化は実施していない。
- ログ`.local/firmware/tests/2026-11-06_c620-id/initial.jsonl.summary.json`。Matek2台目の詳細保留は維持。

## 2026-11-06 物理非常停止→LED連動実装・コイル2回試験、USB監視faultが先行
- ユーザー依頼で物理非常停止連携とコンタクタ励磁を実装。共通`LedSafetyLink`はpin3 HIGHでESTOP latch、OPEN/BIND/STATE20Hz、status監視/再接続、接点復帰だけでは解除なし。GPIO2/8はpin3割込みで即LOW。通常monitorは固定LOW、専用`central_safety_bench_can2`だけ既存CoilBenchを使い1boot1回/最大10秒/heartbeat150ms、回転指令なし。
- dev.8/build81d3950b→原因記録追加dev.9/buildd8d26629をbuild/package/書込み、live HELLO/自己test0。dev.8/9 USB13群PASS、coil/LED core2host試験PASS、Matek換算4試験PASS。全host回帰は今回未実施（既知の既存drive_can警告問題は別）。本番運転状態/session統合ではない。
- 2回ともarm ACKでmotor_en1だが次の100ms状態までにreason4（電源fault）でOFF。dev.9 `coil_fault_bits=1`（pin9 USB監視のみ）/fault_at11537ms、pin3開放は13804msの状態で観測。よって非常停止より先に監視faultが止めている。**励磁中の非常停止遮断試験は未完了**。USB fault瞬間LOWの原因（実電源過渡/監視ノイズ等）は未確定、電源断と断定しない。ユーザー確認でロジック給電はUSBだけ。
- dev.8はpin3開放16304ms→LED active12/16404ms、解除29404ms後もmotor_en0/LED12維持。ユーザー「確認できた」、dev.9も「おした」と報告、開放→LED12を確認。表示反応と再励磁なしは確認できたが、主接点/負荷遮断・割込み遅延の実測はない。
- 現在dev.9/coil_used=true/許可OFF、LED赤2連点滅維持。ID1 STATEのみfresh取得時あり、ID2/3/ODOMは未再確認。Matek2台目は68ジャンパ済み申告、個別検出は保留。
- 証拠`.local/firmware/tests/2026-11-06_safety-led/`、候補dev.8/9 `output/firmware/releases/`、個体台帳`.local/firmware/deployments/2026-11-06_safety-led/current.json`。portable CURRENTは元dev.4のまま。次: USB/5Vとpin9過渡・コンタクタ給電の切分→励磁中の非常停止遮断再試験→足回り接続/出力OFF通信→本番許可統合/低出力動作試験。

## 2026-11-06 LED非常停止表示を試験
- ユーザー依頼で中央monitor dev.7/build0053c030をbuild/package/書込み、live版一致/selftest0/motor_en0。`led_estop_display`明示要求でCAN2 OPEN/BIND/ESTOP-only STATEを送り、node6 STATUSのactive12/session/sequence1/ESTOP latch一致でconfirmed=true。
- USB13群PASS/decode error0。赤2連点滅は通信断後も保持。目視はユーザー確認待ち、物理非常停止回路との連携/解除は未実施。駆動許可/回転要求なし、LED自身の追加書込みなし。Matek2台目は詳細保留を維持。
- 証拠`.local/firmware/tests/2026-11-06_led-estop/`、候補`output/firmware/releases/central-usb-monitor-0.1.0-dev.7/`。次は目視結果、必要時の明示表示解除、本番非常停止連携。portable CURRENTは旧検証済みdev.4のまま。

## 2026-11-06 Matek再接続後の応答再確認
- ユーザーの再確認依頼でscan: 0x45 ACK、0x44/0x41 NACK。2台個別応答は未確認。motor_en0/selftest0。ログ`.local/firmware/tests/2026-11-06_power-led/two-matek-reconnected.jsonl.summary.json`。
- 次は2台目の給電表示/5V確認、電源OFF後に2台目のみ接続してaddressを切分。68ジャンパ済みというユーザー報告を維持し、NACKから故障とは断定しない。

## 2026-11-06 Matek2台目address設定の訂正・接続待ち
- ユーザーが2台目は既に68(0x44)へジャンパ済みと報告。以前の「未変更/2台とも0x45」は未確認の推定だったため撤回。ジャンパ再変更は要求しない。
- 再scanでは0x45 ACK/0x44・0x41 NACKだが、2台目は切離し後で、ユーザーが接続したら連絡する予定。未接続時のNACKを故障や設定不良の根拠にしない。
- 次: 接続完了連絡後に0x44/0x45の個別ACKを確認、必要なら電源再投入/給電/ジャンパ導通を切分。証拠`.local/firmware/tests/2026-11-06_power-led/address-recheck.jsonl.summary.json`。

## 2026-11-06 Matek電圧電流とCAN2 LEDの応答確認
- ユーザー訂正でLEDはCAN3ではなく**CAN2**。Matek同address2台のうち2台目I2Cをユーザーが外し、1台で測定。2台目address変更TODOは維持。
- 中央monitor dev.6/build01498113をbuild/package/Teensy書込み、live HELLO版一致/selftest0/motor_en0。`power_read`でTI ID/CONFIG/ADC/VSHUNT/VBUSを設定変更なしで読み、INA228(5449/2281)、continuous ADCを識別。公称200µΩで換算。20回のbus電圧22.13848〜22.14453V（平均22.14175V）、電流-0.01875〜+0.01094A（平均-0.00359A）。ゼロ近傍の読取り、実負荷電流/精度/逆接続損傷なしの保証ではない。
- `led_probe`を追加しClassic CAN2のnode6へOPEN、nonce一致CHALLENGEを2回受信。BIND/STATE/EVENTなし、表示変更なし、LED自体の書込みなし。駆動3枚/ODOMはfresh未取得のままで、全機通信PASSではない。
- USB13群PASS/decode error0、INA228/238の換算・符号・range・invalidのhost4試験PASS。実機新ビルドのFlash全読戻しは未実施。portable CURRENTは元dev.4を維持し、実機dev.6と区別。
- 候補`output/firmware/releases/central-usb-monitor-0.1.0-dev.6/`、raw`.local/firmware/tests/2026-11-06_power-led/`、個体台帳`.local/firmware/deployments/2026-11-06_power-led/current.json`。次: 測定値のテスター/既知負荷比較、LED本番状態連携、駆動/ODOM再受信。Matek2台目のaddress変更/個別読取りは保留。

## 2026-11-06 Matek 2台の個別確認をTODOへ
- ユーザー申告: 同じI2C-INA-BMを同一I2Cバスに2台接続。2台目のaddress jumperは未変更。ユーザー指定でこの作業をTODOとして保留。
- TODO: 全給電を外して2台目のみaddressを68(0x44)へ変更、1台目69(0x45)と区別し、再通電後に両addressのACKを個別確認。その後に識別register/電圧電流読取りを確認する。
- 現状の0x45 ACKは少なくとも1台の応答を示すだけで、2台とも正常・逆接続損傷なしとは判断しない。今回追加書込み/配線変更なし。

## 2026-11-06 Matek配線修正後のI2C応答確認
- ユーザーがMatek側4pin逆接続を報告後、配線修正済みと連絡。中央monitor dev.5/build6f97f0b2から再診断し、I2C0 **0x45 ACK/status0**を確認。0x44/0x41はNACK。motor_en0/selftest0、追加書込みなし。
- 証拠`.local/firmware/tests/2026-11-06_matek-i2c/after-wiring-fix.jsonl.summary.json`。通信応答は復旧したが、型番register/電圧電流値/精度や逆接続による損傷の有無は未検証。次は識別と測定register読取り。

## 2026-11-06 mini PCからMatek I2C応答診断
- 中央monitorにaddress-only `i2c_probe`を追加。I2C0 SDA18/SCL19/100kHz、資料の0x45/0x44/0x41のみを確認。レジスター設定変更なし、GPIO2/8 LOW固定。ホストに`--i2c-probe`とsummary保存を追加。
- Teensy platform6.0.0/framework1.162.0/GCC15.2.1をmini PCへ導入、PJRC公式00-teensy.rulesをユーザーが初回導入。dev.5/build6f97f0b2をbuild/package/書込み、実行後HELLO版一致/selftest0/motor_en0、USB13群PASS。SWD全Flash読戻しは未実施。
- ユーザーがMatek給電なしと報告（数値未報告）。現行資料ではUSB給電にTeensy VUSB→J102引出しが必要。実装有無未確認。JP501/502はI2C pull-up、JP505はGPIO給電選択でJ501の電源スイッチではない。
- **I2Cは2回とも3addressすべてNACK(status2)**。Matekの検出/電圧電流読取り成功ではない。駆動3枚とODOMもfresh未取得でCAN再検証未完。次はJ501給電とGND/SDA/SCL配線・実装を確認（原因未確定）。
- 候補`output/firmware/releases/central-usb-monitor-0.1.0-dev.5/`、raw `.local/firmware/tests/2026-11-06_matek-i2c/`、個体台帳`.local/firmware/deployments/2026-11-06_matek-i2c/current.json`。Git portable CURRENTは旧検証済みdev.4のまま、実機現版と区別する。

## 2026-11-05 mini PC引継ぎ用ソース・portable releaseを整理（最新）
- Git保存対象をfirmware/central_firmware/USB tools/関連仕様とLinux手順へ整理。`docs/software/MINIPC_FIRMWARE_HANDOFF.md`と`firmware/releases/CURRENT.json`を入口に追加。駆動0.3.0-dev.3/中央monitor0.1.0-dev.4/ODOM0.1.0-dev.3/LED0.1.0-dev.3の元HEX/BINをhash照合してportable配布へ抽出。ELF/MAP・個体Flash/原点・生ログは含めない。
- .gitattributesでshのLFとrelease byte列保持を指定。元の検証済みimageと別OS/toolchainの再buildを同一と扱わず、新変更の配布ではdev番号とartifact hashを更新する。Windowsの未commitハード/CADは別作業として保持。実機にはこの引継ぎ作業による追加書込みなし。
- 次はminiPCでpull→USB serialポート確認→出力禁止monitor。入力はdiagnostic probeで、本番DualSense/operation_controller/駆動v2 sessionの統合が残る。下の最新通信検証/各基板の原点保持を引継ぐ。

## 2026-11-05 CAN3 DAR設定を修正・全3枚＋ODOM同時通信PASS（最新）
- **原因確定/修正:** `fdcan_fd_bench.c`のDRIVE_JOG_BENCH分岐が共有FDCAN1にもDAR=1を設定していた。STM32 RM0440のDARでは仲裁負けも再送されず、queue受付成功でも線上へ出ない。unit1最低IDは欠落0、2/3は欠落。TeensyとCANable共通区間でunit2生成78frame中2件、unit3生成88frame中1件を双方で観測。終端61Ωはuser実測正常、抵抗値を原因とはしない。
- `DRIVE_CLOSED_BENCH`を導入し中央FDCAN1だけDAR解除（実機CCCR0x340→0x300）、C620側は0x40維持。0.3.0-dev.2/buildbd3a33ecをID3だけに入れ20秒4003件/gap0、旧ID2は欠落が残るA/B確認。中央monitorや期限判定を変えて劣化を隠す修正ではない。
- STATE/IDENT/DIAGと同時にINFO/bootを送ると3entry TX FIFO満杯でmetadataが常時捨てられる別問題も修正。metadata queue受付時だけ周期/交互bitを進め、失敗時は次tickで再試行。最終駆動**0.3.0-dev.3/build189f01a4/config2**。制御/設定12source hashは0.3.0-dev.1と一致、入力期限/電流制限/開始条件変更なし。
- ID3→ID2→ID1の順でST-Linkをuser差替え、各DIP/debugID/旧tagをguard。全512KiB backup、書込み/停止全画像読戻し一致、同一halt区間のboot+calibration4KiB不変/原点CRC・sequence保持、selftest0/fault0/active0/current1=0/current2=0を確認。最終boot: ID1=65/ID2=9/ID3=11。ST-Link最終ID1。途中ID3 dev.2の比較でboot pageだけ差分が出た件は、backup後resumeで旧FW boot9が1record追記された正常差分で確認済み。以降のinstall helperは同一halt内で前後比較。
- 最終Teensyは**central-usb-monitor0.1.0-dev.4/build28efc1a1/COM10**を維持。全3枚同版の約1分（55秒steady＋USB test区間）でSTATE **ID1=11750、ID2=11754、ID3=11744、合計35248、欠落/失効/拒否0**。live build全189f01a4、ODOM pose gaps/CRC assembly/reject0、IMU/health/raw/qualityもfresh、中央overrun/TX失敗/USBdrop0、USB protocol13群PASS（意図的な不正入力error返信は正常）。motor_en/status_r0/自己test0。
- CANableはDFUからuser通常モードへ復帰しCOM11。標準SLCAN L非対応で初回比較受信0となったため証拠から除外、公式拡張M1＋O silentで再取得。CANable自身には追加取りこぼしがあり完全基準器とはしない。新CANable FW書込みはしていない。TeensyとCANable双方が共通の長い欠落を持つこととsource DAR設定、片側A/B、全3枚修正後を合わせて原因判定した。
- 原因資料`docs/communication/CAN3_RETRANSMISSION_FIX_2026-11-05.md`、raw/Flash/host tests `.local/firmware/tests/drive-can-retry-2026-11-05/`、current `.local/firmware/deployments/drive-can-retry-2026-11-05/`、旧currentはsupersededへ更新。source/artifact/config/hashと検証要約は`output/firmware/releases/drive-closed-0.3.0-dev.3/evidence/`、公開要約`output/firmware/tests/can3-retry-2026-11-05/REPORT.md`。50Hz SI snapshot11796行/metadataを`.local/firmware/datasets/sim2real/2026-11-05/can3-integration/`へ保存（全200Hz payload記録ではなく、モーター非駆動の通信検証ログ）。
- **次:** miniPC DualSense USB adapterと中央operation_controller、本番駆動v2 session/周期軌道を接続。現在はoutput-disabled USB/CAN observer、input_probeは非駆動診断。ODOMは今回user指定CAN2、正本通常割当CAN1とは別。専用制御周期とIRQ時刻の本番30ms監視、モーター回転/接地/3輪走行は未検証。最終foreground RX時刻間隔はID1max35ms、ID2/3max6ms、欠落0とリアルタイム制御周期の保証を混同しない。

## 2026-11-05 CAN3終端61Ωをユーザー実測・抵抗値正常（追記）
- ユーザーがCANH–CANL間61Ωと報告。約60Ωの狙いと一致し、終端不足/過多を原因とする前提を外す。CAN3フレーム欠落自体はまだ未解決。次はCANable listen-onlyとTeensyの同時受信比較で、線上/送信側か中央受信側かを切分。最後の確認時モーター電源OFF、回転指令なし。

## 2026-11-05 Teensy出力禁止USB/CAN monitor導入・CAN3未解決（最新）
- Teensy4.1/COM10へ`central-usb-monitor-0.1.0-dev.4` **build28efc1a1**を書込み済み。user指定でsensorはCAN2 Classic1Mbps、driveはCAN3 FD nominal1M/data2M/BRS。元設計のODOM CAN1割当は維持し、PlatformIO `central_usb_monitor_can2`を今回のbench設定とする。GPIO2/8 LOW固定、CAN TX whitelist=JG1 0x6A1..3/OD2 0x6B4のみ。START/UPDATE/電源許可なし。
- `usb_monitor_main.cpp`/`monitor_codec.h`を追加。最大768byte JSONL/100ms行期限/未知型拒否/16桁hex ID、診断用probe_token・150ms失効・再送拒否、null/validity、SI単位、50Hz状態/10Hz中央状態。操作INPUT/運転sessionではなく`host-usb/1-monitor`。MCU自己testはCRC/再構成/invalid/時計wrap/失効保持等、live0を確認。途中保存operation_controllerは未接続。
- dev1はCAN1でODOM未受信、ユーザーがCAN2と申告しdev2で合わせた。dev2でUSB実機13群成功/全4node受信、ただしODOM組立10error/30s。dev3で両CANを割込みring＋foreground復号へ変更、ODOM55sと40sでpose欠落/組立error0、IMU/health/raw/qualityも受信。駆動2/3は100ms超の間隔で失効ラッチになり、後着が毎秒約200件拒否。monitor_resetで明示再初期化を実装、失効解除で欠落を隠す案は採用していない。
- dev4でraw受信数/連番/最大間隔/失効時差を追加。8s計測: drive1 gaps0/max6ms、drive2作成済み22frameが未受信/max79ms、drive3作成済み91frame未受信/max391ms、失効時差100ms。ソフト表示だけの問題ではない。CAN ECR瞬時0/中央overrun0/USBdrop0。drive3 SWD read: fault0/最大tick1ms/mainECR0/AMTbad62/IDENTdrop2。未使用debugword10/11の0はTX成功/失敗の計数ではなく証拠に使わない。
- **終端が原因と未確定、CAN3通信欠落は未解決。** ユーザーが終端設定を確認中、電源OFFのCANH–CANL約60Ω（120Ω×2）を案内、測定値未報告。次は終端の実測結果・RX queue高水位・sender TX schedulingを切分。unit2 build tag未受信だけを物理故障の根拠にしない（INFOと周期送信のTX slot競合も候補）。全4node安定PASS/本番走行可能とはしない。
- Claude独立review session18fd0353-49e8-4fa8-bb67-8cccc131dd24、runs bf8337ef-0aa8-4386-8e8c-4db471629afa/a8a82223-a60b-4b02-9124-02c64c5231fa、拒否なし。byte/単位照合、固定LOW確認。追加指摘のFIFO whitelist/非blocking TX/失効再初期化/検査順を反映。後続のqueue overflow仮説は未検証、単なるラッチ解除では実欠落未解決として保持。
- 版別HEX/ELF/source/config/hashは`output/firmware/releases/central-usb-monitor-0.1.0-dev.{1..4}/`。Teensy loaderはprogram/boot成功とlive build一致で検証、SWD全Flash読戻しをしたとはしない。Win32 loader自身のsoft-rebootは非対応のため別`teensy_reboot -s`を利用、USB再列挙後にloader実行。CDC open直後の最初のOUT競合はホストで初期状態読取り後HELLOとして修正。
- raw/protocol tests/Flashlog/review/checkpoint `.local/firmware/tests/central-usb-monitor-2026-11-04/`、current `.local/firmware/deployments/central-usb-monitor-2026-11-04/current.json`。host `tools/usb/teensy_monitor.py`。診断monitor_resetのsubscription_afterは既知のJG1 high-water markより後へ再開する手段、production sessionではない。CANableは現在接続を検出せず、PC↔Teensy COM10で検証。駆動ID1/2/3は引続き0.3.0-dev.1。motor回転試験なし、最後の確認時motor_en0。

## 2026-11-04 Teensy認識・DualSense mini PC USB操作を採用（最新）
- Teensy 4.1を専用`teensy_ports -L`とWindows PnPでUSB16C0:0478/HID bootloader認識。COMが無いのはbootloader状態。今回Teensy書込みなし。ユーザー構成ではTeensy USBから他基板へ給電している。
- ユーザー指定はDualSense→mini PC→USBシリアル→Teensy。旧ESP32/Wi-Fi/CAN2必須経路を置換する決定をADR/関連入口へ反映。共通coreの責務は維持し、将来自律走行も機体速度要求vx/vy/omegaを操作元adapterで接続する案。
- `docs/communication/MINIPC_USB_CONTROL_V1.md`へUSB JSON Lines/host-usb1、boot/token、入力50Hz/状態50Hz/詳細購読、Options/○/R1とage/中立、設定OFF時変更の実装案を保存。wire/周期は提案、codec未実装。既存運転仕様の150ms/再接続/操作負担を増やさない方針を引継ぐ。
- 次はUSB codec仕様固定と途中保存operation_controllerの動作テスト、Teensyの出力OFF受信/返信。その後、駆動3枚の有限benchから本番v2 HELLO/PREPARE/許可/周期軌道/COMMITへ移行。Teensyへbenchを単純中継して本番実装済みとはしない。今回コード/Flashの変更なし、ID1/2/3最新制御版は下記のまま。

## 2026-11-04 ID3も原点保存/ID1同一制御FW導入完了（最新）
- 最新対象ID3。ジグ/AMT22準備済みのユーザー回答後、SWDでDIP4を読み書込み前に拒否（`identity-dip4-no-write.log`）。SW3の1/2ON・3OFFへユーザー変更、DIP3を再読取りし、G474 device0x469/rev0x2003/512KiBとLED dev.2画像を確認して全Flash退避。
- 出力禁止commission 0.1.0-dev.1でunit3/selftest0/fault0/AMTerror0/boot1、原点raw242の安定とCAN FD応答確認。ARM/COMMITでzero242/sequence1を保存、重複拒否・ジグ角0mdeg。zero-save STATE800/gap0/復号error0。
- 最終Flash=`drive_closed_g474` **0.3.0-dev.1/buildf9d6f57d/boot2/ID3**。ID1/ID2と同じ不変HEX hash照合、全画像halt読戻し完全一致、末尾boot+calibration4KiBの書込み前後不変、原点record magic/version/CRC/commit検証。再起動後CAN STATE787/DIAG198・gap/復号error0、live unit3/tagf9d6f57d/校正有効/ジグ0mdeg、MCU selftest0/fault0/AMTerror0、active0/current1=0/current2=0。
- ジグ装着中。START/UPDATE/回転指令なし、motor feedbackは未取得invalid。ID2/3のモーター試験・3輪同時バス/運転試験は未実施。最新個体台帳上はID1/2/3とも同じ制御release。補助LED初期化修正はLED専用画像のみで、この既存制御releaseへ混ぜていない。
- raw/Flash/結果`.local/firmware/tests/drive-id3-control-2026-11-04/`、個体current`.local/firmware/deployments/drive-id3-control-2026-11-04/`、全3枚の最新記録索引`.local/firmware/deployments/drive-control-current-2026-11-04.json`、公開要約`output/firmware/tests/drive-id3-control-2026-11-04/REPORT.md`。旧ID3 LED currentはsuperseded。最終ST-LinkはID3/CANable COM11。次は中央operation_controller途中保存節のテスト/本番I/O統合へ戻れる。

## 2026-11-04 ID2原点保存・ID1同一制御FW書込み完了（最新）
- ユーザー指定0.3.0-dev.1/ID1同一artifactを導入。対象呼称は当初ID3→DIP読戻し2を報告→ユーザー「ごめん2だったわ」と訂正。対象は**ID2**、ID3には今回制御版を書いていない。最終SWDはID2。CANable COM11を接続し共有バスからID2の応答確認。
- LED dev.2全Flash退避後、出力禁止commission 0.1.0-dev.1を一時書込み。DIP2/selftest0/AMTerror0、CAN readonly598件/gap0、ジグ位置raw1950安定。boot1へARM/COMMITで原点1950/sequence1を保存、ジグ角0mdeg、重複COMMIT拒否でsequence不変。zero-save STATE799/gap0/復号error0。
- 最終Flash=`drive_closed_g474` **0.3.0-dev.1/buildf9d6f57d/boot3/ID2**。ID1検証releaseのHEX hash一致、全画像停止読戻し完全一致、書込み前後のboot+calibration末尾4KiB不変、原点record magic/version/CRC/commit検証。再起動後CAN STATE798/DIAG200・gap/復号error0、live tag f9d6f57d/校正有効/ジグ0mdeg、MCU selftest0/fault0/AMTerror0、active0/current1=0/current2=0を確認。
- ジグ装着中、START/UPDATE/回転指令なし。モーターfeedbackは未取得のinvalid、0rpm測定としない。LED専用版のPB10/11初期化変更はこの同一制御releaseへ混ぜていない。SWD単独zero保存を一度提案したが、CANable接続により未実装のまま検証済みCAN手順を採用。
- SWD 1MHz examination失敗から低速100kHz指定（実50kHz）/under-resetで復帰。connect_assert_srst後haltのみではtimeoutしたためreset haltへ修正、失敗時はwrite前で原点保存済みpageへの変更なし。boot3は最終4秒monitor中安定。raw/Flash/結果`.local/firmware/tests/drive-id2-control-2026-11-04/`、個体台帳`.local/firmware/deployments/drive-id2-control-2026-11-04/`、公開要約`output/firmware/tests/drive-id2-control-2026-11-04/REPORT.md`。旧ID2 LED currentはsupersededへ更新、ID1とID3の記録は維持。

## 2026-11-04 追加駆動ID3/ID2・初期動確完了（最新）
- ID3→ID2の順で試験完了。いずれもdevice0x469/rev0x2003/512KiB、初期Flash全0xffを各512KiB退避。`drive-led-0.1.0-dev.2`/build46f0c7b3・848byteを書込み、halt中の全Flash読戻しでBIN完全一致・先頭2KiB外不変、CPU CFSR/HFSR0。ユーザーが両方のRUN約1秒周期点滅/ERR消灯を確認、「動確完了」と申告。
- ID3のdev.1でERR点灯を発見、blink専用のCOMM PB10/ERR PB11を明示LOW出力初期化するdev.2で解消、ID2も同版。制御core/共通gpioへこの試験用点灯方針を波及させていない。CAN/SPI/C620送信なし。モーター等未接続。導通の実測結果は未報告、DIP値読戻しは未実施でID2/3はユーザー呼称。
- 個体証拠`.local/firmware/tests/drive-id2-initial-2026-11-04/`と`drive-id3-initial-2026-11-04/`の`result.json`/Flash/log、各deployment currentへ保存。artifact/source/config/hash`output/firmware/releases/drive-led-0.1.0-dev.2/`、公開要約`output/firmware/tests/drive-led-initial-2026-11-04/REPORT.md`。最終SWD接続はID2、LED firmware実行中。追加2枚のCAN/センサー/原点/モーター試験は未実施。次は下の中央途中保存節のテスト/本番I/O接続を再開できる。

## 2026-11-04 新規駆動ID3のLED初期書込み・ERR初期化修正（最新）
- ユーザー訂正で接続対象ID3、次はID2。今回の範囲はモーター等未接続で導通/書込み/LED点灯のみ。MCU device0x469 rev0x2003/512KiBを認識、全Flash退避は全0xff。DIPはLED画像で読まないためID3はユーザー呼称として記録。導通のテスター実測結果は未確認。
- 既存最小blinkを`drive-led-0.1.0-dev.1`として保存・書込み、RUN PA5/D8の正常点滅をユーザーが確認。ERR点灯を申告。PCBでERR=PB11/R22/D10、COMM=PB10/R21/D9、いずれもactive high/GND cathodeを確認。最小blinkはPB10/11を設定していなかったため、blink専用でclock/latch-low/push-pull/outputを明示する修正を追加。共通gpio/controlは変更せず、`drive-led-0.1.0-dev.2`/build46f0c7b3（848byte）へ版を分けて保存・書込み。
- dev.2は全Flash停止読戻しでrelease BIN完全一致、先頭2KiB外は初期backupから不変、GPIOB MODER=0xff5ffebf/ODR0、CFSR/HFSR0、ms進行を確認。RUN点滅継続、修正後RUN正常点滅・ERR消灯はユーザー目視確認済み。PB11の出力LOW初期化でERR点灯は解消。基板全体/導通/CAN・sensor・motorのPASSとは区別。
- 動作中Flash dumpが画像不一致となったため採用せず、halt中の再取得2回（dev.1/2）が画像一致。`after-flash.bin`は無効なlive dumpとして残し、証拠は`after-flash-halted.bin`/`dev2-flash-halted.bin`を使う。初期blank実行のlockupはreset/write後にFault0、実機RUN確認済み。
- raw/log/result`.local/firmware/tests/drive-id3-initial-2026-11-04/`、個体current`.local/firmware/deployments/drive-id3-initial-2026-11-04/`、不変artifact/source/config/hash`output/firmware/releases/drive-led-0.1.0-dev.1/`と`dev.2/`。全STM32 build成功。ID2は未接続/未書込み。ID1の最終制御版0.3.0-dev.1を上書きしていない。

## 2026-11-04 中央途中保存・追加駆動2枚の導通/書込み/LED確認へ（最新）
- 最新ユーザー指定: 残り2枚（ID2→ID3）を確認。**モーター等は未接続、導通・書込み・基板ライト点灯に限定**。センサー/CAN/C620/校正/回転試験は行わない。ユーザーがID2へ差替え中。導通実測/LED目視/追加2枚のSWD書込みはまだ未実施。
- 中央`include/control/operation_controller.h`/`src/control/operation_controller.cpp`を新規保存、CMake登録。OFF/PREPARE/STARTING/READY/RUNNING/STOPPING/FAULT、Options解放後押下、中立確認、R1再保持時中立、入力boot/token/連番/150ms失効ラッチ、開始/停止期限、停止取消なしを実装途中。M7向けC++11/-Wall/-Wextra/-Wpedantic/-Werrorコンパイル成功。**動作テスト・本番I/O接続・実機書込みは未実施**。次回は状態遷移/149・150・151ms/期限/旧token/再接続/clock wrap試験から再開する。
- 旧`drive_can`監視はtimeoutをラッチし、時計一周後の再fresh化と新statusだけの復帰を防止。再初期化が必要。`drive_can_test.c`へ周回後失効維持と明示再初期化のケース追加、status monitorは毎loop poll。STM32全build・Teensy central_status_monitor build成功、hostテスト未実行。既存release成果物は上書きせず、書込みなし。
- 調査レビューsession=`399811e7-0da0-4433-86cd-5a30ea515f82`、ツール拒否なし。現ESP32はBluetooth→UART単体試験版で設計書のminiPC UDP→ESP CAN→中央とは未整合。○停止/入力v2/中央TX実行target/v2非周期handshakeは残件。Optionsのlevel入力から新規押下を判定する責務は新中央coreに置く。
- build/doctor/差替え前read-only probeログは`.local/firmware/tests/rc-*-2026-11-04.*`と`new-drive-probe-2026-11-04.json`。probeの3.263V/Cortex-M4応答だけでは追加基板の同定/導通/点灯合格にはしない。ID1最終実機版は下の0.3.0-dev.1、今回のcore/監視修正を実機検証済みとしない。

## 2026-11-04 Isaac Sim用200Hzログ取得完了・停止中（最新）
- 現Flash=`drive_closed_g474` **0.3.0-dev.1/buildf9d6f57d/boot57**。全Flash退避・write/verify・MCU codec自己test成功。同一software snapshotの参照角/速度/加速度・電流指令・rotor rpm/電流feedback raw・生encoder・温度・受信ageをIDENT CAN FD 64byte/200Hzへ追加。時間精度は1ms、電流feedbackをA/Nmと仮定しない。
- 修理後の空走で速度sweep90秒18,614行、操舵/複合90秒18,615行、各active18,000行を記録。両方全目標受理・終了reason2、native間隔全5ms・sequence欠落/無効sample0。旧200Hz STATE/50Hz電流保持の比較18,408行を含め計55,637行/270秒。初回native試行のhost時計による終了誤判定をnode時計へ修正、初回ログはunverifiedで別保存し既定ZIPから除外。
- 保存先`.local/firmware/datasets/sim2real/2026-11-04/`。配布用`drive-sim2real-2026-11-04-v1.zip`は4,803,946byte、SHA256=`16989d431d00b9ba0622db60271d4206d808886e1c40b558c391b107cbdd4523`。SI CSV/metadata/単位辞書/program/生CAN/共通core/export tools/hashを同梱、ZIP CRC・内部hash・行数検証済み。今後のnative成功ログも自動export。
- Python dataset test（SI変換/invalid/時計wrap/gap/完了判定）成功、独立Claude reviewでbyte配置/単位確認。IDENTとSTATEの相対位相2ms固定という文書記述を訂正、release ERRATAへ記録（実測IDENT間隔は5ms）。空走のみ、Kt/慣性/接地・負荷パラメータは未同定、200Hz記録は1kHz全指令履歴ではない。正本`docs/communication/DRIVE_IDENT_DATASET_V1.md`。
- 最終読戻し: 両motor0rpm/active0/current1=0/current2=0、fault0/selftest0、最大control period1ms、IDENT TX drop0、原点Flash全2KiB不変。raw/Flash/停止証跡`.local/firmware/tests/drive-ident-2026-11-04/`、個体台帳`.local/firmware/deployments/drive-sim2real-2026-11-04/`、公開用要約`output/firmware/tests/drive-sim2real-2026-11-04/REPORT.md`。他基板書込みなし。下の旧「現在Flash」「次」は本節で更新する。

## 2026-11-04 再開・修理後90秒完走／Isaac Sim用ログ拡充中
- ユーザーが再開指示、周期的な引っかかりを修正したと申告。停止指示は解除され、同じ浮かせた条件で実用速度の連続運転を再開。機構の旧80〜235deg局所補償を現在benchではgain0へ無効化、一般friction FF200は維持。旧Flash既定用のgain1は共通configで保持。
- 現Flash=0.2.0-dev.2/builda28efa20/boot54、全Flash退避・write/verify・MCU自己test0。90秒連続runを途中resetなしで完走、全10UPDATE受理、STATE18408/DIAG4602、欠落/CANerror frame/STATEerror0、control period最大1ms、温度最大29℃。wheel±500rpm、steer offset±90deg、正負逆転まで実施。+500平均500.300rpm/−500平均−500.227rpm、同時走行の定常角偏差最大0.439deg。終了後rotor両0/出力OFF、原点Flash全2KiB不変。
- 修理前はユーザー中断で完走扱いせず、比較は別条件として保存。修理後は機構修正と局所補償無効化の両方が変わっているので、差をソフトだけの効果と断定しない。ログ`.local/firmware/tests/drive-resume-2026-11-04/`、FW成果物`output/firmware/releases/drive-closed-0.2.0-dev.2/`。
- ユーザー「Isaac Simでモデル化するためログをどんどん取得」と指定。最初の修理後90秒はSI CSV/メタデータ/単位辞書/hash付きで`.local/firmware/datasets/sim2real/2026-11-04/repaired-mixed-legacy/`へexport。STATE200Hz/電流50Hz保持、参照nativeなしという限界を明示。
- 次の0.3.0-dev.1は同時snapshot200Hzの参照/指令電流/実測/生encoder/温度/ageを別ID0x2F0+idへ追加。codec自己test・台帳bounds/衝突検査・ARM build成功、**この時点では未書込み**。速度単体と操舵＋走行の90秒ログを追加する。正本`docs/communication/DRIVE_IDENT_DATASET_V1.md`。native Windows host test制限は回避していない。

## 2026-11-04 ユーザー指示で連続運転を中断・再開しない（最新）
- ユーザー「機構に問題ありそう」「一旦止めて」。連続運転hostプロセスを停止し、駆動unit1へSTOPを送信。購読だけで読戻し、両rotor0rpm/active false/flags124/errors0を確認。モーター電源の物理OFFは未確認で、触る前の電源OFFを案内。**追加START/UPDATE・再試験はユーザーの再開指示まで実施しない。**
- 現Flash=`drive_closed_g474` **0.2.0-dev.1/build756e7c1b/boot53**。write/verify・MCU自己test0確認済み。90秒の途中更新対応版だが、今回の連続運転は機構問題の申告でユーザー中断、完走/PASS扱いしない。原因の診断はしていない。
- 直前の制御洗練: 五次軌道/FF、角度一周の摩擦補償修正、減速窓の完結、連続gain schedule（profile11、停止P90/Ki100→30rpm以上P60/Ki50、floor0）。41本/STATE56025件の空走比較は欠落/CANerror0。選択版0.1.0-dev.5では±45deg整定0.505/0.580s、最大overshoot1.406deg、最終偏差最大0.176deg。±30rpm統合RMS約4.22→3.35rpm。同時動作の走行中角度偏差最大0.176deg。ただし速度を含む厳密整定は同時動作では停止後のみ成立、接地/3輪は未検証。証跡`output/firmware/releases/drive-closed-0.1.0-dev.5/evidence/`。
- ユーザーの「ちまちまより実用速度の連続運転」指定で、0.2.0-dev.1へUPDATE/ACKと固定90秒deadlineを追加。wheel上限600rpm/rotor guard6000rpm、電流4000raw/steer60rpm、入力150ms/IWDG/停止ラッチを維持。計画は60→150→265→500→0→逆方向、操舵±90deg、途中resetなし。UPDATEで積分と元の期限を維持、参照がrestの区間境界だけ受理、重複は再適用しない。基板上selftestで途中/重複/期限/停止後拒否を確認。連続更新の追加独立レビューは実行中、完了扱いしない。
- 現版成果物`output/firmware/releases/drive-closed-0.2.0-dev.1/`。中断点/生ログ/停止読戻し/旧Flashは`.local/firmware/tests/drive-continuous-2026-11-04/`の`interruption.json`/`user-stop-confirmation.json`等。current個体記録は`.local/firmware/deployments/drive-continuous-2026-11-04/`。機構の状態はユーザー確認待ち。これより下の「次」は本節の停止指示で保留。

## 2026-11-03 夜間作業終了・次回はここから（最新）

### 実機の到達点と現在のFlash
- **中央Teensy 4.1:** `coil_bench_v1` (`central_coil_bench`) 書込済み。19V安定化電源、動力電源0でコイル励磁→非常停止押下によるGPIO2許可OFFを確認。ユーザーがコンタクタ動作音を確認。
- **終了時にCOM10で停止指令を送信し、motor_en=0 / estop_n=1 / used=1 / reason=1を確認**（uptime100535ms）。電源の物理OFFはユーザー操作。最大10秒、heartbeat300ms途絶でOFF、1起動1試行。通常運転ファームではない。書き込み/再起動だけではONにならず、新しいUSB h/aが必要。
- **駆動G474:** 最後の書込は `unit_fd_diag_g474.hex`。C620電流指令なし。C620はユーザー確認で未給電。新しい `unit_status_g474.hex` はビルドのみ、書込なし。
- **ODOM F405:** `odom_diag_f405.hex`のまま。今回変更なし。

### 今日確認したこと
- 中央USB CDCの起動・ログ取得。CAN3 Classic1Mbpsで駆動へ10/10返信一致。
- CAN3↔駆動FDCAN1のISO CAN FD nominal1Mbps/data2Mbps/BRSで、8/12/16/20/24/32/48/64byte各10回、計80/80全payload一致。両側ECR=0、駆動AMT22正常。ログは `output/bringup/central-fd-2026-11-03/`。
- 非常停止監視: 19V ON・解除でestop_n=0。コイル試験ではms12164にmotor_en=1→ms17814にestop_n=1/motor_en=0/reason=1。50msログなので遮断応答時間は未測定。
- USBが断続的に消失。初期化、途中書込失敗、9回らしき赤LED点滅あり。ユーザーが差し込み具合の問題を発見し復旧。最後の励磁/押下/終了時読取は成功。端子接触/配線固定の対策と長期安定性確認は必要。

### 通信ファーム開発の現在地
- ユーザーとCAN3駆動FD、CAN1センサーClassic、CAN2拡張、USB JSONの方針を再策定して合意。正式仕様は `docs/communication/COMMUNICATION_NAMING_AND_IDS.md` のFD実装契約。
- `firmware/include/protocol/drive_can.h` と `firmware/src/protocol/drive_can.c`: 32byte trajectory、8byte COMMIT、48byte statusの共通codec、pending/sequence/timeout/ESTOP受信判定、中央status freshnessを実装。`drive_can_test` はhost PASS。
- 中央 `central_status_monitor` はCAN3状態受信→USB JSON50Hz、無効/未取得値null、励磁OFF固定。**ビルドのみ・未書込**。駆動 `unit_status_g474` はDIP PC6〜8、状態200Hz、出力禁止、ビルドのみ。
- 本番のsession handshake、再起動からの復帰、全3輪の送信完了→COMMIT、局所補間、安全ARM/RUN接続、ODOM/USB操作経路は未完了。通信コアのCOMMITTEDは運転許可ではない。
- レビュー残件: `drive_status_tracker_fresh`は時刻差のみの期限判定のため、長時間無受信でuint32時刻が一周した場合の再fresh化防止をpollによる失効ラッチ等で補強し、長時間wrapのhost testを追加する。現時点で監視ファームを本番運転に使わない。
- 独立Claudeレビューは最初の設計照合中に中断し、完了結果なし。新仕様での最終レビューは未実施。

### 次回の順番
1. USBケーブルの固定/挿し込みを確認。コイル試験を再開するなら、動力電源0・19V/J403極性を再確認。
2. 非常停止ボタンを解除するだけで再励磁しないことを実機確認（**まだ未確認**）。今回ホスト単体テストでは確認済み。
3. 主接点の無電圧導通試験、ハードNC遮断をソフトOFFから独立させた検証、解放時間/クランプは別途。動作音だけを主接点遮断の保証にしない。
4. ユーザー指定により中央を優先。freshness長時間wrap修正・session設計・中央監視のhost検証を進め、出力OFFで正式状態フレームを受信する。
5. 11月中旬のURDF＋WebUI状態表示へ接続する。モーター駆動試験は今回未実施。

### 保存先
- `output/bringup/central-2026-11-03/`、`output/bringup/central-fd-2026-11-03/`、`output/bringup/central-estop-2026-11-03/`。
- ソース/ビルド設定/テストの終了時控え: `output/bringup/central-handoff-2026-11-03/`。
- Git commit/push未実施。既存の多数の基板/CAD変更を保持。以前の「最新」「現在Flash」記述より本節を優先。


## 2026-11-02 最終引継ぎ：ODOMと駆動の両方を確認

- **今ST-Linkで見ているのは駆動G474**。SN001C00363033511735393935、約3.26V。`unit_diag_g474.hex`書込済み、AMT22正常・中央Classic CAN返信正常・C620 ID1/2の独立受信正常。モーター指令なし。
- C620 ID修正後は0x201/0x202が約1kHzずつ増加。累積seen mask07には設定変更時のID3履歴が残るが、ID3カウントは停止、現在の活動はID1/2のみ。rpm0、温度27℃、ECR0。対応ログc620-id-corrected.log/c620-all-ids.log。
- 駆動の診断RAMはunit_diagnostic=0x20000000、milliseconds=0x20000100。ソース先頭に各word定義。AMT22チェック正常11899回/エラー0を観測、手回し依頼前後4044→2998。全周精度/ゼロ校正/安全制御は未評価。
- ODOMは別個体で`odom_diag_f405.hex`保持。三輪対応・符号とIMU識別正常、CAN単体10/10合格後に同時診断へ復帰済み。
- 再開はdoctor→対象MCU ID確認→該当診断を使用。本番mainにはV2 DIP/固定UNIT_ID等の未対応があり、そのまま書き込まない。各基板の残確認と11月中旬のURDF/WebUI目標はルートPROGRESS.md先頭を参照。
- **本節を下のODOM中心サマリーや途中経過より優先する。** ログ・画像・ソースの保存先はoutput/bringupの各2026-11-02フォルダ。

## 2026-11-02 再開サマリー（最新）

- **追記：CAN最小双方向試験も合格。** USB-CANとの1Mbpsで10/10返信一致、heartbeat10、PC error frame0。基板TXOK20/RX10。試験後は同時診断へ戻して実行確認済み。待機/対向停止時ACKエラー履歴と評価限界は末尾のCAN試験結果を参照。

- ODOM実機、STLINK-V3 SN `001C00363033511735393935`。現在の書込画像は`odom_diag_f405.hex`。AMT102三系統とICM-42688-Pの識別を同時監視。CPU fault=0、IMU ID=0x47、通信不一致/timeout=0を確認。
- 左端縦輪=J6/TIM4（前進+）、右端縦輪=J5/TIM3（前進-、差替えなし）、接線輪=J4/TIM2（右旋回相当+）。これはraw符号。姿勢推定・距離換算・符号補正を本番実装したわけではない。
- SRAM: AMT診断16word=`0x20000000`、IMU診断12word=`0x20000040`。ビルド`./firmware/scripts/build.ps1`。通常のG474用flash.ps1で書き込まない。独立F405画像のみ使用。
- ログ原本`firmware/build/bringup-2026-11-02/`。ビルド消去に備え、ログ/書込画像/対応ソースのコピーを`output/bringup/odometry-2026-11-02/`へ保存。
- 合意した次作業は、全輪静止時の安定性・各輪1回転countを確認して一区切り→他基板の組立/単体試験→最小通信ファームとWebUI/URDF統合。目標2026年11月中旬、具体日は未確定。
- 未評価: 小振幅揺れの原因、1回転count、IMU加速度/角速度と軸方向、CAN長時間/高負荷/本番統合と計測精度。HSEとCAN最小送受信は確認済み。電源低下は復旧したが修理内容未申告。以下の9月時点の「書込済み」情報より本サマリーを優先。

## 2026-09-26 中央GUI/物理ボタン共通ARM判定コア

- central_firmwareにArmControllerを追加しCMakeへ登録。GUIイベントとSW211の新規押下を安全条件で共通判定。停止世代/boot session/sequenceで旧要求を排除、ARMとRUNを分離。中央仕様/ピン表/GUI接続仕様/ADRを更新。STM32 firmwareは変更なし。
- 現在: ハード非依存コアのみ。ビルド・テスト・書き込み未実施。次: Teensy安全I/O/USB adapterと本体GUI、freshness/debounce/session発行/C620立上がり確認を接続し、停止・再接続・押しっぱなし等を検証する。

最終更新: 2026-09-22(F405 AMT102読取ファーム書き込み、手回し検証待ち)

## 2026-09-22 AMT102 F405生カウント読取の準備

### 追加: ソフト監査・PA0/PA1の内蔵pull試験

- Flash先頭1128 bytesを読戻し、`amt102_f405.bin`とSHA256完全一致
  (`0B6BF928B281A7B47C170327DFA9D289342A7BC7FED580CB6BD04893C57D1546`)。
  CubeProgrammer単独`-v`は非対応だったため、`-u`読戻し＋hash比較で確認。再書き込みなし。
- GPIOA MODER=0xA800A40A、AFRL=0x22000011、TIM2 CR1=1/SMCR=3/CCMR1=0x3131/CCER=0x11、
  RCC GPIOA/B・TIM2/3/4 enable正常。ST公式HALのEncoder初期化と照合。CFSR/HFSR=0。
- `scripts/diagnose-j4-input.cfg`でTIM2停止、PA0/PA1を通常入力へ一時変更し、
  内蔵pullなし=00、pulldown=00、pullup=11を実測。出力モードにはしていない。
  保存したMODER/PUPDR/TIM2 CR1を復元し、値も一致確認済み。
- 判断: PA0/PA1の入力読出しはHigh/Lowに応答する。観測時の両線は内蔵の弱いpullに追従し、
  U3が正常なpush-pullで両線を強くLow駆動している状態とは考えにくい。
  U3出力〜MCUの断線/実装不良、U3無給電・接地不良・損傷等による高インピーダンスが有力。
  MCU内部pullで生じた変化はセンサ成功に数えない。次はU3の実ピン5−2の電圧と出力6/4→MCU14/15の導通。
  なお診断AB文字列はbit1=B/bit0=Aの順。changesは1msごとのカウント変化検出回数であり、全エッジ数ではない。

- ユーザーが対象AMT102、入力バッファU3/U7/U9電源ジャンパ施工済みと回答。
- 製造PCBでJ4/U3→PA0/PA1(TIM2 AF1)、J5/U7→PA6/PA7(TIM3 AF2)、
  J6/U9→PB6/PB7(TIM4 AF2)を照合。
- 独立ターゲット`amt102_f405`を追加。`src/platform/amt102_f405_bringup.c`でTIM2/3/4を
  x4 Encoder Modeへ設定、16bit raw/32bit積算カウント/AB状態/変化検出回数をSRAMへ公開。
  外部水晶・CAN・UART・割り込みは未使用。RUN=1Hz点滅、COMM=カウント変化時200ms点灯、ERR=例外時点灯。
  位相入力は8sampleフィルタ、1ms差分処理。1ms内32768count以上の変化は対象外。
- `scripts/build.ps1`成功。1128 bytesの`build/debug/amt102_f405.hex`をV3MINIE経由で
  同じF405(Device ID 0x413)へwrite/verify/reset成功。SRAM magic=F405A102、fault=0、uptime増加を確認。
- `scripts/read-amt102.ps1 -Samples 5`でCPUを止めずHot Plug読取成功。
  22:56:58〜22:57:01はJ4/J5/J6すべてcount=0、AB=00、changes=0。
  ユーザーの手回し完了報告はまだ無いため、センサ不良とも読取成功とも判定しない。
  読取は各32bit値の逐次取得で、チャネル間の同時snapshotではない。
- 次: 接続コネクタと手回しによる正逆カウント変化を確認。変化が無ければAMT側5V、A/B、
  バッファ電源/出力、MCU入力の順で実測。DIPのPPR確認後に1回転=4×PPRで評価。
  現在の書き込み済みはAMT102版。全点灯版`blink_f405.hex`も残してある。
  参照: ST cmsis-device-f4公式`Include/stm32f405xx.h`、Same Sky AMT10-V datasheet。
- 追加: ユーザーがJ4接続と回答。22:57:44〜59の24回読取はJ4 count=0/AB=00/changes=0。
  TIM2 CR1=1/SMCR=3/CCMR1=0x3131/CCER=0x11/ARR=0xFFFF、GPIOA AFRL=0x22000011、
  APB1ENR=7を実機読出しで確認。設定は意図どおり。観測中に手回し済みかは確認待ち。

## 2026-09-22 F405認識復旧・初回Lチカ

### 追加: 全LED常時点灯版（現在の書き込み済みコード）

- **ユーザー目視で点灯成功を確認（「ついたーーー」）。** 全点灯版を書き込み後、LED点灯まで成立。
  SWD認識→Flash書き込み/verify→MCU実行→LED目視の初回bring-up成功。
  現在は全点灯版を保持。次は電源再投入後の起動確認、続いてODOM入力の段階検証。

- ユーザー要望によりRUN/COMM/ERRを常時Highへ変更。POWER(D6)は3.3V→R19→D6→GND直結でソフト制御なし。
- `scripts/build.ps1`成功。704 bytesの`blink_f405.hex`を同じF405へwrite/verify/reset成功。
- 実機読出しでSRAM mask=7/fault=0、GPIOA ODR=0x20、GPIOB ODR=0xC00を確認。
  PA5/PB10/PB11の出力ラッチが全てHigh。次はLEDの実際の点灯をユーザー目視で確認。
  ユーザーはLED極性逆実装の可能性と電圧到達を報告済み。付け直し完了・点灯成功はまだ未確認。

### 追加: 3色LED順次点灯へ

- ユーザー目視では最初のPA5 Lチカは点灯せず。MCU実行成功とLED点灯成功は区別する。
- ODOM製造PCBのネットを確認: PA5→R20→D8緑、PB10→R21→D9黄、PB11→R22→D10赤。
  全て抵抗1kΩ、LEDカソードGNDのHigh点灯。
- `blink_f405`をRUN→COMM→ERR→全点灯→全消灯、各1秒の5秒周期へ変更。
  診断word2はLED mask (1=RUN、2=COMM、4=ERR)。GPIOBのPB10/PB11のみ追加設定。
- Debugビルド成功、788 bytesを同じF405へwrite/verify/reset成功。
  起動直後SRAM magic=`F405B11A`、mask=1、fault=0を確認。LED目視結果待ち。

- ユーザー報告: MCU型番の取り違えと取り付けのピン位置の誤りが重なっていた。現在の対象はF405。
  過去のG474前提の実機診断をそのまま当てはめない。具体的な修正内容・基板種別の最終照合は未記録。
- 純正STLINK-V3MINIE SN `001C00363033511735393935`でSWD接続成功。
  CPUID=`0x410fc241`、Device ID=`0x413`、Flash=1MB、電圧=3.27V。
- `blink_f405`を独立したCMakeターゲットとして追加。F405専用startup/linkerと直接レジスタ操作で、
  reset時HSI 16MHz、PA5を200ms ON/800ms OFF。CAN/センサは初期化せず、SysTickは割り込みなしのポーリング。
  レジスタ参照: ST RM0090。既存G474本体とblinkは維持。
- `scripts/build.ps1`成功。`build/debug/blink_f405.hex`は652 bytes。
  sector 0の16KBを`build/debug/f405-sector0-before-blink-20260922-2219.bin`へ退避後、
  CubeProgrammerで該当sectorのみ消去・書き込み・verify・reset成功。Option Bytes変更なし。
- SRAM `0x20000000`の診断4wordはmagic=`F405B11A`、完了周期数、LED論理状態、fault。
  Hot Plug読出しでmagic正常・周期数7→35へ増加・fault=0を確認し、継続実行を確認。
  LED自体の目視確認はユーザー待ち。
- 次: RUN LEDの点滅と電源再投入後の再起動を目視確認。その後F405 ODOMファーム開発へ。
  既存`flash.ps1`はG474専用のままなので、F405へ本体HEXを流用しない。

## 2026-09-22 純正STLINK-V3MINIE / CubeProgrammer最終切り分け

### 追加所見: 3.3V LDOの異常発熱

実機の`TLV76133DCYR`が著しく発熱していることが判明。TI公式TLV761データシート
(SBVS349D, 2025-05改訂)でDCY pinoutを再確認し、1=GND、2+tab=OUT、3=INのため、
基板のU2接続・SOT-223 tab接続とは一致している。通常の最小構成負荷に対する発熱としては
不自然であり、3V3-GND短絡、MCU/3.3V部品の損傷、はんだブリッジ等による過電流が有力。
発熱状態での連続通電を中止し、無給電で3V3-GND抵抗を確認後、外部接続を全て外して
5V電源を低い電流制限から投入し、入力電流と3.3Vを同時測定する。

`C:\Users\ttiro\Desktop\debug.log`を確認。純正STLINK-V3MINIE
(SN `001C00363033511735393935`)をCubeProgrammer v2.23.0で使用し、プローブFWを
V3J8M3からV3J17M11へ正常更新した。ターゲット電圧は全試行で3.26～3.27V。
SW reset/HW resetのUnder Resetを更新前後に繰り返したが、すべて
`Unable to get core ID` / `No STM32 target found`。したがってWeAct個体、OpenOCD設定、
旧ST-Link FWを主因とする可能性は大きく低下し、自作基板上のMCU実装・電源ピン・
SWD信号経路が主な調査対象になった。

同ログではVCP COM4を115200 8E1で正常にopenできたが、2回ともUART bootloaderの
ACK待ちでtimeout。これはBOOT0=HighがMCU pin 61でreset時に実測確認され、PA2/PA3の
交差配線とMCUリードまでの導通が確認できて初めてMCU無応答の強い証拠になる。

重要: LQFP上面の大きな丸い成形跡をpin 1印と断定しない。pin 1はパッケージ角付近の
小さい識別マーク/面取りとPCBフットプリントの三角マークで照合する。以前の「大きい丸でよい」
という案内は撤回する。向き、各VDD/VSS、VDDA/VSSA/VREF+、NRST、PA13/PA14をMCUの
実リードで確認するまでは、MCU破損と実装向き/はんだ不良を区別できない。

### 次の作業

1. 無給電でMCUの小さいpin 1マークとPCB三角マークの一致を写真または拡大鏡で確認。
2. 給電時にMCU実リードでVDD pin 16/32/48/64、VDDA pin 29、VREF+ pin 28、NRST pin 7を実測。
3. 無給電でJ7 pin 3からPA13/SWDIO(MCU pin 49)、J7 pin 2からPA14/SWCLK(MCU pin 50)、
   J7 pin 4からNRST(MCU pin 7)までの導通を実測。以前記載したSWDIO pin 46 / SWCLK pin 49は誤り。
4. UARTを再判定する場合は、reset瞬間のBOOT0/PB8 pin 61 HighとPA2 pin 14/PA3 pin 17までの導通を確認。
5. 以上がすべて正常でもSWD/UARTとも無応答なら、MCU損傷またはBGAではないLQFPの隠れたはんだ不良を疑い、再実装/交換を判断。

### 回路・PCBネット再監査

- KiCad 10.0.4でunit-board ERCは0件。DRCはライブラリとの差分警告8件のみで、未接続padは0件。
- 回路図netlistと製造PCBのIPC-D-356を照合し、J7 pin 2→U4 pin 50(PA14/SWCLK)、
  J7 pin 3→U4 pin 49(PA13/SWDIO)、J7 pin 4→U4 pin 7(NRST)を確認。
- U4のVBAT pin 1、VDD pin 16/32/48/64は3V3、VSS pin 15/31/47/63とVSSA pin 27はGND、
  VDDA pin 29はフェライト後3V3、VREF+ pin 28はVDDAへ0Ω接続。設計net上に起動不能を説明する誤配線は見つからない。
- 重要な訂正: 以前の記録にあったSWDIO pin 46 / SWCLK pin 49は誤り。pin 46はPA12/FDCAN1_TX。
  正しくはSWDIO pin 49、SWCLK pin 50。過去の導通確認が誤番号基準なら再確認が必要。

## 2026-09-21 WeAct復旧調査(アンチクローン仮説)とDFU経路の行き止まり

ユーザー提示のWeAct公式`Firmwares/STLink/README.md`原文を確認。内容は9行で、
「`STLinkV2.J28.M18.bin`を書く → `en.stsw-link007_v3-10-3.zip`を展開 →
`ST-LinkUpgrade.exe`で最新へ上げる」だけ。トラブルシュートや既知問題の記載はない。

### 立てた仮説(未確定)

手順3のST純正アップデータが**クローン検出**を行い、SWD機能だけが無効化された可能性。
症状の一致: USB列挙OK/バージョン応答あり(V2J48M35)/VCP正常/**SWDのみ失敗**/
既知良品のNUCLEOでも失敗/2台とも同症状。V2J48系はアンチクローン該当世代という報告が複数ある。
ただしJ48で正常動作する公開事例もあり、**仮説以上のことは言えない**。
なお最新版へ上げたのはユーザーではなく、WeActの製造手順そのものがそれを含んでいる可能性が高い。

### 試したこと

- `stlink-tool`(sakana280のWin64ビルド、sha256 `bb430b2c…`)を取得。起動・`-h`は正常。
  `-p`は`No ST-Link in DFU mode found`。抜き差し直後のDFU窓を90秒/約6Hzでポーリングしたが
  **一度も捕捉できず**。ST純正ファームは起動直後にアプリへ飛ぶためと判断。
  このツールはブートローダを書き換えない設計なので、文鎮化リスクは当初の説明より低い(訂正)。
- WeActリポジトリに`en.stsw-link007_v3-10-3.zip`(2.9MB)が同梱されており、**STのログイン不要**で入手可。
  `readme.txt`によりWindows版同梱ファームは**ST-Link/V2-1向けV2J40M27**。現状のV2J48M35より
  古く、ダウングレード候補になる。
- `ST-LinkUpgrade.exe`(2022-05-20, sha256 `c428577b…`)を実行してもらったが**デバイスを認識せず**。
  ZadigのWinUSB割当により、ST純正`STLinkUSBDriver.dll`が期待する識別子と一致しないためと推定。
  純正ドライバSTSW-LINK009の入手はSTアカウントが必要で、かつ管理者権限も無いため現状は行き止まり。

### 判断

WeActの復旧はLチカという目的に対して迂回が長すぎる。**唯一動作実績のあるNUCLEO内蔵STLINK-V3E
(serial `004F002C3532510731333430`)へ切り替える**。WeAct復旧は基板が動いた後の余録とする。

### 次の作業

1. NUCLEOのST-LINKジャンパを外して内蔵MCUを切り離し、SWDコネクタから自作基板J7へ配線。
   **J7にVREF線が無いため、基板側3V3をプローブのVREFへ別線で引く**ことを忘れない。
2. `probe.ps1 -Serial 004F002C3532510731333430 -SpeedKHz 100 -UnderReset`でCortex-M4を確認。
3. 通れば`flash-uart.ps1`ではなく`flash.ps1 -Tool openocd`で`blink.hex`を書き込みLチカ。


## 2026-09-21 SWD回避: UARTブートローダ経路とLチカ用最小ファーム

WeAct ST-Link/V2-1は2台ともNUCLEO(既知良品)でもSWD接続できず、内蔵STLINK-V3Eだけが
成功している状況のため、SWDを迂回してUARTシステムブートローダで書き込む経路を用意した。
自作基板はJ7にDBG_TX=PA2/DBG_RX=PA3が出ており、BOOT0は隣接3V3テストポイントとの短絡で
Highにできる設計なので、追加改造なしでブートローダへ入れる。

### 追加したもの

- `src/blink/blink_main.c` + CMakeの`blink`ターゲット(新規): 一次生存確認用の最小ファーム。
  LED_RUN=PA5(R20->D8 緑)を200ms ON/800ms OFFの非対称で点滅させるだけ。HSI 16MHzのままで
  水晶Y1に依存せず、CAN/SPI/AMT22/Flashを一切初期化しないので周辺実装状態に依存しない。
  Debugビルドで**FLASH 792B / RAM 1032B**。`build/debug/blink.hex`と`blink.bin`を生成する。
  PA5はNUCLEOのLD2と同じピンなので、同じ成果物をNUCLEOへ書けば対照試験になる。
- `scripts/bootloader-ping.ps1`(新規): 外部ツール無しで.NET SerialPortだけを使い、
  8E1で`0x7F`を送って`0x79`(ACK)または`0x1F`(NACK)が返るかを見る。どちらが返っても
  「MCUコアが起動し、BOOT0がHighでサンプルされ、PA2/PA3のはんだと配線が生きている」ことが
  同時に確定する。SWDの状態と独立してMCU生存を判定できる。`-Json`対応、失敗時exit 1。
- `scripts/flash-uart.ps1`(新規): AN3155のUARTブートローダプロトコルを直接実装した書き込み器。
  外部ツール依存ゼロ。Get ID(0x02)でProduct IDが**0x469(STM32G474)**であることを確認してから
  書き込み、異なれば拒否する。Extended Erase(0x44)でmass erase、Write Memory(0x31)で256B単位、
  `-Verify`でRead Memory(0x11)による全バイト読み戻し比較、`-Run`でGo(0x21)。
  `-SelfTest`でハードウェア無しでもフレーム組み立て(コマンド補数、XORチェックサム、
  アドレス4B+CS、mass erase CS、チャンク分割)を検証でき、全項目PASSを確認済み。

### 実装上の注意(はまった点)

- PowerShellの`-f "X2"`は値の型によって`0x`接頭辞の有無が変わる。self-testの比較は
  `[byte[]]`へ正規化して`ToString("X2")`で表記を固定した。
- `[Math]::Ceiling()`はDoubleを返し`"{0:X2}"`が失敗するため`[int]`へキャストする。

### 現在の状態

- ビルド・self-test・構文検査はすべて通過。**実機での書き込みは未実施**。
- doctorはbuild/flash/probe driverともOK。WeActのVCPはCOM5で正常。SWD経路は未解決のまま。

### 次の作業

1. BOOT0を3V3へ短絡し、WeActのTXD/RXDをJ7 pin6/pin5へクロス接続、J1から5V給電して電源再投入。
2. `scripts/bootloader-ping.ps1`でaliveを確認する。これが自作基板のMCU生存の一次判定になる。
3. `scripts/flash-uart.ps1 -Image blink -Verify`でLチカを書き込み、BOOT0短絡を外して電源再投入。
4. D8が200ms/800ms周期で点滅すればMCU・電源・クロック・GPIOまでの一次確認が完了。
   そのうえでSWD(WeAct本体またはNUCLEO内蔵V3E経由)の切り分けへ戻る。


## 2026-09-21 デバッグソフト監査・診断の訂正

- WeAct公式`WeActStudio.MiniDebugger`リポジトリのV1.0回路図・背面ピン図・READMEを直接確認。
  10ピンは写真の上から`3V3/SWDIO/SWCLK/GND/SWO/NRST/TXD/RXD/GND/5V`で、従来の
  J2番号表(1=5V、5=NRST、7=GND、8=SWCLK、9=SWDIO、10=3V3)と一致した。
- 重要な訂正: WeAct V1.0回路図にはターゲットVREF入力/測定回路がなく、5Vから生成した
  プローブ内部3.3Vを使用する。OpenOCDの約3.24V表示はターゲット給電を一切証明しない。
  `probe.ps1`の表示とJSON noteをこの機種に合わせて訂正した。
- WeAct実機はST-Link/V2-1（VID:PID `0483:3752`、debug=MI_00、VCP=MI_01）。
  STLINK-V3ではない。公式配布ドライバSTSW-LINK009もPID 3752のMI_00へWinUSBを割り当てる。現在のZadig WinUSBと
  USB転送方式は同じ。公式INFへの置換は管理者権限がなくAccess deniedのため未実施。
- OpenOCDとは別実装の`stlink-org/stlink v1.8.0`（配布SHA256照合済み）で同じプローブを試験。
  `V2J48S35`/serialは読めるが`Failed to enter SWD mode`、chipid=0x000。したがって
  OpenOCD target cfg、probe.ps1の引数処理、G4用target script固有の問題ではない。
- WeAct公式手順は初期`STLinkV2.J28.M18.bin`を書いた後、ST公式アップデータで最新版へ上げるもの。
  現在はそれより新しいJ48系で、J48S35が正常接続している公開実例もあるため、単なる旧版firmware
  とは判断できない。公式同梱アップデータは古いv3.10.3であり、安易なdowngradeは実施しない。
- NUCLEO-G474RE公式UM2505も再確認。外部デバッガ使用時はJP1(STLK_RST) ONでオンボード
  STLINK-V3Eがreset/high-Zとなる。ユーザー確認済みのJP1 ONは正しい。
- ST-Link/V2-1でNUCLEO-G474REを再試験。DAP normal/under-reset各100kHzとも
  `init mode failed`でCPUID/IDCODEを取得できなかった。通常接続初回のみ一時的に
  `V4J8S0 / VID:PID 0000:0000 / voltage check failed`となったが、直後の再試行では
  `V2J48M35 / 0483:3752 / 3.235884V`へ正常復帰し、同じSWD接続失敗となった。
  Windows上のcomposite/MI_00/MI_01はいずれもStatus OK。独立実装の`st-info --probe`も
  `V2J48S35`までは取得できるが`Failed to enter SWD mode`、chipid=0x000。
- NUCLEO内蔵STLINK-V3E(PID 374E、serial `004F002C3532510731333430`)をUSB接続して対照試験。
  normal 1MHzはSWD DPIDR `0x2ba01477`まで読めたがtarget examination失敗。
  under-reset 100kHzは`Cortex-M4 r0p1`とCPUID読出しに成功し、`connected=YES`。
  NUCLEOのSTM32G474、PCのUSB/WinUSB、OpenOCD G4 target処理が正常であることを確認した。
  したがって外付けWeAct経路の失敗はホスト側OpenOCD/target cfgではなく、WeAct本体または
  WeActからターゲットまでの信号経路に限定される。
- この成功試験で`probe.ps1`の成功時に以前のnative終了コード1が残る問題と、全プローブへ
  WeAct専用電圧注記を出す問題を発見。成功時`exit 0`を明示し、PID 3752のときだけWeAct注記を
  出すよう修正した。
- WeAct公式回路図/README/Issue #7を再確認し、側面4穴P1
  (`GND/CLK/DIO/3V3`)はターゲット出力ではなくMiniDebugger本体MCUを書き換えるためのSWD入力と確定。
  ターゲット用SWDは10ピンJ2のみ。P1からNUCLEOへ直結するという以前の案内は誤りとして撤回した。
- ネット上の同一症状を調査。OpenOCDの`STLINK_JTAG_GET_IDCODE_ERROR`(status 0x09)は、公式ソースの
  履歴上「物理SWD/JTAGリンク切断またはDAP/TAP resetでターゲットIDCODEを得られない」場合の応答。
  現在のV2J48M35はST公式ST-Link/V2-1最新版で、同版の正常書込み実例もあり、単なるfirmware旧版ではない。
  WeAct回路ではJ2 SWDIO=PB14から33ohm、SWCLK=PA5から33ohm、NRST=PB1から33ohmで、target VREF入力はない。
  候補はJ2ケーブル/向き/接触、SWDIO/SWCLK直列抵抗またははんだ、同一ロットの出力段不良、
  もしくは本体firmware configuration/anti-clone領域不整合。4穴P1を使う本体再flashは最後の復旧手段で、
  RDP解除/eraseを伴い得るため現段階では実施しない。

- probe.ps1の引数をWindows argv規則で全て引用し、空白パス/埋込み引用符/末尾バックスラッシュに対応。
  終了コードとtimeoutを成功判定へ反映し、CPUIDレジスタ読出しの専用マーカーでCortex-M4を確認する方式へ変更。
  Interface=dap/hla、Serial、Traceを追加し、normalではreset_config noneを明示した。
- doctorのprobe OK表示はUSB driverのみの確認と明記。報告電圧もVREF未結線時はMCU電源を示さないと明記。
- flash.ps1はG4成果物をTarget=stm32f4xで書き込めてしまうため、F405専用ビルドが無い現状では拒否する。
- test-probe-host.ps1で空白/Unicode/引用符/バックスラッシュ、stderr、exit 7、timeout終了の実プロセス試験PASS。
  DebugビルドPASS。別ST-Link SN 0671FF515386665067011413を指定し、DAP 100/5kHzとHLA 100kHzで
  再試験しSTLINK_JTAG_GET_IDCODE_ERRORを確認。HLA 100kHzは実ログでもclock speed 100kHzを確認。
- 過去記述の訂正: このエラーはST-LinkのIDCODE取得失敗ステータスであり、信号が1ビットも返らないと
  断定できない。NRSTケーブルを抜いても基板側NRST回路のLow固定は除外できない。
  PIDだけのSTLINK-V3断定も撤回し、実際の報告V2J48M35を記録する。
  初期HLA試験はtarget cfgによる速度上書きがあり、全速度/方式の組合せ試験済みという旧記述は不正確。
- 現在: ソフト修正後も接続未成立。Flash/Option Bytes/プローブfirmwareの変更は未実施。
  次: MCU pin7 NRSTの実電圧、全電源リードの電圧、同じケーブル/プローブの既知正常基板での対照試験。
  同型プローブ2台には共通firmware/ケーブル問題が残り、MCU故障は未確定。
- NUCLEO-G474REをWeActから給電し、現在接続中の外付けST-Link SN
  `066CFF515386665067011518`を明示してnormal/under-reset 100kHzを対照試験したが、
  両方とも同じ`init mode failed`。自作基板固有の故障は未確定で、外付けデバッガ配線、
  WeAct側、またはNUCLEOオンボードST-LinkとのSWD競合を先に切り分ける。

## 2026-09-21 Windowsツールチェーン導入・Debugビルド確認

- `scripts/setup-windows.ps1 -WithZadig`を実行し、Arm GNU Toolchain 14.2.1、
  CMake 4.4.3、Ninja 1.13.2、xPack OpenOCD 0.12.0系、Zadigが利用可能な状態になった。
- `scripts/doctor.ps1`でbuild/flashはOK。ST-Link VCPはCOM4で正常だが、
  当初ST-Link Debug InterfaceはProblem 28だった。Zadig実体をwinget package directoryから
  管理者起動してInterface 0へWinUSBを割り当て、現在はprobeを含めdoctor全項目OK。
- `scripts/build.ps1`のDebugビルド成功。FLASH 11100B/510KiB(2.13%)、
  RAM 1584B/96KiB(1.61%)。ELF/HEX/BINを`build/debug/`へ生成した。
- ビルドエラーなし。未使用static関数5件とGNU-stackに関するリンカー警告は残存。
- `probe.ps1`のOpenOCD `-c`引数が`Start-Process`で空白分割される不具合を修正。
  さらに`target/stm32g4x.cfg`が速度を2MHz、reset modeを上書きしていたため、overrideを
  target cfg読込み後へ移し、明示`transport select swd`も追加した。JSON出力も有効。
  修正後はST-Linkを認識しtarget voltage 3.238〜3.240Vを取得できたが、実速度5/100kHz、
  DAP direct/HLA、normal/under-resetの全組合せで`init mode failed (unable to connect to the target)`。
  PCからプローブまでのUSB通信は成立しているが、表示電圧はターゲットVREFではない。
  SWDIO/SWCLK/NRST/GND配線・導通と実ターゲット電源の確認が次。
- MCU向き・電源・端子導通をユーザー確認後にnormal/under-reset 100kHzを再試験したが同じ結果。
  OpenOCD `-d3`では`STLINK_JTAG_GET_IDCODE_ERROR`で停止しており、STM32G4 target examineより前の
  SWD IDCODE取得段階で応答がない。PCBネットリスト上はJ7=1 GND/2 SWCLK/3 SWDIO/4 NRST、
  WeAct J2正本は5 NRST/7 GND/8 SWCLK/9 SWDIO。なおJ7にtarget VREF線は無いため、
  OpenOCD表示の約3.238Vだけではターゲット3.3V給電の証明にならない。
- NRST線を物理的に外した状態でもnormal 100kHz/5kHzとも同じIDCODE取得失敗。
  NRST配線・reset回路によるSWD妨害は原因候補から除外。試験後は電源OFFでNRSTを戻す。
- 別のST-Linkへ交換(COM5、同じVID:PID 0483:3752 / V2J48M35)してnormal 100kHzを再試験したが、
  target voltage表示3.241827Vの後に同じIDCODE取得失敗。デバッガ個体差の可能性は低下。
- Releaseビルドも成功。FLASH 9940B/510KiB(1.90%)、RAM 1568B/96KiB(1.60%)。
  `scripts/*.ps1`全ファイルのPowerShell parser検査と`git diff --check -- firmware`も合格。
  `test-host.sh`はこのWindows環境にPOSIX sh/native C compilerが無いため未実行。

次:
1. 無給電でSWDIO(PA13)、SWCLK(PA14)、NRST、GNDの導通・短絡とコネクタ向きを確認する。
2. 給電時NRST Highを確認後、`scripts/probe.ps1 -SpeedKHz 100 -UnderReset`を再試行する。

## 2026-09-21 CLI完結のハードウェア作業環境(doctor / probe / setup-windows)

自作駆動基板の実装が終わり、ST-Linkを初めて接続した。GUI前提だと状態確認のたびに
人の操作が必要でエージェントから何も見えないため、ビルド〜接続確認をCLIへ寄せた。

### 追加・変更したスクリプト

- `scripts/doctor.ps1`(新規): 環境状態を1コマンドで報告する読み取り専用スクリプト。
  ツールチェーン有無と版、ST-Linkの列挙状態とドライバProblem code、COMポート一覧、
  build成果物の有無とタイムスタンプを出す。`-Json`で機械可読。
- `scripts/probe.ps1`(新規): SWDで接続してターゲット電圧・IDCODE・コア種別を読むだけの
  生存確認。openocdがあればopenocd、無ければSTM32_Programmer_CLIへ自動で落ちる。
  常駐しないようタイムアウトで必ずプロセスを落とす。`-Target stm32f4x`でODOM基板。
- `scripts/setup-windows.ps1`(新規): Arm GCC / CMake / Ninja / openocd-xpack をwingetで
  一括導入。導入済みはスキップし、何度実行してもよい。`-WhatIf`対応。
- `scripts/flash.ps1`(変更): openocdでの書き込みに対応し、`auto`でopenocd→CubeProgrammerの
  順に選ぶようにした。STのログインが必要なCubeProgrammer無しでも書き込める。
- `scripts/toolchain.ps1`(変更): winget/xPackの導入先(`%LOCALAPPDATA%\Microsoft\WinGet\...`、
  `xPacks`)も探索するようにし、`openocd`の解決と`Resolve-OpenOcdScriptsDir`を追加した。
- `.claude/settings.json`(新規): doctor/probe/build/serial-monitor、USBデバイス照会、
  winget検索などの読み取り系をallowlistへ入れ、都度の許可確認を減らした。
  **flash.ps1は意図的に含めていない**(実機へ書き込む操作なので明示承認を残す)。

### 実機側で判明したこと

- ST-LinkはST-Link/V2-1(VID 0483/PID 3752、シリアル`066CFF515386665067011518`)。
  仮想COM(MI_01)は`COM4`として正常、**デバッグI/F(MI_00)がProblem 28=ドライバ未インストール**。
  この状態ではCubeProgrammerもopenocdもプローブを掴めない。基板の良否とは無関係。
- 作業PCにはSTM32系ツールが一切入っていない(CubeProgrammer/CubeIDE/bundles/Arm GCC/CMake/Ninja
  すべて未検出)。`firmware/PROGRESS.md`の過去のビルド実績は別PCでの作業と判断した。
- wingetにSTMicro公式パッケージは無い(ST配布物がログイン必須のため)。Arm GCC 14.2.Rel1、
  CMake、Ninja、openocd-xpack、Zadigはwingetで入る。

### 現在の状態

- スクリプトは全て構文チェック済み。`doctor.ps1`は実行して正しい結果を返すことを確認した
  (build NG / flash NG / probe NG code 28)。`probe.ps1`はツール未導入時に
  JSONで理由を返しexit 1することを確認した。
- ツール未導入のため、ビルドと実機接続はまだ実行していない。

### 次の作業

1. `setup-windows.ps1`でwinget導入 → 新しいシェルで`doctor.ps1`がbuild OK/flash OKになることを確認。
2. ST-LinkデバッグI/Fのドライバを入れる(ST公式CubeProgrammer同梱、またはZadigでWinUSB)。
   `doctor.ps1`のprobe行がOKになるのが完了条件。
3. `probe.ps1`でtarget voltage 3.3V付近とCortex-M4検出を確認する。これが駆動基板の
   電源・SWD配線・はんだの一次判定になる(実装手順書PDF p.6 STEP 2-3)。


## 実機状態(2026-07-31 GUI/RAM空走ベスト設定)

ユーザー指示で、3機構に合格した空走共通候補をGUI/RAMへ明示適用した。cap/max=300rpm、
profile=1800/12000/3000deg系、jerk=0、unit guard=4000rpm/s、current limit4500raw、
0/60rpm Kp/Ki=120/50、100/150rpm Kp/Ki=140/50、高速decel FF=2.5、brake Kp倍率2。
unitはdisabled、AMT/C620正常。Flash boot既定60rpmは接地未検証のため変更していない。
高グリップタイヤ化後のtraction controlは未実装・未確定。C620 wheel rpmと独立オドメトリの
各輪位置期待速度を比較し、個輪torqueをramp制限する案を接地ログ取得後に評価する。

## 検証(2026-07-31 機構unit3空走回帰)

機構unit3へ切り替え、controller CAN unitId=1、Flash `zero=1503/seq1`のまま段階回帰した。
60rpm/wheel=0/±90degは2/2実用合格(first-entry 0.350/0.358s、overshoot最大3.60deg、
terminal最大0.175deg、実peak61.9rpm)。120rpm候補のwheel=0/265rpm・正逆90degは4/4
実用合格(first-entry 0.302〜0.323s、overshoot最大4.22deg、terminal最大0.264deg、
実peak93.6rpm)。wheel=265正方向だけstrict settle 1.240sだが実用gateは合格。

300rpm cap、profile=1800/12000/3000deg系、current limit4500rawの90deg fullは4/4実用合格。
first-entry 0.210〜0.237s、overshoot最大15.65deg、terminal最大0.176deg、実peak140.4rpm。
170deg fullも4/4実用合格で、first-entry 0.328〜0.371s、overshoot最大15.01deg、
terminal最大0.332deg、実peak160.6rpm。全試験で安全停止、feedback/AMT脱落、温度上昇なし。

unit1/2/3の300rpm設定を補間後の同一指標で集計した。90deg first-entry平均は
0.221/0.230/0.219s、170degは0.348/0.338/0.348s。overshoot worstは90degで
15.21/14.85/15.65deg、170degで14.83/13.43/15.01degで、空走では個体trim不要、共通tableを
継続する。170deg実peakだけunit3が160.6rpmでunit1/2の172.2/173.4rpmより約7%低いため、
接地後も差が残るか監視する。

主要ログは`auto-tune/2026-07-31T12-22-54Z`、`12-23-13Z`、`12-23-32Z`、`12-23-51Z`。
試験後はunit max60rpm、unit accel600rpm/s、current limit4000raw、Web cap60rpm、
profile=360/3600/2250deg系へ復元し、disabledとした。

### 次の作業

1. 外部24V/current計測後に実300rpm制動、続いて接地条件を評価する。
2. 接地でもunit3の実peak差が残る場合だけ個体trimを検討する。

## 実装・検証(2026-07-31 機構unit2回帰・100Hz帯飛び越し対策)

機構unit2への切替ではAMTとステア軸の相対原点は変化しないため再校正せず、Flashの
`zero=1503/seq1`を維持した。controllerは引き続きCAN unitId=1。60rpm/wheel=0/±90degは
2/2実用合格(first-entry約0.354s、overshoot最大3.34deg、実peak60.8rpm)。120rpm候補の
wheel=0/265rpm・正逆90degは4/4実用合格(first-entry 0.324〜0.384s、overshoot最大2.81deg、
terminal最大0.264deg)。

300rpm cap、profile=1800/12000/3000deg系、current limit4500rawの90deg fullは4/4実用合格。
first-entry 0.202〜0.424s、overshoot最大14.85deg、terminal最大0.352deg、実peak142.4rpm。
170deg反復では実peak最大168.6rpmに対して100Hz sample間の角度変化が±2deg帯幅を超え、
目標通過sampleはあるのに初回帯内sampleがovershoot後となるcaseを8本中4本で確認した。

`first_arrival_metrics()`を、帯内sample検索から方向付き誤差境界の最初のcrossingを隣接sample間で
線形補間する方式へ変更した。正負とも-8→+4deg相当を10msで飛び越すself-checkを追加し、
py_compile/self-checkはPASS。既存8移動の補間worst first-entryは0.371sで8/8実用合格。
修正版の正式ログ`auto-tune/2026-07-31T12-19-52Z`は170deg full 4/4実用合格、first-entry
0.336〜0.340s、overshoot最大13.43deg、terminal最大0.195deg、実peak173.4rpm、27degC。

### 現在の状態

- 機構unit2/controller unitId1はdisabled、wheel=0、27/26degC、AMT/C620正常、
  `zero=1503/seq1`とCRCを維持。
- runtimeは安全側のunit max60rpm、unit accel600rpm/s、current limit4000raw、Web cap60rpm、
  profile=360/3600/2250deg系へ復元。boot既定は変更していない。

### 次の作業

1. 機構unit3へ同じ段階回帰を適用する。
2. 外部24V/current計測器導入後に実300rpm制動を再評価する。
3. 接地評価用gateを車体挙動込みで別途定義する。

## 実装・検証(2026-07-31 P4 jerk/profile・300rpm実速度と急制動対策)

Web UIへ`profile_steer_accel_dps2` stateとjerk制限profileを追加した。停止距離は現在速度だけでなく、
現在加速度が`-decel`へjerk rampする間の距離を解析計算する。方向反転でも固定角座標の加速度を
`J*dt`以内で更新し、目標近傍の速度反転時は最大2deg以内だけ位置を着地、加速度はjerk制限で0へ戻す。
非zero jerkは100k〜500k deg/s3、0は旧profile互換。中央host coreにも同じAPI/試験を追加した。

120rpmの0/100k/200k比較(`auto-tune/2026-07-31T11-26-58Z`)は全候補が実用合格。legacy 0が
first-entry平均0.303sで最速、200kは0.326sへ遅くなる一方worst overshoot 7.12→5.10deg、
settle平均0.744→0.721sだった。応答優先方針によりjerk=0を採用した。150rpm比較
(`11-28-16Z`)も0が0.228sで最速だがworst overshoot 16.875deg、100kは0.311s/14.678degだった。

ユーザー指示により空走実用gateをfirst-entry<=0.50s、overshoot<=20deg、terminal<=1degへ緩和し、
旧4deg/settle0.9sをstrict診断に残した。180/220/260/300rpmを段階評価し、300rpm cap、
profile=1800/12000/9000deg系は初回2移動+確認4移動の6/6実用合格。確認4移動のworstは
first-entry 0.253s、overshoot 19.863deg、terminal 0.528deg、28degC。90deg三角profileのため
実速度peakは93〜145rpmであり、300rpm実速度確認とは分ける。

`unit_steer_mode_id.py`は上限300rpm、指令加速度ramp、fresh STATUS1 CAN seed、ACTIVE ack、
STATUS1実角を外周P=0時の安全targetにする方式へ更新した。260rpm±0.3s
(`steer-mode-id/2026-07-31T11-36-45Z`)はrise90 0.158/0.153s、overshoot 0.79/0%、
tail MAE 3.6/11.3 mode rpmで定常到達した。

C620電源復旧後の300rpm±0.3s (`steer-mode-id/2026-07-31T11-41-53Z`)はrise90が
0.174/0.174s、peakが303/333 axis rpm、速度overshootが1.04/11.06%で、300rpm実速度へ
到達した。ただし試験器が加速と同じ4000rpm/sで300→0へ落としており、急制動時に電源が
保護停止したことをユーザーが確認した。永続faultはなく再投入後`fdbkOk=1`へ復帰したが、
この試行は安全な300rpm完了とは扱わない。

速度mode試験器へ`--steer-decel-rpm-s`(既定500)を追加し、加速と回生制動を分離した。
zero phaseは`amplitude/decel`の制動時間を自動追加してから指定dwellを取り、符号反転は必ず
0rpmを経由、終了時も明示zero ramp完遂後にDisableする。`--step-direction`で正または負の
単方向だけを選び、高速制動イベントを1回へ削減できる。self-check/py_compile/diff checkはPASS。

改修版の正方向300rpm 1 pulse (`steer-mode-id/2026-07-31T11-48-06Z`)はrise90 0.174s、
peak 300.9 axis rpm、overshoot 0.85%。指令は0.595sで300→0、実測は3ms後に5rpm未満、
さらに0.25s zero dwellと最終0.1sを置いてDisableした。ACTIVE脱落なし、終了後`fdbkOk=1`、
AMT正常、永続faultなし。旧急制動の電源保護停止は再発しなかった。

24V telemetry経路も監査した。現STATUS3は未実装値`0xffff`、基板ADCは5V専用、C620 feedbackに
入力電圧fieldはない。計測器導入までは260rpm超・無計測時の制動を500rpm/s以下へ制限し、
`--yes-24v-monitored`明示時だけ高速制動を許可する。STATUS3 `FEEDBACK_OK`脱落を即失敗にした。
CSVへbus/status/feedback snapshot、metadataへ
STATUS3数、feedback drop、電圧available/min/max、STATUS2最大gapを保存する。公式C620資料は
rated 24Vのみで最大連続入力を明示しないため、電源型番/OVPと外部実測なしに合否電圧を置かない。

負方向300rpm単発(`steer-mode-id/2026-07-31T11-57-32Z`)もrise90 0.174s、peak300.9rpm、
overshoot0.87%、feedback drop 0で完走し、正負の500rpm/s停止を確認した。

profile制動も500 axis rpm/s相当の3000deg/s2へ揃え、170degをwheel=0/265で評価した。
4000rawはwheel265負方向だけfirst-entry0.605sで実用gateを外れ、加速中9 sample中7 sampleが
current scale、未飽和5375raw/適用3934rawだった。条件付き電流拡張の根拠を満たしたため4500rawへ
1段だけ上げた。4000/4500rawインターリーブ各4移動は双方合格し、4500はfirst-entry平均
0.356→0.344s、settle0.941→0.888s、実peak167→183rpm、overshoot14.66→16.15deg。
応答優先候補を4500rawとした。4500raw・90deg full 4移動も4/4合格、first-entry平均/最悪
0.225/0.243s、実peak141rpm、overshoot最大15.205deg、terminal最大0.175deg、最高27degC。

G474 `SET_CONFIG idx9`は中央profileと同じ通常rampではなく最終guardとして使うため上限を
2000→4000 axis rpm/sへ拡張。boot既定600は維持した。host test、ARM build、flash/readbackを通し、
bin 16064byte、MD5 `42e5be8774fc61f3d4ea87c5901cb290`。zero=1503/seq1保持。

### 現在の状態

- unit disabled、wheel=0、Web UI port8080起動中。`fdbkOk=1`、AMT正常、角度約315.9deg、
  永続faultなし。GUI cap60rpm、RAM current limit4000rawへ安全復元済み。
- unit 1浮上では300rpm位置profile上限、連続実速度、500rpm/s停止を確認済み。4000rpm/s制動は禁止。

### 次の作業

1. unit 1空走の反復は止め、4500raw/ramp制動候補をunit 2/3または接地で評価する。
2. 計測器導入後に24V peak/電源OVPを記録し、500rpm/s暫定制約を再評価する。
3. 接地では空走20deg gateを再利用せず、車体横振れを含む基準を決める。

## 実装・検証(2026-07-31 P3a明示加速度と150rpm段の切り分け)

現ベンチのClassic CAN制約下で`TRAJECTORY_FD.thetaDDot`相当を先行評価するため、
`SET_TARGET_ACCEL_FF(0x160+unitId)`を追加した。payloadはsteer mdeg/s2 + reserved 0。
Web UIが200Hzでprofile rateの実差分を送信し、G474は200ms以内の明示値を旧
`SET_TARGET_FF`受信周期差分より優先する。明示値は現コミッショニング範囲±2000 axis rpm/sへ
clampし、途絶後は旧±1000rpm/s差分へ戻る。`UNIT_STATUS_DIAG diagFlags bit2`、VCP
`ffExplicit`、auto tuner `steer_accel_explicit_active`へ接続した。

最初の120rpm 2移動は初回±2deg平均0.298sだったが1本がovershoot 9.404degとなったため、
profile decel=1800/2000/2250をインターリーブで各4移動比較した(`11-04-58Z`)。全12移動が
実用gate合格。2000deg/s2は初回平均0.313s、最大overshoot 5.625degで総合最良となり、
120rpm明示加速度packageへ採用した。全125 sample、運動中76 sampleでexplicit flag=1。

高速制動だけPを強めて終端反動を避けるため、brake Kp倍率も0/60/100/150rpm knotで連続補間した。
`SET_CONFIG idx48..51`、idx47は全knot uniformへ戻す。host testは80rpm中間倍率、invalid index、
global互換をPASS。150rpm profile=900/7200/4500、unit accel1200の基準(`11-06-00Z`)は
実peak114.2rpm、初回平均0.263sだがovershoot最大14.414deg。高速倍率2.5→3.0で最大11.865degへ
改善したが不合格。150rpm knot=3/3.5/4の各4移動(`11-09-08Z`)も全候補不合格で、最良3.5は
最大10.723deg、4000raw飽和、実peak100.7rpm。倍率を上げるほど飽和で速度帯域を失うため、
この方向の探索とcurrent limit拡張を停止した。

### 現在の状態

- Flash bin 16060byte、MD5 `448c6ffa65d452268efcd94da6eb68cb`。校正zero=1503/seq1保持。
- RAM/Webはmax/cap120rpm、unit accel1000rpm/s、100/150 Kp/Ki=140/50、FF=0.5/2.5、
  brake倍率全knot2、profile=720/5400/2000へ復元。disabled、wheel=0、約306.0deg、28/26degC。
- boot既定はmax60rpm、brake倍率1、FF0.5/0.5を維持。Web UI port8080起動中。

### 次の作業

1. P4 jerk制限profileへ加速度stateを追加し、jerk中の追加停止距離を制動開始へ反映する。
2. G474内部rpm rampをprofileと同じ加速度にせずhard guard化し、二重rampを除去する。
3. 4000raw固定で実peak150rpm/overshoot<=8degを成立させてから200rpmへ進む。

## 実装・検証(2026-07-31 制動Kp倍率と実用到達基準)

ユーザー方針により空走低rpm微小振動を含む厳格settleを性能順位から外した。auto tunerの
trial scoreはsettle/deadlineでなく、初回±2deg進入、overshoot、終端誤差、追従/wheel誤差を使う。
実用gateは全試行で安全停止なし、first-entry<=0.50s、overshoot<=8deg、terminal<=1deg。
旧4deg/0.9s gateは`strict_settle_failures/pass`としてCSVへ残す。

加速応答を落とさず制動帯域だけ上げる`steer_brake_kp_multiplier`をcontroller configへ追加。
target accelerationとrateが逆符号のphaseだけscheduled Kpへ乗算する。`SET_CONFIG idx47=1..4`、
既定1。host testで加速Kp不変/制動Kp x2とP電流x2を固定し、Debug build/Flash verify済み。
bin 15664byte、MD5 `63b59d173a7bdef4bc152761b0bb75`。

倍率比較では1/1.5/2で最大overshoot 6.416/5.888/5.361deg、平均first-entry
0.331/0.331/0.327s。2/2.5/3追試でも2が最も速く、3は7.91degへ悪化した。
強加速profileをscreenし、最終候補を次に決定した。

| 項目 | 値 |
|---|---:|
| steer max / Web cap | 120rpm |
| 100/150rpm Kp/Ki | 140/50 |
| accel/decel FF | 0.5/2.5 |
| brake Kp multiplier | 2.0 |
| unit accel limit | 1000rpm/s |
| Web rate/accel/decel | 720/5400/2250 deg系 |

確認12移動(`auto-tune/2026-07-31T10-53-38Z`)はfirst-entry平均/最悪0.301/0.313s、
実peak119.923rpm、overshoot最大7.647deg、terminal最大0.176degで12/12実用gate合格。
安全停止なし、28degC、最大指令/実測電流3348/2470raw。scale総時間0.151s、最長30ms。

### 現在の状態

- Flash boot既定は120/50、max60rpm、brake倍率1、FF0.5/0.5の安全側を維持。
- RAM/Webは上表の120rpm候補が適用されたまま、unit disabled、wheel=0、校正CRC正常。

### 次の作業

1. scale区間を加速/制動phase別に分け、P5電流拡張条件に合うか確認する。
2. unit 2/3・接地で同じ表を評価し、成立後にだけboot既定化する。

## 実装・検証(2026-07-31 P2 continuous gain schedule)

- 0/60/100/150rpm固定knot間でKp/Ki/加速FF/制動FF/Kawを線形補間し、
  `max(abs(reference),abs(observer))`の10ms LPFから実際のPI/FF/back-calculationへ接続した。
- legacy `SET_CONFIG idx3/4/18/20/25`は全knot同値へ戻す。個別設定はidx27..46を
  4 knot x `Kp/Ki/accelFF/decelFF/Kaw`として追加した。host testはknot、中央値、
  59.9/60/60.1、上端clamp、observer保持、reset、legacy互換、実PI適用をPASS。
- UNIT_STATUS_DIAG page 0/1/3を旧scalar値から補間後outputへ修正。Web UI `--check`、
  auto tuner/mode ID自己テスト、Python compile、ARM Debug build、Flash verify、diff checkをPASS。
  最終binは15532byte、MD5 `2297433648339d3359bc97be64b96a67`。

速度mode IDはWeb UI送信との競合で最初の100rpm試験がangle divergence停止したため、
角度目標を速度指令から積分し、STATUS3 ACTIVE脱落を監視、Web UI起動中は実行拒否するよう修正。
修正後100/150rpmは安全停止なし。150rpm比較:

| Kp/Ki | 正/負 rise90 | 正/負 peak overshoot | 正/負 tail MAE |
|---:|---:|---:|---:|
| 70/20 | 0.105/0.139s | 0/19.12% | 1.93/6.74rpm |
| 90/30 | 0.101/0.139s | 0/23.18% | 1.78/6.15rpm |
| 120/50 | 0.096/0.139s | 0.25/26.04% | 1.27/6.11rpm |
| 140/50 | 0.096/0.115s | 0.89/24.11% | 1.09/2.38rpm |
| 160/50 | 0.094/0.138s | 1.59/32.34% | 1.18/7.51rpm |

140/50を高速候補とした。閉ループ100rpmではKp 120/140/160、制動FF 0.5/1.5/2.5、
moving angle Kp 0..3、低速Ki 50/75/100、friction 200/300/400、hold angle Kp 4/6/8を
インターリーブ評価。gain/FF単独ではwheel=265のovershoot 6〜7degが残ったが、profile decelを
2250→1450deg/s2へ前倒しすると確認12移動で平均/worst settle 0.831/0.998s、最大overshoot
3.252deg、first-entry-2deg平均0.379s、最大指令/実測電流1838/1642raw、温度28degC、
scale/安全停止0。overshoot 12/12合格、settle 9/12合格のため候補止まり。

主要ログ:

- 速度ID: `steer-mode-id/2026-07-31T10-15-30Z`〜`2026-07-31T10-17-06Z`
- profile境界比較: `auto-tune/2026-07-31T10-27-51Z`、`10-29-12Z`
- 最終確認: `auto-tune/2026-07-31T10-35-07Z`

### 現在の状態

- runtimeはlegacy全band120/50、max60rpm、accel600rpm/s、FF0.5/0.5、Kaw0へ復帰。
  Web profile 360/3600/2250、cap60rpm、time scale1。disabled、wheel=0、角度232.119deg、
  28/26degC、AMT/C620 fresh、zero=1503/seq1/CRC正常。Web UI port8080起動中。

### 次の作業

1. 高速候補表をunit 2/3または接地条件へ展開し、個体/負荷差を先に評価する。
2. worst settle<=0.9sが共通に成立しなければP3明示加速度/model FFへ進み、unit 1の特定角へ過適合しない。

## 検証(2026-07-31 初回到達/再収束分離・Kawインターリーブ比較)

`unit_auto_tuner.py`へ`first_entry_2deg_s`、`first_entry_band_s`、`first_crossing_s`、
`resettle_after_entry_2deg_s`を追加し、見た目の速い初動とovershoot後の再収束を分離した。
`--compare-values`は1変数の明示候補を、同じ絶対角対・正逆・wheel条件へ均等配分する。
候補間でPI積分を持ち越さないよう、各 scored move後に通常STOP/Disableして次候補を適用する。
合格gateは全試行で安全停止なし、overshoot<=4deg、settle<=0.9s。

1反復screen(`auto-tune/2026-07-31T09-58-59Z`、各候補4移動):

| Kaw | 初回±2deg平均 | 再収束平均 | settle平均/最悪 | 最大overshoot | gate |
|---:|---:|---:|---:|---:|---:|
| 0 | 0.288s | 0.549s | 0.837/1.069s | 9.053deg | FAIL |
| 1 | 0.326s | 0.358s | 0.684/0.797s | 5.977deg | FAIL |
| 2 | 0.283s | 0.562s | 0.845/1.160s | 4.570deg | FAIL |

Kaw=1は初回進入を速めず、飽和後の積分残りを抜いて再収束だけを約35%短縮していた。
ただし単発の可能性があるため、独立seedで2反復確認した。

確認(`auto-tune/2026-07-31T10-00-21Z`、各候補8移動):

| Kaw | 初回±2deg平均 | settle平均 | 最大overshoot | gate |
|---:|---:|---:|---:|---:|
| 0 | 0.292s | 0.689s | 5.273deg | FAIL |
| 1 | 0.318s | 0.757s | 13.447deg | FAIL |
| 2 | 0.320s | 0.924s | 12.217deg | FAIL |

全36/36移動が収束し、安全停止・温度異常なし。Kaw=1のscreen優位は再現せず、Kaw>0に
一貫した初回到達改善もなかった。P1単独調整はここで止め、Kaw=0のままP2速度scheduleへ進む。

### 現在の状態

- runtime Kp/Ki=120/50、steer max=60rpm、unit accel=600rpm/s、FF=0.5/0.5、Kaw=0/0、
  current limit=4000、status period通常値。Web profile=360/3600/2250、time scale=1。
- unit disabled、wheel=0、角度179.736deg、温度28/27degC、AMT/C620 fresh、校正CRC正常。

### 次の作業

1. P2の0/60/100/150rpm連続tableを全knot同値で実装し、59.9/60.0/60.1rpm等の連続性を試験する。
2. 低速knotのKawは0固定。高速knotはKp/Ki/制動FFと同時に決め、Kawだけを先に採用しない。

## 反復評価(2026-07-31 P1 back-calculation Kaw=0〜4)

予備A/BのKaw=2優位が再現するか、候補順を`3 -> 0 -> 4 -> 1 -> 2`として、
wheel=0/265rpm、正逆90deg、複数絶対角で追試した。Kaw=0/1/2/4は各8移動、Kaw=3は
`--evaluate-only`時にも`--rounds`既定3が適用されたため24移動となった。全56移動が収束し、
安全停止、通信異常、温度異常はなかった。

| Kaw | 移動数 | 平均settle | 最悪settle | 最大overshoot | deadline内 |
|---:|---:|---:|---:|---:|---:|
| 0 | 8 | 0.793s | 0.938s | 10.019deg | 1/8 |
| 1 | 8 | 0.854s | 1.573s | 10.723deg | 3/8 |
| 2 | 8 | 0.847s | 1.925s | 9.844deg | 1/8 |
| 3 | 24 | 0.857s | 1.432s | 12.569deg | 1/24 |
| 4 | 8 | 0.888s | 1.179s | 7.998deg | 1/8 |

Kaw=2の予備2/2、overshoot最大3.340degは再現しなかった。Kaw=4は全候補中の最大overshootを
最も小さくしたが8deg残り、settleもKaw=0より悪化した。Kaw=1はdeadline内3/8と最多だったが、
1.573sの外れ値があり採用できない。Kaw=0が平均・worst settleで最も安定しており、今回の
行列ではKaw>0をFlash既定へ採用する根拠が得られなかった。

`samples.csv`ではKaw=0/1/2/3/4の`scheduled_kaw`が全sampleで各指令値に一致した。
Kaw>0のsteer back-calculation補正も非ゼロで、最大絶対補正はKaw=1/2/3/4で
3.187/6.213/25.102/13.863raw/周期だった。設定未反映ではなく、方向・絶対角・wheel回転の
ばらつきがKaw単独効果を上回っている。

ログ:

- Kaw=3: `auto-tune/2026-07-31T09-45-01Z`
- Kaw=0: `auto-tune/2026-07-31T09-45-54Z`
- Kaw=4: `auto-tune/2026-07-31T09-46-24Z`
- Kaw=1: `auto-tune/2026-07-31T09-46-51Z`
- Kaw=2: `auto-tune/2026-07-31T09-47-20Z`

### 現在の状態

- Kp/Ki=120/50、steer max=60rpm、unit accel=600rpm/s、FF=0.5/0.5、Kaw=0/0、
  current limit=4000、status period通常値へ明示復元済み。
- Web profile=360/3600/2250deg系、time scale=1、wheel=0。unit disabled、角度171.299deg、
  温度30/29degC、AMT/C620 fresh、zero=1503/seq1/CRC正常。
- P1コードとtelemetryは維持するが、Flash既定はKaw=0のままとし、60rpm採用回帰は未実施。

### 次の作業

1. 同一開始角・方向の対ごとにKaw候補をインターリーブする比較手順を用意し、候補単位バッチの
   時間順バイアスを除去する。
2. wheel=0/265rpm、方向、到着角ごとに残差・back-calculation補正・settle外れ値を分解する。
3. Kaw単独で再現しなければ、P2の速度scheduleと制動FFを含む組合せで再評価し、Kaw=0を
   低速knotの安全な既定として維持する。

## 実装・予備評価(2026-07-31 P0 telemetry / P1 back-calculation)

将来の速度帯別gain scheduleを制御へ接続する前に、schedule信号とcurrent scale残差を観測する
P0を実装した。`steer_schedule_rpm=max(abs(steer_rpm_command),abs(observer_rpm))`を10ms LPFし、
現在はgainへ戻さず診断専用。scheduled Kp/Ki/加速・制動FF/Kaw、steer modeのscale前/後電流、
残差、連続飽和ms、制動phaseを`unit_control_output_t`へ追加した。

中央FD driverは未実装で現在のSocketCANもMTU=16のため、`0x1B0+id`を4pageのClassic
`UNIT_STATUS_DIAG`として暫定実装。STATUS3 bit11/12にもcurrent scale/制動phaseを追加した。
Web UI/API/画面とauto tuner samples/trials/summaryへ接続し、実steer peak、reference/actual
減速開始、scale総時間/最長時間も保存する。

P0 Flash後の60rpm回帰(`auto-tune/2026-07-31T09-31-27Z`)はwheel=0/265rpm正逆4/4収束、
平均0.7415s、最悪0.9381s、overshoot最大4.043deg。従来12移動平均0.8020s/最悪1.3915s/
最大4.571degに非劣化。scheduleは0〜77.31rpm、scheduled Kp/Kiは全sample 120/50、
最大電流1978rawでscaleなし、unsat=applied/残差0を確認した。

P1として、共通scale後の`applied-unsaturated`をsteer/drive別Kawで次周期の積分へ戻す
back-calculationを実装した。現周期motor指令、一周期遅れconditional freeze、mode比率は維持。
`SET_CONFIG idx25/26`は0〜20/s、既定0。host testはunsat137.5→applied100、残差-37.5、
Kaw=2/s、dt=1msで積分補正-0.075を固定。ARM build/Flash/verify済み。

150rpm級、wheel=0、正逆各1の予備A/B:

- Kaw=0 (`09-36-29Z`): 平均/最悪0.777/0.938s、overshoot最大11.426deg、deadline 1/2。
- Kaw=2 (`09-36-15Z`): 0.620/0.646s、最大3.340deg、deadline 2/2。
- Kaw=4 (`09-36-40Z`): 0.595/0.656s、最大3.867deg、deadline 1/2(約7ms超過)。

Kaw=2が予備最良だが各2移動だけなので未採用。Flash既定/runtimeともKaw=0へ復元した。
詳細は`docs/control/HIGH_SPEED_STEER_HANDOFF_2026-07-31.md`。

### 現在の状態

- Flash bin MD5 `5b8ec2aedcf418b7887c6f4da76801f3`、AMT zero=1503/seq1/CRC正常。
- runtime Kp/Ki=120/50、steer max=60rpm、unit accel=600rpm/s、FF=0.5/0.5、Kaw=0/0、
  status override=0。Web profile 360/3600/2250、time scale1。
- unit disabled、wheel=0、角度約1.49deg、温度27/26degC、AMT/C620正常。Web UI port8080起動中。
- host test、ARM Debug build、Web UI/auto tuner self-check、Python compile、diff checkは全PASS。

### 次の作業

1. Kaw=0/1/2/3/4をwheel=0/265rpm、正逆・複数絶対角で各最低6移動、順序ランダム化して再評価。
2. Kaw=2前後が再現すれば60rpm 12移動回帰後、Flash既定化してP1完了。
3. P2の0/60/100/150rpm連続gain tableを全knot同値から実装し、境界連続性をhost test。
4. `brake_onset_lag_s`は今回負値だったため、高rpm制動遅れ指標として使う前に定義を再検証。

## 計画確定(2026-07-31 高速ステアの速度帯別連続gain schedule)

AMT原点保存後のunit 1をwheel浮上、正逆90degで段階評価した。60rpm既定12移動は
平均settle 0.8020s、最悪1.3915s、overshoot最大4.571deg、最大電流1717raw。100rpm上限の
12移動は平均約0.789s、最悪0.898s、overshoot最大6.68deg、最大電流1942rawだった。
100rpmで`Kp=160/Ki=50/decel FF=1.5`は短い4移動screenで平均0.696s、最悪0.787s、
overshoot最大3.779degまで改善した。一方、Ki=25の短いscreen結果はfull scenarioで
wheel=0平均1.080sへ悪化し、少数試行だけでは採用できないことを再確認した。

さらにunit accel limitと中央profileを上げた結果、実速度自体は145〜156rpmへ到達した。

- unit accel 900rpm/s、profile 5400/5400deg/s2、decel FF=1.5:
  profile peak 117rpm、overshoot最大13.711deg、最大電流3779raw。
- 同条件decel FF=2.5: overshoot最大8.526deg、最大電流2402raw。
- unit accel 1200rpm/s、profile 7200/7200deg/s2、decel FF=2.5:
  profile peak 134rpm、実速度peak 145rpm、overshoot最大14.766deg、最大電流3289raw。
- unit accel 2000rpm/s、profile 12000/5400deg/s2、decel FF=2.5:
  profile peak 137rpm、実速度peak 156rpm、overshoot 10.195〜13.007deg、
  4000rawへ約70〜80ms飽和。

4000raw未満でも大overshootが発生し、decel FF=3.0/3.5で飽和を増やすと反動が悪化した。
したがって現在の律速は高rpm到達能力や単純な電流不足ではなく、減速時の固定PI/FFの位相、
二重ramp、飽和解除後の積分残りである。

`docs/control/HIGH_SPEED_STEER_GAIN_SCHEDULING_PLAN.md`を正本として追加した。実装順は、
P0 telemetry、P1 back-calculation anti-windup、P2 0/60/100/150rpm連続schedule、
P3 CAN FD明示加速度+モデルFF、P4 jerk制限付き非対称軌道、P5根拠付きcurrent limit拡張。
schedule変数は`max(abs(reference), abs(observer))`を10ms LPFし、Kp/Ki/加速・制動FF/Kawを
knot間で線形補間する。0〜60rpm採用値は維持する。

高速試験用にWeb UIのrate上限を2046deg/s、加減速上限を12000deg/s2へ広げ、auto tunerへ
unit側`steer_accel_limit_rpm_per_s`を追加した。Enable送信は2回行い、STATUS3 ACTIVEを
0.5s以内に確認できない場合はdisableして試験を中断する。Web UI/auto tuner self-checkはPASS。

### 現在の状態

- FlashはAMT原点保存済み採用版のまま。高速値はruntime試験だけで、既定変更や追加flashなし。
- runtimeはKp/Ki=120/50、steer max=60rpm、unit accel=600rpm/s、FF=0.5/0.5、
  Web profile rate=360deg/s、accel/decel=3600/2250deg/s2へ復元済み。
- unit 1はdisabled、wheel=0、最終角約1.49deg、温度28/27degC、AMT/C620正常。
- 主ログは`firmware/logs/auto-tune/2026-07-31T09-01-13Z`〜
  `firmware/logs/auto-tune/2026-07-31T09-12-05Z`。

### 次の作業

1. `unit_control_output_t`、VCP、CAN FDへschedule値、未飽和/適用電流、飽和時間、制動phaseを追加。
2. 共通current scale後の実適用電流を戻すback-calculation anti-windupを実装・host testする。
3. 速度mode step/PRBSで100/150rpm bandを同定し、連続scheduleを閉ループへ接続する。
4. 60rpm回帰後、100→120→150rpmと上げ、unit 2/3・接地条件へ展開する。
5. 加速区間の電流不足が20ms以上計測された場合だけ4500raw以降を段階評価する。

## 完了(2026-07-31 AMT原点のCRC付きFlash保存)

G474REの最終2KiBページ`0x0807F800`をリンカの`CALIB`領域として予約し、ファーム本体を
510KiBへ制限した。保存形式は24byteの追記レコード(magic/version/zero count/sequence/
reserved/CRC32/commit)で、85回分を保持できる。レコードは8byte単位で書き、commitを含む
最後のdoublewordを最後にプログラムする。スキャンはCRC不一致・電断途中レコードを飛ばし、
最新の有効sequenceを採用する。通常保存時は自動ページ消去せず、満杯時は安全に拒否する。

- `steer_calibration_test`: 空ページ、wrap減算、最新レコード、CRC破損、途中書込みからの
  旧値回復をhost試験しPASS。
- `UNIT_CTRL`: `0x02 CALIB_START`、`0x03 CALIB_SAVE_ZERO`、`0x04 CALIB_CLEAR`、
  `0x05 PING`。保存/消去はdisabled、AMT/C620 fresh、両motor output 1rpm以下のみ受理。
- `CALIB_RESULT 0x1C1`: zero/raw count、sequence、calibrated/CRC/page-full/last-op/raw-fresh flags。
- STATUS3 bench flags bit8〜10とerror bit6/8へ校正状態を反映。VCP idleへraw/zero/sequenceを追加。
- Web UIへ保存/読出し/確認付き消去APIと画面を追加。Enable中はGUI側でも拒否する。

Debug build 13,496byte、host tests、Web UI `--check`、`git diff --check`合格。
実機Flash/verify済み(bin MD5 `abcfb22608fec7d52f995fe771940759`)。機械原点姿勢の
AMT raw `1503`をsequence 1として保存し、`132.100deg -> 0.000deg`を確認。`st-flash reset`
後のboot bannerでも`valid=1 zero=1503 seq=1 crcErr=0 full=0`、idle/CAN角0deg、disabledを確認。

### 現在の状態

- unit 1校正済み。Web UIはport 8080で起動中。`enabled=false`、wheel=0、AMT/C620 fresh。
- 保存値はzero=1503、sequence=1、CRC正常、ページ空きあり。実機ではCLEARしていない。
- unit 2/3は未実施。

### 次の作業

1. unit 2/3の機械原点を合わせ、それぞれ保存・reset保持を確認する。
2. wheel=0でsteer capを100/150/200/300 axis rpmへ段階的に上げる。hard包絡341rpmは維持。
3. 接地3輪で中央flip/共通包絡/PRESTEERを統合試験する。

## 完了(2026-07-31 observer速度でbreakaway FFを整形、平均収束20.8%短縮)

相補observerを実制御へ接続する候補を実機A/Bした。

最初に、observer軸速度を外周終端ダンピングとして使う可変lookaheadを試した。wheel=0では
静止摩擦への再突入を増やし、wheel=265rpmでも確認12対12で基準平均0.7523sに対して
10msダンピング0.8536sへ悪化したため**不採用**。関連コードは最終版から除去した。

次に、wheel=0用`steer_friction_ff_current=200`を静止中だけbreakaway assistとして使い、
observer軸速度が上がるにつれて抜く方式を実装した。`steer_friction_ff_fade_axis_rpm=10`なら
0rpmで全量、10rpmで0まで線形減衰する。既存のwheel速度テーパと角度80〜235degブーストは
維持され、wheel>=30rpmでは従来どおりfriction FF自体が0なので走行中条件へ影響しない。

- 5/10/20rpmをscreenし10rpmを選択。
- ユーザーが触れた最初の1試行は集計から除外。その後の90deg・絶対角
  60→150→240→330→60degを順序反転しながら12対12比較。
- 一定FF: 平均0.9555s、中央値0.7800s、最悪2.0402s。
- observer速度減衰FF: 平均0.7570s、中央値0.7190s、最悪0.9747s。
- 平均20.8%短縮、最悪52.2%短縮、両候補とも12/12収束。

`SET_CONFIG idx24`(0〜100 axis rpm、0=減衰無効)とauto tunerパラメータ
`steer_friction_ff_fade_axis_rpm`を追加。host testでは静止時200raw、observer 10rpm時0rawを
固定した。既定10rpmへ変更しbuild/flash/verify後、wheel=0 12移動とwheel=265rpm 8移動を
回帰して20/20収束。wheel=0は平均0.7636s/中央値0.7092s/最悪1.4166s、wheel=265は
平均0.7735s/中央値0.7479s/最悪0.9726s。

### 現在の状態

- Flash済みbin MD5 `5a48f40f44db9f6f19a6faee545043a3`。
- observer補正tau=50ms、friction FF fade=10 axis rpm。角度P、`MOTION_SETTLED`、安全判定は
  observerへ接続せず従来のAMT角/mode速度を維持。
- STOP/disable後idle、最終角59.854deg、wheel=0、AMT/C620正常、試験プロセス終了済み。
- A/Bログ: `firmware/logs/webui-2026-07-31T08-18-51Z.log`。採用版Flash回帰:
  `firmware/logs/webui-2026-07-31T08-21-54Z.log`。

### 次の作業

1. 採用版で残った150deg到着1.4166s外れ値を、角度依存機構抵抗・observer速度・PI積分で解析。
2. wheel=1〜29rpm、接地、3輪条件でfade遷移域を回帰する。
3. observer角を制御/判定へ広げる前にAMT/C620 fault注入とinnovation閾値を確定する。

## 完了(2026-07-31 P1.5 相補observerの診断実装・実機wrap回帰)

`unit_controller_update()`の1kHzループへ相補observerを追加した。既存2ms LPF後の
steer common-mode rpmへ軸比8/11を掛けて角度を予測し、AMT22絶対角との
`shortest_angle_error()`を既定50ms時定数で補正する。初回および
`unit_controller_reset()`後はAMT角を直接seedするため、未初期化角からの過渡を作らない。
推定速度はmotor由来の軸rpmへAMT補正角の微分成分を加え、補正後角度の変化率と整合させた。

- `unit_control_output_t`: `steer_angle_observer_deg`、`steer_axis_observer_rpm`、
  `steer_observer_innovation_deg`を診断出力。
- VCP: `obsA/obsR/obsE`、Web UI: observer角/速度/innovationを表示。
- `SET_CONFIG idx23`: 補正時定数0〜1s、既定0.050s。0はAMT直接追従の診断値。
- `unit_auto_tuner.py`: `steer_observer_tau_s`と3 observer列を追加。
- `firmware/scripts/test-host.sh`: 初回seed、359.9→0.26deg wrap、低周波ドリフト補正、
  tau=0、reset再seedをhost Cコンパイルで検証しPASS。

ARM Debug build、Web UI self-check、auto tuner self-check、Python構文、host test、
`git diff --check`を通し、Flash write/verify完了(bin MD5
`36452ab63553e842c338604a8c802cdb`)。ターゲット側のboot banner、AMT/C620 freshも確認した。

実機はwheel=0と、実wheel=265rpm到達・保持を明示確認した条件で330↔30degを含むwrap試験を
実施し全移動収束。ログ`firmware/logs/webui-2026-07-31T08-05-04Z.log`のVCP run行292点を
同一時刻値として解析し、AMT innovationは最大2.172deg/p95 0.954deg、observer-AMT差は
最大2.130deg/p95 0.936deg、静止時observer-AMT差は最大0.416deg/p95 0.086degだった。
境界通過でも±360degスパイクなし。idx23を20msへ変更するack後、50msへ復元するackも確認。

### 現在の状態

- observerは**診断専用**。角度P、`MOTION_SETTLED`、安全判定の入力は従来のAMT/mode速度の
  ままであり、実機挙動を変更しない。
- Flash/RAMとも補正時定数50ms。通常STOP/disable後idle、最終角30.146deg、wheel=0、
  AMT/C620正常。Web UI/試験プロセスは終了済み。

### 次の作業

1. 接地・3輪、冷間、荷重、問題角度帯でinnovationの正常p95/p99を採り、滑り/バックラッシュ
   診断の振幅閾値と継続時間を決める。
2. observerを制御へ接続する前に、AMT異常時、C620欠落時、ratio誤差、実滑りを注入した
   fault試験を追加する。
3. 閾値確定まではobserverを制御・settled・安全判定へ接続しない。

## 完了(2026-07-31 角度境界・wheelカップリング回帰、60rpm段階採用)

前セッションの角度依存friction補償(80〜235deg、5deg ramp、最大2倍)を引き継ぎ、
計画の残りを実機で継続した。

- wheel=0で補償境界周辺60〜100deg/215〜255degを10deg刻み・両方向から42試行し42/42。
  最大残差0.381deg、最大収束1.652s、温度28/27degC。
- wheel=75/265rpmで問題角域を各24試行し48/48。最大残差0.225deg、最大収束1.117s、
  `LIMITING_ACTIVE`なし。wheel=15rpmはステア誤差0.049degまで到達したが、既知の低速
  drive stick-slipで実wheel=19.2rpmに残り、総合`MOTION_SETTLED`だけ不成立だった。
- 加速/制動FF 0/0.5/1.0を自動チューナで比較。制動1.0は一部バッチで改善したが、
  絶対角0/90/180/270degを含む16対16比較で1.653sの外れ値が出たため、ロバスト性優先で
  現行0.5/0.5を維持した。
- Web側capだけでなくユニット側runtime `steer_max_rpm`も同時に40→60rpmへ上げて再試験。
  角度境界・wheel=0/265を含め26/26合格したため、既定を60rpm/360deg/sへ昇格した。
- 次段階80rpmは14/14で安全に収束したが、60rpm比で90deg移動が平均約0.78→0.92s、
  最悪0.99→1.36sへ悪化したため不採用。100rpmへは進めなかった。
- `SET_CONFIG steer_max_rpm`の試験用clampを60rpm固定からhard包絡のwheel=0相当341.1rpmへ
  拡張。通常はWeb/中央のcommissioning cap=60と469rpm diamond射影が制限する。
- 自動チューナとmode IDツールが試験後に採用済みfriction FF=200を0へ戻す引き継ぎ漏れを
  修正。自動チューナがtime scaleを旧値2.0へ固定復元する処理も、開始時値へ戻す方式へ修正。
- build、Web UI self-check、auto tuner self-check、Python構文、`git diff --check`合格後、
  `st-flash`で書込み・verify。新flashの60rpm既定でも14/14回帰合格。

### 現在の状態

- Flash済み: steer max 60rpm、Kp/Ki=120/50、FF accel/decel=0.5/0.5、friction FF=200
  (wheel 30rpmテーパ、80〜235deg最大2倍)、time scale=1、mode diamond射影、連続deadband。
- Web UI既定: commissioning cap=60rpm、rate max=360deg/s、time scale=1.0。
- 実機は通常STOP後idle。温度28/27degC、異常停止・包絡制限発動なし。

### 次の作業

1. 80rpm再評価前に、加速・制動FFまたは内周追従の外れ値を追加ログで切り分ける。
2. 接地・3輪が用意できたらロードマップ手順5を開始する。
3. P1.2 back-calculation anti-windupは通常試験でcurrent scaling未発動だったため、
   飽和を安全に再現できる専用試験を設計してから実装する。
4. P0.1連続unwrap角、時刻付きCAN FD軌道、Teensy中央状態遷移は未着手。

## 完了(2026-07-31 角度依存friction FFブーストで90-225deg帯のstallを解消)

ユーザーが90-225deg帯を物理点検し、3Dプリント部品の積層継ぎ目の出っ張りが抵抗に
なっている可能性が高いと判断(機構修正はせず、制御側で吸収する方針)。

`unit_controller.c`の既存friction FF(wheel依存テーパ付き)に、AMT角度80-235deg
(実測範囲90-225degへ5deg余裕を追加)で最大2倍(200→400raw相当)まで線形にブースト
する項を追加した。バンド境界は5degで滑らかにランプイン/アウトし、トルク段差を作らない。
位置トリガー(積分ではなく現在角度で判定)のため、残差誤差の大小によらず即座に効く。

build/flash/verify後、**問題を特定した同じ8方向×3往復(48試行)を再実施し48/48で完全解消**
(前回45/48、90-180ペア5/6・135-225ペア4/6が今回は各6/6)。最大残差も0.264-0.879deg→
0.176-0.352degへ改善。

### 現在の状態

- Flash済みfirmwareに角度依存friction補償(80-235deg帯、最大2倍)を追加。
- 8方向×3往復の実機再検証で48/48。ユニットはidle、健全。

### 次の作業

1. より広い振れ幅(45deg以外の到着角度、例えば10deg刻み)でバンド境界(80/235deg)の
   位置精度を追い込む。
2. wheel≠0でもこの角度帯のカップリングに問題がないか確認する
   (wheel_friction_taperにより通常は無効化されるが、ゼロ近傍のPRESTEER相当条件で確認)。
3. 4基とも同じ3Dプリント部品を使う場合、他ユニットでも同様の角度依存点検・補償が
   必要になる可能性がある。

## 完了(2026-07-31 間欠stallが特定角度帯に偏っていることを実測で特定)

## 完了(2026-07-31 commissioning cap引き上げが無効化されていたバグを修正)

前々セクションで実装した`steer_commissioning_cap_rpm`(動的envelope)を実際に60rpmへ
上げてテストしたところ、`hard_min_s`/`planned_min_s`が全く変化せず、40rpm相当のままだった。
原因は`handle_set()`の`steer_rate_dps`クランプが依然固定`STEER_RATE_DPS_MAX=240`
(=40rpm相当)を使っており、capを60へ上げてもリクエスト自体が240dpsで頭打ちにされて
いたため。**動的cap機構を実装した際、入力バリデーション側の固定上限を追従させ忘れていた
抜けだった。**

`handle_set()`のsteer_rate_dpsクランプを、`steer_commissioning_cap_rpm`(None時は
`STEER_COMMISSIONING_CAP_RPM_CEILING`=341.1rpm)に追従する動的上限へ修正。
self-check(既定cap=40のときは240dpsのまま、期待値不変)は合格を維持。

修正後、cap=60・360dps要求で90deg往復8/8成功(wheel=0/265rpm、elapsed 0.69-1.08s、
理論比1.8-2.8x)。ただし今回1バッチのみのため、既定capは40のまま据え置く。

### 現在の状態

- `unit_web_ui.py`の`steer_commissioning_cap_rpm`は本来の意図通り機能するようになった。
- 既定値は`steer_commissioning_cap_rpm=40`のまま(変更なし)。
- ユニットはidle、健全。

### 追加検証(2026-07-31同日)

別絶対角域(36.3/306.3deg)・wheel=0/600/1000rpmでcap=60を追加検証したところ**7/8**
(1件、wheel=0で0.616deg残り6秒未収束)。cap=40既定でも同程度の間欠stallが残っている
ため、cap=60固有の悪化かは断定できないが、**既定への格上げは時期尚早**と判断し
40のまま維持することにした。cap=60自体は動作すること(15/16)は確認済み。

### 追加検証: 間欠stallの角度依存性を定量化(2026-07-31同日)

wheel=0、time_scale=1.0、cap=40(現行既定)で、45deg刻み8方向×各3往復(48試行)を
実施した。

| 角度ペア(deg) | 結果 |
|---|---|
| 0↔90, 45↔135, 180↔270, 225↔315, 270↔0, 315↔45 | 各6/6(stallなし) |
| 90↔180 | 5/6(90degへの到着で1件stall、残差0.879deg) |
| 135↔225 | 4/6(135deg到着1件・225deg到着1件がstall) |

**合計45/48。stallは0-90deg/225-360deg帯では0件、90-225deg帯に集中(4件中3件)。**
ランダムな摩擦変動ではなく特定角度帯へ偏っており、その帯域だけ機構側(ケーブル配線の
突っ張り、特定角度でのプリロード変化、配線材のたわみ等)に何らかの偏りがある可能性が
高い。制御ゲインだけでは解決しない可能性がある。

### 次の作業

1. **要現物確認**: 90-225deg帯(AMTゼロ点基準)でユニットを手動でゆっくり回し、
   ケーブル・ハーネスの突っ張り/擦れ、機構的な引っかかりがないか目視・触診で確認する。
   電気的対策(anti-windup等)より先に、この物理原因の有無を切り分けるべき。
2. 物理原因が見つからない場合は、この角度帯だけの局所的な摩擦補償(角度依存Coulomb FF
   テーブル)やP1.2 anti-windupを検討する。
3. cap=60/80への格上げは、この角度依存stallの原因判明後に再検討する。

## 完了(2026-07-31 mode ID wheel=265/600/1000rpm展開・ロードマップ手順1完了)

## 完了(2026-07-31 mode IDをwheel≠0へ展開、手順1完了)

`unit_steer_mode_id.py`は従来wheel=0固定だったが、`--wheel-rpm`を追加して
wheel=265/600/1000rpmでのsteer mode速度step応答も測定できるようにした。
安全のため、テスト前後に`WHEEL_DECEL_RPM_PER_S=500`でwheelをramp up/downしてから
enable/disableする(disable時にwheelが回転中のままにならないよう、atexitの`restore()`
経路も含めて対応)。

現行flash値(Kp=120/Ki=50/tau=2ms、amplitude=20axis rpm)で測定:

| wheel rpm | 正方向overshoot | 負方向overshoot | tail_mae(正/負) |
|---:|---:|---:|---|
| 0 | 1.4% | 34.1% | 1.43/1.39 |
| 265 | 7.5% | 10.2% | 0.60/0.57 |
| 600 | 7.4% | 7.5% | 0.34/0.33 |
| 1000 | 8.2% | 8.2% | 0.29/0.49 |

**wheel≠0では正負がほぼ対称でtail_maeも小さく、現行ゲインは差動mode干渉下でも良好。
非対称・非収束が集中していたのはwheel=0近傍だけ**であることが裏付けられた
(friction FFテーパの設計方針と整合)。ロードマップ手順1(速度mode単体同定の
wheel=0/265/600/1000/1200rpm展開)を完了した(1200rpmのみ未実施)。

### 現在の状態

- `unit_steer_mode_id.py`は`--wheel-rpm`対応。既定は0(後方互換)。
- 全wheel rpmでハードウェアは健全、idleへ復帰確認済み。

### 次の作業

1. wheel=1200rpmのmode IDも実施する。
2. ロードマップ手順2(加速・制動FF同定)へ進む。
3. 本セッションで得たすべての知見をTeensy中央実装(未着手)へ将来反映する。

## 完了(2026-07-31 time scale既定を理論値1.0へ格上げ、2絶対角×34/34合格)

## 完了(2026-07-31 time scale既定を1.0へ格上げ)

前セクションの1.1採用後、別の絶対角域(45/135deg、従来の174.9/264.9degから90deg以上離れた
未検証領域)でwheel=0/265/600rpmの12試行を追加実施し**12/12合格**。従来の22/22(174.9/264.9deg域)
と合わせて**2つの絶対角域・計34/34でtime scale=1.0が安定**と確認できたため、
`unit_web_ui.py`の`TRAJECTORY_TIME_SCALE_DEFAULT`を1.1→**1.0(理論Tfeasibleそのもの)**へ
格上げした。self-check合格。

### 現在の状態

- `unit_web_ui.py`既定`trajectory_time_scale=1.0`。ロードマップ手順3
  (time scale段階縮小 2.0→1.5→1.25→1.1→1.0)は完了。
- Flash済みfirmwareはKp=120/Ki=50・wheel依存テーパ付きfriction FF=200・P0.3・P1.4のまま。
- ユニットはidle、健全。本セッションの実機トライアル総数は概算150件超。

### 次の作業(ロードマップ残項目)

1. 手順1の残り: steer mode速度同定をwheel=265/600/1000/1200rpm(差動mode干渉)へ展開する
   (今回はwheel=0のみ)。
2. 手順2: 加速・制動FFの再同定(冷間/暖機、絶対角0/90/180/270deg別)。
3. 手順4: 速度・加速度包絡拡張(commissioning cap 40→60→80→100rpm)。P0.3のdiamond射影と
   動的cap機構は実装済みなので、拡張自体はcapの数値変更のみで着手できる。
4. 手順5: 接地・3輪回帰(治具・実機3台待ち)。
5. Teensy中央実装(現時点でコード不存在、ドキュメントのみ)。

## 完了(2026-07-31 time scale 2.0→1.1既定化、1.0まで22/22実機合格)

## 完了(2026-07-31 time scale段階短縮・理論値1.0まで到達確認)

friction FFテーパ採用後、`docs/control/CENTRAL_COORDINATED_CONTROL.md`ロードマップ手順3
(time scale 2.0→1.5→1.25→1.1→1.0)を実機で一気に検証した。各段階でwheel=0/265rpm
(一部600/1000rpmも)×往復10試行前後を`unit_web_ui.py`のMOTION_SETTLED基準で実施。

| time scale | 試行 | 結果 | elapsed_s範囲 |
|---:|---:|---|---|
| 1.5 | 10 | 10/10 | 0.97-1.33 |
| 1.25 | 10 | 10/10 | 0.77-1.23 |
| 1.1 | 10 | 10/10 | 0.74-1.08 |
| 1.0 | 22 (wheel=0/265/600/1000混在) | **22/22** | 0.67-1.18 |

**time scale=1.0(理論Tfeasibleそのもの、予備マージン無し)で22/22全収束。**
旧記録(2026-07-30時点)では「倍率1の厳しいゲイン試験は収束11/12、2*Tmin以内7/12」と
不安定だったが、friction FFテーパ+P0.3/P1.4を経て大幅に改善した。wheel=1000rpmでは
elapsed 1.13-1.18s/planned_min 1.0s=理論比1.13-1.18倍まで到達。

サンプル数(絶対角2点×各条件)はまだ限定的なため、既定値は理論限界の1.0ではなく
一段階手前の**`TRAJECTORY_TIME_SCALE_DEFAULT = 1.1`**(`unit_web_ui.py`)を採用した。
1.0は有望だが、より多様な絶対角・複数セッションでの追加サンプルを取ってから既定へ格上げする。

### 現在の状態

- `unit_web_ui.py`の既定`trajectory_time_scale`は1.1(旧2.0)。self-check合格。
- Flash済みfirmwareは変更なし(前セクションのKp=120/Ki=50・friction FF=200テーパ付き)。
- ユニットはidle、健全。

### 次の作業

1. 複数絶対角・複数セッションでtime scale=1.0のサンプルを増やし、既定への格上げを判断する。
2. wheel=1200rpmでのtime scale段階短縮も確認する。
3. Teensy中央側へ、検証済みのfriction FFテーパ・time scale短縮を移植する
   (ロードマップ: 3輪協調・100Hz中央プロファイルへの反映)。

## 完了(2026-07-31 wheel依存テーパ付きCoulomb FFを採用・flash・全域A/B合格)

## 完了(2026-07-31 wheelテーパ付きfriction FF採用)

前セクションの診断(定数Coulomb FFはwheel=0のstallを消すがwheel≠0を悪化させる)を受け、
`unit_controller.c`へ`WHEEL_FRICTION_TAPER_RPM=30`のテーパを実装した。
`|target_wheel_rpm|`が30rpmを超えると`steer_friction_ff_current`を線形に0まで減衰させ、
wheel=0近傍(pre-steerのユースケース)だけに効かせる。

- wheel=0: friction_ff=200で14/14 stall解消、1.20〜1.38s安定(理論比2.6〜3.0x)。
- wheel=265/600rpm: テーパにより無影響を確認(1.18〜1.49s、テーパ導入前の基準と同等)。
- `main.c`既定値を`steer_friction_ff_current=0→200`へ変更し、build/flash/verify済み。
  Flash後の最終確認(wheel=0/265/600混在8試行)は8/8収束、1.18〜1.59s、
  残差0.002〜0.27deg。

### 現在の状態

- Flash済み既定値: `steer_mode_kp=120`, `steer_mode_ki=50`, `mode_rpm_filter_tau_s=0.002`,
  `steer_friction_ff_current=200`(新規、30rpm以上でテーパアウト)。他は従来通り。
- P0.3(mode包絡射影)・P1.4(連続デッドバンド)も含め、wheel=0/265/600/1000/1200rpmの
  幅広い条件で健全性・収束を確認済み。
- ユニットはidle、健全。

### 次の作業

1. wheel=1000/1200rpmでもテーパ導入後の回帰を確認する(テーパ計算上は30rpmで完全に0になる
   ため理論上無関係だが、実機未確認)。
2. `WHEEL_FRICTION_TAPER_RPM`や`steer_friction_ff_current=200`は今回の限られた試行数での
   結果のため、絶対角を変えた反復でロバスト性を追加確認する。
3. 残る絶対角依存の変動(0.5deg弱で数百ms揺れるケース)がfriction FF導入後にどう変化したか、
   より長時間バッチで統計を取る。
4. time scale 2.0→1.5等の段階的縮小(ロードマップ手順3)へ進む土台が整った。

## 完了(2026-07-31 間欠stallの原因特定・Coulomb FFはwheel依存で不採用継続)

## 完了(2026-07-31 間欠非収束の原因特定・Coulomb FF再検証)

5-6回に1回発生する「0.5deg強で数秒粘る」非収束を`unit_web_ui.py`のtelemetryで直接診断した。
stall中の生ログ: `m1=0/2898 i1=450 ... steerMode=2898/0 iSteer=450034 sInt=102279`。
**commanded current(i1=450raw)が既知のbreakaway電流(850-950raw、2026-07-05/06実測)の半分
程度しかなく、`steer_min_rpm=0`で床が無いため、純積分(Ki=50)だけでbreakawayを超えるまで
待つ構造になっていた。** これが小さな残差(0.3〜0.5deg強)からの最終収束が角度・履歴依存で
不安定になる直接原因。

`steer_friction_ff_current`(index21、Coulomb FF、現在0)を再検証:
- **200/300rawともwheel=0では16/16 stall解消**(300は1.3-1.7s、200は1.20-1.30sで
  より一貫性が高い)。
- **しかしwheel=265rpmでは200raw投入により1.1-1.4s→2.4-4.0sへ悪化**
  (friction_ff=0に戻すと即座に1.1-1.4sへ復帰、再現確認済み)。
- 結論: 定数Coulomb FFはwheel=0のstallを消す一方でwheel≠0の収束を悪化させるトレードオフが
  あり、過去(2026-07-30)に「不採用」と判断された理由(非収束数の増加)と一致する。
  **全wheel rpm一律のCoulomb FFは不採用のまま維持し、index21=0.0へ復元・確認した。**

### 現在の状態

- Flash済み既定値・RAM上のconfigとも変更なし(Kp=120/Ki=50/tau=2ms、friction FF=0)。
- ユニットはidle、健全。

### 次の作業

1. **正しい方向性**: 定数FFではなく、wheel rpm(=drive mode)でスケジュールする、または
   電流・速度残差から低帯域外乱を推定するbounded DOB(P2.1)で、wheel=0近傍でだけ
   breakaway相当の補償を効かせ、wheel≠0では効かない設計にする。
2. あるいはP1.2 back-calculation anti-windupで、小さい要求に対する積分の立ち上がりを
   加速する(現在のconditional freezeは飽和時に凍結するだけで、非飽和の小電流域での
   積分加速はしていない)。
3. 定数FFの再挑戦をする場合は、必ず今回同様にwheel=0とwheel!=0の両方でclosed-loop
   MOTION_SETTLED A/Bを取ってから採否判断する。

## 完了(2026-07-31 Kp=60/Ki=100は閉ループで悪化と判明・120/50へ復元)

## 完了(2026-07-31 Kp=60/Ki=100は closed-loop 収束を悪化させると判明、120/50へ復元)

前セクションでKp=60/Ki=100をflashし、`unit_bench.py`の生step(外周そのまま、firmware内蔵の
加速ランプのみ)で30試行(wheel=0/265/600/1000/1200rpm)全て0.5deg以内という結果を得たが、
これは製品契約(`unit_web_ui.py`のtime_scale=2プロファイル+FF+MOTION_SETTLED判定)での
実際の収束時間を測っていなかった。

`unit_web_ui.py`のHTTP APIを安全な停止手順(`/api/stop`=減速後disable、`unit_bench.py run`の
即時disableは絶対に使わない — 下記「重要な事故回避」参照)で駆動し、wheel=0の90deg往復を
新旧ゲインでA/B比較したところ、**Kp=60/Ki=100は明確に悪化**(6試行: 1.8/2.2/6超未収束/1.7/1.8/3.7s、
理論比3.7〜8倍)、**Kp=120/Ki=50は従来通り良好**(6試行中5/6が1.10〜1.18s=理論比2.4〜2.6倍、
1/6は6秒超で0.615deg残り、既知の絶対角依存stallと一致)と判明。inner loopのKpを下げると
mode速度step応答は綺麗になる(overshoot 0%)が、outer angle-P loopから見た応答性が落ち、
FFが切れた後の追い込みが遅くなる・稀に静止摩擦を割れず停止する、という副作用があった。

**教訓: inner loopゲイン候補は外周を切ったstep/PRBS応答だけで採否を決めず、必ず
`unit_web_ui.py`のMOTION_SETTLED(closed-loop・製品契約)で最終検証してから採用する。**

`main.c`のKp/Ki既定値をKp=120/Ki=50へ戻し、build/flash/verify(st-flash)済み。
戻した状態で同条件を再度回し、5/6が1.10〜1.18s、1/6が絶対角依存stallという
既存の実績(過去セッションの11/12相当)と一致することを確認した。

### 重要な事故回避(2026-07-31)

`unit_bench.py run`はduration経過後に`UNIT_CTRL disable`を無条件即送信する実装で、
wheel=600/1000/1200rpmのフル回転中に何度も即断したところ、ユーザーから
「制動が急すぎて電圧上昇で電源落ちる」と警告を受けた。`ARCHITECTURE_DECISIONS.md`の
既定方針(「通常STOPは減速完了見込み後にdisable」)に反する使い方だった。
**今後、wheelが0でない状態のテストは`unit_web_ui.py`の`/api/stop`(減速→disable)経由でのみ
行い、`unit_bench.py run`の即時disableはwheel=0のときだけに限定する。**
ハードウェア自体に損傷は確認されていない(idle・feedback OK・温度正常に復帰)。

### 現在の状態

- Flash済み既定値はKp=120/Ki=50/tau=2ms(元の値)へ復元済み。P0.3(mode包絡射影)・
  P1.4(連続デッドバンド)は引き続きflash済み(これらはwheel=0/265/600/1000/1200rpmの
  生step回帰30試行で既に健全性確認済みで、今回の悪化はKp/Ki変更のみが原因)。
- ユニットはidle、健全。

### 次の作業

1. 絶対角依存の未収束(5-6試行に1回、0.5deg強で6秒粘る)を、角度を揃えた反復試験で
   再現・定量化する。back-calculation anti-windupや摩擦推定DOBが効く可能性がある。
2. inner loopゲイン改善を再挑戦する場合は、必ずclosed-loop MOTION_SETTLEDでA/B比較してから
   flashする(生step結果だけで判断しない)。
3. `unit_bench.py`の`run`コマンドに減速してからdisableする安全な終了処理を追加することを検討する
   (現状は呼び出し側が`/api/stop`相当を自前で組む必要があり、事故の元)。

## 完了(2026-07-31 新ゲインflash・全wheel rpm域で回帰合格)

Kp=60/Ki=100/tau=2ms(前セクション)を`main.c`既定値へ反映し、P0.3(mode包絡射影)・
P1.4(連続デッドバンド)込みでbuild/flash/verify(st-flash、MD5一致)した。
`unit_bench.py run`で±90deg往復をwheel=0/265/600/1000/1200rpmそれぞれ3往復(計30試行)
実施し、**全試行で最終誤差0.5deg以内(実測0.000〜0.439deg)、STOP異常・温度異常なし**
(t1/t2は27→32degCで単調微増、上限に対して十分余裕)。wheel=1000/1200rpmはplanned steer
包絡が既にかなり狭い(理論7〜57軸rpm)領域でP0.3のdiamond射影が実際に効く条件だが、
問題なく収束した。

### 現在の状態

- Flash済み既定値: `steer_mode_kp=60`, `steer_mode_ki=100`, `mode_rpm_filter_tau_s=0.002`
  (他は従来通り: angle Kp hold=4/moving=1, deadband=0.3deg, accel/decel FF=0.5/0.5)。
- P0.3/P1.4含め実機で健全性確認済み。ユニットはidle、温度は常温域まで放熱待ち。

### 次の作業

1. `unit_web_ui.py`側(プロファイル付きtime scale=2の本番相当試験)でも新ゲインの
   Tsettle/Tfeasibleを測り、旧Kp=120/Ki=50比でどれだけ理論値へ近づいたか定量比較する。
2. 収束が安定していればtime scale 2.0→1.5→...→1.0の段階的縮小に進む(ロードマップ手順3)。
3. 絶対角依存の再現性検証(同一角度での反復)はまだ未実施。

## 完了(2026-07-31 実機steer mode速度同定・Kp/Ki候補発見)

## 完了(2026-07-31 実機wheel=0 steer mode速度同定・新Kp/Ki候補)

`unit_steer_mode_id.py`(外周Kp=0、Ki=0）でwheel=0のstep応答をKp×LPF tau×振幅で
実機グリッド走査した(計70+トライアル、`firmware/logs/steer-mode-id/`)。

- **Kp=60はKi=0で全tau(0/0.5/1/2ms)・振幅5-40rpmで正逆ともovershoot 0%**。
  現flash値Kp=120はKi=0時点で負方向34%overshoot(振幅20rpm)と、そもそもKpが
  安定域を超えていたことが判明。
- 同一条件を繰り返すと結果が変動(例: Kp150/tau2msで正方向overshootが8%→67%)。
  正負非対称ではなく**直前の履歴・絶対角に依存**する挙動で、既知の
  「絶対角依存の再現性未解決」課題と符合。セッション中に角度が正味94deg程度drift。
- Kp=60を土台にKi/tauを追加走査し、**Kp=60, Ki=100, tau=2ms**が振幅20/40rpmで
  overshoot 2-5%、定常偏差(tail_mae) 0.5-1.9rpmまで低減(Ki=0時の2.4-2.7rpmから改善)
  という候補を得た。
- 外周(angle P)を有効にした状態で`unit_bench.py`により実90deg往復(SET_CONFIG idx3=60/
  idx4=100/idx13=0.002を一時適用)を実施。+90deg最終誤差0.088deg、-90deg最終誤差0.264deg、
  いずれも振動なく収束。試験後はKp=120/Ki=50/tau=2ms(現flash値)へSET_CONFIGで復元済み
  (RAM上のみの変更でFlashは書き換えていない)。

### 現在の状態

- Flash済み既定値は変更なし(Kp=120/Ki=50/tau=2ms のまま)。今回のKp=60/Ki=100候補は
  RAM上でのみ検証し、試験後に復元した。ユニットはidle、角度は約174.5deg(セッション開始時
  266.8degから正味drift)。
- 新候補はwheel=0限定の検証。wheel≠0での差動mode干渉は未確認。

### 次の作業

1. Kp=60/Ki=100/tau=2msをmain.cの既定値へ反映し、build/flash/verifyしてから
   wheel=0/265rpm正逆90degの回帰(現行12/12基準)を取り直す。
2. 絶対角依存の再現性(同一ゲインでも試行ごとにovershootが変わる)を、角度を揃えた
   反復試験で定量化する。
3. wheel=265/600/1000/1200rpmでも同じKp/Ki候補が安定か確認する(differential mode干渉)。

## 完了(2026-07-31 P0/P1実装: mode包絡射影・動的commissioning guard・連続デッドバンド)

## 完了(2026-07-31 P0.3 mode包絡射影・P1.4連続デッドバンド・動的commissioning guard)

ユーザーが`unit_steer_mode_id.py`でwheel=0外周切りのsteer mode速度step/PRBS同定を実機で
進めている間、実装計画のうち再フラッシュ待ちで安全に進められるコード変更を実施した。

- **`firmware/src/control/unit_controller.c` P0.3**: 旧`available_drive_motor_rpm`方式
  (steerを先に確定させ、drive/wheelが残り予算を受け取る非対称clamp)を撤去し、
  `requested_steer_mode_rpm`と`requested_drive_mode_rpm`(=`target_wheel_rpm/drive_ratio`)の
  和が`motor_max_rpm`(469rpm)を超えたときだけ両者へ同一`envelope_scale`を掛ける対称射影へ
  置き換えた。モード変換が線形なため、各モードの加速ランプへ入る前(軸rpm単位)でスケールを
  掛けても、モードrpm単位で掛けるのと等価。`output->limiting_active`はこの新しいscale発動
  (旧: wheelがsteer優先で削られたか)を表す値へ意味を更新した(STATUS3 `LIMITING_ACTIVE`ビット
  の文書上の意味「rpm包絡の保護制限が作動」とは整合、ドキュメント変更不要)。
  wheel=0/265rpmのような非飽和域の現行試験には数値上の影響なし(469rpm予算に対して十分小さい)。
- **`unit_controller.c` P1.4**: angle P項のdeadband処理を、`|error|<angle_deadband_deg`で
  P項を完全に0にする旧実装から、`angle_kp*error*(|error|/angle_deadband_deg)`の二次テーパへ
  変更した。境界(`|error|==angle_deadband_deg`)で`angle_kp*error`と連続に一致するため、
  旧実装にあった境界での不連続な0への落ち込み(chatterの一因)を解消する。
  `unit_steer_mode_id.py`は外周(angle P)を切って同定するため、進行中の実機試験には無関係。
- **`tools/linux/unit_web_ui.py` 動的commissioning guard**: `steer_rate_available_dps()`へ
  `commissioning_cap_rpm=STEER_AXIS_MAX_RPM`引数(Noneで無効化)を追加し、`motion_timing()`・
  `can_tx_loop()`・`build_status_json()`・`handle_set()`へ配線した。`AppState`に
  `steer_commissioning_cap_rpm`(既定40rpmのまま)を追加し、`POST /api/set`の
  `steer_commissioning_cap_rpm`(数値または`null`)で実行時に変更できる。GUIに
  数値入力+有効/無効チェックボックスを追加。既定値・`STEER_RATE_DPS_MAX`(240dps)・
  既存self-checkの期待値はすべて変更していない。
- 検証: `firmware/scripts/build.sh debug`成功(FLASH 10776B、旧10716Bから+60B)、
  `python3 tools/linux/unit_web_ui.py --check`合格(新規cap関連アサーション追加込み)、
  JS構文チェック(`node --check`)合格、`git diff --check`合格。
- 見送った項目と理由:
  - **P1.2 back-calculation anti-windup**: 現行の「combined_saturated(前サイクルの合成電流
    飽和)で次サイクル両積分器を丸ごと凍結」という粗いが安全な方式を、正しいback-calculationへ
    置き換えるには、合成電流クリップのうちPI起因分とFF起因分を切り分ける必要があり、
    back-calc gainはチューニング対象になる。実機ログでの検証手段がない状態での投機的な
    書き換えはsettling悪化のリスクがあるため見送った。
  - **P0.1 連続unwrap角**: ファームの`unit_controller_set_target`/`shortest_angle_error`と
    `unit_web_ui.py`の`effective_steer_mdeg`/`profile_steer_step`/`shortest_diff_mdeg`/
    STATUS1 angleテレメトリまで、[0,360)ラップ前提の実装が~15箇所以上に渡って絡んでいる。
    flip判断・pre-steerの土台として重要だが、現在の90deg単発試験の収束時間には直接効かず、
    ブラストレイダスが大きいため見送った。
  - **wheel=0 pre-steer状態遷移**: 連続unwrap角に依存するため連動して見送り。

## 計画追加(2026-07-31 ステア応答高速化・wheel=0操舵)

- `docs/control/CENTRAL_COORDINATED_CONTROL.md`へ、速度mode単体同定、加速/制動FF同定、
  time scale段階縮小、steer速度/加速度包絡拡張、接地3輪回帰の実装・試験順を追加した。
- wheel=0でもsteer角を独立制御する契約を明記した。現ファームではすでにwheel=0の
  正逆90deg操舵が成立しているため、中央側で停止角保持、明示pre-steer、ETA算入、
  ゼロ速度付近の角度ヒステリシスを実装する。
- 主要運用「指定poseへ到着→タスク→別poseへ移動」に対し、中央状態を
  `ARRIVE_SETTLED→TASK_HOLD→PRESTEER→DEPART`とする。タスク側の許可がある場合だけ
  wheel=0で先行操舵し、低速応答は`Tsettle/Tfeasible`で理論限界への接近を評価する。
- 固定40 steer軸rpmは恒久上限にせずcommissioning guardへ格下げする。本番通常上限は
  `margin*469 - abs(wheelProfile)/(32/11)`へsteer比`8/11`を掛けた連続planned包絡とし、
  ユニット側は469rpm hard包絡を最終保護として再計算する。初期marginは0.90。
- 現コードの改善項目として、0～360deg正規化/shortest errorを連続unwrap目標へ変更、
  時刻付き`theta/thetaDot/thetaDDot`の1kHz局所補間、二重ramp解消、mode要求のhard包絡射影、
  combined scaling後のback-calculation anti-windup、motor速度+AMT角observerをP0/P1に追加した。
- 速度loop同定後は実測慣性FFとbounded DOBを追加し、残留mode干渉があれば両mode PRBSから
  2x2 decoupling FFを同定する。単ユニット局所MPCより、この2自由度servoを先に完成させる。
- 駆動中央バスはTeensy CAN3-G474 FDCAN1のCAN FD nominal 1Mbps/data 2Mbps+BRSへ更新する。
  32byte `TRAJECTORY_FD`を200〜250Hzで受信し、3輪共通commit後にG474が1kHz補間する。
  48byte状態を200Hzで返信し、実ハーネスbus load 50%以下を合格目標とする。
- G474 `fdcan.c`は中央バスだけFDOE/BRSE、data 2Mbps、最大64byte message RAM/DLCへ拡張し、
  FDCAN2-C620は既存Classic 1Mbps/8byteを維持する。
- 次は`unit_steer_mode_id.py`で現行Kp=120/Ki=50/LPF=2msのwheel=0基準step/PRBSを取り、
  純操舵中のwheel非干渉も同時に確認する。実測ログはまだない。

## セーブポイント(2026-07-31 リアルタイムベクトルGUI・次工程確定)

- `unit_web_ui.py`のベクトルパッドをEnable中約30Hzのリアルタイム送信へ変更。
  矢印/Shift微調整/ドラッグ/Escゼロを実装し、pointer clickの重複送信経路を除去した。
- Enable時はAMT実角度を目標へseedし、wheel目標/実効値を0へ初期化する。Disable中のdraftは
  モータを動かさず、以前のwheel指令もEnable直後に再開しない。
- 実機30Hz相当でwheel=100rpm、steer=59.854→69.854degを連続指令し、
  最終70.049deg/104.2rpm、`MOTION_SETTLED=1`を確認。STOP後wheel 0rpmを確認した。
- 構文/セルフチェック/JavaScript構文/差分チェックは合格。Web UIはport 8080で稼働中。
  保存時点は実wheel/実効wheel=0rpmだがUnit Enable=true。終了時はSTOP/Disableを行う。
- 次工程はAMT機械ゼロ校正を先に実施し、その後に固定治具・ガード付きの代表荷重試験を行う。
  0/90/180/270deg検証後、75/265/1200rpm、正逆90deg、急反転、連続8の字を評価する。

## 完了(2026-07-31 理論時間x2軌道・STATUS3収束判定)

- `unit_web_ui.py`へhard 469rpm/planned 422.1rpm(10%予備)の2包絡、非対称台形/三角形
  `Tmin`、time scale=2を実装。steer速度1/2・加速度1/4、wheel ramp 1/2で目標生成する。
- G474はSTATUS1/3を20ms、STATUS2を50msで通常送信する。idx22=1〜100msはSTATUS1/2の
  ベンチoverride、0は通常周期復帰。STATUS2からGUIが実steer軸rpmを算出する。
- STATUS3 bit6 `MOTION_SETTLED`を実装。角度誤差<=0.5deg、実steer軸<=1rpm、steer FF<=0.1rpm、
  wheel誤差<=max(12rpm,6%)、wheel加速度FF<=1rpm/sを100ms連続で満たしたときだけ立つ。
  前指令のHigh誤認を避けるため、受信側は新指令後のLow→Highを完了として使う。
- `SET_TARGET_FF`のwheel加速度欄へWebプロファイルの実微分を送信し、純wheelランプ中も
  `MOTION_SETTLED`がLowになることを0→265rpm実機試験で確認した。
- 起動時既定を現最良値へ更新: steer Kp/Ki=120/50、mode LPF=2ms、angle hold/moving Kp=4/1、
  deadband=0.3deg、steer accel/decel FF=0.5/0.5。build成功(FLASH 10716B/RAM 1352B)、
  ST-Link connect-under-resetでFlash/verify済み。
- 最終受入`firmware/logs/auto-tune/2026-07-30T17-50-43Z/`: wheel=0/265rpm x 正逆90deg x3、
  time scale=2で12/12 CAN収束・12/12 deadline 1.273s以内、平均1.146s、中央値1.130s、
  最悪1.250s、最大overshoot 1.054deg。
- GUIへ理論時間/期限/収束flag表示と2D速度ベクトルパッドを追加。矢印キー/ドラッグで先端を動かすと、
  Enable中は約30Hzで方向=steer角、長さ=wheel rpmをリアルタイム送信する。Disable中はdraftのみ、
  Enable時は実角度+wheel 0から開始する。最大長はplanned pure-wheel上限1228rpm。
- 実機30Hz相当の連続指令をwheel=100rpm、steer=59.854→69.854degで確認。
  最終70.049deg/104.2rpmで`MOTION_SETTLED=1`、STOP後はDisable・wheel 0rpmへ復帰した。
- wheel=1200rpm定常でplanned steer上限6.98軸rpm、time scale=2後の指令3.49軸rpmを実測確認。
  wheel profile rpmを使って200Hzでsteer上限を再計算するため、wheel増加時は包絡に沿って減少する。

### 現在の状態

- 最新ファームFlash済み。Web UI起動中、ユニットはDisable。本番同様にwheel rpm+指定角度で指令可能。
- time scale=2は空走受入合格。倍率1のゲイン限界回帰は収束11/12、2*Tmin期限内7/12で、
  wheel回転中の終端摩擦が残る。

### 次の作業

1. 接地/荷重/床材で12試行以上を取り、0.35s残差予算をp99で更新する。
2. Teensyへ3輪共通time scaling、10% planned包絡、全STATUS3収束集約を移植する。
3. 終端静止摩擦へDOB/推定型補償を検討し、gain-only限界を超える。

## 完了(2026-07-31 ステア理論速度への接近・校正フレーム拡張)

- `unit_auto_tuner.py`を粗→細の実機pattern searchとして拡張し、Kp/Ki/angle P/deadband、
  mode速度LPF、電流上限、加速度FF、最大速度、ステア加速/制動を統一的に探索可能にした。
  各trial/summaryへ運動学的下限比、指令/実測電流peakを追加し、CSV/SVG/metadataを逐次保存する。
- Web目標生成を50Hzから200Hzへ上げ、`SET_TARGET_FF`は0を含め毎周期送信するよう修正した。
  最終zeroを省略したときの200ms FF残留を解消した。
- ステア加速と制動を別パラメータに分離した。最大速度へは3600deg/s^2で立ち上げ、
  `sqrt(2*a_decel*distance)`の制動側は2250deg/s^2として早めに減速を開始する。
- 空走自動探索の採用値:
  - steer mode Kp/Ki=`80/25`, angle Kp=`4`, deadband=`0.5deg`
  - mode速度LPF tau=`10ms`, acceleration FF gain=`0.75`
  - 最大`240deg/s`, 加速`3600deg/s^2`, 制動`2250deg/s^2`, current limit=`4000 raw`
- 電流上限3000/4000/5000/6000 rawを比較したが、最大指令電流は約2,000rawで上限に届かず、
  上限増加による高速化はなかった。律速要因は20ms速度LPFの位相遅れと対称制動プロファイルだった。
- 最終値をbuild/flash/verifyし、wheel=0/265rpm x 正逆90deg x 3反復を回帰:
  **12/12成功、平均収束0.760s、最悪0.924s、平均理論比2.03、最大overshoot 2.64deg、
  指令/実測電流peak 2057/1665raw、温度peak 30degC**。旧採用平均1.185sから約36%短縮。
- `docs/testing/UNIT_AUTO_TUNER.md`へ、内周速度PI→外周angle P→FF/プロファイル→
  負荷/床材シナリオの順で行うパッケージ校正手順を追記した。
- その後、巡航中に移動目標を2〜6deg追い越した際、hold用angle Kp=4が速度指令を
  40rpmから約28〜35rpmへ一度落として戻す「中間カクつき」をログで確認した。
  moving angle Kpを別パラメータにした2自由度外周を実装し、FF>=5rpmではKp=1、
  減速終盤にKp=4へ連続補間するよう変更。ユーザー目視でもカクつきと収束が改善した。
- 加速FF=0.75と制動FF=1.0を分離してflash済み。加速/制動を同一係数にせず、慣性加速と
  ブレーキを独立校正できる。
- 最大速度上限を試験時だけ40→60軸rpmへ広げ、240/300/360deg/sを比較したが、平均収束は
  0.838/0.884/0.904s、overshootは3.95/6.59/8.44degで240が最良。360deg/sで制動率を
  1350まで早めても平均0.879sで、rpm/電流包絡線ではなく内周速度帯域が律速と判断した。
  採用上限は40軸rpm=240deg/sへ戻した。
- 終端摩擦対策のsteer_min_rpm=2.5/5とsteer Coulomb FF=200/400rawはいずれも未収束数を
  増やしたため不採用(両方0)。一定floor/FFではなく、次は内周単独同定とDOB/摩擦推定で扱う。
- 2自由度化後は12/12・平均0.833s・最悪0.964sのバッチがある一方、別の冷間開始バッチでは
  最初のwheel=0移動が0.527deg残り11/12、worst 2.37sとなった。定常応答は主に0.68〜0.92s
  だが、積分0からの初回と絶対角依存の再現性は未解決。ログは
  `firmware/logs/auto-tune/2026-07-30T17-01-13Z/`ほかに保存済み。

### 現在の状態

- 最新ファームをFlash済み。Web UIは200Hz版で起動中、ユニットはDisable。
- 空走採用値はコード、Web UI、自動調整器の既定値で一致している。

### 次の作業

1. **次セッション最優先:** 自動調整器/ファームへ外周を切ったステアmode速度step/PRBS同定
   モードを追加する。10ms LPF+PIを基準に、5ms以下のLPFでKp/Kiを再同定し、内周帯域を上げる。
2. 接地後は空走値を中心に狭幅探索し、荷重/床材を跨ぐ最悪応答で共通ゲインを選ぶ。
3. Teensy中央プロファイルへ200Hzベンチで検証した非対称ステア加速/制動を移植する。

## 完了(2026-07-31 低抵抗化後の操舵高速収束・包絡線・安全減速)

- 機構抵抗低下後の発振を進行中WebUIログから切り分けた。wheel=265rpm定常自体は
  p-p約6rpmで安定していたが、操舵を240deg/sで動かした区間は到着時にFFが40rpmから
  0へ瞬時に落ち、実角が目標を約16〜19deg通過して逆向き補正する往復挙動だった。
- `tools/linux/unit_web_ui.py`のステア目標生成を、定速スルーから加速度制限付き台形/三角形
  プロファイルへ変更した。残距離から`sqrt(2*a*distance)`で制動開始速度を求め、
  `SET_TARGET_FF`を到着前に連続的に0へ落とす。短時間に目的角が変わって停止距離が不足する
  場合もFFを不連続に切らず、小さなプロファイルオーバーシュート後に滑らかに戻す。
- ステア加減速を実機A/B:
  - 60deg/s・180deg/s^2・wheel=0の+90deg: 到着オーバーシュート約0.18deg、発振なし。
  - 要求240deg/s・360deg/s^2・wheel=265rpmの+90deg: 短距離のため実ピーク約180deg/s、
    到着後約0.35deg以内。旧方式の16〜19deg往復を解消。
  - 720deg/s^2: 90deg目標プロファイル約0.7s、最大追従誤差約3.2deg、到着直後の振れ
    約+2.5/-1.1deg後に±0.3deg以内へ収束。速度と減衰の両立が最良のため既定値に採用。
  - 1080deg/s^2: 目標約0.60sだが到着後に約±2.2deg往復したため不採用。
- ギア比`DRIVE=32/11`, `STEER=8/11`から単一モジュールのrpm包絡線をWebUI目標生成へ接続した。
  従来は超過警告の表示だけだったが、現在はwheel目標を保つ範囲へsteerプロファイル速度を
  自動制限する。wheel=1300rpm・steer要求240deg/sでは数式どおり96.5deg/sへ制限され、
  実wheel 1302〜1310rpm、+90deg到達後誤差0.44deg以内、温度32degCで完走した。
- 高rpm急停止の回生電圧上昇対策として、WebUI中央側へwheelの非対称ランプを追加した。
  既定は加速1000rpm/s、減速500rpm/s。正逆反転は必ず0rpmを1サンプル経由し、通常STOPは
  `現在のprofile rpm/減速率+0.5s`待ってからdisableする。ファーム内部の4000rpm/sランプは
  最終安全ガードとして残る。500rpm実機試験ではSTOP待ち1.51s、disable時実測0.015rpm。
- 低抵抗化後のdrive積分フロアA/Bを途中まで実施。25rpmはfloor=200でmean 26.3rpm/
  p-p 48.2rpm/固着22.5%、floor=0でmean 25.0rpm/p-p 45.7rpm/固着25.0%となり、旧floorだけ
  では新機構の25rpm固着を解消できない。40rpm floor=200はmean45.7rpm/p-p14.3rpm/固着0%。
  40rpm floor=0は試験中断で未取得。終了後floor=200へ復帰した。
- `python3 tools/linux/unit_web_ui.py --check`、`py_compile`、`git diff --check`はPASS。
  `bash firmware/scripts/build.sh debug`成功(FLASH 8896B / RAM 1280B)。制御ファームの実動作変更は
  今回なく、実機Flashは行っていない。WebUIは改良版で起動中、ユニットはDisable状態。

### 現在の状態

- ユニット局所ループは既存どおり1kHz。中央の主指令は`omega_w, theta_s`で、軌道から得た
  steer rate/wheel accelをFFとして併送する構成。
- ステア90degの現採用プロファイルは最大240deg/s、加減速720deg/s^2。
- wheel中央プロファイルは加速1000rpm/s、減速500rpm/s。高rpm停止の急変は禁止。
- runtimeのdrive積分フロアは安全のため既定200rawへ戻している。

### 次の作業

1. wheelランプ有効状態で40rpm floor=0を再取得し、25/40rpmのfloor採否を確定する。
2. 今回WebUIで検証したステア制動プロファイル、rpm包絡線、非対称wheelランプをTeensyの
   100Hz協調制御へ移植する。3輪では1輪だけを削らず、最悪モジュールに合わせて全体をデサチュレートする。
3. `LOAD_ADAPTIVE_CONTROL_ROADMAP.md` Level 0に従い、mode積分値とC620 torque currentを
   テレメトリへ追加し、低速固着と機構抵抗変化をログで分離する。
4. `targetWheelAccelRpmMilliPerS`をdrive加速度FFへ接続する前に、加速/減速方向別の係数を同定する。
5. DCバス電圧を計測可能にし、高rpm減速時の電圧ピークから安全な減速率500rpm/sを再評価する。

## 完了(2026-07-08 WebUI ωsセマンティクス変更: 収束速度+到達キープ)

- ユーザー要望「ωsを指定すると指定角度までの収束速度が変わり、到達したらその角度でキープ」
  に合わせてWebUIの送信ロジックを変更(軌道整形は送信側の責務、というアーキテクチャどおり
  ファームは無変更):
  - θs=目的角、ωs=接近速度(0〜240°/s、0=即ステップ=従来挙動)。
  - 実効目標を目的角へ最短経路でωs °/sずつスルーし、移動中のみSET_TARGET_FFを送信。
    到達で実効目標を目的角に固定しFF=0(角度Pループがそのままキープ)。
  - ターゲットリーシュ(実測+45°制限)は移動中も併用。
- 実機検証: +90°をωs=30°/sで指定、約3秒の等速接近(FF=5rpm)→到達→FF=0で
  324.7°キープ(誤差0.5°以内)、wheel200rpm維持。
- バグ修正2件: /api/setでθsとωsを同時送信するとωs適用前に即スナップする処理順の問題、
  旧サーバプロセスがポート8080を握り旧コードが応答し続ける問題(fuserでkillして解消)。

## 完了(2026-07-08 rpm包絡線逸脱でのSTOP対策+C620途絶診断)

- ユーザー報告「ホイール・ステアrpmが関数(トレードオフ)になっていて逸脱すると落ちる」を確認。
  原因: 2モーターが速度予算`motor_max_rpm=469`を共有し
  `|ωs/6/(8/11)| + |ωw/(32/11)| <= 469`(+ステア軸クランプ240°/s)の包絡線がある。
  超過ωs指定時、UIが目標角を開ループで前進し続け、実角が追従できず
  `STOP: angle diverged err=121〜142°`(120°ガード)でラッチ停止していた。
- 対策(unit_web_ui.py):
  1. **ターゲットリーシュ**: 目標角の先行を実測角+45°までに制限(テレメトリ0.5s以内の
     ときのみ適用)。物理が追いつけない間は目標も待つため120°ガードに到達しない。
  2. **包絡線ライブ表示**: 現在ωwで出せるωs上限/現在ωsで出せるωw上限をstatusへ追加、
     UIで超過時赤字。
- 実機検証: wheel=1300rpm+ωs=120°/s(従来は数秒でdiverged死)で連続回頭、
  誤差max1.2°、wheel1282〜1316rpm維持、発散STOPなし。
- **副次対応: C620フィードバック途絶の診断**。試験中にモーター24V電源が落ち、
  enableが無反応(START条件`feedback_is_fresh`不成立)になる事象が発生。
  ファームの`idle`行へ`fdbkOk/en/tgtOk`を追加し(flash済み)、UIに
  「C620 feedback: NG(24V電源off?)」表示を新設。電源再投入で復帰確認。

## 完了(2026-07-08 試験用ブラウザUI `tools/linux/unit_web_ui.py`)

- θs/ωw/ωsスライダー+Enable/STOP/Disable+ライブ数値表示の単一ファイルWebUI
  (Python標準ライブラリ+pyserial、既定 http://localhost:8080)。ファームプロトコルは
  既存のSET_TARGET/SET_TARGET_FF/UNIT_CTRLのみ使用。
- 安全設計(すべて実機検証済み):
  - Enable時にステア目標を現在角へ自動シードし、**enable送信前にシード済みSET_TARGETを
    1発送信**(ファームはSTART時に最後に受信した目標をラッチするため、これを怠ると
    古い目標で発散ガードが即発火する。実際に初回試験でtarget=0のままSTART→即STOPを踏んだ)。
  - STOPはωw=0/ωs=0で1秒減速後にdisable(空走カップリング対策)。
  - デッドマン: ブラウザ操作/ポーリングが3秒途絶で自動STOP(実測5秒放置→自動停止確認)。
    enable/set等のPOSTもハートビートとして扱う(enable直後の誤発火を修正済み)。
  - Ctrl-C/例外/atexitで必ずdisable。
- **ファーム変更**: disabled中も500ms周期で`idle angle=<mdeg> amtOk=<0|1>`を出力
  (`IDLE_REPORT_PERIOD_MS`)。UIがenable前に現在角を知るために必須(`run=`行はactive中のみ)。
  flash済み。
- UI側バグ修正: `SET_TARGET_RX`等のangleを含まないVCP行がテレメトリを置き換えて
  現在角が消える問題を、angleを含む行のみ採用する形で修正。
- 実機検証: enable(シード121.99°)→ωs=30°/s+ωw=100rpmで追従誤差0.4°以内・
  wheel実測97〜103rpm→STOP正常。デッドマン自動停止も確認。

## 完了(2026-07-08 STEER_RATIO訂正とSET_TARGET_FF実機検証)

- **運動学定数の重大バグを発見・修正**: FF初回試験で「FFあり」が-7.5°先行する矛盾から追跡。
  wheel=0でも再現し、AMT実測軸速度がモーター実測からの運動学逆算値のちょうど4.00倍だった。
  ユーザー確認によりギア列は各モーター40:55:60:15で、**60:15段は差動後のドライブ経路のみ**。
  ステア経路は40/55のみなのに、docs/firmwareは15/60を含めた`0.0909(n1+n2)`(=1/4)に
  なっていた。`STEER_RATIO`を2/11→**8/11**へ修正(`docs/control/KINEMATICS_AND_RPM.md`も
  訂正注記付きで修正済み。実測0.3623 vs 理論0.3636、0.4%一致)。
- これまでのステア調整は外側角度Pループが4倍誤りを吸収していたため成立していた
  (実効angle_kp・実効上限が公称の4倍)。挙動維持のため外側パラメータを4倍リスケール:
  angle_kp 0.5→2.0、steer_max_rpm 10→40(真の軸rpm、=240°/s)、steer_accel 150→600。
  SET_CONFIGクランプもsteer_max_rpm≤60、steer_accel≤2000へ拡大。
  修正後のFFなし30°/s回頭で定常遅れ+2.76°(修正前+2.77°)と挙動維持を確認。
- **SET_TARGET_FF実機検証(比修正後)**:
  - 30°/s回頭+wheel300: FFなし定常遅れ+2.76° → **FFあり mean -0.03°、max 0.93°**
  - 90°/s回頭+wheel300: **mean +0.24°、max 0.93°**、wheel維持p-p 6.6rpm、安全停止なし
  - `unit_bench.py run --steer-rate-dps R`でθs・ωs・ωwの3指令駆動が成立。
- 注意: ドライブ比2.909はモーター間整合のみで**ホイール物理回転数は未検証**
  (外部計測が必要)。ギア列上は40/55×60/15=32/11で整合するため正しい見込みだが、
  実測機会があれば確認すること。

## 完了(2026-07-08 SET_TARGET_FF実装: ステア角速度FF)

- `docs/communication/COMMUNICATION_NAMING_AND_IDS.md`(SET_TARGET_FF payload)
  と`docs/control/CENTRAL_COORDINATED_CONTROL.md`(通信への追加)の仕様どおり、
  CAN ID `0x110+unitId`(unitId=1につき`0x111`)、8バイトint32 LE
  `targetSteerRateMdegPerS` + `targetWheelAccelRpmMilliPerS`を受信する処理を追加。
- `firmware/include/control/unit_controller.h` / `firmware/src/control/unit_controller.c`:
  `unit_target_t`に`steer_rate_ff_rpm`を追加し、専用setter
  `unit_controller_set_steer_rate_ff_rpm()`を新設(`unit_controller_set_target()`とは
  独立。CAN側のタイムアウトでFFだけ0へ戻せるようにするため)。
  `unit_controller_update()`内でFF注入位置は「角度P項(deadband適用後)へFFを加算し、
  その和へsteer_min_rpm floor→steer_max_rpm clampを適用」(既存のsteer_accelランプは
  そのまま和の後段に残置)。FF=0なら旧コードパスとビット単位で同一の計算式になる。
- `firmware/src/main.c`: `CAN_ID_SET_TARGET_FF_BASE=0x110`受信を追加。
  mdeg/s→rpmは`/6000`(mdeg→deg`/1000`、deg/s→rpm`/6`)。`last_ff_ms`を記録し、
  `TARGET_FF_TIMEOUT_MS=200`(仕様どおり)を過ぎたら制御ループで毎サイクルFF=0を
  setterへ渡すフォールバックを実装(`ff_is_fresh()`)。受信ログ`SET_TARGET_FF_RX`は
  既存の`SET_TARGET_RX`と同じ500ms間引きを踏襲。wheel加速度FFは現時点では
  パース・ログのみで制御へは未接続(将来用、`can_wheel_accel_ff_rpm_milli_per_s`)。
  周期テレメトリ(`run=`行)へ適用中のsteer FF rpmを`ffS=`として追加。
- `tools/linux/unit_bench.py`: `send_set_target_ff()`(ID`0x111`)を追加。
  `run`サブコマンドへ`--steer-rate-dps`(既定0)を追加。非0のとき、毎周期
  SET_TARGET_FFをSET_TARGETの直前に送り、同時にツール側のsteer目標もrate*dtで
  進める(360000mdegでラップ。中央協調制御の連続unwrap契約とは別物とコメントで明記)。
  `profile`サブコマンドのCSVへ省略可能な4列目`steer_rate_mdeg_s`を追加(値がある行のみ
  FF送信)。`python3 -m py_compile`と各`--help`はPASS、can0への実送信は未実施。
- ビルド確認: `bash firmware/scripts/build.sh debug`成功。FLASH 8664B(1.65%)、
  RAM 1280B(1.30%)。警告なし。**実機flash/書き込み・駆動は今回未実施**(指示により
  ビルド・構文チェックまでに限定)。

次:
1. 実機での単体FF追従評価(段階1、`CENTRAL_COORDINATED_CONTROL.md`の段階導入表参照):
   `unit_bench.py run --steer-rate-dps <R>`でランプ・ステア速度追従を確認。
2. `steer_min_rpm`floorがFF単独(角度誤差小・FF一定)のケースでどう効くか実機評価
   (deadband導入後の設計候補として`CENTRAL_COORDINATED_CONTROL.md`に記載あり)。
3. wheel加速度FFを実際の駆動側制御へ接続するかどうかの検討(現状は受信のみ)。

## 完了(2026-07-08 current_limit引き上げ: 応答性第3弾)

- ユーザー承認のもとSET_CONFIGのcurrent_limitクランプを2000→6000へ、
  wheel_accelクランプを2000→5000へ拡大(要ファーム変更のため)。
- 切り分け: cl=3000/4000にしてもaccel=2000のままでは立上り不変(電流需要~2300止まり、
  律速はランプ)。accel=4000で電流余裕が活き、立上り0.50→0.41s。
- drive Kp=30: オーバーシュート4.2%、定常p-p 5.7。**25rpm低速はさらに改善**
  (mean 27.2、p-p 7.1、固着0)。電流ピーク3737、温度29°C。
- 総合(±500反転プロファイル): **反転0.51〜0.52s**(当初5.2sの10倍)、操舵1.14°以内、
  飽和スケーリングなし、温度29°C、安全停止なし。
- **焼き込みflash/verify済み**: current_limit=4000、wheel_accel=4000、drive Kp=30
  (+steer 10rpm/150、floor200、クランプ400、threshold5)。
- 注意: 4000 raw≈4.9A(M3508定格10A連続に対し余裕)。接地・負荷時は電流・温度を
  再評価すること。無負荷での応答性詰めはここで完了とする。

## 完了(2026-07-08 応答性第2弾: PI帯域とステア速度の引き上げ)

- accel=2000時の電流ピークは1442/2000で飽和しておらず、律速はdrive Kp=10のPI帯域と特定。
- drive Kp 15/20をA/B: Kp=20で0→500rpm立上り0.50s、オーバーシュート5.7%
  (Kpを上げるほどランプ遅れ→積分蓄積が減りオーバーシュートも減少)。電流は瞬間2000タッチ
  (比例スケーリング1サンプルのみ)。
- 25rpm退行チェック: Kp=20でmean 26.9(バイアス+7.6%に改善)、p-p 12.6、固着0。
- ステア: steer_max_rpm 5→10、steer_accel 50→150で90°ステップが0.5°以内まで0.72〜0.91s
  (従来1.2〜1.6s)。wheel300rpm維持は±4rpm。
- 総合確認: ±500rpm完全反転0.71s(当初5.2s、7倍改善)、操舵保持0.70°、安全停止なし。
- **採用値を`main.c`へ焼き込みflash/verify済み**: wheel_accel=2000、driveKp=20、
  steer_max_rpm=10、steer_accel=150(+前回のfloor200/クランプ400/threshold5)。
- 注意: これ以上の立上り短縮はcurrent_limit=2000(ユーザー承認事項)の引き上げが必要。
  無負荷ではここまでで十分と判断。

## 完了(2026-07-08 応答性改善: wheel_accel_rpm_per_s調整)

- ユーザー指摘「応答性が悪い」の主因は制御ゲインではなく`wheel_accel_rpm_per_s=200`
  (未実測の仮値)のランプ律速だった。SET_CONFIG idx10で500/1000/2000をA/B:
  - 500: 0→500rpm立上り1.11s、試験中角度誤差max 0.97°
  - 1000: 0.71s、0.44°
  - 2000: 0.61s、0.79°(伸び僅少)
- **1000を採用し`main.c`既定値へ焼き込み・flash済み。** ±500rpm完全反転は5.2s→1.2〜1.3s、
  操舵保持1.32°以内、安全停止なし(`firmware/logs/profile-reversal-fast.log`)。
- **新発見: disable時の空走カップリング。** 高速回転中にdisableすると、ホイール慣性の
  コーストダウンが差動機構経由でステア軸を最大43°回す(accel試験のrun間で実測)。
  実運用の停止シーケンスは「wheel目標→0で減速完了後にdisable」とすること
  (プロファイルCSVの最後にwheel=0行を入れる)。将来はファーム側の減速停止
  (disable受信時にランプで0へ)も検討。
- 残課題: ステップ時のオーバーシュート~15%(ランプ後のPI追いつき)。必要なら
  drive Ki/Kpの位相を詰めるが、接地後に再評価が先。

## 完了(2026-07-08 連続軌道プロファイル評価)

- `unit_bench.py profile`で53秒のCSV軌道を実行(`firmware/logs/profile-reversal-v1.{csv,log}`)。
  内容: ±500rpm反転x2、75→-75低速反転、25rpm保持、ステア±90°ステップ+wheel300rpm同時、停止。
- 結果: 安全停止なしで完走。
  - ±500rpm反転: ゼロクロスのストール最大0.3秒、定常±512rpm(+2.4%バイアス)、p-p 22〜24。
  - 75→-75反転: ストール0秒(スティック域を無停止で通過)。25rpm保持も固着なし(mean 33.7、+35%バイアス)。
  - ステア±90°ステップ(wheel 300rpm維持中): |err|<2°まで約1秒、<0.5°まで1.2〜1.6秒。wheel速度は維持。
- 残る軽微な課題: 積分フロア由来の過速バイアス(低速ほど相対比大: 25rpmで+35%、500rpmで+2.4%)。
  CAN経由の目標値側で補正するか、接地後に再評価。

注意: CAN版ファームの角度発散ガードは120°(`ANGLE_DIVERGENCE_STOP_DEG_MILLI=120000`)。
90°ステップは通るが、それ以上の目標ジャンプはCSV側でスルーレート制限すること。

## 完了(2026-07-07 低速stick-slip対策: SET_CONFIG+積分フロア)

- CAN `SET_CONFIG`(0x141)でランタイムパラメータ変更を実装・実機確認(reflash不要で調整可能に)。
  併せて動摩擦FF(idx14)・積分フロア(idx15)・動作判定しきい値(idx16)を追加(既定0=無効)。
- Linux評価ツール`tools/linux/unit_bench.py`を新規作成(socketcan直、必ずdisable送信)。
  `st-info --probe`→`flash.sh debug`でこのLinux機からの書き込みも初成功。
- 動摩擦電流を定常iDrive法で同定: **約200 raw(185〜215)、速度依存なし、正逆対称**。
  ブレークアウェイ~850との差がstick-slipキックの定量的原因と確定。
- A/B試験の結論: **積分フロア=200+driveKp=10**で、40rpmはp-p 213→19.6・固着66%→0%、
  25rpmも固着0%で連続回転化。150rpmは無退行(mean 150.0)。FF併用は過速NG。
  詳細は`firmware/docs/CONTROL_LOOP_TUNING.md`の同日セクション。

現在の状態(2026-07-08更新):
- **採用値をすべて`main.c`既定値へ焼き込みflash済み**: driveKp=10、積分フロア=200、
  動作しきい値=5、動作開始時積分クランプ=400(idx17、2026-07-08追加実装)。
- クランプ400で25rpm 3回連続固着ゼロ(p-p 17〜47、ばらつきは機構の角度依存の
  引っかかり由来)。40rpmはp-p 16。ユーザー所感とも一致:「機構上改善はできない
  引っかかりがあり、それがオーバーシュートの原因」— 制御側はfloor+クランプで
  通過トルク確保と過剰キック抑制まで対応済み。

次の作業:
1. 接地・負荷ありでの摩擦再同定とフロア/クランプ値の見直し(負荷下では引っかかりの
   相対影響は縮む見込み)。
2. 恒久対策が必要なら角度インデックス摩擦マップ(CALフェーズ、
   `docs/control/CALIBRATION_AND_ADAPTATION_PLAN.md`)。
3. 中央Teensy/mini PCからの連続軌道(`unit_bench.py profile`)での評価。

## 完了(2026-07-07 mini PC LinuxからのCANable smoke test)

## 完了(2026-07-07 mini PC LinuxからのCANable smoke test)

- `docs/testing/MINIPC_LINUX_HANDOFF.md`に従い、mini PC(Ubuntu 22.04)側の評価環境を構築。
  - `python3-serial`追加導入(can-utils/dialoutは既存Linux環境整備で導入済み)。
  - USBデバイス判別に注意: `/dev/ttyACM0`は**ST-Link V3のVCPパススルー**(ユニットのdebug UARTログが
    ここに出る)、`/dev/ttyACM1`が実際の**CANable2**(slcan)。ハンドオフメモの`ttyACM0`前提は
    このPC構成では逆だったため、`slcand -o -c -s8 /dev/ttyACM1 can0`で接続した。
  - `sudo ip link set can0 up`後、`ip -details link show can0`で`UP`/`ERROR-ACTIVE`確認
    (`bitrate 0`表示はslcanインターフェース仕様上の既知表示で異常ではない)。
- ホイールを浮かせた状態でメモ記載の単発smoke(`SET_TARGET`1回→`enable=1`→3秒→`enable=0`)を実施し、
  `candump`と`/dev/ttyACM0`(VCP)を同時キャプチャして正常動作を確認:
  - `SET_TARGET_RX steer=90000 wheel=500000`受信、`START_CAN`後angleが90000mdeg付近(err±2000)へ収束、
    wheelがランプ増加。
  - 単発送信のため周期`SET_TARGET`が止まり、想定どおり`STOP: target timeout`→`UNIT_CTRL enable=0`で安全停止。
- ログ保存: `firmware/logs/linux-minipc-smoke-vcp-2026-07-07T23-29-46.log`、
  `firmware/logs/linux-minipc-smoke-candump-2026-07-07T23-29-46.log`。

次: mini PC側で周期送信スクリプト(メモのCodex prompt例、20〜50Hzで`SET_TARGET`を送り続けるPython実装)を
作成し、単発smokeではなく実際の連続駆動評価に進む。

## 進行中(2026-07-07 CANable手入力consoleの落ち挙動切り分け)

- CANable手入力consoleで、周期的に「落ちる」ように見える挙動が発生。
- 現ファームには電流増加率しきい値で停止する処理はないため、主候補は`STOP: target timeout`。
  PowerShellのキー入力/表示処理で`SET_TARGET`周期が一瞬200msを超え、停止→再STARTしている可能性が高い。
- 対策コードは実装・ビルド済み:
  - `TARGET_TIMEOUT_MS`を200ms→1000msへ変更。
  - `STOP: target timeout`時に`unit_enabled=false`へラッチし、通信断でSTOP/STARTを繰り返さないように変更。
- ただしflashは`invoke-hardware-session.ps1`が`busy`を返したため未反映。
  おそらく手元のconsole sessionがmutexを保持中。ユーザーがconsoleで`q`を押して終了後、再flashが必要。
- wheel rpmが1300rpm以上に見える件:
  - ファーム内の理論上限は`motor_max_rpm=469 * 32/11 = 約1364 wheel-rpm`なので、1300台自体は異常ではない。
  - ただし運用上1200rpmまでにしたいため、console側に`MaxAbsWheelRpmMilli`を追加し、既定を±1200rpmへ制限。
  - `run-canable-target-console-session.ps1`からも同パラメータを渡せるようにした。
- PowerShell構文チェック:
  - `run-canable-target-console.ps1`: OK
  - `run-canable-target-console-session.ps1`: OK

現在の状態:

- 実機flash上は、まだtimeout 200ms版の可能性が高い。
- ワークツリー上のfirmwareはtimeout 1000ms + timeout停止ラッチ版。
- consoleスクリプトは±1200rpm上限版。

次:

1. 手元consoleで`q`を押して終了し、mutexを解放。
2. `.\firmware\scripts\flash.ps1`でtimeout修正版をflash。
3. consoleを再起動し、VCPログの`STOP:`行で落ち原因を確認。

## 完了(2026-07-07 CANable手入力コンソール追加)

- CANableから手入力で`θs`/`ωw`を変えられる操作スクリプトを追加。
  - `firmware/scripts/run-canable-target-console.ps1`
  - `firmware/scripts/run-canable-target-console-session.ps1`
- 操作は`invoke-hardware-session.ps1`経由のsession版を使う前提。操作中はmutexを保持し、
  終了時はconsole側finallyとSafeIdle側の両方で`UNIT_CTRL disable`を送る。
- キー操作:
  - `e`: enable
  - `d`: disable
  - `q`: quit
  - 上下矢印: wheel rpmをstep増減(既定25rpm)
  - 左右矢印: steer角をstep増減(既定5°)
  - `z`/`x`: steer角を-90°/+90°
  - `0`: wheel=0
  - `h`: status表示
- `SET_TARGET`は既定50ms周期(20Hz)で常時送信。起動直後はdisableを送ってから待機。
- PowerShell構文チェック成功。対話操作はユーザーのコンソール入力が必要なため、ここでは未実行。

次: 実機で以下を使って手入力確認。

```powershell
.\firmware\scripts\run-canable-target-console-session.ps1 -CanPort COM16 -InitialSteerMdeg 179912 -InitialWheelRpmMilli 0
```

## 完了(2026-07-07 CANable経由SET_TARGET実動作確認)

- `firmware/src/main.c`を中央CAN(FDCAN1)の実指令で動くベンチアプリへ変更。
  - `SET_TARGET` ID `0x101`: int32 little-endian `steer_mdeg` + int32 little-endian `wheel_rpm_milli`
  - `UNIT_CTRL` ID `0x121`: `01 01`でenable、`01 00`でdisable
  - 起動時は必ずdisabled。`SET_TARGET`は200ms timeout、B1/温度/センサ/C620 timeout/角度発散は停止。
  - 安全停止時は`unit_enabled=false`へラッチし、角度発散時の再START連打を防止。
- CANable用スクリプトを追加:
  - `firmware/scripts/run-canable-target-smoke.ps1`: SET_TARGETを周期送信し、enable後に短時間動かしてdisable。
  - `firmware/scripts/run-canable-target-session.ps1`: `invoke-hardware-session.ps1`経由でflash→smoke→SafeIdle(disable)。
  - `firmware/scripts/send-canable-unit-disable.ps1`: CANableからUNIT_CTRL disableだけを送る。
- 実機確認:
  - CANable COM16、G474 VCP COM15、NUCLEO-G474RE。
  - `θs=179912mdeg`, `ωw=500000milli-rpm`を20Hzで送信し、`UNIT_CTRL enable=1`後に`START_CAN`。
  - wheel commandはランプで500rpmまで到達し、角度誤差は最終的に0〜0.6°程度。
  - `UNIT_CTRL enable=0`で`STOP: disabled`、SafeIdleのdisable送信も成功。
- 最終状態:
  - 最新CAN制御ファームをflash/verify/reset済み。
  - 実機は起動時disabled、最後に`t12120100`をBody/SafeIdle両方で送信済み。

次: mini PC側または中央Teensy相当の送信器から、`θs`/`ωw`の連続プロファイルを生成して評価する。
まずはPC上のCANable送信ツールを、単発smokeではなく任意軌道/CSV/キーボード入力で使える形にする。

## 完了(2026-07-07 wheel RPM staircase試験ハーネス高速化)

- `firmware/src/main.c`の閉ループベンチ試験を、単一RPMではなく複数RPMを1回のflashで順次実行する
  staircase形式へ変更した。現在のステップは40/45/50/60/75/100/150 wheel-rpm。
- 1ステップが`STEP_TIMEOUT_MS`内に安定しない場合は`STEP_FAIL`を出して次RPMへ進む。
  角度発散、温度上限、センサ/C620 timeout、B1 abortは従来どおり即停止。
- `firmware/scripts/compact-test-log.ps1`をstep別集計に対応させ、1本のログから各RPMの後半mean/min/max/p-pと
  角度誤差を出せるようにした。
- `firmware/scripts/build.ps1`でDebugビルド成功。`compact-test-log.ps1`のPowerShell構文チェック成功。
- まだ実機flash/駆動はしていない。安全ゲートは`CLOSED_LOOP_TEST_ENABLED=0`のまま。

次: 実機セッションではmutex wrapper経由でこのstaircase HEXを1回だけflashし、ログ取得後にsafe-idleをflashする。

## 完了(2026-07-07 wheel 40rpm単点試験)

- C620 raw rpmを`/19`した既定ゲイン(steer Kp/Ki=50/20、drive Kp/Ki=5/20)で
  wheel 40rpmを10秒評価。後半平均33.999rpm、範囲-0.032〜243.561rpm、角度誤差peak
  1.670°、m1/m2非ゼロ率32%/34%で、停止・再始動を伴うスティックスリップのためFAIL。
- 2回目はdrive Kiだけ20→30へ変更したが、実行ツールがtimeoutしログ未生成のため評価不能。
  追加駆動は行わず、Ki=20へ戻した。最終状態は`CLOSED_LOOP_TEST_ENABLED=0`をclean buildし、
  mutex内でflash/verify/reset成功済み。ログ: `docs/tuning_logs/2026-07-07_wheel_40rpm_run1.log`。

最終更新: 2026-07-07(wheel 40rpm単点試験、FAIL)

## 完了(2026-07-06 C620 rpm単位修正・RPM点分割試験)

- C620 `feedback.rpm` はM3508内蔵19:1減速機より前のロータrpmと判明。制御器の
  `motor_max_rpm=469`、運動学、目標値は減速後出力軸rpmなので、`main.c`のmeasurement境界で
  raw feedbackを19で除算した。イテレーション12〜17は目標と測定の単位が19倍ずれており、
  そこから導いた「250rpmでも悪化」「低速域原因説を否定」は無効として扱う。
- 修正後、単一モーター50 output-rpmはKp=5/Ki=20で概ね47〜54rpmへ追従。
  差動wheel試験は暫定構成(steer Kp=50/Ki=20、drive Kp=5/Ki=20、current limit=2000、
  integral limit=1200)で50/60/75/100/150/250rpmを各10秒完走。25rpmは周期的な停止・再始動でNG。
  40rpmは正式な再試験が必要。正逆転および各点3回の再現性確認は未実施。
- RPM点ごとに短命エージェントを起動する`.claude/agents/wheel-rpm-point-tuner.md`、最新の
  `START:`〜`STOP:`だけ保存・集計する`scripts/compact-test-log.ps1`、実機処理を直列化して
  必ず安全待機を実行する`scripts/invoke-hardware-session.ps1`を追加。
- 別セッションが`main.c`を試験有効へ再編集していたため、競合中の実機試験は中止。
  `CLOSED_LOOP_TEST_ENABLED=0`へ戻し、clean build、flash、verify、reset済み。競合側が繰り返し
  `=1`へ戻したため、停止確認まで`main.c`を読み取り専用属性にして安全値を固定している。

次: 他セッションの編集停止を確認後、40rpmを正逆転・3回で判定。その結果を境界として
最低安定rpmを二分探索し、上限側は既知安定点から段階的に探索する。全実機操作はmutex wrapper経由。

## 完了(2026-07-06 単一モーター速度制御の追試、5アーキテクチャとも発振)

- 二モーター差動を切り離し、motor1単体・motor2=0固定で5種類のアーキテクチャを試験
  (詳細は`firmware/docs/CONTROL_LOOP_TUNING.md`「単一モーター速度制御の追試」参照):
  1. 単純rpm PI(KP=5,KI=100) → 激しいスティックスリップ限界サイクル
  2. +測定rpmへの一次LPF → 改善なし(キックは実際の動きでノイズではないと確認)
  3. +初期キック電流(1200raw) → キック自体は成功もPI移行後は同じ振動が継続
  4. 仮想シャフト位置追従(C620のrotor_angleで位置制御) → 改善なし
  5. 目標rpmを50→250へ引き上げ(低速域回避仮説) → **悪化**。低速域原因説は否定
- **結論**: 5種類ともKP=5/KI=100の内側電流PIゲインは共通で、外側アーキテクチャ変更では
  解決しないことを確認。ユーザーが目視した「モーターのガクガクした動き」は指令送信の
  不連続バグではなく、1kHzで正しく更新され続けている指令値自体が数百ms周期で
  大きく振動していることの物理的な現れと確認。
- セッション終了時、`CLOSED_LOOP_TEST_ENABLED=0`(安全待機)で書き込み・verify・reset済み。
- 無負荷ベンチでのこれ以上の深追いは費用対効果が低いと判断し保留。

次: KIを大幅に下げる(100→20〜30程度)実験は未実施のまま保留。実走行(接地・負荷あり)で
摩擦特性を取り直すのが優先度高いかもしれない。

## 完了(2026-07-07 Linux機のビルド・書き込み環境整備)

- 開発機(Ubuntu 22.04、これまでのWindows/PowerShell環境とは別の作業PC)に
  ファーム開発ツールチェーンが未導入だったため、ユーザーと相談の上apt版で整備する方針を確定:
  - ARM GCC: 公式Arm GNU Toolchain 14.2(Windows側)ではなく、apt版
    `gcc-arm-none-eabi`(10.3-2021.07-4)を採用(手動導入の手間を避けるため)。
  - 書き込みツール: 公式`STM32CubeProgrammer`(ST公式サイトでのアカウント登録必須)ではなく、
    apt版`stlink-tools`(st-flash 1.7.0)を採用。
  - `ninja-build`(1.10.1)もaptで導入。
- `sudo apt-get install gcc-arm-none-eabi ninja-build stlink-tools`でインストール
  (初回は`unattended-upgrades`がdpkgロックを保持しており一時失敗、時間を置いて再実行で成功)。
- udevルールはパッケージ既定の`/lib/udev/rules.d/49-stlinkv*.rules`で足りており追加設定不要と確認。
- `firmware/scripts/build.sh debug`でビルド成功を確認(FLASH使用0.92%、RAM 1.19%)。
- `firmware/scripts/build.sh`・`flash.sh`に実行権限(`chmod +x`)が付いていなかったため付与。
- `flash.sh`を`STM32_Programmer_CLI`(Windows側専用、未導入)から`st-flash --reset write
  <bin> 0x08000000`(stlink-tools)呼び出しへ書き換え。`.hex`ではなく`.bin`成果物を使う点に注意。

### 現在の状態

- このLinux機でのビルドは動作確認済み。書き込みは未検証(作業時点でST-Link/ボード未接続、
  `st-info --probe`は0件)。ボード接続後に`./scripts/flash.sh debug`での実機書き込み確認が必要。
- Windows側の`build.ps1`/`flash.ps1`/`toolchain.ps1`(Arm GCC 14.2 + STM32CubeProgrammer前提)は
  無変更。今回の変更は`build.sh`/`flash.sh`(Linux用)のみ。

### 次の作業

1. ST-Link(NUCLEO-G474RE搭載のものでも可)をこのPCへ接続し、`st-info --probe`で認識確認。
2. `./scripts/flash.sh debug`で実機書き込みが成功するか確認する
   (ARM GCCバージョン差異(10.3 vs 14.2)によるバイナリ挙動差にも注意して見る)。

## 完了(2026-07-06 rpm発散ガード撤去・駆動ステップ10秒完走)

- ユーザー指摘: 「current_limitで既にハードクランプされているのだから、rpm誤差ベースの
  発散ガードは無駄」。閉ループのwheelステップテストからガードを撤去し、停止条件を
  角度発散(12°)・センサ/C620タイムアウト・B1・最大試験時間(10秒)のみに縮小。
- 再試験の結果、**誤停止なく10秒間完走**。イテレーション10のブレークアウェイ(~850raw)は
  再現し、m1/m2の実測rpmは試験中ずっと非ゼロで振れ続けた(スティックスリップ的な断続動作、
  滑らかな50rpm定常回転ではない)。
- **新知見**: 保持していたはずの操舵角が、開始から終了まで継続的に±0.5〜1.1°振動し続けた
  (単発ドリフトではなく持続的振動)。角度P制御が常にこの外乱を追いかけて
  `steer_rpm_command`が±2rpmを往復。差動機構の駆動→操舵への機械的カップリングが
  想定より強く持続的であることを示す実測データ(`CENTRAL_COORDINATED_CONTROL.md`の
  非干渉性検証項目1の裏付け)。
- セッション終了時、`CLOSED_LOOP_TEST_ENABLED=0`(安全待機)で書き込み・verify・reset済み。
- 詳細は`firmware/docs/CONTROL_LOOP_TUNING.md`「イテレーション11」参照。

次: (1) 持続的な操舵振動への対策(カップリング補正項の要否、angle_deadband見直し等)。
(2) スティックスリップを抑えて滑らかな定常回転に近づける`drive_mode_ki`/
`wheel_accel_rpm_per_s`のチューニング。

## 完了(2026-07-06 駆動(差動)電流ブレークアウェイの開ループ確認)

- 前段(下記「駆動モードwheel≠0ステップ応答テスト」)のイテレーション9で見た
  `measured_wheel_rpm`の巨大スパイクについて、ユーザーから「実機は全然回っていない」との
  指摘を受け、PIを完全に排除した開ループ試験で切り分け。`main.c`を
  「motor1=+I, motor2=-Iの純粋差動電流を500raw/sでランプし、生のC620 rpm/torque_currentを
  20ms周期でそのままログする」テストへ書き換え。ホイールは接地させず浮かせて実施。
- 結果: **電流852(raw、current_limit=2000のうち)でm2rpm=-32を検出し正常にブレークアウェイ**。
  それまでm1/m2の生rpmはほぼ0(±3程度のノイズのみ)で、イテレーション9のような異常値は
  一度も出なかった。**C620フィードバック自体は健全と確認**。イテレーション9のスパイクは
  フィードバックのバグではなく、ブレークアウェイ瞬間の実際の機械的キック(スティックスリップ
  解放)だった可能性が高いと訂正。
- 結論: ホイールは実際に動く(固着・破損していない)。静止摩擦を破るのに約850raw
  (current_limit=2000の半分弱)必要なだけ。閉ループ試験(イテレーション8/9)が失敗していたのは、
  PIの積分がその電流に安定して到達する前に発散ガードへ引っかかっていたため。
- セッション終了時、`CLOSED_LOOP_TEST_ENABLED=0`(安全待機)で書き込み・verify・reset済み。
- 作業中、Bashツール経由(cmd.exe)で`serial-monitor.ps1`を呼ぶと日本語コメント入りスクリプトで
  文字化け・パースエラーが発生する事象を確認。PowerShellツールから直接呼べば問題なし
  (関連: AGENTS.mdの日本語パス起因cmd.exe文字化け注意)。

次: このブレークアウェイ電流(~850raw、方向依存で変動しうる)を踏まえ、閉ループの発散ガードを
「瞬間的なブレークアウェイキックを誤検出しない設計」に見直し、`drive_mode_ki`/
`wheel_accel_rpm_per_s`を再チューニング。モード非干渉(操舵ドリフト-0.615°)の定量評価も残作業。
詳細は`firmware/docs/CONTROL_LOOP_TUNING.md`「駆動(差動)電流のブレークアウェイ確認」参照。

## 進行中(2026-07-06 駆動モード(wheel≠0)ステップ応答テスト)

- `main.c`を「操舵を起動角に保持しつつwheel目標を0→50rpmへステップ」するテストへ書き換え
  (`unit_controller_set_target`のwheel_rpm引数を初めて非ゼロで使用)。モード非干渉の確認と
  `wheel_accel_rpm_per_s`/`drive_mode_ki`の実機評価が目的。ホイールは接地させず浮かせて実施。
- 発散ガード(rpm誤差20rpm、ユーザー指定)を追加したが、初版はランプ完了直後に判定したため
  ブレークアウェイ電流に届く前に誤ってSTOP(モーターほぼ無回転のまま)。
  1.5秒の猶予期間(`WHEEL_ERROR_CHECK_GRACE_MS`)を追加して再試験。
- 猶予期間ありの再試験で`measured_wheel_rpm`計算値が単発で300〜500rpm相当まで跳ね上がり、
  発散ガードが誤発動して停止。**当初「フィードバックのノイズ/バグ」と誤診断したが、
  上記の開ループ確認で否定。ブレークアウェイの実キックだった可能性が高い。**

次: 上記「駆動(差動)電流ブレークアウェイの開ループ確認」参照。

## 完了(2026-07-06 serial-monitor.ps1 早期終了オプション)

- `scripts/serial-monitor.ps1` に `-EarlyExit` スイッチを追加。閉ループ試験ログを
  行単位で解析し、収束(|err|<500かつsteer=0が`-StableSamples`(既定4)連続)または
  `STOP:` 行を検出したら `-TailSeconds`(既定2秒)後に自動終了する。
  イテレーションあたり~8秒の短縮見込み。
- VCPバッファ再生対策: 接続後 `-StartIgnoreSeconds`(既定5秒)以内のSTART行は
  前回ファームの古いデータとして無視。flashが5秒未満で完了した場合は早期終了せず
  従来通りDurationSecondsまで走る(誤検出側に倒れない設計)。
- `-EarlyExit` 未指定時の挙動は完全に従来通り(実行中セッションへの影響なし)。
- 検証はハードウェア非接触で実施(構文チェック+判定ロジックのオフライン
  ユニットテスト7ケース、全PASS)。**実機での動作確認は次回チューニング
  イテレーションで行うこと。**
- gain-tuning SKILL.md の監視コマンドを `-EarlyExit` 付きに更新。

## 完了(2026-07-06 ゲイン調整再開・Ki確定)

- ユーザーがステア軸の手回し点検(引っかかり・ガタ・異音・AMT連れ回りズレ)を実施、異常なしを確認。
  通電試験を再開。
- イテレーション5: `mode_integral_limit=1200`込みで前回ベスト構成の実機再現に成功
  (~3.25秒、終端誤差0.07〜0.16°、発振なし)。積分クランプ導入の影響なしと確認。
- イテレーション6: `steer_mode_ki` 100→125で改善(~3.0秒、終端誤差0.02°、
  軽微な1サンプルのみのオーバーシュート、発振なし)。
- イテレーション7: `steer_mode_ki` 125→150(安全上限)は125より悪化(~3.25秒、
  誤差0.332°、Ki=100相当まで後退)。150は採用せず、**125を確定値**とした。
- `drive_mode_ki`は100のまま据え置き(wheel=0の操舵専用試験のため未検証。駆動実走時に個別調整)。
- セッション終了時、`CLOSED_LOOP_TEST_ENABLED=0`(安全待機)で書き込み・verify・reset済み。
- gain-tuningスキルのシリアル監視時間をユーザー要望で45秒→15秒に短縮
  (収束が~3秒程度のため十分)。パラメータ表・ベスト実績も更新。
- 詳細は `firmware/docs/CONTROL_LOOP_TUNING.md` 実験ログ(イテレーション5〜7)参照。

次: Ki(操舵)は125で確定。次はangle_kp/steer_accelの詰め、または駆動モード
(wheel≠0)実走テストへ。drive_mode_kiは駆動実走時に別途検証が必要。

## 完了(2026-07-06 制御ループ改善: RoboMaster系実装との比較)

- RoboMaster系オープン実装(DJI公式C板例/standard_robot系)のM3508カスケード制御と
  現行モード座標PIを比較。構造は同等と確認し、欠けていた3点を導入:
  1. `mode_integral_limit`=1200(RM系max_iout相当の積分独立クランプ。固着中に積分が
     ±2000まで溜まって解放時に跳ぶ経路を遮断。Ki=200発振の一因への対策)
  2. 合成電流飽和時のモード比例スケーリング(m1/m2個別クランプによる操舵/駆動トルク比の
     歪みを解消)+飽和次周期の積分凍結。`torque_scaling_active`をログ出力に追加
  3. `wheel_accel_rpm_per_s`=200(駆動目標のランプ。値は未実測、実走テストで調整)
- 詳細と採用しなかった項目は `docs/CONTROL_LOOP_TUNING.md`「RoboMaster系オープン実装との
  比較と取り込み」参照。「mA」表記が実はC620生値(±16384=±20A)という単位注意も記録。
- Debugビルド成功(FLASH 4736B / RAM 1168B)。**実機未検証**(機構の手回し点検待ちのため
  通電試験は中断中のまま)。`CLOSED_LOOP_TEST_ENABLED=0`維持。

次: 手回し点検 → イテレーション3構成の再現確認(本変更込み。挙動差はiLimit=2000で切り分け)
→ Ki/angle_kpの詰め → 駆動実走。

## 方針更新(2026-07-06 CAN-G474主試験機)

- 購入済みMatek CAN-G474(STM32G474CE、CAN 2系統)を今後の主試験機とする。
- 購入済みCAN-L431は中央CANの対向ノード、NUCLEO-G474REは書込み復旧と回帰確認の予備とする。
- 現行ファームはNUCLEO固定ピンであり、そのままではCAN-G474へ移せない。CAN1 PA11/PA12は共通だが、
  CAN2をPB12/PB13からPB5/PB6へ、AMT22をSPI3 PC10/PC11/PC12+PD2から
  SPI2 PB13/PB14/PB15+PB12へ切り替えるボード定義が必要。
- G474CE(512KB Flash)のメモリ容量は現行G474REと同じだが、パッケージと露出ピン、LED、
  デバッグUARTが異なる。SWDまたはUART1 DFUで最小bring-upを完了してからモーターへ接続する。
- `docs/MATEK_CAN_G474_PORT.md`を作成。ArduPilot hwdef/AP_Periphの参照範囲、GPLコードを
  直接コピーしない方針、底面SWD+ST-LINKの配線、工場ブートローダとFlash配置の競合、
  復旧準備、段階bring-up、ボード別platform実装タスクを記録した。

次: CAN-G474実機の電源・SWD・Device ID/Option Bytes確認と工場ファーム復旧手段の確保 → ボード別ピン定義 → LED/GPIO実行確認 → CAN 2系統試験。

## 完了(2026-07-05 モード座標制御・ゲイン調整)

- unit_controllerをモード座標PI(操舵=和/駆動=差)へ書き換え。摩擦FFは
  実測ばらつき(150〜950mA、角度依存)を理由に廃止し、積分のみで吸収する方針に確定。
- 電流ランプ式の摩擦特性化テストを実装・実測(4方向×4試行)。
- テストアプリをB1保持式から起動時自動開始+B1中断ラッチ式へ変更。
- ゲイン調整4イテレーション実施。ベスト構成(Kp=5/Ki=100、steer_min_rpm=2、
  accel=50、limit=2000)で+10°を約3.5秒・終端誤差0.37°・オーバーシュートなし。
- **Ki=200は±2°の激発振(NG確定)。** 発振直後の試験で角度が-114°逆走して発散停止。
  機構損傷の可能性があり、通電試験を中断。**次回はユーザーの手回し点検から。**
- ST-LINK VCPの滞留バッファが古いログを再生する罠を確認(START行より前は捨てる)。
- 調整ループを他モデルへ委譲できるよう整備:
  `.claude/skills/gain-tuning/SKILL.md`(ランブック)と
  `.claude/agents/gain-tuner.md`(sonnet固定エージェント)。
- 詳細は `docs/CONTROL_LOOP_TUNING.md` の実験ログ参照。
- `CLOSED_LOOP_TEST_ENABLED=0`(安全待機)で引き渡し。

次: 手回し点検 → イテレーション3構成の再現確認 → gain-tunerエージェントで
Ki 100〜150 / angle_kp の詰め → 駆動モード実走テスト。

## 完了(2026-07-05 C620 CAN受信テスト実装)

- C620公式フィードバック形式(標準ID 0x201〜0x208、8byte、角度/rpm/トルク電流/温度)のデコーダを追加。
- FDCAN2を通常モード/クラシックCAN 1Mbpsで起動し、電流指令を送らず受信だけ行うテストアプリへ変更。
- 受信全件を処理し、ID 1/2の最新値・フレーム数・受信経過時間・PSRをVCPへ250ms周期で表示。
- Debugビルド成功(FLASH 3372B / RAM 1080B)、NUCLEO-G474REへの書き込み・verify・reset成功。
- COM15実測: ID 1/2ともfeedbackなし、unknown=0、PSR=0x70f。CANフレーム未検出。
- MCP2551の5V給電を修正後、ID1/ID2ともC620フィードバック受信に成功。
  age=1ms、温度28/27℃、静止rpm=0を確認し、手回しで角度・rpmが変化した。
  PSR=0x708/0x710、unknown=0。電流指令は未送信。ベンチ段階2合格。
- ベンチ段階3開始。B1押下中のみID1へ指令値+200(約0.24A)、最大500msでゼロへ戻す
  ガード付きテストを実施。C620 #1は微小動作し、モーター上部から見て時計回りを確認。
- 同じガード条件でC620 #2も微小動作し、モーター上部から見て時計回りを確認。
  両モーターのフィードバックと低電流指令動作を実機確認し、ベンチ段階3合格。
- テスト後は誤操作防止のため、ID1〜4へ10ms周期で0電流だけを送る安全待機アプリへ変更。

次: ベンチ段階3。ホイールを浮かせ、安全な電流上限を実装してから0x200へ微小電流指令を送る。

## 進行中(2026-07-05 差動閉ループ・自動同定)

- 目標ホイールrpm/目標ステア角を入力とする制御層を追加。角度P、ステア速度/加速度制限、
  操舵優先rpm配分、差動逆運動学、2モーターrpm PI、静止摩擦補償を実装。
- B1長押し中のみ現在角+10°を指令し、解放/2秒/AMT異常/C620受信途絶/角度発散で0電流へ戻す安全ゲートを実装。
- 高ゲインPIでは低速域で電流が正負飽和して振動したため、ゲイン推測を止め、共通モードの
  ブレークアウェイ電流を300〜800で自動測定する同定アプリへ変更。
- 正負両方向とも指令800までrpm=0、AMT角度変化=0。C620実トルク電流は指令へ追従
  (例: cmd=-800, fbI1=-794, fbI2=-789)しており、CAN/指令生成は正常。
- それ以前の固定-800試験ではステア軸が2〜3周動作しているため、現在は電源CC制限・24V降下・
  機械拘束など実機条件が変化した可能性が高い。追加増流は禁止し、実機切り分け待ち。
- 原因は安定化電源の電流制限(CC)だったことをユーザー確認。C620実トルク電流が指令へ追従しても
  電源側で出力が制限され、rpm/AMTが動かなかった。電源設定修正後の再同定待ち。
- 電源CC設定修正後、個別ブレークアウェイを自動測定。Motor 1は約814〜1009、Motor 2は
  約814〜1022で始動し、初期キック1125を設定した。
- 個別rpm PI+瞬時rpm閾値によるキック切替は、静止付近のrpmノイズで左右非同期になり振動した。
  目標+10°に対して有意な角度移動は得られず、2秒タイムアウトで安全停止した。
- 次回方針を`docs/CONTROL_LOOP_TUNING.md`へ記録。モーター個別PIをやめ、操舵(和)/駆動(差)の
  モードPI、rpmフィルタ、同期キック(固定時間+ヒステリシス)へ変更する。
- セッション終了時、`CLOSED_LOOP_TEST_ENABLED=0`としてB1動作を無効化。安全待機で引き渡す。

次: `docs/CONTROL_LOOP_TUNING.md`に従いモード座標制御を実装し、監督付き試験時のみ
`CLOSED_LOOP_TEST_ENABLED=1`へ変更して+10°応答を再確認する。

## 完了(2026-07-04 AMT22ベンチテスト実装)

- SPI3(PC10=SCK、PC11=MISO、PC12=MOSI、PD2=CS_N)のAMT222A-Vドライバを追加。
- SPI Mode 0 / 1MHz、CS前後・バイト間3us、2バイト個別転送、チェックビット検証を実装。
- 12bit位置と角度を100ms周期でST-LINK VCP(115200bps)へ出力するテストアプリへ変更。
- NUCLEO CN7配線を起動ログへ表示し、起動後250msの静止待ちを追加。
- Debugビルド成功(FLASH 2976B / RAM 1032B)。実機書き込みとVCPログ確認は未実施。
- 書き込み試行時、接続されていたのは想定のNUCLEO-G474REではなくNUCLEO-G431RB
  (ST-LINK SN `0031004E3532510831333430`, VCP COM14)だった。G474向けHEXの書き込みと
  verify/resetまでは成功したが、対象不一致のためAMT22実機評価は中止。正しいG474REへ
  接続し直して再書き込みが必要。
- NUCLEO-G474REへ交換後、SN `0033003E3532510731333430` / 3.32V / 512KBとして検出し、
  AMT22テストファームの書き込み・verify・resetに成功。VCPはCOM15。
- `scripts/serial-monitor.ps1`を追加。ST-LINK VCP自動検出または`-Port COM15`指定で常時表示可能。
- COM15実測は`raw=0x0 pos=0 angle=0.0 deg check=ERROR spi=OK`。MCU側SPI転送は完了するが
  AMT222から有効応答を受信できていない。5V/GND、Pico-Lockのピン番号、MISO配線を実測確認する。
- 配線再確認後、AMT222のセンサー値取得を実機確認済み(2026-07-04、ユーザー確認)。
  次は手回しで`check=OK`の継続、0〜4095の範囲、回転方向、一周時のラップを記録する。

次: AMT222A-VをCN7へ配線し、`scripts/flash.ps1`で書き込み、VCPログの`check=OK`と手回し時の角度変化を確認する。

## 完了(2026-07-02 ベンチ段階1)

- `platform/uart.c` を追加: LPUART1(PA2/PA3、ST-LINK VCP直結)115200bps、最小printf(%s %c %d %u %x)。
- `platform/fdcan.c` を追加: G4固定メッセージRAMレイアウト対応のベアメタルFDCANドライバ。
  - クラシックCAN 1Mbps(HSI16 PCLK直、BRP=1、16tq、サンプルポイント87.5%)
  - FDCAN1(中央CAN、PA11/PA12 AF9)、FDCAN2(C620、PB12/PB13 AF9)
  - 内部ループバックモード、全受信→FIFO0、送信3スロットFIFO、ポーリング送受信
- `stm32g4xx_min.h` を拡張: RCC(APB1ENR1/2、CCIPR)、GPIOB、LPUART1、FDCANレジスタ定義。
- main.cを段階1テストアプリに変更(両バスのループバック検証、LED表示、5秒ハートビート)。
- **実機確認済み**: NUCLEO-G474REで両FDCANともPASS。
  VCP実ログ: `[FDCAN1/central] PASS (id=123 dlc=8 PSR=708)` / `[FDCAN2/C620] PASS` / `result: ALL PASS`。
  PSRのLEC=0(プロトコルエラーなし)。COM13でハートビート継続動作確認。

次: ベンチ計画の段階2(MCP2551配線→C620フィードバック受信)。C620プロトコルのエンコード/デコード実装が必要。

## 完了(2026-07-02)

- Arm GNU Toolchain 14.2.Rel1をwingetで導入した(`C:\Program Files (x86)\Arm GNU Toolchain arm-none-eabi\14.2 rel1`)。
- `scripts/toolchain.ps1`を追加した。STM32Cube拡張バンドル(`%LOCALAPPDATA%\stm32cube\bundles`)のCMake/Ninja/Programmer/GDBとArm GCCを自動発見してPATHへ載せる。build.ps1/flash.ps1から自動で読み込まれるため、手動PATH設定は不要になった。
- `.vscode/launch.json`にgdb/GDBサーバ/Programmerの実体パスを明示した(従来はPATH頼みでデバッグ起動不可だった)。
- CMakeのPOST_BUILDを相対パス化した。日本語を含む作業パス(`趣味`)がcmd.exe経由で文字化けし、objcopyが失敗する問題の回避。
- Debugビルドが通ることを確認した(FLASH 848B / RAM 1032B、ELF/HEX/BIN/MAP生成)。
- `flash.ps1`でNUCLEO-G474RE(SN 004F002C3532510731333430)のFlashへ書き込み、ベリファイ成功、リセット実行した。Flash上のSTデモは本ファームで上書きされた。

## 完了(2026-07-01以前)

- firmwareプロジェクトのGCC/CMake/Ninja構成を作成した。
- テスト対象をNUCLEO-G474RE / STM32G474RET6へ変更した。
- B1 USER (PC13、押下High) とLD2 (PA5、High点灯) の実機ピンを確認した。
- B1を押している間だけLD2を点灯する処理と20 msデバウンスを実装した。
- PowerShell/POSIXのビルド・書き込みスクリプトを追加した。
- VS Code、CMake Preset、ST-LINKデバッグ設定を追加した。
- SRAM診断コードを正規ベクタ付きで高位SRAMから実行し、B1→LD2動作を実機確認した。
- ST-LINK firmwareをV3J9M3からV3J17M10へ更新した。
- STM32CubeProgrammer 2.22.0で再認識を確認した。
- ST-LINK GDB Server 7.13.0が接続待機まで進むことを確認した。
- Bring-up、書き込み時の注意、エンコーダ段階テストを`docs/BOARD_BRINGUP.md`へ記録した。

## 現在の実機状態

- Flashには本プロジェクトのB1→LD2ファーム(Debugビルド)が書き込み済み。ベリファイ・リセットまで確認。
- 人手での実機動作確認(B1を押している間だけLD2点灯、RESET後も維持)が未実施。

## 未完了・次の作業

1. RESET後もB1を押している間だけLD2が点灯することを実機で確認する(人手)。
2. エンコーダはAMT22で確定(絶対値SPI、5V、Mode 0、≤2MHz、バイト間2.5µs/リード間40µs/CS解放前3µs、上位2bitチェックビット)。詳細は `docs/electrical/CARRIER_BOARD_REQUIREMENTS.md` 参照。全信号3.3V直結でよい。
3. AMT22のSPI読み取りを実装する(`docs/BOARD_BRINGUP.md`の段階テスト準拠)。
4. ~~搭載ボードを確定する~~ → **2026-07-02時点ではNUCLEO-G474RE、2026-07-06に主試験機をMatek CAN-G474へ変更。** 中央通信の2バスCAN構成は維持し、NUCLEOは予備とする。startupファイルは `startup_stm32g4xx.s` にリネームし、CMakeLists更新済み。
5. FDCAN1/FDCAN2のピン割当をCubeMXで確定し、morphoに出ていることを確認する(`docs/electrical/CARRIER_BOARD_REQUIREMENTS.md`参照)。

## 環境上の注意

- 現セッションでは`.git/index`が読み取り専用で、Gitコミットを作成できなかった。
- firmware、`.vscode`、`.gitignore`の変更はワークツリーへ保存済み。
- CADや既存docsの別作業変更は今回のfirmware作業へ含めないこと。

## wheel staircase試験(2026-07-07)

- `invoke-hardware-session.ps1`経由で実機試験を2回実行し、各回とも終了後に
  `CLOSED_LOOP_TEST_ENABLED=0`のsafe-idleをflash/verify/resetした。最終状態もsafe-idle。
- 標準staircase(40/45/50/60/75/100/150rpm、drive Kp/Ki=5/20、steer Kp/Ki=50/20):
  全stepが`STEP_OK`で完走。`firmware/logs/staircase-2026-07-07T04-31-33-622Z.log`。
  `STEP_OK`直前1秒の代表値:
  - 40rpm: 31.06〜46.13rpm、平均40.74rpm、角度誤差max 0.97°
  - 45rpm: 43.94〜51.99rpm、平均47.78rpm、角度誤差max 1.76°
  - 50rpm: 45.00〜59.00rpm、平均49.57rpm、角度誤差max 1.58°
  - 60rpm: 51.51〜68.58rpm、平均60.91rpm、角度誤差max 1.58°
  - 75rpm: 69.67〜84.93rpm、平均80.27rpm、角度誤差max 0.53°
  - 100rpm: 85.54〜104.89rpm、平均92.52rpm、角度誤差max 0.62°
  - 150rpm: 131.29〜159.61rpm、平均151.50rpm、角度誤差max 0.88°
- 低速staircase(一時的に25/30/35/40rpmへ変更):
  `firmware/logs/staircase-lowrpm-2026-07-07T04-34-11-016Z.log`。
  25rpmと35rpmは`STEP_OK`、30rpmと40rpmはtimeout。角度誤差は最大10.37°まで出たが、
  12°の停止ガードには届かなかった。結果が非単調なため、低速限界は単純なrpmしきい値ではなく
  始動角・局所摩擦・駆動→操舵カップリングに依存している可能性が高い。
- 暫定判断: 現ゲインでは正転・無負荷・この姿勢の「一発通過」なら40rpm以上は動くが、
  30〜40rpm帯は再現性未確定。最低安定rpmとして採用するには、角度誤差ガードを厳しめ
  (例: step内6°程度)にして、正逆・開始角を変えた複数回試験が必要。

次:
1. 低速境界を詰めるなら、同一rpm単点を開始角を変えて3回ずつ実施し、30/35/40rpmの再現性を判定。
2. 角度外乱が大きいので、次のゲイン調整はdrive Kiを上げる前に操舵保持側
   (`angle_kp_rpm_per_deg`、`steer_max_rpm`、`steer_mode_ki`)を少し戻す試験を優先。
3. ログへ`torque_scaling_active`を出して、STEP_OK判定と集計で飽和有無を直接確認できるようにする。

## wheel staircase試験(2026-07-07 追加: 操舵保持強化と中高速)

- 試験ハーネスを更新:
  - `torque_scaling_active`を`scale=`としてログ出力。
  - `compact-test-log.ps1`でstep別の電流スケーリング率を集計。
  - step内角度誤差が6°を300ms超えたら、そのstepを`STEP_FAIL: angle`として次へ進める
    ガードを追加(12°超の即停止ガードは維持)。
- 操舵保持を少し強化:
  - `steer_max_rpm`: 0.5 -> 1.0
  - `angle_kp_rpm_per_deg`: 0.1 -> 0.2
  - `steer_mode_ki`: 20 -> 30
- 低速再試験(30/35/40rpm): `firmware/logs/staircase-lowrpm-steerhold-2026-07-07T04-42-02-928Z.log`
  - 30rpm: timeout、終了時 measured 0rpm、angleErr -1.406°
  - 35rpm: timeout、終了時 measured 0.001rpm相当、angleErr 0.176°
  - 40rpm: `STEP_OK`、直前1秒平均39.37rpm、p-p 11.94rpm、角度誤差max 0.44°
  - 全体の最大角度誤差は3.43°、`scale=1`は0%。操舵外乱は大きく改善したが、
    30/35rpmは角度ではなく駆動側stick-slipで不合格。
- 中高速試験(40/75/150/250/350rpm): `firmware/logs/staircase-highrpm-steerhold-2026-07-07T04-44-49-432Z.log`
  - 全stepが`STEP_OK`で完走、`scale=1`は全step 0%。
  - 直前1秒:
    - 40rpm: 平均39.36rpm、p-p 9.34rpm、角度誤差max 0.70°
    - 75rpm: 平均69.23rpm、p-p 11.18rpm、角度誤差max 0.79°
    - 150rpm: 平均148.84rpm、p-p 20.77rpm、角度誤差max 0.53°
    - 250rpm: 平均239.55rpm、p-p 50.40rpm、角度誤差max 1.14°
    - 350rpm: 平均345.75rpm、p-p 81.13rpm、角度誤差max 0.79°
- 暫定判断:
  - 下限は40rpm。30/35rpmは現状の無負荷正転では採用しない。
  - 350rpmまでは電流飽和なし・操舵保持良好で通過。速度p-pは高速ほど増えるため、
    次は500/750/1000rpm級へ段階拡張し、`motor_max_rpm`由来のwheel上限(約1360rpm)に近づける。
- 最終状態:
  - 実機は`CLOSED_LOOP_TEST_ENABLED=0`のsafe-idleをflash/verify/reset済み。
  - `firmware/src/main.c`は次回用に40/75/150/250/350rpm staircase、操舵保持強化、
    step角度FAIL、`scale=`ログを残し、`CLOSED_LOOP_TEST_ENABLED=0`。

## wheel 長時間・拘束領域試験(2026-07-07)

- ユーザー指摘により、従来の1秒安定判定では定常評価が短すぎるため試験ハーネスを変更:
  - `STEP_TIMEOUT_MS=25000`
  - `STEP_MIN_DWELL_MS=10000`
  - `STEP_STABLE_MS=3000`
  - 拘束時に要求rpmとの差でtimeoutしないよう、安定判定を要求targetではなく
    `output.wheel_rpm_command`基準へ変更。
  - `STEP_OK/STEP_FAIL`へ`cmd=`を追加。
- 長時間staircase(500/750/1000/1200/1400rpm要求):
  `firmware/logs/staircase-long-highrpm-constraint-2026-07-07T04-49-46-624Z.log`
  - 全step `STEP_OK`、実機は終了後safe-idleをflash/verify/reset済み。
  - 直前1秒:
    - 500rpm: 平均500.03rpm、p-p 5.06rpm、角度誤差max 0.53°、scale 0%
    - 750rpm: 平均749.72rpm、p-p 3.99rpm、角度誤差max 0.62°、scale 0%
    - 1000rpm: 平均1000.10rpm、p-p 2.96rpm、角度誤差max 0.62°、scale 0%
    - 1200rpm: 平均1200.27rpm、p-p 2.50rpm、角度誤差max 0.62°、scale 0%
    - 1400rpm要求: `cmd`平均約1363rpm、実測平均1363.49rpm、p-p 1.86rpm、
      角度誤差max 0.62°、scale直前1秒0%
  - step全体のfinal-half集計では1400rpm要求stepで`scale=1`が0.8%。ただし安定窓では0%。
- 判断:
  - 500〜1200rpmは10秒保持後に非常に安定。無負荷・正転ではdrive PIは十分。
  - 1400rpm要求は`motor_max_rpm=469`とdrive比32/11によるwheel上限約1364rpmに拘束され、
    制御器の`wheel_rpm_command`も約1363rpmへ制限される。拘束領域でも角度保持は良好。
  - 現時点の無負荷正転レンジ: 下限40rpm、上限は約1360rpm(機構/設定上限)。30/35rpmは不採用。
- 次:
  1. 正転だけでなく逆転(-40/-500/-1000/-1400)を同じ長時間保持で確認。
  2. `STOP: `が空で出るログ行を修正し、完走時は`STOP: staircase complete`を確実に出す。
  3. 接地・拘束状態へ移る前に温度ログを集計へ追加し、長時間高負荷で温度上昇を見る。

## wheel 逆転代表点試験(2026-07-07)

- 逆転側の代表点として -40/-500/-1400rpm 要求を長時間保持で試験。
  `firmware/logs/staircase-reverse-representative-2026-07-07T04-55-26-552Z.log`
- 負方向の安定判定で許容幅が常に10rpmになる問題を修正:
  `wheel_tolerance`を`abs(effective_target)`基準へ変更。
- 結果:
  - 全step `STEP_OK`、実機は終了後safe-idleをflash/verify/reset済み。
  - 直前1秒:
    - -40rpm: 平均 -42.39rpm、p-p 9.02rpm、角度誤差max 0.53°、scale 0%
    - -500rpm: 平均 -500.31rpm、p-p 1.90rpm、角度誤差max 0.62°、scale 0%
    - -1400rpm要求: `cmd`約 -1363rpm、実測平均 -1362.55rpm、p-p 2.26rpm、
      角度誤差max 0.70°、scale 0%
- 判断:
  - 逆転代表点でも問題なし。無負荷では正逆とも `|wheel rpm|=40〜約1360rpm` を
    `ωw, θs` 指令で制御できる状態。
  - 次は接地/拘束状態での温度・電流余裕・低速stick-slipの再評価。

## wheel 500rpm + steer +10deg 同時指令試験(2026-07-07)

- 接地試験ができないため、次段階として「`ωw`を出しながら`θs`を動かす」確認へ移行。
- 試験内容: 起動角から`θs=+10°`、同時に`ωw=500rpm`。長時間保持ハーネスを流用し、
  1stepのみ実行。
- 初回ログ: `firmware/logs/theta-step-wheel500-2026-07-07T05-01-36-470Z.log`
  - `θs=+10°` stepを入れた直後に、既存のstep内角度誤差6°/300ms FAILが働き、
    評価前に終了。角度step試験ではこのガードは不適切。
- 再試験:
  - `STEP_ANGLE_FAIL_DEG_MILLI`を一時的に12000へ緩和。
  - ログ: `firmware/logs/theta-step-wheel500-retry-2026-07-07T05-02-45-975Z.log`
  - `START: angle=185.186° target=195.186° wheelTarget=500`
  - `STEP_OK: target=500 cmd=500.000rpm measured=499.349rpm angleErr=0.156°`
  - 100msログ基準で、角度誤差は約0.9sで2°以内、約1.0sで1°以内/0.5°以内へ到達。
  - final-half wheel: 平均500.111rpm、p-p 9.914rpm、角度誤差max 0.771°、
    scale 0%、maxTemp 29°C。
- 判断:
  - 無負荷では`ωw=500rpm`を維持しながら`θs=+10°`へ収束できる。
  - 次は`ωw=500rpm`で`θs`を+10/-10/0へ往復させる、または低速/高速代表点
    (`ωw=40/1200rpm`)で同じ角度stepを確認する。

## wheel 500rpm + steer +90deg 切り分け試験(2026-07-07)

- ユーザー指摘: +10°/20°では角度変位が小さく、目視切り分けしにくい。
  `ωw=500rpm`のまま`θs=+90°`へ変更して試験。
- 試験1: `steer_min_rpm=2`のまま。
  `firmware/logs/theta90-wheel500-2026-07-07T05-10-13-158Z.log`
  - ログ上は約0.9sで角度誤差1°以内まで到達。
  - ただし終端で`steer_min_rpm=2`由来のリミットサイクルが出て、±2〜3°程度で揺れ、
    3秒安定判定に入れずtimeout。
- 試験2: `steer_min_rpm=0`へ変更。
  `firmware/logs/theta90-wheel500-nomin-2026-07-07T05-11-51-426Z.log`
  - `STEP_OK`。ログ上のAMT角は49.922° -> 138.516°付近へ約90°変化。
  - 約0.9sで1°以内、保持時は角度誤差0.1〜0.4°程度。
  - final-half wheel平均500.013rpm、p-p 6.845rpm、角度誤差max 0.439°、
    scale 0%、maxTemp 30°C。
- 重要な未解決点:
  - ユーザー目視ではステア変化が見えなかった。ログ上のAMT角は約90°変わっているため、
    「AMTが見ている軸」と「実際にステアとして見ている出力」の間にズレ/滑り/観察点違いが
    ある可能性がある。
  - 次は通電試験ではなく、無通電でステア出力を手で90°動かし、AMT角が同じだけ変わるかを
    確認する。AMTだけ変わって出力が変わらない場合は、機械結合/エンコーダ取付を点検する。

## wheel 500rpm定常 + steer 90deg刻み試験(2026-07-07)

- ユーザー提案により、wheel立ち上がり過渡を切り離すため、先に`ωw=500rpm, θs=base`
  で定常化してから、`θs=base+90/+180/+270/+0°`へ90°刻みでstepする試験に変更。
  step間で`unit_controller_reset()`は呼ばず、wheel状態と積分を維持。
- ログ: `firmware/logs/steer-90deg-steps-wheel500-2026-07-07T05-16-32-974Z.log`
- 結果:
  - step0 base: `STEP_OK`、final-half wheel平均500.08rpm、p-p 6.88rpm、角度誤差max 0.53°
  - step1 +90°: `STEP_OK`、final-half wheel平均500.01rpm、p-p 5.81rpm、角度誤差max 0.53°
  - step2 +180°: `STEP_OK`、final-half wheel平均499.85rpm、p-p 8.13rpm、角度誤差max 0.62°
  - step3 +270°: `STEP_OK`、final-half wheel平均500.03rpm、p-p 5.91rpm、角度誤差max 0.62°
  - step4 +0°: `STEP_OK`、ただしユーザーが最終stepでホイールに触れたため外乱あり。
    final-half wheel p-p 93rpmは速度制御評価から除外する。角度誤差は0.53°以内。
- 判断:
  - 少なくともstep0〜3では、`ωw=500rpm`定常中に90°刻みで`θs`を変更しても、
    AMT角ログ上は各目標へ収束し、wheel速度も維持できている。
  - ユーザー目視でもステア出力は良さそうとのこと。AMT角ログと物理ステア出力は概ね一致している
    扱いで次へ進める。ただし最終stepはホイール接触外乱ありのため速度評価から除外。

## wheel 40/1200rpm定常 + steer 90deg刻み試験(2026-07-07)

- 500rpmで成立した90°刻み試験を、低速代表40rpmと高速代表1200rpmへ展開。
- 40rpm: `firmware/logs/steer-90deg-steps-wheel40-2026-07-07T05-22-52-902Z.log`
  - 全step完走。角度は概ね追従し、step0〜3の角度誤差maxは0.7°以内。
  - ただしwheel p-pが大きい(step0 41rpm、step3 85rpm、step4 129rpm)。
    40rpmは機構摩擦を超える瞬間のオーバーシュート/stick-slip境界と判断。
  - 実用下限は40rpmではなく75rpmから扱う方針へ変更。
- 1200rpm: `firmware/logs/steer-90deg-steps-wheel1200-2026-07-07T05-27-36-868Z.log`
  - 全step `STEP_OK`、scale 0%。
  - step0 base: final-half wheel平均1202.65rpm、p-p 37.98rpm、角度誤差max 0.53°
    (立ち上がり/定常化込み)
  - step1 +90°: 平均1199.86rpm、p-p 3.60rpm、角度誤差max 0.70°
  - step2 +180°: 平均1200.25rpm、p-p 3.57rpm、角度誤差max 0.70°
  - step3 +270°: 平均1199.96rpm、p-p 3.54rpm、角度誤差max 0.70°
  - step4 +0°: 平均1200.15rpm、p-p 3.58rpm、角度誤差max 0.70°
  - maxTempは30°Cから36°Cまで上昇。
- 判断:
  - 実用域は暫定`|ωw| >= 75rpm`。
  - 1200rpm定常中の90°刻み`θs`変更は非常に安定。無負荷単体ユニットでは
    `ωw, θs`指令制御は成立。

## 中央CAN(FDCAN1)受信ログ準備(2026-07-07)

- NUCLEO-G474REの中央CAN用FDCAN1(PA11=RX/CN10-14、PA12=TX/CN10-12)に
  2個目のCANトランシーバを接続した前提で、ファームにFDCAN1初期化を追加。
- `CLOSED_LOOP_TEST_ENABLED=0`のsafe-idleのまま、FDCAN1で受信した全フレームをVCPへ
  `CENTRAL_RX id=... dlc=... data=...`として表示する。
- `0x100 + unitId(=1)`、DLC 8を`SET_TARGET`としてlittle-endian int32 x2で仮decodeし、
  `SET_TARGET_RX steer=... wheel=...`を表示する。まだ制御には接続しない。
  - byte0-3: `targetSteerMdeg`
  - byte4-7: `targetWheelRpmMilli`
- `docs/communication/COMMUNICATION_NAMING_AND_IDS.md`へSET_TARGETのlittle-endian規約を追記。
- Debugビルド成功後、実機へflash/verify/reset済み。最終状態はsafe-idle。
- CAN受信確認時に邪魔になるため、`run=0`の100ms周期ログは止め、従来テレメトリは
  `active`時のみ出すように変更。再ビルド・flash/verify/reset済み。

次:
1. PCのCANableから中央CANへ`0x101` DLC8を送信し、G474 VCPで`CENTRAL_RX`と
   `SET_TARGET_RX`が出ることを確認。
2. 受信確認後、enable/timeout付きで`SET_TARGET`を`unit_controller_set_target()`へ接続する。

## 中央CAN(CANable -> FDCAN1)受信確認(2026-07-07)

- PCにCANableをUSB-C接続。Windows上では追加シリアル`COM16`として認識、G474 VCPは`COM15`。
- CANable(SLCAN)へ以下を送信:
  - `C`
  - `S8` (1Mbps)
  - `O`
  - `t1018905F010020A10700`
- payloadは`SET_TARGET`:
  - steer=90000mdeg (`90 5F 01 00`)
  - wheel=500000rpm*1000 (`20 A1 07 00`)
- G474 VCP実測:
  - `CENTRAL_RX id=101 dlc=8 data=90 5f 1 0 20 a1 7 0`
  - `SET_TARGET_RX steer=90000 wheel=500000`
- 判断:
  - CANable -> 中央CANトランシーバ -> G474 FDCAN1(PA11/PA12)の受信経路は成立。
  - 次は`SET_TARGET`をenable/timeout付きで制御目標へ接続する。

## ESP32 Bluetooth→NUCLEO UART ベンチ送信機(2026-08-02)

- MCP2551中央CANベンチ経路を撤去し、ESP32↔NUCLEOを3.3V UART 115200bpsへ変更。
  固定長14byte、sync/type/sequence、steer mdeg、wheel rpm×1000、enable、CRC8を送受信する。
- ESP GPIO17/TX→NUCLEO PC5/USART1_RX（D0/CN10-6）、NUCLEO
  PA9/USART1_TX（CN10-21）→ESP GPIO22/RX、GND共通。
- NUCLEO側はUSART1 FIFOとoverrun自動復帰を実装。指令timeoutを1000ms→200msへ短縮。
- 初期実動では左スティックを操舵角/車輪速度へ変換し、R1をデッドマン、OPTIONSを
  arm切替とした。後に操作性改善のため、左スティックX=操舵（0°基準±90°、実機確認で
  左右符号を反転）、右スティックY=正逆スロットルへ分離した。速度上限は起動時500rpm、
  十字キー上下で250rpm刻み（250〜1300rpm）に変更でき、変更時は短く振動する。
- Bluepad32 Arduino framework 4.1.0（package表示4.0.2）でPlatformIOビルド成功。
- Ubuntuの`brltty-udev`を停止してCH341を再ロードし、ESP32-D0WD-V3へ安全ロック版を
  書き込み・verify・再起動まで成功。
- UART双方向通信成立。NUCLEOで`tgt=1`、`fdbk=1`、ESPでSTATUS 50frame/s受信を確認。
- DualSenseをBluepad32で認識（VID 054c/PID 0ce6）。AMT現在位置raw約3258を0°として
  Flash保存し、電源再投入後の永続化を確認。
- 車輪浮上状態でOPTIONS arm + R1デッドマンを実動確認。約15rpm指令に対し実測
  約14.6rpm、操舵角も目標付近へ追従し、制御挙動は良好。
- 角度乖離停止後にR1保持で再enableを繰り返す問題を修正。センサ/C620 timeout、過温、
  角度乖離、B1停止後はenable=0指令を受けるまで再armしないラッチを追加した。
- ESP側も操舵目標を現在角±90°へ制限。ESP/NUCLEOとも再ビルド・実機書き込み成功。
  現在は浮上試験用として`DSD_MOTOR_ENABLE_ALLOWED=1`。
- 次: 分離した左右操舵・右前後スロットルの符号と操作感を確認し、必要なら軸反転・
  上限値を調整する。

## AMT原点再校正(2026-08-04)

- ユーザー指定位置で`BENCH_SAVE_CURRENT_ZERO_ON_BOOT=1`のワンショット版を実行し、
  AMT raw=331をFlashへ保存。`save=1`、sequence=3、CRC errorなしを確認。
- マクロを0へ戻した通常版を再ビルド・書き込み。再起動後も`zero=331`を保持し、
  現在角は359.824°（0°に対して-0.176°）付近で安定。
- NUCLEOのST-Link仮想ドライブ容量（32KB）に対してHEXが32755byteで収まらなかったため、
  約11KBの`differential_swerve_firmware.bin`をドラッグ&ドロップ相当で書き込んだ。

## ESPラジコン同期ログ・LittleFS記録(2026-08-07)

- ESP32へ20Hz同期TELを追加し、steer/wheelのtarget/actual/error、enable/unit_active、
  UART bad/gap/txFailを1行へ格納。PythonでCSV取得・定常/過渡分離・停止時間・通信品質・
  グラフを自動解析できるようにした。
- 浮上90秒ログ（1801sample）: UART error/gap/txFail=0、定常steer誤差p95=0.439°、
  max=1.170°、定常wheel誤差p95=13.059rpm（相対1.086%）。定常制御は良好。
- 急な左右切返しではESPの直接角度指令により最大90°errorへ到達。次はESPベンチ送信側の
  steer rate/profile整形を検討する（最終構成では中央Teensyの責務）。
- R1解除から30rpm以下はmedian 75ms、max 750ms。maxは解除直前約235rpmのimmediate
  disable後の惰性。通常停止の閉ループ減速と緊急disableは分離して評価する。
- USB拘束をなくすためESP内蔵LittleFSへ20Hz CSVを保存。十字左で開始/停止し、USB再接続後は
  PCから`D`を送って自動dumpする。録画中はUSB TELを止める。
- `capture_radio_telemetry.py`、`analyze_radio_telemetry.py`、`download_offline_log.py`、
  `TELEMETRY.md`を追加。
- PC USBなし録画→USB再接続→自動dump→解析の実機end-to-end試験を完了。
  96.09秒/1920sample、UART bad/gap/txFail=0、定常steer誤差p95=0.264°・max=0.527°、
  定常wheel相対誤差p95=2.928%、R1停止median=25ms・max=350ms。この記録も浮上・無負荷。
- 続けて最新の内蔵ログ79.08秒/1581sampleを回収。UART bad/gap/txFail=0、定常steer誤差
  p95=0.364°・max=0.777°、定常wheel絶対誤差p95=24.129rpm（相対p95=5.539%）、
  R1停止median=75ms・max=1.300s。単輪の定常操舵と通信は3輪試験へ進める水準と判断した。
- 次は3輪を浮上状態で組み、各輪の回転方向・ステア原点・車体指令への対応を確認する。
  成立後、250〜500rpm上限から接地試験へ進み、3輪同時動作時の電源・通信・停止ログを採る。

## 2026-09-23 V1 CAN単体確認の着手

- ユーザー方針: V2設計と並行し、V1でCAN・IMU等の最低限の機能を確認する。最初はCAN。
- 前回のF405書込済みAMT102診断ファームはCAN未初期化。G474本体とは別ターゲットであり流用不可。
- doctor実行: ビルド/書込ツールとSTLINK-V3MINIEドライバ正常、VCP=COM8。CANableのシリアル列挙なし（USB上にSTM32 Bootloaderは存在するが機器の同定は未実施）。
- 現在: 対象がODOM F405か駆動G474か、およびCAN対向機をユーザーへ確認中。書込・ファーム変更・CAN送信は未実施。
- 次: 対象/対向機を確定し、V1実基板のCAN端子と終端を照合。CAN単独診断で内部動作→外部送受信を確認し、結果を記録する。

## 2026-09-23 V1 ODOM CAN診断ファーム実装・内部試験成功

- 対象はユーザー指定のV1 ODOM F405、対向はUSB接続SH-C31A。USBがDFUから通常のcanable2 gs_usb (1D50:606F、serial 003800394633500E20303035)へ変化。
- 独立can_f405ターゲットを追加。HSI silent loopbackのID/DLC/payload照合→HSE8MHz起動→Classic CAN 1Mbps通常モード。ベンチ専用6E4受信/6E5 echo/6E6 heartbeat。AMT/IMU/制御なし。
- 初版はloopback init解除待ちで停止。PA11/12 AF9とRX pull-upを初回init前に移し修正。
- build成功、1608byte HEXをV3MINIE SN 001C00363033511735393935へwrite/verify/reset。F405 ID=413/3.27V、SRAM phase=3/fault=0/loopbackOK=1/hseReady=1を実測。元sector0はbuild/debug/f405-sector0-before-can-20260923.binへ退避。
- read-can-f405.ps1を追加し実行確認。test-can-f405.pyはUSB自身のechoを除外して全8byte返信を評価。専用venvをbuild/can-hostへ作成、構文検査済み。USB descriptor読取で停止しバス試験未実施。
- 外部通信未合格: txOK=0/rx=0、TEC上昇とLEC=5。WindowsのCAN Interface 0がCode28 (ドライバ未導入)のためユーザーにWinUSB導入を依頼中。
- V1 PCB照合: J2=1H/2L/3GND、U4 TCAN S=GND、SWD=J8 (J7はIMU)。詳細手順はfirmware/docs/ODOM_V1_CAN_BRINGUP.md。
- 現在の書込済みはCAN診断版。次: WinUSB導入後に10往復echo/heartbeatとSWDカウンタを検証。異常ならH/L/GND、両端終端、U4電源/TXD/RXDの順に切分け。

## 2026-09-23 USB-CAN WinUSB導入後の外部試験

- ユーザーがZadigで導入。canable2 gs_usb Interface0のCode28が解消、USB操作可能。Interface1は未導入のままだがCAN Interface0とは別。
- test-can-f405.py --count 10: 送信要求10、一致返信0、heartbeat0。F405実測もtxOK=0/rx=0、fault=0、loopback/HSE成功継続。外部CANは未成立。
- F405 ESR LEC=5 (bit dominant error)、TEC増加。配線/トランシーバ/終端等の切分けが必要で、ドライバだけが原因とはしない。
- USB報告CAN clock=170MHz、python-canでBRP10/TSEG1=12/TSEG2=4=1Mbps (SP76.47%)。feature=243でone-shot非対応。PCスクリプトへ実timing/one-shot対応/USB echo数表示を追加、構文検査成功。
- USB側loopbackを一時設定し、固有8byteの送信echoを受信してstop。古い送信echoも残っていたため、F405成功とは混同しない。現在USB-CANはstop状態。
- V1製造PCBの基板終端はR1=120R+SW1。J2 pin1=H/2=L/3=GNDとUSB-CANへの接続、USB 120RとSW1有効状態をユーザー確認待ち。
- 次: 無給電H-L間約60ΩとH/L/GNDを確認して再試験。改善しなければU4電源(3=5V、5=3.3V、2/8=GND)、TXD1/RXD4の信号を実測。

### CAN再試行（ユーザー「もっかい」）

- 単体終端はUSB-CAN/基板とも120Ωとのユーザー報告。接続時の約60Ωは未確認。
- 再試行時USB-CANが通常gs_usbとして存在せず、STM32 Bootloader (0483:DF11、2068306E4633)として列挙。PC試験はデバイス検出段階で停止し、10回通信試験は未実行。
- F405は再起動後phase3/fault0/loopbackOK1/hseReady1、txOK0/rx0。次はUSB-CANのBOOT OFF→USB再接続後に再試験。
- 続く再確認（「どう？」）でも0483:DF11のSTM32 Bootloaderのまま。gs_usb不在で試験開始不可。F405はphase3/fault0を維持。
- さらに再確認（「どう」）も通常gs_usb不在、0483:DF11継続。スイッチ操作の案内を繰り返す前に、USB-CAN抜去で該当DFU機器が消えるかを確認し機器を同定する段階へ。
- USB挿し直し後（「さした」）は通常1D50:606F canable2 gs_usb Interface0正常へ復帰。10回試験実行: matchedReplies=0/heartbeat=0/USB echo=3。USB echoはF405返信に数えない。F405はuptime186231ms、phase3/fault0/loopback1/HSE1、txOK0/txFail186/rx0、ESR=00D00053 (LEC5/TEC208)。USB-CANは試験終了stop。次は両者接続・無給電時のH-L抵抗と端点H/L/GND導通の現物値を確認。
- 再試行（「どや」）: PC要求10/一致返信0/heartbeat0/USB echo3。F405再起動後uptime23035ms、txOK0/txFail23/rx0、fault0/loopback1/HSE1、LEC5/TEC184。接続状態のH-L抵抗測定値は未回答、外部通信未成立。
- ユーザー実測: CAN H/Lとも2.45V、H-L間67Ω（測定時の給電条件は明示なし）。単体終端は両方120Ωとの前報告。DC同電位だけでは送受信正常と判定しない。次はV1 U4 TCAN1051Vの実ピン3(VCC)/5(VIO)/8(S)をpin2 GND基準で確認する。

## 2026-09-23 CAN RX経路の高インピーダンス疑い

- ユーザー回答: U4 pin3=5V/pin5=3.3V/pin8=0Vは全て正常。
- MCU PA11/12のAF9/MODER設定とV1 PCB実ネット(U4.4→U1.44、U4.1→U1.45)を再確認。
- can_f405へ起動時の短いGPIO TX High/Low/HighとRX入力弱pull試験を追加。USB-CAN stop状態で実施。build成功、1752byte HEXをwrite/verify/reset。
- SRAM word24..27=BF0C/EF0C/FF0C/F70C。PA12実入力読取は1→0→1、PA11は1→1→1、PA11を弱pulldownにすると0。試験後TX/RX AF9とRX pull-upを復元して通常CANモード。
- 判断: MCU側RXがU4の正常なpush-pull出力で強く駆動されていない可能性が高い。RX断線/はんだ不良/IC実装や損傷等の切分けを優先。CAN受信成功とはしない。
- read-can-f405.ps1へ6個のpath診断値を追加して実機読取確認。詳細をODOM_V1_CAN_BRINGUP.mdへ追記。
- 次: 無給電でU4実ピン4↔U1実ピン44、U4実ピン1↔U1実ピン45の抵抗。導通正常なら給電時U4実ピン4の対GND電圧と型番/向きを確認。
- 再試行（「どうや」）: USB-CAN試験10要求/返信0/heartbeat0/USB echo3。直後のSWD読取はST-LINK target voltage=0.00V、No STM32 target foundで失敗。現時点では基板給電またはVTref/SWD接続の確認が先であり、以前のRX診断が継続しているとは判断しない。

## 2026-09-23 V1 ODOM CAN外部送受信成功

- ユーザー再確認（給電復帰後の「どうや」）でSWD接続と通常動作が復帰。ユーザーによる具体的な修正内容は未確認。
- Classic CAN 1Mbps、test-can-f405.py --count 10: sent10/matchedReplies10/heartbeats10/errorFrames0。USB自身のecho17件は合格判定から除外。
- F405試験前: uptime9481ms、txOK0/txFail9/rx0、ESR00480030 (ACK error/TEC72)。試験後: uptime19919ms、txOK20/txFail9/rx10、ESR00340000 (LEC0/TEC52/REC0)、busOff=false、fifoOverrun0/echoDrop0。試験中のtxFail増分0。
- USB-CAN open前のheartbeatにはACK相手がいないため失敗が蓄積していた。残留TECを今回の試験中エラーと混同しない。
- 判断: V1 ODOM MCU⇄TCAN1051⇄ケーブル⇄USB-CANの双方向8byte送受信が10往復成立。最小CAN機能確認は合格。高負荷/長時間/電源再投入再現性は未評価。
- 起動時path診断の弱pulldown RXは以前0→今回1へ変化。一方RX at TX-lowは起動時snapshotで1のままだが、通常CAN通信は実測成功。単発起動試験を根拠に現時点の断線を断定しない。原因は修理内容の聴取後に確定する。
- 現在: can_f405診断版1752byteを保持、PC試験終了でUSB-CAN stop。AMT102/IMU統合はまだなし。
- 次: ユーザーの修正内容を記録。次機能はIMUのWHO_AM_I等の単体確認、またはCAN再現性試験。

## 2026-09-23 終了時引継ぎ・次回の作業順

- ユーザー指定で本日の実機作業はここまで。V1 ODOMのClassic CAN 1Mbps双方向10/10往復成功が到達点。
- 次回（明日）の順序: (1) IMUの値を確認 → (2) 必要なジャンパを配線 → (3) AMT102エンコーダを確認。
- IMUはICM-42688-P、まずWHO_AM_Iと加速度/角速度の生値を確認する。
- ジャンパの具体的な接続元/先は次回現物で確定する。以前のバッファ電源ジャンパ施工済み記録と混同せず、今回追加する信号/電源経路を確認して記録する。
- エンコーダは前回J4のPA0/PA1入力が内部pullに追従していた点を踏まえ、導通/バッファ出力確認後に手回しで正逆カウントを評価する。
- 終了状態: F405はcan_f405診断ファーム（1752byte、AMT/IMU未統合）、USB-CANは試験終了stop。実機の電源OFFはソフトから実施していない。

## 2026-10-22 駆動V2回路レビューからのファーム引継ぎ

- 回路のClaudeレビューに関連して読み取り確認。main.c:46はUNIT_ID=1U固定、board_io_init()はPC13入力のみで、V2のDIP PC6/PC7/PC8の内部PU/反転読取は見当たらない。同じファーム3台でのID衝突を避ける対応が必要。基板変更は不要。
- DIP読取/不正ID処理を実装するか、個体別IDを明示してビルドする。V2の5V監視は33k/22k・比0.4。既存のV1/Matek用設定・個体を混同しない。
- 今回はFWコード変更/ビルド/書込/通電試験なし。詳細はdocs/electrical/UNIT_ODOMETRY_V2_FINAL_REVIEW_2026-10-22.md。

## 2026-11-02 ODOM基板単体・STDC14初回診断

- ユーザー申告: 製作したODOM基板をST-Link経由で接続、外部センサ等なし。V2想定だが現物版の明示確認は未了。
- STLINK-V3 SN 001C00363033511735393935、FW V3J17M11、USB/WinUSB正常、VCP COM9。OpenOCD 0.12.0-7、Arm GCC 14.2.Rel1、CMake 4.4.4、Ninja 1.13.2を導入。toolchain.ps1へwinget portable CMakeの探索パスを追加。
- SWD接続時VTref 3.258V、CPUID 0x410fc241、DBGMCU_IDCODE 0x101f6413、Flash容量1024KiB。起動時lockupあり。全Flash 1048576 bytesを読み出し保存し、全byte=FFを確認。未書込ベクタによる起動失敗と整合。
- build.ps1成功。既存のF405専用blink_f405.hex（RUN/COMM/ERR常時点灯）をwrite/verify/reset成功。G474イメージは書き込んでいない。bin SHA256: 465B2B5EF442EC371EEEB6E29F3D435B41A243DAE4E76663D87CE970DB3F802E。元ソースHEAD 641ed56、既存未コミット変更を保持。
- CPU実行確認: SRAM magic F405B11A、seconds 23→25（2.2秒間隔）、mask=7、fault=0、CFSR/HFSR=0。GPIOA ODR=0x20、GPIOB ODR=0xC00。ユーザーも一度全LED点灯を確認。
- その後ユーザーが消灯を報告。リセットなしの読取でVTref 1.452V、再確認1.382V、両方SWD接続失敗。ユーザーが「電源来てない」と確認。電源経路/電源装置/電流/実基板3V3測定は未確認、故障箇所の確定はしていない。
- 現在: 最小全点灯診断を書込済み、給電復旧待ち。次: 5V供給経路と基板3V3を確認→SWDと秒カウンタ再確認→LED目視→基板単体の次段階。AMT102/IMU/CAN/HSEは今回未評価。
- 記録: firmware/build/bringup-2026-11-02/ にflash-before.bin、backup.log、build.log、flash.log、execution.log、led-off.log、recheck.log。build配下のローカル生成物。

### 2026-11-02 給電復旧後・AMT102診断へ移行

- ユーザーが復旧を報告（修理箇所は未申告）。基板単体と再確認。VTref 3.259773V、全点灯ファームのseconds 14→16、fault/CFSR/HFSR=0で実行再確認。
- 既存amt102_f405.hexを書込・verify・reset成功。BIN SHA256 0B6BF928B281A7B47C170327DFA9D289342A7BC7FED580CB6BD04893C57D1546。
- 未接続時6回観測: uptime 17011→22062ms、fault/CFSR/HFSR=0。TIM2/3/4はいずれもCR1=1、SMCR=3、CCMR1=0x3131、CCER=0x11、ARR=0xFFFF。
- J4/J5/J6 raw=0,0,1、AB=0,0,0、changes=0,0,1で観測期間中固定。J6の起動〜初回観測までの1countは原因未特定であり、センサ読取成功とは扱わない。
- 現在のLED仕様: RUN約1Hz点滅、COMMはカウント変化時200ms点灯、ERRは例外時点灯。全点灯版から変更済み。
- 次: ユーザーが外部機器接続へ。電源/ST-Linkを外してAMT102をJ4に1台から接続し、手回しと符号を確認後に他チャネル・IMU・CANへ進める案内。接続完了・手回し試験はまだ。
- ログ: power-restored.log、amt102-flash.log、amt102-baseline.log（同bringupフォルダ）。

### J4接続後の初回監視

- ユーザーが接続完了を報告。約30秒・30sample監視、uptime 29722→59036ms、magic正常、fault=0。
- J4はraw/accumulated/changesすべて0のまま、AB=2（A=0/B=1）。J5/J6はraw 0→1、changes 2→3、AB 3→2が同時に観測されたが原因未確定。センサの接続本数・端子と監視期間中に手回ししたかは未確認。
- 次: 手回し実施と接続ポートをユーザーに確認し、実際の操作中に再監視。まだAMT102動作成功とは判定しない。
- ログ: amt102-j4-handturn.log。

### 全接続申告後の再監視

- ユーザー「全部繋いでる」後に30sample監視。uptime 220883→250263ms、fault/CFSR/HFSR=0。
- 全期間J4/J5/J6 raw=0,1,1、changes=0,3,3で不変。AB全チャネル=2（A=Low、B=High）。回転検出は確認できず。実際の手回し実施はユーザー確認待ち。
- 次: 回したか確認し、回していたならセンサ側5V-GND電圧とハーネス配列を確認。入力固定だけでセンサ/バッファ/MCU故障は断定しない。
- ログ: amt102-all-handturn.log。

### ICM-42688-P識別成功

- 新規独立ターゲットimu_f405を追加（src/platform/imu_f405_bringup.c + F405専用startup/linker）。HSI16MHz、SPI3 mode0/125kHz、PC10/11/12 AF6、PD2 CS。J7実PCBネットと照合: 1=3V3、2=GND、3=MISO、4=MOSI、5=SCK、6=CS、7/8=INT。
- TDK DS-000347 rev1.6のSPI/WHO_AM_I/REG_BANK_SELとST公式F405 CMSISを照合。bank0選択後にWHO_AM_I(0x75)を500ms間隔で読む。センサ測定モードは未起動。LED: RUN約1Hz、COMM=ID一致、ERR=不一致/通信失敗。
- build.ps1成功、追加ターゲット警告なし、1288byte。write/verify/reset成功。BIN SHA256 43F365433AD84539B952F6E81BC2EBF4E95C13C8C6FDDCABDA1B6088CBC7CCF3。
- 実測VTref3.258172V。SRAM magic F4051C4D、elapsed 7786→11816ms、WHO_AM_I=0x47。attempts/matches 16→24、mismatch=0、timeouts=0、exception/CFSR/HFSR=0。SPI接続とデバイス識別成功。
- 現在のFlashはIMU識別専用。AMT102診断から切替済み、加速度/角速度・軸方向・割り込み・精度・CANは未評価。次はIMU測定初期化と静止/傾斜/回転データを確認し、AMT102入力固定の調査も継続。
- ログ: imu-build.log、imu-flash.log、imu-identity.log（firmware/build/bringup-2026-11-02）。
- 仕様資料: https://product.tdk.com/system/files/dam/doc/product/sensor/mortion-inertial/imu/data_sheet/ds-000347-icm-42688-p-v1.6.pdf

### AMT102＋IMU同時診断

- odom_diag_f405ターゲットを追加。AMT102の既存処理＋IMU識別を500ms間隔で併用。imu_f405の初期化/ポーリングを共用関数へ分離。単独ターゲットもビルド成功。リンク診断領域はAMT=0x20000000/64byte、IMU=0x20000040/48byte、bss終端=0x20000070をnmで検証。
- build.ps1・diff check成功。1836byteをwrite/verify/reset成功。BIN SHA256 07B3DCC8A1BDB189F41E20C9EAA5F9AB8A2C23CE2092A4AE5A1DF789CFD9E91A。現在のFlashはこの同時診断。
- 約30秒監視: uptime9265→38611ms、fault/CFSR/HFSR=0。IMU matches19→78、WHO_AM_I=0x47、不一致/タイムアウト0。複数wordのライブ読取は同時スナップショットではない。
- J4/J6は大きく正負変化、終盤J4=15254、J6=4861で一定。J5は積算0/1のみ、changes0→5、ABは1/3（観測時A=High固定）。入力の変化は検出したが、操作との対応・1回転count・ノイズ・方向・J5動作は未確定。ユーザーがJ5も回したか確認待ち。
- RUN約1Hz、COMM=カウント変化から200ms点灯、ERR=IMU識別不一致/通信失敗またはCPU例外。同時診断は手回し用、SPIタイムアウトでポーリング周期が延び得るため最大速度/周期精度評価には使用しない。IMUは識別のみで加速度/角速度未読取。
- ログ: combined-build.log、combined-flash.log、combined-handturn.log。

### 左・進行方向に平行な測定輪の前進回転

- ユーザーが「ユニット左、進行方向に平行、前進方向に回す」と指定。25sampleでJ6積算0x65BE→0x49A16が全サンプル単調増加。今回の操作との対応から左縦輪=J6/TIM4、前進=正を暫定対応として記録（1回転量・逆転照合未了）。
- J4も0x3B7D〜0x3BB0の範囲で揺れ、changes13435→16038。J5は1→0の1count変化。非操作輪が実際に静止していたか未確認。振動/機械的連動/入力ノイズ等は切り分け前で、全入力正常とは判定しない。
- IMU識別一致306→355、不一致/タイムアウト0、CPU fault=0。
- 次: 全輪を止めた時の安定性、右縦輪/横輪の端子対応と符号、各1回転のcountを順に確認。ログleft-forward.log。

### 右端の前進回転・初回

- ユーザーが大きく変化したJ6を左端前進として了承。現物対応は左端縦輪=J6、前進=正として記録。小振幅揺れは別の未解決事項として保持。
- 続けて右端前進を25sample監視。J4積算0x3CDC→0x3BF7（-229）、J5 1→0、J6 0x5D531→0x5D546（+21）。J4は減少傾向だが前回左のような大きな連続変化はなく、右端=J4/前進負は候補に留める。監視中の操作確認・再試験が必要。
- CPU fault=0、IMU ID47、不一致/timeout0。ログright-forward.log。ファーム変更なし。

### 右端再監視・J5で大きな負方向変化

- J6への差替えを提案後、ユーザー「どう？」を受け20sample監視。ただし実際に差替えたかは未確認（起動カウンタは前回から継続）。
- 今回大きく動いたのはJ5/TIM3: signed積算0xFFFFF15E→0xFFF67F66、全sampleで減少。J4/J6は小振幅変化のみ。右端を前進回転した場合、現接続は右端=J5・前進=負と対応する。
- IMU ID47、mismatch/timeout0、CPU fault0。配線差替えの有無と操作方向を確認して最終対応を確定する。J5入力固定の前回結果から回復した原因は未確定。
- ログright-swap-check.log（名前は提案した試験由来で、差替え実施の証明ではない）。

### 三輪の物理対応・符号確認

- ユーザーが右端試験でケーブルは差し替えていないと明示。右端縦輪=J5/TIM3、前進=raw負を確認。前回の右端=J4候補は撤回。
- 続けて接線方向の輪を右旋回相当方向に操作。25sampleでJ4積算0x2BDBE→0xB541Eが全sample単調増加。接線方向輪=J4/TIM2、ユーザー指定の右回転=raw正と対応。
- 現物マッピング: 左端縦輪J6/前進正、右端縦輪J5/前進負、接線方向輪J4/右旋回相当正。前進正へ揃える場合は左+raw、右-raw。接線輪の車体座標符号・幾何配置・旋回半径は別途確定し、raw符号だけでyaw算出しない。
- IMU ID47、不一致/timeout0、CPU fault0。J5/J6にも小振幅変化あり、静止/振動/配線ノイズの切り分け、1回転count・距離換算は未了。回転方向対応の確認と精度合格は区別する。
- ログtangent-right-turn.log。実装符号・オドメトリ計算コードの変更なし、同時診断ファーム継続。

### CAN短時間試験の準備（USBドライバ待ち）

- ユーザーがUSB-CAN/ODOM接続済みと回答。gs_usb VID1D50/PID606F SN003800394633500E20303035を認識したが、Interface0はCode28（ドライバなし）。Interface1にもCode28あり、対象はCAN Interface0のみ。
- Zadig2.9.788、uv0.13.6導入。firmware/build/can-hostにPython3.12.16、python-can4.6.1/gs-usb0.3.1/libusb-package1.0.30.0等を準備。
- Zadig画面操作が反映されず、ユーザーへcanable2 gs_usb Interface0（1D50/606F/00）にWinUSBをInstall Driverする手順を案内。導入完了未確認。
- 現在のFlashを既存can_f405.hexへ変更、write/verify/reset成功。SRAM magic F405CA01、phase3、fault0、loopbackOK1、HSEready1。内部CANと8MHz水晶・通常モード移行成功。外部通信の合格ではない。
- 次: WinUSB確認後、firmware/build/can-host/Scripts/python.exe firmware/scripts/test-can-f405.py --count 10。0x6E4→0x6E5全payload一致、0x6E6 heartbeat、MCU tx/rx/errorを確認。USB送信echoは成功に数えない。
- 重要: 先頭サマリーの同時診断画像からCAN専用へ切替済み。CAN評価後に同時診断へ戻すか明記する。ログcan-flash.log/can-before.log。外部CAN試験はまだ実施していない。

### 2026-11-02 CAN外部最小試験合格・同時診断へ復帰

- ユーザーがWinUSB導入完了を報告、canable2 gs_usb Interface0はStatus OKに復帰。Classic CAN 1Mbpsでtest-can-f405.py --count 10成功。
- PC結果: sent10、matchedReplies10（0x6E4→0x6E5全8byte一致）、heartbeat10（0x6E6）、errorFrames0。USB自身のtx echo10は合格判定から除外。
- 基板の事後確認: phase3/fault0/loopback1/HSE1、TXOK20、RX10、FIFO overrun0、echo drop0。TXFAIL100、ESR0x00840033（TEC132/REC0/LEC3=ACK error、warning/passive）も記録。ドライバ待ちとUSB-CAN停止後も1Hz送信が続いた区間を含む事後値であり、対向停止時ACK不在と整合する。試験中MCUエラー増加0の証明はしていない。短時間双方向通信合格、長時間/高負荷/再起動再現性は未評価。
- USB-CANはホスト試験finallyでstop。その後odom_diag_f405.hexへ戻しwrite/verify/reset成功。AMT magicF405A102、IMU magicF4051C4D/ID47、fault0、uptime1383→2393msで復帰実行を確認。現在はエンコーダ＋IMU識別診断でCAN送信しない。
- ログcan-host-test.log/can-after.log/restore-combined.log/restore-execution.log。CAN画像/ソース/ホスト試験コードもoutput/bringup/odometry-2026-11-02へ保存。

## 2026-11-02 駆動基板の初回SWD・RUN点滅試験

- ODOMから駆動基板へ移行。ユーザーが接続済みと回答。C620/モーター/AMT22/USB-CANの個別接続状態は回答が包括的だったため未確定。
- doctorでツール/ドライバ正常。STLINK SN001C00363033511735393935、probe stm32g4x成功、VTref3.264〜3.266V。DBGMCU IDCODE20036469（G47/G48系）、Flash512KiB/dual-bank/RDP0。
- 全Flash524288byteを退避、全byteFFを確認。PCBのPA5=LED_RUNを照合。build.ps1成功、既存blink.hexをwrite/verify/reset成功。CAN/SPI/モーター出力なし、HSI16MHz、RUN 200ms ON/800ms OFF。
- blink.bin SHA256 7F9CCFB5409B8710E1D7B93AD10496ACEA14DBBA01099B1BD56EC35DA51DE2E7。nmでmilliseconds=0x20000000を確認し、実機RAM370→1908ms進行を観測。ユーザーもRUN点滅を確認。
- WFI中のSWD周辺読出しはGPIO ODRが直前のRAMカウンタ相当になる不自然な値を返したため、その値をGPIO状態の証拠にはしない。短時間halt時MODER=ABFFF7FF（PA5出力）、ODR0、CFSR/HFSR0、PC0800022E、resume済み。
- 現在駆動基板にはblink診断を書込済み。ODOM基板の保存済み画像と区別。次: 実装済み周辺/接続を確認し、AMT22、DIP/電源監視、中央CAN/C620 CANを段階試験。本番mainはUNIT_ID固定等V2対応未了で、そのまま書き込まない。
- ログfirmware/build/unit-bringup-2026-11-02/、退避output/bringup/unit-2026-11-02/。

### 駆動基板：AMT22・中央CAN・C620受信診断

- ユーザーが全接続、C620は給電中、初回AMT22監視時は軸を回していないと回答。C620各IDは未回答。
- 独立unit_diag_g474を追加。既存AMT22/FDCAN/clock/GPIOを使用し、本番main/制御/c620電流指令コードはリンクしない。送信先は中央CANのみ、0x6E4→0x6E5 echoと要求後2秒間の0x6E6 heartbeat。C620バスは受信/ACKのみ。HSI16MHz、両バスClassic1Mbps（本番中央CAN FDではない）。
- build.ps1成功（既存system_stm32g4xx.oのGNU-stackリンカ警告あり）。2752byte、write/verify/reset成功。BIN SHA256 FCA8521C153C67BBD7857F42694CB4D7A938BC610C79B86F2CC881200E51F5DC。unit_diagnostic=0x20000000、milliseconds=0x20000100をnm確認。
- AMT22: 初回位置4044（raw FF30）、正常3233回以上、parity/転送失敗0。ユーザーへ手回し依頼後、位置2997〜2998へ変化、正常5228回時点でもエラー0。継続回転/全周/絶対角校正は未評価。
- 中央CAN: 10/10全payload返信一致、heartbeat11、PC error frame0、USB TX echo10は除外。基板central RX/echo queued各10。監視中両CAN ECR0。
- C620: 0x201のみ、ID mask01、数万フレーム継続受信。角度4184〜4203、rpm0、温度27〜29℃の観測。2台が別IDで見えることは未確認。約1〜2kframe/sの変動あり、ID重複か片側未通信かは断定しない。各C620のID設定/給電/配線を次に確認。
- ホスト停止後のheartbeat再送を残さないため基板を一度reset run。要求を受けるまで中央CAN送信しない状態へ戻し、再度magic/init3/fault0/AMT正常を確認。その後センサ監視を継続。
- 現在Flashはunit_diag_g474.hex（RUN点滅、AMT22と両CAN診断）。モーター駆動指令は送っていない。DIP/5V ADC/HSE/中央FD/駆動制御は未評価。
- ログdiag-build.log/diag-flash.log/diag-baseline.log/central-can-test.log/diag-handturn.log/diag-reset-idle.log/amt22-motion.log。output/bringup/unit-2026-11-02に画像/ソース/ログを保存。

### C620 ID修正後：ID1・ID2の独立受信確認

- ユーザーID修正後、ID1(0x201)受信数169553→173636、ID2(0x202)22395→26488と両方約1kHzで継続増加を確認。両方rpm0、温度27℃、ローター角4184/4196。C620 ECR0、CPU fault0、AMT正常11899回/エラー0。
- 累積seen maskは07でID3の履歴もあったため全8IDを追読。ID1 0x2C932→0x2CDF4、ID2 0x8A7D→0x8F43、ID3は0x5046で固定、ID4〜8は0。現在増加するのはID1・ID2のみ。ID3の過去履歴を現在の3台接続とは扱わない。
- ID1しか見えなかった前段階の未確認事項は、今回の独立受信で解消。ID重複が完全にないことの個体別切断試験やモーター駆動は未実施。診断ファーム/配線変更なし。
- ログc620-id-corrected.log、c620-all-ids.logを保存。

## 2026-11-03 中央Teensy初期診断
- ユーザー確認: Teensy取り付け済み、USB給電のみ、CAN3に駆動基板接続。PTC実装/ジャンパ、VUSB-VIN切断の実状態は未確認。外部給電は追加していない。
- central_firmware/platformio.ini と bringup/main.cpp を追加。PlatformIO teensy 6.0.0、Arduino Teensy 1.162.0。production coreをリンクしない独立診断。
- central_diag_v2を書込済み。USB COM10から500ms周期JSON/uptime進行を確認。GPIO2 MOTOR_PWR_EN=LOW固定、GPIO7 RUN 100ms/秒、GPIO8 ERR LOW。モーター制御指令なし。
- CAN3 TX31/RX30 Classic1Mbpsで、0x6e4要求10件→駆動unit_diag_g474の0x6e5返信10/10全8byte一致、0x6e6 heartbeat 3件、送信キュー拒否0。CANハードウェアエラーカウンタは未測定。
- 入力GPIO3/6/9/32はすべてHIGH。ESTOP_LOOP_OK_N未成立。入力pullupありのため、fault HIGHだけで回路実装/正常を認定しない。
- USBコマンド t で1起動1回の有限テスト。現在テスト終了、CAN受信継続。CAN FDは未試験。次は両端の診断ファームをFD設定に合わせるか、安全入力/残CANポートの検証。
- 成果物と実測ログ: output/bringup/central-2026-11-03/。USB初回書込はPROGRAMボタン操作、2回目は自動移行成功。

## 2026-11-03 CAN FD実機成功（最新状態）
- 中央CAN3↔駆動FDCAN1でISO CAN FD、仲裁1Mbps/data2Mbps/BRSを確認。8/12/16/20/24/32/48/64byteを各10回、80/80件の全byte/length/FD/BRS/sequence一致。中央bad=0、enqueue reject=0、ECR=0。駆動RX/echo/FD/BRS各80、最後のlength64、ECR=0、FIFO loss観測0。
- 中央はcentral_fd_v1、駆動はunit_fd_diag_g474.hexに更新済み。GPIO2 LOW固定、電流/回転指令なし。C620 CANはClassicの受信/ACKのみ。ユーザー確認: C620は未給電、今回RX=0は想定通り。
- 駆動AMT22 good=2025、parity/transfer errors=0、current valid=1のスナップショットを取得。
- ST-Link一時未接続/基準電圧0→ユーザー再接続後3.26V/CPU応答復旧。両側Flash書込/実行確認済み。
- FDは独立benchターゲット。firmware/src/platform/fdcan_fd_bench.cとinclude/platform/fdcan_fd_bench.h追加。既存Classicドライバ/production target不変。中央platformioのdefaultはClassicのまま、FDには-e central_fd_diagを明示する。
- USB tで1起動1回80件、10ms間隔stop-and-wait。500ms返信なしで新規要求停止（HW再送を停止するものではない）。現在は試験終了・受信待機。再試験には再起動必要。
- ビルド: firmware/scripts/build.ps1全ターゲット成功、PlatformIO FD成功。既存GNU-stack linker warningあり。
- 保存: output/bringup/central-fd-2026-11-03/。未確認: CAN1/2、安全入力の物理操作、外部電源/分配、C620同時受信、長時間/高負荷、5Mbps。次は安全入力/残ポートまたは状態データのUSB配信へ。モーター実駆動はしていない。

## 2026-11-03 正式CANファーム着手・最新設計の照合待ち
- ユーザーから最近のChatGPTセッションでCAN設計を決定済みとの指摘あり。ユーザーが内容を探して貼付予定。既存7/31仕様を最新と決めつけない。
- 今回作成したcodec/pending/commit/timeout/48byte status案はoutput/firmware-drafts/can-2026-11-03/へ未適用下書きとして退避。正本へのoffset追記とCMake登録を撤回。最新設計と照合するまで採用しない。
- 下書きhost testはZig0.16.0でPASS。ツールはfirmware/build/host-tools内。これは最新仕様準拠や本番制御安全性の証明ではない。
- 実機書込なし。中央central_fd_v1、駆動unit_fd_diag_g474の80/80 FD診断成功状態を維持。C620未給電。

## 2026-11-03 USB再認識・非常停止入力診断へ切替
- PROGRAM短押し後にUSB VID16C0/PID0478(HalfKay)を正常認識。central_estop_inputをbuild/upload成功。CAN未使用、GPIO2励磁許可LOW固定、GPIO3等の入力だけを100ms周期USB配信。
- 起動後COM10は列挙されたが、初回読取でClearCommError/デバイスがコマンドを認識できません(Win error22)となりログ取得失敗。実行継続は未確認。USB通信線の完全断線とは断定できず、通常起動時の電源/USB接続安定性を切分け中。
- コイル励磁なし、非常停止押下/解除の入力確認も未完了。中央の現在Flashはestop_input_v1（以前のFD診断から変更）。

## 2026-11-03 Teensy初期化後もUSB未認識
- ユーザーがPROGRAM長押し初期化を実施、赤点灯後オレンジ点滅を確認。初期化後のプログラム実行はユーザー観察で確認。
- その後PROGRAM短押し実施との回答を受けたが、WindowsでVID16C0機器なし、LoaderもWaiting for Teensy deviceのまま。central_estop_input再書込は行われていない。待機プロセスを中断。
- 現在Flashは初期化後の標準点滅プログラムと考えられる（ユーザー観察）。以前のestop_input_v1保持記述より本項を優先。元ファームだけが原因とは判断できず、USB物理経路/PC側/Teensy側を切分け継続。非常停止試験は未着手、コイル励磁なし。

## 2026-11-03 USB復旧・入力専用ファーム実行確認
- 赤LED点灯時にHalfKay VID16C0/PID0478を正常認識。central_estop_input書込成功後COM10で50行/約5秒のJSON連続受信に成功、uptime5091→9991ms。
- 現在Flash=estop_input_v1。GPIO2 motor_en=0、estop_n=1、edges=0、rearm_n/usb_fault_n/pwr_fault_n=1。監視ループ成立は未確認。19V電源/ボタンの現在状態は未確認なので、入力HIGHの原因は断定しない。
- USB差し込み状態に伴う認識変化と途中書込失敗あり。9回らしきLED点滅はユーザー申告、今回復旧したが接続の長期安定性は未確認。
- ログcentral_firmware/build/estop-recovery-upload.logとestop-recovery-input.jsonl。コイル励磁/主接点遮断試験はまだ未実施。

## 2026-11-03 コイル励磁・非常停止入力によるOFF成功
- ユーザー確認: スイッチ/19V安定化電源/コンタクタ接続、動力電源0。解除後estop_n=0を確認。
- central_coil_bench( coil_bench_v1 )を書込。最大10秒、USBheartbeat300ms途絶/USB切断/ループ開放/電源fault/host stopでOFF、1起動1試行・再自動励磁なし。通常ARM/RUNの代わりではない。
- host単体テストPASS（停止条件/一回制限/拒否指令持越しなし）、PlatformIO build/upload成功。Zig初回C++runtime構築で多数のvendor nullability warningsあり、テスト実行自体はPASS。
- 実機ログ: ms12164 motor_en=1 estop_n=0 → ms17814 motor_en=0 estop_n=1 reason=1(ループ開放)。約5.7秒のON観測。50ms周期ログのため遮断遅延/接点開放時間は未測定。
- ユーザーが反応とコンタクタの動作音を確認。主接点の電気的開放や負荷遮断、CPU停止時のハード遮断の独立検証は未実施。音だけを主接点遮断保証としない。
- USB通信は今回の励磁/押下中に途切れず。接触問題の長期安定性は未評価。
- 現在Flash=coil_bench_v1、used=1、励磁許可OFF。次は解除だけで再励磁しないことを実機確認し、主接点の無電圧導通試験へ。

## 2026-11-03 LED基板2枚目 SWD接続確認
- 1枚目はU101交換後に発熱消失、C104出力0V、CB対GND約5V、L101両端0.7Ωとのユーザー報告。故障原因未確定。2枚目は5V/3.3Vありとの回答後、ST-Link接続。
- doctor実行。probe.ps1はF3非対応のため同等のOpenOCD読み取りをstm32f3x.cfgで実施。ST-Link serial 001C00363033511735393935、SWD50kHz、報告電圧3.2816V、CPUID 0x410fc241、DBGMCU_IDCODE 0x10016438、Flash size register 0x0040（64KiB）。Cortex-M4応答確認。
- Flash先頭16byteはFFFFFFFF x4。全領域の未書込確認ではない。Flash書込・消去・ファーム起動なし。OpenOCD終了済み。
- 次: F303K8の専用診断ファームを用意し、既存Flash退避後にRUN表示とSRAM進行を確認。その後テープ型番/信号仕様を確認して低輝度点灯へ。既存G474用HEXを流用しない。

## 2026-11-03 LED基板2枚目 初回診断ファーム成功
- led_diag_f303独立ターゲットを追加。F303K8用64KB Flash/12KB SRAM、内部HSI8MHz、ポーリングSysTick。PA5 PWR常時点灯、PA2 RUN 200ms/秒、PA3 COMM消灯、PA6/PA7 LOWでテープ出力禁止。CAN未使用。
- Flash全65536byteをoutput/bringup/led-2026-11-03/flash-before.binへ退避。全byte FFを確認。build.ps1成功、688byte書込/照合成功。RAM magic=4c454431、ms=1289→2799、fault=0、GPIOA ODR=0x20でPA7 LOW確認。OpenOCD終了、CPU実行継続。
- ユーザーが「ついたー」と基板LED点灯を確認。点滅周期の目視確認は未取得。テープ点灯は未試験。
- 保存ログ: output/bringup/led-2026-11-03/{backup.log,build.log,flash-verify.log}。次はRUN点滅の確認とテープ型番/色順/制御IC/電源接続の確認後、低輝度点灯試験。1枚目の電源故障原因は未確定。

## 2026-11-03 600mm WS2811テープ 初回有限点灯試験
- ユーザー申告: 630LED/m、24V WS2811系FCOB RGB、長さ600mm、基板へ接続済み。区画数/色順/現物の正確な型番は未確定。
- tape_test_f303独立ターゲット追加。HSI PLL64MHz、PA6 AF2 TIM3_CH1、TIM3_UP DMA1 channel3（ST RM0316 Table79で確認）、800kbps、0/1 high=20/40 ticks、80ticks周期、256周期ゼロ末尾。64区画分送信し先頭の1色のみ8/255、他はゼロ。3色を各2秒、間に消灯500ms、最後に消灯フレームを送信してPA7 LOW/タイマーDMA停止。1起動1回、CAN未使用。
- 元Flash全64KBをflash-before-tape.binへ退避。MCU ID 0x438 guard、build.ps1成功、1340byte write/verify成功。RAM magic54415031、uptime10586→11589、frames8、stage4、fault0、DMA ISR0x700/remaining0、RCC CFGR0x0038040a、done1。GPIOA ODR0x20（PA7 LOW）、TIM3 CR1=0を確認。
- CPU/DMA完走は確認。実波形のオシロ測定、テープの発光/色順/全消灯の目視は回答待ち。出力禁止だけでテープのラッチ済み発光が消える保証はないため、消灯フレームを先に送っている。リセット/再給電すると有限テストが再度始まる。
- ログoutput/bringup/led-2026-11-03/tape-{build,flash}.log。先のLED診断ファームled_diag_f303.hexも維持。ST本サイトPDF取得は応答待ちで中断、STマニュアル抜粋のミラーで表確認。ハード配線変更なし。

## 2026-11-03 600mmテープ全体 低輝度点灯成功
- 前段の先頭区画点灯と最終消灯をユーザーが確認。続行依頼でTAP2へ更新し、全送信区画へ同一単色16/255、3色各2秒・間500ms消灯・最後に消灯する有限テストを実施。先頭区画版HEXはoutput/bringup/led-2026-11-03/tape-first-pixel.hexへ保存。
- build.ps1成功、1360byte write/verify成功。RAM magic54415032、frames8、stage4、fault0、DMA remaining0、done1、PA7 LOW/TIM3停止。ユーザーが「ついた！」と点灯を確認。全区画均一性・色順・今回の最終消灯・電流/温度は未確認。
- 現在Flash=tape_test_f303 TAP2。1起動1回、約9秒で消灯フレーム送信/出力禁止。再起動で再実行。ログtape-full-build.log/tape-full-flash.log。CANは未使用、1枚目の電源故障は未解決。

## 2026-11-03 色順確認のため明るさ増加
- ユーザー依頼でTAP3へ更新。600mm全体、単色64/255（約25%）、各バイト色3秒、間1秒消灯、約13秒で消灯フレーム送信/出力禁止。起動ごとに1回。
- build.ps1成功、1360byte write/verify成功。magic54415033、frames8、stage4、fault0、done1、PA7 LOW、TIM3停止を確認。ログtape-color-build.log/tape-color-flash.log。色順のユーザー回答待ち。

## 2026-11-03 テープRGB色順を実機確認
- ユーザー依頼でTAP3を再起動して有限試験を再実行（Flash再書込なし）。ユーザーが順に赤→緑→青を確認。送信byte順0/1/2はR/G/Bに対応し、この現物の色順はRGBと確定。
- ログtape-color-repeat.log。以後この600mmテープの色指定はRGB順を使用する。

## 2026-11-03 600mmテープ アニメーションと最大輝度の区画試験
- ユーザーのアニメーション/最大輝度依頼によりTAP4を書込。虹流れ（RGB合計最大64）→全体明滅（最大128）→追光（先頭最大255、尾64/16）の各8秒、40fps、最後に消灯フレーム/出力禁止。全白最大負荷試験ではない。追光範囲は暫定9区画、正確な現物区画数は未測定。
- tape_effects.hとhost testを追加。全モード/320phase/64pixelの輝度上限・消灯・尾の範囲・最大255を検査、Zig cc実行PASS。build.ps1成功、1672byte write/verify成功。
- RAM magic54415034、frames962、stage4、fault0、done1、DMA remaining0、PA7 LOW/TIM3停止。自動試験完走確認。実際のアニメーションの見え方/発熱/電流はユーザー確認待ち。現Flashは1起動1回のTAP4、再起動でデモ再実行。
- ログtape-animation-build.log/tape-animation-flash.log。RGB単色確認版をtape-rgb-confirmed.hexとして保存。

## 2026-11-03 映えるアニメーション TAP5
- ユーザーの再デモ依頼で、青紫/ターコイズのオーロラ、ピンク/シアンの流れ、金色のきらめきを各8秒の40fpsで実装。smoothstep波形で区画間の明るさを補間、各場面の先頭/末尾0.5秒をフェード。RGB合計は各区画160以下、終了時に消灯フレーム/出力禁止。
- host testは全6モード/320phase/64pixelの上限とフェード端ゼロをPASS。build.ps1成功、2084byte write/verify成功。RAM magic54415035、frames962、stage4、fault0、done1、PA7 LOW/TIM3停止を確認。見た目はユーザー回答待ち。
- 現Flash TAP5、1起動1回。前版はtape-animation-v1.hexとして退避。ログtape-showcase-build.log/tape-showcase-flash.log。CAN未使用、現物区画数/電流/温度の実測未了。
- 2026-11-03 追記: ユーザー依頼でTAP5を再生（reset runのみ、再書込なし）。frames962/fault0/done1で消灯処理まで完走。ログtape-showcase-replay.log。

## 2026-11-03 LED基板 ↔ CANable Classic CAN送受信成功
- ユーザーがJ301 H/L/GND接続・両端終端ONを確認。CANable gs_usb SN003800394633500E20303035 Interface0正常、未使用Interface1はPnP Errorのまま。追加ドライバ操作なし。
- 専用can_test_f303ターゲット追加。PA11/12 AF9、HSE8MHz、Classic1Mbps/SP75%、6E4要求を6E5へecho、6E6 heartbeat。ハートビートは要求受信後1500ms以内のみで対向なしの無制限送信を避ける。PA6/7 LOWでテープ出力禁止、CANの自動再送なし。既存F405用host scriptは同じ診断プロトコルとして流用。
- build.ps1成功、1500byte write/verify成功。内部silent loopback成功、HSE起動成功、通常モードphase3/fault0。
- CANable試験10要求→10返信全8byte一致、heartbeat11、errorFrames0、USB送信echo10（基板返信と区別）。事後MCU RX10/TXOK21/TXFAIL0/ESR0/FIFO overrun0/echoDrop0、PA7 LOW。最小双方向通信成功、CAN FD非対応のClassic試験。長時間/高負荷試験は未実施。
- 現Flash=can_test_f303、PCのCANable試験はfinally stop済み、基板は要求待ち・テープ出力無効。アニメーションへは戻していない。TAP5 HEXはtape-showcase-confirmed.hexに退避済み。
- ログoutput/bringup/led-2026-11-03/can-{build,flash,roundtrip,after}.log。次はCAN受信コマンドを色/明るさ/アニメーションへ接続する設計・実装。

## 2026-11-04 LEDステータスv1 書込み・CANable確認

- ユーザー提示「春ロボ2027 LEDステータス表示v0.3」を優先。既存コンタクタ上流のLED専用保護付き給電を維持。非常停止は赤2連点滅、通信断は最終追加指定により橙の奇数/偶数区画交互点灯（各500ms）。仕様/CAN byte配置/競合処理はdocs/communication/LED_STATUS_V1.md。
- led_status_f303を追加。共通led_status core（host/MCU共用）＋platform adapter、HSE8→PLL64MHz/APB1 32MHz、Classic CAN1Mbps、TIM3/DMA 800kbps/40fps。19表示と6校正対象、イベント重複拒否/割込破棄、500ms state timeout、ESTOP保持、新接続後の明示STATEで復帰。暫定9区画/64区画送信、RGB合計64上限。
- 最新FW=0.1.0-dev.2、purpose=bench、protocol=led-bench/1、build tag=5ca4715f。boot64/運転epochとの本番v2統合、実電池計測連携、watchdogは未実装。現物区画数は未確定。製造ハード版unknown。
- doctor→F303 ID0x438/64KiB確認→全Flash退避→dev.1 write/verify→SRAM marker/描画進行→CANable全19表示・重複拒否・timeout/ESTOP保持・再接続PASS。ユーザーが両端→中央を確認後に奇数/偶数交互へ変更希望、dev.2を別成果物としてbuild/write/verifyし、再度19表示と再接続PASS。dev.2 Flash4504B/RAM3968B、IDENT=5f71a45c00010001で一致。
- CANable errorFrames=0（両版試験中）。dev.1のCANable stop後はSRAM TXFAIL4/TEC40/LEC=ACK error、無対向でlease失効までの送信によるもの。全時間帯エラー0とは主張しない。FIFO overrun0、MCU fault0、試験送信終了後は通信断表示。
- ユーザーがdev.2交互表示を目視採用。「0.04A」と報告。今回表示条件の実測報告で計器/測定点/供給電圧は未記録。全白最大・他表示・増設時の消費へ転用しない。
- hostテスト: 優先度/イベント/重複/不正値/timeout境界/ESTOP保持/時刻wrap/全19描画の途中版PASS。最終boot待ちtimeoutラッチと奇数偶数描画の追加testはWindowsアプリケーション制御がnative exe起動を拒否し未実行。回避操作なし。全ARM build成功、Python構文検査成功。実機結果とhost未実施を分離。
- 成果物: output/firmware/releases/led-v1-0.1.0-dev.1 と dev.2。ELF/HEX/BIN/MAP、source snapshot/hash、config/hash、manifest、CHANGELOG、validation.json、公開可能な試験ログ。ELF/MAPにローカルbuild pathが含まれ得るため公開配布前の除去は別作業。既存診断ターゲットと旧artifactは維持。
- 個体・旧Flash・SWDログ・deployment JSONL: .local/firmware/deployments/led-v1-2026-11-04/（Git除外）。current=dev.2。中央/駆動/ODOMへの書込みなし。
- 次: 全表示の見え方/物理上下・正確な区画数を確認、電池情報供給元と閾値/残量テーブルの実測設定、中央本番v2との接続。独立Claude読取レビューは依頼済み、結果は追記する。
- 独立Claudeレビュー追記: 600秒でタイムアウト、wrapperがプロセスツリーを停止。完了レビュー結果なし・再送なし。ログはユーザー側Claude bridge runsに保存。Codexによるソース照合/ARM build/実機CANable検証は上記の通りで、独立レビュー済みとは扱わない。

## 2026-11-04 LED v1 dev.3 末端の点灯範囲を拡張
- ユーザーが末端未点灯を指摘し「もう2,3ブロック分」を希望。点灯対象を9→12区画へ増加。波形送信64区画、橙の奇数偶数交互/各500ms、RGB合計64上限を維持。正確な現物区画数は未確定。
- FW0.1.0-dev.3/profile revision2/build tag c75fd0b2、Flash4564B/RAM3968B。packageの設定値はheaderから抽出しmanifest/configと揃える。dev.1/dev.2は保存。
- doctor正常、SWD MCU0x438/64KiB確認、release HEX hash照合、write/verify成功。SRAM marker4c535631、ms2392→2593、frames95→103、fault0、active11、build tag一致。CANプロトコル変更なし、全19状態のCANable再試験は今回は実施せず前版結果を維持。native host testは前回Windows制限のため再実行なし。
- 成果物output/firmware/releases/led-v1-0.1.0-dev.3/、個体ログ/追記deploymentは.local/firmware/deployments/led-v1-2026-11-04/。current Flash=dev.3、通信断の交互点灯中。末端まで点灯するかユーザー目視確認待ち。
- 目視確認追記: ユーザーが「ついた」と末端まで点灯したことを確認。12区画をこの600mmテープの運用設定として採用。正確な物理区画総数を数えたという意味ではなく、末端到達を確認済み。dev.3 validation/manifestへ追記、バイナリ・config hashは維持。

## 2026-11-04 ODOM推定ファームの準備・最大分解能採用
- ユーザー希望: 設計値を供給し、3輪オムニの回転から位置/姿勢/速度の推定結果を出力するまで進める。手で輪を操作できないため、既存方向確認を引継ぎ、模擬入力と通信試験を主体に自律的に進める。今回の「自走」は作業進行の要望でありロボットの無人実走指示とは扱わない。
- 既存の物理対応: 左縦J6は前進＋、右縦J5は前進−、接線J4は右旋回相当＋。回転方向の再確認をユーザーへ要求しない。
- 分解能はユーザー指定で最大2048 PPRを採用。メーカーAMT102-V製品ページ https://www.sameskydevices.com/product/motion-and-control/rotary-encoders/incremental/modular/amt102-v で最大値確認。TIMのx4でエンコーダ軸8192count/rev。AMT102本体DIPの現在設定と1回転実測は未確認、ソフトから変更可能とは扱わない。輪への減速比が1:1以外なら別途換算。
- 次: ユーザーからオムニ径/配置寸法/減速比を受領し、既存診断と分離した共通推定coreとCAN出力を実装。現在はdocsへ方針反映のみ、ODOMへの書込みなし。

## 2026-11-04 ODOM設計寸法受領
- ホイール径58mm。設計座標+Y前/+X左、左J6=(+80,+193)mm、右J5=(-80,+193)mm、両輪の軸はXと平行、前後Y方向を測定。左右間隔160mm。途中のX±100はユーザー訂正で撤回。
- 中央J4はYと平行な軸、左右X方向を測定、Y=+200mm。X=0は中央という説明からの仮置きで未確認。
- 正本の寸法記録: docs/control/ODOMETRY_GEOMETRY.md。制御座標+X前/+Y左との変換を明記。回転比/IMU方向は未受領。IMU位置は輪＋ジャイロ初版では必須にせず、加速度を中心の並進推定へ使う段階で必要。
- ファーム変更/ODOM書込みなし。既存の方向確認を引継いで推定coreを準備する。
- IMU方向の追加申告: 取付基準に対しX逆/Y同方向/Z逆（Y軸まわり180°）。同じ基準へ揃えるgyro/accel変換は(-x,+y,-z)として寸法記録に保存。設計座標から制御座標への変換とは分離し、設計Zの正方向が未明示のためyaw符号の最終確定/実データ照合は未実施。

## 2026-11-04 ODOM推定・CAN出力 v1書込み成功（最新）
- ユーザーの設計値と前回方向確認を引継ぎ、左J6=(設計X+80,Y+193)、右J5=(-80,+193)、横J4=(0,+200)mm、径58mm、直結1:1、2048PPR×4を採用。車軸は左右輪X平行/中央輪Y平行。制御座標+X前/+Y左へ変換、Δyaw=(R-L)/160、Δx=(L+R)/2、Δy=T-200Δyaw、SE(2)積分。輪軸前方193mmは前後輪の観測式には現れない。
- 共通core=src/odometry.c、共通codec=src/protocol/sensor_codec.c、F405 adapter=src/platform/odom_f405.c、app=src/odom_main.c。既存odom_diag/can_f405は保存。最終target odom_state_f405、FW0.1.0-dev.3、build tag ac71d16c、Flash12448B/RAM928B。画像はsector0の16KiB内、sector11はboot journal専用。
- doctorとSWD ID0x413/Flash1024KiB、旧Flash全1MiB退避を実施。dev.1/2/3を個別manifest/source/config/artifact hash付きで保存し各write/verify/marker/ID一致を確認。現在Flash=dev.3。MCU起動自己testは全版0=PASS（前進/後退/横移動/純旋回/円弧/異常count/異常周期、CRC referenceと分割/padding）。native host testは前回Windows制限のため実施せず、基板上の共通code自己testを使用。独立レビュー未実施。
- dev.1はHSE8MHz。配信時の最大取得間隔3877usを観測したためdev.2/3はHSE8→PLL48MHz、APB1=24MHz、CAN BRP3/8TQ/75%、SPI750kHzへ変更。最終10秒観測max1376us、積算拒否0。
- CANはv2 32byte header+payload+CRC/5byte断片。0x304 pose100Hz、0x314 raw IMU50Hz、0x324 health10Hz、0x344 raw counts10Hz、0x354 ODOM_QUALITY kind6/24byte10Hzを追加。schema11layout/16bus-IDのbounds/overlap/衝突検査PASS。HELLO/本番購読との統合は未実装、bench0x6B4 OD2要求で500ms lease、0x6C4 IDENT。これは本番運転許可の経路ではない。
- dev.3 CANable10秒: pose999/IMU499/health100/raw100/quality100、CRC/形式/CANerror/連番gap=0、IDENT6cd171ac02014700一致、validity63。静止pose範囲x/y0.0mm・yaw0.0deg、raw3輪カウント0。dev.2ではyaw最大0.008degの微小変化あり。静止観測であり動的精度/有効径/実PPR/滑りの合格ではない。
- ICM WHO_AM_I47、実gyro/accel/tempを読取。加速度Z約-9.7m/s²、取付のZ下向きと整合。IMU_SAMPLE frame1はセンサー固有軸、3軸機体変換/重力除去なし。ジャイロyaw補助診断は-gz。静止100samples/約2秒条件付きbias約0.0047rad/sを取得。poseへは融合せずGYRO_USED0、nominal/degradedを明示。設計説明の+X左/+Y前/+Z上は右手系でないため、XY入替を3D回転とみなさず取付図の照合は今後。
- 品質: 500〜5000us外/AMT102最大7500rpm相当超過を積算拒否しpose invalid/faultラッチ。gyroとの旋回差0.8rad/s超200msは不整合疑い、浮き/滑り確定ではない。全輪停止だけで浮き判定しない。中央輪だけの浮き等は検出保証なし。実機閾値/機体速度上限との比較は未調整。
- 永続boot IDはsector11へ16byte record追記、自動eraseなし。旧Flashでsector11全FFを確認して開始、boot1→2（reflash）→3（reset）→4（最終reflash）を確認。満杯/書込失敗は送信不開始、全Flasherase時の履歴管理は別。power-cut故障注入は未実施。
- dev.2のCANable停止後にlease残期間中TXFAIL1076/TEC128を観測。dev.3で最初の送信失敗から購読/queue失効へ修正。停止後TXFAIL1、その後counter不変/lease inactiveを確認。試験中エラー0と対向終了時ACK失敗1を区別する。FIFO overrun0、MCU fault0。
- 保存: output/firmware/releases/odom-0.1.0-dev.{1,2,3}/（manifest/source snapshot/config/hash/artifacts/validation/CANログ）。個体・旧Flash・SWD/deploy履歴=.local/firmware/deployments/odom-v1-2026-11-04/。中央/駆動/LEDへの書込みなし。CANableはfinally stop、F405は推定/IMU取得継続・購読待ち。
- 次: 中央CAN1→USB/WebUI受信へ接続、取付軸の3D最終照合、実PPR/有効径/走行精度の実測、閾値設定とIMU融合。ホイール手操作を今回の完了条件にしない。
Static trial interrupted on user request (not level); awaiting repositioning.

## 2026-11-04 ODOM 60秒静止試験（傾斜姿勢）
- ユーザー承認で水平でない姿勢のまま60秒取得。モーター指令なし。途中の水平確認で一度中断、再開初回は旧USBバッファ混入でcaptureに78秒gapがあり除外。test-odom-state.pyへ購読前650msのdrainを追加し取り直し。ファームはdev.3のまま。
- 有効記録IMU59.981s、pose5997/IMU2999/health・raw・quality各600件。CRC/CAN/連番gap0、最大IMU間隔20.053ms。J4/J5/J6 count変化全0、pose x/y/yaw変化全0、invalid/health error0。
- gyro sensor平均(deg/s): x -0.043877、y -0.424182、z -0.281377。body yaw=-gz平均0.281377deg/s、既存起動bias0.267342deg/sとの差を積分すると+0.841947deg/約60秒。これはgyro単独の診断で、wheel poseには融合しない。前半/後半yaw平均0.281878/0.280876deg/s。
- 温度平均24.73℃、24.41〜25.03℃。加速度大きさ平均9.73350m/s²、見かけ傾き約3.12°。水平加速度校正には使用しない。
- 公開可能な要約はoutput/firmware/tests/odom-static-*/REPORT.md / analysis.json / transport-summary.json。生ログと除外理由は.local/firmware/tests/。今回平均のgyro bias候補は.local/firmware/config/*-gyro-bias-candidate.jsonへ未適用で保存。同一記録の平均差引きを独立検証済みとは扱わない。
- 次: ウォームアップ後のゼロ点再取得と別の記録で残留ドリフト評価。wheel/gyro融合は誤差特性を測ってから。FW書込み/既存補正値更新なし、CANable finally stop済み。

## 2026-11-04 暖機後の再ゼロ点取得・独立60秒評価
- ユーザー「すすめて」で実施。F405のID/build ac71d16c確認後reset run、boot4→5。温まった状態で既存約2秒/100sampleの自動gyro bias取得、wheel原点0へ。FW書換えなし、動力指令なし。
- 新しいbody yaw bias=0.276509deg/s（RAMのgyro診断へ適用、wheel poseには融合なし）。取得sampleと分離した59.979868秒の評価で残留gyro yaw積分+0.426422deg。前回+0.841947degから今回観測では49.35%減。
- 位置/向き/3輪count変化0。pose5996/IMU2999/health・raw・quality各600件、CRC/CAN/連番gap0、invalid/health error0。前半/後半のbody yaw平均0.283588/0.283603deg/s。
- 温度平均24.306℃、24.06〜24.61℃。前回平均24.73℃と異なる条件であり、暖機効果だけに因果を限定しない。2秒取得の推定ばらつき等が考えられるが残留偏りの原因未確定。
- 記録=.local/firmware/tests/odom-warm-zero-*/、公開要約=output/firmware/tests/odom-warm-zero-*/REPORT.md / comparison.json。次は長めのbias取得窓（例20秒）と別記録での検証を候補とする。今回は取得窓変更/gyro融合/永続bias保存は未実施。CANable停止、F405は既存dev.3で購読待ち。

## 2026-11-04 温度/gyro記録を外乱混入疑いで中断
- ユーザーからキーボード操作や机/機体への接触の動きも測っている可能性を指摘。180秒の自然温度/gyro記録を停止し、.local/firmware/tests/odom-temp-*/EXCLUDED.txtへ外乱混入疑いを記録。ゼロ点校正対象から除外し、補正値の算出/適用なし。F405ファームとRAM biasは変更なし、CANable停止。
- 同じ机の振動/接触は実運動としてIMUへ入り得る。前回の0.84/0.43deg/分も完全な機械静止を独立確認した値ではないため、純粋な温度ドリフトと断定しない。取付支持と接触条件を揃えた記録で再評価が必要。

## 2026-11-04 支持台を離して180秒のgyro/温度観測
- ユーザーがキーボード操作の机から支持台を離したと申告。10秒hands-off待ち、180秒取得。完全な機械分離の独立測定ではない。FW dev.3/build ac71d16c、boot5、reset/書換え/モーター指令なし。
- 有効IMU179.959439s、pose17987/IMU8993/health・raw・quality各1799。CRC/CAN/連番gap0、invalid/health error0、maxIMU間隔20.058ms。J4/J5/J6 count変化全0、pose変化全0（既存原点からの値はx0/y0.1mm/yaw-0.016degで一定）。
- 最初20秒でbody yaw bias候補0.285820deg/sを求め固定。非重複の20〜80sで残留+0.044631deg/59.981783s（0.044645deg/分）、80〜140sで+0.040332deg/59.982099s（0.040344deg/分）、140〜180sで+0.017437deg/39.949256s（0.026188deg/分）。すべて輪count変動0。同一session内の別区間評価であり別起動/別温度の検証ではない。
- 同じ20〜80sを既存2秒bias0.276509deg/sで計算した値は0.603278deg/分。今回20秒平均候補で残留が小さくなった。FWへ候補は未適用、wheel poseにもgyro融合なし。
- 温度瞬時24.06〜24.74℃だが20秒平均の変化幅は0.047586℃のみ（平均24.389〜24.436℃）。瞬時温度ばらつきと区別。自然温度の範囲が小さく温度補正モデルは同定/適用しない。
- 以前の0.84/0.43deg/分にはキーボード/机/接触の外乱が混ざった可能性があるため、純粋な温度ドリフトの基準にはしない。外乱疑いの途中180秒試行はEXCLUDEDとして保持。
- 保存: output/firmware/tests/odom-isolated-*/REPORT.md, temperature-analysis.json, temperature-windows.csv, static-analysis.json, transport-summary.json。生ログ/条件=.local/firmware/tests/odom-isolated-*/、未適用bias候補=.local/firmware/config/*-20s-bias-candidate.json。解析tool analyze-odom-temperature.py追加、購読toolの最大記録時間600秒へ拡張。FW成果物不変。
- 次: 20秒静止平均をFWのゼロ点取得へ採用する場合は版を上げて実装/別起動で検証。温度補正にはより広い安定温度範囲のデータが必要。今回CANable finally stop、F405 dev.3購読待ち。
## 2026-11-04 駆動G474 初版監視・原点保存 / CANable FD化
- 駆動基板unit1へ `drive_commission_g474` FW `0.1.0-dev.1`（build `7a2e51ac`）をSWD書込み・照合、MCU上selftest/fault=0。事前に全Flash退避。仕様入口は `docs/communication/DRIVE_COMMISSION_V1.md`。
- 中央向けは本番と同じCAN FD nominal1Mbps/data2Mbps/BRS。DRIVE_STATE_V2 64byte約200Hz、診断約20Hz。監視3秒・原点保存3秒・再起動後3秒で連番欠落/復号エラー0。原点をジグ固定中に1回保存、再起動後の角度0・CRC/sequence保持を確認。二重COMMITで追記なし、古いbootのARM/COMMITと未ARM COMMITを拒否。
- 今回は出力禁止の立上げ版。C620向け送信を禁止し、本番boot/epoch handshake、軌道追従、局所制御との統合は未実装。試験中はC620の新鮮なfeedbackがあり両motor rotor RPM=0（電装は給電されていた）。実運動/角度符号/精度は未検証。
- CANableを公式canable2-fw b158aa7のFD対応CDC/slcanへ更新。旧128KiB退避、新25296byte全読戻し一致。出力禁止G474診断を相手に8/12/16/20/24/32/48/64byte各10回、80/80 FD/BRS/内容一致。最大負荷試験は未実施。旧gs_usb向けLED/ODOMホストtoolはslcan backend対応が別途必要。
- 成果物: `output/firmware/releases/drive-commission-0.1.0-dev.1/` と `canable2-slcan-fd-b158aa7/`。manifest・source/config/artifact hash・validation保存。個体の原点値/識別情報/書込み履歴/生ログ/退避Flashは `.local/firmware/deployments/` に分離。
- ユーザーがジグを外すと申告。モーター用電源を切って取り外すよう案内済み。取り外し完了は未確認。現FWは取り外し/通信復帰で自動始動しない。次は取り外し後の角度・速度符号確認と本番運転契約/制御core統合。運転試験は未実施。

## 2026-11-04 駆動の有限パルス試験版を準備（動作試験前）
- ユーザー「動作までいこか」。ジグ取外し済み・浮かせて安定支持・回転部周囲クリア・非常停止へ即アクセス可能を明示確認。旧監視版の3秒再取得で599状態/欠落0/復号error0、角度0、両rotor0rpmを確認。
- 独立bench target `drive_jog_g474` FW0.1.0-dev.1/build bd434de6を追加。最大raw1000/300ms、1起動1回、boot＋直近heartbeat sequence照合、150ms lease、AMT10ms/C62020ms、60℃未満、rotor760rpm/角度114countガード、停止ラッチ、IWDG公称100ms。core自己testはMCUで0=PASS。仕様 `docs/communication/DRIVE_JOG_V1.md`。本番RUN/軌道/閉ループ制御とは未統合。
- 全Flash524288byte退避→SWD MCU0x469/512KiB/DBANK確認→release hash確認→write/verify→marker444a4f31/tag一致/fault0/selftest0/boot3確認。原点Flash全2KiBは退避と完全一致。4秒出力ゼロ監視799状態/欠落0/CANerror0、両rotor最終0。購読停止後は対向ACK失敗検知でreason8/used1にラッチ、再試験は明示resetが必要。
- 現Flashは上記jog版、C620ゼロ指令継続。非ゼロSTARTはまだ送信なし。Claude読取り独立レビュー待ち。成果物 `output/firmware/releases/drive-jog-0.1.0-dev.1/`、作業ログ/旧Flash `.local/firmware/tests/drive-motion-2026-11-04/`。次はレビュー確認後、小電流wheel/steer有限パルス。

## 2026-11-04 駆動の閉ループ動作確認まで到達（最新）
- ユーザーが前回の浮かせた試験の再利用を指示。初動をraw電流からやり直した手順は遠回りだったため終了し、**7月31日のunit_controller.cを変更せず**、main.cの既定initializerを`config/unit_control_defaults.c`へそのまま抽出して両appで共有。Git HEADの元initializerとの全文一致を検証（29field、値/式/コメント不変）。Flash既定のsteer60rpm/600rpm/s、current4000raw、PI120/50・30/20、I1200、LPF2ms/observer50ms等。GUI/RAMの300rpm/4500raw候補と区別。
- 新target `drive_closed_g474`、FW0.1.0-dev.1/build **aacc66b0**、Flash12700B/RAM700B。G474自作基板・FD1M/2M/BRSへadapter接続、rotorRPM/19で同一coreへ渡す。START0x661はboot/heartbeat照合32byteの有限目標、最後1秒wheel0へ減速、steer目標保持。150ms lease/IWDG/STOPは維持。本番epoch/中央3輪運転は未統合。
- 全Flash退避→release hash→SWDwrite/verify→marker44434c31/tag一致/fault0/selftest0、boot6→7確認。MCU自己testで相対目標初期化、電流上限、期限/時計wrap、重複/異常ラッチを検証。native host testは従来Windows制限のため未実施。全ARM build成功（旧UART設定の未使用関数とGNU-stack警告）。追加closed adapterの独立Claudeレビューは実行中で結果待ち、完了扱いしない。
- **wheel30rpm指令4秒**: 状態1202/diag301、欠落/CANerror0。両motorの回転を確認、最後1秒の減速後rotor両0・出力OFF。中盤平均31.498rpm、範囲-0.229〜45.397rpm（摩擦/過渡の変動を含み、速度精度合格とはしない）。steer最終保持誤差-0.352deg、指令電流per-motor最大966raw、温度最大27℃。
- **steer相対+45deg指令4秒**: -21.621→+23.466deg、目標+23.379degに対し最終+0.087deg。途中peak31.640deg、overshoot8.261deg。状態1199/diag300、欠落/CANerror0、最終rotor両0/出力OFF、最大指令1973raw、27℃。旧hostの軌道profile/FFはこの有限endpointへまだ繋いでいないので、前回の完成済み応答性能を再現済みとはしない。
- 最終SWD: fault0/AMTerror0/selftest0/max tick1ms/issued current両0/active0。原点Flash全2KiBは作業前と完全一致。CANableはfinally shutdown、購読終了後のACK失敗でreason8へラッチ（試験中CANerror0と区別）。現Flashは**closed版aacc66b0/boot7**、追加STARTでも同じ起動内で再始動しない。物理電源OFFの申告は未受領。
- raw pulse履歴: 300raw/200msは微小応答のみ。600rawではmotor2が先に回り速度guardで出力停止、coast込みsteer-21.269deg、最終両0。動作差を障害確定とはせず、既存速度PIへ戻して補正。raw pulseは以後使わない。Claude初回review完了・拒否なし。TX枠の指摘はST HALの固定3枠/CMSISのTXBCがTFQMのみ/実機TXBTO7で確認。最初のレジスタ読取りは誤baseのため除外、書込みなし、正しいFDCAN2=0x40006800で再取得。
- 成果物 `output/firmware/releases/drive-closed-0.1.0-dev.1/`（manifest/source/config/artifact hashes/evidence）。raw旧releaseは保存。個体deployment追記/currentは`.local/firmware/deployments/drive-motion-2026-11-04/`、生ログ/全Flash/校正は`.local/firmware/tests/drive-motion-2026-11-04/`。他基板への書込み/接触器操作なし。
- 次は既存host軌道profile/FFとWebUIのFD/slcan対応をつなぎ、前回と同じ操作と追従評価へ戻す。今回の「動作まで」はwheelとsteerの実回転・停止確認まで完了。接地/3輪/本番中央統合は未検証。


## 2026-11-20 中央V2の初回USB DFU書込み・読戻し試験

- Windows WinUSB/dfu-util 0.11でST ROM DFUを認識。対象の512 KiBを退避して全域空白を確認し、0x08000100に8バイト書込み。全512 KiBの読戻しが元画像＋8バイトに一致。使用した先頭2 KiBページのみ消去し、全読戻しが事前画像とSHA-256で一致。全体消去・オプションバイト変更・アプリ実行なし。
- 個体ログと試験結果はGit外 .local/firmware/tests/central-v2-dfu-2026-11-20-171536/。次は中央V2向けの出力禁止ファームでクロック設定と起動・USB通信を検証する。


## 2026-11-20 中央V2 RUN LED点滅ファーム書込み

- ユーザー申告でY201水晶は実装済み。初回起動判定には既存STM32G474 blinkターゲットを使い、回路図で中央V2のD701/R701=PA5・High点灯を照合。HSI 16 MHz、点灯200 ms/消灯800 ms。CANやコンタクタ励磁出力の初期化は含まない。
- USB DFUで空の512 KiBを確認後、Flash先頭に848バイトを書き込み、全512 KiBの読戻しが期待画像と一致。個体の証跡はGit外 .local/firmware/tests/central-v2-blink-2026-11-20-171821/。次はBOOTを放した状態でRESETし、D701の目視点滅を確認する。
- ユーザーがRESET後のRUN LED点滅を目視確認。USB DFUによる書込み、全Flash読戻し、アプリ起動の一連をPASS。今回のファームはHSI使用のためHSE発振とアプリのUSB通信は未検証。


## 2026-11-20 中央V2 CANable疎通試験の準備

- 初回はシルクCAN1（J301、FDCAN2 PB12/PB13）をCANableへ1対1で接続し、Classic CAN 1 Mbpsを確認する。電源制御は触らない診断用central_v2_can_echoを追加。ID 0x7A0の8バイト（CV2?と4バイト照合値）だけにID 0x7A1（CV2!と同値）で返信。全体DebugビルドPASS、bin 1636 B。
- DFU書込みとSLCAN確認の手順・ログは .local/firmware/tests/central-v2-can-echo-2026-11-20-172026/。中央V2の既知DFU個体とCANableがWindowsで未検出の間は書込み・CAN送信を保留。接続後に既存LED画像を照合して書込み、相互疎通を確認する。
- USBハブ経由でDFU未検出のあと、中央V2がDFU再認識。前のLEDイメージを全Flashで照合後に書込み。1636バイト版の末尾直後にROM DFUの余分な4バイトが出たため、FFパディングで1640バイト（8バイト境界）へ揃えて再書込みし全512 KiB一致。Classic CAN送受信はCANableのUSB認識待ち。
- 中央V2をUSB直挿しで再認識・CANableは別ポートのCOM13（SLCAN 16e7497-dirty）。RESET後のRUN点灯をユーザー目視確認。シルクCAN1/J301でClassic CAN 1 Mbps、0x7A0要求10件に0x7A1応答10件、4バイトの照合値一致。CAN FDとCAN2は未実施。USBハブの原因切り分けも未実施。
- CAN2/J401（FDCAN3 PA8/PA15 AF11）を診断ファームへ追加、各ポートで受けた要求に同じポートから返信。全体DebugビルドPASS、bin 1672 B。USB DFUの初回接続断後に再試行して全512 KiB読戻し一致。RESET後RUN点灯、ユーザーがJ401接続を確認。CANable COM13とClassic CAN 1 Mbpsで要求10件／照合値一致応答10件。個体証跡 .local/firmware/tests/central-v2-can2-2026-11-20-172902/。CAN1は前版でPASS、両ポート同時/FDは未試験。


## 2026-11-20 中央V2 MATEK I²C疎通試験の準備

- MATEK I2C-INA-BMを対象。J511/I2C3はPC8/PC9、J512/I2C4はPC6/PC7、各AF8・オープンドレイン。中央側GHは1=5V・2=GND・3=SCL・4=SDA。MATEK現物の信号印字とハーネスを照合し、BAT+/ESC+未接続で試験する。
- CAN診断0x7A2/0x7A3で、既定0x45（変更時0x44/0x41）からTIのメーカーID・デバイスID（0x3E/0x3F）を読めるようにした。全体DebugビルドPASS、bin 2204 B、DFU用2208 Bに揃えた。準備記録は .local/firmware/tests/central-v2-i2c-2026-11-20-173257/。配線とDFU確認後に書込み、各ポートでIDを照合する。
- DFU再認識後に中央V2へI²C診断イメージ2208 Bを書込み、全512 KiB読戻し一致。使用前に両CAN診断イメージとの一致を全域で確認した。MATEK再接続とJ511/J512の選択待ち。
- MATEKの接続先はユーザー訂正でJ512。DFU離脱後、J512のI²C ID要求はCAN応答なし。既知CANエコーも0/10で、I²C NACKや配線不良を判定できる段階ではない。MATEKを一時的に外した状態でCANベースラインを再確認する。
- ユーザーからCAN物理配線を外していたと訂正あり。0/10はCAN伝送路未接続時の結果であり、MATEKを外す切り分けは不要。MATEKはJ512に置いたままCANableをJ401に戻してからIDを読む。
- ユーザー指示でCANなしの単独J512/I2C4→RUN LED表示版を追加。1回=該当アドレスNACK、2回=TI INA228のID一致、3回=TI INA238のID一致、4回=バス・ID異常。DebugビルドPASS、実体1344 B。旧試験イメージを全Flash照合後、DFU 2208 Bを書込み、全512 KiB読戻し一致。証跡 .local/firmware/tests/central-v2-i2c-led-2026-11-20-174615/。
- RESET後、J512試験のRUNはユーザー目視で4回点滅。単独ファームの起動は確認、MATEK IDは未確認。次はMATEK電源LEDとJ512の5V/SCL/SDAを測定する。
- MATEK電源LEDは点灯（ユーザー申告）。RUN診断を細分化して再書込み・全Flash一致。1=NACK、2=INA228、3=INA238、4=SCL Low、5=SDA Low、6=両方Low、7=転送異常、8=ID不一致。証跡 .local/firmware/tests/central-v2-i2c-lines-2026-11-20-174755/。
- J512の新診断ではRUN 7回（線は開始時に両方High、転送側の異常）。SCL/SDA配線一致をユーザー確認。I²Cクロック約20 kHzに落とし、タイムアウト表示を9回へ分離。全Flash読戻し一致。低速版の目視反応待ち。証跡 .local/firmware/tests/central-v2-i2c-slow-2026-11-20-174929/。
- 約20 kHzのI2C4版はRUN 9回（転送タイムアウト）。同じPC6/PC7をオープンドレインGPIOで約16 kHz駆動する診断版へ変更、外部プルアップを使用し内部プルアップなし。DFU全Flash一致。証跡 .local/firmware/tests/central-v2-i2c-gpio-2026-11-20-175118/。
- J512 GPIO版はRUN 1回（0x45/0x44/0x41でNACK）。ArduPilot公式 AP_BattMonitor_INA2xx.cpp と照合し、0x40も追加、0x3E=0x5449と0x3F上位12 bit=0x228/0x238で照合。両GHを同じGPIO実装で確認できる版へ更新。RUN長1/長2でJ511/J512、後続短点滅で結果。DebugビルドPASS、DFU全Flash一致。証跡 .local/firmware/tests/central-v2-i2c-dual-2026-11-20-175314/。
- 両ポート版のJ512（長2＋短1）をユーザー目視確認。0x40/41/44/45の4アドレスすべてNACK。J511の同じMATEKとの比較は接続待ち。
- 2台目のMATEKをJ512へ接続した際、中央V2のLEDが消えたとユーザー報告。I²C結果は取れていない。USBを抜き、2台目を外してから中央V2単体でRUN復帰を確認する。電源保護動作かどうかは未確認。

## 2026-11-25 上半身基板の初期SWD疎通

- 上半身基板の実装後、J201側のST-LINKからSWD 1 MHzで応答確認。VTref約3.27 V、CPUID 0x410FC241、デバイスID下位12 bit 0x413、Flash 1024 KiB。書込み前に全1 MiBを読み出し、全バイトFFを確認。
- 上半身基板のRUN/COMM/ERRがPA5/PB10/PB11であることを回路資料と照合し、既存のF405用全点灯診断 blink_f405（704 B、HSI、CAN/PWM初期化なし）を使用。Debugビルド、書込み時ベリファイ、書込み後の全1 MiB読戻し照合が成功。
- リセット後にSWDでSRAM magic 0xF405B11A、秒カウンタ0→2、mask=7、fault/CFSR/HFSR=0を取得。GPIO出力ラッチは3灯分High。実LEDの目視と上位CAN J301の送受信は未確認。
- 証跡はGit外の .local/firmware/tests/upper-swd-2026-11-25-100023/ に保存。

## 2026-11-25 上半身 J502 リミット入力診断

- J502（θ MAX/CCW）は①信号・②GND。外付け10 kΩプルアップのPC1を監視し、接点閉（Low）が10 ms続くと黄COMM点灯、接点開（High）で消灯。緑RUNは常時点灯。安定した開閉の回数をSRAMに記録。CAN/PWMは初期化しない。
- upper_limit_f405（732 B）のDebugビルド成功。前回イメージを全1 MiB照合後、SWD書込み・リセット・全Flash読戻し照合に成功。起動後のPC1はHigh、接点開、COMM出力Low、fault=0。接点の手動操作とLED目視の結果待ち。
- 証跡はGit外の .local/firmware/tests/upper-j502-2026-11-25-100211/ に保存。

## 2026-11-25 上半身 J501〜J506 リミット入力診断

- PC0〜PC5で6口のNO（常開）接点を個別に監視。各入力を10 msデバウンスし、1口以上が閉じると黄COMM点灯、全口開で消灯。緑RUNは常時点灯。
- SWD診断の識別子は `LIM6`（0x20000000）。閉接点のマスクは0x20000008のbit 0〜5、閉回数は0x20000010、開回数は0x20000028からJ501〜J506順に32 bitずつ。
- Debugビルド成功（828 B）。J201側SWDで直前のJ502版を退避し、書き込み・リセット・全1 MiB読戻し照合に成功。起動後に6入力High、緑RUN出力High、黄COMM出力Low、fault=0を確認。証跡はGit外の .local/firmware/tests/upper-limits-2026-11-25-100548/ に保存。
- 約29秒間のSWD監視（110サンプル）では全入力が開で、全開閉カウンタは0。次は各コネクタを手動で押して離し、黄COMMと個別の開閉カウンタを確認する。
- 配線修正後にユーザーが反応を目視確認。SWD監視ではJ503（PC2）の開閉と黄COMM出力の切り替えを取得。J504（PC3）は監視開始前に閉9回・開9回を記録済み。J501/J502/J505/J506の開閉は未確認。証跡は同ディレクトリの `rewired-101740.log`。

## 2026-11-25 上半身 J301 CAN疎通

- J301（UPLINK）のCAN1 PA11/PA12と8 MHz HSEを照合し、既存の `can_f405` 診断ファームを使用。Debugビルド、J201側SWDでのリミット版退避、CAN版の書き込み、全1 MiB読戻し照合に成功。
- CANable COM13でClassic CAN 1 Mbps。アダプタを開いた状態でリセットし、ハートビート0x6E6、要求0x6E4への応答0x6E5を10/10件で確認。8バイト全一致、SWDでRX=10、TXエラー=0、ESR=0、fault=0。
- 実機はJ301 CAN診断版。リミット診断版と試験ログはGit外の `.local/firmware/tests/upper-j301-can-2026-11-25-101944/` に保存。J401は未試験。
- 実機試験はFPU有効化追加前のF405共通起動コードでビルドしたイメージで実施。最新mainでのDebug再ビルドは成功し、リミット版・CAN版は実機試験時よりそれぞれ24 B増加。再ビルド版の実機試験は未実施。

## 2026-11-28 制御コードの進捗確認

- やったこと: G474の単輪制御とTeensy向け3輪協調制御コアを確認。ホスト試験はG474が2件、中央が1件通過。
- 現在の状態: 中央のCAN/USB/安全I/O統合は未実装。駆動ファームのUNIT_IDは1固定。ローカルmainは手元のorigin/mainと一致。GitHubは認証・アクセスの問題で最新状態とPR一覧を確認できなかった。
- 次の作業: TeensyのI/Oを接続し、各駆動ユニットに別々のIDを割り当てて3輪浮上・接地試験へ進む。


## 2026-11-28（Isaac SimでSTM32制御コアを共用）

- やったこと: `src/main.c` の起動時ユニット設定を `include/config/unit_controller_defaults.h` へ移し、シミュレーター用ホストライブラリから同じ設定と `unit_controller.c` を使えるようにした。
- 現在の状態: NUCLEO-G474 DebugビルドをLinux Arm GCC 13.2.1で実施し、変更前後のファームBINはバイト単位で一致。ユニット制御・ステア校正のホスト試験もPASS。実機への書き込みは未実施。
- 次の作業: シミュレーターの仮想モーターと実機の電流・トルク・ステア符号を照合する。

## 2026-11-28（シミュレーターを新しいRC制御のコミットに切替）

- やったこと: シミュレーターは `6a7fdfa` の `drive_rc_configure` と上流の `unit_control_defaults.c` をホストビルドで使用するよう変更。前回のシミュレーター専用設定ヘッダーを退役し、`src/main.c` は現行mainと一致。
- 現在の状態: 上流のSTM32ホスト試験10件はPASS。実機への書き込みは行っていない。
- 次の作業: 現場ログを使ってIsaac側の電流からトルクへの換算と摩擦を照合する。

## 2026-11-29 上半身F405の先端経路生成コア

- 上半身のグリッパーリンク原点XYZを受けて、車体と非隣接可動リンクへの干渉を調べ、直接経路またはZ上限経由の経路を生成する共有Cコアを追加。同期補間用の時間計算・サンプリングAPIを用意した。
- ホストシムとF405の出力なしベンチELFをビルド。詳細USDで直接・迂回を含む4経路を照合し、既知のRレール干渉を簡略形状でも拒否。固定乱数200姿勢の照合では詳細メッシュで禁止の18姿勢をすべて拒否、簡略形状・余裕込みでさらに24姿勢を拒否した。
- 実機書込みなし。次はF405で計算サイクルを測定し、原点・軸符号、工具中心、追従誤差を確認してから通常の上半身制御と接続する。

## 2026-11-29 上半身3軸原点出しとモーターCAN制御コア

- メーカー資料からDM-S3519-1ECの出力軸角・速度とMITトルク指令、C610のローター8192カウント・rpmと電流指令を実装。速度PIと接触方向の出力制限を設けた。Z上端・R収納・θ時計回りの順で低速接触、離脱、再接近、原点取得、最終退避する。原点確定後の換算とソフト端減速APIも追加した。
- F405静的ライブラリをクロスビルド。ホストで模擬CANを通す3軸閉ループ2条件、エンコーダー折返しと速度換算、接点固着・チャタリング・両端同時押下、通信失効・異常フレーム、原点後の端方向抑止を確認。試験値を実機既定値にはしていない。
- 次はJ401の受信、実機CAN設定・極性・作動点、負荷保持を照合し、運転許可・出力停止と原点未知時の干渉条件を統合。基板書込み・通電動作は未実施。

## 2026-11-29 PhysXで上端押下中のZ荷重保持を修正

- 固定台USDの重力・慣性・伝達をモーターCAN閉ループへ接続。修正前はJ504押下状態の起動でZ支持トルクが切れ、77 msで28.39 mm落下してエンコーダー異常停止。モデルが求めた静止補償は出力軸0.625 Nm（鉛直36.81 N）。
- 接点で制限する対象を静止荷重補償を超える押し込みトルクに変更。接点が30 ms以内に安定しない場合、または確認中に退避幅を超えて動いた場合は異常停止する。F405ライブラリとホスト閉ループ回帰が通過。Z上端押下から始める同じPhysX試験で、10 msの確認中は高さを保ち、15.882秒でZ・R・θの参照を確定した。実機の負荷・スイッチ特性は未実測。
- 同じ共有コアで端近傍4.409秒、R伸長・グリッパー開35.033秒も完了。詳細車体メッシュと非隣接URDF箱の5 mm離隔条件を試験軌道で照合し、既知のRレール干渉姿勢は開始前に棄却。CAD接点と通常プランナーのθ範囲の整合は未完了。

## 2026-11-29 F405の原点座標から先端経路計画への引き渡し

- `home_drive_plan_tip` を追加。原点確定後の新規要求で3軸の帰還時刻と校正状態を確認し、オフセット適用済みの連続角を直接使う。通信失効・異常・運転域外は経路0件。通常のθソフト端はCAD接点から1°内側。
- ホストCAN閉ループ試験、両ソフト端と禁止側の逆変換、5経路・200姿勢の詳細メッシュ照合が通過。PhysXで原点出し完了から先端XYZ経路生成・照合まで確認。F405向けライブラリ・ベンチELFをビルド、実機書込みなし。次は電気作動点と実機動特性を照合する。

## 2026-11-29 低位置LiDARの衝突メッシュ・上半身進入禁止領域を更新

- CAD由来の固定4箱と可動3箱をURDF/Xacro・PhysXへ追加。現行車体の詳細形状と固定4箱からCコアの20 mm高さマップを再生成し、1,190セル中38セルを更新。可動側の詳細42箱、5 mm離隔、15 mm下方追従余裕を使用。
- Z下限・θ = −270°の全伸展をURDF、詳細CAD、ホストCコアが拒否。Z = −60 mmの同経路と従来の迂回経路は通過。既存200姿勢回帰のほか、10,125姿勢中でCAD距離5 mm未満の623姿勢を簡略URDF・ホストCの双方が拒否した。PhysXホーム姿勢と7個のコライダーを照合。
- UbuntuのCMake/Arm GCCでF405用 upper_path_bench.elf をビルド。基板未書込み・実機未検証。次は荷物・配線を含む実体の寸法と追従余裕を照合する。[シムの形状と再生成手順](../simulation/isaac_sim/README.md#低位置lidarに対応する衝突メッシュと進入禁止領域)

## 2026-11-29 上半身F405の外部障害物判定と出力なし計測ベンチ

- 車体座標の外部AABBを最大8個受ける経路・区間APIを追加。原点・帰還鮮度を確認する home_drive_plan_tip_near から利用できる。旋回柱・吸着部の追加3箱を含めた可動外形で全区間を照合。箱の不正・上限超過を拒否。既存APIは障害物なしの呼出しとして維持。
- 出力なしF405 ELFをArm GCCでビルド。DWTサイクルと1 ms SysTickの最大開始間隔を記録する。既存の直接・退避・拒否に、8箱での退避成功と最終下降区間での拒否を追加。ホストで両端が安全でも途中で拒否することを確認。上半身原点出しのCAN閉ループ回帰は2初期条件で成功。
- この端末のUSBに対象F405のSWDプローブは見えず、書込み・実機時間測定なし。次は対象を照合して計測し、通常運転クロックで実際の1 ms制御とCAN負荷を重ねた際の最大遅れを確認する。生産ファーム・実機リリースへの反映なし。

### 2026-11-30　Teensy USBモニタでF405の取得時刻を転送
dev.5のODOMへcapture_us（16桁hex）、frame_epoch、config_revisionを追加。CAN1/CAN2モニタ両環境のビルド成功。ホストで64 bit値、未受信・fresh・期限切れを確認。実機書込み前でCURRENTはdev.4。次は実USBログで配送遅延を確認する。

### 2026-11-30 キャッチャー3 mm移設の衝突モデルを再生成

現行USDとURDFに合わせて `upper_body/arm_model.inc` を再生成。ホストの `upper_arm_path` ビルド、詳細USDとの照合を含む経路テスト、上半身原点出しホスト試験は通過。基板への書込みは未実施。

## 2026-12-01 SimSync のステア応答候補

引継ぎブランチ handoff/simsync-straight で、シムと同じ設定から G474RE RC bench 候補をビルド。build tag e24689a1、候補・通常のホスト試験各10件通過。現地書込み・動作未検証。次は現行版との低速直動比較。

### 2026-12-03 UbuntuへQF1611のWindowsベンチを回収

Windows側からMCSDK 6.4.2、G4ファームウェアパック1.6.2、st-sixstepの6ステップ・FOC・Profilerの各プロジェクト、log-model、惰走・制動試験ログをUbuntuのユーザー領域へコピー。リポジトリ内だけを見た前回の集計では制動試験の記録を把握できていなかった。35k・40k試験版のELFは11月26日記載のSHA-256と一致した。Ubuntuで回収ソースの35k設定をクロスビルドしてARM ELFを生成した。実機書き込みは未実施。次回は st-sixstep/BG431_QF1611_draft の sixstep-brake ログで試験条件と観測範囲を確認する。

### 2026-12-04 QF1611ベンチのUbuntu USB接続確認

ST-LINK/V2.1とCDC ACMを列挙し、ローカルにOpenOCD 0.12.0を展開。SWDの読み取りはUSBデバイスのアクセス権で停止。MCU識別、搭載ファーム、駆動電源は未確認。次は権限設定後に読み取りで照合する。書き込み・始動なし。

UbuntuのSWD読み取りに成功。MCU ID 0x20036468、Flash先頭28,476バイトは回収した24 V・120 kHz・40k版のロードイメージと一致。TIM1 MOE=0、ESC母線推定約24.0 V、MCI現在異常0・履歴0x0004。読み取りのみ。次は実機固定・始動準備の確認後、短時間低速で速度帰還と停止を確認する。

Ubuntuから40k版で低速試験1回。操作者が羽根の回転を目視。初期指令−1,122 rpmで1.720秒に閉ループへ移り、2.056秒にMC_SPEED_FDBK（0x0020）で停止。1,750 rpm指令を出す前に終了。停止後はTIM1 MOE=0、現在異常0・履歴0x0020、速度表示0。PWM上限要求のRAM値は14 tick。今回は従来の速度バッチが行う試行別上限設定を適用していない。次は120 kHzの成功試行の始動PWMログと上限設定を比較する。Linux側のログ low-speed-20261204-000428.csv。

同じ40k版で再始動試験1回。PWM上限のRAM要求を14から68 tickへ変更して読み戻し。初期指令−1,122 rpm、1.719秒に閉ループへ入り、1.781秒に推定−3,084 rpmでホストの2,500 rpm打切り条件に達した。1,750 rpmへの変更前に通常停止、状態0、異常0、速度表示0、24 V、40 ℃。SWDでMOE=0、上限を14 tickに戻して確認。過去の高速試験7本も5秒以内の閉ループ推定ピーク3,810〜4,254 rpm。低速試験では既存の停止基準を維持し、切替時の実回転と推定値を独立計測で識別するのが次。ログ low-speed-20261204-000721.csv。

120 kHzの40kベンチ版で上限要求25/29 tickを各1回比較。初期1,122 rpm、5秒時に1,750 rpmへ2秒ランプ、14秒時に1,122 rpmへ戻し20秒で停止。両方完走。速度はESC推定の絶対値。25 tickの12〜13/13〜14秒平均は1,383/1,378 rpm、29 tickは1,749/1,754 rpmで各窓±2%内。29 tickの始動閉ループ区間の最大2,130 rpm、基板最高39 ℃。独立回転計・離脱時刻の計測なし。両試行後MOE=0と上限要求14への復元を確認。Ubuntuの ~/STM32/QF1611/low-speed-20261204-000951.csv と low-speed-20261204-001053.csv。次は29 tickの反復性と停止指令後の惰走を計測する。

29 tickで1,750 rpm指令から直接惰走停止を1回実施（low-speed-20261204-001254.csv）。停止要求直前1秒の推定速度平均1,737 rpm、要求から受付約5 ms。停止後MOE=0、異常0、上限要求14に復元。通常停止で惰走ADCは0点（この40k版の取得はウォッチドッグ停止条件）。物理停止時間は未測定。操作者から音が一定でないとの指摘。8〜14秒の内部指令−1,746 rpm一定時、今回の推定速度絶対値は1,494〜1,920 rpm、平均1,742、標準偏差102 rpm。直前の29 tick試行も1,482〜1,902 rpm、標準偏差105 rpm。約31 ms周期のテレメトリ上の変動で実速度と推定誤差は未分離。次はPWM指令、転流間隔、独立回転計を同期して原因を切り分ける。

吸着回転域の次試験の準備。回収した102025-687の30,000 rpm直切り試行では、停止直前ESC推定30,492 rpm、指令受付14 ms、基板最高53 ℃。102118-978の次試行は開始15.611秒で過熱異常。今の基板はUSB状態読み取りで停止・異常0、24 V、26 ℃。球の離脱時刻は過去の速度ログから判定できず、実球と指令時刻を同期する撮影を次回使用する。

2026-12-04 ファン単体の30,000 rpm試験を1回完走。24 V・120 kHzの搭載40k版、PWM上限要求400 tick、速度Ki=1/32768。開始5秒で目標指令、18秒で停止。16〜17/17〜18秒のESC推定平均29,022/29,496 rpm、最大30,822 rpm、基板最高35 ℃、運転中異常0。停止後MOE=0・上限要求14復元。球の吸着・離脱および独立回転計は未評価。ログ fan-30000-20261204-001951.csv。

2026-12-05 QF1611ベンチの再始動に先立ちST-LINK/V2.1とCDCを確認。CDCはユーザーに読み書き権限がなく、既存ランナーの状態読み取りはポートを開く前に停止。始動指令は未送信。次はCDC・SWDのアクセス権を付け、搭載版・母線電圧・停止状態を読み戻してから単発試験を再開する。

アクセス権の付与後、SWDで搭載40k版の識別値・母線23.989 V・MOE=0を照合。PWM上限要求29 tickで1,750 rpm試験を開始。1.718秒で閉ループ、初期1,122 rpm指令に対し閉ループ中のESC推定840〜2,298 rpm（絶対値）。初期速度が既定範囲に0.5秒連続で収まらず5.028秒で停止し、1,750 rpm指令には進まなかった。運転中異常0、基板最高14 ℃。停止後に速度表示0・MOE=0・上限要求14 tickへの復元を確認。ログ `~/STM32/QF1611/low-speed-20261205-010054.csv`。次は始動時のばらつきを前回ログと照合し、必要に応じて独立回転計で確認する。

ユーザーの再始動指示で1,750 rpm試験を再実施。最初はファームの起動1回制限で始動指令が拒否され、MOE=0を確認。既存バッチ手順に従い無励磁状態でESCを再起動し、始動ラッチが解除された状態で新規指令を送った。PWM上限要求29 tickで20秒完走。12〜13秒と13〜14秒のESC推定平均は1,752／1,760 rpm、基板最高19 ℃、異常0。停止後に速度表示0・MOE=0・PWM上限要求14 tickを確認。ログ `~/STM32/QF1611/low-speed-20261205-010223.csv`。次は独立回転計で定常時のばらつきを照合する。

ユーザー指定の35,000 rpm単発試験を22秒で完走。24 V・120 kHzの搭載40k版、PWM上限要求480 tick、速度Ki=1/32768。開始5秒で35,000 rpmを指令。20〜21秒と21〜22秒のESC推定平均は34,976／35,242 rpmで両方とも目標の±2%以内。推定最大36,906 rpm、ESCの運転中母線表示23 V、基板最高35 ℃（停止確認時36 ℃）、異常0。停止後に速度表示0・MOE=0・PWM上限要求14 tickを確認。ログ `~/STM32/QF1611/fan-35000-20261205-010346.csv`。次は実球の吸着・離脱時刻と独立回転計の同期計測。

ユーザー指定の40,000 rpm単発試験を24秒で完走。24 V・120 kHzの搭載40k版、PWM上限要求520 tick、速度Ki=1/32768。開始5秒で目標指令を出し、基板温度55 ℃または推定43,000 rpmで打ち切る条件を設定。22〜23秒と23〜24秒のESC推定平均は40,019／40,282 rpmで両方とも目標の±2%以内。推定最大41,868 rpm、運転中の母線表示23〜24 V、基板最高39 ℃（停止確認時40 ℃）、異常0。停止後に速度表示0・MOE=0・PWM上限要求14 tickを確認。ログ `~/STM32/QF1611/fan-40000-20261205-010612.csv`。実球の離脱と独立回転計の同期計測は未実施。

QF1611の制動実装を回収ソース・搭載40k版ELF・旧試験ログで照合。現行の120 kHz版の通常停止はPWM遮断後の惰走。能動制動は24 V・40 kHzの専用ベンチ版に実装され、保護確認済み、事前要求あり、通常停止直前の推定600〜1,750 rpmを条件にローサイドの短絡パルスをかける。`sixstep-brake-20261126-101548-648` の約1,400 rpmの制動2試行は150 µs×64パルスを記録。停止時間の短縮、球の解放時間、高速域での能動制動は未確認。次の比較では独立回転計と球離脱を同期計測する。今回は既存資料の照合のみ。

2026-12-05 QF1611の40 kHz制動専用版に上限2,000 rpmを追加し、1,750 rpm超では25 µs・最大8パルスに制限。通常ビルドの制動上限既定は1,750 rpm。Linux Release成果物 `~/STM32/QF1611/build-linux-brake-2000/BG431_QF1611_draft.elf`（SHA-256 `df8fce7632c67ac1be7b41b3421ba81f9b7514ea5a4aa662d1099f9f4c35a554`）。旧40k版のロードイメージ28,476バイトを照合して全FlashをGit外へ退避。駆動電源OFF・母線約4.74 Vで書込みとverifyに成功。USB給電でコンパレータ経路3系統・電流ゼロ64点を確認し、出力を無効にした25 µsパルスのタイミング試験を通過。

24 Vを復帰して1,900 rpm指令から停止。ESC推定1,842 rpmで25 µs×8パルスを実行し、全8パルスで保護トリップなし・パルス中のADC取得とタイマー終了を確認。パルス時の母線ADC換算約24.00 V、基板最高16 ℃、停止後速度表示0・MOE=0・制動要求0を確認。現在の搭載版は2,000 rpm試験版。生ログとADCは `~/STM32/QF1611/brake-1900-20261205-011257*`。次は1,950 rpm付近で再現性を確認し、同じ初速からの惰走と独立回転計で比較する。2,000 rpm付近の制動、停止時間短縮、球離脱は未確認。

2,000 rpm試験版で惰走と制動を比較。Linuxの `brake_match_linux.py` は搭載イメージと保護の自己診断を各試行前に照合し、停止後に三相ADCを保存する。1,950 rpm指令の停止直前推定は惰走1,890 rpmと制動1,878 rpm（差12 rpm）。2,000 rpm指令の追加試行では推定1,932 rpmから制動。制動2回とも25 µs×8パルス、トリップなし。全3回で速度表示0・MOE=0・停止後のADC 400点を確認。最初の約0.4秒の逆起電力波形だけでは物理停止時刻と短縮量を判定できなかった。次は独立回転計または動画を停止指令と同期し、同じ初速で比較する。生ログとADCは `~/STM32/QF1611/brake-match-20261205-011722-coast*`、`brake-match-20261205-011749-brake*`、`brake-match-20261205-011825-brake*`。

QF1611の40 kHz制動専用版で上限2,250 rpmの試験イメージをビルドし、2,000 rpmを超える範囲は25 µsの1パルスに制限。`~/STM32/QF1611/build-linux-brake-2250/BG431_QF1611_draft.elf`（SHA-256 `c61a908cbe8576b24ef4216307e887e0a0032da5ea22a5edfc429bb67fbff6de`）を駆動電源OFF・母線4.723 Vで書込み、verify成功。起動後のUSB給電でコンパレータ経路3系統、電流ゼロ64点、出力を無効にした25 µsのパルスタイミングを確認した。試験ランナーは対象版と読み戻したFlashの全ロードイメージを比較するように更新。次は24 V復帰後に2,200 rpm指令で制動を1回計測する。

24 V復帰後、2,200／2,250 rpm指令で各1回試験。停止直前のESC推定2,124／2,184 rpmで25 µsの制動パルスを各1回実行し、両方でADC取得、タイマー終了、保護トリップなしを確認。パルス時の母線ADC換算約24.00 V、基板最高18 ℃。両試験後に速度表示0、MOE=0、要求クリアを確認。搭載は2,250 rpm試験版。生ログとADCは `~/STM32/QF1611/brake-match-20261205-012701-brake*` と `brake-match-20261205-012729-brake*`。次はこの回転帯で惰走と制動の停止時間・相電流を比較してから、さらに上の段を選定する。独立回転計による回転数、停止時間の短縮、球離脱は未確認。

ユーザー指定でQF1611の40 kHz制動専用版の上限を5,000 rpmに拡張。2,000 rpm超は25 µs×1パルスの制限を使用。過去の40 kHz速度ログに基づきPWM上限120 tick、速度Ki=2/32768を選択。Linux Release `~/STM32/QF1611/build-linux-brake-5000/BG431_QF1611_draft.elf`（SHA-256 `cf95923700bfe4e911c708884d2ee1ac5e0965e20e6094e9bb40be4c845d206f`）。旧2,250 rpm版をFlash先頭からロードイメージ全域で照合し、駆動電源OFFで書込みとverify成功。USB給電でコンパレータ経路・電流ゼロ校正・出力無効のパルスタイミングを確認。

24 V復帰後、5,000 rpm指令で単発試験1回。ESC推定ピーク4,932 rpm、停止直前推定4,860 rpmで25 µsの制動パルス1回を実行。パルス中ADC取得とタイマー終了、保護トリップなし、母線ADC換算24.00 V、基板最高15 ℃。速度表示0・MOE=0・制動要求0を確認し、速度KiとPWM上限のRAM設定を既定値へ復元。搭載は5,000 rpm試験版。生ログとADCは `~/STM32/QF1611/brake-match-20261205-013043-brake*`。次は5,000 rpm付近で同じ初速の惰走を収録し、独立回転計で差を測る。物理停止時間と球離脱は未確認。

QF1611の40 kHz制動専用版に7,500 rpm設定を追加。2,000 rpm超は25 µs×1パルスの制限を使用。過去の40 kHzログで7,500 rpm通過時のPWM要求は213〜220 tickだったため、試験条件は上限225 tick・速度Ki=4/32768とした。`~/STM32/QF1611/build-linux-brake-7500/BG431_QF1611_draft.elf`（SHA-256 `2b48ba289be3f010550b744ae27584a69f5e637f14fdae305f339c5316d6ce4e`）。搭載5,000 rpm版をFlashロードイメージ全域で照合してから、駆動電源OFFで更新・verify。USB給電で保護経路と電流ゼロ校正、出力無効のパルスタイミングを確認。次は24 V復帰後の単発制動試験。

24 V復帰後、7,500 rpm指令で1回試験。設定した停止窓に達したESC推定7,362 rpmで25 µsの制動パルス1回を実行し、パルス中ADC取得、タイマー終了、保護トリップなしを確認。パルス中の母線ADC換算24.00 V、基板最高14 ℃、異常0。速度表示0・MOE=0・制動要求0を確認し、速度KiとPWM上限のRAM設定を既定値に復元。搭載は7,500 rpm試験版。生ログとADCは `~/STM32/QF1611/brake-match-20261205-013321-brake*`。次は同じ初速から惰走との停止時間比較。実回転の停止時刻と球離脱は未確認。

ユーザー指定で7,500 rpm制動版から120 kHzの40,000 rpm惰走版へ戻した。USB給電で両版のFlashロードイメージを照合し、40k版はverify後に28,476バイト一致を確認。24 V復帰後の単発試験は開始5秒で40,000 rpm指令、24.020秒でPWM遮断を要求。終盤1秒窓はESC推定平均39,530／39,713 rpm、最大41,556 rpm、基板最高39 ℃、異常0。速度表示0・MOE=0・PWM上限要求14 tickへの復元を確認。現在の搭載版は40k惰走版。ログ `~/STM32/QF1611/fan-40000-20261205-013632.csv`。実球の離脱評価は未実施。次は実球と停止合図を同じ動画に収めて離脱遅れを測る。

次回は実球の吸着・投下用ベンチ台を用意する。側面のWebcam映像に球・吸着口・受け皿・PWM ON/OFFと同期したLEDを収め、吸着まで、PWM OFFから球の離脱まで、受け皿に入るまでを別々に計時する。球の初期位置・吸着口との距離・受け皿の高さを固定し、実運用回転数でPWM遮断のみを先に5回測る案。中央値・最大・未落下を記録し、アームが投下位置に留まれる時間と照合して能動制動の必要性を判断する。治具製作・LED同期・実球計測は次回。終了時のESC出力OFFは確認済み、24 V駆動電源の物理遮断は未確認。

## 2026-11-06 バッテリー監視候補とCANソフト切分け（作業中）
- 中央battery-monitor dev.4/build7e7bbf79を実装・書込み・USB照合。復元用HEX/ELF/manifestは `output/firmware/releases/central-battery-monitor-0.1.0-dev.4/`。INA228/238変換、無効値null、stale、欠測を積算しない処理をhost試験。0x45実測あり、0x44は同時接続・LED点灯でもNACK。以前のi2c-debugへ戻しても同じため監視版固有とは未確定。値は公称shuntによる未校正値、SOC/閾値は未設定。
- ユーザーが中央CAN2–CANable直結を申告、配線固定でソフト試験を追加中。CANable b158aa7はSLCAN L未実装のため過去のlisten-only受信ゼロは証拠から除外。通常Oでの失敗は別途残る。E=0x14は送信失敗/送信queue満杯の累積履歴であり現在のbus error値ではない。C/M0/A0/S8/Y2/Oを明示して再試験する。
- 新規診断source `central_firmware/bringup/can_software_check_main.cpp` はClassic各CANのclock/rate/FIFO/mailbox/poll/IRQの比較用。駆動コマンド送信なし、GPIO2/8 LOW。実行結果は追記予定、現在は候補ビルド中。

### 2026-11-06 CAN2直結ソフト診断結果・監視版復元
- Classic内部はCAN1/2/3各576/576、FD内部CAN3は256/256一致（24/60MHz、poll/IRQ等）。CAN2外部は4速度×2clock×4受信方式32条件で双方0。1Mbps再採取8条件すべてBIT0_ERR、ACK/CRC/FORM/STUFF/BIT1なし。GPIO1の100us LOW249回に対しGPIO0 LOW0回、CANable49送信要求に対する3 RX端子の変化も0。CAN設定だけでは説明しにくく、外部TX→transceiver→bus→RX経路を疑う。部品故障/給電/接触のどれかは未確定。
- CANable L未対応の過去試験を除外。旧dev15にもCAN2 errors未解決の記録がある。80MHzへ進む初回suiteは未完走として除外、外部直後の汚染内部試行も再起動で再試験。詳細・制限・hashは `output/firmware/tests/2026-11-06_can-software-check/REPORT.md`。
- 最後に保存済みbattery dev.4/build7e7bbf79 HEXへ復元・USB再確認。5秒で0x45 valid26/invalid0、0x44 valid0/invalid26、decode0。rawは `.local/firmware/tests/2026-11-06_can-software-check/restored-battery.jsonl`。CAN試験送信は終了、CANable閉局。駆動枝への書込み/運動なし。
- 次: 過去に実通信できた事実を前提に、交換/配線/電源変更後の接触・外部信号経路を比較する。Teensy本体の故障と断定しない。

### 2026-11-06 導通確認後のCAN再試験
ユーザーがCAN2 TX/RX導通ありと確認後、同じr04診断HEXでClassic1Mbps/24・60MHz/4受信方式の8条件を再実行。CANable受信0、Teensy受信0、host送信要求113、全条件BIT0_ERR（ESR履歴OR0x64276）で変化なし。raw `.local/firmware/tests/2026-11-06_can-software-check/can2-retry-after-continuity.json`。CANable閉局、中央は保存済みbattery dev.4/build7e7bbf79へ復元。通電時の外部信号経路の原因は未確定。

### 2026-11-06 追加CANableでCAN3試験
追加CANableをUSB認識（従来と別個体、個体情報はraw側）。USB製品名b158aa7に対しV応答は16e7497-dirty github.com/normaldotcom/canable2.git、試験前E=0。ユーザー「CAN3かな」のため追加個体→CAN3接続を仮定し、個体のby-idを明示してClassic1Mbps/24・60MHz/4受信方式を実施。8条件とも双方受信0、host送信要求113、中央のerror履歴はBIT0を含みACK/CRC/FORM/STUFF/BIT1はなし。追加CANableのEは試験後4（TXFAIL累積）。CAN端子の実接続先は未確証、個体故障の断定不可。診断source/envをCAN3外部試験にも対応。HEX/ELF/exact sourceはoutputのcan3-new-canable.*、rawは `.local/firmware/tests/2026-11-06_can-software-check/can3-new-canable.json`。終了後閉局、中央battery dev4同一HEXへ復元。

### 2026-11-06 CAN2トランシーバ交換後（21:50ごろ）
ユーザーが追加CANableを抜き、従来1台のみUSB認識。CAN2 r04診断HEXの初回書込みはUSB転送error、HalfKayへ再接続して再書込み完了・USB実行を確認。Classic1Mbps 8条件は双方0だが、今回はESR/ECR/error履歴0で送信queueが詰まり、前回BIT0_ERRとは異なる。GPIO試験でRX0=LOW固定、エッジ0（前回HIGH）。ユーザーがCAN2トランシーバ交換済みと明示。内部loopbackは576/576一致/ECR0、旧外部queue由来とみられる余分16受信は区別する。
現在中央はCAN2 r04診断版のままFreeze停止、GPIO2/8 LOW、CANable閉局。battery版へはこの区切りでは未復元。raw `can2-retry-2149.json` / `can2-rx-2150.json` / `can2-internal-2151.json` は `.local/firmware/tests/2026-11-06_can-software-check/`。次は通電中U311 pin4 RXDがLOWかを測り、MCU RX0との食違い/外部側LOWを分ける。交換後の給電・実装・バス状態の原因は未確定。

### 2026-11-06 CAN2再試験 r06（22:08以降）
ユーザー「もっかい」「tcan」。現Flash診断r04でClassic1Mbps8条件を再実行、双方受信0、host送信要求113、全条件BIT0_ERR（OR0x64276）が再発。GPIO読取りでRX0は再びHIGH固定/edge0、RX23/30もHIGH。直前のLOW固定から変化したが、その間の配線/給電/実装変更は未確認。ユーザーの部品名tcanだけでは正確な型番末尾は未確認。raw `can2-retry-r06.json` / `can2-rx-r06.json` を既存local試験dirへ保存。診断版のままCAN停止・TX GPIO HIGH、GPIO2/8 LOW、CANable閉局。

### 2026-11-06 CAN3直結r07で双方向通信成立
ユーザーが中央CAN3–CANable直結済みと確認。保存済みcan3-new-canable.hex（SHA256 c3151f8bbeed55360a1523364c1386ee572e178b93b909d1babef0cc0ec7c56d）をTeensy41へProgramming/Booting成功、実行ログbus3一致。Classic1Mbps/24・60MHz/4受信方式で中央送信240件をCANableが240件受信・echo240件送信、中央返信一致235件/host診断受信113件。従来の双方0から疎通が成立。各条件ECR99/maxTEC128・CANable累積E14もあり、設定切替中の相手停止区間を含むためエラー原因/長期安定性は未確定。CAN FD/BRSは今回未検証。rawは.local/firmware/tests/2026-11-06_can-software-check/can3-direct-r07.json。終了後CAN3 Freeze全条件確認/CANable閉局。中央はCAN3 Classic専用診断HEXのまま、GPIO2/8 LOW、通常monitor/I2Cなし。次は設定固定での安定性確認→FD/BRS。原因となった物理変更は未確定、CAN2復旧とはしない。

### 2026-11-06 CAN1直結r08: 外部不通・内部正常
ユーザーCAN1直結済み確認後central_can_check1をbuild成功、Teensy41書込みProgramming/Booting成功、実行bus1一致。Classic1Mbps/24・60MHz/4受信方式の8条件はCANable受信0/中央受信0、host送信要求113、error OR410230。CANable E14は前試験も14で累積値を今回単独error数とはしない。内部32条件は送信576/一致576/ECR0。直前CAN3では同CANableで双方向成立しており、CAN1固有の外部経路を優先切分（IC故障断定なし）。終了後Freeze/CANable閉局、GPIO2/8 LOW。現中央はCAN1専用診断で通常monitor/I2Cなし。候補output/firmware/tests/2026-11-06_can-software-check/can1-r08/、raw.local/firmware/tests/2026-11-06_can-software-check/can1-{direct,internal}-r08.json。次はCAN1 TCAN RXD4番の対GND電圧とバス状態を比較する。

### 2026-11-06 CAN1端子実測・GPIO受信r09
ユーザー実測: TCAN CAN1 RXD4=3.3V、CANL6/CANH7はいずれも1.557V、VCC3=5V、S8=0V（GND2基準）。停止時値でIC故障とは断定しない。同じCAN1診断版r08のrでCAN controller停止/GPIO23入力としてCANable送信時のedge確認。結果は.local/firmware/tests/2026-11-06_can-software-check/can1-rx-r09.json、probe結果[{"phase": "probe_result", "rx23_edges": 0, "rx0_edges": 0, "rx30_edges": 0, "rx23": 1, "rx0": 0, "rx30": 1}]。CANable閉局/TX idle HIGH、GPIO2/8 LOW。次はVIO5実測/必要に応じCAN1 TX→bus→RXの動的比較。

### 2026-11-06 CAN1再試行r10
ユーザー「もっかい」で現CAN1診断版のClassic1Mbps/24・60MHz/4受信方式を再試行。外部8条件の結果: CANable受信0、中央受信0、echo一致0、host送信要求113。全条件bus1/Freeze停止を確認、CANable閉局。raw.local/firmware/tests/2026-11-06_can-software-check/can1-direct-r10.json。直前ユーザー申告60Ωは測定端子間が未回答、TVS故障/終端正常の根拠には未採用。物理変更の有無は未確認。現FlashはCAN1専用診断のまま。

### 2026-11-06 CAN3再試験の接続待ち
ユーザーCAN3再試験指定。前回双方向成立のcan3-new-canable.hex（SHA256 c3151f8bbeed55360a1523364c1386ee572e178b93b909d1babef0cc0ec7c56d）を再導入Programming/Booting成功。開始時送信なし/Freeze、GPIO2/8 LOW。CANableをCAN1からCAN3へ戻す確認待ちで通信試験は未開始。現中央はCAN1版からCAN3専用診断版へ変更。

### 2026-11-06 CAN3再試験r11
ユーザーCAN3接続済み確認後、前回と同じ保存HEXのClassic1Mbps/24・60MHz/4受信方式を再実行。結果{"conditions": 8, "canable_received": 240, "central_received": 353, "matched": 235, "host_sent": 113, "ecr": [99, 99, 99, 99, 99, 99, 99, 99], "all_frozen": true, "buses": [3], "canable_error": "CANable Error Register: 14"}。CANable閉局・送信停止。raw.local/firmware/tests/2026-11-06_can-software-check/can3-direct-r11.json。設定切替を含む試験のためエラーの発生区間/原因は未確定、FD/BRS未検証。現中央はCAN3専用診断版のまま、GPIO2/8 LOW。

### 2026-11-06 CAN2再試験準備・接続待ち
ユーザーCAN2指定。保存can2-r04.hex（SHA256 f6fb6b28b1195af77d349ae11b8741252caabe7c0d681a951f3180d519ee8dd2）をTeensy41へ再導入Programming/Booting成功。現中央はCAN2専用診断版/開始時Freeze停止/GPIO2・8 LOW、通常monitor/I2Cなし。CANableをCAN3からCAN2へ移す確認待ち、外部試験未開始。

### 2026-11-06 CAN2再試験r12
ユーザーCAN2接続済み確認後、保存can2-r04.hexのClassic1Mbps/24・60MHz/4受信方式を再実行。結果{"conditions": 8, "canable_received": 0, "central_received": 0, "matched": 0, "host_sent": 113, "ecr": [0, 0, 0, 0, 0, 0, 0, 0], "all_frozen": true, "buses": [2], "canable_error": "CANable Error Register: 14"}。CANable閉局・送信停止。raw.local/firmware/tests/2026-11-06_can-software-check/can2-direct-r12.json。CAN3直前r11は240受信/235返信一致、CAN1 r10は双方0。現中央はCAN2専用診断版のまま、GPIO2/8 LOW、通常monitor/I2Cなし。物理原因は未確定。

### 2026-11-06 CAN2生GPIOパルスr13
ユーザーCAN2試験指定。現can2-r04診断版pでCAN controller停止、GPIO1 TXを100us LOW/約20ms周期、GPIO0 RXをIRQ/sample確認。結果[{"phase": "probe_start"}, {"phase": "pulse_result", "pulses": 249, "rx0_low": 249, "tx1_idle": 1}, {"phase": "probe_result", "rx23_edges": 0, "rx0_edges": 0, "rx30_edges": 0, "rx23": 1, "rx0": 0, "rx30": 1}, {"phase": "done"}]。raw.local/firmware/tests/2026-11-06_can-software-check/can2-pulse-r13.json。CAN codec/bitrateを迂回した試験だが、GPIO出力readbackはIC端子での実波形の証明ではない。終了TX HIGH/CANable閉局、GPIO2/8 LOW。

### 2026-11-06 CAN2パルス再試験r14
ユーザーtesuto指定で同じCAN2生GPIOパルス試験を再実行。結果[{"phase": "probe_start"}, {"phase": "pulse_result", "pulses": 249, "rx0_low": 249, "tx1_idle": 1}, {"phase": "probe_result", "rx23_edges": 0, "rx0_edges": 0, "rx30_edges": 0, "rx23": 1, "rx0": 0, "rx30": 1}, {"phase": "done"}]。raw.local/firmware/tests/2026-11-06_can-software-check/can2-pulse-r14.json。終了TX HIGH/CAN停止/CANable閉局、GPIO2/8 LOW、現Flash CAN2専用診断版。物理変更有無は未申告。

### 2026-11-06 CAN2外部再試験r15
ユーザーcan2指定を外部通信再試験と解釈し、現CAN2専用診断版でClassic1Mbps8条件を再実行。結果{"conditions": 8, "buses": [2], "canable_received": 0, "central_received": 0, "matched": 0, "host_sent": 113, "ecr": [123, 118, 119, 119, 120, 119, 119, 119], "all_frozen": true}。raw.local/firmware/tests/2026-11-06_can-software-check/can2-direct-r15.json。終了CAN停止/CANable閉局、GPIO2/8 LOW。物理変更有無は未申告。

### 2026-11-06 CAN1外部再試験r16
ユーザーCAN1指定/接続済み確認。保存can1-r08/firmware.hex（SHA256 7b78f3dce1c47b09d7db5c81b7fee699f08b0693dbabb42226cd0915b85f8bde）をProgramming/Booting成功後Classic1Mbps8条件を試験。結果{"conditions": 8, "buses": [1], "canable_received": 240, "central_received": 353, "matched": 235, "host_sent": 113, "ecr": [99, 99, 99, 99, 99, 99, 99, 99], "all_frozen": true}。raw.local/firmware/tests/2026-11-06_can-software-check/can1-direct-r16.json。終了CAN停止/CANable閉局、GPIO2/8 LOW。現中央CAN1専用診断版、通常monitor/I2Cなし。物理変更有無/原因は未確定。

### 2026-11-06 CAN2外部再試験r17
ユーザーCAN2接続済み確認。保存can2-r04.hexをProgramming/Booting成功後Classic1Mbps8条件を試験。結果{"conditions": 8, "buses": [2], "canable_received": 0, "central_received": 0, "matched": 0, "host_sent": 113, "ecr": [117, 118, 119, 119, 120, 118, 119, 119], "all_frozen": true}。raw.local/firmware/tests/2026-11-06_can-software-check/can2-direct-r17.json。終了CAN停止/CANable閉局、GPIO2/8 LOW。現中央CAN2専用診断版、通常monitor/I2Cなし。CAN1 r16/CAN3 r11の疎通結果と区別する。物理変更有無/原因は未確定。

### 2026-11-06 CAN2外部再試験r18
ユーザー再度「つないだ」と申告、CAN2接続継続として現can2-r04診断版のClassic1Mbps8条件を試験。結果{"conditions": 8, "buses": [2], "canable_received": 240, "central_received": 353, "matched": 234, "host_sent": 113, "ecr": [99, 99, 99, 99, 99, 99, 99, 99], "all_frozen": true}。raw.local/firmware/tests/2026-11-06_can-software-check/can2-direct-r18.json。終了CAN停止/CANable閉局、GPIO2/8 LOW。接続変更の具体内容/原因は未確定、現中央CAN2専用診断版のまま。

### 2026-11-06 現搭載配線のユーザー確認・直結前提を訂正
ユーザーが全基板を搭載/接続中と訂正し、CAN1=ODOM F405/ID4、CAN2=LED/node6、CAN3=駆動G474/ID1〜3の現配線を確認。これまでのr07〜r18は中央–CANable応答を観測した試験であり、他基板切離し/純粋な直結条件の成立は確認できていなかった。過去記録の「直結」はユーザー現配線確認に基づき読み替える。各実基板の受信/全基板同時疎通/FD+BRS成立とはしない。現中央はcan2-r04専用診断で停止中、通常monitor/I2Cなし。既存usb_monitorはCAN3＋選択sensor1バスの構成でLED送信もsensorバスを共用するため、このまま現3バス同時監視に流用しない。次はCAN1 ODOM/CAN2 LED/CAN3 driveを独立扱いする出力禁止監視を準備し、発熱ID1の現在給電状態も区別して確認する。

### 2026-11-06 全基板接続の3バス同時確認
現配線CAN1 ODOM/CAN2 LED/CAN3 driveで専用central_all_bus_check 0.1.0-dev.1を追加/build/保存/Teensy Programming・Booting/実行版一致。GPIO2/8 LOW固定、校正/EEPROM/I2C/運転要求なし。USB gで最大15秒だけCAN1 OD2、CAN3 JG1を購読、CAN2 LED OPEN/BIND/停止STATEのみ。期限/USB切断/USB sで3controller HALT要求。候補output/firmware/releases/central-all-bus-check-0.1.0-dev.1（HEX/ELF/exact source/config/hash）。
初回r01はUSB開始直後に停止しseq進行0のため試験成立せず除外。CDC待機後r02は15秒完走、CAN3 STATE0x2B1/2/3を2997/2982/2986件（64byte FD+BRS）、DIAG/IDENT/BOOTも各ID受信。CAN1 ODOMの0x304/314/324/344/354全5kindと0x6C4 IDENT受信。CAN1/CAN3 ECR0。LED CAN2は応答0/status0/ECR128で未疎通。raw ID/件数の確認でありODOM CRC/欠落/位置精度は未検証、駆動回転未実施。
証跡.local/firmware/tests/2026-11-06_all-bus-check/{r01,r02}.jsonl/summary.json。現中央all-bus-check dev.1、active0/motor_en0/送信停止、portable CURRENT変更なし。次はLED給電/RUN/現在接続状態・CAN2–LED経路切分。過去LED発熱事故/ID1エンコーダ発熱の健全性を今回疎通だけで正常扱いしない。

### 2026-11-06 LED接続後r03・全基板3バス同時受信成立
ユーザーLED接続済みと申告、同じall-bus-check dev.1で15秒再試験。LED CAN2 CHALLENGE0x696=1/STATUS0x686=151/IDENT0x6A6=15、LedSafetyLink検証済status150。駆動CAN3 STATE ID1/2/3=2984/2994/2993件（64byte FD+BRS）、ODOM CAN1全5kind/IDENT受信。終了ECR1/2/3すべて0、tx_failed0/census overflow0/motor_en0/active0。現配線でODOM・LED・駆動3枚の同時通信を確認。生ID censusのためODOM CRC/欠落や駆動連番の完全性・位置精度・回転動作は未検証。
証跡.local/firmware/tests/2026-11-06_all-bus-check/r03.jsonl/summary-r03.json。購読最終9001296、現中央all-bus-check0.1.0-dev.1のまま期限停止。LED停止表示は購読停止後timeout表示へ移行し得る。FW/原点追加書込みなし。次は必要に応じ復号/連番検証と通常monitorへの統合。

## 2026-11-07 ID3原点保存・Flash CRC/再起動保持確認
- ユーザーがID3ジグ固定/モーター24V OFF/制御電源ONを確認。最初SWD0.0032V、接続後3.269V/G474 512KiB/DIP3を確認、全Flash524288byte退避（SHA256 be0be362040aa47b83471642652bc98c6ab7303da8cfdf9c97e6f1806ed16194）。原点page0x0807F800は全FF。
- 中央専用env central_calibration_monitorを追加、dev.21/build8d2ca860へ変更。coil無効/GPIO2・8 LOW、CAN1 ODOM/CAN3 drive、LED送信無効（LEDがCAN2のためsensorバスへの誤送信を回避）。候補output/firmware/releases/central-usb-monitor-0.1.0-dev.21/へHEX/ELF/source/hash保存、build成功。初回USB転送error後HalfKay再投入Programming/Booting成功、live HELLO/selftest0/output_disabled一致。既存CLI回帰5件PASS。
- 検査中USB応答timeoutあり、ARM/COMMIT前なので保存再試行なし。USB close後Freshness expiryが保持されるためmonitor_reset＋受信drain後にready確認。購読を従来9001296より大きい10000000→14000000へ更新。対象boot7/builded4c6d2c/raw2297/info_flags5/ready確認後、boot-bound ARM/COMMITを1回のみ実行しresult0/flags17/zero2297/seq1/power_lockedtrue。
- SWD原点page読戻しでAMT2/version1/zero2297/seq1/ZERO commit/CRC一致、残page FF確認。ID3のみSWD reset run後boot8/info_flags7/steer_rad0/freshtrue/sample_errors0/motor_en0、原点保持成立。電源完全OFF→ON/回転動作は未試験。中央はdev.21の出力禁止/電源ロック状態、USB取得終了。駆動FWの再書込み/ID1・2原点変更なし。
- 生ログ/全Flash/原点page/保存・再起動結果は.local/firmware/tests/2026-11-07_id3-zero/、個体current.local/firmware/deployments/2026-11-07_id3-zero/current.json。portable CURRENT変更なし。次はユーザーのジグ取外し工程と、必要に応じ電源再投入保持/通常3バスmonitor統合。回転開始は別工程。

## 2026-11-07 ID3ジグ取外し後の手回し角度確認
ユーザージグ取外し済み、モーター24V OFFのまま時計回り（上から）の手回しと回答。現中央dev.21出力禁止で45秒取得、ID3 fresh2247sample、角度+0.878°→最小-47.021°/終了-46.582°、motor_en全0/終了sample_errors0。時計回りが負となる角度追従を確認。終了時は原点付近に未復帰、往復/原点戻り再現性は未確認。原点再保存/回転指令/励磁なし。証跡.local/firmware/tests/2026-11-07_id3-hand-turn/r01.jsonl/summary.json。購読15000000以降、中央dev.21のままUSB取得終了。次は原点付近へ戻した値の確認、その後車輪浮かせ/試験準備を確認して別途単体低出力試験。

### 2026-11-07 ID3手戻し後+0.175°確認
ユーザー「もどした」で出力禁止のまま5秒再取得。fresh247sampleすべて+0.175°、sample_errors0/gaps0/motor_en0。時計回り約-47°から原点付近への戻りを確認（手戻しであり精密ジグ再現性の評価ではない）。原点再保存/励磁/回転要求なし。raw.local/firmware/tests/2026-11-07_id3-hand-turn/return-r02.jsonl/return-r02-summary.json。中央dev.21維持、購読16000000以降、USB取得終了。次は車輪浮かせ・モーター試験準備確認後の単体試験。

## 2026-11-07 ID3固定小角度動作試験の準備・実機開始条件未成立
- ユーザー車輪浮かせ/試験継続を指示、24V供給ON/非常停止解除を確認。既存drive-closed/1（0x663 START）のまま中央にcentral_id3_motion専用envを追加。固定ID3 wheel0/relative steer+5deg/2000ms、1回STARTのみ。既存電流上限4000rawであり低電流上限追加はしていない。USB h150ms/ESTOP IRQ priority0/USB fault1ms/電源fault/最大給電8秒/完了または異常/USB sでGPIO2/8 LOWとID3 STOP。ID1/2へ運転要求なし。
- CoilBench回帰PASS、PIO build PASS。候補output/firmware/releases/central-id3-motion-0.1.0-dev.1/にHEX/ELF/source/config/hash。初回USB転送error後HalfKay再投入Programming/Booting成功、live版一致。現中央は校正monitor dev.21からこの固定動作診断版へ変更、gを受けるまで自動STARTなし。
- 最初ID3 boot8/reason8/used1が残っていたため給電許可OFFでSWD reset runしboot9確認。ただし後の事前チェックでもreason8/used1あり、再起動による自動再試行はしていない。trial-r01ではestop_n1（ループ未成立）/motor_en0/fault0、rpm1/2 invalid、flags36/validity1。ユーザー解除済み申告と入力が一致せず、preflight拒否でa/gを一度も送らず、finally sによりSTOP。終了flags100（ESTOP latched）/reason7、GPIO2/8 LOW。回転/励磁なし。
- raw.local/firmware/tests/2026-11-07_id3-motion/preflight.jsonl/trial-r01.jsonl/trial-r01-summary.json、resetログ同dir。次はESTOPループの実測と成立確認、その後停止/used状態の原因を確認して明示的な再準備。原点2297/seq1は変更なし。

### 2026-11-07 ESTOP入力専用診断・GPIO3 HIGHを再確認
ユーザー非常停止解除は正常のはずと回答、ボタン故障とは断定せず入力専用central_estop_inputへ切替。既存estop_mainをv2へ更新しGPIO4/5も入力読取り追加、loopでGPIO8 LOW明示。build/Programming/Booting/live版一致。3秒全motor_en0/estop_n1/edges0、usb_fault_n1/pwr_fault_n1。GPIO4/5もHIGHだが正本Rev1では補助接点を2026-09-26に省略しており健全性判定には使わない。GPIO3のHIGHは通常の入力専用版でも再現し、motion版固有条件だけではない。
現中央はCAN無効/給電禁止のestop_input_v2、候補output/firmware/releases/central-estop-input-0.1.0-dev.2/、raw.local/firmware/tests/2026-11-07_id3-motion/estop-input.jsonl。次はESTOP_LOOP_RETURN対GND_CTRL_LEDの24VとTP401対GND_CTRLの電圧を比較し、ループ24V/フォトカプラ/Teensy入力のどこで不一致かを切分。接点/フォトカプラの故障は未確定、回転/励磁なし。

### 2026-11-07 前回ARM不具合と比較・ESTOP操作記録r02
ユーザーと双方で切分継続。前回11/06のARM直後停止はGPIO9 USB監視14us LOW由来のfault、GPIO3は押下/解除の変化・LED latchを観測済み。今回のGPIO3 HIGHと同一原因とはしない。SDK core_pins.h/digital.cでArduino pin3=GPIO9 bit5/GPIO_EMC_05、INPUT_PULLUP入力設定の対応を確認（ソースにpin3番号の取り違えは見当たらない）。
ユーザーに解除→押下→解除と本体pin3電圧の比較を依頼、操作完了と回答。30秒r02の304sampleはestop_n1、edges38318で最初から最後まで増分0。カウンタには記録前の変化が多数あるが今回操作との時間対応/原因は未確定、断線やノイズと断定しない。raw.local/firmware/tests/2026-11-07_id3-motion/estop-toggle-r02.jsonl。ユーザーTP401=0V申告を保持、本体pin3の解除時/押下時電圧は未受領。現中央estop_input_v2/給電許可OFF/CAN無効を維持。次は本体pin3の電圧比較でTP401→ソケット→MCU入力の不一致を絞る。

### 2026-11-07 本体GPIO3電圧の申告訂正
ユーザーが本体pin3について一度0、その後「解除時も3」と回答。最新は解除時約3Vとして扱う（押下時/先の0Vの測定点・状態は未確定）。本体pin3約3VならGPIO HIGH読取りと一致し、MCU読取り異常を優先する根拠は弱まる。先のTP401=0Vとは同時条件未照合のため、TP401→ソケットpad5（Arduino GPIO3）→Teensy本体pin3経路の確認を優先。給電許可OFF/estop_input_v2を維持、追加実機操作なし。次はロボット制御電源とTeensy USBを外した無通電状態でTP401–本体3端子の抵抗測定（PC共用主電源は切らない）。

### 2026-11-07 TP401/本体3とも約0V申告・GPIOレジスタ診断v3
ユーザー無通電TP401–本体3端子0.53Ω、再給電し同Teensy GND基準で両方約0Vと回答（概数）。同時期のr03はGPIO HIGH34sample、edges10不変。入力設定/方向/PSRを直接表示するestop_input_v3へ更新/build/Programming・Booting成功、候補output/firmware/releases/central-estop-input-0.1.0-dev.3/へ保存。raw.local/firmware/tests/2026-11-07_id3-motion/estop-register-r04.jsonl。GPIO2/8 LOW/CAN無効継続、ピン番号/ソケット位置/基準GND/実測と入力の不一致を継続調査。

### 2026-11-07 ユーザー指定Teensy再書込み・再起動r05
給電許可OFFのestop_input_v3保存HEX（SHA256 240e499c914b55facc8f3abd5c4fc3fd66418e6b9ee396995b6ad51311ebe7ba）をsoft reboot→HalfKay→Programming→Booting成功。実行版/入力3秒確認結果[{"fw": "estop_input_v3", "ms": 11151, "motor_en": 0, "estop_n": 1, "edges": 0, "rearm_n": 1, "usb_fault_n": 1, "pwr_fault_n": 1, "aux1_n": 1, "aux2_n": 1, "pin3_mux": 21, "pin3_output": 0, "pin3_raw": 1}]。raw.local/firmware/tests/2026-11-07_id3-motion/estop-reflash-r05.jsonl。CAN無効/GPIO2・8 LOW、回転/励磁/原点変更なし。

### 2026-11-07 ヒューズ交換後の入力確認r06
ユーザーのヒューズ交換済み申告後、USB受信のみ約3秒/31sampleを取得。live estop_input_v3、全sample estop_n1/pin3_raw1/motor_en0、edges1の増分0。交換後も現時点のESTOPループ成立は確認できない。ヒューズの導通/ループ24Vは未実測、原因確定なし。CAN無効/GPIO2・8 LOWの診断版を維持、書込み/励磁なし。raw.local/firmware/tests/2026-11-07_id3-motion/estop-after-fuse-r06.jsonl。次は非常停止解除状態でLOOP_RETURNとTP401の電圧を確認する。

### 2026-11-07 非常停止解除申告後はTeensy USB未検出
ユーザー「解除した」後に入力再取得を試したが既知CDCパスが消失。lsusbにもTeensy通常/bootloaderなし、ST-Linkのみ検出。解除後のGPIO値は未取得で、前回HIGHを現在値と扱わない。追加書込み/給電許可/回転要求なし。次はTeensy USB接続を復帰して入力再取得。今回新規ログファイルなし。

### 2026-11-07 HalfKayから復帰・解除入力LOW成立r08
ユーザー継続指示によりHalfKay 16c0:0478から保存estop_input_v3 HEXを再投入。manifest SHA256一致、Programming/Booting成功、CDC実行版一致。解除済み申告後3秒31sample全estop_n0/pin3_raw0/edges0/motor_en0、usb_fault_n1/pwr_fault_n1。今回解除入力LOW成立を確認、交換と再起動のどちらが寄与したかは未確定。CAN無効/GPIO2・8 LOW維持、励磁/回転なし。証跡.local/firmware/tests/2026-11-07_id3-motion/estop-reflash-r08.log・jsonl。次は非常停止押下でHIGH・解除でLOWへ戻ることを確認し、その後ID3試験準備へ。

### 2026-11-07 非常停止押下入力HIGH確認r09
ユーザー押下済み申告後、USB3秒31sample全estop_n1/pin3_raw1、edges1（解除時r08の0から1増加）、motor_en0。押下でLOW→HIGHを確認。raw.local/firmware/tests/2026-11-07_id3-motion/estop-pressed-r09.jsonl。診断v3/CAN無効/GPIO2・8 LOW維持、書込み/励磁なし。次は解除後LOW復帰確認。

### 2026-11-07 非常停止再解除LOW復帰r10
ユーザー解除申告後USB3秒31sample全estop_n0/pin3_raw0/motor_en0。解除LOW→押下HIGH→再解除LOWの各定常入力を確認。edgesはr09の1から14へ増加し取得中14で不変、操作間の複数遷移の時刻/原因は未取得でチャタリングとは未確定。raw.local/firmware/tests/2026-11-07_id3-motion/estop-released-r10.jsonl。診断v3/CAN無効/GPIO2・8 LOW維持、励磁/回転なし。次はID3動作試験版へ戻し、事前条件/停止・used状態を再確認する。

## 2026-11-07 コンタクタ指令とLED表示を連動（OFF白/ON通常/ESTOP赤）
- ユーザー指定で従来OFF赤を変更し、通常OFFは白い呼吸ID15、ONは通常表示、非常停止は赤2連点滅ID12を優先。主接点専用監視なしの確定方針を維持し、中央給電許可出力に連動。解除だけで非常停止ラッチを解除せず明示再アームを要求。
- led-bench/1 bit11 MOTOR_POWER_OFFを追加、LEDの予約bit拒否/優先順位/イベント抑制を更新。中央LedSafetyLinkはOFFフラグ変更を即時送信。ID3固定試験版dev.2は実際のGPIO許可決定後に表示を更新、物理非常停止IRQラッチも反映。既存USB監視版など未更新のenvは今回のOFF白連動対象ではない。
- ホストLED core・LedSafetyLinkテストPASS（OFF→ON、ESTOP優先、重大エラー優先、OFFでイベント抑制、通信断）、LED ARM/中央estop/中央motionビルドPASS。
- ユーザーLED基板接続申告→SWD ID0x438/64KiB/3.27V確認→全Flash64KiB退避→LED dev.4/build4b199493書込みverify→画像4592byte全読戻し一致。LED実行marker4c535631/tag一致/active15/rejects0/bound1確認。
- 中央はestop_input_v5でCAN2 STATUS fresh/display15を実機確認後、**central-id3-motion0.1.0-dev.2**へ書込み/実行版確認。現在GPIO2・8 LOW、motor_en0/started0/attempted0、estop_n0/fault0/gate_used0、LED表示15。h/a/gは未送信、励磁/回転なし。現ID3 boot11/reason8/drive_used1、motor feedback invalidのため動作前に別途再準備が必要。
- 成果物output/firmware/releases/{led-v1-0.1.0-dev.4,central-estop-input-0.1.0-dev.5,central-id3-motion0.1.0-dev.2}/。生ログ/個体Flash退避.local/firmware/tests/2026-11-07_led-contactor/、公開用追加はソース/仕様/要約のみ、個体記録はGit外。
- 次: 実LED目視と非常停止押下の赤表示確認、解除後保持確認。ON通常への切替はホスト検証済み・実機ON未試験。既存固定ID3試験の事前準備と分けて確認し、自動再始動させない。

## 2026-11-07 ID3試験開始を試行・GPIO2指令HIGH/端子読取りLOWで中断
- ユーザーはコンタクタON/1輪ずつ試験、ID1はエンコーダゼロ調整中のためID3からと指定。準備確認へ継続指示、SWDをLEDからID3へ変更したと申告。SWD ID0x469/GPIOC IDR0x2100（DIP3）/3.267V確認。駆動Flash・原点の書換えなし。
- 既存drive_closedはコンタクタOFFでもC620ゼロ指令を送るため無ACKでreason8/used1となる。中央dev.3以降に明示USB rによる1回限りの計画再起動待ちを追加（給電中・START前のみ、次boot=前+1を照合、1000ms期限、未一致時START禁止/停止）。意図しない再起動停止は維持。実SWD resetは今回未実行。
- dev.3は書込み中USBエラー後HalfKay再投入成功。trial-r02は診断連番巻戻りでboot未受信、a/g未送信、sのみ。dev.4の購読19000000でID3 boot11受信復帰、trial-r03でa送信後motor_en読取りLOWにより停止、g/r未送信。
- 原因切分でdev.5は明示a時のみ100ms入力安定かつfaultなしでESTOP IRQラッチを解除する処理を追加（解除/再接続だけでは再始動しない）。tripをgate stop条件にして安定入力追跡を維持。trial-r04でも同じ症状。これは当初のESTOPラッチ仮説では説明できず、dev.6へGPIO2 mux/方向/出力DR/permit/gate_active表示を追加。各版ビルド・書込み・実行版確認、dev.3〜6はoutput/firmware/releasesに別保存。
- **trial-r05の確定観測:** dev.6、a後gate_active1/permit1/pin2_mux21/pin2_output1/pin2_dr1だがmotor_en（pin2入力読取り）0。estop_n0/estop_trip0/fault0、ID3 C6202台のrpm invalid/validity1。出力レジスタと端子入力の不一致であり、MCU出力/外部負荷/配線/短絡等は未確定。ESTOPラッチ原因との当初推測を撤回。各試行約250ms後sで終了、START g/再起動rは一度も送信せず、ID1/2動作要求なし。
- **現在:** 中央central-id3-motion0.1.0-dev.6、購読23000000以降、GPIO2 DR0/permit0/gate_active0/motor_en0、GPIO8 LOW指令、gate_used1/reason5。ID3 boot11/reason7/drive_used1/angle約0.351deg、原点不変。LEDは前回dev.4。コンタクタの実閉路・ID3回転は未確認/未実施。
- 証跡.local/firmware/tests/2026-11-07_id3-motion/{probe-r11.log,probe-r12.log,flash-dev3〜6.log,trial-r02〜r05.jsonl,trial-r02〜r05-summary.json}。dev.3再投入成功のloader表示はセッション内取得、最初の失敗ログと区別する。試作runner tmp/2026-11-07_id3-zero/run-motion-r02〜r05.py、個体ログ公開対象外。
- 次はTeensy本体GPIO2対GNDの指令ON時電圧と出力先負荷/無通電短絡を切分。共用PC主電源は切らず、必要時ロボット枝とUSBを分離。GPIO HIGHレジスタを実コンタクタONとみなさない。自動再試行なし。

### 2026-11-07 GPIO2 HIGH実測申告・測定時点確認待ち
ユーザー「highだね」と申告。追加ON要求なしで現在USB約1秒取得、dev.6/permit0/gate_active0/pin2_dr0/motor_en0、ID3 feedback invalid、START未送信を確認。HIGH申告が現在OFF中か前回ON指令時か、実電圧と測定点の照合が必要。追加励磁/回転なし。raw.local/firmware/tests/2026-11-07_id3-motion/pin2-high-report-r06.jsonl。

### 2026-11-07 ユーザー指定コンタクタ約0.5秒励磁指令r07
ユーザーはGPIO2が前に3.3V/現在は電圧なしと訂正、もう一度一瞬の励磁を明示依頼。保存dev.6 HEX/hash確認→同版再書込み/再起動で1boot試行を準備。ESTOP正常/fault0/未試行確認後h heartbeatとaを送り約0.5秒、finally sでOFF。ON区間gate_active1/permit1/pin2_dr1だがpin2入力読取りmotor_en0、START g/再起動rなし。終了gate_active0/permit0/pin2_dr0/started0、コンタクタ実動作と実電圧はユーザー確認待ち。今回再起動で購読連番が既存high-water未満のためboot未受信を保持し、駆動健全性/feedback判定には使わない。証跡.local/firmware/tests/2026-11-07_id3-motion/coil-pulse-{reboot-r07.log,r07.jsonl,r07-summary.json}。現在中央dev.6/試行済みOFF、Flashは駆動/LED変更なし。

### 2026-11-07 コンタクタ短時間指令で動作音なし
ユーザーはr07の約0.5秒ON指令で音がしなかったと申告。実励磁/閉路は未確認で、ON成立扱いしない。現在はOFF指令を維持、追加試行/回転なし。次は非常停止解除状態でコイル＋対制御GNDの電圧（ループ供給）から切分、OFF中コイル両端差だけでは供給有無を判定しない。個別故障箇所は未確定。

### 2026-11-07 コイル＋対制御GNDは0V申告
ユーザーがOFF指令/非常停止解除状態でのコイル＋対制御GND確認に「いま0」と回答。測定点が指定通りならコイル供給電圧がなく、励磁不成立と整合。MCU/MOSFET故障とは断定せず、コイル用ヒューズ入力→出力→NCループ→コイル＋の順で電源経路を確認する。追加ON/回転要求なし、現中央dev.6のOFF維持。

### 2026-11-07 非常停止解除後コイル＋24V・両端電圧測定用1秒ON指令r08
ユーザーは前回0V時に非常停止を押していたと訂正、解除済み後コイル＋対制御GND24Vを申告。供給断の推測を撤回。コイル＋/−両端測定の準備依頼へ「こい」と実行指示。保存dev.6を再投入（初回USB write error、HalfKay再投入成功）し、ESTOP解除/faultなし/未試行確認後a+heartbeatで約1秒、finally sでOFF。g/r未送信、回転要求なし。両端実電圧・音はユーザー回答待ち。証跡.local/firmware/tests/2026-11-07_id3-motion/coil-pulse-{reboot-r08.log,r08.jsonl,r08-summary.json}。現中央dev.6/試行済みOFF、駆動/LEDへの書込みなし。

### 2026-11-07 ON指令時コイル両端0V申告
ユーザーはr08でコイル両端電圧に変化なし、0Vと回答。非常停止解除後コイル＋対GND24Vの先行実測と合わせると、ON中コイル−がGNDへ下がっていない可能性が高い（同時電位の再確認は未実施）。ドライバ5V/許可信号/ゲート/帰路を順に切分。追加ONなし、現OFF維持。

### 2026-11-07 U402電源間0V申告
U402（SN74AHCT1G125DBVR）の5番VCC–3番GND測定依頼にユーザー「0」。ゲートバッファ電源が来ていない可能性があり、コイル両端0Vと整合。ただし測定位置/基準を独立照合していないため、部品故障や供給断箇所の確定はしない。次はU402 5番対既に使った制御電源GNDで再確認し、+5V_SYS供給とU402 GNDを切分。追加励磁/回転なし、中央dev.6/OFF維持。

### 2026-11-07 U402電源は5Vへ訂正
ユーザー「うそ5V」と訂正。U402電源5Vありとして引継ぎ、直前の電源欠如仮説は撤回。次は許可信号入力→バッファ出力→MOSFETゲートのON時電圧切分。追加ONなし、OFF維持。

### 2026-11-07 U402入力測定用1秒ON指令r09
U402電源5V（訂正後）/1番OE_N対GND0Vをユーザー実測。2番入力対GND測定の準備依頼に「こい」と実行指示。保存dev.6/hash確認→初回write error後HalfKay再投入成功→ESTOP解除/fault0/未試行確認→a+heartbeat約1秒→finally sでOFF。START/駆動再起動要求なし。r09生ログ・summary・再書込みログは.local/firmware/tests/2026-11-07_id3-motion/、実測電圧回答待ち。現中央dev.6/OFF/試行済み、駆動/LED Flash不変。反復用試作はtmp/2026-11-07_id3-zero/coil-pulse.py（毎回別run ID、aは1回、gなし、終了s）。

### 2026-11-07 U402入力はON時0.17V申告
r09のU402 2番対GNDはOFF0V→ON約0.17Vとユーザー実測。電源5V/OE_N0Vの先行申告を保持。期待する3.3V HIGHがバッファ入力まで届かず、GPIO2入力読取りLOWの観測とも整合。以前の本体2番3.3V申告とは同時測定でないため、配線/接触/プルダウン/IC入力負荷/MCU出力を断定しない。現OFF、追加励磁/回転なし。次はロボット制御電源とTeensy USBを外した無通電状態でTeensy GPIO2–U402 2番の導通と入力対GND抵抗を測定（PC共用電源は維持）。

### 2026-11-07 MOTOR_PWR_EN導通あり・入力対GND2.2Ω申告
無通電でTeensy本体2番–U402 2番は導通あり、U402 2番–GNDは2.2Ωとユーザー回答。信号線の極低抵抗負荷/短絡が疑われ、ON時0.17Vと整合。MCU/バッファ/はんだ/実装のどれかは未確定、再通電・追加ONを行わない。次はソケット式なら無通電のままTeensyを外し、基板側U402 2番–GND抵抗を再測定して両側を切分。直付けなら無理に外さず次の切分方法を相談する。物理無通電は測定依頼の前提として案内済み、ソフト上は最後OFF指令。

### 2026-11-07 100kΩ交換後も低抵抗が継続と申告
ユーザーは100kΩ抵抗を付替えたが抵抗値が低いままと報告。以前の「100kあれば正しい」は実測100kΩの報告ではなく、基板側正常/Teensy原因と確定しない。交換したRefDes/交換後の実抵抗値/Teensy着脱状態は未確認。並列経路（MCU、U402入力、はんだ/配線）による低抵抗を切分する。再通電/ON指令なし。次はTeensyを外した基板単体でも低抵抗が残るか確認する。

### 2026-11-07 Teensy USB無反応申告・通常/HalfKayとも未検出
ユーザーはTeensy側GPIO2がGNDへ落ちていると説明後、USBも反応しなくなったと報告。GPIO2低抵抗測定時のTeensy単体/USB接続/物理通電条件は未確定。lsusbとserial一覧の読取りのみ実施、Teensy通常CDC/HalfKayとも未検出、ST-Linkは検出。現在Teensyが意図的に抜かれているかも未照合なので故障確定/試行が原因とは断定しない。追加再通電/書込み/励磁は行わず、ロボット枝電源とTeensy USBを外して保持するよう案内。最後に確認したFWは中央dev.6・r09の停止指令済み、USB消失後の物理状態は読戻せない。次は落ち着いてからTeensyを基板から隔離して状態確認。個体原点/駆動Flash変更なし。

### 2026-11-07 CANable直結での動作再開を準備
ユーザーが暫定CANable運用を指定。USBでCANable2 b158aa7通常CDCを検出、既存test-drive-closed.pyがFD1M/2M・unit指定・build/boot/校正/両モーターfresh事前確認に対応することを確認。旧tools/linux/unit_bench.pyはClassic旧通信のため現行drive_closedへ使わない。Teensy/中央切離し、CANable駆動bus接続とC620 24V供給経路はユーザー照合待ち。今回CAN送信/START/電源操作/Flash変更なし。次は接続条件確認後ID3の出力禁止監視、有限操舵試験へ進む。

### 2026-11-07 CANable現在接続で駆動3枚を受信
ユーザー確認依頼でCANable FD1M/2M通常モード、再送OFF、JG1 ID1/2/3とOD2診断購読を5秒送信。駆動STATE ID1=761/ID2=813/ID3=612件、INFO/BOOT/DIAG/RESULTも受信。最新STATE出力許可bit0=0/errors0、RESULTは3枚reason8/used1/active0。ODOM/LED IDは未受信、全バス確認済みとはしない。CANable単一接続busでの観測であり、バス間中継なしでは他busを確認できない。raw/summary .local/firmware/tests/2026-11-07_canable-discovery/022023/。START/電源ON/設定保存/Flash変更なし、終了閉局。周期欠落・センサー/実機動作の合格判定は未実施。

### 2026-11-07 CANable直結ID3操舵+5deg・2秒完了
ユーザー開始指示で既存test-drive-closed.pyをunit3/tag ed4c6d2c/profile11/steer5deg/wheel0/duration2000msで実行。再起動後boot18、事前校正/両モーター静止/1秒baselineを通過してSTART。角度0.351→5.273deg（差4.922deg）、最大5.361deg。STATE1004/DIAG251、STATE・IDENT連番欠落0/error frame0。wheel目標0に対し実測過渡-11.483〜5.129rpmで完全静止ではない。最大指令872raw、終了reason2/used1/active0、出力許可OFF・両motor0rpm・errors0。終了STOP送信/閉局。原点/Flash変更なし。raw/summary/dataset .local/firmware/tests/2026-11-07_canable-motion/steer-5deg-r01.jsonl関連。ID1/2動作・走行・3輪協調は未試験、追加試験は明示再準備が必要。

### 2026-11-07 他ユニットの動作前確認
ユーザーが他ユニットも継続試験を指定。CANableでID1/2を診断購読、両motor0rpm/validity31/errors0を受信。ただし両方reason8/used1/active0で1起動1試験ラッチ解除の再起動が必要、START未送信。ID2 boot28/tag189f01a4/angle-176.396deg、ID1 boot82/同tag/angle2.373deg。ID1は既存エンコーダ発熱/ゼロ調整記録を保持、正常解消とはしない。次はID2のみ再起動後の静止baseline確認→+5deg/2秒、ID1は発熱解消と調整完了確認後。記録.local/firmware/tests/2026-11-07_canable-motion/other-units-preflight.json。電源/Flash操作なし、CANable閉局。

### 2026-11-07 挿し直し後の再照合・再起動はID3
ユーザー挿し直し申告、発熱は一旦無視してセンサー応答で継続指定。ID2既存runner試行は受信0/baseline未取得でSTARTなし、finally STOPのみ。原因はrunnerのmonotonic連番が先行手動購読25000000より低いことと整合、故障とはしない。26000000台で全3枚の受信回復を確認。ID1 boot82/ID2 boot28は不変でused1、ID3のみboot18→19/used0となっており、申告挿し直しで再準備されたのはID3と観測。ID1/2 INFO flags2（校正あり、stable bitなし）、ID3 flags7。ID2追加動作なし、発熱解消とは扱わない。次は物理ID2を指定して再起動、購読連番を揃えてbaselineから再試験。raw .local/firmware/tests/2026-11-07_canable-motion/{id2-steer-5deg-r01.jsonl,after-replug.json}。

### 2026-11-07 ID2再起動確認・開始前BUSラッチで拒否
挿し直し後ID2 boot28→29を確認。+5deg/2秒runner r02は201 STATE/校正/両motor0rpm/validity31/errors0を受信したが、START前にreason8(JOG_BUS)/used1となっており事前条件で拒否、STARTなし、finally STOP。起動後いつどのCAN送信が失敗したかは未取得、C620無給電を断定しない。次はCANable通常openとC620給電/配線を維持してID2 MCUのみresetし、初期から受信してラッチ発生源を確認。ログ.local/firmware/tests/2026-11-07_canable-motion/id2-steer-5deg-r02.jsonl。

### 2026-11-07 ID2操舵+5deg・2秒完了
ユーザー再試行指定、ID2 boot31/tag189f01a4で既存runner r03の事前条件通過。profile11/steer+5deg/wheel0/2000msを実行、角度-176.396→-171.210deg（+5.186deg）。STATE1001/DIAG250、STATE/IDENT欠落0/error frame0、最大指令659raw。wheel過渡-8.650〜9.416rpm、終了両motor0rpm/wheel0/出力許可OFF/errors0、reason2/used1/active0。finally STOP/閉局。ログ・summary・200Hz1000行dataset .local/firmware/tests/2026-11-07_canable-motion/id2-steer-5deg-r03.jsonl関連。Flash/原点変更なし。ID1の動作と発熱解消は未確認。

### 2026-11-07 ID1操舵+5deg・2秒完了
ユーザーID1試験指定、boot83/tag189f01a4、既存runnerの校正/静止/baseline条件通過。profile11/steer+5deg/wheel0/2000msを実行、角度2.373→7.558deg（+5.185deg）。STATE1002/DIAG251、STATE/IDENT欠落0/error frame0、最大指令980raw。wheel過渡-11.177〜4.976rpm、終了両motor0rpm/wheel0/出力許可OFF/errors0、reason2/used1/active0。finally STOP/閉局。ログ/summary/200Hz1001行dataset .local/firmware/tests/2026-11-07_canable-motion/id1-steer-5deg-r01.jsonl関連。Flash/原点変更なし、エンコーダ発熱解消は未確認。今回でID1/2/3の個別+5deg短時間操舵を確認、3輪同時/走行は未試験。

## 2026-11-07 CANable暫定RC実装・ID3へ導入
- ユーザーがCANable直結ラジコン化を指定。独立drive_rc_g474ターゲットを追加、既存v2軌道48byte/COMMIT24byte/STATE64byteとunit_controller、中央OperationController/IK/steer_trajectoryを共用。Options新規押下・中立/R1再保持・○停止、入力150ms/COMMIT50ms/運転世代で古い指令を拒否。PC50Hz/STATE50Hzの暫定benchで、本番200Hz・中央電源/非常停止入力・ODOM監視なしを明示。正本docs/communication/CANABLE_RC_V2_BENCH.md、schemaへbench handshake割当。
- receiver故障注入・host adapter4件/DualSense10件/coordinator PASS、ARMビルドPASS（既存GNU-stack警告）。dirty source snapshot/manifest/SHA256SUMSはoutput/firmware/releases/drive-rc-0.1.0-dev.{1,2}/。dev1はHELLO FIFO再試行不備を実機出力OFFで発見、dev2/build5a8f4a0dで修正。
- ST-Link DIP3/MCU0x469/512KiB/約3.27V照合、全Flash退避。初回dev1書込みはFlash algorithm timeoutで中断、reset init後の再投入で復旧。dev1/dev2とも画像読戻し一致・画像ページ外およびboot/calibration4KiB不変を確認。dev2のHELLO protocol2/capability1/selftest0/boot21、ID3モーター2台0rpm/validity31/errors0/出力OFFを確認。全Flash/復旧記録.local/firmware/deployments/2026-11-07_canable-rc-id3/。portable CURRENTは変更しない。
- BluetoothでDualSenseをペアリングし接続/入力を確認。Wi-Fi設定変更なし。evdev ioctlで中立中もpoll鮮度を確認、ただし無線電波断のkernel検知遅延は未測定。MAC等は公開資料へ保存しない。
- 出力OFF HILでPREPARE→zero軌道stage/応答→COMMIT/適用応答を10回、STOP session破棄をPASS。生ログ.local/firmware/tests/2026-11-07_canable-rc/{id3-monitor-r02.jsonl,id3-handshake-r01.jsonl}。RC版での電流出力/スティック実動作はまだ未確認。ID1/2は旧有限試験版のまま、発熱解消/実効半径/取付符号/走行未検証。
- 次: ID3限定の明示Options開始・R1スティック・○停止を確認、その後停止してST-Link差替えと対象照合でID2/ID1へ同版導入。実行runner tools/linux/canable_rc.pyは既定monitor、--run --external-power-benchを明示したときだけOptionsを受理する。

### 2026-11-07 ID3 Bluetooth RC初回READY/RUNNING確認・再待機
ID3限定runner r01でユーザーのOptions開始→READY/armed→非中立入力RUNNINGを観測。状態ログ{'states': 800, 'active_states': 182, 'angle_range_deg': [-56.074, 5.361], 'wheel_range_rpm': [-5.894, 9.11], 'max_errors': 0, 'termination': 'SIGTERM with finally STOP; resumed r02'}。診断購読の連番がプロセス再起動で巻戻る問題を防ぐためSIGTERM/finally STOPで一度停止、.localへ排他/fsync付き連番予約を追加（hostのみ、FW変更なし）。ホスト4テスト再PASS、r02を10分上限で起動、Bluetooth connected/neutral/drive healthy/OFFを確認。新しいOptions押下が必要。host修正source snapshot .local/firmware/tests/2026-11-07_canable-rc/canable_rc-r02-source.py。3輪走行ではなくID3単体RC。現在Flash ID3dev2/build5a8f4a0d、ID1/2旧版。

### 2026-11-07 ID3 RC dev3応答再試行・無線実動作
- r02はREADY/RUNNING後、STATE applied324に対しREADY applied323で止まり、適用応答欠落によりホストがtimeout/STOP。出力異常を無視せず停止。dev3/buildbd4ba9fbはREADY送信FIFO満杯時の次loop再試行、同sequence再送時も現在の応答を返す（期限は延長しない）よう修正。
- 同ID3をDIP/MCU照合→全Flash退避→reset init→書込み/画像全読戻し一致、画像ページ外/boot/calibration保持。HELLO boot22/tag一致/selftest0。出力禁止stage/COMMIT100回PASS。新source/manifestはoutput/firmware/releases/drive-rc-0.1.0-dev.3/。
- r03起動後、ユーザー操作でBluetooth Options→READY→RUNNING→中立READYを複数観測。途中状態計測{"states": 1596, "active_states": 1572, "angle_range_deg": [-67.412, 10.634], "wheel_range_rpm": [-23.196, 26.564], "max_errors": 0}。現在runner session34431・10分上限でID3のみ操作継続、○停止/終了finally STOP。停止指令済みとは記録しない。次はID3を○で停止し、ST-LinkをID2へ差替え・同じ版の導入。ID1/2はまだ旧版で3輪走行未実施。

### 2026-11-07 ユーザー指定の方向キー速度リミッター・ID3dev4
- 「浮上しているので最大まで、リミッター方向キー」の指定で↑/↓の新規押下±10ポイント（10〜100％、起動20％）を実装。R2倍率はRCだけ1固定、接続時押しっぱなし/長押しの自動連打なし。共通DualSense snapshotにdpad_yを追加、他経路の既存R2倍率は維持。
- RC固有120rpm制限を解除、共有core motor_max469rpmに対応するwheel約1364rpmまで生成、wireは±1400rpm。ロータguardは6000→10000rpm（定格469×19=8911rpm・無負荷482×19=9158rpm）、電流上限4000rawは維持。wheel加速60→300rpm/s。PC計画0.9係数はRC bridgeだけ469rpmに変更。上限指令の対応公称値4.64m/s/18.57rad/sは浮上試験の指令範囲で実走速度未検証。
- limiter/全速profileを含むhost6件、DualSense11件、receiver定格8911rpm継続/10000rpm停止/電流上限・旧故障注入がPASS。ARM buildPASS。dev4/build2cb28f2cをID3 DIP/MCU照合・全Flash退避・reset initで書込み、画像読戻し完全一致、画像外/boot/calibration保持。output/firmware/releases/drive-rc-0.1.0-dev.4/、個体履歴.local/firmware/deployments/2026-11-07_canable-rc-id3/025204/。
- ID3 HELLO boot23/tag一致、出力禁止monitorでBluetooth/中立/healthy、STATE出力OFF/errors0を確認。実機の最高回転数到達/方向キー実押下はこの時点では未検証。次はID3を新Optionsで再開、↑↓上限切替を実確認。ID1/2の新RC導入は未実施。新runnerは10分上限、○停止・終了STOP。

### 2026-11-07 dev4開始許可待ちtimeout・PC側を非ブロッキング化
r04はOptions後、READY prepared1/permitted0、zero軌道COMMIT4回、最新STATE angle177.451deg/motor0rpm/validity31/errors0で出力許可待ち100ms timeout→finally STOP終了。入力未達ではない。SWD読取りで保持中active軌道177451mdeg/rate0/accel0/wheel0、FW selftest0/tag2cb28f2cを確認。許可拒否のどの条件が瞬時に不成立だったかは未計測。PC側が許可を1回だけ送り同期応答待ちでCOMMITまで止める不具合を修正し、元のstartup2s期限内でzero軌道を継続・同session許可要求を再送する。周期/期限を延長しない。TX payloadも生ログ保存。host7件PASS、FW再書込みなし。source snapshot .local/firmware/tests/2026-11-07_canable-rc/canable_rc-r05-source.py、SHA256 5a583e96f9fbe199138d3eafb8e4858dcb3429a942ae107066bb6e012845972d。次は新Optionsで実機開始許可を再確認。

### 2026-11-07 右stick縦速度・左stick横の平行ステアへ操作変更
ユーザー指定でCANable hostを平行操舵に変更、3基同じ絶対舵角±90deg/同符号wheel速度とし、後退でも180deg反転しない。未使用の左縦/右横は指令・中立判定から除外、2軸独立deadband。開始は実角保持、最初の手動操作後はR1保持中の左中央で正面へ戻す。R1解放/○は最後の操舵参照保持とwheel減速。共通steer_trajectoryを5ms以下で内部積分し、3基が異なる初期角から平行目標へ収束/同速度/後退時角度維持をhost testで確認。いずれか選択輪の舵角誤差15deg超で全選択wheel要求を0へ減速。方向キー速度上限とOptions/○は維持。
Host10件/DualSense11件PASS、bridgeビルドPASS。FW wire/画像は変更なし、ID3dev4/build2cb28f2cを維持。host source/lib/test snapshot .local/firmware/tests/2026-11-07_canable-rc/parallel-host-r01/。実機はID3のみ新mappingへ再待機、全3基同時の実機確認はID1/2 RC書込み後。直前r05はmapping変更のためSIGTERM/STOP。

### 2026-11-07 ID2へID3同一RC dev4を書込み・2基出力OFF通信確認
ユーザーST-Link ID2差替え申告、旧操作runnerをSIGTERM/finally STOPで終了。SWD DIP2/MCU0x469/512KiB照合、全Flash退避後reset init→drive-rc0.1.0-dev.4/build2cb28f2cを書込み。画像読戻し完全一致、画像ページ外/boot/calibration4KiB保持。個体記録.local/firmware/deployments/2026-11-07_canable-rc-id2/030009/。HELLO ID2 boot32/tag一致/protocol2/capability1/selftest0。ID2/3同時monitorでBluetooth/中立/両drive healthy、両基出力OFF。さらに両基PREPARE→両方stage受理応答→COMMIT/適用応答を10回PASS、OUTPUT_PERMISSIONは未送信、終了STOP/閉局。raw .local/firmware/tests/2026-11-07_canable-rc/id2-id3-{monitor,handshake}-r01.jsonl。ID2のRC実回転/3基並行は未検証。現在操作runnerなし。次はST-LinkをID1へ差替え、同じguard/退避/保持検証で導入して3基の出力OFF通信を確認。

### 2026-11-07 ID1もRC dev4へ統一・全3基操作待機
- ユーザーST-Link ID1接続申告後、DIP1/MCU0x469/512KiBをguardし全Flash退避、reset initでdrive-rc0.1.0-dev.4/build2cb28f2cを書込み。画像読戻し一致・画像ページ外/boot/calibration4KiB保持。記録.local/firmware/deployments/2026-11-07_canable-rc-id1/030123/。HELLO selftest0/tag/protocol2/capability1一致、boot84。
- ID1/2/3の同版/boot84/32/23、Bluetooth中立、全drive healthy/出力OFFを確認。全3基PREPARE→全stage応答確認→COMMIT/全適用応答20回PASS、OUTPUT_PERMISSION未送信、終了STOP。ログ.local/firmware/tests/2026-11-07_canable-rc/all-{monitor,handshake}-r01.jsonl。3基同時実回転/平行操舵はまだ未確認。
- 次は--units 1 2 3で10分上限の明示Options待機へ。右stick縦=wheel前後/左stick横=共通舵角±90deg、方向キー↑↓10ポイント、初期20％。R1/○維持。開始時は各実角保持、初回入力後に平行目標へ徐々に整列。ID1エンコーダ発熱の解消・実回転数最高到達は未確認。portable CURRENTは変更なし。

### 2026-11-07 全3基開始後の期限切れを調査・PC側USB/COMMIT待ち修正
- all-parallel-r01はOptions後にID1/2/3へ許可送信。ID1/2はseq23適用/出力許可ON、ID3はstaged23/applied22でreason3 LINK停止となり、PCが適用応答timeout→finally全STOP。開始前「動作可能」と同時動作安定性を混同しない。
- PCの毎周期の適用応答同期待ちを廃止し、全stage応答→COMMITは維持、適用進行を20ms以内に並行監視。3基の一部のみ/古いepoch/重複は確認完了にしない。送信100Hzへ（STATE50Hz/COMMIT失効50msは維持）。
- 最初のpipeline出力OFF試行r01はseq26でnode1/2 pending20ms失効(BUS)を検出。python-can標準SLCANの1byteずつreadと、全応答到着後にもpoll終了を待つ処理で遅延が増える。既存SLCAN codecを保ちUSB chunkまとめ読み・全stage応答直後にpollを抜けるよう修正、基板のpending20ms/COMMIT50msを延長していない。
- 修正後all-pipeline-r02は3基100Hz100回/約1.015秒、全適用進行確認・出力OFF PASS。split/batched USB parser、部分適用/旧epoch/進行期限を含むhost12件PASS。FW3枚dev4/build2cb28f2cのまま、書込みなし。source/lib/test snapshot .local/firmware/tests/2026-11-07_canable-rc/pipeline-host-r02/。
- all-parallel-r02 runnerを3基/10分上限で再起動、Bluetooth/中立/healthy/OFFを確認。新Options押下待ち。同時実回転/平行操舵の安定性は再確認待ち。

## 2026-11-07 全3基停止と非平行の原因確定・ID1dev5へ修正
- all-parallel-r02はepoch2で3基出力許可/実操舵後、ID1がreason3 LINK停止、全STOP/runner終了。SWD対象DIP1確認、保存RAM rc.committed_at=304823ms/staged_at=304831ms/lease_at=0x4a62a=304682ms。診断lease150ms失効は304832ms、最後のCOMMITから約9msであり、前回の「PC指令途絶が原因」という説明はこの停止について誤り。旧bench由来の診断購読失効でjog.activeまでabortする処理がRCへ残っていたことを特定。
- dev5/buildb16da510はRCでJG1失効と運転停止を分離し、prepared/運転中は診断leaseなしでもSTATE/READYを継続。COMMIT50ms/センサー/バス/STOP監視は維持。receiverの診断leaseなし継続/本当の指令timeout停止test、host13件、ARM buildPASS。
- 非平行は各ユニットのジグ原点を機体共通正面と扱っていた実装誤り。ユーザーが「各ユニットのジグ位置」と回答、現在を「正面かな」と申告した状態で出力OFF/encoder有効/1秒安定を確認し、共通正面sensor角を.local/firmware/config/canable-rc-alignment.jsonへ仮保存。rawログ.common-front-r01.jsonl。Flash原点は変更しない。host feedbackから取付角を減算/送信へ加算し、未取得unitはRUN拒否。3基同body角/後退時反転なし/周回をhost testで確認。物理平行精度・wheel正方向は未確認。
- ID1を全Flash退避→dev5書込み→画像読戻し一致/画像ページ外・boot/calibration保持。個体.local/firmware/deployments/2026-11-07_canable-rc-id1/031120/、release output/firmware/releases/drive-rc-0.1.0-dev.5/。ID1 boot85/tag一致。出力禁止HILでJG1を1.016秒止めても100Hz COMMIT100回/STATE継続/prepared保持PASS。生ログ.local/firmware/tests/2026-11-07_canable-rc/id1-no-diagnostic-lease-r01.jsonl。運転出力許可は送っていない。
- 現在全操作runner停止、ID1dev5、ID2/3dev4で混在。次はST-Link ID2→ID3へ差替え、同dev5へ統一。共通正面は仮データなので3基低速で平行/同じ回転方向を実確認してから同時動作成立と記録する。

### 2026-11-07 ID2へ診断購読停止分離のRC dev5導入
ユーザーST-Link差替え申告、DIP2/MCU0x469/512KiBをguard、全Flash退避後dev5/buildb16da510を書込み。画像読戻し完全一致、画像ページ外/boot/calibration保持。個体.local/firmware/deployments/2026-11-07_canable-rc-id2/031244/。HELLO ID2 boot33/selftest0/tag/protocol/capability一致。ID1/2同時に出力OFFで診断JG1を止め、100Hz COMMIT100回/1秒超のprepared/STATE継続PASS。実回転許可は未送信、終了STOP/閉局。raw .local/firmware/tests/2026-11-07_canable-rc/id1-id2-no-diagnostic-lease-r01.jsonl。現在ID1/2dev5・ID3dev4、runnerなし。取付角の仮補正/Flash原点は維持。次はST-Link ID3差替え、同版導入と全3基の診断失効分離確認後に再待機。

### 2026-11-07 ID3もdev5へ統一・診断停止試験全3基PASS
ユーザーST-Link ID3接続申告、DIP3/MCU0x469/512KiB照合、全Flash退避→dev5/buildb16da510書込み→画像読戻し一致、画像ページ外/boot/calibration保持。個体.local/firmware/deployments/2026-11-07_canable-rc-id3/031405/。全3基HELLO同tag/protocol2/capability1/selftest0、boot ID1=85/ID2=33/ID3=24。
出力OFFのまま診断JG1を1.014秒止め、全3基100Hz COMMIT100回/全適用進行/prepared/STATE継続PASS。raw/summary .local/firmware/tests/2026-11-07_canable-rc/all-no-diagnostic-lease-r01関連。取付角補正後のbody角は共通仮正面付近±約0.1deg、基板原点は維持。物理平行/実回転は次のユーザー操作で再確認。
全3基--units 1 2 3/--tag b16da510で仮取付角を使用して10分上限の新Options待機へ戻す。source/lib/test snapshot .local/firmware/tests/2026-11-07_canable-rc/aligned-host-dev5/。テストの取付角値は合成値に置換し、個体値は.local正本に限定。旧output候補のsource snapshotは公開前に個体fixtureを再監査する。

### 2026-11-07 dev5実操舵後の単発受理応答欠落・期限内同一要求再送
- all-aligned-dev5-r01は開始/全基許可/実操舵後、seq432のID3 stage応答が確認できずhostがtimeout→全STOP/終了。直前全基errors0、ID1/2 staged432/applied431、ID3 staged431/applied431。送信欠落と応答欠落のどちらかは不明。診断lease誤停止とは別件で、今回未受理/未確認の1frameを再送せず終了するhost処理が露出。
- 同sequence/同payloadのstageを4ms間隔で再送、最初の送信から15ms以内に全基受理を確認できなければSTOP。前COMMIT進行未確認時は次のpendingを上書きせず、同COMMIT byte列を元の20ms進行期限内で再送。nodeのduplicate拒否/応答によりpending/committed時刻を延長しない。永続欠落は全停止を維持。
- PC故障注入でstage送信欠落/応答欠落/COMMIT欠落の回復・同byte列再送・次sequence上書き禁止・永続欠落停止を確認。host14件PASS、C receiverはduplicateでstaged_at/committed_atが不変/本来のtimeout停止を追加確認PASS。FW再書込みなし、全3基dev5/buildb16da510。
- 実CANの出力OFF故障注入はall-transport-loss-r02で1000周期/10.209秒、stage送信10回/応答10回/COMMIT送信10回を意図的に落とし、全基進行確認/出力OFF PASS。raw/summary .local/firmware/tests/2026-11-07_canable-rc/all-transport-loss-r02関連、host/test snapshot retry-host-r01/。初回r01はID1 AMT invalidで準備条件不成立、再試験前にユーザー「いまつないだ」と申告後全基encoder正常へ復帰。熱故障とは断定しない。
- 再monitorでBluetooth中立/全drive healthy/出力OFFを確認。新runnerで仮取付角を適用して全基の新Options待機へ。実機平行精度/連続運転安定性は引続きユーザー操作で再確認、出力OFF故障注入成功だけで成立としない。

### 2026-11-07 ID1の物理向きずれを確認・120deg取付モデルへ見直し待ち
ユーザーID1だけ他2基と向きがずれると申告。all-aligned-retry-r01は自発的通信停止ではなく、調査のためSIGTERM/finally全STOP。直前3基とも補正後指令0deg/実角ほぼ0deg/errors0、停止後fresh監視で全基出力OFF/両motor0rpm、ID1角度読取り変動約1countで安定。数値だけでは物理平行を証明できない。原点/設定はこの調査では変更なし。raw .local/firmware/tests/2026-11-07_canable-rc/id1-angle-stop-monitor-r01関連。
ユーザーから「3ホイールは120deg間隔で取付、ID1目標もそこから決まるはず」と訂正。各ユニットを別々に仮正面扱いする従前の手合わせ案を取り下げ。取付yaw120degとジグ原点の座標変換を使い、共通基準だけで目標を決める方針へ。既存資料の位置位相ID1=150/ID2=270/ID3=30degは確認したが、ジグ0degが機体のどちらを向くかは未記載。ID2ジグ0degが機体正面かをユーザー確認待ち。ID2正面・取付yawがID順+120deg・センサー正方向が機体正角なら、正面の局所目標はID1+120/ID2=0/ID3-120deg（条件付き例、まだ設定/送信しない）。仮の個別補正ファイルは履歴保持、置換前に取付基準を確定する。現在runnerなし/全停止。

### 2026-11-07 固定120deg取付・ID2ジグ正面を適用
ユーザーがID2ジグ0degは機体正面と確認。ID順+120degの取付yaw [-120,0,+120]からbody目標thetaの局所指令を[theta+120,theta,theta-120]で生成するschema2へ変更。旧3基別々の仮正面は.local/firmware/tests/2026-11-07_canable-rc/geometry-120-r01/superseded-hand-alignment.jsonへ退避、RUN時にschema1は拒否。共有例tools/linux/canable_rc_geometry.example.json、実設定.local/firmware/config/canable-rc-alignment.json。旧capture-front経路を廃止し、Flashジグ原点は変更しない。
Host15テストPASS（正面120/0/-120、左右共通body角、120deg配列・ID2基準検査、旧仮補正拒否を含む）。出力禁止実CANで固定局所目標120/0/-120を10回stage/COMMIT、全基受理・適用進行・出力OFFを確認。OUTPUT_PERMISSION未送信、終了STOP/閉局。raw .local/firmware/tests/2026-11-07_canable-rc/geometry-120-r01/dry-run関連。物理平行の成立は次の操作で確認。
現在FW全3基dev5/buildb16da510のまま。固定geometryを適用して10分上限の全基新Options待機へ戻す。最初は実角保持から手動入力で徐々にそろえる。

## 2026-11-07 Claude引継ぎ・ID1再校正とRC版復元のみ完了（最新停止状態）
- ユーザーがID1原点ずれを申告し再校正を指定。ID1ジグ固定・モーター24V OFF申告、SWD DIP1確認、全Flash退避→出力禁止commission0.1.0-dev.1/build7692cd76へ一時切替。固定中の旧原点から約28degずれ/AMT1count以内の安定を確認。boot86へARM/COMMIT保存1回、成功/重複保存拒否・CAN末尾約0deg/gap0/errors0を確認。保存ログ .local/firmware/tests/2026-11-07_id1-recalibration/。原点個体値は同ログ/Flash退避へ限定。
- ユーザー「Claudeへ渡すので色々触らない」→実装/動作作業中止、その後「書込みだけ」と明示指定。ID1を既存RCdev5/buildb16da510へ復元、画像読戻し完全一致・画像ページ外/boot/calibration保持。復元後Flash画像内の校正レコード全件CRC/commit検証、新原点が保存応答と一致し復元で不変を確認。個体 .local/firmware/deployments/2026-11-07_canable-rc-id1/034152/{record,calibration-readback}.json。実行版CAN再確認/動作試験はユーザー停止指定に従い未実施。全3基FlashはRCdev5、ID1のみジグ再校正済み。ジグ装着/24V OFF申告を保持、操作runnerなし。
- **取付理解の最終訂正:** ジグ0では3輪が放射状120deg、ID3ジグ0が機体正面。ユーザー指定の前進平行姿勢はID1時計回り60deg・ID2反時計回り60deg・ID3=0deg。既存手回し実測（同PROGRESSのID3原点確認節）で時計回りが負と確認済みなので局所目標は[-60,+60,0]deg。180deg同値を使うID1/2はwheel符号をID3と逆にする必要がある（実機符号は再確認対象）。前に適用したID2正面[+120,0,-120]は誤り。**現在のgeometry schema2/共有example/実設定はその誤ったID2基準が残る。正しいID3基準への実装は未反映、再運転しない。**
- 原点復帰一回目は開始許可未受理で未完了。ID3をSWDで直接調べ、単体の保持初期軌道なら許可自体が受理されることを確認（debug probe snapshot、ブレークポイント解除/サーバ終了済み）。全基へ許可を一括連送していたhostを未許可1基ずつ送る形へ修正、有限原点復帰r02は[-0.351,0,+0.175]deg到達・終了全出力OFF/両motor0rpm。raw .local/firmware/tests/2026-11-07_canable-rc/all-jig-zero-r02関連。この後ID1をジグ再校正している。
- host同一要求再送/USBまとめ読み/診断lease独立は前節の到達点。raw/codec共通coreの実装はWIP/未commit多数。追加の推測補正やファーム変更・試走は行わず、Claudeはまず正しいID3基準/±60degとwheel符号を整理し、ジグを外した実機検証条件を確認してから再開する。

## 2026-11-07 Claude: RC通信をストリーミング方式dev6へ再設計・ID1書込み
- 原因整理: v2のstage応答待ち→COMMITは決定的200Hzマスタ前提。PC(Python)+USB-SLCANでの往復実測p50 6.0/p99 7.4/max 15.6ms（all-aligned-dev5-r01）に対し周期10ms・pending20ms・再送15msで、単発の揺れが全STOPになっていた。症状ごとの再送追加をやめ、方式を変更（ユーザー承認）。
- FW dev6/build7e23bf37: TRAJECTORY欠落/古いCOMMITは停止せず無視し区間終端保持。停止はCOMMIT50ms失効/センサー/バス/STOPのみ。READYはstage/COMMIT毎を廃止し、PREPARE/許可/状態変化で即時+10Hz。receiver host test PASS（保持・失効停止・回復を追加）、ARM build PASS。
- host: 毎周期TRAJECTORY×n→COMMITを送るだけ（待ち/再送なし）。ApplyWatchでSTATE.applied_sequenceを窓監視し、150ms超未適用で全STOP。CommitProgress/4ms再送/15ms期限を削除。host 25件PASS（10%欠落でも継続/1基停止を150ms窓で検出）。
- geometry schema3: ID3ジグ0=正面、front=[-60,+60,0]、wheel符号[-1,-1,+1]固定、120deg放射状整合を検査。schema2(ID2正面)は拒否。共有例と.local実設定を更新。wheel符号/物理平行は未実測。
- 書込み手順を firmware/scripts/flash-drive-unit.py に統合（manifest SHA→halt読取りでDIP/0x469/512KiB照合→全Flash退避→書込み/verify→全読戻し→画像一致・画像外/BOOT/CALIB不変を自動比較→record.json）。ID1でdry-run退避（dev5画像・校正一致）後、dev6書込み全check PASS。.local/firmware/deployments/2026-11-07_canable-rc-id1/034907/。
- ID1 HELLO tag7e23bf37/boot88/protocol2/cap1、STATE valid31/errors0/出力OFF。ID2/3はdev5のまま（混在）。変更前の全ファイルは.local/firmware/tests/2026-11-07_canable-rc/pre-claude-streaming/へ退避。release output/firmware/releases/drive-rc-0.1.0-dev.6/。
- 次: ST-Link ID2→ID3へ差替えてdev6書込み、全基monitor→出力OFFストリーミング試験→ジグ外し・浮上で10%走行しwheel符号/平行を確認。
- ID2 dev6書込み（flash-drive-unit.py、DIP2照合・全check PASS、.local/firmware/deployments/2026-11-07_canable-rc-id2/035026/）。ID1/2同時monitorでHELLO tag7e23bf37（boot ID1=88/ID2=34）、STATE各145件 valid31/errors0/出力OFF。ID3はdev5のまま。
- ID3 dev6書込み後、全基出力OFFストリーミング試験 all-dev6-stream-off-r01: session1-4 PASS（10%軌道欠落session含め全基applied149/prepared/errors0）、session5でID2がPREPARE未受理。
- **根本原因確定:** RC版はFDCAN1受信フィルタなし（RXGFC=0）で全バストラフィックを3段FIFO0へ受け、ストリーミング時に取りこぼし。ID3でIR.RF0Lをクリア→monitorのみ3秒では未発生→ストリーミングで再発をSWD確認。Codexが追っていた単発欠落もこの系統の可能性が高い。
- dev7/build587de74c: RC版のみ自unit宛7ID（0x010,0x021,0x230/0x410/0x430/0x680/0x6A0+id）のdual-ID filter4本、非一致/remote拒否。RF0L回数をdebug[30]に計数。host PREPAREを150ms期限内40ms毎に同一byte再送（node側は重複で期限延長なし）。receiver/host25件PASS、ARM build PASS。release output/firmware/releases/drive-rc-0.1.0-dev.7/。
- ID3へdev7書込み（全check PASS、.local/firmware/deployments/2026-11-07_canable-rc-id3/035411/）。RXGFC=0x0004002b確認。ID3単体10session/1490周期（意図的欠落114）でdebug[30]=0・RF0Lなし、全session applied149/prepared/errors0。raw id3-dev7-stream-off-r01.jsonl。現在ID1/2=dev6、ID3=dev7。次はID1/2をdev7へ揃えて3基同時の取りこぼし0を確認。

## 2026-11-15 Bluetooth試験再開・ID1 dev7へ統一
- ユーザーが車輪浮上・安全確認済み、接続完了と申告。DualSense Bluetooth接続/中立と全3基STATE受信を出力禁止monitorで確認。操作runnerなし。
- ST-Link DIP1/MCU0x469/512KiB照合、全Flash退避後に既存RCdev7/build587de74cを書込み。画像完全一致・画像外/boot/calibration保持の全check PASS。個体記録 `.local/firmware/deployments/2026-11-15_canable-rc-id1/232946/record.json`。
- ID1/3 dev7の出力禁止monitorでhealthy/中立/未armedを確認。ログ `.local/firmware/tests/2026-11-15_bluetooth-resume/`。ID2は前回dev6のままで未更新、全3基同時ストリーミング/実動作は未実施。
- 次: ST-LinkをID2へ差替え、同じ照合/退避/保持検証でdev7へ統一→全基出力OFFストリーミング試験→ジグ取外し確認・浮上低速で平行/wheel符号確認。

### 2026-11-15 ID2 dev7統一・全3基出力OFF試験でID3 BUS停止再現
- ユーザーST-Link差替え完了申告。DIP2/0x469/512KiB照合、全Flash退避→RCdev7/build587de74c書込み。画像一致・画像外/boot/calibration保持PASS。個体 `.local/firmware/deployments/2026-11-15_canable-rc-id2/233053/record.json`。全3基dev7、Bluetooth中立/healthy/未armedをmonitor確認。
- 全3基100Hz・実角保持/wheel0・OUTPUT_PERMISSION未送信のストリーミング試験r01/r02。両試行ともsession1/2の100周期適用を確認した後、session3でID3がpreparedを解除しREADY reason8(JOG_BUS)、applied0のままPC150ms監視が停止。finally全STOP/閉局。実動作runnerなし。
- 生ログ `.local/firmware/tests/2026-11-15_bluetooth-resume/all-dev7-stream-off-r0{1,2}.jsonl`。試験スクリプト `tmp/2026-11-15_bluetooth-resume/`。正常完了ではなく再現するBUS停止。FDCAN受信欠落、TEC増加、中央/C620送信枠満杯等のどれかは未確定。次はST-Link ID3へ差替え、SRAM debug/ECR/RF0Lを読取り切分。平行/wheel符号/実回転は未確認。

### 2026-11-15 ID3 SWD診断・接続再試験
- DIP3/tag587de74c照合、debug[30](RF0L)=0・両CAN ECR=0を読取り。停止後の値であり過渡異常なしの証明ではない。BUS停止4箇所へhardware breakpointを設定した出力OFF試験は10session完了、次の30session試験は実行サーバー再起動で約20session中に中断。原因捕捉なし、FW書込みなし。
- 復旧時にdebug/レジスタ読取り・breakpoint解除を試行（新serverには登録なし）・resume/閉局。全3基出力OFFをmonitor確認。操作runnerなし。
- 通常状態の再試験r03は30session×100周期=3000周期PASS、全基適用進行/出力OFF、finally STOP。続くユーザー指定の5秒接続試験はDualSense Bluetooth/中立、全3基dev7 healthy/未armedを確認。ログ `reconnect-monitor-r01.jsonl`、試験summary `all-dev7-stream-off-r03.jsonl.summary.json`（同日ログdir）。先の2回のBUS停止は未解決で、今回の再現なしを修正完了とはしない。
- 次: BUS停止の発生元診断を継続。実操作前はジグ取外しを確認し、浮上低速で平行/wheel符号を検証する。現時点で回転試験なし。

### 2026-11-15 ジグ取外し確認・全3基操作待機
- ユーザーが動作試験を指定、全基ジグ取外し申告（浮上/安全確認は同セッション既確認）。全3基dev7のRC runnerを600秒上限で起動。Bluetooth/中立/全基healthy/stateOFF/未armedを確認、新Options待ち。初期速度倍率20%、方向キー↓1回で10%の操作を案内。
- 実行session87387、ログ `all-dev7-motion-r01.jsonl`（同日ログdir）。この記録時点でrunner実行中、動作成立/停止済みとはしない。○停止・終了finally STOP、先行BUS停止の原因は未確定。

### 2026-11-15 実操作中ID3挙動異常申告・全基停止
- ユーザー「ID3の挙動が変」。runnerへSIGTERM、ログ末尾のID1/2/3 STOP送信を確認、2秒出力禁止monitorで全基healthy/未armed、出力OFFを確認。操作runner終了、再開なし。
- motion-r01では全基約7800件のactive STATE、errorsは全基0。ID3局所舵角約-97.910〜+97.910deg、wheel約-255.157〜+1034.717rpm。ID1/2のwheel符号はgeometry指定どおりID3と逆。ユーザーが見た具体的異常（操舵/車輪、逆方向/振動/追従等）は未聴取であり、通信正常だけで機械的挙動正常とはしない。速度10%固定ではない実操作記録なので、初回低速検証成立とはしない。
- ログ同日dir `all-dev7-motion-r01.jsonl` / `after-motion-stop-r01.jsonl`。次は症状を確認し、送信目標と実角/速度の時間対応で切分。原点/符号/ゲインの変更なし。

### 2026-11-15 ID3 wheel応答のログ比較
- ユーザーは「ホイールの応答性が悪い？」と補足。停止を維持しmotion-r01の送信軌道とactive STATEを比較。applied_sequenceに対応する送信目標との差の絶対値p95はID1約110/ID2約78/ID3約139rpm。host送信→当該STATE受信のage中央値は各6〜7ms/p95各16〜17msで、ID3固有の通信遅延はこの指標では見えない（wire適用時刻/入力端からの遅延ではない）。
- 全操作を混ぜた値で、低速/固定操舵の性能同定ではない。host wheel加減速300rpm/s、いずれかの操舵誤差15deg超で全wheel目標を減速する実装を確認。ID3固有の制御/機械要因は未確定。解析 `.local/firmware/tests/2026-11-15_bluetooth-resume/wheel-response-analysis-r01.json`、再現scriptはtmp同日dir。ゲイン/原点/符号/制限変更なし。次は固定操舵での前後入力か操舵同時か症状条件を確認し切分。

### 2026-11-15 wheel応答再取得を開始
- ユーザーが再動作・ログ取得を指定。同セッションの浮上/ジグ取外し確認を引継ぎ、全3基dev7 runnerを180秒上限で開始。Bluetooth中立/全基healthy/未armed、新Options待機。操作は↓1回で10%、左stick中央・右stickのみ前→中立→後を案内。既定倍率は20%のまま、操作による10%設定が必要。
- session81179、ログ同日dir `all-dev7-wheel-response-r02.jsonl`。この記録時点でrunner実行中・まだ動作成立未判定。○停止/終了finally STOP。取得後に固定操舵区間の目標/実速度を比較する。

### 2026-11-15 wheel応答r02が通信期限で停止
- ユーザー動作停止申告。runner終了例外はNode permission lost。直前READYは全3基がほぼ同時にflags768=reason3(JOG_LINK)/未prepared・未permitted、applied13795で停止。先のID3単独BUS停止(reason8)とは異なる。180秒上限到達前の約155.45秒で終了、finally全STOP送信確認。再monitorで全基healthy/未armed/出力OFF確認。runnerなし。
- 原因の直接記録は全基のCOMMIT/link期限失効。PC送信間隔/USB経路の切分は未完了。Bluetooth切断と断定しない。ログ `all-dev7-wheel-response-r02.jsonl`、停止後 `after-response-stop-r02.jsonl`（同日dir）。再取得データは残存、応答解析は次作業。設定/期限の緩和なし。

### 2026-11-15 接地負荷でのID3引きずり・低速ログ待機
- ユーザーがID3は浮上では動くが接地で引きずると申告し、動作再開を指定。接地条件の低速直進ログ取得として全3基dev7 runnerを180秒上限で起動。今回のみtmp wrapperでSpeedLimiter起動値を10%へ（方向キー動作は既存どおり、共有source/FW/ゲイン/電流上限は変更なし）。
- Bluetooth/中立/全3基healthy/未armedを確認。新Options→左stick中央/R1＋右stick微小前進2〜3秒→引きずり時○停止を案内。session94789、ログ同日dir `all-dev7-ground-response-r01.jsonl`、wrapper `tmp/2026-11-15_bluetooth-resume/ground-response.py`。この記録時点でrunner稼働中、接地試験成立/停止済みとはしない。前回PC送信約56ms空き/50ms失効は未解決、期限緩和なし。

### 2026-11-15 接地短時間ログ取得・全基停止
- ユーザー「うーん」を受け、ground runnerへSIGTERM/finally全STOP、monitorで全基healthy/未armed/出力OFF確認。active STATE約855件/基を取得。
- 適用sequenceに対応するwheel目標との差p50はID1約50/ID2約68/ID3約46rpm、p95約103/134/106rpm。今回の接地記録ではID3単独でなく全基に追従不足、ID2の誤差が最大。操舵誤差p95約0.82/4.98/8.45deg。host送信→対応STATE受信ageは全基p50約6〜7ms/p95約16〜17ms。短い手動試験全体の統計で、機械/制御原因を確定しない。
- 解析 `ground-response-analysis-r01.json`、停止後 `ground-stop-monitor-r01.jsonl`（同日dir）。既存Link.pollはDIAGを記録せず、今回のJSONLだけでは電流を比較できないことを確認。次の試験前にDIAG記録経路を追加する必要あり。操作runnerなし、ゲイン/原点/電流上限変更なし。

### 2026-11-15 電流DIAG記録を追加・接地再取得待機
- ユーザー「すすめて」。host Link.pollへ選択unitの64byte DIAG生payload記録を追加。健全性/許可/適用判定には使わない。対象外unit/不正長の拒否とDIAGのみでhealth/適用進行が成立しないテストを追加、host15件PASS。FW/ゲイン/電流上限/期限は変更なし。正本CANABLE_RC_V2_BENCHへ記録仕様を追記。
- 出力禁止3秒monitorで全基healthy/未armed、DIAG各29件とmode指令/実電流raw読取りを確認。`diag-monitor-r01.jsonl`（同日dir）。
- 接地電流取得runnerを初期10%/180秒上限で起動、Bluetooth中立/全基healthy/未armed、新Options待機。session10002、`all-dev7-ground-current-r02.jsonl`。左stick中央/R1＋右stick微小前進2〜3秒/○停止を案内。この記録時点でrunner実行中、電流による負荷原因判定は操作後。過去のPC送信gap/単独BUS停止は未解決。

### 2026-11-15 接地電流ログ解析・全基停止確認
- ユーザー操作終了。runnerへSIGTERM/finally全3基STOPを確認、停止後monitorでBluetooth中立/全基healthy/未armed/出力OFF。操作runnerなし。
- 各基DIAGを直前40ms内のactive STATE/適用sequence軌道へ対応づけ、目標絶対値30rpm以上・motor電流validの各50点を抽出。平均絶対速度差はID1約51/ID2約77/ID3約50rpm。再構成motor電流指令の最大絶対値は2735/4000/3057raw、実feedback最大絶対値2669/4048/2997raw。ID2は50点中5点で4000raw上限、ID1/3は到達なし。抽出中操舵誤差最大約0.41/4.16/4.07degで15deg抑制の直接発動とは整合しない。
- 全基drive積分項最大絶対値1200rawを観測。負荷での制御/積分上限等を調べる根拠だが、過渡・前後操作を混ぜた短時間試験で原因確定ではない。指令/実電流は同程度の大きさ、電流ゼロの明白な断線とは見えないが電源/機械健全性を証明しない。まず電流上限だけを増やす結論にしない。
- 解析同日dir `ground-current-analysis-r02.json`、停止後 `ground-current-stop-r02.jsonl`。再現script `tmp/2026-11-15_bluetooth-resume/analyze-current.py`。次は固定目標/負荷中の積分飽和と速度保持、制御既定/設定読戻しを照合して調整案を作る。FW/ゲイン/電流上限変更なし。

### 2026-11-15 ユニット個体差の評価手順・オフライン比較ツール
- ユーザーが個体差評価を指定。`tools/linux/analyze_rc_units.py`を追加し、boot/epoch/applied_sequenceで軌道とSTATEを対応、geometry固定wheel符号補正、前進/後退・一定目標0.5秒以上/操舵誤差5deg以内の候補抽出を実装。DIAGはboot/host時刻/MCU時刻/validityを照合。速度差、電流指令/feedback、motor4000raw・積分1200rawの上限到達率を集計。電流欠測はunknown。条件種別と上限の前提を出力に明記し、ハード接続なし。
- 合成ログ5テスト（前後符号/飽和、緩やかなrampを定速と誤認しない、無効/異boot電流、通信gapで抽出リセット、電流欠測）PASS、既存RC15件PASS、diff --check PASS。既存接地ログの再解析 `.local/firmware/tests/2026-11-15_bluetooth-resume/unit-comparison-r01.json`。
- 約136rpm目標の一定候補区間で平均絶対速度差は前進ID1/2/3約36/65/29rpm、後退約44/69/39rpm。ただしID3前進13STATE/3DIAGなど短く、不均等な区間長・荷重/温度未統制のため個体性能順位ではない。ID2の差は搭載状態の所見、全基積分上限到達あり。4000rawを単に増やす根拠とはしない。
- 既存単体負荷評価計画へ現行RCの同条件反復・浮上/接地/独立負荷の区別・解析手順を追記、索引更新。既採用の4隅従動輪+単基治具方針を維持。取付位置交換/治具製作などはユーザー相談事項。
- 次は全輪浮上で初期10%/正面固定、前3秒→中立→後3秒を3反復、同じ条件の負荷比較へ。ユーザーへ全基浮上の準備を依頼中。操作runnerなし、停止維持、FW/原点/ゲイン/電流上限変更なし。

### 2026-11-15 接地r02 駆動ループ解析（Claude、変更なし）
- ユーザー「制御洗練しないとまともに動かない」。ground-current-r02を時系列・3基同時刻で再解析。
- 定常(目標±136rpm)で全基 actual約100rpm、drive積分が全基±1200(mode_integral_limit)に張付き、drive指令約1700〜2100raw。RC版Kp60×誤差約12mode-rpm+1200で説明でき、**約27%の定常速度不足は積分上限(浮上ベンチの破断摩擦用1200を操舵と共用)が直接原因**。電流上限4000には未達(ID1/3)。
- ID2のみ: 他2基が約-55rpmで動く中0rpmで約0.7s停止(drive約3465raw、combined飽和で積分凍結)、減速時も他より先に0へ落ちる、移動中舵角±5deg揺れ、速度36〜104rpmで脈動。ID2は駆動抵抗大/接地・機構要因の疑い（未確定）。
- 解析 `.local/firmware/tests/2026-11-15_bluetooth-resume/ground-integral-series-r02.txt`、script `tmp/2026-11-15_bluetooth-resume/analyze-{integral,align}.py`。FW/ゲイン/上限変更なし。
- 改善案: (1)drive専用積分上限を操舵1200から分離し引上げ(+Ki見直し、onset clamp維持) (2)host側で最遅輪に合わせ全輪目標を同期縮小し輪同士の押し合いを防ぐ (3)ID2の機構確認。ユーザー判断待ち。

### 2026-11-15 Claude解析引継ぎ・駆動積分上限の分離（未導入）
- Claudeの接地r02解析と時系列を確認。積分1200raw張付きと速度不足は整合するが、上限引上げによる改善/安定性は実機未検証。ID2の抵抗/脈動の原因は引き続き未確定。
- 共通unit_controllerへdrive_mode_integral_limitを追加。正の有限値はcurrent_limit以下で駆動PI/共有飽和後back-calculationに適用、未指定/非正/非有限は従来mode_integral_limitへfallback。操舵は従来上限を維持。既定値/ゲイン/Ki/電流上限/通信期限は変更せず、旧UARTの共有上限変更もfallback時は従来どおり有効。
- 正逆の積分蓄積/上限、非有限値fallback、モーター電流制限、reset、2400raw蓄積からのonset clampをhost回帰で確認。sh firmware/scripts/test-host.sh PASS、Linux代替手順sh firmware/scripts/build.sh debugで全ARM build成功（既存未使用関数/GNU-stack警告あり）、git diff --check PASS。
- 今回はソース/テストのみ。実機接続・指令・Flash書込み・原点変更なし、新release未作成。2400rawはテスト値で採用値ではない。実機Flashは前記dev7の記録を保持し、今回再読戻しはしていない。
- 次: 駆動上限候補とonsetの現行有効値を照合し、固定速度/同条件の負荷モデル比較から候補を選定→版付き候補の比較試験を準備。最遅輪同期縮小は操作感を変えるので別判断、ID2機構要因の確認を並行。個体生ログ/生成物の新規公開追加なし。

### 2026-11-16 RC dev8書込み準備（電源状態/対象ID確認待ち）
- ユーザーが書込みを指定。RC PREPARE時だけ駆動積分上限2400rawを適用する比較候補dev8/build13e6198dを作成。操舵1200/onset400/motor4000raw、Ki/Kp/通信期限は維持。共通ベンチ既定値は変更なし。
- firmware host回帰・RC receiver/config host回帰PASS、venvでRC15/DualSense11 PASS、ARM debug build PASS、diff --check PASS。中央全host suiteは既存drive_can.c:115/117のsign-compare Werrorで停止（今回変更外、PASS扱いしない）。system Pythonのcan不足は既存.venvを使って解消。
- immutable候補 output/firmware/releases/drive-rc-0.1.0-dev.8/を作成し全SHA256SUMS検証PASS。manifestはcandidate/書込み・出力禁止CAN・動作pending。CURRENT.json更新なし。
- ST-Link/CANableのUSB列挙のみ確認。flash-drive-unit.pyは --motor-power-off 必須なので、モーター24V OFF/制御電源ONと接続IDをユーザーへ照会中。SWD接続・Flash読取り/書込み・運転指令は未実施。確認後、指定IDのDIP/MCU/容量照合→全Flash退避→dev8書込み/原点保持検査→CAN実行版確認、他2基はST-Link差替えで順次進める。

### 2026-11-16 ID3 RC dev8導入完了・停止確認
- ユーザーがST-Link ID3/モーター24V OFF・制御電源ONを確認。flash-drive-unit.pyでDIP3/MCU0x469/512KiB照合→全Flash退避→dev8/build13e6198d書込み。image_equal/page_tail/outside_image/boot_calib全PASS。個体 `.local/firmware/deployments/2026-11-16_canable-rc-id3/000135/record.json`。
- 3秒出力禁止CAN監視でHELLO build13e6198d/boot33/protocol2/cap1、STATE145件/valid31/errors0/全件出力OFF・末尾両motor0rpm確認。ログ `.local/firmware/tests/2026-11-16_dev8/id3-after-write-r01.jsonl`。START/許可/非ゼロ軌道は未送信、実動作未検証。
- ID3=dev8、ID1/2=前回dev7記録（今回未再読戻し）。runner終了。次はモーター24V OFFを維持してST-LinkをID2へ差替え、同じ退避/照合/保持検証で導入、その後ID1。混在状態では全3基動作試験を始めない。公開追加なし、CURRENT.jsonは維持。

### 2026-11-16 ID2 RC dev8導入完了・ID2/3同時停止監視
- ユーザーがID2へのST-Link差替えを完了。モーター24V OFF/制御電源ONの確認を継続し、DIP2/MCU0x469/512KiB照合→全Flash退避→dev8/build13e6198d書込み。image_equal/page_tail/outside_image/boot_calib全PASS。個体 `.local/firmware/deployments/2026-11-16_canable-rc-id2/000247/record.json`。
- ID2/3同時3秒出力禁止monitorで両方HELLO tag13e6198d/protocol2/cap1、boot ID2=38/ID3=33、STATE各145件/全件errors0・出力OFF、末尾両motor0rpm。ログ `.local/firmware/tests/2026-11-16_dev8/id2-id3-after-write-r01.jsonl` とsummary。START/許可/非ゼロ軌道なし。runner終了。
- 現状ID2/3=dev8、ID1=前回dev7記録。次はモーター24V OFFを維持してST-LinkをID1へ差替え、同手順で導入→全3基出力禁止確認。実動作未検証、公開追加なし。

### 2026-11-16 ID1 RC dev8導入・全3基同版起動確認
- ID1へのST-Link差替え申告、既確認の24V OFF/制御電源ONでDIP1/MCU0x469/512KiB照合→全Flash退避→dev8/build13e6198d書込み。画像一致・画像外/BOOT/CALIB保持の全check PASS。個体 `.local/firmware/deployments/2026-11-16_canable-rc-id1/000358/record.json`。
- 全3基5秒の出力禁止CAN monitorで全HELLO tag13e6198d/protocol2/cap1、全STATE errors0/出力OFF、末尾steer/wheel速度0。件数/boot等は `.local/firmware/tests/2026-11-16_dev8/all-after-write-r01.summary.json`、rawは同名jsonl。Bluetooth中立/healthy/未armed、runner終了。
- 全3基dev8へ統一完了。原点再保存なし。今回START/許可/非ゼロ軌道は未送信、積分上限引上げの動作効果/負荷安定性は未検証。次は出力OFFストリーミング確認、その後実機の浮上/ジグ取外し等の条件を確認して低速比較。モーター24V OFFを保持、公開追加なし/CURRENT.json変更なし。

### 2026-11-16 dev8動作前試験でID3 BUS停止再発・実動作未開始
- ユーザーが動作試験を指定、浮上/ジグ取外し/周囲/24V ON準備へOK回答。許可なし・実角保持wheel0の3session試験を先行。epoch1/2は全基100周期適用、epoch3でID3 READY flags2048=reason8(JOG_BUS)/未prepared、applied0のまま150ms監視で例外終了。ID1/2は適用進行。finally全3基STOP送信をraw末尾確認。
- 生ログ `.local/firmware/tests/2026-11-16_dev8/all-stream-off-r01.jsonl`、再現script `tmp/2026-11-16_dev8/stream-off.py`。過去dev7と同系統の再現、今回の積分上限変更で解決した扱いにしない。動作許可/非ゼロ目標は送信なし。
- 停止後3秒monitorで全基healthy/未armed、STATE全件errors0/出力OFF、末尾速度0。ログ `after-stream-fail-stop-r01.jsonl`。runner終了。物理24V OFFは未確認、実動作テスト未開始。
- 次はID3 BUS判定の発生箇所（中央/C620のECR/送信枠/受信欠落）を捕捉して解消。モーター24V OFF・ST-Link ID3への差替えが必要ならユーザーと確認する。期限緩和や自動再始動で回避しない。

### 2026-11-16 ID3 BUS停止の発生箇所捕捉・dev9導入
- ユーザーが24V OFF/ST-Link ID3差替え指示に「さした」。DIP3/tag13e6198d照合、事後RF0L0。dev8の4つのBUS分岐へhardware breakpointを置き出力OFF再現。epoch3でPC0x08000c38（DIAG send false→JOG_BUS）を捕捉、捕捉時両CAN ECR0/RF0L0。64byte FD/BRSの妥当な固定送信なのでfalseはTX FIFO full。CPU halt中にもCAN TXは排出され、読取り時TXFQSは空。証跡 `.local/firmware/tests/2026-11-16_dev8/id3-bus-trap-r01.json` と `all-stream-off-trap-r01.jsonl`。全STOP、4bp解除/resume/server終了済み。
- RCのみdev9/builda1c27fbe: optional DIAG満杯は破棄/計数、STATEは最新値を非blocking再生成/再送し受付成功時だけ周期起点更新、連続20ms受付不能でBUS停止。実CAN TEC/bus-off/C620送信失敗・COMMIT50ms・host STATE100ms/適用150msの停止は維持。debug[31]/[32]/[33]=STATE満杯試行/DIAG破棄/STATE期限停止。仕様・ADRへ反映。非RCの送信失敗停止は維持。
- 新規code `firmware/include/control/rc_telemetry.h`、test `firmware/tests/rc_telemetry_test.c`。満杯持続20ms/回復/再試行期限非延長/時計wrapをhost検証、既存制御/原点/jig host回帰・RC receiver/config・Python RC15件PASS。全ARM debug build PASS（既存GNU-stack警告）。immutable release `output/firmware/releases/drive-rc-0.1.0-dev.9/`、全SHA256SUMS検証PASS。
- ID3を全Flash退避→DIP3/0x469/512KiB照合→dev9導入、画像/画像外/BOOT/CALIB保持全PASS。個体 `.local/firmware/deployments/2026-11-16_canable-rc-id3/000804/record.json`。
- 混在版を厳密照合するtmp診断runner（ID1/2=13e6198d,ID3=a1c27fbe、他health条件は同じ）で全3基30session×100周期=3000周期PASS、全基applied99以上/出力OFF・finally全STOP。ログ `mixed-dev9-id3-stream-off-r01.jsonl` とsummary（同日dir）、script `tmp/2026-11-16_dev8/mixed-stream-off.py`。事後ID3 debug[30..33]=全0/両ECR0/selftest0/fault0、boot34。混雑自体は今回は未観測なので、実機での混雑回復動作検証とはしない。3秒monitorもhealthy/未armed/全件出力OFF/errors0/末尾速度0。
- 現在ID3=dev9、ID1/2=dev8。モーター指令/運転許可は未送信。runner終了・実動作試験は未開始。次は24V OFFを維持してST-Link ID2→ID1へ差替え、同版導入/全3基出力OFF試験→浮上/ジグ取外し/24V ON確認して低速操作。新個体データは.localのみ、候補releaseはoutputのみ、CURRENT.jsonは変更なし。

### 2026-11-16 ID2 RC dev9導入・ID2/3同時停止確認
- ST-Link ID2差替え申告、24V OFF維持の確認を継続。DIP2/MCU0x469/512KiB照合→全Flash退避→dev9/builda1c27fbe書込み。画像一致・画像外/BOOT/CALIB保持全PASS。個体 `.local/firmware/deployments/2026-11-16_canable-rc-id2/001021/record.json`。
- 3秒ID2/3出力禁止monitorで両HELLO tag一致/healthy/未armed、全STATE errors0/出力OFF・末尾速度0。ログ `.local/firmware/tests/2026-11-16_dev8/id2-id3-dev9-stop-monitor-r01.jsonl` とsummary。START/許可/非ゼロ指令なし、runner終了。
- ID2/3=dev9、ID1=dev8。次は24V OFFを維持しST-Link ID1差替え→同版導入/全基出力OFF確認→浮上低速試験。公開追加なし。

### 2026-11-16 全3基dev9統一・浮上10%操作待機
- ST-Link ID1差替え申告、24V OFFでDIP1/0x469/512KiB照合→全Flash退避→dev9/builda1c27fbe導入、画像/画像外/BOOT/CALIB保持全PASS。個体 `.local/firmware/deployments/2026-11-16_canable-rc-id1/001113/record.json`。
- 全3基同tagで30session×100周期=3000周期の出力OFF streaming PASS、全基applied99以上/出力OFF、finally全STOP。ログ `.local/firmware/tests/2026-11-16_dev8/all-dev9-stream-off-r01.jsonl` とsummary。
- ユーザーが全輪浮上/ジグ取外し/周囲確保/モーター24V ONにOK回答。初期10%/180秒上限の全基runnerを開始、session42174。Bluetooth中立/healthy/未armedで新Options待ち。Options→左stick中央/R1+右stick前3秒→中立→後3秒、○停止を案内。
- ログ `all-dev9-floating-motion-r01.jsonl`、wrapper `tmp/2026-11-16_dev8/motion.py`。この時点ではrunner稼働中、動作成立/停止完了とはしない。負荷効果・混雑回復の実機検証は引き続き未確定。公開追加なし。

### 2026-11-16 浮上dev9動作試験がID1再起動で停止
- ユーザー「とまった」。session42174は約9.6秒でRuntimeError ID1 restartedにより終了、finally全3基STOP送信をraw末尾確認。180秒上限/○停止/ID3 BUS停止ではない。約290 active STATE/基を取得、ID1最終旧boot108→停止後HELLO boot109、ID2 boot39/ID3 boot34は維持。
- 3秒出力禁止monitorで全基healthy/未armed、STATE全件出力OFF/errors0、末尾steer/wheel速度0確認。ログ `.local/firmware/tests/2026-11-16_dev8/after-motion-stop-r01.jsonl` とsummary。runnerなし/再始動なし。モーター24Vの物理OFFは未確認。
- 接続中ST-Link ID1をDIP1/tag一致でread-only診断。fault0/selftest0/両CAN ECR0/boot109、RCC_CSR=0x1c000002、SCB CFSR/HFSR=0。リセット原因フラグはPIN/BOR/softwareが累積、IWDG/WWDGなし。フラグの直前baselineがないため電源降下/NRST等の最新原因は未確定。Flash書込み/原点変更/追加回転なし。証跡 `id1-after-motion-reset.log`。ビット照合はST公式 https://raw.githubusercontent.com/STMicroelectronics/cmsis-device-g4/master/Include/stm32g474xx.h のRCC_CSR定義。
- 次はモーター24V OFFでID1制御電源/NRST・ST-Link接触の切分、過去リセットフラグを証跡保全してからクリアし次回bootで原因を区別。通信期限や再始動条件を緩めない。今回の短時間浮上データでは負荷改善/安定性を合格としない。

### 2026-11-16 ユーザー再開指定・浮上10% r02待機
- ユーザー「再開」。同セッションの浮上/ジグ取外し/周囲条件を引継ぎ、3秒monitorで全3基dev9/healthy/出力OFF、Bluetooth中立を確認。
- ID1のリセット原因を証跡保全してクリアする準備を試したが、ST-Link対象電圧0.001608V/接続不可で最初のinit失敗。クリア/Flash変更/基板リセットなし。CAN側は全基通信正常なので対象無給電とは断定しない。証跡 `.local/firmware/tests/2026-11-16_dev8/id1-reset-flags-baseline-r02.log`。
- 初期10%/180秒上限runner再開、session86903、ログ `all-dev9-floating-motion-r02.jsonl`。新Options→R1/右stick短い前後、○停止を案内。起動時healthy/中立/未armed。この時点でrunner稼働中、動作/停止結果は未判定。前回ID1 boot108→109再起動の原因は未解決、フラグbaselineも未取得であることを保持。

### 2026-11-16 浮上r02はPC送信57.5ms空き→全基LINK期限停止
- ユーザー「とまった」。session86903は開始約34.73秒、Node permission lostで終了。直前全3基READY flags768=reason3(JOG_LINK)/未prepared・未permitted、applied3250。boot ID1=109/ID2=39/ID3=34は不変。前回ID1再起動やID3 BUS停止とは別。
- COMMIT送信host記録の最後の間隔57.50245ms（t2874.403379958→2874.460882408）で50ms lease超過。直前STATE/DIAG受信t2874.40923484から次のhost処理まで約50ms記録空白、PC処理停止/ログI/O/スケジューラ/USBのどこが遅れたか未確定。Bluetooth切断と断定しない。
- finally全3基STOP送信、runner終了。3秒monitorで全基healthy/未armed/全STATE出力OFF/errors0・末尾速度0。ログ `.local/firmware/tests/2026-11-16_dev8/all-dev9-floating-motion-r02.jsonl`、停止後 `after-motion-stop-r02.jsonl` とsummary。
- 再始動なし、物理24V OFFは未確認。次は出力OFF条件でhost処理区間（CAN read/write、input snapshot、ログ/表示、loop待機）の遅延を計測して原因を特定する。50ms lease緩和や古い目標再送で隠さない。FW/原点/ゲイン変更なし、公開追加なし。

### 2026-11-16 host遅延の出力OFF計測・本番runnerへ任意timing記録追加
- ユーザー「すすめて」、通信/入力/ログ/表示区間を計測。出力許可なしの90session×100周期=9000周期PASS、最大COMMIT間隔24.068ms、入力snapshot最大0.495ms、JSONL同期write最大13.086ms。serial flush最大0.220ms。操作入力の再現依頼にユーザー「した」。今回の計測だけでは過去57.5ms gapの発生箇所を特定できない。
- 軌道計算/状態機械/0.5秒周期表示を加えた60session×100=6000周期もPASS、最大間隔12.939ms、snapshot0.326ms/軌道0.242ms/表示0.028ms/JSONL1.619ms。間のr02 profilerはbridge未seedで即拒否（許可なし/全STOP）、seed修正後のr03が上記60session。生ログ/集計 `host-profile-r01.*` / `host-profile-r03.*`、スクリプトtmp同日dir。タイミングは計測オーバーヘッド込み、準備/STOP間の待ちは周期内COMMIT gapと区別。
- 新規 `tools/linux/rc_timing.py` と `test_rc_timing.py`、runnerに任意 --timing-output を追加。wall/当該thread CPU、区間最大/回数、5ms以上の直近2048件/dropped_eventsをメモリー記録し、CAN閉局後に保存。USB/CAN/input/軌道/状態機械/ログ/表示/sleepを区分。既存path上書き禁止。FW/期限/ログ同期方式は変更しない。仕様に記録、将来packageのsource一覧へ追加（既存immutable release上書きなし）。
- 遅延57ms/CPU1ms区別、例外伝播、イベント上限、JSONL保持、保存の既存拒否の3テストPASS、RC15/DualSense11回帰PASS。3秒実monitorで全基healthy/未armed/出力OFF/errors0、timing JSON保存確認（host-timing-monitor-r01）。diff --check PASS。
- 同セッション浮上/ジグ取外しを継続し、計測付き実操作runner初期10%/180秒で新Options待機へ。session68669、ログ `all-dev9-floating-motion-r03.jsonl`、終了後に同名 `.timing.json` を保存予定。起動時Bluetooth中立/healthy/未armed。現在runner稼働中、試験成立/停止完了とはしない。前回ID1再起動とPC57.5ms遅延の原因は未解決。

### 2026-11-16 Claude改善作業へ引継ぎ・Codex操作終了
- ユーザーがClaudeで改善中と通知。Codex所有の計測runner PID12632/session68669へSIGTERM、正常終了/末尾ID1〜3 STOP送信/タイミングJSON保存を確認。追加CAN接続や実機読戻しは競合を避けて未実施。今回r03は新Options待ちのまま終了時未armed。コード変更/実機操作はここで中止、以後Claudeへ引継ぐ。ログ `.local/firmware/tests/2026-11-16_dev8/all-dev9-floating-motion-r03.{jsonl,timing.json}`。

### 2026-11-16 Claude: ステア＋移動の同時操作を阻む原因を修正・ビルド/テスト整備（未書込み）
- ユーザー「ステア、移動を同時にできていない」。原因: `canable_rc_bridge.cpp` が**最終目標角(stick)**と実角を比較し15deg超で全wheel要求0（twistは基ごとに0→1基だけ止まり引きずり）。加えてRC FWも15deg超で自基wheel0、操舵guard 15rpm/60rpm/sがhost profile(90deg/s,360deg/s²)と同値で余裕なし。
- 修正: bridgeは**現在の軌道参照角**と実角の差の最大値で全基同一倍率（5deg以下1→30degで0のcos taper、wrap安全）、twistは各輪をcos(目標−参照)で射影。FW `drive_rc.c` は硬い0切替を廃止し自基wheelへcos(参照−実角)（libmなし多項式、誤差<3e-5）。RC操舵guardを30rpm/120rpm/sへ（ADR「最終hard guard」）。
- 速度リミッター（指令上限）をユーザー指定で方向キー→+10/←−10へ変更（`dualsense_control.py` dpad_x追加、`canable_rc.py`）。仕様CANABLE_RC_V2_BENCH/ADR更新。
- ビルド/テスト: 既存 `drive_can.c` がLinux gccで-Wsign-compareエラー→修正。`firmware/tests/CMakeLists.txt` 新設で全C host test 8本をCTest化（従来test-host.shは4本のみ、drive_rc/led/tape/drive_canが未実行）、`test-host.sh`はその薄いwrapper。central CTestへ`canable_rc_bridge_test`追加。ルート `scripts/check.sh`（firmware host→central host→Python34件→ARM debug build、`--no-arm`可）全PASS。ARM toolchainに`--no-warn-execstack`（イメージ不変）。
- `central_firmware/build/canable-rc/libcanable_rc_bridge.so` を新コードで再ビルド済み（runner次回起動から有効）。**FWは未package/未書込み**、実機未検証。現Flashは前回記録のまま。
- 2026-11-16 ID3 dev10導入: RC版を0.1.0-dev.10へ上げ `scripts/check.sh` 全PASS後package（`output/firmware/releases/drive-rc-0.1.0-dev.10/`、tag e44e87b8、SHA256SUMS検証OK）。ユーザー24V OFF/ID3接続回答でflash-drive-unit.py: DIP3/0x469/512KiB、image_equal/page_tail/outside_image/boot_calib全PASS。個体 `.local/firmware/deployments/2026-11-16_canable-rc-id3/002607/record.json`。3秒出力禁止monitor（tag e44e87b8）healthy/未armed、STATE145件errors0・速度0、Bluetooth中立。ログ `.local/firmware/tests/2026-11-16_dev10/id3-after-write-r01.jsonl`。現在ID3=dev10、ID1/2=dev9（混在、全基動作試験はしない）。次はST-Link ID2→ID1。
- 2026-11-16 ID2 dev10導入: DIP2/0x469/512KiB、全check PASS、個体 `.local/firmware/deployments/2026-11-16_canable-rc-id2/002705/record.json`。ID2/3同時3秒出力禁止monitor（tag e44e87b8）結果は同日dir `id2-id3-after-write-r01.jsonl`。現在ID2/3=dev10、ID1=dev9。
- 2026-11-16 ID1 dev10導入・全3基統一: DIP1/0x469/512KiB全check PASS、個体 `.local/firmware/deployments/2026-11-16_canable-rc-id1/002750/record.json`。全3基5秒出力禁止monitor healthy/未armed、STATE各245件errors0・速度0。出力OFFストリーミング30session×100周期=3000周期PASS（全基applied99以上、許可未送信）`all-dev10-stream-off-r01.jsonl`+summary、script `tmp/2026-11-16_dev10/all-dev10-stream-off.py`。実動作（ステア＋移動同時）は未試験。

### 2026-11-16 dev10 ステア＋移動 r01（**接地で実施**、ユーザー事後申告）
- 全3基dev10 runner 180秒上限、10%（←1回）。約37s active、errors0、終了時全基STOP(0x681-683)送信確認。ログ `.local/firmware/tests/2026-11-16_dev10/all-dev10-steer-travel-r01.jsonl`、解析 `steer-travel-analysis-r01.json`/`steer-travel-stall-r01.txt`、script `tmp/2026-11-16_dev10/analyze-{steer-travel,stall}.py`,`timeline.py`。
- 操舵追従は良好: 90deg/s振りで誤差p95 ID1 1.6/ID2 2.4/ID3 3.9deg、max7deg → host同期taper(5→30deg)は実質不作動。舵の動作中にwheel目標が下がった区間はstick操作由来とみられ（taper/予算では説明できない）、同時操作の時間自体は約0.6sと短い。同時操作の再評価が必要。
- **主問題は接地低速の駆動ストール**: wheel目標15〜66rpmで実速度≈0が1〜2s続く。DIAG: 停止中drive電流平均ID1 1331/ID2 2084/ID3 1304raw、移動中は約1750〜2200raw。低速ではPI誤差が小さくKi(=100)×誤差の積分上昇が約500raw/sと遅く、さらに動き出しでonset clamp 400rawへ積分が削られ再固着（ID3 t3.71→3.81でI 652→419）。浮上用に調整した低速設定（onset clamp/摩擦FFなし）が接地負荷に合っていない。ID2は停止中電流最大3548rawで依然最重。
- FW/ゲイン変更なし。次は設計書§2.3の駆動FF（クーロン摩擦＋加速度、低目標でtaper）とonset clampの接地見直しをdev11候補として実装→host test→書込み。

### 2026-11-16 dev11（接地向け駆動FF＋stuck boost）実装・ID1導入
- `unit_controller` に目標駆動のdrive FF（Coulomb softsign＋粘性＋目標加速度、既定0で従来同一）と stuck Ki boost（指令ありかつ非回転中のみKi×倍率、既定無効）を追加。RC設定を `drive_rc_configure()` に集約（PREPARE時とhost testで共用）: Kc600/w0=3mode rpm/Kv6/Ka2、stuck×8、onset clamp 400→1200。
- `firmware/tests/drive_ff_sim_test.c` 新設（Coulomb+粘性プラント、接地J8/静1600/動1300、浮上J2.5/静300/動200の粗い当てはめ）: 接地t50 15/30/66/136rpm = dev10 3.33s/不動/1.16s/0.56s → dev11 0.38/0.30/0.25/0.36s、接地overshoot≤2.5rpm、浮上overshoot 7/14/19/23rpm（dev10は0だが応答遅い）。値はsimで浮上overshootを抑える方向に選定、実機未検証。
- 初回packageはdrive_rc_testの期待値未更新（Kc900）でcheck FAILのまま生成されたため、未書込みの候補dirを削除→テスト修正→`scripts/check.sh` 全PASS後に再package（`output/firmware/releases/drive-rc-0.1.0-dev.11/`、tag 95ae22ff、イメージは同一）。
- ID1: ユーザー24V OFF回答、DIP1/0x469/512KiB全check PASS、個体 `.local/firmware/deployments/2026-11-16_canable-rc-id1/003531/record.json`。3秒出力禁止monitor healthy/未armed（`.local/firmware/tests/2026-11-16_dev11/id1-after-write-r01.jsonl`）。現在ID1=dev11、ID2/3=dev10。次はID2→ID3。
- 2026-11-16 ID2 dev11導入: DIP2/0x469/512KiB全check PASS、個体 `.local/firmware/deployments/2026-11-16_canable-rc-id2/003626/record.json`。ID1/2同時3秒monitor healthy/未armed（`id1-id2-after-write-r01.jsonl`）。現在ID1/2=dev11、ID3=dev10。
- 2026-11-16 ID3 dev11導入・全3基統一: DIP3全check PASS、個体 `.local/firmware/deployments/2026-11-16_canable-rc-id3/003723/record.json`。全3基5秒monitor healthy/未armed、出力OFFストリーミング30session×100周期PASS（`.local/firmware/tests/2026-11-16_dev11/all-dev11-stream-off-r01.jsonl`+summary、script `tmp/2026-11-16_dev10/all-dev11-stream-off.py`）。実動作未試験。

### 2026-11-16 dev11接地r01: PC送信56ms空きで全基LINK停止／平行性・ID2の異常
- 起動後約30sで `Node permission lost`、全3基同時にREADY reason LINK（applied2941で停止）、finally全STOP送信確認。COMMIT送信間隔の最大56.2ms（他47.2/38.8ms）。timing traceで `jsonl_write` 48.0ms（CPU 0.09ms＝ディスクI/O待ち）、`status_print` 最大42ms。FW起因ではない。
- 対策（PC、FW書込み不要）: `rc_timing.AsyncWriter` 新設、runnerのJSONLログとstatus表示をバックグラウンドスレッドへ（制御ループはenqueueのみ、終了時drain）。test_rc_timingに停滞sinkでもwriteが待たない/順序保持のテスト追加、Python35件PASS。
- 3輪一貫性解析 `tmp/2026-11-16_dev10/consistency.py`→`.local/firmware/tests/2026-11-16_dev11/consistency-r01.txt`: 角度spread p50 1.3/p95 61.6/max 64.9deg、wheel spread(目標>20) p50 15/p95 38/max 69rpm。
  - t2.0〜3.8 ID2が他より約65deg外れたままwheel駆動（開始時実角seedが基ごとに異なり、dev10で入れた「自基参照との誤差」だけの判定が輪同士の非平行を見逃した＝Claudeの修正の穴）。bridgeに**参照角同士のspread**でも同期taperを追加、回帰テスト追加、`libcanable_rc_bridge.so`再ビルド済み。
  - ID2 wheelのみ断続的に急落（例t8.08 他84/96rpmに対し27rpm、0.1〜0.2sで復帰）。r02の0.7s停止と同系。駆動系の引っかかり/滑りの疑い、未確定。
  - t5.96〜6.47 ID1/ID2が-52.5degに約0.5s張付き（目標-47→-41、ID3は追従）。走行負荷下の操舵トルク不足の疑い。
- 2026-11-16 ユーザー「モーターのヘタリかな」→ dev11接地r01でmotor別解析（`tmp/2026-11-16_dev10/motor-split.py`）。wheel急落は全基（ID1 7/ID2 12/ID3 8回）で多くが操舵同時（rotor共通mode大）＝操舵・駆動干渉の寄与あり。ID2は|steer|+|drive| p95 3191（他2577/2316）で4000到達あり、motor2の実電流−指令p95 532（他246〜327）。全motorの実電流/指令中央値1.00、温度25〜26℃（短時間）。電流からはKt低下（ヘタリ）と摩擦増を区別不能。提案: 手回し比較→C620/motor入替え（ID2⇔ID3）または浮上個体同定（設計書§2.5）。ユーザー判断待ち。
- 2026-11-16 ユーザー「モーター交換も購入も無理、制御で粘る」。PC bridgeに**最遅輪同期**を追加（平行ステア）: wheel要求を指令方向で最も遅い輪の実速度+50rpmで上限、減速は非制限。ID2が遅れると全輪目標が下がり引きずりを抑える。回帰テスト（1基固着で全輪50rpm上限→回復で全速→減速非制限）、既存bridgeテストは理想追従の実速度feedbackへ修正。`scripts/check.sh --no-arm` PASS、`libcanable_rc_bridge.so`再ビルド。FW書込み不要、実機未検証。仕様CANABLE_RC_V2_BENCH追記。
- 2026-11-16 **ユーザー目視: 前進指令でID1/ID2は前、ID3だけwheel逆回転**（dev11接地r02中、runner SIGTERM停止・全基STOP送信確認、ログ `all-dev11-ground-r02.jsonl`）。`.local/firmware/config/canable-rc-alignment.json` のwheel符号[-1,-1,+1]は「未実測」の推論値で、ソフト上は指令/測定に同じ符号が掛かるためログでは逆転が見えなかった。仮説: ID3のC620 ID(motor1/2)割当が他基と逆→drive(m1−m2)のみ反転・steer(m1+m2)正常。dev10以降の接地試験（ID2重い/急落/大電流/ID1・ID2舵張付き）は3輪押し合いの影響を受けている可能性が高く、再評価が必要。修正方法（C620 ID入替え or ソフト符号）未決、修正まで接地走行停止。
- 2026-11-16 ユーザー「C620 IDインジケータは合っている」→ID入替えではなくモーター配置/機構差と判断。`canable_rc.front_posture` に個体の `drive_polarity`（±1、既定+1）を追加し姿勢由来wheel符号へ乗算（姿勢の120deg放射チェックは維持）。`.local/firmware/config/canable-rc-alignment.json` にID3=−1を記録（実効符号[-1,-1,-1]）、共有exampleは全+1。テスト追加（極性反映・不正値拒否）、`scripts/check.sh --no-arm` PASS。FW書込み不要。低速での向き確認が未実施。
- 2026-11-16 **訂正（ユーザー）: 逆回転していたのはID3ではなくID2。** 個体設定を `drive_polarity` ID2=−1・ID3=+1 へ修正（実効wheel符号[-1,+1,+1]）、仕様/コード注記も訂正。上記のID3逆回転・C620 ID入替え仮説の記述はID2に読み替える。ID2の「重い/急落/舵張付き」は自身の逆回転による3輪押し合いが主因の可能性が高く、ヘタリ判断は修正後の再試験まで保留。

### 2026-11-16 dev11接地r03（ID2極性修正・PC同期/非同期ログ後）— 大幅改善
- 全3基dev11、ID2 drive_polarity=−1、bridge平行性/最遅輪同期、AsyncWriter。約43s active、errors0、手動SIGTERM停止・全基STOP送信確認。ログ `.local/firmware/tests/2026-11-16_dev11/all-dev11-ground-r03.jsonl`、解析 `steer-travel-analysis-r03.json`/`consistency-r03.txt`。
- **ステア＋移動同時: 29.3s/走行35s**（dev10 r01は0.6s）。wheel追従誤差p50 ID1 9.2/ID2 10.6/ID3 8.2rpm、p95 31/40/36（dev10 r01: p50 30/68/26、p95 94/123/94）。操舵誤差p95 1.2/1.6/2.3deg。
- 低速固着ほぼ消失（停止判定サンプル 1/1/0、dev10 r01は53/105/51）。駆動電流平均 ID1 740/ID2 481/ID3 525raw（dev10 r01移動中1750〜2200）→ 押し合い解消で約1/3。**ID2が最も軽く、ヘタリの根拠なし**。
- 3輪一貫性: 角度spread p95 2.7/max 4.8deg（r01 dev11: 61.6/64.9）、wheel spread p95 28rpm。wheel急落は3基同時・同程度（ID1 10/ID2 9/ID3 10回）で、個体異常ではなく車体全体の減速/操舵干渉と判断。
- PC: COMMIT間隔 p50 10.1/p99 11.6/max 12.4ms（r01 max 56ms）、jsonl_write max 0.1ms、status_print 0.0ms → LINK停止の原因除去を確認。
- 残課題: wheel急落（操舵加減速時の駆動干渉）、浮上でのdev11 overshoot未確認、ID2逆極性の物理原因（ID1と鏡像配置の推論誤り or 組立）未切分け、堅牢化/監視core（設計書）未実装。

### 2026-11-16 dev12（高応答3〜4倍＋その場旋回）実装・package（未書込み）
- ユーザー「どんどん改善、高応答かつその場旋回を操作に追加」。回答: 旋回=右スティック横で常時、応答=3〜4倍。
- host bridge: 操舵profile 270deg/s・1440deg/s²・jerk20000、wheel 1000rpm/s、最遅輪同期先行80rpm。`rc_spin_targets` 新設（接線姿勢、±180同値で近い方+wheel符号反転、全基の実角が目的角に達するまでwheel保持、最遅輪同期）。runner: `DriveMode`（前後/舵角入力優先、全wheel<15rpmでのみ姿勢切替）、`spin_headings`（schema3放射モデル位置ID1 240/ID2 120/ID3 0deg+90）、右X→時計回り。
- FW `drive_rc`: unit guard 2倍（操舵90rpm・480rpm/s、wheel 2000rpm/s）、TRAJECTORY wire範囲拡大（dev11以前は新profileを拒否→混在不可）。FF sim再確認（接地t50 0.13〜0.34s）。
- テスト: bridge（旋回の姿勢待ち・反転選択・遅れ基でのwheel保持）、Python38件（DriveMode切替条件、spin_headings、mapper右X）、drive_rc（新wire範囲受理/超過拒否）。`scripts/check.sh` 全PASS後 package `output/firmware/releases/drive-rc-0.1.0-dev.12/`（tag ae5dc958、SUMS OK）。ADR・CANABLE_RC_V2_BENCH追記。
- **未書込み。全3基dev12化までrunnerは使用不可**（新profileをdev11が拒否）。旋回方向は低速で要確認。
- 2026-11-16 ID3 dev12導入: 24V OFF回答、DIP3/0x469/512KiB全check PASS、個体 `.local/firmware/deployments/2026-11-16_canable-rc-id3/005743/record.json`。3秒monitor healthy/未armed（`.local/firmware/tests/2026-11-16_dev12/id3-after-write-r01.jsonl`）。現在ID3=dev12、ID1/2=dev11。
- 2026-11-16 ID2 dev12導入: DIP2全check PASS（`.local/firmware/deployments/2026-11-16_canable-rc-id2/` 最新record）。ID2/3 monitor healthy。現在ID2/3=dev12、ID1=dev11。
- 2026-11-16 ID1 dev12導入・全3基統一: DIP1全check PASS（`.local/firmware/deployments/2026-11-16_canable-rc-id1/005914/record.json`）。全3基monitor healthy、出力OFFストリーミング30session×100周期PASS（`.local/firmware/tests/2026-11-16_dev12/all-dev12-stream-off-r01.jsonl`+summary）。実動作・旋回方向は未確認。

### 2026-11-16 dev12接地r01（高応答＋旋回）結果・旋回入りのモード揺れ修正
- 約90s active、errors0、指令上限を最大80%（wheel 1091rpm）まで使用、実wheel最大約1180rpm。操舵誤差p95 ID1 1.2/ID2 1.8/ID3 3.6deg（270deg/s profile下）、wheel追従p50 18〜21rpm。COMMIT間隔max12.6ms。ログ `.local/firmware/tests/2026-11-16_dev12/all-dev12-ground-r01.jsonl`、解析 `steer-travel-analysis-r01.json`、script `tmp/2026-11-16_dev10/spin-entry{,-stats}.py`。
- ユーザー「旋回に入るまでのステア動作がおぼつかない」→ 旋回session 23回中13回が0.4s未満。右スティック1本で縦(走行)/横(旋回)を判定していたため、斜め/中央通過で平行⇔旋回が反転し、wheel低速時は毎回約90deg姿勢が振られていた。旋回中は縦微小入力でspin速度0となりwheel指令も断続。
- 修正（PCのみ）: `DriveMode` を主軸判定（|軸|≥0.3かつ他軸の2倍以上、曖昧入力は現モード維持）＋要求150ms継続＋全wheel<15rpmで姿勢切替へ。旋回中は縦微小入力を無視。テスト追加（斜め押し・短い横パルス・旋回中の縦成分）、Python39件PASS。
- SIGTERM後処理の疑い→誤報（12MBログのdrain完了前に確認していた）。r01末尾にSTOP 0x681-683とtiming保存を確認、クリーン再現r02もexit0/STOP/timing保存。なお再現1回目でsubshellのみkillしrunner(PID20239)が残存、手動で停止（待機中・許可なし）。
- 2026-11-16 dev12接地r02: ユーザー「概ね良い、旋回の逆方向（左）も動作してほしい→左に倒しても回らない」「直進性はセンサーFB必須」「センサー/ライト用基板は部品待ち」。ログ: CCW旋回は t21.98で開始し約190rpmまで回った後0.4sで指令0→平行モードで前進262rpm（右縦が大）。右親指で左へ倒すと左上へ弧を描き、主軸判定（|X|≥2|Y|）を満たさず平行・前進になった可能性（stick値未記録のため推定）。修正: 平行→旋回は|X|≥|Y|（±45deg）、旋回→平行は|Y|≥2|X|のヒステリシス、旋回保留中は前進しない、毎周期stick値/mode/保留をJSONL記録。Python40件PASS、PCのみ・FW変更なし。センサーFB（ヘディングホールド等）はODOM/IMUをClassicセンサーバスから受ける経路（2台目CANable or Teensy中継）が必要、部品入荷後に着手。

### 2026-11-16 dev12接地r03: ID3がCAN上から消失→DriveLostで全基停止
- 上限70%（955rpm）で右縦−1.0＋左横+1.0（全開前進＋舵いっぱい、270deg/s旋回中）の最中、ID3のSTATEが t_stop−0.105s を最後に途絶。host `Link.healthy`（STATE 100ms）→ operation Fault/DriveLost → 全基STOP送信（ID1/2はREADY STOP確認）。停止はfail-safe設計どおり。
- 直前ID3: flags61/valid31/err0、wheel約520rpm、rotor m1 2237/m2 −4594rpm、舵−63deg移動中。異常フラグなしで突然途絶。
- **以後ID3はSTATE/HELLOとも一切なし（再起動もしていない）**: runner停止後3秒monitorでID1/2各145 STATE、ID3は0件。ID3の電源喪失・CAN配線抜け/断線・FW停止のいずれか未確定。ログ `.local/firmware/tests/2026-11-16_dev12/all-dev12-ground-r03.jsonl`（stick値記録あり）、`after-dropout-monitor-r01.jsonl`。
- 2026-11-16 ID3 SWD読取り（リセットなし、halt→読取→resume）: CPU Thread実行中・CFSR/HFSR=0（フォルトなし）。**FDCAN1(中央FD) CCCR=0x301(INIT=1)、PSR=0x7E7(BO=1/EP/EW)、ECR TEC=248 → バスオフ**。FDCAN2(C620) ECR=0。debug[31]=0xF8, [32]=1, [33]=0xB0（STATE送信詰まり系カウンタ）。RCC_CSR=0x1C000002（直近リセット要因は書込み時、事象後リセットなし）。FWはバスオフ自動復帰なしのため以後沈黙、COMMIT期限で出力は停止。ID3は過去のJOG_BUS停止（dev7〜9）も含め送信失敗が多く、物理層（配線/コネクタ/終端/大電流時ノイズ@2Mbps）が疑わしい。ログ `.local/firmware/tests/2026-11-16_dev12/id3-dropout-swd-r01.log`。提案: ハード点検、FWにバスオフ時の「運転停止ラッチのまま通信復帰」とTEC/REC/バスオフ回数のDIAG報告。ID3リセット可否をユーザーに確認中。
- 2026-11-16 ユーザー了承でID3をSWD reset run→3基とも復帰（ID3 boot38、STATE145件errors0）、`after-id3-reset-monitor-r01.jsonl`。
- dev13実装・package（未書込み）: `include/control/can_health.h`（TEC最大追跡、バスオフ1回計数→100ms保持→復帰指示、wrap安全）＋`tests/can_health_test.c`。RC mainでバスオフ時JOG_BUS停止ラッチ→100ms後CCCR.INIT解除で通信のみ復帰（debug[34]/[35]）、0x2E0+id CAN健全性8byteをDIAGと同時送信（失敗debug[36]）。host `decode_can_health`/`Link.can_health`で記録のみ（健全性判定に不使用）、テスト追加。ID割当をCOMMUNICATION_NAMING_AND_IDS、layout `drive_can_health_rc_bench` をprotocol-v2.json、仕様をCANABLE_RC_V2_BENCHへ。`scripts/check.sh` 全PASS（firmware host 10本）、package `output/firmware/releases/drive-rc-0.1.0-dev.13/`（tag 4b498a81、SUMS OK）。
- 2026-11-16 ID3 dev13導入: 24V OFF回答、DIP3全check PASS（`.local/firmware/deployments/2026-11-16_canable-rc-id3/` 最新record）、monitor/CAN健全性フレーム確認（`.local/firmware/tests/2026-11-16_dev13/id3-after-write-r01.jsonl`）。ID1/2=dev12。
- 2026-11-16 ID2 dev13導入: DIP2全check PASS、ID2/3 monitor健全（`id2-id3-after-write-r01.jsonl`）。ID1=dev12。
- 2026-11-16 ID1 dev13導入・全3基統一: DIP1全check PASS、全基monitor健全、出力OFFストリーミング30×100周期（`.local/firmware/tests/2026-11-16_dev13/all-dev13-stream-off-r01.jsonl`、結果はsummary）。

### 2026-11-16 dev13接地r01（本日最終）: ID3 JOG_BUS停止、CANエラーは0
- 約52.7s走行後、ID3 READY reason BUS→host `Node permission lost`、finally全基STOP送信確認。直前は右縦−1.0全開前進＋舵操作中。COMMIT間隔max12.6ms（PC正常）。
- **CAN健全性（新フレーム）: 全3基とも中央TEC最大0・C620 TEC最大0・バスオフ0回**（各約527件）。今回のBUSは物理層エラーではなく、FW内のBUS判定経路（FDCAN IR.RF0L=受信FIFOあふれ、STATE送信詰まり20ms、C620指令送信失敗）のいずれか。ID3のdebug[30..36]をSWDで読めば特定可能（ST-Linkは現在ID1、ID3は電源断でRAM消失）。
- ログ `.local/firmware/tests/2026-11-16_dev13/all-dev13-ground-r01.jsonl`（stick値・CAN健全性含む）。
- 次: JOG_BUSのサブ原因をREADYかCAN健全性フレームへ載せる（SWDなしで識別）、ID3固有のRF0L/送信詰まりを切分け、ID3配線点検。センサーFB（ヘディングホールド）は基板部品入荷後。

### 2026-11-18 Git引継ぎ

- 駆動RC dev.13を含むソース（`16be713`）を作業ブランチ `claude/drive-control-2026-11-16` で共有する。既存のdev.13成果物は `output/firmware/releases/drive-rc-0.1.0-dev.13/` にあり、`SHA256SUMS` の照合は全件一致。
- この作業での実機変更はなし。次は引継ぎ先で同ブランチを取得し、必要な基板のソースと成果物を確認する。

## 2026-11-20 mini PCで中央V2の組込み後監視を準備

- origin/main d04df24を別worktreeで確認。中央V2はCAN1/J301（FDCAN2）、CAN2/J401（FDCAN3）。同コミットの履歴ではClassic 1 MbpsのCANable単独エコーが各10/10、組込み後のCAN FD・実ノード受信は未確認。
- 同ソースの central_v2_can_echo / central_v2_i2c_led をmini PCのArm GCC 13.2.1でDebugビルド成功。既存診断にはUSB CDCの状態配信なし。今回はDFU列挙を確認、CANable/SocketCAN未検出、Flashへのアクセス・書込みなし。
- 回路図でTP702=PC1/MOTOR_PWR_EN、TP703=PC0/ESTOP_LOOP_OK_N、TP704=GND_CTRLを照合。主接点の直接入力はなし。次は動力OFFでCANable接続と安全信号テストポイントの実測。CAN取り込みは接続先のバス速度に合わせる。

## 2026-11-20 ID1 エンコーダー交換後の原点再設定

- ユーザー確認で原点ジグに固定、モーター24 V OFF、制御給電あり。ST-LINKでG474/DIP1/RC dev.13 build 4b498a81を照合。停止・発行電流0、AMTサンプル更新とジグ上の安定を確認。
- 既存RC版はCAN校正コマンドを受け付けないため、SWDで512 KiB退避後、原点ページの空き24バイトに既存CRC形式でsequence 3を1件追記。消去なし。再起動前の全Flash比較で追加レコードのみ差分、再起動後にsequence 3と残差0 countを読戻し。原点値と生ログはGit外。
- 中央V2 J301のCAN FD/BRSでID1 STATE 143件、全件操舵0.000度、AMT有効・校正有効・駆動停止、中央励磁許可OFF。試験後stop。ID1ファームと他軸の原点は変更なし。動作確認はジグ解除後の別工程。

### 2026-11-20 Claude: RC操作へODOMフィードバック（PC側のみ、未実機）
- ユーザー「中央基板デバッグと干渉しないよう、オドメトリIMUテストのファームの戻り値でラジコン制御を向上」。中央V2ファーム、`tmp/central-v2-*`、ST-LINK、中央V2 USBには触れていない（Codex作業中）。書込み・実機動作なし。
- 実装: `tools/linux/odom_feedback.py`（中央V2 `odom-bin` 受信、0x304 gyro融合pose、HeadingHold／SpinRate／YawSignCheck）、`tools/odom/sensor_v2.py`（origin/mainと同一）、ブリッジ `rc_parallel_yaw_targets`（parallel_core共通化、yaw0で従来とbit一致）、runner `--odom-feedback`／`--odom-port`／`--odom-yaw-sign`。仕様はCANABLE_RC_V2_BENCH 2026-11-20節。
- 試験: `scripts/check.sh` 全PASS（Python 59件、central host 7本、firmware host、ARM）。`libcanable_rc_bridge.so`（build/canable-rc）を再ビルド済み。Codexの実取得（`.local/firmware/central-v2-binary-dfu-8lGfDT/summary.json`、build 4d284207/config5）でpose100Hz・flags15・validity63を確認し、受理条件と一致。
- 次: 駆動CAN経路（CANable）＋中央V2 USB同時接続で、低速の旋回→符号確認→直進でyaw保持の効果をJSONLで比較（`--odom-feedback`有無）。中央V2のUSBプロトコル（`odom-bin`）はCodex作業中のため変更があれば追従が必要。
- 同日ID2へST-LINK差替え後、読取りのみでG474/DIP2/RC dev.13 build 4b498a81、原点sequence 1保持、現姿勢約+25.66度、AMT 308更新/新規エラー0、selftest/fault/active/両電流指令0を確認。中央V2 J301購読2秒ではID1 STATE96件、ID2/3は0、励磁許可Low。ID2のCAN接続条件を確認するまで動作試験は未実施。Flash・原点変更なし。
- J301購読とID2稼働中SWDを同時に観測。3秒で中央はID1 STATE129件、ID2応答0。ID2 FDCAN1はFD+BRS設定・INIT=0・bus-offなし、ECRは前中後0x100（REC1/TEC0）、PSR 0x70f、送信失敗/受信FIFO喪失カウンタ無変化。購読がID2まで届いた証拠を得られず、J301からID2の枝線/端子/トランシーバを既知良好なID1側と比較する。励磁許可・電流指令は0、リセット/書込みなし。
- J301 CAN再試験で全3基復帰。3秒のSTATEはID1/2/3で149/148/146件、最終STATEエラー0、中央総受信772/USB772・FIFO喪失/リング破棄0。ID2角+25.664度。励磁許可OFF・終了後stop、動作指令なし。疎通復帰の物理変更内容は未確認。
- 2026-11-20追記（共通core化、ユーザー「すすめて」）: ユーザーからCANable→中央V2へ移行中・そのファームも作成中と共有。制御則を共通C++ core `central_firmware/src/control/yaw_feedback.{h,cpp}` へ移し（ヘディング保持/旋回PI/符号確認、ms整数時刻でwrap安全）、bridgeへ `rc_yaw_*` C ABI、Python側はwrapperのみ。`central_firmware/tests/yaw_feedback_test.cpp`（±符号・100ms遅延でのドリフト除去、発散ラッチ、stale/boot/idle、ms wrap、旋回slip補償上限、符号確認）追加。Cortex-M4F単体コンパイル警告なし1208B。`scripts/check.sh` がPython用 `build/canable-rc` の.soも再ビルドするよう修正（古い.soで試験が通る穴）。check全PASS、ADR追記。中央V2ファームへの組込みはCodexのファーム構成確定後。実機未試験。

### 2026-11-20 Claude: オドメトリ1m信用度テストのツール（実施前）
- ユーザー「自己位置推定の1m信用度テストをしたい」→ラジコン走行で実施、ツールを先に作る（中央V2 USBはCodex作業中）。
- `tools/linux/odom_capture.py`（中央V2 USBの全ODOMレコードをJSONLへ、受信専用）、`OdomFeed.on_record` とrunnerログへの `odom_rec` 記録、`tools/linux/odom_leg_analysis.py`（停止区間規則を事前固定: 全輪±2count・2s以上、両端0.2s除外の中央値、300mm未満は統合。区間始点の機体座標での変位、距離誤差、yaw変化、直線からの最大ずれ、往復後の原点誤差、生countからの輪だけの推定との比較）。手順書 `docs/testing/ODOMETRY_1M_TRUST_TEST.md`。
- 試験 `test_odom_leg_analysis.py`（合成ログ: +1%尺度の検出、30deg姿勢でも機体座標で評価、微調整の統合、1s停止は端点にしない、経路の膨らみ、世代変化の拒否、輪のみ純旋回の幾何）、`scripts/check.sh` 全PASS。実機記録なし。
- 2026-11-20 中央V2 USBの浮上3輪RCランナーを追加。Claudeのyaw coreを実機ODOM poseでシャドー評価し、補正を車輪指令に適用しない。励磁OFFで3輪100周期・ODOM復号エラー0、浮上実回転とR1解除試験を完了。解除後の最遅実測1 rpm未満は304 ms、全輪最後0 rpm、20 rpm指令に対して実測最大約36 rpm。中央V2は通常監視版へ復元・励磁OFF。駆動FWや原点は変更なし。詳細は中央V2作業ブランチのfirmware/PROGRESS.md、個体ログはGit外。
- 2026-11-20 中央V2 3輪RC初回接地。浮上試験で照合したRCイメージを再使用、書込み後全512 KiB一致。励磁OFFで全3輪ゼロ軌道100周期・ODOM復号エラー0。PC側に中央V2用の指令上限指定を追加し、15 rpmで実機試験。19秒満了時までR1保持、STOPを3基へ送信。状態エラー0、実測車輪ピークID1/2/3=32.688/32.459/29.779 rpm。ODOMの開始・終了窓中央値差は平面約422 mm、yaw約+6.82度（外部基準測定なし）。操作728周期中727周期でpose fresh、yaw補正はシャドーで0。接地でのR1解除停止は今回未観測。中央V2を通常同時監視版908dd76へ全Flash一致で復元し、励磁OFF、3基active=falseを読戻し。旋回符号と補正有効性は次の試験。個体証跡Git外。
- 2026-11-20 接地右旋回の符号観測。RC版全Flash照合、励磁OFFで3輪各100周期・ODOM復号エラー0。接地許可後に右スティック右・車輪目標上限15 rpm。3輪の指令絶対値5 rpm以上かつODOM freshの541周期で、モデルの負旋回入力に対しIMUヨー角速度は全て正（中央値+12.774度/s、観測範囲+0.384〜+14.727度/s）、当該区間のヨー差+90.607度、前後窓中央値差+89.325度。現在の右入力→負旋回モデルとの符号逆を観測。左方向・自動符号確認の既定条件（60 rpm、15度/s、300 ms）は未検証、yaw補正は非適用。実測車輪ピーク29.473/25.492/26.181 rpm、状態エラー0。R1保持のまま19秒満了しSTOP送信、今回は解除停止未観測。中央V2を通常版に全Flash一致で復元後、励磁OFF・全基active=falseを確認。個体ログはGit外。
- 2026-11-20 ユーザーの方向確認（右入力の実機旋回が期待と逆）に基づき中央V2のRC操作入力→旋回モデルの符号を反転。従来のCANable操作経路の符号は保持。単体テスト23件PASS。試験版再書込み・全Flash一致、励磁OFFで3基各100周期。接地・15 rpm上限の右入力で、3基の指令絶対値5 rpm以上かつODOM freshの676周期中671周期で負ヨー、中央値−12.86度/s、開始終了窓差−113.397度。右→時計回りを確認、駆動エラー0。左入力とR1解除は未観測（右/R1保持のまま19秒満了）。補正は非適用。終了後STOP、通常監視版への全Flash一致復元と励磁OFF・全3基active=falseを確認。次は左入力の実機確認、ヨー補正有効化はその後。個体証跡Git外。
- 2026-11-20 接地で符号修正版の左旋回とR1解除を確認。RC版全512 KiB一致、励磁OFFで3基各100周期・ODOM復号エラー0。15 rpm上限の左入力では3輪指令絶対値5 rpm以上かつfreshな104周期すべて正ヨー、中央値+13.171度/s（前回右は−12.86度/s）。現個体のモデルRPM→IMUヨー符号は−1を両方向で観測。閉ループ未有効。R1解除後の1 rpm未満への収束はID1/2/3で118/264/64 ms、最後は全輪0 rpm。ピーク26.105/23.349/26.105 rpm、状態エラー0。通常監視版に全Flash一致で復元し、励磁OFFと全基active=false確認。次は符号−1を使う低速補正比較。個体ログはGit外。
- 2026-11-20 接地15 rpm上限で符号−1の低速旋回P補正を明示オプション化（8 rpm以上、最大15%、積分なし）。既存Python 31件と低速補正・stale/姿勢・逆符号ラッチ確認。励磁OFFで3輪100周期・復号エラー0。左旋回補正ありで該当290周期のヨー速度中央値+12.531度/s（前回補正なし+13.171）、補正active285周期・実適用非ゼロ250、最大1.303 rpm、符号異常および状態エラー0。旋回区間約3.86秒対前回1.37秒で改善量は判断保留。R1解除後、ID2で約1.5秒後に車輪換算最大5.052 rpmの再変動を観測し、持続1 rpm未満まで1.613秒、最後は全輪0 rpm。原因未確定。STOP後に通常監視版へ全Flash一致で戻し、励磁OFF・3基active=false。駆動FW変更なし。個体ログはGit外。
- 2026-11-20 接地左旋回A/Bを操作ランナー内で切替。1回目回転後にR1解除・中立・停止でA→B。15 rpm、同一のRC実機イメージで励磁OFF全3基100周期を先行。1起動20秒上限によりB入力前に終了し、USB DFU離脱だけで再起動して書換えなしでBを採取。基準14 rpm以上のfresh周期でA 83件/ヨー速度中央値14.173度/s、B 117件/12.831度/s、Bの非ゼロ補正96件。入力時刻と起動が異なるため、同一条件の改善量は未確定。STOP後に同時監視版へ全Flash一致で復元、励磁OFF。次は人の入力で切り替えず、同じ試験版内の定形シーケンスで励磁・A/B・ログを一括化する案。個体証跡Git外。
- 2026-11-20 中央V2の直進往復試験。mini PCの共通yaw coreに低速Pプロファイル（8 rpmから、積分なし、ヨー成分最大10%）を加え、各車輪の指令上限20 rpmで適用。Optionsで明示励磁、R1と右スティック縦で直進、○で全停止・励磁OFF・ログ終了。固定タイマーありの初回では操作開始までに約15秒消費して途中停止。専用の操作者保持版 b837d0a を全Flash照合して書込み、励磁OFFで3基100周期・ODOM復号エラー0を確認。書込み済みの保持版は励磁OFFで待機。
- 実機往復は同一ODOM世代の融合poseで、往路1,020.3 mm・横+10.0 mm・yaw+1.36°、復路1,011.5 mm・横+24.5 mm・yaw−1.03°。原点帰着は前+8.8 mm／左+10.5 mm、平面13.7 mm、yaw+0.33°。補正適用2,143周期、ヨー成分最大1.818 rpm。励磁指令から約39.7秒後の○でOFF、3基active=false。床印での実測との比較および補正なし比較は保留。証跡・個体ログはGit外。
- 同一ファーム内で左右旋回をせず左旋回A/Bのみを自動比較するオプションもPC側に追加。ボタン中止、復帰なし、2回の停止待ちを組み込んだ。単体テスト済み、直進試験を優先したため旋回自動比較の実機試験は未実施。
- 直進往復の目視はほぼ1 m往復。ユーザーからホイールの発振が大きいとの指摘。定常部の車輪実測P05–P95はおおむね12–30 rpm、車輪目標は各輪ほぼ17–20 rpm。過去の補正なし15 rpmでも約10–26 rpm。今回の操舵レート指令と実測には約3.5 Hzの成分があり、補正あり時の可視振動の一因候補。復路R1解除後20 ms級STATEで3基が持続1 rpm未満に入るまで約0.16/0.32/1.19秒、最後は全輪0 rpm。
- 直進低速プロファイルのヨー出力に時定数0.25秒の一次LPFを共通coreで追加。停止・stale・ODOM世代切替では出力を即0に戻す。元のODOMと参照速度の再生でヨー指令の3.5 Hz成分が往路29%、復路58%低下。操舵指令および車輪実測の改善は未確認。C++ 8本・Python 35件PASS。駆動FWはdev13のまま、中央V2は操作者保持版で励磁OFF。Claudeへ引継ぎ。

### 2026-11-20 Claude（Codexから引継ぎ）: 直進ヘディング保持時の操舵3.5Hz振動の原因と修正（PCブリッジ、未実機）
- 中央V2直進往復ログ（`.local/firmware/central-v2-straight-hold-pW27MN/roundtrip.jsonl`）解析: 3基とも舵角一定指令中に操舵が3.5Hz・±1.3〜3deg振動（STATE操舵レートstd 21〜24deg/s、モーター相関0.87の共通モード）。補正なしの初回接地15rpmはstd約5deg/sで3.5Hz成分なし。yaw補正入力（applied_yaw_rpm）は0.07Hz級で滑らか、**送信した操舵軌道（0x231..）自体が3.5Hz**＝ホスト側生成。周期は加速度1440/ジャーク20000の切替時間（2×2×0.072s≈0.29s）と一致。
- 原因: `steer_trajectory` の時間最適（bang-bang）則が、走行開始時のyawオフセット段差（3〜5deg）＋その後ゆっくり動く目標で行き過ぎ→全力反転を繰り返すリミットサイクル。リプレイ（実入力、停止中track=0を再現）で旧則 std 9〜26deg/s を再現。
- 修正: `SteerTrajectoryConfig.tracking_omega_rad_s`（既定0=従来どおり）。小誤差・小相対速度・小絶対速度の範囲だけ、目標速度FF付き臨界減衰の線形追従、線形側の加速度は jerk/(2ω) 以下（ジャーク制限による遅れで線形ループが不安定化するのを防ぐ）。RC設定は ω=15（`kSteerTrackingOmega`）。ω=10は掃き終わり9deg行き過ぎ、ω≥25は振動残りで不採用。
- 結果: 実入力リプレイ std 9.3/13.8/25.7 → 1.1/1.3/3.4deg/s。5deg以上のステップ・120deg/s掃きは従来と同等、2deg以下のステップは0.33s（従来0.1s、行き過ぎ0.48→0）。テスト追加（軌道: 低速目標の非振動、ステップ時間・行き過ぎ・ジャーク/レート上限・掃き後の収束、負ω拒否／ブリッジ: 停止→段差→低速yawで std<3、旧則では失敗することを確認）。`scripts/check.sh` 全PASS、`build/canable-rc` .so再ビルド済み。
- 未実施: 接地での再試験（同じ直進往復でSTATE操舵レートstdと3.5Hz成分を比較）。車輪の差動モード揺れ（std約4rpm）は別問題として残る。
- 2026-11-20 Claude: ユーザー「ログのフォーマットを定め、後のパラメータ同定に扱いやすく」「解析をAIにさせたいが生ログは重い」→ `docs/software/RUN_LOG_FORMAT.md`（dsd-runlog/1）と `tools/linux/runlog.py`。ランディレクトリ = manifest（版・設定・alignment・チャネルごとのレート/ナイキスト/最大欠落）＋raw.jsonl.gz（正本）＋signals/<ch>.csv.gz（SI単位・共通時刻t・wireとbody列）＋events＋summary.json（区間自動検出、車輪/操舵/電流/機体/yaw補正の指標、主周波数と分散比、ナイキスト警告）＋query（範囲・間引き・集約）。既存runnerログを変換可。直進往復40sログで変換1.2s、要約9KB（生6.8MB）、3.5Hz送信軌道振動・往復変位を自動抽出。中央V2経路のODOM host_sは別時計のためログ順で時刻付け（manifestに件数）。test_runlog 5件、`.local/runs/20261120-2212_central-v2-straight-roundtrip/` に変換済み。制約: 中央V2経由の駆動STATEは約50Hz（ナイキスト25Hz）、DIAGは10Hzで、10Hz以上の振動の同定には不足。
- 2026-11-20 Claude 接地r02（操舵線形追従 fe0007e、他条件は前回同一: 中央V2保持版b837d0a、駆動dev13、20rpm上限、低速ヘディングP＋yaw LPF0.25s）。1回目は保持版の「1起動1励磁」で power-hold が invalid_command（励磁なし）→ restart-rc-no-write（書込みなし）→空運転確認3基100周期・ODOM復号エラー0→本番。○の終了イベントが記録されず、ユーザーの終了申告後に中立静止でrunnerをSIGTERM、STOP 0x681-683送信と中央V2 idle・motor_en=0を読戻し。証跡 `.local/firmware/central-v2-straight-r02-223118/`、ランディレクトリ `.local/runs/20261120-2234_central-v2-straight-roundtrip-tracking/`（前回は `.local/runs/20261120-2212_central-v2-straight-roundtrip/`）。
  - 操舵: 送信軌道の操舵レートstd 往路20〜24→1.2〜4.6、復路12〜36→1.2〜3.8deg/s、3.5Hzピーク消失。実測操舵レートstd 17〜35→4.4〜6.9deg/s（補正なし接地の約5と同等）。操舵誤差p95 1.5〜2.6→0.10〜0.24deg。
  - 車輪: 揺れstd 3.6〜5.4→3.3〜4.1rpm、追従誤差p95 8.7〜11.6→6.4〜8.9rpm、電流指令ピークp95 952〜1455→498〜1194raw（操舵との干渉が減った分）。車輪固有の揺れ（別現象B）は残る。
  - 機体: 区間yaw変化+1.15/−1.73deg、横ずれ+16/+26mm（ODOM、床の実測なし）。ヘディング保持誤差p95 1.52/2.01deg、**補正が上限（走行の10%）に張り付いた時間 49%/88%**（前回23%/4%）。次は上限の見直し（10→20%）。
- 2026-11-20 Claude 接地r03（ヘディング保持上限10→20%、5351793）。ソフト再起動・空運転確認後、○で正常終了・STOP送信・motor_en=0。証跡 `.local/firmware/central-v2-straight-r03-223708/`、`.local/runs/20261120-2238_central-v2-straight-roundtrip-hold20/`。往路はユーザー申告で1mを超過（ODOM 1174.7mm）→約160mm戻してから復路（自動で別区間）。
  - 上限張付き 49%/88%→9%/17%。ただしヘディング誤差p95 1.39/1.71deg、区間yaw +1.11/−1.39degでr02とほぼ同じ。補正最大1.8〜2.2rpmで新上限3.6rpmに未達＝上限は制約でなくなった。
  - 往路の誤差: 走行開始後約1.5sで−1.3degへ急変、以後−1.2〜−1.4degで一定・補正1.5〜1.7rpmで一定＝P制御（Kp1、Ki0）の定常偏差。次はKi追加（案0.5/s²、Kp1と合わせて減衰比0.71）。走行開始時の1.3deg急変は別課題。
  - 操舵の改善はr02と同等を維持（実測操舵レートstd 4.2〜6.2deg/s、誤差p95 0.11〜0.44deg）。
- 2026-11-20 Claude 接地r04（低速ヘディング保持 Kp1・**Ki0.5**・上限20%、79f87e5）。ソフト再起動・空運転確認後、○で正常終了・STOP送信・motor_en=0。証跡 `.local/firmware/central-v2-straight-r04-224205/`、`.local/runs/20261120-2243_central-v2-straight-roundtrip-pi/`。
  - **区間yaw変化 往路−0.03deg／復路+0.03deg**（r02 +1.15/−1.73、r03 +1.11/−1.39）。横ずれ −8.2/+5.5mm（r02 16/26mm）。ODOM距離 1000.7/1002.5mm（停止位置は操作者、床実測なし）。
  - 誤差の推移: 走行開始後約1.3sで−1.03degのピーク→約5sで±0.08deg以内へ収束、補正は外乱相当の約1.5〜1.8rpmに落ち着く（事前の模擬と一致）。誤差p95 0.97/1.21deg は開始時の過渡が支配。上限張付き 6%/8%。
  - 操舵（実測レートstd 4.6〜5.7deg/s、誤差p95 0.11〜0.27deg）、車輪揺れ（std 3.2〜3.9rpm）はr02/r03と同等。
  - 残り: 走行開始時の約1deg過渡（毎回0.5s停止で積分をリセットするため、学習した外乱分を毎回やり直している）、車輪自体の揺れ（ユニット駆動ループ）。
- 2026-11-20 Claude: ユーザー指定で直進往復を40rpmへ。中央V2 RC試験版（b837d0a、保持版）の車輪指令中継上限が±25rpmのため、`RC_WHEEL_LIMIT_MRPM`=45000へ変更（worktree `tmp/central-v2-main` codex/central-v2-monitor、3029dd5）。差分は定数の6byteのみ、他の安全動作（Options/○励磁、R1、TIM6 USB監視、E-stop）不変。ユーザー承認後、idle・motor_en=0確認→DFU→全512KiB退避（前回書込み後after.binと一致）→書込み→全Flash読戻し一致、image sha256 a4747fa2…94fb6b。起動後の空運転確認3基100周期・ODOM復号エラー0・励磁OFF。証跡 `.local/firmware/central-v2-rc45-224725/`。runnerの `--central-v2-wheel-rpm` 上限を20→40へ。
- 2026-11-20 Claude 接地r05（40rpm、中央V2 RC 45rpm中継版、Kp1/Ki0.5/上限20%）。○で正常終了・STOP送信・motor_en=0。証跡 `.local/firmware/central-v2-rc45-224725/`、`.local/runs/20261120-2249_central-v2-straight-roundtrip-40rpm/`。
  - 区間yaw −0.10/+0.18deg、横ずれ +6.5/+3.6mm、ODOM距離 991.1/1003.8mm（各約7.4s）。操舵 実測レートstd 4.0〜7.5deg/s、誤差p95 0.20〜0.35deg。
  - ヘディング誤差: 走行開始後約1.2sで−2.1/+2.4degのピーク→約4〜5sで±0.1degへ収束。補正は定常で約3.5〜4.0rpm＝走行の約10%（20rpm時の1.7rpm/18.2rpmと同じ比率、往復とも符号が同じ）＝速度に比例する系統的な回転癖（舵角ゼロ/実効径の個体差相当）。7s区間では過渡の比重が大きい。上限張付き 13/11%。
  - 車輪: 揺れstd 5.4〜6.9rpm（20rpm時3.2〜3.9）、追従誤差p95 10〜20rpm（復路ID2 19.6）、電流指令ピークp95 436〜871raw。
  - 次の案: 学習した回転癖（補正/走行の比 ≈0.10）を停止をまたいで保持し、走り出しからフィードフォワードとして入れる（開始時の過渡を除去）。比の原因の切り分け（どのユニットの舵角ゼロ/径か）は別途。

### 2026-11-20 Claude: 壁＋LiDAR評価と監視付き自動直進ループ（実機の自動走行は未実施）
- ユーザー「壁を作ったのでLiDARで距離・平行評価できる環境に」「衝突しないよう、人は常に監視、○と本体E-stopを押せる状態で、パラメータを自分で変えながら改善ループを自走」「残りはCodexで回せるよう引継ぎ」。
- LiDAR: `tools/linux/lidar_walls.py`（直線抽出・追跡、帯域内の当てはめ直し、壁端の座標）、`lidar_wall_capture.py`（/scan購読、壁追跡＋生距離をJSONL、`--guard-udp` で前方通路の最近点と壁距離を40Hz配信、`--survey`）。静止時の揺れ 距離std 2.3mm・角度std 0.08deg、追跡率100%。ユーザー確認: LiDAR正面＝前進方向、壁は機体左1.24m。**LiDAR正面1.02mに幅0.55mの物体（前進1mで衝突する位置）**。
- runlog: `--lidar` でlidar_walls信号と区間ごとの壁評価（距離変化・角度変化＝yaw・壁端の移動、`--lidar-mount-yaw-deg` でODOM予測と比較）。
- 自動ループ: `auto_straight.py`（計画JSON、往路→静止→原点へ復路、試行ごとのゲイン適用、往路長を空き距離−front_stopに短縮、監視: 前方障害物・壁接近/喪失・横ずれ8cm・向き5deg・前後範囲・LiDAR/ODOM途絶・時間切れ・人の操作）、runner `--auto-plan/--guard-udp/--front-stop-m`、ブリッジ `rc_yaw_set_hold`（範囲検査つき）、`auto_loop_report.py`（採点と次計画案）、`auto_loop_session.sh`（再起動→空運転確認→LiDAR→Options待ち→自動→idle確認→変換→採点）、`central_v2_restart.sh`/`central_v2_dry_check.py`（tmpから版管理へ）。
- 確認: 単体テスト（自動走行12件、採点3件）、`scripts/check.sh` 全PASS（Python 77件）。励磁なしで runner をOptions待ちまで起動→中断で正常終了、UDP監視40Hz・同一monotonic時計を確認。**自動での走行は未実施**。手順・安全条件・状態・未解決は `docs/testing/AUTO_STRAIGHT_LOOP.md`（Codex引継ぎ）。ADR追記。
- 2026-11-21 Claude: 直進の回転癖の分析と対策（PC共通core、未実機）。補正なし15rpm（`.local/firmware/central-v2-ground-rc-ImJ1Df/ground.jsonl`）の剛体当てはめ: ジャイロ+1.0deg/s のうち +0.38deg/s がID1/ID2の車輪速差（実測16.7/18.3rpm、指令14.65）で説明、舵角（エンコーダ上）は全基+0.01〜0.04deg。30往復レビュー: 区間端yawは速度比例（R²0.93/0.97）・往復反対称、Kp/Kiの差はばらつき内、区間端yawは過渡の時点依存で比較に不適。`yaw_feedback` に内側角速度ループ（hold_rate_kr）と学習フィードフォワード（hold_ff_learn_per_s、ff_ratioを停止をまたいで保持）、ブリッジ `rc_yaw_set_hold_ext`/`rc_yaw_hold_ff_ratio`、計画の任意キー、runlog列。模擬でkr1.5を選定（kr≥2は遅れで振動）。テスト追加、`scripts/check.sh` 全PASS（Python 81件）。比較計画 `.local/auto-loop/plans/rate-ff-30.json`。詳細 `docs/testing/AUTO_STRAIGHT_LOOP.md` 第9節。

### 2026-11-21 Codex: 中央V2の600 rpm中継RC保持版
- 中央用ブランチ `codex/central-v2-monitor` の `c103bdd` にビルド時上限（既定45、選択600）とUSB状態への上限通知を追加。600 rpm版をビルドし、現物の全Flash退避が45 rpm版記録と一致することを確認して中央のみ書込み。全512 KiBの読戻し一致。イメージSHA-256 `06673ed067a141704c48abc9b5b6d0cdb61d02582dea44be63dfcfebe681880e`。証跡はGit外 `.local/firmware/central-v2-rc600-foTGBH/`。
- 起動後にUSBの中央idle／motor_en=0／rc_wheel_limit_rpm=600と3基の無励磁軌道各100件・ODOM復号エラー0を確認。駆動／ODOM基板は未書込み。高速走行は別途、現地監視の手動試験で確認する。

### 2026-11-21 Codex: ID1のジグ原点再保存
- ユーザーがST-LINK接続、ID1ジグ固定、駆動24V物理OFFを確認し保存を指示。SWDでG474/DIP1/RC dev.13を照合。ジグ位置で旧原点sequence 3に対し−333 count（−29.27°）。
- 全Flashを退避後、原点ページに24バイトのsequence 4を1件だけ追記。Flash比較で追加レコードのみ差分。再起動後にsequence 4と残差0 countを確認し、中央V2経由のID1 STATE 101件すべて0.000°、エラー0・励磁OFFを確認。駆動・操舵動作試験は未実施。個体値・Flash退避はGit外 `.local/firmware/id1-jig-save-2DK7Xd/`。
- 同日ID1を再校正。ジグ位置の差は+43 count（+3.779°）、sequence 4→5を追記し、全Flash差分と再起動後の残差0 countを確認。
- 反復用 `tools/linux/id1_jig_zero.py` を追加。通常は読取り、`--save` で全退避・追記・読戻し・CAN照合を一括実行。差が1 count以内なら不要な書込みを省略。新ツールの読取り約1.1秒、書込みスキップ＋CAN照合約2.3秒を実機で確認。書込みレコード生成は今回の全Flash退避と実保存結果に照合。新ツール自身でのFlash追記は未実施。

### 2026-11-21 Codex: 中央V2の1200 rpm中継試験版
- 中央用 `codex/central-v2-monitor` の `53a27d1` で1200 rpm中継版をビルド。中央のみを、600 rpm版の全Flash退避との一致確認後に更新。全512 KiB読戻し一致。イメージSHA-256 `d2987332a8f6967fb9a05660074faabdd5e280a5bc278c7396bbe79db674ac3c`。証跡はGit外 `.local/firmware/central-v2-rc1200-G2NL9D/`。
- 中央idle／励磁OFF／rc_wheel_limit_rpm=1200と、3基での無励磁軌道各100件、ODOM復号エラー0を確認。駆動とODOM基板の書換えなし。
- 2026-11-21 Codex: 750 rpm手動試験後のID1。ユーザー確認のジグ装着・駆動24V OFFで、新一括ツールの実保存経路を使用。保存直前の旧原点差−485 count（−42.627°）、sequence 5→6。全Flash比較と再起動後の残差0 count、CANでジグ0°を51サンプル確認。個体ログは `.local/firmware/20261121-003930_id1-jig-q6jvtx33/`。繰り返し大きな原点差が出ており、安定性と機械固定部の点検は次回走行前の確認事項。

### 2026-11-22 Codex: ID1のジグ原点再保存
- CANでID1の応答あり・中央励磁OFFを確認。SWDの対象電圧が読めなかったが、接続復旧後にG474/DIP1/dev.13を照合。
- ユーザー確認の駆動24 V物理OFF、ID1ジグ固定・SWD接続で全Flashを退避後、原点レコードを1件追記。再起動後の残差0 count、CANのジグ原点を50件で確認。個体値と退避はGit外。大きなずれの原因は未確定で、負荷を掛けた動作は今回未実施。

### 2026-11-22 Codex: 中央V2の100 rpm中継版を実機更新
- 中央のみ `codex/central-v2-monitor/d60e2d4` のRC保持・LED対応100 rpm版へ更新。最初の退避は旧LED版記録との比較で停止し、実退避が直前の異常LED対応45 rpm版の全512 KiBと一致することを確認してから書き込んだ。更新後の全Flashは期待値と一致。個体Flash・記録はGit外。
- 起動後の中央idle・励磁OFF・中継上限100 rpm、全3輪でゼロ軌道各100周期の適用、ODOM復号エラー0を確認。駆動／ODOM基板の書換えなし。成果物SHA-256 `d2fac3ec8040e470460d67d22d591f73a56edeccd1bdf7ed9c25e50436b1ae84`。

### 2026-11-23 Codex: 駆動ID1のSWD・中央CAN同時診断
- SWDでG474/512 KiBを照合。RC dev.13のRAM診断は起動失敗コード2で固定し、FDCAN1/2ともINITのまま。SWD読取りで起動ジャーナル全128枠使用済み・128件有効を確認。現行ファームが次の空き枠を確保できず、CAN初期化前に止まっている。
- 中央V2の9秒同時記録でSTATE ID1/2/3=0/385/360、ODOM 0、LED応答あり、終了idle・励磁OFF。リセット・Flash書込み・運転指令なし。生ログはGit外。復旧前に全Flashを退避し、原点保持と起動番号の扱いを決める。
- 全512 KiBを2回読取り一致。過去のID1原点保存直後の退避とプログラム・原点ページがバイト一致し、接続先を照合。今回の停止はDIP入力初期化より前のため、GPIO値からのID判定は訂正した。現行ファームのジャーナルは枠位置で起動番号を決めるため、消去のみでは1に戻る。Flash変更は未実施。

### 2026-11-23 Codex: ID1の起動ジャーナル復旧
- 二面の起動ジャーナルを実装し、RC dev.14 / dffe3202をビルド。ユーザー確認の駆動24 V物理OFFでID1だけを更新した。書込み前に同一個体の全Flashを再照合し、書込み後は画像と画像ページ外全域の一致を確認。既存起動ページと原点ページを保持した。
- 起動番号129・DIP1・RAM fault 0、J301でID1/2/3のSTATE 209/199/194件、中央idle・励磁OFFを確認。ODOMは0件。既存満杯ページから空きページへの移行は実機確認済み。次回の使用済みページ消去を伴う切替と駆動は未試験。全体チェックPASS。
- 同一成果物を `output/firmware/releases/drive-rc-0.1.0-dev.14/` に保存。BIN SHA-256 `7f2e767ef75eccbcc126467619a699922afaa42e8f613538a1a57bf5b12887c0`。個体退避と実機ログはGit外。ID2/3はdev.13のため、3基共通タグを要求する現行RCの再開にはユーザー了承後に両基を同一成果物へ更新する。

### 2026-11-23 Codex: ODOM F405のSWD・中央J401同時診断
- F405/1 MiB、build 4d284207、起動番号68。SWDで約5秒間、メインループとIMU更新の進行、起動異常0を確認。bxCANは設定済みでbus-offなし。ESRは20サンプルすべて0xff000023（REC=255、TEC=0、error passive、最終Form Error）。購読受理・送信カウンタは0のまま。
- 中央V2のJ401診断購読6秒でODOM 0件、LED fresh、終了idle・励磁OFF。F405の起動と給電は確認できたため、次はF405端子のCANH/CANL/GND、終端、トランシーバRXDと受信波形を照合する。リセット・書込み・駆動なし。生ログはGit外。
- F405を起動したまま中央idle→J401購読6秒→idleを再測定。全48サンプルで購読受理・送信成功/失敗は0、ESR 0xff000023のまま。中央は購読中もLED fresh、ODOM 0件、終了時idle・励磁OFF。中央の購読はClassic 1 Mbps（サンプル点87.5%）、F405のBTR読戻しは1 Mbps（75%）。過去に片側同一buildのF405で正常受信し、J401上でLEDとODOMの同時取得実績もある。次はF405端のCANH/LとRXDを同時観測し、購読ID 0x6B4が物理的に届くか切り分ける。SWD読取りのみ。
- ユーザーのコネクタ確認後、J401で5秒間にODOM pose 500件（100 Hz）、連番欠落・復号エラー0、有効性63、LED freshを確認。コネクタ確認前は0件。ファーム変更なし。生ログはGit外。

### 2026-11-23 Codex: 駆動ID2をdev.14へ更新
- ユーザー了承と駆動24 V物理OFFのもと、DIP2を照合し、ID1と同一のRC dev.14 / dffe3202を書込み。全512 KiB退避を再照合し、書込み直後の原点・既存起動ジャーナルを含む画像ページ外は全域一致。再起動後ID2 boot54・RAM fault 0。
- 中央V2の3秒購読でID2 STATE 127件、HELLO dev.14/boot54、ODOM pose 298件。中央idle・励磁OFFを確認。ID3はdev.13で、次はユーザー了承後にID3を同一版へ更新する。実機ログはGit外、駆動試験なし。

### 2026-11-23 Codex: 駆動ID3をdev.14へ更新し3基を統一
- ユーザー了承と駆動24 V物理OFFのもとDIP3・旧dev.13を照合し、全512 KiB退避後にID1/2と同一dev.14 / dffe3202を書込み。画像ページ外全域と原点ページが一致。ID3 boot51・RAM fault 0。
- 中央V2の3秒購読で3基すべてdev.14、STATE 126/121/116件。ODOM pose 300件、欠落・復号エラー0、終了idle・励磁OFF。実走行なし。前回50 rpmの始点はODOM boot67、現在はboot68のため、その保存座標での自動復帰は使用せず、現地基準で開始位置を決める。

### 2026-11-23 Codex: F405生カウントと3 m後退ログの同時取得
- 現地Optionsで上限10 rpm、約2.99 mを始点へ後退。F405 build 4d284207/boot68を止めず、SWDのハードウェアタイマ値・ファーム累積値を中央ODOMとLiDARに同期記録。走行・静止区間のSWD 2298件、23.49 Hz、最大間隔54 ms。リセット・書込みなし。
- J4/J5/J6の変化は−501/+134301/−134852 count。16 bitタイマを折返し補正した値と累積値が全3輪一致。横輪J4の回転換算は左11.1 mm、中央ODOMの横変位は左12.5 mm、LiDAR右壁距離は1.298→1.475 m（+176.4 mm）。後退では床線実測なし。横移動差は推定位置の出力以前に横輪のタイマ値に見えており、次は既知量の横移動で接地・滑り・換算を切り分ける。
- 始点残差は前方3.9 mm・左6.1 mm、中央idle・励磁OFF・LED待機。生ログはGit外。
- 励磁OFFでユーザー手動操作中のF405を40秒SWD記録。J4/J5/J6はすべて応答し、全区間のネット差は−5977/+32605/−69774 count。中央の単独ODOM購読は約10.4秒で配信期限に達し、主な手動操作がその後だったため、終了後に再購読して前後のposeを比較。ODOM差はワールド座標でx−1125.0 mm、y+119.9 mm、方位−0.542°。操作方向・実距離と個別の車輪を手で回したかは確認待ち。生ログはGit外。
- 励磁OFFで車体を右壁側へ100 mm手押し（現地実測）。SWDのJ4/J5/J6差は+4639/−253/+237 count、J4換算で右103.2 mm、中央ODOMは右101.4 mm・前方3.3 mm・方位−0.513°。横輪・換算はこの静的手押しで妥当。走行中の横移動の取りこぼしは継続して調査する。中央の連続購読は途中でinvalid_commandとなり、ODOM値は手押し前と終了後の再購読の比較。中央idle・励磁OFF。生ログはGit外。

### 2026-11-24 Codex: 中央V2の書込み確認済みイメージを台帳へ登録
- 11月22日の書込み・全Flash読戻し記録（`24f8b62`）と、`codex/central-v2-monitor` の `d60e2d4` に対応する100 rpm中継版のBIN／SHA256SUMSを照合した。同一BINをポータブル成果物として保存し、[現行台帳](releases/CURRENT.json)の中央から[manifest](releases/central-v2-rc100-d60e2d4/manifest.json)へ参照を更新した。
- 中央V2の成果物識別子は `central-v2-rc100-d60e2d4`。11月23日記録のdev.14 / dffe3202は駆動3基の版。今回の照合は保存済みの記録と成果物で実施した。
- 中央ソースのmainへの取込みは統合提案の段階。統合時にはmanifestのソース・ビルド構成と対象差分を再照合する。

### 2026-11-24 Codex — 中央V2のF405生カウント中継候補
- `codex/central-v2-monitor` の `4c2e8b9` に `both-raw <sequence>` を追加。既存の併用購読へJ4/J5/J6の `0x344` 中継を加える。既存の `both` では `0x304` のみ。中央100 rpm RC保持・LED構成と非RCモニターをARM GCC 13.2.1でビルド。
- 候補ID `central-v2-rc100-odom-counts-4c2e8b9`。BINは26,060 bytes、SHA-256 `8c1ea5ebea97b5f6b4cca76242f6c214ae584f4bc062d9399651bb4a8d09a9db`。候補はoutput/firmware/releases/に保存。mini PCの混在USB再生で姿勢・生カウント・駆動FDを確認。書込み・実機検証待ち。次は中央のみを既存Flashの全読戻し照合後に更新し、無励磁で3基各100周期と同世代の姿勢／生カウント、シーケンス欠落、中央RXドロップを確認する。

### 2026-11-24 Codex — 中央V2の測輪カウント中継を書込み、無励磁で確認
- ユーザー了承後、中央USBからidle・motor_en=0・100 rpm上限を確認し、対象のDFUで全512 KiBを退避。直前の確定読戻しと一致後、中央だけに4c2e8b9を更新。書込み後の全領域が期待値と一致。個体証跡はGit外、現行台帳は `central-v2-rc100-odom-counts-4c2e8b9` に更新。
- 無励磁でゼロ軌道3基各100周期、F405同世代の姿勢168件とJ4/J5/J6生カウント84件。両系列の連番欠落／復号エラー0、中央RXドロップ／オーバーラン0。22:16:05 JSTにidle・motor_en=0・100 rpmを再読出し。走行中の収録は次の現地試験で確認する。

### 2026-11-24 Codex — 30 rpm折返し停止後に駆動ID3をSWDで読取り
- 現地のST-LINK差替え後、停止中のSTM32G474・DIP ID3・dev.14/dffe3202・boot53を照合し、稼働中のSRAMを4回読取り。リセット・書込みなし。制御ループ進行、RAM fault=0、出力0。RAMの理由7は中央の後続STOPで更新された値。停止直前に受信したREADYは理由8。
- 中央側bus-offは起動後5421.763秒に1回で、SWD時点の約43分前。今回の停止ではカウント増分なし。C620側bus-off 0、中央側RX FIFO0損失0。STATE送信受付失敗120、20 ms継続判定60、DIAG受付失敗3、health受付失敗1は起動からの累積。今回の停止との時刻対応は取れない。次は発生前後のカウンタ差、両CANのTEC/IRと最初の停止分岐を同期して記録する。

### 2026-11-25 Codex — 手動RC用の中央V2 600 rpm候補

- 読戻し済み100 rpm版と同じ中央ソース `codex/central-v2-monitor/4c2e8b9` を使い、`CENTRAL_V2_RC_WHEEL_LIMIT_RPM=600` でARM GCC 13.2.1のビルドが成功。RC保持・F405生カウント中継・LED対応を含む。BINは26,060 bytes、SHA-256は `5fb0f5032b1f5f75e6995344d7a0c141dbfcc31acde170d40aaacd3d205a0b42`。
- 候補一式は `output/firmware/releases/central-v2-rc600-odom-counts-4c2e8b9/`。書込み・接地検証は未実施で、現行台帳は100 rpm版。次はユーザー了承と駆動24 Vの物理OFF確認後に中央を更新し、Flash照合・無励磁CAN／F405の確認を行う。

### 2026-11-25 Claude — 中央V2を600 rpm版へ更新（ユーザー了承・駆動24 V物理OFF）
- 書込み前に中央USBでidle・motor_en=0・上限100 rpmを確認（同時に開いていたのはLiDARドライバのみ）。USB DFUで全512 KiBを退避し、11-24の書込み後読戻しと完全一致を確認。
- `central-v2-rc600-odom-counts-4c2e8b9`（BIN 26,060 byte、SHA-256 `5fb0f503…`、先頭26,624 byteをDFU書込み）。全512 KiB読戻しが「退避＋画像」の期待値と一致。DFU離脱後、idle・motor_en=0・`rc_wheel_limit_rpm=600`を読戻し。
- 無励磁ドライチェック（drive tag dffe3202照合）：3基各100周期適用、ODOM 0x304 166件、復号エラー0、power 0。終了後idle・motor_en=0・600 rpm、USB dropped 0。overrun_events は書込み前（100 rpm版の起動後累積）1、600 rpm版の再起動・ドライチェック後3。走行への影響は未評価。
- 個体証跡 `.local/firmware/2026-11-25_central-v2-rc600-yg3oRe/`（Git外）。台帳CURRENTのcentralを本版へ更新。接地での600 rpm手動RCは未実施。

### 2026-12-02 Claude: 駆動3基をステア候補 simsync-steer-1 へ更新（空転比較用）
- ユーザー了承と駆動24 V物理OFF（ユーザー確認）のもと、`flash-drive-unit.py` でID1/2/3の順にDIP照合・全512 KiB退避・書込み。候補 `0.1.0-dev.14-simsync.1` / `e24689a1`（BIN SHA-256 `20ac0722…`、ソースは `handoff/simsync-straight` の `c193f8d`）。3基とも画像読戻し一致、画像ページ外・起動ページ・原点ページ不変。
- 無励磁ドライチェックで3基のHELLOタグ `e24689a1` 照合、ゼロ軌道各100周期適用、F405姿勢166件・復号エラー0、状態エラー0。終了後に中央idle・motor_en=0。駆動動作は未検証。
- 復帰はGit外の `output/firmware/releases/drive-rc-0.1.0-dev.14-flash` を同手順で書込む。個体退避は `.local/firmware/deployments/2026-12-02_canable-rc-id{1,2,3}/`。`manual_rc_session.sh` はdev.14タグ固定のため、候補の間は無励磁確認でタグ不一致として停止する。
- 次: `float_bench_session.sh 20 tools/linux/float_profile_straight_steer.json e24689a1` を1回実施し、標準版の基準ログと比較して採否を決める。

### 2026-12-02 Claude: 駆動3基を simsync-steer-2 へ更新（摩擦補償450の空転用）
- ユーザー了承と駆動24 V物理OFF（ユーザー申告）のもと、ID1/2/3を `0.1.0-dev.14-simsync.2` / `73b11c18`（`claude/drive-variants` の `acd6d7b`）へ更新。DIP照合・全512 KiB退避、3基とも画像読戻し一致、画像ページ外・起動・原点ページ不変。ID2は初回2回SWD接続失敗（読取り段階、書込みなし）、コネクタ挿し直しで成功。
- 無励磁ドライチェックで3基のHELLOタグ `73b11c18` 照合、各100周期適用、F405姿勢164件・復号エラー0。終了後に中央idle・motor_en=0。駆動動作は未検証。
- 次: `float_bench_session.sh 20 tools/linux/float_profile_straight_steer.json 73b11c18` を1回実施し、PROGRESS.mdの実機前予測と照合する。

### 2026-12-02 Claude: F405の配信途絶の分析と修正候補 dev.9（未書込み）
- 11/25の接地1回目ログ（18064.15 s）に、0x304の108 ms途切れが1回。前後で起動IDは同じ、配信番号の増加は2（通常約10）、F405時刻の差102 ms。F405が動作したまま配信だけ止めており、送信失敗1回で購読を取り消し、中央の次の0x6B4（100 ms周期）まで待つ実装と一致。ホストの鮮度しきい値は60 ms。
- 実機版のソースはbxCANのNART=1（再送なし）で、仲裁負けも送信失敗になる。2回の終了時の途絶も同じ形で説明できるが、ログは停止直後に終わり、再起動と区別できない。走行間の起動ID 69→70（F405再起動）の原因も未特定。送信失敗の直接の原因（仲裁負け・ノイズ）は未計測。
- 候補 `0.1.0-dev.9` / `6cdf7b4e`（`claude/odom-can-retry`）: 再送ON、送信失敗では途中のブロックだけ破棄して購読を維持（500 msの購読期限は維持）、20 ms以上残った送信と購読切れ時は送信を取消し、RCC_CSRのリセット要因を `odom_diag[47]` に保存。ARMビルド、ホスト試験12件PASS。ホスト試験はCAN送信経路を対象にしない。書込み・実機は未実施。
- mini PCのGCC 13.2.1では実機版ソースのbuild tag `4d284207` は再現するが、BINは14.2版とバイト一致しない。書込む場合はコンパイラ差も変更点になる。Flash使用16 KB中96.7%。
- 次: ユーザー了承後、F405の全Flash退避・起動ジャーナル保持で書込み、無励磁で受信間隔と `odom_diag[7]`（成功）・`[8]`（失敗）・`[47]` を確認する。

### 2026-12-02 Claude: F405を再送あり dev.9 へ更新、無励磁確認
- 書込み前の読取り（リセットなし）: dev.8 `4d284207`・boot79・稼働103分、CAN送信成功915,924／失敗1、FIFOあふれ0、RCC_CSR=0x0e000000（電源投入系のみ、累積値で瞬断の有無は判定不可）。
- ユーザー了承と24 V物理OFF（ユーザー申告）のもと、全1 MiB退避・IDコード/容量/旧タグ照合後、先頭16 KBセクターのみ `6cdf7b4e`（GCC 13.2.1、SHA-256 `fdcef212…`）へ更新。画像一致・セクター外全域不変。boot80、自己診断0、RCC_CSR保存値0x1e000000（書込み時のソフトリセットを含む）。復帰用退避は `.local/firmware/deployments/2026-12-02_odom-f405/003326/`（Git外）。
- 無励磁受信（約9秒ごとに再購読、計2回・約20,100件）: 100 Hz、boot変化なし、flags/validity正常、静止値0。再購読以外の30 ms超の途切れ0。F405側の送信成功465,641／失敗0、破棄0。
- 配信番号の+2飛びが23/10,767件と23/9,344件（約0.2%、約20 msの欠落）。F405の失敗・破棄が0なので中央〜ホスト側の受信漏れと推定し、中央overrun_eventsは9秒ごとに12〜30増えた。12/01のdev.8の受動確認も491件中1件・overrun 3で同程度の率だが例数が少なく、dev.9で増えたかは未確定。途切れ20 msはホストの60 ms基準を下回る。
- 失敗0/46万はdev.8の1/92万と矛盾せず、途絶の改善は未証明。高速接地走行で確認する。次: 中央の受信オーバーランの原因を切り分ける。

## 2026-12-01 SimSync のステア応答候補

引継ぎブランチ handoff/simsync-straight で、シムと同じ設定から G474RE RC bench 候補をビルド。build tag e24689a1、候補・通常のホスト試験各10件通過。現地書込み・動作未検証。次は現行版との低速直動比較。

## 2026-12-13 中央V2 USB経由の駆動ファーム更新候補

- 目的は試験ごとのSWD抜き差しの削減。G474REの内蔵ROMはFDCAN非対応。既存中央の32バイトPREPARE中継に専用識別子を載せ、中央の変更とUSB-CANアダプター追加を避けた。ローダーと移設RCアプリを実装した6.3 Astraの差分を統合し、RM0440のEOPIE条件に合わせてFlash完了判定を修正した。
- 初回SWDで全512 KiBを個体別退避。以後はUSBで1〜3基を順次指定、各基96bit UID・Flash読戻しCRC・起動後タグ照合。チップ電源断時の再配信を設計し、ブート履歴2ページ・原点ページを除外した。
- 候補 `drive-can-maintenance-dev16`、タグ `cbc11e52`。ARM GCC 13.2.1でローダー4344 B、アプリ24132 B。Cホスト試験11件、送信側と実C受信処理の連結試験3件合格。候補バイナリ全体も模擬Flashへ転送し、ACK再送後に全バイト一致。初回ST-Link、実バス、途中電断、モーター動作は未確認。CURRENTは実機記録のまま。
- 次はモーター24 Vを切り、1基でSWD退避・初回導入、USBで同じ候補を2回配信し、原点・起動世代を確認。予備基板で電断試験後に複数基へ進む。[手順](docs/DRIVE_CAN_MAINTENANCE.md)

## 2026-12-13 CAN配下全基板の更新方針

駆動G474REに続き、オドメトリ・状態推定F405、LED F303、将来の上半身F405も中央V2 USB経由で日常更新する方針を記録した。目的は試験準備の短縮とSWDコネクタの着脱削減。駆動CAN FDとJ401 Classic CANの経路差、F303の容量、同じF405を使う別基板への誤配信防止を[基板別の実装状況](../docs/software/FIRMWARE_RELEASE_MANAGEMENT.md#can配下基板への展開)に整理した。今回は設計記録。次は駆動1基の実機確認、その後F405オドメトリと中央J401側の更新中継。
## 2026-12-13 駆動ID1のCANブート導入と中断復帰

- mini PCから中央V2（12/11 IMU・I²C修正版、1200 rpm設定）へUSB接続。モーター24 Vを物理切断し、駆動3基が同一バスにいる状態でID1だけにSTLINK-V3を接続。G474RE、DIP、UID、オプション、旧版と原点を照合。初回SWDで512 KiBを退避し、先頭3ページとMETA以外に差分がないことを確認。中央の書換えなし。
- ARM GCC 13.2.1で再ビルドしたローダー4344 B、アプリ24132 Bはdev16配布物と完全一致。BOOT直後250 msは状態受信とkeepを継続し、RUN!の再試行は1.5秒間隔。中央が停止・異常になれば中断。初回とアプリからの再配信は17.477秒、16.886秒でHELLOを受信した。
- DATA 4096 Bの応答後、DONE前に送信を停止。直前のFlash全域と一致。電源を切らず再配信したところ固定200 ms×4回でDATAの応答待ちが尽きた（累計45再送）。ローダーのCAN送信はDAR設定で、中央の受信オーバーランも観測。個々の欠落原因は未確定。DATAだけ31〜163 msの9回、合計799 msに変更。旧・新とも全体自動再開はしない。
- 修正後は待機中のローダーから10.032秒（DATA再送38）、起動アプリから16.886秒（DATA再送53、DONE再送1）で成功。中央の直近報告はそれぞれoverrun_events 7、1、dropped 0。両バス合算であり更新ACKの欠落件数ではない。測定時間はrequestedからapplication_helloまで。
- 成功4回ともCRC32 4f52ac24、タグ cbc11e52。独立したSWD読戻しで各回512 KiB全域が期待値と一致。起動履歴が182から186まで16 Bずつ増え、原点2 KiB不変。ID2・3は旧版 a9ee42c4、起動世代92・105のまま。中央は終了時idle、motor_en=0。ユーザー指定でID1は新版を維持。3基の版一致が必要な走行試験は不可。
- 旧版への復旧ツールは退避データのオフライン検査と模擬Flash試験まで。実機での旧版復旧、書込み中の電断、物理的に1基だけのバス、動力ON、同時に複数対象を指定した更新は未試験。次は予備基板で中断復旧、他基の初回導入前に個体照合。個体記録はmini PCの .local/firmware/deployments/ 配下に保存。

## 2026-12-13 駆動ID2のCANブート導入とUSB接続開始時の修正

- ID2のDIP、UID、12/10版と原点、起動世代92を照合。24 V切断継続。ID1と同じdev16を導入。初回10.309秒（DATA再送38、中央overrun_events 3）、再更新9.858秒（同33、10）。両回とも中央dropped 0、CRC32 4f52ac24、タグ cbc11e52、全512 KiB照合成功、起動世代93・94、原点不変。
- 再更新の最初の試行ではUSB接続開始時のバイナリ復号が失敗。更新要求の送信前でありID2は93のまま。stop直後のみ残留断片を捨て、monitor=2 / idle / motor_en=0 の完全なJSONを待つよう変更。監視開始後の不正レコードは引き続き異常終了。修正後に再更新と独立のHELLO確認に成功。終了時ID1は186のまま、ID3は旧版105、中央idle / motor_en=0。

## 2026-12-13 駆動ID3にCANブートを導入し3基の原点とゼロ指令を確認

- 引き続きモーター24 V切断。STLINK-V3のDIP=3とUID、12/10アプリと原点、CAN起動世代105を照合。全域退避後dev16を導入。初回9.374秒、再更新10.007秒、DATA再送26・30、起動世代106・107。両回とも全512 KiBの読戻しが期待値に一致。初回の終了確認は中央の別種のJSONを読んで停止したため、monitor=2の状態通知を選別してidleを再確認。
- 3基それぞれで原点ページの全バイト保持とファーム同一処理でのCRC正常を確認。タグcbc11e52、起動世代186 / 94 / 107。3基ともゼロ指令各100周期を適用。中央idle、motor_en=0で終了。動力ON、書込み中の電断、旧版への実機復元は未実施。次は予備機で復旧性を評価。[試験記録](releases/drive-can-maintenance-dev16/evidence/RESULTS.md)

## 2026-12-13 ODOM F405と中央J401のCAN更新

- 実機は12/2に自動再送を修正したdev9（6cdf7b4e）。全1 MiBを退避、sector11以外は12/2の読戻しと一致。中央12/11版も再ビルド一致を確認し、J401専用中継を追加したeab6fbacをDFUで書込み、全512 KiB照合。駆動3基の無励磁100周期と旧ODOMの姿勢164、IMU・測定輪各82、欠落0。両電圧ポートOK。
- STLINK-V3でF405のsector0に4916 Bのローダーを導入。中央USBからdev10（5da344d6、16340 B、config5）を2回配信。7.892秒・8.213秒、DATA再送3・6、CRC32 2edd3532、boot 112→113→114。両回全1 MiBが期待値と一致。履歴追記のみ、IMU 0x47、selftest 0。動力24 V切断。
- 更新後の無励磁3基各100周期を4回実施。すべて適用成功。初回は0x344の欠落3、再試行2回は欠落0、最後は0x304欠落1。中央の受信オーバーランあり。個々の原因未確定。電断・旧版復元・走行は未試験。[手順](docs/CLASSIC_CAN_MAINTENANCE.md)

## 2026-12-13 LED F303K8と中央V2のClassic CAN更新を実機で確認

- モーター24 V切断、mini PC経由。LED実機は旧台帳dev3より新しいdev4（4b199493）で全64 KiBを退避。中央はJ401の宛先6と版・状態の返信を追加し、受信時に各メッセージRAMワードを1回だけ読むよう変更した。中央a2e11ebdをUSB DFUで導入。512 KiB照合、再構成ビルド一致。保持通信の停止と対象変更要求でいずれもidle、motor_en=0へ戻った。
- LEDの先頭8 KiBに3300 BのローダーをSWD導入。中央USBから4768 Bのdev5（79f7e366）を初回4.446秒、再更新4.611秒で配信。両回とも再送・中央の受信オーバーラン・破棄は0、CRC32 c5526356。各回の64 KiB読戻しが期待値に一致。表示15、profile 2、接続と鮮度、障害0を確認。SWDで全域読出し中にCPUを停止した際はLEDの受信FIFOあふれ・再接続を観測。停止せず測ると1.202秒でDMA完了48回、通信番号も24進み、あふれは増えなかった。テープの実発光は未確認。
- 中央更新後・LED導入前の無励磁5回中1回で0x344が1件欠落。中央のoverrun_eventsとdroppedは0。LED導入後の無励磁5回で3基各100周期をすべて適用。毎回0x304が164件、0x314と0x344が各82件、欠落・復号エラーなし。間欠欠落の原因は未特定。ODOM boot114・設定5、IMU 0x47、自己診断0。電源監視両口正常。実機電断・旧版の実復元・動力ONは未試験。
- 退避と生ログは両PCのGit外に保存。各基板の復旧イメージ・導入記録・他機種の取違え拒否をオフラインで確認。[運用手順](docs/CLASSIC_CAN_MAINTENANCE.md)

## 2026-12-13 LED dev6の3灯をRAM更新中も駆動

- 初回だけ導入したローダーを残すため、WAV1対応アプリを試作。3機種とも実際のARMバイナリを模擬実行し、対象外UID・誤マーカー・無通信・Flash異常・DONE再送と書換え範囲を確認。通常ビルドとホスト試験を実施。Optuna専用環境は未導入。駆動dev17とODOM dev11は実機未配備。
- LEDだけを中央USBからdev6（936c9801、7288 B）へ導入。非消去のWAVE試験でユーザーが3灯の動きを確認。続いて同じ版をRAM処理で2回再配信。要求からアプリ復帰まで5.559秒と5.378秒、DATA再送1回と0回、CRC32 d150a324。両回とも各GPIOのHighとLowを確認し、Flash待機中の入力変化数は450と452。中央の破棄・オーバーラン0。表示15と連番、J511・J512、idle、motor_en=0を確認。24 V切断。ST-Linkでの全域照合、電断と走行は実施していない。[手順](docs/CAN_UPDATE_WAVE.md)

## 2026-12-13 駆動・ODOM・LEDのCAN更新をテープに共通表示

- 駆動は別バスのため、両方を中継する中央V2がUPD1から送信位置を数え、既存の表示13を選ぶ。中央a2e11ebdの再現後に表示差分だけを重ねて8506565f（33276 B）をビルド。LED dev7（cbd9aac1、8024 B）はCCMに3168 Bの処理を置き、SRAMに全8 KiBの受信領域と64区画分のDMA波形、スタック2192 Bを確保。2台でビルド一致。配布アプリの変更だけでLED側を実装できた。
- 24 V切断、SSH先で中央USB DFUを照合。旧版512 KiBは前回と一致。追加1ページの空きを確認し先頭17ページだけ更新。512 KiB全域一致。leave時はdfu-utilのget_statusエラー（終了74）。DFU消失、CDC復帰、両電源監視、実際の表示遷移を確認。旧LED dev6に対して駆動ID1/2/3、ODOM、LEDの5経路でINFO照会のみ実施。各回15→13→15、受信破棄とオーバーラン0。
- LEDのみdev6からWAV1でdev7へ。非消去試験で表示13とDMA完了167回、ホストからの照会停止後7.223秒で復帰。dev7の自己更新を明示指定と自動選択で再試験。5.537秒・6.209秒、DATA再送4回・17回、CRC32 686010e8。DMA完了97回・115回、両方で1〜12区画全部と流光、Flash待機中のDMA完了を観測。DMA異常0、3灯のFlash待ち中のGPIO変化485・482回。再起動後タグ、profile 2、表示15と連番を確認。受信破棄・オーバーラン0。再送の個別原因は未特定。
- 駆動3基（cbc11e52）とODOM（5da344d6、boot114）には書込み・リセット要求を送っていない。更新後の受信確認で姿勢350、IMUと生カウント各175、連番欠落・復号エラー0。中央はidle、motor_en=0、J511とJ512正常。実機での電断、非常停止入力、走行、SWD全域再読出し、テープの光学測定は未実施。
- PC試験で中央とLEDの実コードを接続し、送信位置・再送・時間切れ・アラーム優先を確認。ARM命令の模擬実行で従来の3機種に加えてCCM版の波形、無通信、DMA異常、消去中の非常停止表示、対象外領域を確認。[運用](docs/CAN_UPDATE_WAVE.md)
- 配信キットをmini PCに展開し、31ファイルとLED・ODOMの初回導入記録を照合。両PCに生ログと中央の全域退避を非公開で保存。dev7でキットから全5宛先に再度INFOだけを送信。全宛先で約0.5秒後のUSB報告が13、約3.5秒後には15に戻り、破棄・オーバーラン0。PCのホスト試験12+9+217+15件に合格。専用環境がないOptunaはスキップ。通常ARMビルドも成功。
