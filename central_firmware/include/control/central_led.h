#pragma once
#include "control/central_rt_core.h"
#include "control/led_safety_link.h"

namespace dsd::central {
// Shared by the G474 and the simulated F303 link. No motion commands originate here.
class CentralLed {
public:
    LedSafetyLink link;
    CentralLed() { link.estop_latched=false; }
    void update(const RtOutput &rt, bool estop_ok, bool theme) {
        using R=OperationReason;
        const auto &o=rt.op;
        const bool stop=o.state==OperationState::Fault || !estop_ok;
        // Stop display latches on Fault/ESTOP and clears on the next accepted Options start.
        link.observe(!stop,o.start_accepted,stop);
        link.power_off=!o.motor_power_enable;
        link.automatic=o.state==OperationState::Running && rt.reference.chunk_seq;
        // A host reconnect while powered off is routine; only one that stopped a powered run warns.
        if (o.reason!=R::SourceChanged) energized_change=false;
        else if (was_powered) energized_change=true;
        was_powered=o.motor_power_enable;
        const bool abnormal=o.state==OperationState::Off &&
            (o.reason==R::InputLost || o.reason==R::DriveLost || o.reason==R::SensorLost ||
             o.reason==R::StartTimeout || o.reason==R::StopTimeout ||
             (o.reason==R::SourceChanged && energized_change));
        link.warning=rt.state.degraded_flags || abnormal;
        link.theme=theme;
    }

    host::LedDiag diagnostics(uint64_t us) const {
        const uint32_t ms=uint32_t(us/1000);
        host::LedDiag d{};
        d.time_us=us;
        d.requested=link.theme;
        d.display=255;
        d.status_age_ms=link.status_age_ms(ms);
        if (link.fresh(ms)) {
            d.build_tag=link.identity(ms);
            d.session=link.session();
            d.state_seq=link.confirmed_state;
            d.display=link.active_display;
            d.link_flags=link.link_flags;
            d.rejects=link.rejects;
        }
        return d;
    }
private:
    bool was_powered=false, energized_change=false;
};
}
