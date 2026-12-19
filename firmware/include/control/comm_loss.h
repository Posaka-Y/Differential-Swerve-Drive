#pragma once
#include <stdint.h>

// Deadlines are inclusive. Subtract in the clock's unsigned width before
// converting to ms. Rejection never moves the last-good clock.
typedef enum { LINK_OK, LINK_BRAKE, LINK_STOP } loss_stage_t;
typedef enum {
#define LOSS_ROUTE(name, slow, stop) LOSS_##name,
#include "loss_routes.def"
#undef LOSS_ROUTE
    LOSS_COUNT
} loss_route_t;
typedef struct { uint16_t brake_ms, stop_ms; } loss_limit_t;
static const loss_limit_t loss_limits[LOSS_COUNT] = {
#define LOSS_ROUTE(name, slow, stop) {slow, stop},
#include "loss_routes.def"
#undef LOSS_ROUTE
};
typedef struct { uint32_t good_ms, failures; } loss_watch_t;
static inline loss_stage_t loss_stage(loss_route_t route, uint64_t age_ms)
{
    const loss_limit_t l=loss_limits[route];
    return age_ms>=l.stop_ms ? LINK_STOP : age_ms>=l.brake_ms ? LINK_BRAKE : LINK_OK;
}
static inline loss_stage_t loss_sample(loss_watch_t *w, loss_route_t route, uint32_t now, int ok)
{
    if (ok) w->good_ms=now;
    else ++w->failures;
    return loss_stage(route,now-w->good_ms);
}
