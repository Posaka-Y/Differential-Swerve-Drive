import unittest

from arrival_delay_bounds import summarize, usb_pose_records


def row(tick, host, boot=1):
    return dict(id='0x304', boot=boot, frame_epoch=1, config_revision=4,
                capture_us=tick, host_s=host)


class ArrivalDelayBoundsTest(unittest.TestCase):
    def test_known_drift_and_injected_delay(self):
        ticks = [0, 10000, 20000, 30000]
        delays = [.005, .002, .010, .110]
        records = [row(t, 1200+t*1.001e-6+d) for t,d in zip(ticks,delays)]
        report = summarize(records)
        self.assertAlmostEqual(report['largest']['lower_bound_ms'],108.)
        self.assertEqual(report['largest']['earlier_capture_us'],10000)
        self.assertEqual(report['above_100ms'],1)

    def test_usb_monitor_latest_snapshot_and_large_capture_time(self):
        base = 0xfedcba9876543210
        def sample(seq, delta, host, fresh=True):
            return dict(host_s=host, rx=dict(type='odom_state', fresh=fresh, boot='0000000000000001',
                        sequence=seq, capture_us=format(base+delta,'016x'), frame_epoch=3, config_revision=4))
        records=list(usb_pose_records([sample(8,0,2.), sample(8,0,2.02),
                                       sample(9,20000,2.12), sample(9,20000,2.14,False)]))
        self.assertEqual([r['capture_us'] for r in records],[base,base+20000])
        self.assertAlmostEqual(summarize(records,0.)['largest']['lower_bound_ms'],100.)

    def test_window_expiration_and_discontinuity(self):
        report = summarize([row(0,1), row(2000000,4), row(2000100,5,2),
                            row(0,6,2), row(100,5,2)])
        self.assertEqual(report['comparable'],0)
        self.assertIsNone(report['largest'])
