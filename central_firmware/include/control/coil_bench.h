#pragma once
#include <stdint.h>

// Coil-only bench. One attempt per boot, never a production ARM controller.
class CoilBench {
public:
    explicit CoilBench(uint32_t timeout_ms=300, uint32_t max_on_ms=10000) : heartbeatTimeout(timeout_ms), maxOnTime(max_on_ms) {}
    bool active = false, used = false;
    uint8_t reason = 0; // 1 loop open,2 link,3 max time,4 fault,5 host stop
    void heartbeat(uint32_t now) { heartbeatSeen = true; lastHeartbeat = now; }
    bool update(uint32_t now, bool loopOk, bool usb, bool powerOk, bool arm, bool stop) {
        if (!loopOk) stable = false;
        else if (!stable) { stable = true; stableSince = now; }
        bool link = usb && heartbeatSeen && now - lastHeartbeat < heartbeatTimeout;
        if (active) {
            if (!loopOk) { active = false; reason = 1; }
            else if (!link) { active = false; reason = 2; }
            else if (!powerOk) { active = false; reason = 4; }
            else if (stop) { active = false; reason = 5; }
            else if (now - started >= maxOnTime) { active = false; reason = 3; }
        }
        if (arm && !used) {
            used = true; // rejected requests are consumed, never queued
            if (!stop && loopOk && stable && now - stableSince >= 100 && link && powerOk) {
                active = true; started = now; reason = 0;
            }
        }
        return active;
    }
private:
    bool heartbeatSeen = false, stable = false;
    uint32_t lastHeartbeat = 0, stableSince = 0, started = 0;
    uint32_t heartbeatTimeout, maxOnTime;
};
