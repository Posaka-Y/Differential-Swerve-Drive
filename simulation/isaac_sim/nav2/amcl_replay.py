"""Exercise the installed Nav2 AMCL lifecycle node on one prepared F405 replay."""
import argparse
from array import array
import json
import math
import os
from pathlib import Path
import subprocess
import time

import numpy as np
import rclpy
from ament_index_python.packages import get_package_prefix
from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
from lifecycle_msgs.srv import ChangeState
from lifecycle_msgs.msg import Transition
from nav_msgs.msg import OccupancyGrid
from nav2_msgs.srv import SetInitialPose
from rclpy.qos import DurabilityPolicy, QoSProfile
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
from tf2_msgs.msg import TFMessage


def quaternion(q, yaw):
    q.z, q.w = math.sin(yaw/2), math.cos(yaw/2)


def transform(parent, child, pose, stamp):
    tf = TransformStamped()
    tf.header.frame_id, tf.child_frame_id, tf.header.stamp = parent, child, stamp
    tf.transform.translation.x, tf.transform.translation.y = map(float, pose[:2])
    quaternion(tf.transform.rotation, pose[2])
    return tf


def compose(a, b):
    c, s = math.cos(a[2]), math.sin(a[2])
    return [a[0]+c*b[0]-s*b[1], a[1]+s*b[0]+c*b[1], a[2]+b[2]]


def replay(data, params, logfile, initial_std_m, initial_std_deg, laser=None):
    binary = Path(get_package_prefix("nav2_amcl")) / "lib/nav2_amcl/amcl"
    proc = subprocess.Popen([str(binary), "--ros-args", "--params-file", str(params)], stdout=logfile,
                            stderr=subprocess.STDOUT)
    node = rclpy.create_node("f405_replay")
    def wait(test, label, timeout=10.):
        deadline = time.monotonic()+timeout
        while not test():
            if proc.poll() is not None or time.monotonic()>deadline:
                raise RuntimeError(f"AMCL did not acknowledge {label}; see node log")
            rclpy.spin_once(node, timeout_sec=.01)
    try:
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        map_pub = node.create_publisher(OccupancyGrid, "map", latched)
        static = node.create_publisher(TFMessage, "tf_static", latched)
        tf_pub = node.create_publisher(TFMessage, "tf", 100)
        scan_pub = node.create_publisher(LaserScan, "scan", 10)
        init_client = node.create_client(SetInitialPose, "set_initial_pose")
        updates = {}
        def on_tf(msg):
            for tf in msg.transforms:
                if (tf.header.frame_id,tf.child_frame_id) == ("map","odom"):
                    q = tf.transform.rotation
                    updates[Time.from_msg(tf.header.stamp).nanoseconds] = [
                        tf.transform.translation.x, tf.transform.translation.y, 2*math.atan2(q.z,q.w)]
        node.create_subscription(TFMessage, "tf", on_tf, 100)
        client = node.create_client(ChangeState,"amcl/change_state")
        wait(client.service_is_ready, "lifecycle service")
        def transition(number):
            request = ChangeState.Request()
            request.transition.id = number
            future = client.call_async(request)
            wait(future.done, "lifecycle transition")
            if not future.result().success:
                raise RuntimeError(f"Transition {number} failed")
        transition(Transition.TRANSITION_CONFIGURE)
        msg = OccupancyGrid()
        msg.header.frame_id = "map"
        msg.info.resolution = float(data["resolution"])
        msg.info.height, msg.info.width = data["grid"].shape
        msg.info.origin.position.x, msg.info.origin.position.y = map(float,data["origin"])
        msg.info.origin.orientation.w = 1.
        msg.data = array("b",data["grid"].tobytes())
        map_pub.publish(msg)
        # DDS delivery of the latched grid can lag behind the lifecycle service.
        # Wait for this instance to enter its map callback before activating it.
        map_notice = f"Received a {msg.info.width} X {msg.info.height} map"
        wait(lambda: map_notice in Path(logfile.name).read_text(), "map reception")
        start = node.get_clock().now().nanoseconds
        stamp = Time(nanoseconds=start).to_msg()
        if laser is None:
            laser = data["laser"]
        static.publish(TFMessage(transforms=[transform("base_link","laser",laser,stamp)]))
        transition(Transition.TRANSITION_ACTIVATE)
        wait(lambda: scan_pub.get_subscription_count()>0 and init_client.service_is_ready()
             and tf_pub.get_subscription_count()>=2, "subscriptions")
        tf_pub.publish(TFMessage(transforms=[transform("odom","base_link",[0.,0.,0.],stamp)]))
        init = PoseWithCovarianceStamped()
        init.header.frame_id = "map"
        init.pose.pose.position.x, init.pose.pose.position.y = map(float,data["seed"][:2])
        quaternion(init.pose.pose.orientation,data["seed"][2])
        init.pose.covariance[0] = init.pose.covariance[7] = initial_std_m**2
        init.pose.covariance[35] = math.radians(initial_std_deg)**2
        initial_response = init_client.call_async(SetInitialPose.Request(pose=init))
        wait(initial_response.done, "initial pose")
        initial_response.result()
        tf_est = list(data["seed"])
        estimates = []
        for i, t in enumerate(data["t"]):
            ns = start+round(t*1e9)
            stamp = Time(nanoseconds=ns).to_msg()
            tf_pub.publish(TFMessage(transforms=[transform("odom","base_link",data["odom"][i],stamp)]))
            if data["enabled"][i]:
                scan = LaserScan()
                scan.header.frame_id, scan.header.stamp = "laser", stamp
                scan.angle_min, scan.angle_max = math.pi/2, -math.pi/2
                scan.angle_increment = -math.pi/720
                scan.range_min, scan.range_max = .1, float(data.get("range_max", 6.))
                scan.ranges = array("f", data["ranges"][i].astype(np.float32).tobytes())
                scan_pub.publish(scan)
                # AMCL republishes map->odom for each processed scan. Its stamp
                # includes transform_tolerance, even when the filter holds its pose.
                key = ns+100_000_000
                wait(lambda: key in updates, f"scan {i}")
                tf_est = updates[key]
            estimates.append(compose(tf_est,data["odom"][i]))
        metrics = {}
        series_by_name = {"odom": data["raw"], "amcl": estimates}
        if "legacy" in data:
            series_by_name["legacy"] = data["legacy"]
        for name, series in series_by_name.items():
            delta = np.asarray(series)-data["truth"]
            xy = np.linalg.norm(delta[:,:2],axis=1)*1000
            yaw = np.degrees(np.arctan2(np.sin(delta[:,2]),np.cos(delta[:,2])))
            # Hold each sampled threshold decision until the next scan timestamp.
            over_20mm_s = np.sum(np.diff(data["t"]) * (xy[:-1] > 20.))
            metrics[name] = dict(over_20mm_s=float(over_20mm_s), rmse_mm=float(np.sqrt(np.mean(xy**2))), peak_mm=float(max(xy)),
                                 final_mm=float(xy[-1]), yaw_rmse_deg=float(np.sqrt(np.mean(yaw**2))))
        return dict(laser=list(laser), metrics=metrics, t=data["t"].tolist(), amcl=estimates)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        node.destroy_node()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--params",type=Path,default=Path(__file__).with_name("amcl.yaml"))
    parser.add_argument("--domain",type=int,required=True,help="Unused local ROS domain for this replay")
    parser.add_argument("--initial-std-m", type=float, default=.015)
    parser.add_argument("--initial-std-deg", type=float, default=.6)
    parser.add_argument("--laser", nargs=3, type=float, metavar=("X_M", "Y_M", "YAW_RAD"),
                        help="Override the estimator mount without changing the recorded scans")
    args = parser.parse_args()
    os.environ.update(ROS_DOMAIN_ID=str(args.domain), ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST")
    rclpy.init()
    try:
        with np.load(args.input) as data, args.output.with_suffix(".log").open("w") as log:
            result = replay(data,args.params,log,args.initial_std_m,args.initial_std_deg,args.laser)
        args.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
        print(result["metrics"])
    finally:
        rclpy.shutdown()
