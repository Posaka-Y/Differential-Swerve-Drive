"""Compact local report. Raw traces and review responses stay under tmp."""

import csv
import json

import numpy as np
from night25_data import KEYS, LIMIT


def publish(out, status, records):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    stage = status["stage"]
    lab = [dict(stage=4, **r) for r in status.get("lab", [])]
    rows = records + lab
    with (out / "cases.csv").open("w") as f:
        w = csv.DictWriter(
            f, list(dict.fromkeys(k for r in rows for k in r)) or ["stage"]
        )
        w.writeheader()
        w.writerows(rows)
    result = "合格" if status["passed"] else "不合格"
    lines = [
        "# 12月25日　方位差と舵差の再現",
        f"**段階{stage}　{result}**　{status['reason']}。実機採用・走行許可の判定外。",
        f"[条件別CSV](cases.csv)　{len(rows)}走、例外・欠測 {sum(bool(r.get('error') or r.get('failed')) for r in rows)}件。"
        + "[固定条件と定義](contract.md)・[計画](plan.md)",
    ]
    if status.get("timed_out"):
        lines.append(
            f"時間上限により {status['timed_out']}件が未完了。欠測として扱った。"
        )
    lines.append(
        "232836の最大方位差2.583°は出発差0.001°、車体回転1.896°、参照変化−0.687°。現行模型は車体回転0.130°、参照変化−0.046°で、双方を過小評価。"
    )
    labels = ["方位 °", "舵p95 °", "位置 mm", "遅れ ms"]
    if "model" in status:
        real, base, model = [status[k] for k in ("real", "base", "model")]
        lines += [
            "## "
            + ("留保" if real[0]["name"] == "184927" else "調整")
            + "　実測 / 現行模型 / 最良模型",
            "|走行|" + "|".join(labels) + "|",
            "|---|---:|---:|---:|---:|",
        ]
        for r, b, m in zip(real, base, model):
            lines.append(
                "|"
                + r["name"]
                + "|"
                + "|".join(" / ".join(f"{v[k]:.3f}" for v in (r, b, m)) for k in KEYS)
                + "|"
            )
        a, b, c = [
            np.array([[r[k] for k in KEYS] for r in group])
            for group in (real, base, model)
        ]
        den = (
            abs(a - b)[:, :2] * 0.5
            if real[0]["name"] != "184927"
            else np.broadcast_to(LIMIT, a.shape)
        )
        q = abs(c - a)[:, : den.shape[1]] / np.maximum(den, 1e-12)
        i, j = np.unravel_index(q.argmax(), q.shape)
        lines.append(
            f"最悪は{real[i]['name']}の{labels[j]}。絶対誤差 {abs(a[i, j] - b[i, j]):.3f} → {abs(a[i, j] - c[i, j]):.3f}、許容 {den[i, j]:.3f}。"
            + "残る超過は"
            + (
                "、".join(dict.fromkeys(labels[k] for _, k in np.argwhere(q > 1)))
                or "なし"
            )
            + "。"
        )
        lines.append(
            "最良の追加項 `" + json.dumps(status["best"], sort_keys=True) + "`。"
        )
    if stage == 2 and "model" in status and not status["passed"]:
        lines.append(
            "不足項の識別には、同一時計での局別の実舵角・車輪周速・接地点の横速度・測位補正の適用時刻と電圧の対応が必要。"
        )
    if "lab" in status:
        lines.append(
            f"接触計算は{len(status['lab'])}走中、停止・未収束・欠測 {sum(r['failed'] or r['reason'] != 'settled' for r in status['lab'])}走。"
        )
    if "controls" in status:
        lines.append(
            f"制御通過 {status['n_eligible']}案。標準2.0の必要改善量は {status['tolerance']:.3f}°超。"
        )
        for ctrl, group in zip(status["controls"][1:], status["planar"][1:]):
            delta = [r["yaw"] - b["yaw"] for r, b in zip(group, status["planar"][0])]
            lines.append(
                f"- {ctrl} の方位差変化（標準、内側、加速案） "
                + ", ".join(f"{v:+.3f}°" for v in delta)
            )
    lines += [
        "**実機で最初に確かめる1項目**　外部カメラの車体方位をジャイロ積算と同時刻で照合し、旋回ピークが実回転か推定差かを分ける。"
    ]
    if "cut" in status:
        lines += [
            "## 動力断　順位付け対象外",
            "[標準2.0 全区間CSV](cut.csv)。0.31秒で275 mm、終速0.79 m/sから等減速で外挿。負の余裕は壁との重なり。",
        ]
        for mode, name in [
            ("all", "全局断"),
            ("unit3", "3番断・残り2局が30 ms後から制動する仮定"),
        ]:
            d = status["cut"][mode]
            t, x, y, _v, length, gap, u, w, _ = d["worst"]
            lines.append(
                f"- {name}　最小 {1000 * gap:.0f} mm。{t:.3f}秒 ({x:.3f}, {y:.3f}) mで断、最接近 ({u:.3f}, {w:.3f}) m。その時の停止距離 {length:.3f} m、全区間最長 {d['longest']:.3f} m。"
            )
        fig, ax = plt.subplots(figsize=(9, 2.15), layout="constrained")
        a = np.loadtxt(out / "cut.csv", delimiter=",", skiprows=1, usecols=(1, 6))
        for g, name, col in zip(
            np.split(a, 2),
            ["All off", "Unit 3 off, two braking"],
            ["#ac422c", "#146d79"],
        ):
            ax.plot(g[:, 0], g[:, 1] * 1000, label=name, color=col, lw=1.35)
        ax.axhline(0, color="#353535", ls="--", lw=0.8)
        ax.set(xlabel="Cut time (s)", ylabel="Min. clearance (mm)", xlim=(0, a[-1, 0]))
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(ncols=2, fontsize=8, frameon=False)
        fig.savefig(out / "clearance.png", dpi=160)
        plt.close(fig)
        lines += ["![断時刻別の最小余裕](clearance.png)"]
    temp = out / "README.tmp"
    temp.write_text("\n\n".join(lines).replace("|\n\n|", "|\n|") + "\n")
    temp.replace(out / "README.md")
