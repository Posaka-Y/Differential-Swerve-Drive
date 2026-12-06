"""Host tests for the `host-usb/1` codec and the DualSense adapter.

Run from the repository root:  python3 -m unittest tools/usb/test_host_usb_v1.py
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import host_usb_v1 as usb  # noqa: E402
from dualsense_adapter import (AdapterConfig, DualSenseAdapter, PadSample,  # noqa: E402
                               apply_deadband, shape_command)

SOURCE = 0x1234_5678_9ABC_DEF0
CENTRAL = 0x0BAD_F00D_0000_0001


def line(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode()


def good_input(**changes):
    fields = dict(v=1, type="input", request="0000000000000010",
                  source_boot=f"{SOURCE:016x}", token="0000000000000001",
                  seq="0000000000000001", age_ms=0, connected=True, r1=True,
                  options=False, circle=False, neutral=False,
                  vx_mps=0.1, vy_mps=-0.1, omega_rad_s=0.2)
    fields.update(changes)
    return fields


def error_code(fn, *args):
    try:
        fn(*args)
    except usb.CodecError as exc:
        return exc.code, exc.request
    raise AssertionError("expected CodecError")


class FramingTest(unittest.TestCase):
    def test_line_limit_768(self):
        framer = usb.LineFramer()
        self.assertEqual(framer.feed(b"x" * 768 + b"\n", 0), [("line", b"x" * 768)])
        events = framer.feed(b"x" * 769 + b"\n", 0)
        self.assertEqual(events, [("error", "LINE_TOO_LONG")])
        # Discards until LF, then resyncs.
        self.assertEqual(framer.feed(b"ok\n", 0), [("line", b"ok")])

    def test_partial_line_timeout_and_resync(self):
        framer = usb.LineFramer()
        self.assertEqual(framer.feed(b'{"v":1', 0), [])
        self.assertEqual(framer.poll(99), [])
        self.assertEqual(framer.poll(100), [("error", "LINE_TIMEOUT")])
        # Remaining bytes of the timed-out line are discarded up to LF.
        self.assertEqual(framer.feed(b',"x":2}\nnext\n', 101), [("line", b"next")])

    def test_partial_reads_within_deadline(self):
        framer = usb.LineFramer()
        encoded = usb.encode_hello(1)
        self.assertEqual(framer.feed(encoded[:9], 0), [])
        self.assertEqual(framer.feed(encoded[9:], 99), [("line", encoded[:-1])])

    def test_nul_is_bad_character(self):
        framer = usb.LineFramer()
        self.assertEqual(framer.feed(b"ab\x00cd\nok\n", 0),
                         [("error", "BAD_CHARACTER"), ("line", b"ok")])
        self.assertEqual(error_code(usb.parse_object, b'{"a":\x001}'), ("BAD_CHARACTER", None))

    def test_control_characters(self):
        hello = usb.encode_hello(1)[:-1]
        for bad in (b"\x01", b"\x1b", b"\x0b", b"\x0c"):
            self.assertEqual(error_code(usb.decode_request, hello + bad), ("BAD_CHARACTER", None))
            self.assertEqual(error_code(usb.decode_request, bad + hello), ("BAD_CHARACTER", None))
        # Trailing SP/TAB/CR (\r\n line ending) are JSON whitespace and allowed.
        for ok in (b"\r", b" \t\r", b"\t"):
            self.assertEqual(usb.decode_request(hello + ok)["type"], "hello")
        framer = usb.LineFramer()
        [(kind, data)] = framer.feed(hello + b"\r\n", 0)
        self.assertEqual(usb.decode_request(data)["type"], "hello")
        # Raw control characters inside strings remain invalid JSON.
        self.assertEqual(error_code(usb.decode_request,
                                    b'{"v":1,"type":"hel\tlo","request":"0000000000000001"}'),
                         ("BAD_JSON", None))


class EnvelopeTest(unittest.TestCase):
    def test_bad_json_and_trailing(self):
        self.assertEqual(error_code(usb.decode_request, b"[]"), ("BAD_JSON", None))
        self.assertEqual(error_code(usb.decode_request, b'{"v":'), ("BAD_JSON", None))
        self.assertEqual(error_code(usb.decode_request, b"\xff"), ("BAD_JSON", None))
        self.assertEqual(error_code(usb.decode_request,
                                    usb.encode_hello(1)[:-1] + b"{}"), ("TRAILING_DATA", None))

    def test_duplicate_keys_rejected(self):
        raw = b'{"v":1,"type":"hello","request":"0000000000000001","v":1}'
        self.assertEqual(error_code(usb.decode_request, raw), ("BAD_JSON", None))

    def test_request_id(self):
        for request in ("0000000000000000", "000000000000001", "00000000000000001",
                        "000000000000000A", 1, None, True):
            raw = line(dict(v=1, type="hello", request=request))
            self.assertEqual(error_code(usb.decode_request, raw), ("BAD_REQUEST", None))

    def test_version_and_type(self):
        req = "0000000000000001"
        for v in (2, 1.0, True, "1"):
            self.assertEqual(error_code(usb.decode_request, line(dict(v=v, type="hello", request=req))),
                             ("BAD_VERSION", req))
        self.assertEqual(error_code(usb.decode_request, line(dict(v=1, type=1, request=req))),
                         ("BAD_TYPE", req))
        self.assertEqual(error_code(usb.decode_request, line(dict(v=1, type="hel\u0000lo", request=req))),
                         ("BAD_TYPE", req))
        for kind in ("HELLO", "Input", "start", "input_probe"):
            self.assertEqual(error_code(usb.decode_request, line(dict(v=1, type=kind, request=req))),
                             ("UNKNOWN_TYPE", req))
        # Central-only types are not requests.
        self.assertEqual(error_code(usb.decode_request, line(dict(v=1, type="state", request=req))),
                         ("UNKNOWN_TYPE", req))

    def test_hello_stop_fields(self):
        req = "0000000000000002"
        self.assertEqual(usb.decode_request(usb.encode_hello(2)), {"type": "hello", "request": req})
        self.assertEqual(usb.decode_request(usb.encode_stop(2)), {"type": "stop", "request": req})
        self.assertEqual(error_code(usb.decode_request, line(dict(v=1, type="hello", request=req, extra=1))),
                         ("UNKNOWN_FIELD", req))
        self.assertEqual(error_code(usb.decode_request, line(dict(v=1, type="stop", request=req, x=1))),
                         ("UNKNOWN_FIELD", req))

    def test_source_open(self):
        msg = usb.decode_request(usb.encode_source_open(3, SOURCE))
        self.assertEqual(msg["source_boot"], SOURCE)
        req = "0000000000000003"
        for bad in ("0000000000000000", "ABCDEF0123456789", 5, None):
            self.assertEqual(error_code(usb.decode_request,
                                        line(dict(v=1, type="source_open", request=req, source_boot=bad))),
                             ("BAD_SOURCE", req))
        self.assertEqual(error_code(usb.decode_request,
                                    line(dict(v=1, type="source_open", request=req,
                                              source_boot=f"{SOURCE:016x}", token="0000000000000001"))),
                         ("BAD_SOURCE", req))
        with self.assertRaises(ValueError):
            usb.encode_source_open(3, 0)


class InputDecodeTest(unittest.TestCase):
    req = "0000000000000010"

    def code(self, **changes):
        return error_code(usb.decode_request, line(good_input(**changes)))

    def test_good_input_roundtrip(self):
        encoded = usb.encode_input(16, SOURCE, 1, 1, 0, True, True, False, False, False, 0.1, -0.1, 0.2)
        sample = usb.decode_request(encoded)
        self.assertIsInstance(sample, usb.InputSample)
        self.assertEqual((sample.source_boot, sample.token, sample.seq), (SOURCE, 1, 1))
        self.assertEqual(sample.vy_mps, -0.1)
        self.assertEqual(usb.decode_request(line(good_input())), sample)
        self.assertEqual(sorted(json.loads(encoded)), sorted(usb.INPUT_FIELDS))
        self.assertLessEqual(len(encoded), usb.MAX_LINE_BYTES + 1)

    def test_fields_and_ids(self):
        self.assertEqual(self.code(probe_token="0000000000000001"), ("BAD_FIELDS", self.req))
        self.assertEqual(self.code(extra=1), ("BAD_FIELDS", self.req))
        for key in ("source_boot", "token", "seq"):
            for bad in ("0000000000000000", "1", "000000000000000G", 1):
                self.assertEqual(self.code(**{key: bad}), ("BAD_FIELDS", self.req), (key, bad))
        fields = good_input()
        del fields["token"]
        self.assertEqual(error_code(usb.decode_request, line(fields)), ("BAD_FIELDS", self.req))

    def test_age(self):
        for bad in (-1, 1.0, True, "0", None, 2 ** 32):
            self.assertEqual(self.code(age_ms=bad), ("BAD_AGE", self.req), bad)
        self.assertEqual(usb.decode_request(line(good_input(age_ms=2 ** 32 - 1))).age_ms, 2 ** 32 - 1)

    def test_strict_bool(self):
        for key in usb.INPUT_BOOLS:
            for bad in (1, 0, "true", None):
                self.assertEqual(self.code(**{key: bad}), ("BAD_BOOL", self.req), key)

    def test_numbers(self):
        for key in usb.INPUT_NUMBERS:
            for bad in (True, False, "0.1", None):
                self.assertEqual(self.code(**{key: bad}), ("BAD_NUMBER", self.req), key)
        for literal in (b"NaN", b"Infinity", b"-Infinity", b"1e999"):
            raw = line(good_input(vx_mps=0)).replace(b'"vx_mps":0', b'"vx_mps":' + literal)
            self.assertEqual(error_code(usb.decode_request, raw), ("BAD_NUMBER", self.req), literal)
        with self.assertRaises(ValueError):
            usb.encode_input(1, SOURCE, 1, 1, 0, True, True, False, False, False,
                             float("nan"), 0.0, 0.0)

    def test_ranges(self):
        for changes in (dict(vx_mps=1.5000001), dict(vy_mps=-1.6), dict(omega_rad_s=4.01),
                        dict(vx_mps=2)):
            self.assertEqual(self.code(**changes), ("OUT_OF_RANGE", self.req), changes)
        sample = usb.decode_request(line(good_input(vx_mps=1.5, vy_mps=-1.5, omega_rad_s=-4.0)))
        self.assertEqual((sample.vx_mps, sample.omega_rad_s), (1.5, -4.0))

    def test_inconsistent(self):
        self.assertEqual(self.code(neutral=True), ("INCONSISTENT_INPUT", self.req))
        self.assertEqual(self.code(r1=False), ("INCONSISTENT_INPUT", self.req))
        self.assertEqual(self.code(r1=False, vx_mps=0, vy_mps=0, omega_rad_s=0.01),
                         ("INCONSISTENT_INPUT", self.req))
        ok = usb.decode_request(line(good_input(r1=False, neutral=False, vx_mps=0, vy_mps=0,
                                                omega_rad_s=0.0)))
        self.assertFalse(ok.r1)

    def test_error_code_set_matches_monitor(self):
        self.assertEqual(len(usb.ERROR_CODES), 21)
        monitor = (Path(__file__).resolve().parents[2] / "central_firmware" / "bringup" /
                   "usb_monitor_main.cpp").read_text(encoding="utf-8")
        for code in usb.ERROR_CODES:
            self.assertIn(f'"{code}"', monitor, code)


class ResponseTest(unittest.TestCase):
    def test_roundtrips(self):
        self.assertEqual(usb.decode_response(usb.encode_hello_reply(1, CENTRAL))["central_boot"], CENTRAL)
        reply = usb.decode_response(usb.encode_source_open_reply(2, SOURCE, 7))
        self.assertEqual((reply["source_boot"], reply["token"]), (SOURCE, 7))
        self.assertEqual(usb.decode_response(usb.encode_ack(3, "STOP_ACCEPTED"))["code"], "STOP_ACCEPTED")
        state = usb.decode_response(usb.encode_state(4, "off", "none", CENTRAL, 0, None, None,
                                                     False, False, False))
        self.assertEqual((state["epoch"], state["token"], state["input_fresh"]), (0, None, False))
        state = usb.decode_response(usb.encode_state(5, "running", "none", CENTRAL, 3, SOURCE, 9,
                                                     True, True, True))
        self.assertEqual((state["state"], state["token"], state["input_fresh"]), ("running", 9, True))

    def test_error_null_request_only_for_error(self):
        err = usb.decode_response(usb.encode_error(None, "LINE_TIMEOUT"))
        self.assertEqual((err["type"], err["request"], err["code"]), ("error", None, "LINE_TIMEOUT"))
        self.assertEqual(json.loads(usb.encode_error(None, "BAD_JSON"))["request"], None)
        for kind in ("ack", "state", "hello"):
            raw = line(dict(v=1, type=kind, request=None, code="X"))
            self.assertEqual(error_code(usb.decode_response, raw)[0], "BAD_REQUEST")
        with self.assertRaises(ValueError):
            usb.encode_ack(None, "X")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            usb.encode_error(1, "NOT_A_CODE")
        raw = line(dict(v=1, type="error", request=None, code="NOT_A_CODE"))
        self.assertEqual(error_code(usb.decode_response, raw), ("BAD_FIELDS", None))

    def test_state_strictness(self):
        base = json.loads(usb.encode_state(4, "ready", "none", CENTRAL, 1, SOURCE, 1, True, True, True))
        for key, bad, code in (("input_fresh", 1, "BAD_BOOL"), ("state", "READY", "BAD_FIELDS"),
                               ("token", "0000000000000000", "BAD_FIELDS"),
                               ("token", None, "BAD_FIELDS"), ("extra", 1, "UNKNOWN_FIELD")):
            obj = dict(base)
            obj[key] = bad
            self.assertEqual(error_code(usb.decode_response, line(obj))[0], code, key)
        obj = dict(base)
        del obj["input_fresh"]
        self.assertEqual(error_code(usb.decode_response, line(obj))[0], "UNKNOWN_FIELD")


class ReferenceReceiverTest(unittest.TestCase):
    def setUp(self):
        self.rx = usb.ReferenceReceiver(CENTRAL)

    def send(self, data: bytes, now: int):
        return [usb.decode_response(x) for x in self.rx.feed(data, now)]

    def open(self, request=1, now=0):
        [reply] = self.send(usb.encode_source_open(request, SOURCE), now)
        return reply["token"]

    def inp(self, request, token, seq, now, **kw):
        args = dict(age_ms=0, connected=True, r1=True, options=False, circle=False,
                    neutral=False, vx_mps=0.1, vy_mps=0.0, omega_rad_s=0.0)
        args.update(kw)
        return self.send(usb.encode_input(request, SOURCE, token, seq, **args), now)

    def test_framing_errors_carry_null_request(self):
        replies = self.send(b"[]\n" + b"x" * 900 + b"\n\x00\n", 0)
        self.assertEqual([(r["code"], r["request"]) for r in replies],
                         [("BAD_JSON", None), ("LINE_TOO_LONG", None), ("BAD_CHARACTER", None)])
        self.send(b'{"v":1', 10)
        self.assertEqual([usb.decode_response(x)["code"] for x in self.rx.poll(110)], ["LINE_TIMEOUT"])
        [hello] = self.send(b"\n" + usb.encode_hello(9), 111)
        self.assertEqual((hello["type"], hello["request"]), ("hello", "0000000000000009"))

    def test_session_replay_stale_expiry(self):
        token = self.open()
        self.assertEqual(self.inp(2, token, 1, 0), [])
        self.assertEqual(self.inp(3, token, 1, 5)[0]["code"], "REPLAY")
        self.assertEqual(self.inp(4, token + 1, 2, 5)[0]["code"], "STALE_SOURCE")
        # Identity is checked before value typing (monitor order).
        self.assertEqual(self.inp(5, token, 1, 5, vx_mps=9.0)[0]["code"], "REPLAY")
        self.assertTrue(self.rx.session.fresh(149))
        self.assertFalse(self.rx.session.fresh(150))
        self.assertEqual(self.inp(6, token, 2, 151)[0]["code"], "STALE_SOURCE")
        token2 = self.open(7, 152)
        self.assertGreater(token2, token)
        self.assertEqual(self.inp(8, token2, 1, 152, age_ms=150)[0]["code"], "INPUT_EXPIRED")
        self.assertEqual(self.inp(9, token2, 2, 152)[0]["code"], "STALE_SOURCE")
        token3 = self.open(10, 153)
        self.assertEqual(self.inp(11, token3, 1, 153, connected=False, r1=False,
                                  neutral=True, vx_mps=0.0)[0]["code"], "INPUT_EXPIRED")

    def test_token_exhausted_and_stop(self):
        self.rx.session.token = usb.UINT64_MAX
        [err] = self.send(usb.encode_source_open(1, SOURCE), 0)
        self.assertEqual((err["code"], err["request"]), ("TOKEN_EXHAUSTED", "0000000000000001"))
        self.rx.session.token = 0
        token = self.open(2)
        [ack] = self.send(usb.encode_stop(3), 0)
        self.assertEqual(ack["code"], "STOP_ACCEPTED")
        self.assertEqual(self.inp(4, token, 1, 0)[0]["code"], "STALE_SOURCE")


class FakePad:
    def __init__(self):
        self.sample = None  # type: ignore[var-annotated]

    def read(self):
        return self.sample


class FakeClock:
    def __init__(self):
        self.now = 1000

    def __call__(self):
        return self.now


class AdapterTest(unittest.TestCase):
    def setUp(self):
        self.pad = FakePad()
        self.clock = FakeClock()
        self.adapter = DualSenseAdapter(self.pad, self.clock, source_boot=SOURCE)
        self.rx = usb.ReferenceReceiver(CENTRAL)

    def set_pad(self, captured_offset=0, **kw):
        self.pad.sample = PadSample(captured_ms=self.clock.now - captured_offset, **kw)

    def exchange(self):
        """One adapter step through the reference receiver; returns sent messages."""
        sent = []
        for data in self.adapter.step():
            sent.append(json.loads(data))
            for reply in self.rx.feed(data, self.clock.now):
                self.adapter.handle_line(reply)
        return sent

    def state(self, fresh):
        session = self.rx.session
        return usb.encode_state(1000 + self.clock.now, "off", "none", CENTRAL, 0,
                                session.source_boot or None, session.token or None,
                                fresh, False, False)

    def connect(self):
        self.set_pad()
        sent = self.exchange()
        self.assertEqual([m["type"] for m in sent], ["source_open"])
        self.assertIsNotNone(self.adapter.token)

    def test_shape_neutral_before_r1_scaling(self):
        cfg = AdapterConfig()
        self.assertEqual(apply_deadband(0.05, 0.08), 0.0)
        self.assertAlmostEqual(apply_deadband(-1.0, 0.08), -1.0)
        self.assertEqual(apply_deadband(float("nan"), 0.08), 0.0)
        # Stick deflected, R1 released: zero speed but NOT neutral.
        cmd = shape_command(PadSample(0, left_y=0.8, r1=False), cfg)
        self.assertEqual((cmd.neutral, cmd.vx_mps, cmd.vy_mps, cmd.omega_rad_s), (False, 0.0, 0.0, 0.0))
        cmd = shape_command(PadSample(0, left_y=0.05, left_x=-0.07, r1=True), cfg)
        self.assertTrue(cmd.neutral)
        cmd = shape_command(PadSample(0, left_y=1.0, left_x=1.0, right_x=-1.0, r1=True), cfg)
        self.assertEqual((cmd.vx_mps, cmd.vy_mps, cmd.omega_rad_s), (1.0, -1.0, 2.0))
        with self.assertRaises(ValueError):
            AdapterConfig(max_vx_mps=1.6).validate()

    def test_periodic_input_without_motion(self):
        self.connect()
        seqs = []
        for _ in range(10):
            self.clock.now += 20
            self.set_pad(captured_offset=3)
            sent = self.exchange()
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0]["type"], "input")
            self.assertEqual(sent[0]["age_ms"], 3)
            self.assertTrue(sent[0]["neutral"])
            seqs.append(int(sent[0]["seq"], 16))
            # Faster calls inside the 20 ms period send nothing.
            self.clock.now += 5
            self.set_pad()
            self.assertEqual(self.exchange(), [])
            self.clock.now -= 5
        self.assertEqual(seqs, list(range(1, 11)))
        self.assertEqual(len(self.rx.accepted), 10)
        self.assertTrue(self.rx.session.fresh(self.clock.now))

    def test_stalled_cache_is_not_resent(self):
        self.connect()
        self.clock.now += 20
        self.set_pad()
        self.assertEqual(len(self.exchange()), 1)
        stale = self.pad.sample
        for _ in range(10):  # device stopped confirming; same capture repeated
            self.clock.now += 20
            self.pad.sample = stale
            self.assertEqual(self.exchange(), [])
        self.assertFalse(self.rx.session.fresh(self.clock.now))
        # A late confirmation reports its true age (central rejects >= 150 ms).
        self.clock.now += 20
        self.set_pad(captured_offset=160)
        [sent] = self.exchange()
        self.assertEqual(sent["age_ms"], 160)

    def test_disconnect_sends_connected_false_once_then_reopens(self):
        self.connect()
        self.clock.now += 20
        self.set_pad(left_y=0.5, r1=True)
        [first] = self.exchange()
        self.assertGreater(first["vx_mps"], 0.0)
        old_token = self.adapter.token
        self.clock.now += 3  # disconnect reported immediately, not at the next period
        self.pad.sample = None
        [notice] = self.exchange()
        self.assertEqual((notice["connected"], notice["neutral"], notice["r1"], notice["vx_mps"]),
                         (False, True, False, 0.0))
        self.assertEqual(int(notice["seq"], 16), int(first["seq"], 16) + 1)
        self.assertFalse(self.rx.session.open)
        for _ in range(5):
            self.clock.now += 20
            self.assertEqual(self.exchange(), [])
        # Reconnect: new source_open before any input, new token, seq restarts.
        self.clock.now += 20
        self.set_pad(options=True)
        sent = self.exchange()
        self.assertEqual([m["type"] for m in sent], ["source_open"])
        self.assertGreater(self.adapter.token, old_token)
        self.clock.now += 20
        self.set_pad(options=True)
        [inp] = self.exchange()
        # Held Options is reported as-is; the adapter never synthesises a press.
        self.assertEqual((inp["seq"], inp["options"]), ("0000000000000001", True))
        self.assertEqual(int(inp["token"], 16), self.adapter.token)

    def test_state_input_fresh_false_requests_reopen(self):
        self.connect()
        token = self.adapter.token
        # Not fresh before the first input does not loop source_open.
        self.adapter.handle_line(self.state(False))
        self.assertEqual(self.adapter.token, token)
        self.clock.now += 20
        self.set_pad()
        self.exchange()
        self.adapter.handle_line(self.state(True))
        self.adapter.handle_line(self.state(True))
        self.assertEqual(self.adapter.token, token)
        # A state for another token is ignored.
        self.adapter.handle_line(usb.encode_state(9, "off", "none", CENTRAL, 0, SOURCE,
                                                  token + 5, False, False, False))
        self.assertEqual(self.adapter.token, token)
        self.adapter.handle_line(self.state(False))
        self.assertIsNone(self.adapter.token)
        self.clock.now += 20
        self.set_pad()
        sent = self.exchange()
        self.assertEqual([m["type"] for m in sent], ["source_open"])
        self.assertGreater(self.adapter.token, token)

    def test_input_expired_error_requests_reopen_but_old_errors_ignored(self):
        self.connect()
        self.clock.now += 20
        self.set_pad(captured_offset=200)  # central rejects as INPUT_EXPIRED
        self.exchange()
        self.assertIsNone(self.adapter.token)
        self.clock.now += 20
        self.set_pad()
        self.assertEqual([m["type"] for m in self.exchange()], ["source_open"])
        token = self.adapter.token
        # Late error for a request sent under the previous token: ignored.
        self.adapter.handle_line(usb.encode_error(2, "STALE_SOURCE"))
        self.assertEqual(self.adapter.token, token)

    def test_source_open_retry_and_mismatched_reply(self):
        self.set_pad()
        [open_line] = self.adapter.step()
        request = json.loads(open_line)["request"]
        self.clock.now += 100
        self.assertEqual(self.adapter.step(), [])  # pending, not resent yet
        self.adapter.handle_line(usb.encode_source_open_reply(int(request, 16), SOURCE + 1, 5))
        self.assertIsNone(self.adapter.token)
        self.clock.now += 500
        [again] = self.adapter.step()
        self.assertEqual(json.loads(again)["type"], "source_open")
        self.assertNotEqual(json.loads(again)["request"], request)

    def test_no_output_before_connect(self):
        self.assertEqual(self.exchange(), [])
        self.assertIsNone(self.adapter.token)


if __name__ == "__main__":
    unittest.main()
