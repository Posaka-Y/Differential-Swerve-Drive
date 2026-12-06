/* Output-free F405 bench. Read diagnostic through SWD after magic is set. */
#include "arm_path.h"
#include <stdint.h>

#define REG32(addr) (*(volatile uint32_t *)(addr))
#define CYCCNT REG32(0xe0001004u)
static volatile struct {
    uint32_t magic, cycles[5], waypoints[5], ticks, max_tick_interval_cycles;
} diagnostic __attribute__((section(".diagnostic")));

/* HSI reset clock is 16 MHz. Measure interrupt spacing under planner load.
 * This heartbeat is a timing probe, not the real motor/CAN workload. */
static uint32_t previous_tick;
static void tick(void)
{
    uint32_t now = CYCCNT;
    uint32_t interval = now - previous_tick;
    if (diagnostic.ticks && interval > diagnostic.max_tick_interval_cycles)
        diagnostic.max_tick_interval_cycles = interval;
    previous_tick = now;
    ++diagnostic.ticks;
}

static void enable_tick(void)
{
    static uint32_t vectors[98] __attribute__((aligned(512)));
    const volatile uint32_t *original = (const volatile uint32_t *)0x08000000u;
    for (unsigned i = 0; i < 98; ++i) vectors[i] = original[i];
    vectors[15] = (uint32_t)tick;
    REG32(0xe000ed08u) = (uint32_t)vectors;
    __asm volatile ("dsb\nisb" ::: "memory");
    REG32(0xe000e014u) = 16000u-1u;
    REG32(0xe000e018u) = 0;
    REG32(0xe000e010u) = 7;
}

int main(void)
{
    static const ArmPose starts[] = {
        {-3.14159265f, 0.f, .1f, 0.f},
        {-4.39822972f, -.04f, .278f, .06f},
        {-2.89724656f, .09f, .003f, .06f}
    };
    static const float targets[][3] = {
        {-.29740159f, .17343785f, .38609175f},
        {.37833753f, .01832635f, .26609181f},
        {-.38971906f, -.09562189f, .21209171f}
    };
    REG32(0xe000edfcu) |= 1u << 24; /* DEMCR.TRCENA */
    REG32(0xe0001000u) |= 1u;       /* DWT_CTRL.CYCCNTENA */
    ArmObstacle boxes[ARM_OBSTACLE_MAX];
    for (unsigned j = 0; j < ARM_OBSTACLE_MAX; ++j) {
        boxes[j] = (ArmObstacle){{.8f, .8f, .1f}, {.81f, .81f, .2f}};
    }
    enable_tick();
    for (unsigned i = 0; i < 5; ++i) {
        unsigned fixture = i < 3 ? i : 1;
        if (i == 4) boxes[ARM_OBSTACLE_MAX-1] =
            (ArmObstacle){{.398f,-.007f,.328f},{.402f,-.003f,.332f}};
        ArmPath route;
        uint32_t before = CYCCNT;
        arm_plan_tip_near(starts[fixture], targets[fixture], boxes,
                          i < 3 ? 0 : ARM_OBSTACLE_MAX, &route);
        diagnostic.cycles[i] = CYCCNT - before;
        diagnostic.waypoints[i] = route.count;
    }
    REG32(0xe000e010u) = 0;
    diagnostic.magic = 0x50415448u;
    for (;;) {}
}

void Default_Handler(void)
{
    for (;;) {}
}
