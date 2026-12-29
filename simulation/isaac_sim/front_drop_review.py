"""Generate Front3 review and cross-check its independent trial stages."""

import json
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "tmp/front-drop"


def load(name):
    return json.loads((D / f"{name}.json").read_text())


def lines(name, n):
    rows = list(map(json.loads, (D / f"{name}.jsonl").read_text().splitlines()))
    assert len(rows) == n
    return rows


def render():
    a = lines("forward", 28)
    b = lines("forward-random", 60)
    for group in (a, b):
        for attempt in group:
            chosen = attempt[-1]
            assert chosen.get("passed") and attempt[0]["yaw"] == 90
            release = chosen["attempts"][-1]["release"]
            assert (
                max(abs(u - v) for u, v in zip(release, (4.803, 2.481, 0.387891)))
                < 1e-5
            )
    counts = [Counter(x[-1]["yaw"] - 90 for x in group) for group in (a, b)]
    matrix = ""
    for y in sorted({row[0]["dy"] for row in a}, reverse=True):
        matrix += f"<tr><th>{y * 1000:+.0f} mm</th>"
        for item in sorted((r for r in a if r[0]["dy"] == y), key=lambda r: r[0]["x"]):
            deg = item[-1]["yaw"] - 90
            matrix += f'<td class="{"turn" if deg else "straight"}">{deg}°</td>'
        matrix += "</tr>"
    clear = load("clearance")
    drops = lines("settling", 3855)
    slow = lines("slow", 1024)
    summary = ""
    for distance in [0.54, 0.52, 0.50]:
        r = next(x for x in clear if x["yaw"] == 90 and x["distance"] == distance)
        cases = [
            x for x in drops if x["error_mm"] == 40 and x["short_mm"] == r["short"]
        ]
        assert len(cases) == 160
        summary += f"<tr><th>{distance * 1000:.0f} mm</th><td>{r['short']} mm</td><td>{r['gap_mm']:.1f} mm</td><td>{sum(i['rim'] for i in cases)} / 160</td></tr>"
    data = [r for r in drops + slow if r["error_mm"] == 40 and r["short_mm"] == 35]
    checks = ""
    for v in (0, 0.01, 0.025, 0.05, 0.1, 0.15):
        d = [r for r in data if r["speed"] == v]
        assert len(d) == (32 if v == 0 else 128)
        assert all(r["inside5"] and not r["rim"] for r in d)
        checks += f"<tr><th>{v * 1000:.0f} mm/s</th><td>{len(d)} / {len(d)}</td><td>{sum(r['stored'] for r in d)} / {len(d)}</td><td>{sum(r['settled5'] for r in d)} / {len(d)}</td></tr>"
    logs = load("legs")
    delta = [abs(r["delta_mm"]) for r in logs]
    endpoints = load("validation")
    bars = ""
    for pos, label in [
        (2.848, "把持前"),
        (3.50, "運搬途中"),
        (3.9, "運搬後半"),
        (4.187, "設置付近"),
        (4.318, "投入位置"),
    ]:
        bars += f'<div class="row"><b>{label}<br>{pos:g} m</b>'
        for mode in ["clear", "loose", "blocked"]:
            results = next(
                r["errors_mm"] for r in endpoints if r["kind"] == mode and r["x"] == pos
            )
            errors = sorted(abs(v) for _, v in results if v is not None)
            assert len(results) == 256 and all(v < 20 for v in errors)
            if mode == "blocked":
                assert not errors
                continue
            p95 = (
                f"{statistics.quantiles(errors, n=100, method='inclusive')[94]:.1f} mm"
                if errors
                else "—"
            )
            bars += f'<i class="{mode}" style="--w:{len(errors) / 2.56}%"></i><span>{len(errors)} / 256</span><span>{p95}</span>'
        bars += "</div>"
    return f"""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>第3フロント｜正面進入とサプライ投入</title>
<style>
body{{margin:0 auto;max-width:780px;font:14px/1.6 var(--font-sans,system-ui,sans-serif);font-variant-numeric:tabular-nums}}h2{{font-size:17px;margin:16px 0 5px}}p{{margin:6px 0}}small,footer{{font-size:12px;color:var(--muted-foreground,inherit)}}table{{width:100%;border-collapse:collapse;text-align:right;font-size:13px}}th,td{{padding:4px 3px;border-bottom:1px solid var(--border,#8884)}}th:first-child{{text-align:left}}summary{{cursor:pointer;font-weight:600}}details{{margin:10px 0}}.straight{{background:#17987920}}.turn{{background:#db93222b}}
.row{{display:grid;grid-template-columns:5.6em 1fr 5em 4.6em;gap:1px 7px;align-items:center;margin:8px 0;font-size:12px;text-align:right}}.row b{{grid-row:span 2;text-align:left;font-weight:500;line-height:1.3}}i{{background:var(--secondary,#8882);height:10px}}i:before{{display:block;content:"";width:var(--w);height:100%;background:var(--c)}}.clear{{--c:var(--chart-2,#138676)}}.loose{{--c:var(--chart-1,#246bc2)}}em{{display:inline-block;width:10px;height:10px;background:var(--c);margin-right:5px}}
</style>
<small>2026年12月12日　赤側第3トレンチ　空のフロントへの1球目</small>
<h2>正面から入り、かごが北寄りのときだけ向きを調整</h2>
<p>固定28配置のうち{counts[0][0]}配置、別のランダム60配置のうち{counts[1][0]}配置は旋回なし。残りは把持の手前で左に10〜25°向け、設置・腕収納後に正面へ戻した。全88配置で投入・退出までのCAD経路が成立。</p>
<details><summary>かごの位置別に必要だった旋回角を見る</summary><p>列はかごのX、行は中央から北へのずれ。0、10、20、25°の順で最初に通った角度。X 2.15〜4.0 m、横±250 mmの範囲。かごの位置は既知。</p>
<table><tr><th>南北のずれ</th><th>2.15 m</th><th>2.50 m</th><th>3.50 m</th><th>4.00 m</th></tr>{matrix}</table></details>
<h2>かご中心の35 mm手前で、止まって離す</h2>
<p>車体中心とかご中心を520 mm離し、球の解放点をフィールド座標 (4.803, 2.481) mに固定。球の水平位置に40 mmのずれを32方向に与えて静かに落とすと、全32回で縁に当たらず、2秒後の静止基準を満たした。</p>
<table><tr><th>中心間距離</th><th>中心の手前</th><th>機体の余裕</th><th>落下初期の接触</th></tr>{summary}</table>
<small>機体の余裕はCAD包絡から5 mmと補間分を引いた最小値。接触は40 mmずれ×32方向、静止と横速度0.15 m/sの4方向、解放後120 ms。接近中の高さ余裕は全案約5.4 mm。</small>
<details><summary>横速度別に収納と静止を確認する</summary><table><tr><th>解放時の横速度</th><th>5秒後の収納</th><th>2秒時点の静止</th><th>5秒時点の静止</th></tr>{checks}</table>
<p>中心間520 mm、水平ずれ40 mm。MuJoCo 2 ms刻み、32枚の側壁と底、可動かご750 g、球30 g。静止は直前0.25秒の10 ms間隔で収納かつ並進速度25 mm/s未満。速度の向きは前後左右。速度0は各方向1回。摩擦・反発・転がりは仮定。</p></details>
<h2>LiDAR正面でも、終盤は木枠の端から前後位置を測れる</h2>
<small><em class="clear"></em>端に球なし　<em class="loose"></em>両端付近に1球ずつ　右欄は補正できた回数と、その前後誤差P95</small>
{bars}
<p>片端を箱で塞いだ条件は全て補正保留。実機の低速直動1.5 m×6区間では、F405とLiDAR壁面距離の差は{min(delta):.1f}〜{max(delta):.1f} mm。上半身なしの既存ログで、競技時の保証値には使えない。</p>
<details><summary>試験範囲と未確認事項</summary><p>模擬LiDARは高さ39.8 mm、180°、上限4.5 m、距離雑音σ8 mm、欠測3%。前後±50 mm、横±25 mm、方位±2°の初期推定ずれ。静止した1走査から木枠の両端を独立に探し、両者のX差が25 mmを超えれば保留。かごは不透過円、相手機体の代わりに片側の遮蔽箱を使用。球の配置は光学試験用。</p>
<p>CAD経路、解放後の落下、木枠の観測、12月7日の既存実機ログは独立の検証。少ない縁情報からの実画像検出、実把持、設置後の滑り、吸着解除時の横速度、たわみ、走行中の測位・追従を含む通し試験は未実施。</p></details></html>"""


if __name__ == "__main__":
    (ROOT / "output/sim-review/front-forward-drop-1212.html").write_text(render())
