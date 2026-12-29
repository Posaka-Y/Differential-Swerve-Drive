#include "platform/can_application.h"
#include "generated/robot_constants.h"

/* The marker and stack addresses are part of the installed UPD1 loader ABI. */
#if defined(DSD_DRIVE_CAN_APP)
#define DSD_APP_ROLE 1
__attribute__((used,section(".update_marker")))
static const char marker[16]="DSD-G474RE-RC-V1";

/* Same independent watchdog as the deployed dev16. Feed on a completed tick only. */
static volatile uint32_t *const iwdg=(volatile uint32_t *)0x40003000U;
void drive_watchdog_feed(void) { iwdg[0]=0xaaaa; }
void drive_watchdog_start(void)
{
    iwdg[0]=0xcccc;
    iwdg[0]=0x5555;
    iwdg[1]=0;
    iwdg[2]=799;
    while (iwdg[3]) {} // a stalled peripheral leaves the watchdog running
    drive_watchdog_feed();
}
#elif defined(DSD_ODOM_CAN_APP)
#define DSD_APP_ROLE 4
__attribute__((used,section(".update_marker")))
static const char marker[16]="DSD-F405-ODOM-V1";
#else
#error Select a relocated application
#endif

__attribute__((used,section(".v3_identity")))
static const uint32_t identity[3]={0x33445344U,DSD_APP_ROLE,DSD_ROBOT_CONSTANTS_HASH};
