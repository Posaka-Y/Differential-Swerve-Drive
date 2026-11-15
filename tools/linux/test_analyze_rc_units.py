import struct
import unittest
from analyze_rc_units import compare, STATE, TRAJECTORY


def dataset(ramp=False, diag_boot=7, diag_flags=63, gap=False):
    rows=[]
    for n in range(80):
        t=1+n*.02+(1 if gap and n>=40 else 0)
        rpm=40+n if ramp else -75
        q=TRAJECTORY.pack(10,1,n+1,20000,0,0,0,round(rpm*1000),0,0)
        state=STATE.pack(10,1,7,n+1,n+1,n*20000,0,0,-50000,0,0,1,31,0)
        d=bytearray(64)
        struct.pack_into('<Q',d,16,diag_boot)
        struct.pack_into('<I',d,28,n*20000)
        struct.pack_into('<hhhh',d,32,500,3500,3900,-3000)
        struct.pack_into('<h',d,42,1200)
        struct.pack_into('<I',d,60,diag_flags)
        rows += [dict(t=t,tx_id='0x231',data=q.hex()),
                 dict(t=t+.002,id='0x2b1',data=state.hex()),
                 dict(t=t+.003,id='0x2d1',data=d.hex())]
    return rows


class AnalysisTest(unittest.TestCase):
    def test_direction_mapping_saturation_and_steady(self):
        r=compare(dataset(),{1:-1})['units'][1]
        self.assertGreater(r['steady_forward']['samples'],30)
        self.assertEqual(r['steady_reverse']['samples'],0)
        self.assertEqual(r['active']['abs_speed_error_rpm']['mean'],25)
        self.assertEqual(r['active']['motor_command_limit_fraction'],1)
        self.assertEqual(r['active']['drive_integral_limit_fraction'],1)

    def test_ramp_never_misrepresented_as_steady(self):
        r=compare(dataset(ramp=True),{1:1})['units'][1]
        self.assertEqual(r['steady_forward']['samples'],0)

    def test_invalid_or_wrong_boot_currents_remain_unknown(self):
        for rows in [dataset(diag_boot=8),dataset(diag_flags=3)]:
            r=compare(rows,{1:-1})['units'][1]['active']
            self.assertEqual(r['current_samples'],0)
            self.assertIsNone(r['motor_command_limit_fraction'])

    def test_gap_restarts_steady_timer(self):
        continuous=compare(dataset(),{1:-1})['units'][1]['steady_forward']['samples']
        interrupted=compare(dataset(gap=True),{1:-1})['units'][1]['steady_forward']['samples']
        self.assertGreater(continuous,interrupted+20)

    def test_no_diagnostics_does_not_imply_zero_current(self):
        r=compare([r for r in dataset() if r.get('id')!='0x2d1'],{1:-1})['units'][1]
        self.assertEqual(r['diag_frames'],0)
        self.assertIsNone(r['active']['motor_command_peak_raw'])


if __name__=='__main__':unittest.main()
