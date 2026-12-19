// Minimal test double for the J301 helper. No USB or CAN hardware access.
#pragma once
#include <cstdint>
#include <cstring>

struct dmcan_context {};
struct dmcan_device_handle {};
struct usb_rx_frame_t {
    struct { unsigned can_id,channel,esi,rtr,ext,dir,canfd,brs,dlc; } head;
    uint8_t payload[8];
};
struct dmcan_channel_can_info_t {
    unsigned channel=0;
    bool canfd=false;
    unsigned can_baudrate=1000000;
    float can_sp=.75f;
};
using Callback=void (*)(dmcan_device_handle*,usb_rx_frame_t*);
inline void dmcan_context_create(dmcan_context **p) { static dmcan_context ctx; *p=&ctx; }
inline void dmcan_context_destroy(dmcan_context*) {}
inline int dmcan_find_devices(dmcan_context*) { return 1; }
inline bool dmcan_device_get(dmcan_context*,dmcan_device_handle **p,int) {
    static dmcan_device_handle dev;
    *p=&dev;
    return true;
}
inline bool dmcan_device_open(dmcan_device_handle*) { return true; }
inline void dmcan_device_get_version(dmcan_device_handle*,char *dst,size_t) {
    std::strcpy(dst,"app v1.0.0.5");
}
inline bool dmcan_device_get_channel_baudrate(dmcan_device_handle*,int,dmcan_channel_can_info_t*) {
    return true;
}
inline void dmcan_device_hook_recv_callback(dmcan_device_handle*,Callback) {}
inline void dmcan_device_hook_err_callback(dmcan_device_handle*,Callback) {}
inline bool dmcan_device_disable_channel(dmcan_device_handle*,int) { return true; }
bool dmcan_device_enable_channel(dmcan_device_handle*,int);
bool dmcan_device_send_can(dmcan_device_handle*,int,int,bool,bool,bool,bool,int,uint8_t*);
