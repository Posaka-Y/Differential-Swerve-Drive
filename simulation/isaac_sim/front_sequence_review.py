"""Create the self-contained Front3 simulation review from verified logs."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "tmp/front-sequences"


def rows(name, n):
    result = list(map(json.loads, (D / (name + ".jsonl")).read_text().splitlines()))
    assert (
        len(result) == n
        and len(
            {(r["mode"], r["x"], r["dy"], r.get("extension", 0.295)) for r in result}
        )
        == n
    )
    for row in result:
        if row.get("passed"):
            final = row["attempts"][-1]
            assert final["placed"] and all(
                abs(a - b) < 0.00001
                for a, b in zip(final["release"], [4.783, 2.481, 0.387891])
            )
    return result


def count(data):
    return sum(bool(r.get("passed")) for r in data)


def load(name):
    return json.loads((D / (name + ".json")).read_text())


def diagram(view, angle, arc):
    def coords(key):
        return " ".join(f"{x},{y}" for x, y in view[key])

    x, y = view["target"]
    state = "把持点が隠れる" if not angle else "把持点が見える"
    return f"""<div style="flex:1;min-width:0"><b>θ {angle}°　{state}</b>
    <svg viewBox="0 0 336 190" width="100%" style="display:block;overflow:hidden;border-radius:8px;margin:5px 0" role="img" aria-label="{state}">
    <rect width="336" height="190" fill="#162735"/>
    <path d="M0 95H336M168 0V190" stroke="#547281" stroke-dasharray="3 6"/>
    <polygon points="{coords("rim")}" fill="none" stroke="#64dfda" stroke-width="5"/>
    <polygon points="{coords("ball")}" fill="#ee9149"/>
    <circle cx="{x}" cy="{y}" r="8" fill="none" stroke="#fff" stroke-width="2.5" stroke-dasharray="{"3 3" if not angle else "none"}"/>
    <path d="M{x} {y + 10} L{x} 73 L{min(263, x)} 88" stroke="#fff" fill="none"/>
    <text x="{min(263, x)}" y="107" fill="#fff" font-size="15" text-anchor="middle">把持点</text>
    <text x="168" y="170" fill="#9aefe5" font-size="16" text-anchor="middle">見える縁の弧　{arc:g}°</text></svg></div>"""


def render():
    comparison = rows("transfer", 180)
    refined = [r for r in rows("refine", 88) if r["extension"] == 0.304]
    hold = rows("holdout", 60)
    camera = load("camera")
    errors = load("errors")
    watch = load("guard")
    assert len(camera) == 19 and len(errors) == 32 and len(watch) == 336
    modes = {
        "rear": "後ろ向き",
        "flip": "前進後に180°反転",
        "front": "正面のまま",
        "oblique": "左20°",
        "oblique25": "左25°",
    }
    bars = ""
    for mode, name in modes.items():
        group = [r for r in comparison if r["mode"] == mode]
        assert len(group) == 36
        n = count(group)
        bars += f'<div class="bar"><span>{name}</span><i style="--n:{100 * n / 36:.2f}%"></i><b>{n} / 36</b></div>'
    cells = (
        "<tr><th>南北のずれ</th>"
        + "".join(f"<th>{x:.2f} m</th>" for x in sorted({r["x"] for r in refined}))
        + "</tr>"
    )
    for y in sorted({r["dy"] for r in refined}, reverse=True):
        cells += f"<tr><th>{y * 1000:+.0f} mm</th>"
        for row in sorted([r for r in refined if r["dy"] == y], key=lambda r: r["x"]):
            cells += (
                '<td class="ok">○</td>'
                if row.get("passed")
                else '<td class="bad">×</td>'
            )
        cells += "</tr>"
    central = [r for r in refined if abs(r["dy"]) <= 0.25]
    assert len(central) == count(central) == 28
    data = [v for v in camera if v["yaw"] == 115 and v["extension"] == 0.304]
    assert len(data) == 8
    for v in data:
        obs = v["observations"][-1]
        assert (
            obs["arc"][-1] and "after_s" in obs and abs(obs["delta_deg"] - 168) < 0.01
        )
    straight, offset = next(v["observations"] for v in data if v["bearing"] == 0)
    views = load("projection")
    figures = diagram(views[0], 0, straight["arc"][1]) + diagram(
        views[1], 12, offset["arc"][1]
    )
    trials = next(
        r
        for r in errors
        if r["extension"] == 0.304
        and r["offset"] == 0.02
        and r["bias"] == 12
        and r["tilt"] == 0
    )
    assert trials["valid"] == 256
    guard = ""
    for loss, label in [
        (0.35, "反射35%欠測"),
        (0.70, "70%欠測＋手前に1球"),
        (1.0, "全欠測＋手前に1球"),
    ]:
        guard += f"<tr><th>{label}</th>"
        for shift in [0.0, 0.01, 0.03, 0.06]:
            sample = [r for r in watch if r["loss"] == loss and r["shift"] == shift]
            assert sum(r["accept"] + r["unknown"] + r["moved"] for r in sample) == 672
            guard += f"<td>{sum(r['accept5'] for r in sample)}</td>"
        guard += "</tr>"
    return f"""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>第3トレンチのかご把持｜シーケンス比較</title>
<style>
body{{margin:0 auto;max-width:780px;font:14px/1.55 var(--font-sans,system-ui,sans-serif);font-variant-numeric:tabular-nums}}
h2{{font-size:17px;margin:16px 0 5px}}p{{margin:6px 0}}small,footer{{font-size:12px;color:var(--muted-foreground,inherit)}}
.bar{{display:grid;grid-template-columns:9em 1fr 4em;gap:8px;align-items:center;font-size:13px;margin:5px 0}}.bar b{{text-align:right}}
i{{height:12px;background:var(--secondary,#8882)}}i:before{{content:"";display:block;height:100%;width:var(--n);background:var(--chart-2,#168979)}}
table{{width:100%;border-collapse:collapse;font-size:13px;text-align:center}}th,td{{padding:4px 2px;border-bottom:1px solid var(--border,#8885)}}th:first-child{{text-align:left}}.ok{{background:#20ac841c}}.bad{{background:#e4823a33}}details{{margin:10px 0}}summary{{cursor:pointer;font-weight:600}}footer{{padding:8px 0}} 
</style>
<small>赤側・第3トレンチ　2026年12月12日　低位置CADと模擬センサー</small>
<h2>カメラを動かす角度で、かごの縁の見え方が変わる</h2>
<div style="display:flex;gap:10px;font-size:13px">{figures}</div>
<small>カメラ座標への投影図。橙は保持球、水色はかごの外縁、白丸は狙う点。角度は正対姿勢からの差。球はカメラと一緒に動く。図では機構を省略し、弧の数値には可動部の遮蔽を含めた。</small>
<h2>かごを確認してから投入・退出まで、経路が通った配置数</h2>
<p>各36配置。サプライを保持し、停止してカメラ側をかごに向け、腕を反転。搬送中に腕と車体を協調させ、同じフィールド座標に設置・投入した。</p>
{bars}
<small>進入方向から見たLiDARの向き。観察時R 295 mm。位置が既知の静止かごに対するCAD判定。実際に掴めた回数は未測定。</small>
<h2>左25°のまま、観察姿勢と掴む場所を調整</h2>
<p>R 304 mmで、掴む位置を増やした結果、横ずれ±250 mm以内は<b>28 / 28配置</b>、別のランダム配置は<b>{count(hold)} / 60</b>。±300 mmと±330 mmを含めると{count(refined)} / 44配置。</p>
<details><summary>かごの位置ごとの結果を開く</summary>
<p>列はかご中心のフィールドX。行はトレンチ中央からのずれ。北が正。○は経路成立、×は試した候補が全て棄却。</p>
<table>{cells}</table>
<p>入口外の車体中心 (1.462, 2.481) mから開始。かごはX 2.15〜4.00 m。ランダム試験は同じX範囲、横±250 mmの一様乱数。把持点は手前の縁から最大25°ずらし、搬送しながらかごの向きを戻す。設置中心 (4.838, 2.481) m、球解放 (4.783, 2.481) m。横330 mmではかご外周と木枠の隙間は1.5 mmで、5 mmの検査余白を下回る。</p></details>
<h2>保持球を避けて縁を見る</h2>
<p>中央配置の正対観察では把持点が球に隠れた。θを12°ずらすと縁が{offset["arc"][1]:g}°分見えた。そこからθを168°回しながらR・Zも動かし、縁の上まで{offset["direct"]:.2f}秒、下降を含め{offset["after_s"]:.2f}秒。</p>
<h2>撮影後にLiDARで再確認し、把持を続けると判定した回数</h2>
<p>各672試行。模擬LiDARの3走査のうち2回以上で円弧が取れ、中心のずれが5 mm以内なら続行。0 mm列は多いほどよく、移動後の列は少ないほどよい。</p>
<table><tr><th>実際の移動量</th><th>0 mm</th><th>10 mm</th><th>30 mm</th><th>60 mm</th></tr>{guard}</table>
<details><summary>検証条件と未確認事項</summary>
<p>観察は下向きOV4689の暫定対角92°。縁の見え方は動くリンクのCADと保持球を使った投影。別の誤差試験では既知半径の輪郭点に1 pxの雑音、初期XY各±20 mm、水平な縁を仮定。撮影後30 mmランダム方向に動くと、再観測なしで爪先が縁から半径方向5 mm以内に収まったのは{trials["within5"][2]} / 256回。実画像の検出・実際の爪の許容差は未検証。</p>
<p>移動確認は床上39.8 mm、視野180°、距離雑音σ8 mm、仮の照合原点誤差σ2 mm、28配置×24乱数。移動後に静止したかごの下部を円で近似。網目は独立欠測で代用し、相手機体による遮蔽、車体の傾き、3走査中の連続移動、初回の粗探索は含めていない。判定はオフライン試作。</p>
<p>実機のアーム追従、吸着維持、把持力、押し合いの力、設置時の滑り、球の落下と収納、自己位置推定の累積誤差は未検証。かごとの意図的な接触区間は爪の接触判定を除外。アームと車体の同期は運動学上の補間。</p></details>
<footer>センサー増設なし。カメラの用途は把持前の縁の確認。フィールド座標の補正には固定木枠を使う。</footer></html>"""


if __name__ == "__main__":
    (ROOT / "output/sim-review/front-sequence-1212.html").write_text(render())
