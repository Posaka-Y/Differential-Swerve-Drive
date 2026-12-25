"""Independent D/E/F checks on the shared 1 kHz controller, no hardware."""

import subprocess
import tempfile
import unittest
from pathlib import Path

FW = Path(__file__).resolve().parents[1]
DRIVER = r"""
#include "config/unit_control_defaults.h"
#include <assert.h>
#include <math.h>

static unit_controller_t c;
static unit_control_output_t o;

static void init(int sign) {
    unit_controller_config_t cfg = unit_controller_bench_defaults;
    cfg.angle_kp_rpm_per_deg=5.5f;
    cfg.steer_mode_kp=92.0f;
    cfg.mode_integral_limit=2400;
    cfg.steer_position_friction_gain=0.f;
    unit_controller_init(&c,&cfg);
    c.profiled=1;
    c.drive_mode_integral=sign*800.f;
    c.steer_mode_integral=sign*50.f;
    unit_controller_set_target(&c,0.f,60.f);
}

static void tick(int sign,int permit,float raw1,float raw2,float dt) {
    unit_measurement_t m={60.f-sign*.146484375f,raw1,raw2};
    c.hold_permitted=permit;
    unit_controller_update(&c,&m,dt,&o);
    assert(!c.hold_permitted);
    assert(fabsf((float)o.motor1_current)<=c.config.current_limit && fabsf((float)o.motor2_current)<=c.config.current_limit);
}

static void arm(int sign) {
    for(int i=0;i<199;i++){
        tick(sign,1,0,0,.001f);
        assert(!c.hold.active && c.hold.ff_scale==1 && !c.hold.delta_raw);
    }
    tick(sign,1,0,0,.001f);
    assert(c.hold.active);
}

int main(void) {
    for (int s=-1;s<=1;s+=2) {
        init(s);
        arm(s);
        float old_i=c.steer_mode_integral;
        for(int i=0;i<499;i++) {
            tick(s,1,0,0,.001f);
            assert(c.hold.active);
        }
#if DSD_SIL_HOLD == 1
        assert(c.steer_mode_integral==old_i && c.drive_mode_integral==s*800.f);
        assert(c.hold.ff_scale==1.f);
        c.steer_mode_integral=-s*.04f;
        tick(s,1,0,0,.001f);
        assert(c.steer_mode_integral * s < 0 && fabsf(c.steer_mode_integral)<.04f);
        tick(s,1,0,0,.001f);
        assert(c.steer_mode_integral==0 && o.steer_mode_integral==0);
        tick(s,1,0,0,.001f);
        assert(c.steer_mode_integral==0);
#elif DSD_SIL_HOLD == 2
        assert((c.steer_mode_integral-old_i)*s>0 && c.drive_mode_integral==s*800.f);
        assert(c.hold.ff_scale==0.f);
        assert(fabsf(o.steer_mode_current-c.steer_mode_integral-
                     o.scheduled_steer_mode_kp*o.steer_mode_target_rpm)<.001f);
#elif DSD_SIL_HOLD == 3
        assert((c.steer_mode_integral-old_i)*s>0 && c.hold.ff_scale==1.f);
        assert(c.drive_mode_integral*s<400.f && c.drive_mode_integral*s>0);
        c.hold_bias_raw=s*100.f;
        c.drive_mode_integral=s*1200.f;
        tick(s,1,0,0,.001f);
        assert(c.drive_mode_integral==s*1199.f && c.hold.delta_raw==-s);
        for(int i=0;i<6000;i++){
            tick(s,1,0,0,.001f);
            assert(c.drive_mode_integral*s>=100.f && fabsf(c.hold.delta_raw)<=1.001f);
        }
        assert(fabsf(c.drive_mode_integral-s*100.f)<.1f);
#endif
        unit_controller_set_target(&c,15.f,60.f);
        tick(s,1,0,0,.001f);
        assert(!c.hold.active && !c.hold.delta_raw);
#if DSD_SIL_HOLD == 2
        assert(fabsf(c.hold.ff_scale-.01f)<.0001f);
        for(int i=0;i<99;i++)tick(s,1,0,0,.001f);
        assert(c.hold.ff_scale==1);
#endif
        for(int j=0;j<10;j++){
            init(s);
            arm(s);
            if(j==0)c.combined_saturated=1;
            if(j==1)c.drive_accel_ff_current=1.f;
            if(j==2)c.target.steer_rate_ff_rpm=1.f;
            if(j==3)c.target.steer_accel_ff_rpm_per_s=1.f;
            if(j==4)unit_controller_set_target(&c,0.f,60.001f);
            if(j==5)c.hold_bias_raw=NAN;
            tick(s,j!=6,j>=8?10.f:0.f,j==9?-10.f:0.f,j==7?.002f:.001f);
            assert(!c.hold.active && c.hold.quiet_ticks==(j==4) && !c.hold.delta_raw);
            unit_controller_reset(&c);
            assert(!c.hold.active && !c.hold_permitted && c.hold.ff_scale==1);
        }
    }
}
"""


class StopHold(unittest.TestCase):
    def test_candidates(self):
        build = FW / "build"
        build.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=build) as tmp:
            exe = Path(tmp) / "hold"
            for candidate in (1, 2, 3):
                with self.subTest(candidate=candidate):
                    subprocess.run(
                        [
                            "cc",
                            "-std=c11",
                            "-O2",
                            "-Wall",
                            "-Wextra",
                            "-Werror",
                            f"-DDSD_SIL_HOLD={candidate}",
                            "-Iinclude",
                            "src/config/unit_control_defaults.c",
                            "src/control/unit_controller.c",
                            "-x",
                            "c",
                            "-",
                            "-lm",
                            "-o",
                            exe,
                        ],
                        input=DRIVER,
                        text=True,
                        cwd=FW,
                        check=True,
                    )
                    subprocess.run([exe], cwd=tmp, check=True)


if __name__ == "__main__":
    unittest.main()
