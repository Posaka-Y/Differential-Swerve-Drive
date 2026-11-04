#include <assert.h>
#include <stdio.h>
#include "../src/led_f303/tape_effects.h"
int main(void)
{
    for (unsigned mode = 0; mode <= 6; ++mode) {
        for (unsigned phase = 0; phase < 320; ++phase) {
            unsigned lit = 0, total = 0;
            for (unsigned pixel = 0; pixel < 64; ++pixel) {
                uint8_t rgb[3];
                tape_rgb(mode, phase, pixel, rgb);
                unsigned sum = rgb[0] + rgb[1] + rgb[2];
                if (mode == 0) assert(sum == 0);
                if (mode == 1) assert(sum <= 64);
                if (mode == 2) assert(sum <= 128);
                if (mode == 3 && pixel >= 9) assert(sum == 0);
                if (mode >= 4) {
                    assert(sum <= 160);
                    if (phase == 0 || phase == 319) assert(sum == 0);
                }
                if (sum) ++lit;
                total += sum;
            }
            if (mode == 3) { assert(lit <= 3); assert(total == 335); }
        }
    }
    uint8_t rgb[3];
    tape_rgb(3, 0, 0, rgb);
    assert(rgb[0] == 255 && rgb[1] == 0 && rgb[2] == 0);
    puts("PASS: effect limits, dark tail, off frame, full-brightness head, showcase fades");
}
