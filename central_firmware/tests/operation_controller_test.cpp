// Host test for the central OperationController contract (Track D).
// C++11: no aggregate initialisation of the policy structs; fields are set
// one by one so -Wpedantic/-Wmissing-field-initializers stay quiet.
#include "control/operation_controller.h"

#include <stdint.h>
#include <stdio.h>

using dsd::central::OperationConfig;
using dsd::central::OperationController;
using dsd::central::OperationInputs;
using dsd::central::OperationOutputs;
using dsd::central::OperationReason;
using dsd::central::OperationState;
using dsd::central::OperatorSample;

namespace {

int failures = 0;
int checks = 0;

void expect_true(bool value, const char *message, int line)
{
    ++checks;
    if (!value) {
        fprintf(stderr, "FAIL (line %d): %s\n", line, message);
        ++failures;
    }
}

#define EXPECT(cond) expect_true((cond), #cond, __LINE__)

const uint64_t kBoot = 0xC0FFEEull;
const uint64_t kSource = 0x5A5A0001ull;
const uint64_t kOtherSource = 0x5A5A0002ull;

// Pad state helpers ----------------------------------------------------------
struct Pad {
    bool connected, options, circle, r1, neutral;
    uint32_t age_ms;
};

Pad neutral_pad()
{
    Pad p;
    p.connected = true; p.options = false; p.circle = false;
    p.r1 = false; p.neutral = true; p.age_ms = 0;
    return p;
}

Pad pad_with(bool options, bool circle, bool r1, bool neutral)
{
    Pad p = neutral_pad();
    p.options = options; p.circle = circle; p.r1 = r1; p.neutral = neutral;
    return p;
}

class Rig {
public:
    explicit Rig(uint64_t boot = kBoot, OperationConfig config = OperationConfig())
        : c(boot, config), now(1000), seq(0), source(kSource), token(0)
    {
        in.estop_ok = true; in.drives_ok = true; in.odometry_ok = true;
        in.configuration_ok = true; in.other_fault = false;
        in.prepared_epoch = 0; in.motors_ready = false; in.stop_confirmed = false;
    }

    bool bind(uint64_t new_token, uint64_t new_source = kSource)
    {
        const bool ok = c.bind_source(new_source, new_token);
        if (ok) { token = new_token; source = new_source; seq = 0; }
        return ok;
    }

    // Steps with a new sample (next sequence) after advancing `dt` ms.
    OperationOutputs send(const Pad &p, uint32_t dt = 20)
    {
        now += dt;
        set_sample(p, ++seq);
        return c.step(now, in);
    }

    // Steps with an explicit sample identity (no auto-increment).
    OperationOutputs send_raw(const Pad &p, uint64_t src, uint64_t tok,
                              uint64_t sequence, uint32_t dt = 20)
    {
        now += dt;
        set_sample(p, sequence);
        in.input.source_boot = src; in.input.connection_token = tok;
        return c.step(now, in);
    }

    // Steps re-presenting the previous sample (no new data).
    OperationOutputs idle(uint32_t dt = 20)
    {
        now += dt;
        return c.step(now, in);
    }

    // Off -> armed -> accepted -> Starting -> Ready (r1 held, neutral).
    void to_ready()
    {
        send(neutral_pad());                       // arms Options
        OperationOutputs o = send(pad_with(true, false, false, true));
        EXPECT(o.start_accepted);
        in.prepared_epoch = o.epoch;
        o = send(pad_with(false, false, false, true));
        EXPECT(o.state == OperationState::Starting);
        in.motors_ready = true;
        send(pad_with(false, false, true, true));  // readiness observed
        o = send(pad_with(false, false, true, true));
        EXPECT(o.state == OperationState::Ready);
    }

    void to_running()
    {
        to_ready();
        const OperationOutputs o = send(pad_with(false, false, true, false));
        EXPECT(o.state == OperationState::Running);
    }

    OperationController c;
    OperationInputs in;
    uint32_t now;
    uint64_t seq, source, token;

private:
    void set_sample(const Pad &p, uint64_t sequence)
    {
        OperatorSample s;
        s.source_boot = source; s.connection_token = token; s.sequence = sequence;
        s.age_ms = p.age_ms; s.connected = p.connected; s.options = p.options;
        s.circle = p.circle; s.r1 = p.r1; s.axes_neutral = p.neutral;
        in.input = s;
    }
};

bool powered_hold(const OperationOutputs &o)
{
    return o.state == OperationState::Ready && o.motor_power_enable &&
        o.output_permitted && !o.track_operator && o.hold_steer_and_decelerate;
}

bool all_off(const OperationOutputs &o)
{
    return !o.motor_power_enable && !o.output_permitted && !o.track_operator &&
        !o.hold_steer_and_decelerate && !o.prepare_requested;
}

// ---------------------------------------------------------------------------

void test_bind_and_sequence_starts_at_one()
{
    Rig r;
    EXPECT(!r.c.bind_source(0, 1));
    EXPECT(!r.c.bind_source(kSource, 0));
    EXPECT(r.bind(5));
    EXPECT(!r.c.bind_source(kSource, 5));   // token must strictly increase
    EXPECT(!r.c.bind_source(kSource, 4));

    OperationOutputs o = r.send_raw(neutral_pad(), kSource, 5, 0);
    EXPECT(!o.input_fresh);                 // sequence 0 is never accepted
    EXPECT(o.state == OperationState::Off && all_off(o));
    EXPECT(o.central_boot == kBoot && o.epoch == 0);
    o = r.send_raw(neutral_pad(), kSource, 5, 1);
    EXPECT(o.input_fresh);
    o = r.send_raw(neutral_pad(), kSource, 5, 1);  // duplicate does not refresh
    EXPECT(o.input_fresh);
    // Unbound controller ignores everything.
    Rig unbound;
    o = unbound.send_raw(neutral_pad(), kSource, 1, 1);
    EXPECT(!o.input_fresh && o.state == OperationState::Off);
}

void test_two_stage_start()
{
    Rig r;
    r.bind(1);
    OperationOutputs o = r.send(neutral_pad());
    EXPECT(o.state == OperationState::Off && !o.start_accepted);

    o = r.send(pad_with(true, false, false, true));
    EXPECT(o.start_accepted && !o.start_rejected);
    EXPECT(o.state == OperationState::Off);
    EXPECT(o.prepare_requested && !o.motor_power_enable && !o.output_permitted);
    EXPECT(o.epoch == 1);

    // Wrong epoch: still preparing, still unpowered.
    r.in.prepared_epoch = 0;
    o = r.send(pad_with(true, false, false, true));
    EXPECT(o.state == OperationState::Off && o.prepare_requested && !o.motor_power_enable);
    EXPECT(!o.start_accepted);              // held Options is not a second press

    r.in.prepared_epoch = 1;
    o = r.idle(1);
    EXPECT(o.state == OperationState::Starting);
    EXPECT(o.motor_power_enable && !o.prepare_requested && !o.output_permitted);
    EXPECT(!o.start_accepted);
}

void test_held_or_non_neutral_options_do_not_start()
{
    Rig r;
    r.bind(1);
    // Options already held at first sample: never arms.
    for (int i = 0; i < 5; ++i) {
        const OperationOutputs o = r.send(pad_with(true, false, false, true));
        EXPECT(!o.start_accepted && !o.start_rejected && o.state == OperationState::Off);
        EXPECT(!o.prepare_requested);
    }
    // Release while neutral arms; a fresh press starts.
    r.send(neutral_pad());
    OperationOutputs o = r.send(pad_with(true, false, false, true));
    EXPECT(o.start_accepted);

    // Non-neutral release does not arm; non-neutral press is silently ignored.
    Rig n;
    n.bind(1);
    n.send(pad_with(false, false, true, false));
    o = n.send(pad_with(true, false, true, false));
    EXPECT(!o.start_accepted && !o.start_rejected && o.state == OperationState::Off);
    // Armed (neutral + released), then press while non-neutral -> rejected.
    n.send(pad_with(false, false, false, true));
    o = n.send(pad_with(true, false, true, false));
    EXPECT(o.start_rejected && !o.start_accepted);
    EXPECT(o.state == OperationState::Off && !o.prepare_requested);
    // The rejected press is consumed: going neutral while held does not start.
    o = n.send(pad_with(true, false, false, true));
    EXPECT(!o.start_accepted && !o.start_rejected);
}

void test_start_timeouts()
{
    Rig r;
    r.bind(1);
    r.send(neutral_pad());
    OperationOutputs o = r.send(pad_with(true, false, false, true));
    EXPECT(o.start_accepted);
    // Keep input fresh while the drives never confirm the epoch.
    for (int i = 0; i < 199; ++i) o = r.send(neutral_pad());
    EXPECT(o.prepare_requested && o.state == OperationState::Off);
    o = r.send(neutral_pad());               // 4000 ms after acceptance
    EXPECT(o.state == OperationState::Off && !o.prepare_requested);
    EXPECT(o.reason == OperationReason::StartTimeout);

    // Starting without motors_ready also times out (power off).
    Rig s;
    s.bind(1);
    s.send(neutral_pad());
    o = s.send(pad_with(true, false, false, true));
    s.in.prepared_epoch = o.epoch;
    o = s.send(neutral_pad());
    EXPECT(o.state == OperationState::Starting);
    for (int i = 0; i < 198; ++i) o = s.send(neutral_pad());
    EXPECT(o.state == OperationState::Starting);
    o = s.send(neutral_pad());
    EXPECT(o.state == OperationState::Off && o.reason == OperationReason::StartTimeout);
    EXPECT(all_off(o));
}

void test_starting_ready_running()
{
    Rig r;
    r.bind(1);
    r.send(neutral_pad());
    OperationOutputs o = r.send(pad_with(true, false, false, true));
    r.in.prepared_epoch = o.epoch;
    o = r.send(neutral_pad());
    EXPECT(o.state == OperationState::Starting);

    // Wheels not ready: stays Starting even with neutral input.
    o = r.send(neutral_pad());
    EXPECT(o.state == OperationState::Starting);
    r.in.motors_ready = true;
    o = r.send(neutral_pad());               // readiness observed with this sample
    EXPECT(o.state == OperationState::Starting);
    o = r.idle();                            // no new sample: no promotion
    EXPECT(o.state == OperationState::Starting);
    o = r.send(pad_with(false, false, true, false)); // new but non-neutral
    EXPECT(o.state == OperationState::Starting);
    // Readiness drop resets the observation.
    r.in.motors_ready = false;
    o = r.send(neutral_pad());
    EXPECT(o.state == OperationState::Starting);
    r.in.motors_ready = true;
    o = r.send(neutral_pad());
    EXPECT(o.state == OperationState::Starting);
    o = r.send(pad_with(false, false, true, true));  // fresh neutral after readiness
    EXPECT(powered_hold(o));

    // Ready -> Running only with a new non-zero sample.
    o = r.idle();
    EXPECT(o.state == OperationState::Ready);
    o = r.send(pad_with(false, false, true, false));
    EXPECT(o.state == OperationState::Running);
    EXPECT(o.track_operator && o.output_permitted && o.motor_power_enable);
    EXPECT(!o.hold_steer_and_decelerate);
}

void test_ready_without_r1_requires_neutral_r1()
{
    Rig r;
    r.bind(1);
    r.send(neutral_pad());
    OperationOutputs o = r.send(pad_with(true, false, false, true));
    r.in.prepared_epoch = o.epoch;
    r.send(neutral_pad());
    r.in.motors_ready = true;
    r.send(neutral_pad());
    o = r.send(neutral_pad());               // Ready with R1 released
    EXPECT(o.state == OperationState::Ready);
    o = r.send(pad_with(false, false, true, false));  // R1 + stick together
    EXPECT(o.state == OperationState::Ready);
    o = r.send(pad_with(false, false, true, true));   // R1 confirmed at neutral
    EXPECT(o.state == OperationState::Ready);
    o = r.send(pad_with(false, false, true, false));
    EXPECT(o.state == OperationState::Running);
}

void test_neutral_and_r1_release_hold()
{
    Rig r;
    r.bind(1);
    r.to_running();
    OperationOutputs o = r.send(pad_with(false, false, true, true));
    EXPECT(powered_hold(o));                 // stick neutral: decelerate, hold steer
    o = r.send(pad_with(false, false, true, false));
    EXPECT(o.state == OperationState::Running);   // R1 still held

    o = r.send(pad_with(false, false, false, false)); // R1 released, stick deflected
    EXPECT(powered_hold(o));
    o = r.send(pad_with(false, false, true, false));  // R1 re-held while deflected
    EXPECT(powered_hold(o));
    o = r.send(pad_with(false, false, true, false));
    EXPECT(powered_hold(o));
    o = r.send(pad_with(false, false, true, true));   // neutral confirmation
    EXPECT(powered_hold(o));
    o = r.send(pad_with(false, false, true, false));
    EXPECT(o.state == OperationState::Running);
    // Power stays on through all of it.
    EXPECT(o.motor_power_enable && o.reason == OperationReason::None);
}

void test_circle_priority_and_stopping()
{
    Rig r;
    r.bind(1);
    r.to_running();
    const uint64_t epoch = r.c.step(r.now, r.in).epoch;
    // Circle and Options together: stop wins.
    OperationOutputs o = r.send(pad_with(true, true, true, false));
    EXPECT(o.state == OperationState::Stopping && o.reason == OperationReason::StopRequested);
    EXPECT(!o.start_accepted && o.epoch == epoch);
    EXPECT(o.motor_power_enable && o.output_permitted && o.hold_steer_and_decelerate);
    const uint32_t stop_at = r.now;

    // Not cancellable: release, re-press Options, go neutral, hold R1.
    o = r.send(pad_with(false, false, true, true));
    EXPECT(o.state == OperationState::Stopping && !o.start_accepted);
    o = r.send(pad_with(true, false, true, true));
    EXPECT(o.state == OperationState::Stopping && !o.start_accepted && !o.start_rejected);
    o = r.send(pad_with(false, false, true, false));
    EXPECT(o.state == OperationState::Stopping && !o.track_operator);
    // Repeated circle does not extend the deadline.
    while (r.now - stop_at < 980) {
        o = r.send(pad_with(false, true, false, true));
        EXPECT(o.state == OperationState::Stopping);
    }
    o = r.send(pad_with(false, true, false, true), 19);  // 999 ms
    EXPECT(r.now - stop_at == 999);
    EXPECT(o.state == OperationState::Stopping);
    o = r.send(neutral_pad(), 1);                         // 1000 ms
    EXPECT(o.state == OperationState::Off && o.reason == OperationReason::StopTimeout);
    EXPECT(all_off(o));

    // Off: fresh samples do not restart; a held Options is not a press.
    o = r.send(pad_with(true, false, false, true));
    EXPECT(!o.start_accepted && o.state == OperationState::Off);
    r.send(neutral_pad());
    o = r.send(pad_with(true, false, false, true));
    EXPECT(o.start_accepted && o.epoch == epoch + 1);
}

void test_stop_confirmed_and_circle_while_off()
{
    Rig r;
    r.bind(1);
    r.to_running();
    OperationOutputs o = r.send(pad_with(false, true, false, true));
    EXPECT(o.state == OperationState::Stopping);
    r.in.stop_confirmed = true;
    o = r.send(neutral_pad());
    EXPECT(o.state == OperationState::Off && o.reason == OperationReason::StopRequested);
    r.in.stop_confirmed = false;

    Rig off;
    off.bind(1);
    off.send(neutral_pad());
    o = off.send(pad_with(false, true, false, true));
    EXPECT(o.state == OperationState::Off && o.reason == OperationReason::StopRequested);
    EXPECT(all_off(o));
    // Circle with Options while armed: no start.
    off.send(neutral_pad());
    o = off.send(pad_with(true, true, false, true));
    EXPECT(!o.start_accepted && !o.start_rejected && o.state == OperationState::Off);
    EXPECT(o.reason == OperationReason::StopRequested && !o.prepare_requested);
    // A press arriving in a sample that is already expired is rejected,
    // unless circle is also held (stop intent is never reported as a start).
    {
        Rig e;
        e.bind(1);
        e.send(neutral_pad());
        Pad expired_press = pad_with(true, false, false, true);
        expired_press.connected = false;
        o = e.send(expired_press);
        EXPECT(o.start_rejected && !o.start_accepted && !o.input_fresh);
        Rig ec;
        ec.bind(1);
        ec.send(neutral_pad());
        expired_press.circle = true;
        o = ec.send(expired_press);
        EXPECT(!o.start_rejected && !o.start_accepted && o.state == OperationState::Off);
    }
    // Circle during preparation cancels it.
    off.send(neutral_pad());
    o = off.send(pad_with(true, false, false, true));
    EXPECT(o.start_accepted && o.prepare_requested);
    o = off.send(pad_with(false, true, false, true));
    EXPECT(o.state == OperationState::Off && !o.prepare_requested);
    off.in.prepared_epoch = o.epoch;          // late confirmation is ignored
    o = off.send(neutral_pad());
    EXPECT(o.state == OperationState::Off && !o.motor_power_enable);
}

void test_input_timeout_boundary()
{
    Rig r;
    r.bind(1);
    r.to_running();
    Pad p = pad_with(false, false, true, false);
    p.age_ms = 149;
    OperationOutputs o = r.send(p);
    EXPECT(o.input_fresh && o.state == OperationState::Running);
    o = r.idle(1);                            // 150 ms since capture
    EXPECT(!o.input_fresh);
    EXPECT(o.state == OperationState::Stopping && o.reason == OperationReason::InputLost);
    // Newer samples on the same token cannot revive it.
    o = r.send(pad_with(false, false, true, false), 1);
    EXPECT(!o.input_fresh && o.state == OperationState::Stopping);

    r.in.stop_confirmed=true;
    EXPECT(r.idle().state==OperationState::Off);
    EXPECT(!r.send(pad_with(true,false,false,true)).start_accepted);
    EXPECT(r.send(neutral_pad()).input_fresh);
    EXPECT(r.send(pad_with(true,false,false,true)).start_accepted);

    // Without new samples: 149 ms idle is fine, 150 ms expires.
    Rig q;
    q.bind(1);
    q.to_running();
    o = q.idle(149);
    EXPECT(o.input_fresh && o.state == OperationState::Running);
    o = q.idle(1);
    EXPECT(o.state == OperationState::Stopping && o.reason == OperationReason::InputLost);

    // Duplicate/old sequence does not extend the lifetime.
    Rig d;
    d.bind(1);
    d.to_running();
    const uint64_t last = d.seq;
    o = d.send_raw(pad_with(false, false, true, false), kSource, 1, last, 100);
    EXPECT(o.input_fresh);
    o = d.send_raw(pad_with(false, false, true, false), kSource, 1, last - 1, 49);
    EXPECT(o.input_fresh);
    o = d.idle(1);
    EXPECT(!o.input_fresh && o.state == OperationState::Stopping);

    // A sample already 150 ms old is never fresh.
    Rig a;
    a.bind(1);
    a.to_running();
    p.age_ms = 150;
    o = a.send(p, 1);
    EXPECT(!o.input_fresh && o.state == OperationState::Stopping);
    EXPECT(o.reason == OperationReason::InputLost);
}

void test_disconnect_and_source_mismatch()
{
    Rig r;
    r.bind(1);
    r.to_running();
    Pad gone = neutral_pad();
    gone.connected = false;
    OperationOutputs o = r.send(gone, 1);
    EXPECT(!o.input_fresh && o.state == OperationState::Stopping);
    EXPECT(o.reason == OperationReason::InputLost);

    // Wrong source_boot with the right token is ignored, then times out.
    Rig m;
    m.bind(1);
    m.to_running();
    const uint32_t last_good = m.now;
    for (uint64_t s = m.seq + 1; m.now - last_good < 140; ++s) {
        o = m.send_raw(pad_with(false, false, true, false), kOtherSource, 1, s);
        EXPECT(o.state == OperationState::Running && o.input_fresh);
    }
    o = m.send_raw(pad_with(false, false, true, false), kOtherSource, 1, 999, 150 - (m.now - last_good) - 1);
    EXPECT(m.now - last_good == 149 && o.state == OperationState::Running);
    o = m.send_raw(pad_with(false, false, true, false), kOtherSource, 1, 1000, 1);
    EXPECT(o.state == OperationState::Stopping && o.reason == OperationReason::InputLost);

    // Stale input while Off just reports not fresh (no reason change).
    Rig off;
    off.bind(1);
    off.send(neutral_pad());
    o = off.idle(150);
    EXPECT(!o.input_fresh && o.state == OperationState::Off && o.reason == OperationReason::None);
}

void test_bind_source_switch()
{
    Rig r;
    r.bind(1);
    r.to_running();
    EXPECT(r.bind(2, kOtherSource));         // new device / new token while moving
    OperationOutputs o = r.idle(1);
    EXPECT(o.state == OperationState::Stopping && o.reason == OperationReason::SourceChanged);
    // Old token is ignored.
    o = r.send_raw(pad_with(false, false, true, false), kSource, 1, 9999);
    EXPECT(!o.input_fresh);
    // New token: fresh, but motion is not resumed and stop is not cancelled.
    o = r.send(pad_with(false, false, true, false));
    EXPECT(o.input_fresh && o.state == OperationState::Stopping && !o.track_operator);
    r.in.stop_confirmed = true;
    o = r.send(pad_with(false, false, true, false));
    EXPECT(o.state == OperationState::Off && o.reason == OperationReason::SourceChanged);
    r.in.stop_confirmed = false;
    // Reconnection alone never restarts, even with Options held and neutral.
    for (int i = 0; i < 10; ++i) {
        o = r.send(pad_with(true, false, false, true));
        EXPECT(o.state == OperationState::Off && !o.start_accepted && !o.prepare_requested);
    }
    // Explicit release + fresh press is required.
    r.send(neutral_pad());
    o = r.send(pad_with(true, false, false, true));
    EXPECT(o.start_accepted);

    // Binding while Off never powers on and needs a fresh press too.
    Rig b;
    b.bind(1);
    b.send(neutral_pad());                   // armed under token 1
    EXPECT(b.bind(2));
    o = b.send(pad_with(true, false, false, true));
    EXPECT(!o.start_accepted && o.state == OperationState::Off && all_off(o));

    // Rebinding during preparation cancels it.
    Rig p;
    p.bind(1);
    p.send(neutral_pad());
    o = p.send(pad_with(true, false, false, true));
    EXPECT(o.prepare_requested);
    EXPECT(p.bind(2));
    o = p.idle(1);
    EXPECT(!o.prepare_requested && o.state == OperationState::Off);
    EXPECT(o.reason == OperationReason::SourceChanged);
}

void test_estop_and_faults()
{
    // Emergency stop is an immediate fault even while Off.
    Rig r;
    r.bind(1);
    r.send(neutral_pad());
    r.in.estop_ok = false;
    OperationOutputs o = r.send(neutral_pad());
    EXPECT(o.state == OperationState::Fault && o.reason == OperationReason::Estop && all_off(o));
    o = r.send(pad_with(true, false, false, true));
    EXPECT(o.state == OperationState::Fault && !o.start_accepted);
    // Recovery returns to Off; the recovery observation is not a start event.
    r.in.estop_ok = true;
    o = r.send(pad_with(false, false, false, true));
    EXPECT(o.state == OperationState::Off && !o.start_accepted);
    o = r.send(pad_with(true, false, false, true));
    EXPECT(!o.start_accepted);
    r.send(neutral_pad());
    o = r.send(pad_with(true, false, false, true));
    EXPECT(o.start_accepted);

    // Drive / sensor faults while Off: stay Off, start impossible.
    for (int which = 0; which < 2; ++which) {
        Rig f;
        f.bind(1);
        f.send(neutral_pad());               // armed
        if (which == 0) f.in.drives_ok = false; else f.in.odometry_ok = false;
        o = f.send(pad_with(true, false, false, true));
        EXPECT(o.state == OperationState::Off && !o.start_accepted && !o.start_rejected);
        EXPECT(all_off(o) && o.reason == OperationReason::None);
        f.send(neutral_pad());
        o = f.send(pad_with(true, false, false, true));
        EXPECT(o.state == OperationState::Off && !o.start_accepted);
        // Restored: the press held across recovery does not start.
        if (which == 0) f.in.drives_ok = true; else f.in.odometry_ok = true;
        o = f.send(pad_with(true, false, false, true));
        EXPECT(!o.start_accepted);
        f.send(neutral_pad());
        o = f.send(pad_with(true, false, false, true));
        EXPECT(o.start_accepted);
    }

    // Faults while energised: immediate Fault and power off.
    for (int which = 0; which < 4; ++which) {
        Rig f;
        f.bind(1);
        f.to_running();
        if (which == 0) f.in.drives_ok = false;
        else if (which == 1) f.in.odometry_ok = false;
        else if (which == 2) f.in.motors_ready = false;
        else f.in.estop_ok = false;
        o = f.send(pad_with(false, false, true, false));
        EXPECT(o.state == OperationState::Fault && all_off(o));
        const OperationReason expected = which == 1 ? OperationReason::SensorLost :
            which == 3 ? OperationReason::Estop : OperationReason::DriveLost;
        EXPECT(o.reason == expected);
    }

    // Fault during Stopping and during preparation.
    Rig s;
    s.bind(1);
    s.to_running();
    s.send(pad_with(false, true, false, true));
    s.in.odometry_ok = false;
    o = s.send(neutral_pad());
    EXPECT(o.state == OperationState::Fault && o.reason == OperationReason::SensorLost && all_off(o));

    Rig p;
    p.bind(1);
    p.send(neutral_pad());
    o = p.send(pad_with(true, false, false, true));
    EXPECT(o.prepare_requested);
    p.in.drives_ok = false;
    o = p.send(neutral_pad());
    EXPECT(o.state == OperationState::Fault && o.reason == OperationReason::DriveLost && all_off(o));
    p.in.drives_ok = true;
    p.in.prepared_epoch = o.epoch;
    o = p.send(neutral_pad());
    EXPECT(o.state == OperationState::Off && !o.motor_power_enable);

    // Configuration fault in Starting.
    Rig c;
    c.bind(1);
    c.send(neutral_pad());
    o = c.send(pad_with(true, false, false, true));
    c.in.prepared_epoch = o.epoch;
    o = c.send(neutral_pad());
    EXPECT(o.state == OperationState::Starting);
    c.in.other_fault = true;
    o = c.send(neutral_pad());
    EXPECT(o.state == OperationState::Fault && o.reason == OperationReason::Configuration);
}

void test_invalid_configuration_and_clock()
{
    Rig zero_boot(0);
    zero_boot.bind(1);
    OperationOutputs o = zero_boot.send(neutral_pad());
    EXPECT(o.state == OperationState::Fault && o.reason == OperationReason::Configuration);

    OperationConfig bad;
    bad.input_timeout_ms = 0;
    Rig b(kBoot, bad);
    o = b.idle();
    EXPECT(o.state == OperationState::Fault && o.reason == OperationReason::Configuration);

    Rig r;
    r.bind(1);
    r.to_running();
    o = r.idle(0x80000000u);
    EXPECT(o.state == OperationState::Fault && o.reason == OperationReason::ClockInvalid);
    EXPECT(all_off(o));
    o = r.idle();
    EXPECT(o.state == OperationState::Fault);   // latched
}

} // namespace

int main()
{
    test_bind_and_sequence_starts_at_one();
    test_two_stage_start();
    test_held_or_non_neutral_options_do_not_start();
    test_start_timeouts();
    test_starting_ready_running();
    test_ready_without_r1_requires_neutral_r1();
    test_neutral_and_r1_release_hold();
    test_circle_priority_and_stopping();
    test_stop_confirmed_and_circle_while_off();
    test_input_timeout_boundary();
    test_disconnect_and_source_mismatch();
    test_bind_source_switch();
    test_estop_and_faults();
    test_invalid_configuration_and_clock();
    if (failures) {
        fprintf(stderr, "%d of %d checks failed\n", failures, checks);
        return 1;
    }
    printf("operation_controller_test: %d checks passed\n", checks);
    return 0;
}
