#include "odom_v3_app.h"
#include "platform/odom_f405.h"

int main(void)
{
    static odom_app_t app;
    odom_hw_init();
    if (!odom_hw_imu_init()) for (;;) {}
    while (odom_hw_time()<100000) {}
    uint64_t next = odom_hw_time();
    odom_app_init(&app,(odom_io_t){odom_hw_counts,odom_hw_imu_read,odom_hw_tx},next);
    for (;;) {
        uint64_t now = odom_hw_time();
        if (now < next+1000) continue;
        next = now-next>=2000 ? now : next+1000;
        odom_tick(&app,now);
    }
}
