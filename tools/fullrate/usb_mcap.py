"""Offline export of recorded USB reads to the legacy /trial/usb CDR topic."""
import argparse
import json
import struct
from pathlib import Path

INDEX = struct.Struct("<QI")


def indexed(folder):
    with (folder/"fullrate.usb").open("rb") as source, (folder/"fullrate.index").open("rb") as index:
        while header := index.read(INDEX.size):
            ns, n = INDEX.unpack(header)
            if not 0 < n <= 4096:
                raise ValueError("invalid USB read size")
            raw = source.read(n)
            if len(raw) != n:
                raise ValueError("truncated USB capture")
            yield ns, raw
        if source.read(1):
            raise ValueError("missing read timestamps")


def messages(folder):
    batch = []
    for ns, raw in indexed(folder):
        if batch and (ns-batch[0][1] >= 20_000_000 or len(batch) >= 128):
            yield batch[-1][1], json.dumps(batch, separators=(",", ":"))
            batch = []
        batch.append(("rx",ns,raw.hex()))
    if batch:
        yield batch[-1][1], json.dumps(batch, separators=(",", ":"))


def export(folder):
    meta = json.loads((folder/"fullrate_capture.json").read_text())
    if meta["error"] or meta["dropped_batches"] or not meta["binding"]:
        raise ValueError("incomplete USB capture")
    path = folder/"bag"/"trial_usb.mcap"
    try:
        from mcap.writer import Writer
    except ImportError:
        # The mini PC has Jazzy with the MCAP storage plugin, but may not
        # have the standalone Python mcap package.
        import rosbag2_py as rb
        from rclpy.serialization import serialize_message
        from std_msgs.msg import String
        if path.parent.exists():
            raise FileExistsError(path.parent)
        writer = rb.SequentialWriter()
        writer.open(rb.StorageOptions(uri=str(path.parent), storage_id="mcap"),
                    rb.ConverterOptions("cdr", "cdr"))
        writer.create_topic(rb.TopicMetadata(id=0, name="/trial/usb", type="std_msgs/msg/String",
                                             serialization_format="cdr"))
        for ns, text in messages(folder):
            writer.write("/trial/usb", serialize_message(String(data=text)), ns)
        del writer
        return next(path.parent.glob("*.mcap"))
    path.parent.mkdir(exist_ok=True)
    with path.open("xb") as f:
        writer = Writer(f)
        writer.start(profile="ros2")
        schema = writer.register_schema(name="std_msgs/msg/String", encoding="ros2msg", data=b"string data\n")
        channel = writer.register_channel(topic="/trial/usb", message_encoding="cdr", schema_id=schema)
        for ns, text in messages(folder):
            s = text.encode()+b"\0"
            data = struct.pack("<II",256,len(s))+s
            writer.add_message(channel_id=channel,log_time=ns,publish_time=ns,data=data)
        writer.finish()
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    print(export(parser.parse_args().folder))
