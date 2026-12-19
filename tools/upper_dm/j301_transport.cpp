// Linux x86-64 DM SDK 1.1.0 transport for one J301 F405. No motor CAN IDs.
// Parent validates the library, header, adapter and enrollment before starting us.
#include <dmcan.h>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <dlfcn.h>
#include <sys/socket.h>

// SDK 1.1.0 sleeps 100 ms between notifications even when a complete reply has
// already arrived on USB. Limit *only* that wait in this isolated executable.
// The vendor files, USB event timeout, heartbeat and all controller deadlines stay intact.
extern "C" int nanosleep(const timespec *request, timespec *remaining) noexcept {
    const timespec notify_wait{0,500000};
    if (request && !request->tv_sec && request->tv_nsec==100000000) {
        Dl_info caller{};
        if (dladdr(__builtin_return_address(0),&caller) && caller.dli_sname &&
            !strcmp(caller.dli_sname,"_ZN11can_bus_box24notification_thread_funcEv"))
            request=&notify_wait;
    }
    const int rc=clock_nanosleep(CLOCK_MONOTONIC,0,request,remaining);
    if (!rc) return 0;
    errno=rc;
    return -1;
}

namespace {
int fd;
void signal_error(dmcan_device_handle*,usb_rx_frame_t*) {
    (void)send(fd,"!",1,MSG_NOSIGNAL|MSG_DONTWAIT);
}
void receive(dmcan_device_handle *dev,usb_rx_frame_t *f) {
    if (!f) return signal_error(dev,f);
    const auto &h=f->head;
    if (h.can_id!=0x6d5 || h.channel || h.esi || h.rtr || h.ext || h.dir ||
        h.canfd || h.brs || h.dlc!=8) return;
    if (send(fd,f->payload,8,MSG_NOSIGNAL|MSG_DONTWAIT)!=8) signal_error(dev,f);
}
bool allowed(const uint8_t *p,bool control) {
    if (memcmp(p+24,"RZ01UPD1",8)) return false;
    static const char *queries[]={"PING","STAT","DIAG","ZSTA","RSTA"};
    for (auto q:queries) if (!memcmp(p,q,4)) return !memcmp(p+8,"\0\0\0\0",4);
    if (!control) return false;
    static const char *commands[]={"ZPAR","RPAR","SPAR","ZENA","RENA","SENA","RZS0","RZS1","STOP"};
    for (auto q:commands) if (!memcmp(p,q,4)) return true;
    return false;
}
bool serve(dmcan_device_handle *dev,bool control) {
    char version[128]{};
    dmcan_device_get_version(dev,version,sizeof version);
    dmcan_channel_can_info_t cfg{};
    if (strcmp(version,"app v1.0.0.5") || !dmcan_device_get_channel_baudrate(dev,0,&cfg) ||
        cfg.channel || cfg.canfd || cfg.can_baudrate!=1000000 || !(fabsf(cfg.can_sp-.75f)<.001f)) return false;
    dmcan_device_hook_recv_callback(dev,receive);
    dmcan_device_hook_err_callback(dev,signal_error);
    if (!dmcan_device_enable_channel(dev,0)) return false;
    bool ok=send(fd,"READY",5,MSG_NOSIGNAL)==5;
    while (ok) {
        uint8_t message[44];
        const auto n=recv(fd,message,sizeof message,0);
        if (n==0) break;
        if (n<0 && errno==EINTR) continue;
        auto *p=message+8;
        if (n!=43 || !allowed(p,control)) {ok=false; break;}
        int64_t start;
        memcpy(&start,message,8);
        timespec t{};
        clock_gettime(CLOCK_MONOTONIC,&t);
        const int64_t age=t.tv_sec*1000000000LL+t.tv_nsec-start;
        if (age<0 || age>=10000000) {ok=false; break;}
        for (unsigned i=0;i<5;i++) {
            uint8_t frame[8]={uint8_t(0xe0+i)};
            memcpy(frame+1,p+7*i,7);
            if (!dmcan_device_send_can(dev,0,0x6b5,false,false,false,false,8,frame)) {
                ok=false;
                break;
            }
        }
    }
    return dmcan_device_disable_channel(dev,0) && ok;
}
}

int main(int argc,char **argv) {
    if (argc!=3 || (strcmp(argv[2],"observe") && strcmp(argv[2],"control"))) return 2;
    fd=atoi(argv[1]);
    if (fd<3) return 2;
    dmcan_context *ctx=nullptr;
    dmcan_device_handle *dev=nullptr;
    dmcan_context_create(&ctx);
    if (!ctx) return 3;
    bool ok=dmcan_find_devices(ctx)==1 && dmcan_device_get(ctx,&dev,0) && dev && dmcan_device_open(dev);
    if (ok) ok=serve(dev,!strcmp(argv[2],"control"));
    dmcan_context_destroy(ctx);
    return ok ? 0 : 4;
}
