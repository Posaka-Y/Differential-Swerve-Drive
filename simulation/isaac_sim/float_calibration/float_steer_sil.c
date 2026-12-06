/* Lifted differential module. Wheel parameters are identified on straight
 * steps first. Rotating both motors while steering unloads drive stiction. */
#include "control/drive_rc.h"
#include <math.h>

void float_module(const double *cmd, int n, int stride, const double *wheel,
                  const double *p, double ff, double *angle_out,
                  double *wheel_out) {
  drive_closed_t unit;
  drive_rc_configure(&unit);
  unit.controller.config.drive_coulomb_ff_current = ff;
  unit_controller_reset(&unit.controller);
  double wd = 0, ws = 0, angle = cmd[0], id = 0, is = 0;
  const double wr = 32. / 11., sr = 8. / 11.;
  for (int k = 0; k < n; ++k) {
    const double *c = cmd + stride * k;
    double target =
        stride == 4 ? c[3] * drive_rc_alignment_scale(c[0] - angle) : 0;
    double blend = fmin(fabs(target) / 30, 1);
    unit.controller.config.drive_mode_kp = 90 - 30 * blend;
    unit.controller.config.drive_mode_ki = 100 - 50 * blend;
    unit_controller_set_target(&unit.controller, target, c[0]);
    unit_controller_set_steer_rate_ff_rpm(&unit.controller, c[1] / 6);
    unit_controller_set_steer_accel_ff_rpm_per_s(&unit.controller, c[2] / 6);
    unit_measurement_t feedback = {.steer_deg =
                                       round(angle * 4096 / 360) * 360 / 4096,
                                   .motor1_rpm = round((ws + wd) * 19) / 19,
                                   .motor2_rpm = round((ws - wd) * 19) / 19};
    unit_controller_update(&unit.controller, &feedback, .001f, &unit.output);
    double drive =
        .5 * (unit.output.motor1_current - unit.output.motor2_current);
    double steer =
        .5 * (unit.output.motor1_current + unit.output.motor2_current);
    id += (drive - id) / wheel[4];
    is += (steer - is) / p[3];
    double spin = fmin(1., fabs(ws) / fmax(fabs(wd), 1.));
    double friction = (wd >= 0 ? wheel[1] : wheel[2]) * (1 - spin);
    double steer_accel = (is - p[1] * tanh(ws) - p[2] * ws) / p[0];
    double load =
        id - p[4] * tanh(ws) * spin - wheel[3] * wd - p[5] * steer_accel;
    double next_wd = wd + .001 * (load - friction * tanh(wd / .3)) / wheel[0];
    if (fabs(wd) < .12 && fabs(load) < wheel[5] * (1 - spin))
      next_wd = 0;
    if (wd * next_wd < 0 && fabs(load) < wheel[5] * (1 - spin))
      next_wd = 0;
    wd = next_wd;
    ws += .001 * steer_accel;
    angle += .006 * sr * ws;
    angle_out[k] = angle;
    wheel_out[k] = wd * wr;
  }
}

void float_steer(const double *cmd, int n, const double *wheel, const double *p,
                 double ff, double *angle_out, double *wheel_out) {
  float_module(cmd, n, 3, wheel, p, ff, angle_out, wheel_out);
}
