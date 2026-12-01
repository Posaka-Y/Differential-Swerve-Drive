// The pinned host bridge exposes rc_targets but has no public geometry setter.
// Compile it in this translation unit so the simulator can also supply USD geometry.
#include "canable_rc_bridge.cpp"

void dsd_sim_configure_rc_geometry(void *context, const dsd::central::CoordinatorConfig &config)
{
    static_cast<RcBridge *>(context)->config = config;
}
