"""Postflight-only triage. No serial, ROS, network or control interfaces."""

import contextlib
import csv
import io
import json
import struct
import tempfile
from pathlib import Path

from tools.trial_diagnostics.codes import classify


def sealed(folder):
    return (
        folder.name.startswith("cross-cycle-20261220-050630-")
        or folder.with_name(folder.name + ".SEALED.txt").exists()
    )


def read_json(path):
    return json.loads(path.read_text()) if path.is_file() else None


def sample_window(path, folder, first):
    from mcap.reader import make_reader

    rows = []
    with path.open("rb") as f:
        for _, _, message in make_reader(f).iter_messages(topics=["/trial/sample"]):
            row = json.loads(message.data[8:].rstrip(b"\0"))
            if row.get("run_id") != folder.name or any(
                row.get(k) != first[k] for k in ("boot", "epoch") if k in first
            ):
                continue
            if abs(row["t"] - first["t"]) <= 2:
                rows.append(row)
    return rows


def trace_at(path, sample):
    """Match central time and epoch, never host receive time or file offset."""
    from tools.current_size import records
    from tools.usb_margin import Decoder, reads

    at = sample["drive"][0]
    decoder = Decoder()
    for _, data in reads(path):
        for p in decoder.feed(data):
            for kind, d in records(p):
                if kind not in (0x91, 0x95) or struct.unpack_from("<QQ", d) != (
                    at,
                    sample["epoch"],
                ):
                    continue
                full = kind == 0x91
                base, size = (56, 48) if full else (32, 32)
                if not d[base - 2]:
                    return {}
                links = {}
                for unit in (1, 2, 3):
                    offset = base + (unit - 1) * size
                    measured = struct.unpack_from("<i", d, offset + size - 4)[0]
                    if abs(measured - sample["drive"][unit + 3] * 1000) > 0.51:
                        continue
                    seq = struct.unpack_from("<I", d, offset + (24 if full else 20))[0]
                    stamp = (
                        struct.unpack_from("<I", d, offset + 28)[0] if full else None
                    )
                    if seq:
                        links[unit] = (seq, stamp)
                return links
    return {}


def local_time(rows, seq, stamp):
    """STATE reports uint32 microseconds, FR01 reports uint32 milliseconds."""
    if stamp is not None:
        hits = [r for r in rows if (int(r["drive_ms"]) * 1000) & 0xFFFFFFFF == stamp]
        if len(hits) != 1:
            raise ValueError("駆動側の時刻を一意に照合できない")
        row = hits[0]
        if (seq - int(row["block_applied16"])) % 65536 not in (0, 1, 2):
            raise ValueError("駆動時刻と適用連番が不一致")
        return int(row["drive_ms"]), "STATE"
    heads = [
        int(r["drive_ms"])
        for r in rows
        if int(r["index"]) == 0 and int(r["block_applied16"]) == seq % 65536
    ]
    if len(heads) != 1:
        raise ValueError("短縮記録の適用連番が欠落または重複")
    return heads[0], "block_approx"


def extract(path, target, link, info):
    from tools.trial_diagnostics.motors import analyze_motor

    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
    if (
        not rows
        or len(rows) != info["records"]
        or int(rows[0]["drive_ms"]) != info["first_ms"]
    ):
        raise ValueError("駆動CSVの点数または先頭時刻が不一致")
    ms, method = local_time(rows, *link)
    with target.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=reader.fieldnames)
        writer.writeheader()
        writer.writerows(
            r
            for r in rows
            if abs((int(r["drive_ms"]) - ms + 2**31) % 2**32 - 2**31) <= 2000
        )
    result = analyze_motor(path, ms)
    result.update(alignment=method, applied=link[0])
    return result


def summarize(report):
    item = report["primary"]
    e = item["evidence"]
    lines = [
        f"[{item['code']}] {item['title']}  {report['trial']}",
        "出力OFF " + ("確認済み" if report["off"] is True else "未確認"),
    ]
    if report.get("context", {}).get("round_index"):
        ctx = report["context"]
        lines.append(
            f"往復 {ctx['round_index']} 回目  版 {ctx.get('variant', '不明')}  上限 {ctx.get('trial_rpm_limit', '不明')} rpm"
        )
    if e.get("phase"):
        lines.append(f"最初の停止  {e['phase']}  {e.get('cause', '')}")
    if e.get("speed_m_s") is not None:
        lines.append(
            f"測位速度 {e['speed_m_s'] * 1000:.3f} mm/s（10未満）  角速度 {e['yaw_rad_s']:+.6f} rad/s（絶対値0.02未満）"
        )
    for unit in e.get("violating_units", []):
        lines.append(
            f"ID{unit}  輪速 {e['wheel_rpm'][unit - 1]:+.3f} rpm（静止条件 |rpm| < 3）"
        )
        data = report["drives"].get(str(unit))
        if not data:
            continue
        window = data["window"]
        lines.append(
            f"  駆動時計 {data['center_ms']} ms  記録範囲 {window['first_offset_ms']}〜{window['last_offset_ms']} ms"
        )
        if data["alignment"] == "block_approx":
            lines.append("  駆動時刻は5点ブロックの先頭から推定")
        for name, m in data["motors"].items():
            inference = m["inference"]
            lines.append(f"  {name}  推定  {inference['reason']}")
            motion = m["observed"].get("motion")
            if motion:
                lines.append(
                    f"  角度変化 {motion['angle_delta_deg']:+.2f}°  RPM積分 {motion['rpm_integral_deg']:+.2f}°"
                )
            spike = m["observed"].get("spike")
            if spike:
                lines.append(
                    f"  単発時刻 {spike['drive_ms']} ms  電流指令 {spike['cmd_raw']}  返信 {spike['feedback_raw']} raw"
                )
                lines.append(
                    f"  RPM {spike['rpm']}  角度 {spike['angle_counts']} count"
                )
    for issue in report["secondary"]:
        lines.append(f"併記 [{issue['code']}] {issue['title']}")
    if report["similar"]:
        lines.append("同じ停止コードの過去記録  " + ", ".join(report["similar"][:5]))
    lines.extend("未確認  " + m for m in report["warnings"])
    return "\n".join(lines)


def history(folder, code):
    if code in ("OK", "UNKNOWN"):
        return []
    names = []
    for other in sorted(folder.parent.glob("cross-cycle-*"), reverse=True):
        if other.name >= folder.name or not other.is_dir() or sealed(other):
            continue
        try:
            result = read_json(other / "result.json")
            if result and classify(result)["primary"]["code"] == code:
                names.append(other.name)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return names


def analyze(folder, out=None):
    folder = Path(folder).resolve()
    if sealed(folder):
        raise ValueError("封印ログは対象外")
    result = read_json(folder / "result.json")
    if not result:
        raise ValueError("result.json がありません")
    out = Path(out) if out else folder / "diagnostics"
    if out.is_symlink() or out.resolve() == folder or out.name != "diagnostics":
        raise ValueError("診断結果は専用のdiagnosticsフォルダのみ")
    out.mkdir(exist_ok=True, parents=True)
    source = folder
    notes = []

    def supplemental(name):
        try:
            obj = read_json(folder / name)
            if obj is not None and not isinstance(obj, dict):
                raise ValueError("期待したJSONオブジェクトではありません")
            return obj
        except (OSError, ValueError) as exc:
            notes.append(f"{name}  {exc}")
            return None

    info = supplemental("fullrate.json")
    bag = supplemental("bag_check.json")
    first = result.get("first_stop") or {}
    files = list((folder / "bag").glob("*.mcap"))
    sample = None
    if not first and not result.get("completed"):
        notes.append("first_stopがないため停止時刻は未照合")
    drives = {}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        if first.get("t") is not None and first.get("cause") != "cycle complete":
            try:
                if len(files) != 1:
                    raise ValueError("1走1 MCAPが必要")
                rows = sample_window(files[0], folder, first)
                sample = next((r for r in rows if r["t"] == first["t"]), None)
                if sample is None:
                    raise ValueError("停止時刻と一致する試験標本なし")
                keys = ("t", "phase", "round_index", "vx", "drive", "odometry")
                with (stage / "host.csv").open("w", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(keys)
                    writer.writerows([r.get(k) for k in keys] for r in rows)
                if info is None:
                    from tools.fullrate.decode import analyze as decode

                    source = stage / "decoded"
                    source.mkdir()
                    (source / "bag").symlink_to(
                        folder / "bag", target_is_directory=True
                    )
                    with contextlib.redirect_stdout(io.StringIO()):
                        decode(source)
                    info = read_json(source / "fullrate.json")
                links = trace_at(files[0], sample)
                for unit in (1, 2, 3):
                    try:
                        if unit not in links:
                            raise ValueError("中央時刻・運転世代・輪速を照合できない")
                        name = f"motor_{unit}.csv"
                        drives[str(unit)] = extract(
                            source / name,
                            stage / name,
                            links[unit],
                            info["units"][unit - 1],
                        )
                    except (OSError, ValueError, IndexError, KeyError) as exc:
                        notes.append(f"ID{unit} {exc}")
            except Exception as exc:  # noqa: BLE001 - preserve the first stop even on corrupt MCAP
                notes.append(f"詳細解析不可 {exc}")
        report = classify(result, sample, bag, info)
        report.update(
            context={
                k: result[k]
                for k in (
                    "variant",
                    "round_index",
                    "trial_rpm_limit",
                    "drive_tag",
                    "boot",
                    "epoch",
                )
                if k in result
            },
            schema=1,
            trial=folder.name,
            off=result.get("off"),
            drives=drives,
            warnings=notes,
            similar=history(folder, report["primary"]["code"]),
        )
        report["windows"] = sorted(p.name for p in stage.glob("*.csv"))
        (stage / "summary.txt").write_text(summarize(report) + "\n")
        (stage / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        )
        try:
            old = read_json(out / "report.json") or {}
        except ValueError:
            old = {}
        for name in (
            "host.csv",
            "motor_1.csv",
            "motor_2.csv",
            "motor_3.csv",
            "summary.txt",
            "report.json",
        ):
            if (stage / name).exists():
                (stage / name).replace(out / name)
            elif old.get("trial") == folder.name and name in old.get("windows", []):
                (out / name).unlink(missing_ok=True)
    return report
