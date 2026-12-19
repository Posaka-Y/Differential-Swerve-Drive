#include "dmcan.h"
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <thread>

using namespace std::chrono_literals;
static std::atomic<bool> in_heartbeat{false};
static const char *scenario=std::getenv("J301_TEST");

// The helper interposes this symbol in exactly the same way as the SDK's
// libusb dependency. Emit only the fragment numbers actually submitted.
struct libusb_device_handle;
extern "C" int libusb_bulk_transfer(libusb_device_handle*,unsigned char ep,
                                    unsigned char *data,int len,int *written,unsigned) {
    if (written) *written=len;
    if (ep==1 && data) {
        in_heartbeat=true;
        std::this_thread::sleep_for(!strcmp(scenario,"stalled") ? 25ms : 1ms);
        in_heartbeat=false;
    }
    if (ep==3) {
        if (in_heartbeat) std::putchar('!');
        std::putchar(data[0]);
        if (written && !strcmp(scenario,"short")) --*written;
    }
    return 0;
}

bool dmcan_device_enable_channel(dmcan_device_handle*,int) {
    if (strcmp(scenario,"no_heartbeat"))
        libusb_bulk_transfer(nullptr,1,nullptr,24,nullptr,1000);
    return true;
}

bool dmcan_device_send_can(dmcan_device_handle*,int,int,bool,bool,bool,bool,int,uint8_t *frame) {
    if (frame[0]==0xe0 && (!strcmp(scenario,"overlap") || !strcmp(scenario,"stalled"))) {
        std::atomic<bool> finished{false};
        std::thread heartbeat([&] {
            unsigned char data[24]{};
            libusb_bulk_transfer(nullptr,1,data,sizeof data,nullptr,1000);
            finished=true;
        });
        while (!in_heartbeat && !finished) std::this_thread::yield();
        libusb_bulk_transfer(nullptr,3,frame,8,nullptr,500);
        heartbeat.join();
    } else {
        libusb_bulk_transfer(nullptr,3,frame,8,nullptr,500);
    }
    // Reproduce an SDK that reports submission success even after a short write.
    return true;
}
