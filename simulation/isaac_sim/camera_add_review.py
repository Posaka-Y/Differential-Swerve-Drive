"""Generate a self-contained comparison from camera_add_trials.py data."""

import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "tmp/camera-add-1212"
PAGE = ROOT / "output/sim-review/front-camera-add-1212.html"


def main():
    data = json.loads((D / "results.json").read_text())
    runs = data["runs"]
    assert len(runs) == 8

    def shot(i, h):
        return "data:image/png;base64," + base64.b64encode(
            (D / f"{i}-{h}.png").read_bytes()
        ).decode("ascii")

    panels = []
    for key, label in [
        ("stow", "収納時"),
        ("150", "150 mm 上"),
        ("50", "50 mm 上"),
        ("10", "10 mm 上"),
        ("0", "把持位置"),
    ]:
        cols = []
        for i, name in [(0, "球拾い兼用の向き"), (3, "かご専用の向き")]:
            arc = min(r["stages"][key]["min_arc"][i] for r in runs)
            cnt = sum(r["stages"][key]["aim"][i] for r in runs)
            cols.append({"name": name, "img": shot(i, key), "arc": arc, "n": cnt})
        panels.append([label, cols])
    html = """<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>かご専用カメラの視野と把持点の見え方</title>
<style>
:root{color-scheme:light dark;--ink:var(--foreground,CanvasText);--edge:var(--border,#8498a855);--a:var(--chart-2,#2885b0);--b:var(--chart-1,#0b9f8b)}
body{margin:0;color:var(--ink);font:14px/1.5 var(--font-sans,system-ui,sans-serif)}
main{max-width:960px;margin:auto}header,section{display:grid;grid-template-columns:1fr 1fr;gap:14px}
nav{display:flex;gap:4px;margin:0 0 12px;flex-wrap:wrap}
button{border-radius:var(--radius,7px);font:inherit;color:inherit;padding:5px 10px;background:transparent;border:1px solid var(--edge);cursor:pointer}
button[aria-pressed=true]{background:var(--secondary,#979fa922);border-color:currentColor;font-weight:bold}
article{--tone:var(--a);min-width:0}article+article{--tone:var(--b)}
img{width:100%;aspect-ratio:672/380;display:block;border-radius:var(--radius,7px);margin:6px 0 9px}
.bar{height:7px;background:var(--edge);border-radius:5px;overflow:hidden}.bar i{height:100%;display:block;background:var(--tone)}
.stat{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:3px;margin:5px 0}
strong{font-size:18px;font-variant-numeric:tabular-nums}small,footer{font-size:12px;opacity:.8}
footer{margin-top:14px;border-top:1px solid var(--edge);padding-top:9px}
@media(max-width:520px){main{font-size:12px}button{padding:4px 6px}section{gap:8px}strong{font-size:16px}}
</style>
<main><nav aria-label="グリッパーと縁の高低差"></nav><section aria-live="polite"></section>
<footer>固定カメラの高さはともに床上665 mm。左は後ろ300・右300 mm、俯角50°。右は後ろ225・右300 mm、俯角21°。手先カメラを残して比較。<br>
黄色はかごの上縁。画像は代表姿勢のCAD投影。数値は8姿勢 × 13位置での見える縁の最小合計角と、狙う一点が見えた条件数。対角92°を仮定し、かご中心を基準と水平20 mmずらした12方向で評価。実写の認識率や把持成功率は未測定。</footer></main>
<script>
const rows=DATA,nav=document.querySelector('nav'),stage=document.querySelector('section');
rows.forEach(([text],i)=>{let b=document.createElement('button');b.textContent=text;b.onclick=()=>pick(i);nav.append(b)});
function pick(i){[...nav.children].forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
stage.innerHTML=rows[i][1].map(c=>'<article><b>'+c.name+'</b><img alt="'+c.name+' '+rows[i][0]+'" src="'+c.img+'">'+
'<div class="stat"><span>見える縁の最小値</span><strong>'+c.arc+'°</strong></div><div class="bar"><i style="width:'+c.arc/3.6+'%"></i></div>'+
'<div class="stat"><span>把持点が見えた条件</span><strong>'+c.n+'<small> / 104</small></strong></div></article>').join('')}
pick(0)
</script></html>"""
    PAGE.write_text(html.replace("DATA", json.dumps(panels, ensure_ascii=False)))


if __name__ == "__main__":
    main()
