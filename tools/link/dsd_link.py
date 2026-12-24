"""host-bin/3. Time stamps are monotonic, host in ns and Central in us."""
from binascii import crc_hqx
from collections import deque, namedtuple
from struct import Struct
from statistics import median

DEV_HOST = int.from_bytes(b"DEV1", "little")
POLARITY_SET, POLARITY_ACK = 0x16, 0x8D
ODOM_RECOVERY = 0x8C
MOTOR_FEEDBACK = 0x8E
CONTROL_DIAG = 0x8F
TRACE_ENABLE, TRACE_STARTS, TRACE_FULL = 0x17, 0x18, 0x19
TRACE_TICK, TRACE_CAN, TRACE_POWER, TRACE_GROUP, TRACE_SHORT, TRACE_STATUS = range(0x91,0x97)
TRACE_TX = 0x97
FULL_REQUEST = Struct("<QQ")

HELLO, TIME_SYNC = 1, 2
MODE_REQ, TELEOP_INPUT, TRAJECTORY_CHUNK, UPPER_GOAL, LED_THEME = range(16, 21)
STATE_FAST, DRIVE_STATE, IMU_ODOM_RAW, UPPER_STATE, POWER_DIAG, LED_DIAG = range(128, 134)
CAN_MAINT, CAN_MAINT_RX = 0x20, 0x90
PEER_DIAG = 0x86
ODOM_FAULT = 0x87
ODOM_LINK_DIAG = 0x88
ROTATION_SETUP, ROTATION_STATUS = 0x15, 0x89
DRIVE_LINK_DIAG = 0x8A
ODOM_TX_FAULT = 0x8B
MOTOR_CHECK, LIFTED, GROUND = 1, 2, 3
MAINT_OPEN, MAINT_KEEP, MAINT_IDENTIFY, MAINT_TRANSFER, MAINT_CLOSE = range(1, 6)
MAINT_REQ, MAINT_EVENT = Struct("<QIIIBB32s"), Struct("<QIIHBB")
ARM, RUN_TELEOP, RUN_TRAJ, STOP, CLEAR_FAULT, RUN_PROBE = range(1, 7)
CONNECTED, R1, L1, OPTIONS, CIRCLE, NEUTRAL = 1, 2, 4, 8, 16, 32
HEADER = Struct("<BBHHH")
SYNC_REQ, SYNC_RESP = Struct("<Q"), Struct("<QQQ")
CHUNK, SEGMENT = Struct("<IQQB"), Struct("<I11f")
LAYOUT = {TRACE_TX: Struct("<Q4IH4B2x7I"), TRACE_STATUS: Struct("<Q6I"), MOTOR_FEEDBACK: Struct("<Q" + "QQI4h2H"*3),
          POLARITY_SET: Struct("<QQQB"), POLARITY_ACK: Struct("<QQQB"),
          ODOM_RECOVERY: Struct("<QI"), HELLO: Struct("<BIIQQ"), MODE_REQ: Struct("<BI"),
          TELEOP_INPUT: Struct("<IHH3f"), UPPER_GOAL: Struct("<3fBB"),
          STATE_FAST: Struct("<Q6f3BHI"), DRIVE_STATE: Struct("<Q6f6h13B"),
          IMU_ODOM_RAW: Struct("<Q12fH"), UPPER_STATE: Struct("<Q3f3B"),
          CONTROL_DIAG: Struct("<QI7f"),
          POWER_DIAG: Struct("<Q4f8I6B"), LED_THEME: Struct("<IB"), LED_DIAG: Struct("<QIHHHBBBB"),
          PEER_DIAG: Struct("<5Q4IB"), ODOM_FAULT: Struct("<QQII5B"),
          ODOM_LINK_DIAG: Struct("<Q4HI"), ROTATION_SETUP: Struct("<6QIBB"),
          ROTATION_STATUS: Struct("<QI4B4f"), DRIVE_LINK_DIAG: Struct("<Q10I3B"),
          ODOM_TX_FAULT: Struct("<QQH6B")}
Packet = namedtuple("Packet", "type seq payload flags")


def motor_feedback(us, values):
    """Decode 0x8e. Each row is one CAN sample, not a held DRIVE_STATE."""
    result = []
    for i in range(3):
        rx, boot, tick, c1, c2, a1, a2, r1, r2 = values[9*i:9*i+9]
        if boot and 0 <= us-rx < 30000 and max(r1, r2) < 8192:
            result.append(dict(unit=i+1, drive_boot=boot, drive_us=tick, received_us=rx,
                               command_raw=[c1, c2], feedback_raw=[a1, a2], rotor=[r1, r2]))
    return result


def trajectory_chunk(seq, epoch, t0_us, segments):
    if not 1 <= len(segments) <= 3:
        raise ValueError("expected 1..3 segments")
    return CHUNK.pack(seq, epoch, t0_us, len(segments)) + b"".join(
        SEGMENT.pack(*s) for s in segments)


def crc16(data):
    return crc_hqx(data, 0xffff)


def encode(msg_type, seq, payload=b"", flags=0):
    if len(payload) > 240:
        raise ValueError("oversize payload")
    raw = HEADER.pack(3, msg_type, seq, len(payload), flags) + payload
    raw += crc16(raw).to_bytes(2, "little")
    return b"".join(bytes([len(part)+1]) + part for part in raw.split(b"\0")) + b"\0"


def decode(frame):
    if not 12 <= len(frame) <= 252 or frame[-1] or 0 in frame[:-1]:
        raise ValueError("bad frame")
    raw = bytearray(frame[:-1])
    i = 0
    while i < len(raw):
        code = raw[i]
        raw[i] = 0
        i += code
    version, kind, seq, length, flags = HEADER.unpack_from(raw, 1)
    if i != len(raw) or version != 3 or length != len(frame)-12:
        raise ValueError("bad header or COBS")
    if crc16(raw[1:-2]) != int.from_bytes(raw[-2:], "little"):
        raise ValueError("bad CRC")
    return Packet(kind, seq, bytes(raw[9:-2]), flags)


class Decoder:
    def __init__(self):
        self.buf = bytearray()
        self.drops = 0
        self._overflow = False

    def feed(self, data):
        packets = []
        for b in data:
            if b:
                if len(self.buf) < 251:
                    self.buf.append(b)
                else:
                    self._overflow = True
            elif self.buf or self._overflow:
                if self._overflow:
                    self.drops += 1
                else:
                    try:
                        packets.append(decode(self.buf + b"\0"))
                    except ValueError:
                        self.drops += 1
                self.buf.clear()
                self._overflow = False
        return packets


class TimeSyncEstimator:
    """Fit midpoint offset vs host time using low-RTT samples in a 3 min window."""
    def __init__(self):
        self.samples = deque(maxlen=180)
        self.residuals = deque(maxlen=7)
        self.drift = 0.0

    @property
    def filtered_residual_us(self):
        if self.residuals:
            return median(error for _, error in sorted(reversed(self.residuals), key=lambda pair: pair[0])[:3])

    def update(self, host_tx_ns, central_rx_us, central_tx_us, host_rx_ns):
        rtt = (host_rx_ns-host_tx_ns)/1000 - (central_tx_us-central_rx_us)
        if rtt < 0 or central_tx_us < central_rx_us:
            raise ValueError("invalid exchange")
        x = (host_tx_ns + host_rx_ns)/2000
        if self.samples and x <= self.samples[-1][1]:
            raise ValueError("stale exchange")
        if self.samples:
            predicted = self.central_us((host_tx_ns + host_rx_ns) // 2)
            self.residuals.append((rtt, abs(predicted - (central_rx_us + central_tx_us) / 2)))
        self.samples.append((rtt, x, (central_tx_us+central_rx_us)/2 - x))
        minimum = min(self.samples)[0]
        points = [(t, d) for lag, t, d in self.samples if lag <= minimum + 4000]
        self.origin = sum(t for t, _ in points)/len(points)
        self.offset = sum(d for _, d in points)/len(points)
        variance = sum((t-self.origin)**2 for t, _ in points)
        if len(self.samples) < 60 and len(points) >= 3 and variance > 1e14:
            self.drift = sum((t-self.origin)*(d-self.offset) for t, d in points)/variance
        # Refine with the fastest path in each direction in each 20 s
        # block. A fixed difference in minimum path delays is unobservable.
        bounds = [(t, d-self.drift*(t-self.origin), lag/2) for lag, t, d in self.samples]
        points = []
        for i in range(0, len(bounds)-19, 20):
            block = bounds[i:i+20]
            a, b, h = min(block, key=lambda p: p[1]+p[2])
            c, d, j = max(block, key=lambda p: p[1]-p[2])
            points.append(((a+c)/2, (b+h+d-j)/2))
        if len(points) >= 3:
            mid = sum(t for t, _ in points)/len(points)
            self.drift += 0.1*sum((t-mid)*y for t, y in points)/sum((t-mid)**2 for t, _ in points)
        offsets = [(d-self.drift*(t-self.origin), lag/2) for lag, t, d in self.samples]
        self.offset = (min(d+h for d, h in offsets) + max(d-h for d, h in offsets))/2

    def central_us(self, host_ns):
        t = host_ns/1000
        return round(t + self.offset + self.drift*(t-self.origin))

    def host_ns(self, central_us):
        return round(1000*(self.origin + (central_us-self.origin-self.offset)/(1+self.drift)))
