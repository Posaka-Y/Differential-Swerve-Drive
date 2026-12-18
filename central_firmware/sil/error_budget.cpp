#include "error_budget.h"
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <ostream>
#include <stdexcept>

namespace sil {
void Metric::add(double value)
{
    if (!std::isfinite(value)) throw std::runtime_error("non-finite measurement");
    squares += value * value;
    peak = std::max(peak, std::abs(value));
    ++count;
}
double Metric::rms() const { return std::sqrt(squares / count); }

static double mm(Pose a, Pose b) { return 1000 * std::hypot(a.x - b.x, a.y - b.y); }

void Budget::score(Pose ideal, Pose delayed, Pose expected, Pose commanded, Pose actual, Pose estimate,
                   const Wheels &targets, const Wheels &measured)
{
    timing.add(mm(ideal, delayed));
    estimation.add(mm(actual, estimate));
    allocation.add(mm(expected, commanded));
    tracking.add(mm(commanded, actual));
    total.add(mm(ideal, actual));
    heading.add(std::remainder(ideal.yaw - actual.yaw, 2 * pi) * deg);
    for (int i = 0; i < 3; ++i) {
        steer.add(std::remainder(targets[i].angle_deg - measured[i].angle_deg, 360));
        wheel.add(targets[i].rpm - measured[i].rpm);
    }
}

void Budget::print(std::ostream &out, const char *scenario, const char *controller, bool json) const
{
    const Metric *components[] = {&timing, &estimation, &allocation, &tracking};
    const char *names[] = {"timing_lag_mm", "estimation_mm", "allocation_ff_distortion_mm", "unit_tracking_mm"};
    if (json) {
        out << std::setprecision(17) << "{\"scenario\":\"" << scenario << "\",\"controller\":\"" << controller << '"';
        for (int i = 0; i < 4; ++i)
            out << ",\"" << names[i] << "\":{\"rms\":" << components[i]->rms()
                << ",\"max\":" << components[i]->peak << '}';
        out << ",\"total_pos_rms_mm\":" << total.rms() << ",\"total_pos_max_mm\":" << total.peak
            << ",\"heading_rms_deg\":" << heading.rms() << ",\"steer_err_rms_deg\":" << steer.rms()
            << ",\"wheel_err_rms_rpm\":" << wheel.rms() << '}';
        return;
    }
    out << std::fixed << std::setprecision(3) << std::left << std::setw(25) << scenario
        << std::setw(22) << controller << std::right;
    for (auto m : {&timing, &estimation, &allocation, &tracking, &total})
        out << std::setw(9) << m->rms() << '/' << std::left << std::setw(8) << m->peak << std::right;
    out << std::setw(8) << heading.rms() << std::setw(8) << steer.rms() << std::setw(8) << wheel.rms() << '\n';
}
}  // namespace sil
