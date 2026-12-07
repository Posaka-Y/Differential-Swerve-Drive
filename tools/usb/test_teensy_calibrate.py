import unittest
from unittest.mock import patch

from teensy_calibrate import calibrate


class FakeClient:
    def __init__(self, phases):
        self.phases = iter(phases)
        self.calls = []

    def request(self, kind, **fields):
        self.calls.append((kind, fields))
        if kind == "hello":
            return "1", dict(calibration_capable=True, selftest=0)
        if kind == "calibration_status":
            return "2", dict(ready=True, central_boot="0000000000000001",
                             node_boot="0000000000000002", phase=next(self.phases),
                             result=0, result_flags=17)
        return "0000000000000003", dict(type="ack")


class CalibrationTest(unittest.TestCase):
    def test_inspection_does_not_write(self):
        client = FakeClient([0])
        calibrate(client, 3)
        self.assertFalse(any(k in ("calibration_arm", "calibration_commit") for k, _ in client.calls))

    def test_one_commit_bound_to_arm_and_boots(self):
        client = FakeClient([0, 2, 4])
        result = calibrate(client, 3, True)
        commits = [f for k, f in client.calls if k == "calibration_commit"]
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]["arm_request"], "0000000000000003")
        self.assertEqual(commits[0]["node_boot"], "0000000000000002")
        self.assertEqual(result["phase"], 4)

    def test_rejected_arm_never_commits(self):
        client = FakeClient([0, 5])
        with self.assertRaises(RuntimeError):
            calibrate(client, 3, True)
        self.assertFalse(any(k == "calibration_commit" for k, _ in client.calls))

    def test_uncertain_commit_never_retries(self):
        client = FakeClient([0, 2, 5])
        with self.assertRaises(RuntimeError):
            calibrate(client, 3, True)
        self.assertEqual(sum(k == "calibration_commit" for k, _ in client.calls), 1)

    def test_arm_transport_failure_never_commits(self):
        client = FakeClient([0])
        original = client.request

        def fail_arm(kind, **fields):
            if kind == "calibration_arm":
                raise TimeoutError("lost ARM ack")
            return original(kind, **fields)

        with patch.object(client, "request", side_effect=fail_arm):
            with self.assertRaises(TimeoutError):
                calibrate(client, 3, True)
        self.assertFalse(any(k == "calibration_commit" for k, _ in client.calls))


if __name__ == "__main__":
    unittest.main()
