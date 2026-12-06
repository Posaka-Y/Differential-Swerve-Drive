/* Free wheel in drive-mode coordinates, following drive_ff_sim_test.c.
 * Input is the reconstructed RC trajectory sampled at the 1 ms unit period. */
#include "control/drive_rc.h"
#include <math.h>

void float_drive(const double *target, int count, const double *p, double ff,
                 double *wheel, double *current) {
  drive_closed_t unit;
  drive_rc_configure(&unit);
  unit.controller.config.drive_coulomb_ff_current = (float)ff;
  unit_controller_reset(&unit.controller);
  const double ratio = 32.0 / 11.0;
  double mode = 0, applied = 0;
  for (int k = 0; k < count; ++k) {
    float cmd = (float)target[k];
    float blend = fminf(fabsf(cmd) / 30, 1);
    unit.controller.config.drive_mode_kp = 90 - 30 * blend;
    unit.controller.config.drive_mode_ki = 100 - 50 * blend;
    unit_controller_set_target(&unit.controller, cmd, 0);
    float measured = (float)(round(mode * 19) / 19);
    unit_measurement_t feedback = {.motor1_rpm = measured,
                                   .motor2_rpm = -measured};
    unit_controller_update(&unit.controller, &feedback, .001f, &unit.output);
    current[k] = .5 * (unit.output.motor1_current - unit.output.motor2_current);
    applied += (current[k] - applied) / p[4];
    double drag = (mode < 0 ? p[2] : p[1]) + p[3] * fabs(mode);
    if (mode == 0 && fabs(applied) < p[5]) {
      wheel[k] = 0;
      continue;
    }
    double speed =
        mode +
        .001 * (applied - copysign(drag, mode == 0 ? applied : mode)) / p[0];
    mode = (speed * mode < 0 && fabs(applied) < p[5]) ? 0 : speed;
    wheel[k] = mode * ratio;
  }
}
