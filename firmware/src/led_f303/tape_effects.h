#ifndef TAPE_EFFECTS_H
#define TAPE_EFFECTS_H
#include <stdint.h>

/* Smooth triangle with zero slope at each end; no floating-point startup. */
static inline uint32_t tape_wave(uint32_t position)
{
    uint32_t x = position % 512U;
    if (x > 255U) x = 511U - x;
    return x * x * (765U - 2U * x) / 65025U;
}

static inline void tape_showcase(uint32_t mode, uint32_t phase, uint32_t pixel,
                                 uint8_t rgb[3])
{
    uint32_t a = tape_wave(phase * 3U + pixel * 70U);
    uint32_t b = tape_wave(phase * 2U + pixel * 43U + 170U);
    uint32_t r, g, blue;
    if (mode == 4U) { /* Deep blue, violet and turquoise aurora. */
        r = a * 70U / 255U;
        g = (255U - a) * b * 65U / 65025U;
        blue = 35U + b * 75U / 255U;
    } else if (mode == 5U) { /* Continuous pink/cyan ribbons, no pixel jumps. */
        a = tape_wave(phase * 5U + pixel * 90U);
        uint32_t glow = 55U + b * 200U / 255U;
        r = a * glow / 255U;
        g = (255U - a) * glow / 255U;
        blue = glow;
    } else { /* Warm gold with staggered soft sparkles. */
        a = tape_wave(phase * 5U + pixel * 197U);
        uint32_t sparkle = a * a / 255U;
        sparkle = sparkle * sparkle / 255U;
        r = 18U + sparkle * 180U / 255U;
        g = 4U + sparkle * 90U / 255U;
        blue = sparkle * 12U / 255U;
    }
    uint32_t sum = r + g + blue;
    if (sum > 160U) { r = r * 160U / sum; g = g * 160U / sum; blue = blue * 160U / sum; }
    /* Fade each 8-second scene into darkness at both ends. */
    uint32_t fade = phase < 20U ? phase : (phase > 299U ? 319U - phase : 20U);
    rgb[0] = (uint8_t)(r * fade / 20U);
    rgb[1] = (uint8_t)(g * fade / 20U);
    rgb[2] = (uint8_t)(blue * fade / 20U);
}

/* RGB order verified on this tape. 9 is a provisional chase span for 600mm;
 * the physical IC count has not been measured. Rainbow max sum 64,
 * breathing max sum 128, chase head max sum 255 (only one head pixel).
 */
static inline void tape_rgb(uint32_t mode, uint32_t phase, uint32_t pixel,
                            uint8_t rgb[3])
{
    rgb[0] = rgb[1] = rgb[2] = 0;
    if (mode == 0) return;
    if (mode >= 4U && mode <= 6U) {
        tape_showcase(mode, phase % 320U, pixel, rgb);
        return;
    }
    uint32_t hue = (phase * 4U + pixel * 96U) % 768U;
    uint32_t level = 64U;
    if (mode == 2) {
        uint32_t triangle = phase % 128U;
        level = (triangle < 64U ? triangle : 127U - triangle) * 128U / 63U;
        hue = (phase * 2U) % 768U;
    } else if (mode == 3) {
        uint32_t head = (phase / 5U) % 9U;
        if (pixel >= 9U) return;
        uint32_t age = (head + 9U - pixel) % 9U;
        level = age == 0U ? 255U : (age == 1U ? 64U : (age == 2U ? 16U : 0U));
        hue = (phase * 4U) % 768U;
    }
    uint32_t sector = hue / 256U;
    uint32_t rising = (hue % 256U) * level / 256U;
    rgb[sector] = (uint8_t)(level - rising);
    rgb[(sector + 1U) % 3U] = (uint8_t)rising;
}
#endif
