#pragma once

#include <cstdint>

#ifdef __cplusplus
extern "C" {
#endif

enum {
    ROLLING_LUT_SIZE = 1440,
    ROLLING_MAX_TRACKS = 32,
    ROLLING_MAX_OBSTACLES = 64,
};

typedef struct RollingCue {
    double x;
    double y;
    double vx;
    double vy;
    double stamp;
    double rms;
    double margin;
} RollingCue;

typedef struct RollingCandidate {
    RollingCue cue;
    double sigma_v;
    int32_t obstacle_index;  // index in obstacles[] matching this cue, or -1
    int32_t track_index;     // caller's index into candidates list
} RollingCandidate;

typedef struct RollingFootprint {
    double support[ROLLING_LUT_SIZE];
    double radius[ROLLING_LUT_SIZE];
} RollingFootprint;

typedef struct RollingSearchRequest {
    double scan_end;
    double scan_end_state[3][3];  // [order 0..2][x, y, yaw]
    double reach;                 // robot.reach0 + R_PICK
    double side;                  // robot.side
    int32_t reserve_motion;       // 0 or 1
    int32_t num_candidates;
    int32_t num_obstacles;
    RollingCandidate candidates[ROLLING_MAX_TRACKS];
    RollingCue obstacles[ROLLING_MAX_OBSTACLES];
} RollingSearchRequest;

typedef struct RollingSearchResult {
    int32_t found;
    int32_t candidate_index;  // index into request.candidates[]
    int32_t track_index;      // candidate.track_index
    int32_t turn_index;       // 0..6
    int32_t has_via;          // 0 or 1
    int32_t outside;          // 0 or 1
    int32_t via_shift_index;
    int32_t entry_shift_index;
    int32_t finish_shift_index;
    double angle_deg;
    double spin;
    double cost;
    double away;
    double focus;
    double exit_t;
    double gate;
    double end_t;
    double via_end_t;
    double via_c[7][3];     // degree-6 Bernstein control points if has_via
    double entry_c[7][3];   // degree-6 Bernstein control points [u_start, focus]
    double finish_c[7][3];  // degree-6 Bernstein control points [exit_t, gate]
    double trench_c[6][3];  // degree-5 Bernstein control points [gate, end_t]
    double solve_us;        // wall-clock solve duration inside C++
} RollingSearchResult;

// Synchronous zero-heap route selection matching search_route.choose().
int rolling_route_choose(
    const RollingSearchRequest* req,
    const RollingFootprint* footprint,
    RollingSearchResult* out);

// Check obstacle clearance along a degree-5 Bernstein curve [start, end].
int rolling_footprint_clear_bpoly5(
    const double c[6][3],
    double start_t,
    double end_t,
    const RollingCue* obstacles,
    int32_t num_obstacles,
    const RollingFootprint* footprint);

// Asynchronous background planner handle (for 1 ms non-blocking control loop).
typedef struct RollingAsyncPlanner RollingAsyncPlanner;

RollingAsyncPlanner* rolling_async_create(const RollingFootprint* footprint);
void rolling_async_destroy(RollingAsyncPlanner* planner);

// Non-blocking submit from real-time thread. Returns 1 if accepted, 0 if busy.
int rolling_async_submit(
    RollingAsyncPlanner* planner,
    uint64_t request_id,
    const RollingSearchRequest* req);

// Non-blocking poll from real-time thread. Returns 1 if a new result is ready.
int rolling_async_poll(
    RollingAsyncPlanner* planner,
    uint64_t* out_request_id,
    RollingSearchResult* out_result);

#ifdef __cplusplus
}  // extern "C"
#endif
