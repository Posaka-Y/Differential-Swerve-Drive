// Local sensitivity around a recorded moving trajectory. The nominal response
// is measured, only the change in command passes through a first-order model.
#include "control/central_rt_core.h"
#include <algorithm>
#include <cmath>
#include <complex>
#include <iostream>
#include <vector>

using namespace dsd::central;
using XY = std::complex<double>;
struct Row {
    uint64_t tick, sample;
    RtInputs measured{};
    TrajectoryRef ref{};
};

static XY command(const Row &row, const RtInputs &in, float kd, float lead)
{
    const auto &r = row.ref;
    auto fb = trajectory_feedback;
    fb.kd_xy = kd;
    auto c = trajectory_correction(fb, r, in);
    XY v(r.twist.vx_mps, r.twist.vy_mps);
    XY a(r.derivative.ax_mps2, r.derivative.ay_mps2);
    // Offline only. Project acceleration along travel, never amplify lateral acceleration.
    double dot = (a*conj(v)).real();
    if (dot < 0) v *= 1 - std::min(double(lead)*-dot/std::norm(v), .2);
    return (v+XY(c.vx_mps,c.vy_mps))*std::polar(1.,double(in.pose.yaw));
}

static void replay(const std::vector<Row> &rows, double tau, bool align, float kd, float lead)
{
    XY dx{}, dv{};
    double peak = 0, last = 0, speed = 0;
    for (size_t i=0; i<rows.size(); ++i) {
        const auto &r = rows[i];
        auto in = r.measured;
        if (align) in.pose = pose_at_tick(in,r.sample,r.tick);
        in.pose.x += dx.real();
        in.pose.y += dx.imag();
        XY body = dv*std::polar(1.,-double(in.pose.yaw));
        in.twist.vx_mps += body.real();
        in.twist.vy_mps += body.imag();
        last = std::hypot(in.pose.x-r.ref.pose.x,in.pose.y-r.ref.pose.y);
        peak = std::max(peak,last);
        speed = std::max(speed,std::abs(std::hypot(in.twist.vx_mps,in.twist.vy_mps)
                                      -double(std::hypot(r.ref.twist.vx_mps,r.ref.twist.vy_mps))));
        auto u = command(r,in,kd,lead)-command(r,r.measured,trajectory_feedback.kd_xy,0);
        // Integrate to the following notice, using the actual inter-notice duration.
        if (i+1 < rows.size()) {
            double dt = (rows[i+1].tick-r.tick)*1e-6;
            auto next = dv+(u-dv)*(1-std::exp(-dt/tau));
            dx += u*dt-tau*(next-dv);
            dv = next;
        }
    }
    std::cout << tau << ' ' << align << ' ' << kd << ' ' << lead << ' '
              << peak*1000 << ' ' << last*1000 << ' ' << speed << '\n';
}

int main()
{
    std::vector<Row> rows;
    Row r{};
    dsd::host::TrajectoryChunk chunk{};
    // Each row carries the latest active three-segment packet in wire format.
    while (std::cin.peek()!=EOF) {
        auto &p=r.measured.pose;
        auto &v=r.measured.twist;
        if (!(std::cin>>r.tick>>r.sample>>p.x>>p.y>>p.yaw>>v.vx_mps>>v.vy_mps>>v.omega_rad_per_s)
            || std::cin.get()!='\n' || !std::cin.read(reinterpret_cast<char*>(&chunk),sizeof chunk)) return 1;
        TrajectoryChunkQueue q{};
        if (chunk.segment_count!=3 || !q.push(chunk,chunk.t0_us) || !q.evaluate(r.tick,r.ref)
            || std::hypot(r.ref.twist.vx_mps,r.ref.twist.vy_mps)<.1f || r.sample>r.tick
            || (!rows.empty() && (r.tick<=rows.back().tick || r.tick-rows.back().tick>12000))) return 2;
        rows.push_back(r);
    }
    if (rows.size()<30) return 3;
    std::cout << "tau_s aligned kd_xy brake_lead_s peak_mm end_mm peak_speed_error_mps\n";
    for (double tau : {.09,.13,.17}) {
        replay(rows,tau,false,trajectory_feedback.kd_xy,0);
        replay(rows,tau,true,trajectory_feedback.kd_xy,0);
        for (float kd : {.15f,.30f}) replay(rows,tau,true,kd,0);
        for (float lead : {.06f,.10f,.14f}) replay(rows,tau,true,trajectory_feedback.kd_xy,lead);
    }
}
