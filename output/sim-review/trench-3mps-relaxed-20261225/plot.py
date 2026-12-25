"""Re-run the selected FF4 trace and plot speed and geometry comparisons."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.font_manager import fontManager
from relax import D, base, jobs, np, patch, route

fontManager.addfont("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
plt.rcParams.update(
    {
        "font.family": "Noto Sans CJK JP",
        "font.size": 11,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.edgecolor": "#97a6b5",
        "text.color": "#172940",
        "axes.labelcolor": "#172940",
        "axes.titleweight": "bold",
    }
)
fig = plt.figure(figsize=(15, 9), layout="constrained")
gs = fig.add_gridspec(2, 2, width_ratios=[1, 1.9])
ax = fig.add_subplot(gs[:, 0])
speed = fig.add_subplot(gs[0, 1])
detail = fig.add_subplot(gs[1, 1])
for l, b, r, t in base.TIMBER_BOXES.values():
    ax.add_patch(Rectangle((l, b), r - l, t - b, color="#ac8557"))
for y in [0.519, 2.481, 4.443, 6.405]:
    ax.scatter(3.5, y, s=38, c="#172940", zorder=5)
    ax.text(3.39, y, str(4 - round((y - 0.519) / 1.962)), ha="right", va="center")
ax.scatter(6.452, 3.462, marker="D", color="#172940", s=45, zorder=5)
ax.text(6.452, 3.65, "Home", ha="center")
ax.set(
    aspect="equal", xlim=(3.05, 7.05), ylim=(-0.08, 7), xlabel="X  (m)", ylabel="Y  (m)"
)
ax.set_title("青側の車体中心経路  /  茶色は木枠", loc="left")
cases = {c[0]: c for c, ff in jobs()}
for name, label, color, ls in [
    ("F20", "F20  現行形状", "#637287", ":"),
    ("G1-30-20", "G1  拡大フィレット", "#d74d32", "--"),
    ("G2-30-20", "G2  緩和曲線", "#8656ac", "-."),
    ("G3Y-18-12-22", "G3Y  訪問順変更", "#007f80", "-"),
]:
    case = cases[name]
    plan = route(case)
    t = np.arange(0, plan.duration, 0.005)
    refs = [plan.sample(s) for s in t]
    p = plan.home + np.array([r.position for r in refs])
    v = np.array([abs(r.velocity) for r in refs])
    ax.plot(p.real, p.imag, ls, color=color, lw=2, alpha=0.9)
    speed.plot(t, v, ls, color=color, lw=1.8, label=label)
speed.set(
    xlim=(0, 42),
    ylim=(-0.06, 3.35),
    ylabel="計画速度  (m/s)",
    xlabel="出発からの時間  (s)",
)
speed.set_title("各案の全周速度  /  停止 1 秒 × 5 回", loc="left")
speed.legend(ncol=2, loc="upper right", fontsize=10, framealpha=0.92)
original = base.e.Plant.__init__


def init(self, unused, *args):
    original(self, 4, *args)


def summarize(self, z, stops):
    self.z = z
    print("guard_mm", 1000 * z[::2, 4].max())


with (
    patch.object(base.e.Plant, "__init__", init),
    patch.object(base, "route", return_value=plan),
    patch.object(base.Bench, "summarize", summarize),
):
    out, actual, _ = base.run(case)
assert abs(out["sil_peak"] - 3.082691) < 1e-6
true = abs(np.gradient(actual, 0.005))
print("SIL >= 3 s", sum(true >= 3) * 0.005)
idx = v >= 3 - 1e-9
print(t[idx][[0, -1]], p[idx][[0, -1]])
detail.plot(t, v, color="#007f80", lw=2.3, label="計画  3.000 m/s")
detail.plot(t, true, color="#e48217", lw=1.9, label="SIL  3.083 m/s")
detail.set(
    xlim=(15, 19.6), ylim=(0, 3.4), xlabel="出発からの時間  (s)", ylabel="速度  (m/s)"
)
detail.set_title("G3Y-18-12-22  /  4 → 1 の北行区間  /  FF=4", loc="left")
detail.legend(loc="upper right")
for a in (speed, detail):
    a.grid(color="#e3e8ee")
    a.axhline(3, color="#6c798a", lw=0.8, ls=":")
fig.suptitle(
    "青4トレンチ   |   3.0 m/s 到達と閉ループ追従の比較", fontsize=18, weight="bold"
)
fig.savefig(D / "comparison.png", dpi=160)
