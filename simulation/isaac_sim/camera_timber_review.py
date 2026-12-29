"""Build offline scene comparisons from the single-image pose tests."""

import base64
import json
from pathlib import Path

import camera_timber_rgb as m
import cv2
import numpy as np

D = m.t.OUT
PAGE = (
    Path(__file__).resolve().parents[2]
    / "output/sim-review/front-camera-timber-1212.html"
)


def main():
    runs = json.loads((D / "rgb.json").read_text())
    g = m.t.geometry()
    lines = m.sampled_map(g)
    pos = np.load(D / "lines.npz")["positions"]
    test = [r for r in runs if r["pitch"] == 40 and not r["auto"]]
    examples = []
    for i, label in [
        (0, "入口手前"),
        (70, "進入中"),
        (130, "かごの手前"),
        (200, "運搬中"),
        (289, "投入位置"),
    ]:
        row = next(r for r in test if r["sample"] == i and r["sign"] == 1 and r["tape"])
        prior = np.r_[pos[i], 0] + [0.04, -0.03, np.deg2rad(2)]
        image = cv2.imread(str(D / f"{i}.png"))[:, :, ::-1]
        obs = m.observe(image, prior, lines)
        _axis, pts, _, white, ids = obs
        xy = np.column_stack((pts, np.where(white, 0.0003, 0.089)))
        uv = (xy @ m.c.t.yaw_matrix(prior[2]) - m.EYE) @ m.basis(40)
        screen = m.CENTRE + uv[:, :2] * [m.F, -m.F] / uv[:, 2:3]
        points = [
            [round(x, 1), round(y, 1), int(k)] for (x, y), k in zip(screen, white)
        ]
        source = base64.b64encode((D / f"{i}.png").read_bytes()).decode()
        side = any(g[2][j] == "side" for j in ids)
        end = any(g[2][j] == "end" for j in ids)
        assert side and (end or white.any()) == row["full"]
        observations = "・".join(
            k
            for k, present in [
                ("左右の木枠", True),
                ("木枠の端の横材", end),
                ("白線", white.any()),
            ]
            if present
        )
        examples.append(
            {
                "img": "data:image/png;base64," + source,
                "pts": points,
                "name": label,
                "x": round(row["x"], 2),
                "obs": observations,
                "full": row["full"],
            }
        )
    counts = [
        sum(r["full"] for r in test if r["tape"] == tape) for tape in [False, True]
    ]
    page = """<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>第3トレンチの木枠と白線による位置補正</title>
<style>
:root{color-scheme:light dark;--fg:var(--foreground,CanvasText);--rule:var(--border,#82899357);--one:var(--chart-1,#418ab2);--two:var(--chart-2,#109078)}
body{margin:0;font:14px/1.5 var(--font-sans,system-ui,sans-serif);color:var(--fg)}
main{max-width:930px;margin:auto}nav{display:flex;flex-wrap:wrap;gap:5px;margin:0 0 12px}
button{color:inherit;font:inherit;border:1px solid var(--rule);border-radius:var(--radius,8px);background:transparent;padding:5px 12px;cursor:pointer}button[aria-pressed=true]{background:var(--secondary,#838f9e22);border-color:currentColor;font-weight:bold}
section{display:grid;grid-template-columns:1.9fr 1fr;gap:16px;align-items:center}
figure{position:relative;margin:0}img,svg{display:block;width:100%;height:auto;border-radius:var(--radius,8px)}svg{position:absolute;left:0;top:0}
aside{font-size:13px}strong{display:block;font-size:18px;line-height:1.4;margin:4px 0 10px}
small,footer{font-size:12px;opacity:.82}p{margin:6px 0}
label{cursor:pointer;display:inline-flex;align-items:center;gap:4px;margin-top:7px}input{margin:0}
i{display:inline-block;width:10px;height:10px;background:#65e6ff;border:1px solid #32525e;border-radius:50%;margin:0 2px 0 5px}i+i{background:#ffbd32}
h4{font-size:14px;margin:14px 0 8px;padding-top:12px;border-top:1px solid var(--rule)}
.bar{display:grid;grid-template-columns:111px 1fr 76px;align-items:center;gap:9px;font-size:13px;margin:5px 0}.val{text-align:right;font-variant-numeric:tabular-nums}
.track{height:10px;border-radius:5px;overflow:hidden;background:var(--rule)}.track div{height:100%;background:var(--one)}.bar+.bar .track div{background:var(--two)}
footer{margin-top:12px}
@media(max-width:550px){section{grid-template-columns:1fr;gap:7px}button{font-size:12px;padding:5px 7px}strong{font-size:16px;margin:0}aside{font-size:12px}.bar{grid-template-columns:92px 1fr 65px;font-size:12px}h4{font-size:13px}p{margin:2px 0}}
</style><main><nav aria-label="車体位置"></nav><section>
<figure><img alt="第3トレンチの模擬カメラ画像" width="672" height="380"><svg viewBox="0 0 672 380" aria-hidden="true"></svg></figure>
<aside><small id="coord"></small><strong id="axes"></strong><div id="detected"></div><p id="desc"></p>
<label><input type="checkbox" checked>検出点<i></i>木枠<i></i>白線</label></aside></section>
<h4>前後・左右・向きを一緒に補正できた条件数</h4><div id="bars"></div>
<footer>第3トレンチの模擬画像59枚に逆向きの初期誤差を各2通り設定（前後40 mm・左右30 mm・向き2°）。床上665 mm、俯角40°、左14°、対角92°。車体は青側に正対。かごは不透明な円柱で近似。実写・連続走行の結果は未測定。</footer></main>
<script>
const samples=SAMPLES,counts=COUNTS,$=s=>document.querySelector(s);
samples.forEach((item,k)=>{let b=document.createElement('button');b.textContent=item.name;b.onclick=()=>pick(k);$('nav').append(b)});
function pick(k){let item=samples[k];[...$('nav').children].forEach((b,j)=>b.setAttribute('aria-pressed',String(k===j)));
$('img').src=item.img;
$('svg').innerHTML=item.pts.map(([x,y,w])=>'<circle cx="'+x+'" cy="'+y+'" r="2.8" fill="'+(w?'#ffbd32':'#65e6ff')+'" stroke="#143748" stroke-width=".75"/>').join('');
$('#coord').textContent='車体中心 X = '+item.x.toFixed(2)+' m';
$('#axes').textContent=item.full?'前後・左右・向き':'左右・向きのみ';
$('#detected').textContent=item.obs;
$('#desc').textContent=item.full?'横切る線から前後位置も補正。':'横切る線を十分に検出できず、前後位置は測定輪の推定を維持。'}
$('input').onchange=e=>$('svg').style.display=e.target.checked?'block':'none';
$('#bars').innerHTML=counts.map((v,k)=>'<div class="bar"><span>'+['木枠のみ','木枠＋白線'][k]+'</span><div class="track"><div style="width:'+100*v/118+'%"></div></div><b class="val">'+v+' / 118</b></div>').join('');
pick(2)</script></html>"""
    PAGE.write_text(
        page.replace("SAMPLES", json.dumps(examples, ensure_ascii=False)).replace(
            "COUNTS", json.dumps(counts)
        )
    )


if __name__ == "__main__":
    main()
