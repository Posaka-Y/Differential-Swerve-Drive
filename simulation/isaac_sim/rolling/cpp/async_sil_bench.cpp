#include "route_search.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <numeric>
#include <thread>
#include <vector>

namespace {

using Clock = std::chrono::steady_clock;

struct Stats {
    double median_us;
    double p95_us;
    double p99_us;
    double max_us;
    double mean_us;
};

Stats compute_stats(std::vector<double> vals) {
    if (vals.empty()) return {0, 0, 0, 0, 0};
    std::sort(vals.begin(), vals.end());
    auto pct = [&](double p) {
        const double idx = p * static_cast<double>(vals.size() - 1);
        const size_t lo = static_cast<size_t>(idx);
        const size_t hi = std::min(lo + 1, vals.size() - 1);
        const double f = idx - static_cast<double>(lo);
        return vals[lo] * (1.0 - f) + vals[hi] * f;
    };
    const double sum = std::accumulate(vals.begin(), vals.end(), 0.0);
    return {
        pct(0.50),
        pct(0.95),
        pct(0.99),
        vals.back(),
        sum / static_cast<double>(vals.size()),
    };
}

// Conservative synthetic footprint approximating the robot's CAD low-body hull.
RollingFootprint make_synthetic_footprint() {
    RollingFootprint fp{};
    for (int i = 0; i < ROLLING_LUT_SIZE; ++i) {
        const double a = static_cast<double>(i) * (2.0 * 3.14159265358979323846 / ROLLING_LUT_SIZE);
        const double hx = 0.275, hy = 0.275;
        const double supp = hx * std::fabs(std::cos(a)) + hy * std::fabs(std::sin(a));
        fp.support[i] = supp;
        fp.radius[i] = supp + 0.0325 + 0.012;
    }
    return fp;
}

// Build a heavy worst-case request (3 candidates + 6 obstacles, forcing extended/outside search).
RollingSearchRequest make_heavy_request(int variant) {
    RollingSearchRequest req{};
    req.scan_end = 1.80;
    req.scan_end_state[0][0] = 1.351;
    req.scan_end_state[0][1] = 2.917;
    req.scan_end_state[0][2] = 0.256;
    req.scan_end_state[1][0] = -0.063;
    req.scan_end_state[1][1] = -0.035;
    req.scan_end_state[1][2] = -0.945;
    req.reach = 0.250 + 0.285;
    req.side = 0.045;
    req.reserve_motion = (variant % 2);

    // 3 candidates + 3 static map marks = 6 obstacles
    req.num_candidates = 3;
    req.num_obstacles = 6;

    const double shift = 0.02 * static_cast<double>((variant % 5) - 2);
    const bool hard_infeasible = (variant % 3 == 0);

    if (hard_infeasible) {
        // Multi-ball crowded infeasible/extended scenario (triggers ~200+ ms in Python)
        req.candidates[0] = {{0.78 + shift, 1.75, 0.01, 0.03, 1.78, 0.001, 0.0}, 0.002, 0, 0};
        req.candidates[1] = {{1.20 + shift, 1.50, 0.025, 0.03, 1.78, 0.001, 0.0}, 0.002, 1, 1};
        req.candidates[2] = {{1.55 + shift, 1.85, -0.02, 0.01, 1.78, 0.001, 0.0}, 0.002, 2, 2};
    } else {
        // Feasible moving diagonal / return lane scenario
        req.candidates[0] = {{1.206 + shift, 1.49, 0.028, 0.035, 1.78, 0.001, 0.0}, 0.002, 0, 0};
        req.candidates[1] = {{0.788 + shift, 1.789, 0.0, 0.041, 1.78, 0.001, 0.0}, 0.002, 1, 1};
        req.candidates[2] = {{1.34 + shift, 1.53, 0.0, 0.0, 1.78, 0.001, 0.0}, 0.002, 2, 2};
    }

    for (int i = 0; i < 3; ++i) {
        req.obstacles[i] = req.candidates[i].cue;
    }
    // Red01, Red02, Red03 supply marks
    req.obstacles[3] = {0.75, 1.00, 0.0, 0.0, 0.0, 0.0, 0.0};
    req.obstacles[4] = {1.00, 1.00, 0.0, 0.0, 0.0, 0.0, 0.0};
    req.obstacles[5] = {1.25, 1.00, 0.0, 0.0, 0.0, 0.0, 0.0};
    return req;
}

// Simulate 1 ms control tick work (kinematics + PID + odometry ~20-40 us).
volatile double g_sink = 0.0;
void simulate_1ms_control_tick(int tick) {
    double acc = 0.0;
    const double base = 0.001 * static_cast<double>(tick);
    for (int i = 0; i < 64; ++i) {
        const double x = base + 0.01 * static_cast<double>(i);
        acc += std::sin(x) * std::cos(x) + std::sqrt(1.0 + x * x);
    }
    g_sink = acc;
}

struct SilRunResult {
    Stats tick_work_us;
    Stats period_jitter_us;
    Stats solve_us;
    Stats e2e_latency_us;
    int ticks;
    int overruns_1ms;
    int completed_plans;
};

SilRunResult run_1ms_sil(const RollingFootprint& fp, int num_ticks, bool enable_async, bool enable_sync) {
    RollingAsyncPlanner* planner = enable_async ? rolling_async_create(&fp) : nullptr;

    std::vector<double> work_us;
    std::vector<double> jitter_us;
    std::vector<double> solve_us;
    std::vector<double> e2e_us;
    work_us.reserve(num_ticks);
    jitter_us.reserve(num_ticks);

    int overruns = 0;
    int completed = 0;
    uint64_t next_req_id = 1;
    bool inflight = false;
    Clock::time_point submit_time{};

    // Pre-build requests outside loop
    std::vector<RollingSearchRequest> reqs;
    for (int i = 0; i < 12; ++i) {
        reqs.push_back(make_heavy_request(i));
    }

    auto next_tick = Clock::now() + std::chrono::milliseconds(1);
    auto prev_start = Clock::now();

    for (int tick = 0; tick < num_ticks; ++tick) {
        std::this_thread::sleep_until(next_tick);
        const auto t_start = Clock::now();
        if (tick > 0) {
            const double period = std::chrono::duration<double, std::micro>(t_start - prev_start).count();
            jitter_us.push_back(std::fabs(period - 1000.0));
        }
        prev_start = t_start;

        // 1. Standard 1 ms real-time control loop work
        simulate_1ms_control_tick(tick);

        // 2. Non-blocking async planner interaction (every 20 ms or as soon as idle)
        if (enable_async) {
            uint64_t rid = 0;
            RollingSearchResult res{};
            if (rolling_async_poll(planner, &rid, &res)) {
                const auto now = Clock::now();
                solve_us.push_back(res.solve_us);
                e2e_us.push_back(std::chrono::duration<double, std::micro>(now - submit_time).count());
                inflight = false;
                ++completed;
            }
            if (!inflight && (tick % 10 == 0)) {
                const auto& r = reqs[static_cast<size_t>(next_req_id % reqs.size())];
                if (rolling_async_submit(planner, next_req_id, &r)) {
                    submit_time = Clock::now();
                    inflight = true;
                    ++next_req_id;
                }
            }
        } else if (enable_sync && (tick % 50 == 10)) {
            RollingSearchResult res{};
            const auto& r = reqs[static_cast<size_t>(next_req_id % reqs.size())];
            rolling_route_choose(&r, &fp, &res);
            solve_us.push_back(res.solve_us);
            e2e_us.push_back(res.solve_us);
            ++completed;
            ++next_req_id;
        }

        const auto t_end = Clock::now();
        const double work = std::chrono::duration<double, std::micro>(t_end - t_start).count();
        work_us.push_back(work);
        if (work > 1000.0) {
            ++overruns;
        }

        next_tick += std::chrono::milliseconds(1);
        if (Clock::now() > next_tick + std::chrono::milliseconds(2)) {
            next_tick = Clock::now() + std::chrono::milliseconds(1);
        }
    }

    if (planner) {
        rolling_async_destroy(planner);
    }

    return {
        compute_stats(work_us),
        compute_stats(jitter_us),
        compute_stats(solve_us),
        compute_stats(e2e_us),
        num_ticks,
        overruns,
        completed,
    };
}

}  // namespace

int main() {
    const RollingFootprint fp = make_synthetic_footprint();
    constexpr int kTicks = 2000;  // 2.0 seconds @ 1 kHz per mode

    const auto base = run_1ms_sil(fp, kTicks, false, false);
    const auto async = run_1ms_sil(fp, kTicks, true, false);
    const auto sync = run_1ms_sil(fp, kTicks, false, true);

    std::printf("{\n");
    auto print_run = [](const char* name, const SilRunResult& r, bool comma) {
        std::printf(
            "  \"%s\": {\n"
            "    \"ticks\": %d,\n"
            "    \"overruns_1ms\": %d,\n"
            "    \"completed_plans\": %d,\n"
            "    \"tick_work_us\": {\"median\": %.2f, \"p95\": %.2f, \"p99\": %.2f, \"max\": %.2f},\n"
            "    \"period_jitter_us\": {\"median\": %.2f, \"p95\": %.2f, \"p99\": %.2f, \"max\": %.2f},\n"
            "    \"solve_us\": {\"median\": %.2f, \"p95\": %.2f, \"p99\": %.2f, \"max\": %.2f},\n"
            "    \"e2e_latency_us\": {\"median\": %.2f, \"p95\": %.2f, \"p99\": %.2f, \"max\": %.2f}\n"
            "  }%s\n",
            name, r.ticks, r.overruns_1ms, r.completed_plans,
            r.tick_work_us.median_us, r.tick_work_us.p95_us, r.tick_work_us.p99_us, r.tick_work_us.max_us,
            r.period_jitter_us.median_us, r.period_jitter_us.p95_us, r.period_jitter_us.p99_us, r.period_jitter_us.max_us,
            r.solve_us.median_us, r.solve_us.p95_us, r.solve_us.p99_us, r.solve_us.max_us,
            r.e2e_latency_us.median_us, r.e2e_latency_us.p95_us, r.e2e_latency_us.p99_us, r.e2e_latency_us.max_us,
            comma ? "," : "");
    };
    print_run("baseline_1ms", base, true);
    print_run("async_worker_1ms", async, true);
    print_run("sync_inline_1ms", sync, false);
    std::printf("}\n");

    return (async.overruns_1ms == 0 && async.completed_plans > 0) ? 0 : 1;
}
