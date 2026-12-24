#pragma once
#include "generated/robot_constants.h"
#include <stddef.h>
#include <string.h>

namespace dsd { namespace host {
constexpr size_t MaxPayload = 240, MaxFrame = 8 + MaxPayload + 2 + 2;
enum Type : uint8_t {
    HELLO = 1, TIME_SYNC = 2, MODE_REQ = 0x10, TELEOP_INPUT, TRAJECTORY_CHUNK, UPPER_GOAL,
    LED_THEME = 0x14, ROTATION_SETUP = 0x15, POLARITY_SET = 0x16,
    TRACE_ENABLE = 0x17, TRACE_STARTS = 0x18, TRACE_FULL = 0x19, CAN_MAINT = 0x20,
    STATE_FAST = 0x80, DRIVE_STATE, IMU_ODOM_RAW, UPPER_STATE, POWER_DIAG, LED_DIAG,
    PEER_DIAG = 0x86, ODOM_FAULT = 0x87, ODOM_LINK_DIAG = 0x88,
    ROTATION_STATUS = 0x89, DRIVE_LINK_DIAG = 0x8a, ODOM_TX_FAULT = 0x8b,
    ODOM_RECOVERY = 0x8c, POLARITY_ACK = 0x8d, MOTOR_FEEDBACK = 0x8e, CONTROL_DIAG = 0x8f, CAN_MAINT_RX = 0x90, TRACE_TICK = 0x91, TRACE_CAN = 0x92, TRACE_POWER = 0x93,
    TRACE_GROUP = 0x94, TRACE_SHORT = 0x95, TRACE_STATUS = 0x96, TRACE_TX = 0x97
};
enum Action : uint8_t { ARM = 1, RUN_TELEOP, RUN_TRAJ, STOP, CLEAR_FAULT, RUN_PROBE };
enum Button { Connected = 1, R1 = 2, L1 = 4, Options = 8, Circle = 16, Neutral = 32 };

// Wire layout for little-endian G474 and SIL. TIME_SYNC direction by length.
static_assert(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__ && sizeof(float) == 4, "wire ABI");
#pragma pack(push, 1)
struct FullRequest { uint64_t boot, epoch; };
struct Header { uint8_t version, type; uint16_t seq, length, flags; };
// Optional host build identifier. DEV1 selects local chassis-only teleoperation.
constexpr uint32_t DevHost = 0x31564544;
struct Hello {
    uint8_t role;
    uint32_t build_id, constants_hash = DSD_ROBOT_CONSTANTS_HASH;
    uint64_t central_boot_id, control_epoch;
};
struct TimeSyncReq { uint64_t host_tx_ns; };
struct TimeSyncResp { uint64_t host_tx_ns, central_rx_us, central_tx_us; };
struct ModeReq { uint8_t action; uint32_t req_id; };
struct Polarity { uint64_t boot, epoch, state_us; uint8_t mask; };
struct TeleopInput { uint32_t sample_seq; uint16_t age_ms, flags; float vx, vy, omega; };
// Odom frame, SI derivatives at segment start (not divided by factorials).
struct Segment { uint32_t duration_us; float x, vx, ax, jx, y, vy, ay, jy, yaw, omega, alpha; };
struct TrajectoryChunk {
    uint32_t chunk_seq;
    uint64_t epoch, t0_us;
    uint8_t segment_count;
    Segment segments[3];
    size_t size() const { return offsetof(TrajectoryChunk, segments) + segment_count*sizeof(Segment); }
};
struct UpperGoal { float z_mm, r_mm, theta_deg; uint8_t gripper_cmd, homing_req; };
struct LedTheme { uint32_t seq; uint8_t theme; };
enum RotationKind : uint8_t { MotorCheck=1, Lifted=2, Ground=3 };
enum RotationPhase : uint8_t { AwaitStart=1, Preparing, AwaitHold, Aligning, Spinning,
                               Braking, Complete, Aborted };
struct RotationSetup {
    uint64_t central_boot, epoch, peers[4]; // epoch before ARM, peer boots 1..4
    uint32_t nonce;
    uint8_t kind, reverse_mask;
};
struct RotationStatus {
    uint64_t time_us;
    uint32_t nonce;
    uint8_t kind, phase, reverse_mask, error;
    float tangent_deg[3], wheel_rpm;
};
static_assert(sizeof(RotationSetup)==54 && sizeof(RotationStatus)==32,"rotation trial wire layout");
struct OdomRecovery { uint64_t time_us; uint32_t count; };
struct OdomFault {
    uint64_t time_us, gap_us;
    uint32_t yaw_age_us, imu_age_us;
    uint8_t cause, yaw_seq, wheel_seq, yaw_flags, quality;
};
struct OdomLinkDiag {
    uint64_t time_us;
    uint16_t arbitration_lost, tx_errors, retries, drops;
    uint32_t can1_rx_loss_events;
};
static_assert(sizeof(OdomLinkDiag)==20, "odometry link diagnostic layout");
struct OdomTxFault {
    uint64_t first_rx_us, odom_boot;
    uint16_t age_us;
    uint8_t sequence, detail, tsr, esr, tec, rec;
};
static_assert(sizeof(OdomTxFault)==24, "first sensor TX loss layout");
struct PeerDiag {
    uint64_t time_us, boots[4];
    uint32_t tags[4];
    uint8_t matched;  // bit 0..2 drive 1..3, bit 3 odometry
};
struct DriveLinkDiag {
    uint64_t time_us;
    uint32_t rx_loss_events, sequence_gaps[3], hello_age_us[3], state_age_us[3];
    uint8_t mismatch[3]; // bits: missing/invalid HELLO, old HELLO, tag, boot, old state
};
static_assert(sizeof(DriveLinkDiag)==51, "drive reception diagnostic layout");
enum MaintenanceOp : uint8_t { MaintOpen=1, MaintKeep, MaintIdentify, MaintTransfer, MaintClose };
struct MaintenanceRequest {
    uint64_t central_boot;
    uint32_t key, request, subscription;
    uint8_t unit, op;
    uint8_t packet[32];
};
struct MaintenanceEvent {
    uint64_t time_us;
    uint32_t key, request;
    uint16_t id; // zero with zero length is a motor-off heartbeat
    uint8_t unit, length;
    uint8_t data[68]; // up to 64 CAN bytes, or a complete legacy 0x304 block
    size_t size() const { return offsetof(MaintenanceEvent,data)+length; }
};
struct ControlDiag {
    uint64_t time_us;
    uint32_t gains_hash;
    float kp_xy, kp_yaw, kd_xy, kd_yaw, max_corr_v_mps, max_corr_omega_rad_s, feedback_taper_mps;
};
static_assert(sizeof(ControlDiag) == 40, "control wire layout");
struct LedDiag {
    uint64_t time_us;
    uint32_t build_tag;
    uint16_t session, state_seq, status_age_ms;
    uint8_t display, link_flags, rejects, requested;
};
struct StateFast {
    uint64_t central_time_us;
    float x_m, y_m, yaw_rad, vx, vy, omega;
    uint8_t op_state, op_reason, motor_en;
    uint16_t degraded_flags;
    uint32_t applied_chunk_seq;
};
struct DriveState {
    uint64_t time_us;
    float steer_deg[3], wheel_rpm[3];
    int16_t currents[6];
    uint8_t state[3], reason[3], tec[3], rec[3], bus_off_mask;
};
// One entry per CAN ID. A zero boot marks an absent sample. The two
// timestamps are in different clock domains. No C620 per-motor age on V2.
struct MotorSample {
    uint64_t received_us, drive_boot;
    uint32_t drive_us;
    int16_t command[2], feedback[2];
    uint16_t rotor[2];
};
struct MotorFeedback { uint64_t time_us; MotorSample units[3]; };
static_assert(sizeof(MotorFeedback)==104, "motor telemetry layout");
struct ImuOdomRaw {
    uint64_t time_us;
    float wheel_mps[3], accel[3], gyro[3], residual[3];
    uint16_t quality;
};
struct UpperState { uint64_t time_us; float z_mm, r_mm, theta_deg; uint8_t limits, gripper, guard; };
struct PowerDiag {
    uint64_t time_us;
    float volts[2], amps[2];
    uint32_t usb_drops, can_drops, builds[6];
    uint8_t load_percent[6];
};
#pragma pack(pop)
static_assert(sizeof(Header) == 8 && sizeof(TrajectoryChunk) <= MaxPayload, "packet size");
static_assert(sizeof(LedTheme) == 5 && sizeof(LedDiag) == 22, "LED wire layout");
static_assert(sizeof(MaintenanceRequest)==54 && sizeof(MaintenanceEvent)==88, "UPD1 USB layout");

struct Packet {
    Header header;
    uint8_t data[MaxPayload];
    template<class T> bool read(T &value) const {
        if (header.length != sizeof(T) || sizeof(T) > MaxPayload) return false;
        memcpy(&value, data, sizeof(T));
        return true;
    }
};
struct Frame { uint8_t bytes[MaxFrame]; size_t size; };
uint16_t crc16(const uint8_t *data, size_t size);
bool encode(Type type, uint16_t seq, const void *payload, size_t length, Frame &out, uint16_t flags = 0);
class Decoder {
public:
    bool push(uint8_t byte, Packet &out);
    uint32_t drops = 0, bad_crc = 0, oversize = 0;
private:
    uint8_t buffer_[MaxFrame-1];
    size_t used_ = 0;
};
} }
