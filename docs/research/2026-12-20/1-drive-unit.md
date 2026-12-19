# 駆動1輪と2モーターの検証　2026-12-20

基点 1a103b9。対象は配備タグ 3742ebea の制御と、旧 cbc11e52 から調整値だけを移した比較用初期化。ホストで試験。実機操作・配備無し。

## 1　全文を読んだ3本と実装の照合

### Freeman-Gleason (2020) [A State-Space Model for a Differential Swerve](https://www.chiefdelphi.com/uploads/short-url/oBI6oeyqcawJbjn8x3szxMCO6Sr.pdf)

§2 式1–3は舵角、舵速度、輪速を状態、上下の電圧を入力、舵角と輪速を出力とする。§3 式4–5は和が輪、差が舵。本機は第2モーターの正方向が逆。ローターrpmを19で割った m1,m2 から s=(m1+m2)/2, d=(m1−m2)/2 [減速後rpm]。θ̇=6(8/11)s [deg/s], w=(32/11)d [輪rpm]。逆変換は m1=s+d,m2=s−d。電流指令 raw も同じ変換で u_s,u_d。両モーターの仕事率の和は共通換算係数を除き 2(u_s s+u_d d)。従って両軸が同じ減速比という仮定は要らない。式6–10の電圧モデルは逆起電力項を含む。式11の下側の符号は式12に、式15の速度項の正号は式16に整合しない。式4–5に式10を直に入れると両方とも減衰、式13,16と§4 式18–19の形になる。

本機は電流制御器込み。浮上同定の有効単位で T_i İ_i=u_i−I_i、J_s ṡ=I_s−f_s、J_d ḋ=I_d−f_d−C ṡ。J,C は raw/(rpm/s)、T は秒。消去すると速度行列の逆は [[1/J_s,0],[−C/(J_s J_d),1/J_d]]。左右対称・無摩擦・同一電機子というモデルからは C も電流遅れも出ない。原文はFRCの導出のみで実験・図・質量・遅延・周期・速度・安定性保証は無い。式2のセンサーに加え本機はAMT角と両ローターを1 msで読み、半径32.5 mmの輪を5 ms区間で指令する。後発の[電流入力LQRの設計例](https://deslo.dev/projects/swerve-module)は補足のみ。手元の実装 float_calibration/float_steer_sil.c の float_module と float_physx.py を照合。どちらも片方向結合、舵回転時の輪摩擦軽減と差動抵抗を含む。簡略版 swerve_plant.cpp は後二者と静止摩擦を省く。観測照合用 delay_ms を電流一次遅れに加算しない。

### Canudas de Wit, Olsson, Åström, Lischinsky (1995) [A New Model for Control of Systems with Friction](https://lup.lub.lu.se/search/ws/files/6363840/8498924.pdf)

§II 図1・式1–4の毛のたわみを輪モードに換算。v=d [rpm]、z [rpm·s]、g=(Fc+(Fs−Fc)exp(−(v/vs)²))/σ0、ż=v−|v|z/g、F=σ0 z+σ1 ż+σ2 v [raw]。一定速非零なら z∞=sgn(v)g で粘性とStribeck曲線に戻る。区間Δ一定速なら z⁺=z∞+(z−z∞)exp(−Δ|v|/g)、零速は保持。この積分なら粗いログで陽Eulerの発散を避けられる。式5–6はDahlへの縮退と距離による書き換え。§IIIの V=z²/2 では V̇=zv−|v|z²/g。これは v→z の散逸性で、全補償込みの保証にはならない。式7–9では原点近傍で ż≈v、二次のばね系。表Iと§IVは単位質量、Fc=1 N, Fs=1.5 N, vs=1 mm/s、図2は±1.425 N、図3–4は速度履歴・増力率、図5–6は2 N/mのばねを0.1 m/sで引く連続時間模擬。§V 図7–8の積分付き位置PIDでリミットサイクル。図9–10と式12–15の速度版で e=d−d* とすると ż̂=d−|d|ẑ/g−k e、u_d=−H e+F̂+J_d ḋ*。誤差の連結で (σ1 p+σ0)/(J_d p+H(p)) が強正実なら蓄積関数の交差項が相殺する（定理2、pは微分）。

著者もパラメータ既知と速度精度を未解決と明記。転がる輪のモーター速度は床との相対滑りではなく、車体負荷、差動抵抗、電流遅れ、電流飽和を含む。20 msの速度と100 msの電流記録では微小たわみを同定しにくい。定理を本機のPIに流用しない。[Dupontほか 2002](https://cim.mcgill.ca/~haptic/pub/PD-VH-BA-FA-TAC-02.pdf) は要旨・抜粋のみ。微小変位の非物理的ドリフトを弾塑性遷移で抑える指摘。

### Lee, Sung, Edgar (2015) [Stability Margin Interpretation of the SIMC Tuning Rule for PI Controllers and its Applications](https://skoge.folk.ntnu.no/prost/proceedings/adchem2015/media/papers/0108.pdf)

§2 式1–7、図1では進み零点を無視した一次遅れ＋むだ時間への縮約が遅過ぎる例と振動する例を示す。§3 式8–10、図2の 1−θp 近似なら特性式は (τ−kKpθ)p²+(1+kKp−kKiθ)p+kKi。P単独・I単独の限界をν=1+λ/θで割ると式2のゲイン。§4 式11–14は限界と上限制約、§5 式15–24は零点付き二次系と小時定数でのPadé次数切替。式25–32、図3は小さい時定数から順次半分を遅延に移す。§6–7 式33–45、図4–6は逆応答・進み・Tyreusの数値例。式39の近似では感度ピーク3.2。化学プロセス模擬で車輪・センサー・サンプル周期の検証は無い。著者も極端に小さい遅れ等での限界を明記。後続の[Grimholt & Skogestad 2018](https://skoge.folk.ntnu.no/publications/2018/grimholt-skogestad-jpc-2018-Optimal-PI-and-PID-control-of-first-order-plus-delay-processes/grimholt-jpc-pid-2018.pdf) は抜粋のみ。一次遅れ＋むだ時間で微分追加を評価。原典Skogestad 2003はここでの採否根拠に使わない。

本機の高速域で k=1/b、τ=J/b、b [raw/rpm]。G(p)=exp(−δp)/[(Jp+b)(1+Tp)(1+0.002p)] にて δ=1 ms と仮置き。通常の半分則 θ=T/2+0.003、λ=θ、τ≫T で Kp≈J/(2θ) [raw/rpm]、単純な式2の Ki=b/(2θ) [raw/(rpm·s)]。例 U1舵で154と10.7。資料の loop.py の交差36–43/27–38 rad/sと位相余裕58–61/64–74°は固定ゲインの仮定下で再現。低速では tanh の傾きが加わり、飽和・量子化もある。Kpだけで同じ設計とは言えない。

## 版差の監査（独立コミット bd5cc3c）

- 台帳 dev16 と 7a05420 の CMake・drive_closed_configure(11)・drive_rc_configure_params を照合。16be713 接地対策、acd6d7b 輪先回し低減、26e8303 舵加速変更、f626d43 上書き可能化。既定の実効値を移植。稼働中の上書きは不明。
- 9d027f8 がベンチ初期値を使用、c582a40 が一部を復元。境界契約§4.2で明示した変更は駆動側cos廃止、中央プロファイルと解析的輪加速度FF（係数2）、CAN異常方針。これらを保持。旧輪ランプ2000と舵480は profiled 時は通らない。上限は輪・舵共通469減速後rpm、舵90軸rpm、各4000 rawを維持。
- 戻す意図が記録されていない差を移植漏れ候補と判定。静止/動作4/1→5.5/4.9、舵速度P120→92から軸60 rpmまで線形で128.8、高速制動時さらに×1.35で173.88。舵加減速FF 0.5→1。補修前の角度別増量と輪積分床200を無効化。**積分上限はV3で共に2400、旧版で舵1200・輪2400**。輪摩擦は450 d*/(|d*|+3)+6d*、Ki×8は目標絶対値>5かつ実測フィルタ絶対値≤5のモードrpmだけ。動き始めの積分制限1200は共通。
- 旧SILは7a05420固定。V3ブリッジは正本 drive_init と同じで、毎tickに輪加速度ゲインを 2×ff に再設定する。試験はff=1でCAN用マクロを付け別コンパイルした初期値・節点・電流と照合。オプションは初期化同士も比較。実機バイナリや配線の一致を証明するものではない。
