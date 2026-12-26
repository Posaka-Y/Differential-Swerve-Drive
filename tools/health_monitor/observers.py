"""Optional local input and ROS taps. No grabs, publishing or controller writes."""

import threading
import time
from itertools import islice

from tools.health_monitor.records import decode_topic


def pad_sample(device, e):
    """Read separate evdev queue. This does not indicate what Teleop actually sampled."""
    # EVIOCGKEY clears queued key events for this reader. Drain first, including
    # taps split across reads. Bound both reads and events for noisy devices.
    down = duration_ms = None
    remaining = 512
    try:
        for _ in range(8):
            before = remaining
            for event in islice(device.read(), remaining):
                remaining -= 1
                if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
                    down = None  # no pairing across a gap, resync via active_keys/absinfo
                elif event.type == e.EV_KEY and event.code == e.BTN_START:
                    if event.value == 1:
                        down = event.timestamp()
                    elif event.value == 0 and down is not None:
                        duration_ms = round(1000 * (event.timestamp() - down), 2)
                        down = None
            if not remaining or before == remaining:
                break
    except BlockingIOError:
        pass
    keys = set(device.active_keys())
    extra = keys - {e.BTN_START, e.BTN_EAST, e.BTN_TR, e.BTN_TL}

    def moved(code):
        axis = device.absinfo(code)
        return (
            axis
            and axis.max > axis.min
            and abs(1 - 2 * (axis.value - axis.min) / (axis.max - axis.min)) > 0.2
        )

    neutral = not any(moved(code) for code in (e.ABS_X, e.ABS_Y, e.ABS_RX, e.ABS_RY))
    hat = any(moved(code) for code in (e.ABS_HAT0X, e.ABS_HAT0Y))
    p = {
        "connected": True,
        "neutral": neutral,
        "options": e.BTN_START in keys,
        "circle": e.BTN_EAST in keys,
        "pad_r1": e.BTN_TR in keys,
        "l1": e.BTN_TL in keys,
        "extra": sorted(extra) or hat,
    }
    if duration_ms is not None:
        p.update(options_event=True, duration_ms=duration_ms)
    return p


def observe_pad(store, stop):
    from evdev import ecodes

    from tools.linux.v3_preflight import find_dualsense

    while not stop.is_set():
        try:
            device = find_dualsense()
        except OSError:
            device = None
        if device is None:
            stop.wait(1)
            continue
        try:
            while not stop.wait(0.02):
                sample = pad_sample(device, ecodes)
                with store.lock:
                    if not stop.is_set():
                        store.flight.physical.observe(sample, store.now())
        except OSError:
            with store.lock:
                if not stop.is_set():
                    store.flight.physical.observe({"connected": False}, store.now())
        finally:
            device.close()


def ros_callback(store, stop, topic, kind):
    """Reject a bad sample locally. Keep the executor and other subscriptions alive."""
    last_warning = None

    def on_message(payload, info):
        nonlocal last_warning
        try:
            sample = decode_topic(topic, kind, "cdr", payload)
            age = (time.time_ns() - info["source_timestamp"]) / 1e6
            if "input" in sample:
                sample["input"]["age_ms"] += age
                sample["input"]["source_boot"] = bytes(info.get("publisher_gid") or []).hex()
            elif not 0 <= age < 250:
                return
            with store.lock:
                if not stop.is_set():
                    store.flight.observe(sample, {}, store.now())
        except Exception as exc:  # noqa: BLE001 - contain errors at the ROS callback boundary
            now = time.monotonic()
            if last_warning is None or now - last_warning >= 1:
                last_warning = now
                with store.lock:
                    if not stop.is_set():
                        store.record_event("warn", "OBSERVE", f"{topic} 標本を破棄 {str(exc)[:120]}")

    return on_message


def observe_ros(store, stop):
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import LaserScan
    from std_msgs.msg import ByteMultiArray, String, UInt8, UInt8MultiArray

    context = Context()
    context.init(args=[])
    node = Node(
        "health_monitor_observer", context=context, enable_rosout=False, start_parameter_services=False
    )
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(node)
    types = {
        "/scan": LaserScan,
        "/cmd/teleop_input": ByteMultiArray,
        "/cmd/mode_req": UInt8MultiArray,
        "/trial/status": String,
        "/mission/state": String,
        "/mission/plan_goal": String,
        "/localization/pose": PoseWithCovarianceStamped,
        "/sysid/telemetry": String,
        "/state/polarity_ack": String,
        "/cmd/polarity_mask": UInt8,
    }
    try:
        from dsd_msgs.msg import DetectedObjectArray

        types["/perception/camera_detections"] = DetectedObjectArray
    except ImportError:
        types["/perception/camera_detections"] = String

    try:
        for topic, kind in types.items():
            node.create_subscription(
                kind,
                topic,
                ros_callback(store, stop, topic, kind.__name__),
                qos_profile_sensor_data,
                raw=True,
            )
        while not stop.is_set():
            executor.spin_once(timeout_sec=0.05)
    finally:
        executor.shutdown()
        node.destroy_node()
        context.shutdown()


def start_taps(store, stop, taps):
    def run(tap):
        try:
            tap(store, stop)
        except Exception as exc:  # noqa: BLE001 - isolate optional drivers from the monitor
            with store.lock:
                if not stop.is_set():
                    store.record_event("warn", "OBSERVE", f"{tap.__name__} 停止 {exc}")

    for tap in taps:
        threading.Thread(target=run, args=(tap,), daemon=True).start()
