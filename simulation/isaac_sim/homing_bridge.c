/* Single simulated arm per process. Receive and send the real motor payloads. */
#include "home_drive.h"
#include <stddef.h>

static HomeDrive drive;

int homing_init(const float edges[3], float z_bias)
{
    /* Simulated identities, MIT mapping, wiring signs and PI values. */
    const HomeDriveConfig motors[] = {
        {1,0x101,1,1, 32,50,8, 4,10,0,1.2f},
        {2,0x102,2,1, 32,50,8, 8,30,z_bias,3.5f},
        {0x200,0x203,3,1,0,0,0, 12,40,0,3}
    };
    const HomeSettings cfg[] = {
        {edges[0],.55f,.22f,1.5f,.05f,5.f,45},
        {edges[1],.065f,.035f,.35f,.006f,.40f,20},
        {edges[2],.085f,.040f,.40f,.007f,.40f,20}
    };
    return home_drive_init(&drive,motors) && arm_home_begin(&drive.home,cfg);
}

int homing_tick(const uint8_t rx[3][8], unsigned contacts, unsigned now,
                uint8_t tx[3][8], float calibrated[3])
{
    HomeCanFrame out[3];
    for (unsigned i=0; i<3; ++i) {
        HomeCanFrame f = {.id=drive.motor[i].feedback_id,.dlc=8};
        for (unsigned j=0; j<8; ++j) f.data[j]=rx[i][j];
        if (!home_drive_receive(&drive,&f,now)) return -1;
    }
    if (home_drive_tick(&drive,contacts,true,.001f,now,out)) {
        for (unsigned i=0; i<3; ++i)
            for (unsigned j=0; j<8; ++j) tx[i][j]=out[i].data[j];
    } else if (drive.home.phase == HOME_DONE) {
        for (unsigned i=0; i<3; ++i)
            if (!arm_home_position(&drive.home,i,&drive.enc[i],now,&calibrated[i])) return -1;
    }
    return (int)(10*drive.home.index+drive.home.phase);
}

int homing_plan(unsigned now, float opening, const float target[3], ArmPath *path)
{
    return home_drive_plan_tip(&drive, now, opening, target, path);
}
