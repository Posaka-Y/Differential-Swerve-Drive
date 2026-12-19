# 往復の止め方の修正案（2026-12-20）

対象は [往復計画](V3_CROSS_CYCLE.md) の `tools/tape_cycle.py` の `Plan.update`。ROS 2の往復ノードも同じクラスを使う。ファームの変更は不要。実機では未検証。

**反映の状況（12/20 06:40頃）**　下の案を点検して直した実装が `claude/return-stop-20261220` の `9d88d0a`（模擬試験24件合格）。mini PCの `ros2-checkout-AvI8mJbJ/tools/tape_cycle.py` だけを更新した（SHA-256先頭 `4129b78d`、旧版 `cba3ba5e` は同じ場所の `before-9d88d0a/` に控え）。走行ごとの差し替え環境からも新しい式が読まれることを確認。ROSノードは、別の準備スクリプトが元ファイルのハッシュを照合しているため変えていない。そのため `result.json` の `leg_stops` はまだ記録されない。dev1への取込みと実機の走行は未実施。

**別の問題**　06:16の `cross-cycle-20261220-061605` は、帰着の静止2.7秒後にID2の輪だけが最大約15 rpmまで動き、静止判定で中断した。車体は動いていない。止め方の修正では直らない。

## 何が起きているか

12/20の往復4走は、どれも同じ形でずれる。測定輪の位置、mm。前が正。

| 走行 | 折返しのずれ | 帰着のずれ | 帰着で指令が0になった時の残り | そこからの惰行 |
|---|---:|---:|---:|---:|
| 034034 | +12.6 | +14.8 | 30.1 | 15.3 |
| 042214 | +15.0 | +20.0 | 38.2 | 18.1 |
| 045244 | +16.2 | +5.0 | 20.6 | 15.5 |
| 060349 | +4.7 | +15.0 | 31.1 | 16.1 |

1. **追いつけない。** 発進で遅れ、計画の速度と上限がどちらも30 rpmなので、位置補正は巡航中ずっと上限に張り付く。復路は58〜75 mm遅れたまま走る。
2. **時刻で止める。** `elapsed` が脚の予定時間 `LEG` に達した瞬間に、残りがあっても指令を0にする。帰着は「残り − 惰行」だけ手前で止まる。
3. **惰行を見込んでいない。** 指令を0にしても、その時の速度の約0.15秒分（4走で0.144〜0.167秒）進む。折返しの行き過ぎはこれによる。

帰着差の大半は測位の誤差ではない。LiDARと測定輪の前後の帰着差は、4走とも1.4 mm以内で一致する。

## 修正案

終わりを時刻でなく、**惰行を見込んだ残り距離**で決める。予定時間を過ぎても、最大2秒は低速で寄せる。速度の上限、R1の保持、脚の中で逆走しないこと、150 mmの偏差停止、折返し50 mmの判定、静止の確認は変えない。

```diff
--- a/tools/tape_cycle.py
+++ b/tools/tape_cycle.py
@@ -22,6 +22,10 @@
 RAMP = SPEED / 0.25
 LEG = DISTANCE / SPEED + RAMP
 REST = 3.0
+# Measured 12/20: travel after a zero command is about 0.15 s times the speed.
+COAST = 0.15
+CREEP = 0.03
+APPROACH = 2.0
 
 
 def profile(t):
@@ -68,11 +72,15 @@
             self.target = distance if direction > 0 else DISTANCE - distance
             if math.hypot(x - self.target, y) > 0.15:
                 raise RuntimeError("予定経路との偏差が150 mm超")
-            if elapsed < LEG:
-                # Correct longitudinal lag only. Never reverse inside a leg.
-                return direction * max(
-                    0.0, min(SPEED, v + 2 * direction * (self.target - x))
-                )
+            goal = DISTANCE if direction > 0 else 0.0
+            # Stop on predicted position, not on the clock. Never reverse.
+            left = direction * (goal - x) - COAST * max(0.0, direction * pose[4])
+            if left > 0 and elapsed < LEG + APPROACH:
+                if elapsed < LEG - RAMP:
+                    v = min(SPEED, v + 2 * direction * (self.target - x))
+                else:
+                    v = max(CREEP, min(SPEED, 2 * left))
+                return direction * max(0.0, min(v, math.sqrt(0.5 * left) + CREEP))
             self.phase = "turn" if direction > 0 else "home"
             self.arrival = t
             self.since = None
```

- `COAST` 0.15秒は実測値。`CREEP` 0.03 m/s（約9 rpm）は、止まる直前に固着させないための下限。`APPROACH` 2秒で届かなければ、今と同じく指令を0にして静止確認へ進む。帰着のずれは記録に残る。
- 脚の時間は最大2秒延びる。1走の制限180秒には収まる。

## 確認した範囲

各走の終わり1秒前の実測の位置・速度・指令から出発し、応答を「遅れ0.11秒＋時定数0.08秒」とした模型で比べた。模型は060349以外の6区間で決めた。現行の式での停止位置を、6区間で0.8 mm、決めるのに使わなかった060349の2区間で3.6 mm（いずれもRMS）の誤差で再現する。

| 走行 | 折返し 実測 → 修正案 | 帰着 実測 → 修正案 |
|---|---:|---:|
| 034034 | +12.6 → 0.0 | +14.8 → −0.4 |
| 042214 | +15.0 → −3.9 | +20.0 → −0.5 |
| 045244 | +16.2 → −2.4 | +5.0 → −1.1 |
| 060349 | +4.7 → +1.7 | +15.0 → −2.2 |

応答を±20 ms振り、速度に5 mm/sの雑音を入れても、折返しは−6.5〜+2.0 mm、帰着は−2.7〜+0.7 mm。値は測定輪の前後だけで、模型は低速での固着を含まない。実機の改善は未確認。

## 適用する時に要ること

1. `tools/test_tape_cycle.py` の2件（`test_cycle`、`test_closed`）は、このままでは4 mmの差で失敗する。模擬の機体が指令0で即座に止まるため。模擬に惰行（速度×0.15秒）を入れ、許容を3 mmにする。残り4件は合格。
2. 追加する試験: 発進が0.5秒遅れても±5 mmで止まる、低速で固着したら2秒で打ち切って静止確認へ進む、R1の解放で今までどおり止まる、逆向きの指令を出さない。
3. 速度や加速度を変える試験（[走行試験計画](https://github.com/Posaka-Y/Differential-Swerve-Drive/blob/claude/dev1-20261220/docs/testing/V3_PROFILE_TRIALS.md)）では、`COAST` が速度によらず一定かを最初の2走で確かめる。減速の式の0.5（=2×0.25 m/s²）は、計画の減速度に合わせて変える。
4. **係数合わせへの影響**: 止め方が変わると、前の走行と停止の条件が変わる。適用した走行から試験IDで区別し、シムの閉ループ（`simulation/twin/replay.py` の `profile`）も同じ式にする。

## 実機で確かめる最小の試験

0.8 m・30 rpmの往復を2本。合格は、2本とも折返しと帰着の前後のずれが測定輪で±7 mm以内、LiDARの帰着差が前後7 mm以内、打ち切りなし。横と方位のずれはこの修正では変わらない。

## 一緒に検討できること（別の変更）

発進の前に舵を正面へそろえると、毎回同じ状態で始まる。ただし、ずれ0.1°以下の060349は動き出しに約1.5倍の力が要り、帰着も良くならなかった。帰着の改善には、上の止め方を先に直す。
