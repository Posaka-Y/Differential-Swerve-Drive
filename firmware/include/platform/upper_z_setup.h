#pragma once
#include <stdint.h>

/* One physically isolated, cold-started, disabled DM-S3519. No motion API.
 * Compiled into the temporary commissioning app only. */
void upper_z_setup(uint32_t result[5], uint32_t request, uint32_t argument, uint32_t token);
