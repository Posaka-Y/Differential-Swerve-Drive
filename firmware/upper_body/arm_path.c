#include "arm_path.h"
#include <math.h>
#include <stdint.h>

struct Box { unsigned link; float center[3], half[3]; };
struct BoxPair { unsigned count; float plane[15][5]; };
#include "arm_model.inc"

static bool valid(ArmPose p)
{
    float q[] = {p.theta, p.z, p.r, p.gripper};
    for (unsigned i = 0; i < 4; ++i)
        if (!(q[i] >= limits[i][0] && q[i] <= limits[i][1])) return false;
    return true;
}

static ArmPose interpolate(ArmPose a, ArmPose b, float u)
{
    return (ArmPose){a.theta + u*(b.theta-a.theta), a.z + u*(b.z-a.z),
                     a.r + u*(b.r-a.r), a.gripper + u*(b.gripper-a.gripper)};
}

/* Bound the swept boxes about one midpoint. 5 mm separation and 15 mm of
 * downward lift error reproduce the allowances of the keyboard simulation. */
static bool boxes_clear(ArmPose p, float angular, float slide, float lift,
                        const ArmObstacle *near, unsigned count)
{
    for (unsigned i = 0; i < sizeof(self_pairs)/sizeof(self_pairs[0]); ++i) {
        const struct BoxPair *pair = &self_pairs[i];
        bool separated = false;
        for (unsigned j = 0; j < pair->count; ++j) {
            const float *plane = pair->plane[j];
            float separation = plane[0]+plane[1]*p.z+plane[2]*p.r+plane[3]*p.gripper;
            float motion = fabsf(plane[1])*(lift+.015f)
                         + fmaxf(fabsf(plane[2]), fabsf(plane[3]))*slide;
            if (fabsf(separation) > plane[4]+motion+.00501f) {
                separated = true;
                break;
            }
        }
        if (!separated) return false;
    }
    float c = cosf(p.theta), s = sinf(p.theta);
    float ac = fabsf(c), as = fabsf(s);
    unsigned nboxes = count ? sizeof(boxes)/sizeof(boxes[0]) : DETAIL_BOX_COUNT;
    for (unsigned i = 0; i < nboxes; ++i) {
        const struct Box *box = &boxes[i];
        if (box->link == 1 && count == 0) continue;
        float x = box->center[0], y = box->center[1];
        if (box->link >= 3) x -= p.r;
        if (box->link == 4) x -= p.gripper;
        float hx = box->half[0], hy = box->half[1];
        float pad = .00501f + slide + angular*(fabsf(x)+hx+fabsf(y)+hy);
        float cz = box->center[2] + (box->link == 1 ? 0.f : p.z);
        float bottom = cz - box->half[2] - .02001f - lift;
        float cx = c*x-s*y, cy = s*x+c*y;
        float ex = ac*hx+as*hy+pad, ey = as*hx+ac*hy+pad;
        float top = cz + box->half[2] + lift + .00501f;
        for (unsigned j = 0; j < count; ++j) {
            const ArmObstacle *o = near+j;
            if (cx+ex >= o->low[0] && cx-ex <= o->high[0] &&
                cy+ey >= o->low[1] && cy-ey <= o->high[1] &&
                top >= o->low[2] && bottom <= o->high[2]) return false;
        }
        if (box->link == 1 || i >= DETAIL_BOX_COUNT) continue; /* External checks only. */
        int x0 = (int)floorf((cx-ex-grid_origin[0])/CELL);
        int x1 = (int)floorf((cx+ex-grid_origin[0])/CELL);
        int y0 = (int)floorf((cy-ey-grid_origin[1])/CELL);
        int y1 = (int)floorf((cy+ey-grid_origin[1])/CELL);
        for (int ix = x0 < 0 ? 0 : x0; ix <= x1 && ix < NX; ++ix) {
            float dx = grid_origin[0]+(ix+.5f)*CELL-cx;
            for (int iy = y0 < 0 ? 0 : y0; iy <= y1 && iy < NY; ++iy) {
                if (heights[ix][iy] == INT16_MIN || .001f*heights[ix][iy] < bottom) continue;
                float dy = grid_origin[1]+(iy+.5f)*CELL-cy;
                float margin = pad + .5f*CELL*(ac+as);
                if (fabsf(c*dx+s*dy) <= hx+margin && fabsf(-s*dx+c*dy) <= hy+margin)
                    return false;
            }
        }
    }
    return true;
}

static bool segment(ArmPose a, ArmPose b, const ArmObstacle *near, unsigned count)
{
    if (!valid(a) || !valid(b)) return false;
    float angle = fabsf(b.theta-a.theta);
    float slide = fabsf(b.r-a.r)+fabsf(b.gripper-a.gripper);
    float lift = fabsf(b.z-a.z);
    unsigned steps = 1u + (unsigned)ceilf(angle/.04f + (slide+lift)/.015f);
    float half_step = .5f/(float)steps;
    for (unsigned i = 0; i < steps; ++i) {
        ArmPose mid = interpolate(a, b, (2*i+1)*half_step);
        if (!boxes_clear(mid, angle*half_step, slide*half_step, lift*half_step, near, count)) return false;
    }
    return true;
}

/* Rotate each obstacle into pivot coordinates once per request. Interval
 * arithmetic encloses the complete transformed box, including axis tilt. */
static bool to_pivot(const ArmObstacle *src, unsigned count, ArmObstacle *dst)
{
    if (count > ARM_OBSTACLE_MAX || (count && !src)) return false;
    for (unsigned j = 0; j < count; ++j) {
        for (unsigned i = 0; i < 3; ++i) {
            const float *row = base_to_pivot[i];
            float lo = row[3], hi = lo;
            for (unsigned k = 0; k < 3; ++k) {
                float a = src[j].low[k], b = src[j].high[k];
                if (!isfinite(a) || !isfinite(b) || a > b) return false;
                lo += row[k]*(row[k] >= 0 ? a : b);
                hi += row[k]*(row[k] >= 0 ? b : a);
            }
            if (!isfinite(lo) || !isfinite(hi)) return false;
            dst[j].low[i] = lo;
            dst[j].high[i] = hi;
        }
    }
    return true;
}

bool arm_segment_clear_near(ArmPose a, ArmPose b, const ArmObstacle *near, unsigned count)
{
    ArmObstacle local[ARM_OBSTACLE_MAX];
    return to_pivot(near, count, local) && segment(a, b, local, count);
}

bool arm_segment_clear(ArmPose a, ArmPose b)
{
    return segment(a, b, 0, 0);
}

bool arm_plan_tip_near(ArmPose start, const float target[3], const ArmObstacle *near,
                       unsigned count, ArmPath *out)
{
    if (!out) return false;
    out->count = 0;
    ArmObstacle local[ARM_OBSTACLE_MAX];
    if (!target || !valid(start) || !to_pivot(near, count, local)) return false;
    float v[3];
    for (unsigned i = 0; i < 3; ++i) {
        const float *row = base_to_pivot[i];
        v[i] = row[0]*target[0]+row[1]*target[1]+row[2]*target[2]+row[3];
        if (!isfinite(v[i])) return false;
    }
    float radius2 = v[0]*v[0]+v[1]*v[1]-tip_zero[1]*tip_zero[1];
    if (!(radius2 >= 0)) return false;
    float x = sqrtf(radius2);
    float theta = atan2f(v[1], v[0])-atan2f(tip_zero[1], x);
    if (theta > limits[0][1]+.000002f) theta -= 6.283185307f;
    ArmPose goal = {theta, v[2]-tip_zero[2], tip_zero[0]-x-start.gripper, start.gripper};
    /* Absorb sub-micrometre URDF axis roundoff at joint endpoints. */
    float *axes[] = {&goal.theta, &goal.z, &goal.r};
    for (unsigned i = 0; i < 3; ++i) {
        if (*axes[i] < limits[i][0]-.000002f || *axes[i] > limits[i][1]+.000002f) return false;
        *axes[i] = fminf(limits[i][1], fmaxf(limits[i][0], *axes[i]));
    }
    if (!segment(start,start, local, count) || !segment(goal,goal, local, count)) return false;
    out->waypoint[0] = start;
    if (segment(start, goal, local, count)) {
        out->waypoint[1] = goal;
        out->count = 2;
        return true;
    }
    ArmPose raised = start, over = goal;
    raised.z = over.z = limits[1][1];
    if (!segment(start,raised, local, count) || !segment(raised,over, local, count) ||
        !segment(over,goal, local, count)) return false;
    out->waypoint[1] = raised;
    out->waypoint[2] = over;
    out->waypoint[3] = goal;
    out->count = 4;
    return true;
}

bool arm_plan_tip(ArmPose start, const float target[3], ArmPath *out)
{
    return arm_plan_tip_near(start, target, 0, 0, out);
}

float arm_segment_duration(ArmPose a, ArmPose b, const float speed[3], const float accel[3])
{
    if (!speed || !accel || !valid(a) || !valid(b) || a.gripper != b.gripper) return -1.f;
    float delta[] = {fabsf(b.theta-a.theta), fabsf(b.z-a.z), fabsf(b.r-a.r)};
    float duration = 0.f;
    /* For u(t)=3t²-2t³ on [0,1], peak slope is 1.5, peak curvature is 6. */
    for (unsigned i = 0; i < 3; ++i) {
        if (!isfinite(speed[i]) || speed[i] <= 0 || !isfinite(accel[i]) || accel[i] <= 0)
            return -1.f;
        duration = fmaxf(duration, 1.5f*delta[i]/speed[i]);
        duration = fmaxf(duration, sqrtf(6.f*delta[i]/accel[i]));
    }
    return isfinite(duration) ? duration : -1.f;
}

bool arm_segment_sample(ArmPose a, ArmPose b, float duration, float elapsed, ArmPose *sample)
{
    if (!sample || !isfinite(elapsed) || !isfinite(duration) || duration < 0 ||
        !valid(a) || !valid(b) || a.gripper != b.gripper) return false;
    if (duration == 0 && (a.theta != b.theta || a.z != b.z || a.r != b.r)) return false;
    if (elapsed >= duration) *sample = b;
    else if (elapsed <= 0) *sample = a;
    else {
        float t = elapsed/duration;
        *sample = interpolate(a, b, t*t*(3.f-2.f*t));
    }
    return true;
}
