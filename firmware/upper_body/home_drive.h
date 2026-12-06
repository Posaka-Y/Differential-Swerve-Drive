#ifndef HOME_DRIVE_H
#define HOME_DRIVE_H
#include "arm_homing.h"
#include "arm_path.h"

typedef struct {
    uint16_t id;
    uint8_t dlc, data[8];
} HomeCanFrame; /* standard Classic CAN data frames */

typedef struct {
    uint16_t tx_id, feedback_id; /* DM CAN_ID / MST_ID. For C610 derived from node. */
    uint8_t node; /* C610 1..8, DM low four bits of CAN_ID */
    int sign;
    float pmax, vmax, tmax; /* actual DM mapping read from drive */
    /* Output Nm (DM) or amperes (C610), signed in positive JOINT direction.
     * Gains act on joint speed error. bias permits measured Z gravity support. */
    float kp, ki, bias, effort_limit;
} HomeDriveConfig;

typedef struct {
    ArmHoming home;
    bool input_fault;
    HomeEncoder enc[HOME_AXES];
    HomeDriveConfig motor[HOME_AXES];
    float integral[HOME_AXES], hold_position[HOME_AXES];
} HomeDrive;

bool home_drive_init(HomeDrive *d, const HomeDriveConfig config[HOME_AXES]);
/* Unrelated IDs are ignored. Invalid feedback latches a fault and invalidates
 * continuity; re-initialize the drive instance before a fresh homing request. */
bool home_drive_receive(HomeDrive *d, const HomeCanFrame *f, uint32_t now_us);
/* Emits three frames only during an authorized sequence. On false, discard all
 * queued frames and invoke the platform stop/vertical-load policy. On DONE,
 * hand over to stationary hold at the measured calibrated positions. */
bool home_drive_tick(HomeDrive *d, uint8_t contacts, bool permit, float dt,
                     uint32_t now_us, HomeCanFrame out[HOME_AXES]);
/* Call on a new XYZ request after homing. Uses fresh calibrated coordinates
 * directly in the vehicle frame and does not start motion. */
bool home_drive_plan_tip_near(const HomeDrive *drive, uint32_t now_us, float opening,
                              const float target[3], const ArmObstacle *near,
                              unsigned count, ArmPath *path);
bool home_drive_plan_tip(const HomeDrive *drive, uint32_t now_us, float opening,
                         const float target[3], ArmPath *path);
#endif
