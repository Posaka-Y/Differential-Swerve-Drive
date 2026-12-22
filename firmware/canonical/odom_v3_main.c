#include "odom_v3_app.h"
#include "platform/odom_f405.h"
#ifdef DSD_ODOM_CAN_APP
#include "platform/can_application.h"
#include "protocol/upd1.h"
#include "sensor_codec.h"

static uint16_t wire_counter(unsigned index)
{
    const uint32_t count=odom_diag[index];
    return count>UINT16_MAX ? UINT16_MAX : (uint16_t)count;
}
#endif

int main(void)
{
    static odom_app_t app;
    odom_hw_init_compact();
#ifdef DSD_ODOM_CAN_APP
    const uint64_t boot=odom_hw_boot();
    const bool imu=odom_hw_imu_init();
    const unsigned selftest=odom_selftest() | odom_gyro_selftest() | odom_quality_selftest() |
                            sensor_codec_selftest() | !imu;
    upd1_rx_t packet={0};
    uint64_t ident_at=0, boot_at=0, fault_at=0;
#else
    if (!odom_hw_imu_init()) for (;;) {}
#endif
    while (odom_hw_time()<100000) {}
    uint64_t next = odom_hw_time();
    odom_app_init(&app,(odom_io_t){odom_hw_counts,odom_hw_imu_read,odom_hw_tx},next);
    for (;;) {
        uint64_t now = odom_hw_time();
        odom_hw_tx_poll(now);
#ifdef DSD_ODOM_CAN_APP
        uint16_t id;
        uint8_t data[8];
        if (odom_hw_rx(&id,data) && id==UPD1_ODOM_REQUEST &&
            upd1_fragment(&packet,data,now) && upd1_boot(packet.bytes,DSD_APP_UID))
            can_app_reset();
#endif
        if (now < next+1000) continue;
        next = now-next>=2000 ? now : next+1000;
#ifdef DSD_ODOM_CAN_APP
        /* Keep identification and the return path to the loader even on IMU failure.
         * Use idle slots, never compete with the four compact telemetry frames. */
        unsigned slot=app.ticks%10;
        if ((selftest || slot==1) && now-ident_at>=250000) {
            sensor_put32(data,dsd_app_build_tag);
            data[4]=3; data[5]=UPD1_ODOM_CONFIG; data[6]=odom_diag[14]; data[7]=selftest!=0;
            if (odom_hw_tx(UPD1_ODOM_IDENT,data)) ident_at=now;
        } else if ((selftest || slot==3) && now-boot_at>=250000) {
            sensor_put64(data,boot);
            if (odom_hw_tx(UPD1_ODOM_BOOT,data)) boot_at=now;
        } else if (!selftest && slot==4 && (!fault_at || now-fault_at>=250000)) {
            can1_payload_t diag;
            if (odom_hw_first_drop(&diag.tx_fault) &&
                can1_encode(CAN1_ODOM_TX_FAULT,&diag,data) &&
                odom_hw_tx(CAN1_ODOM_TX_FAULT,data)) fault_at=now;
        } else if (!selftest && app.ticks%250==5) {
            can1_payload_t diag={.tx_diag={
                wire_counter(ODOM_TX_ALST), wire_counter(ODOM_TX_TERR),
                wire_counter(ODOM_TX_RETRY), wire_counter(ODOM_TX_DROP)}};
            if (can1_encode(CAN1_ODOM_TX_DIAG,&diag,data))
                odom_hw_tx(CAN1_ODOM_TX_DIAG,data);
        }
        if (selftest) continue;
#endif
        odom_tick(&app,now);
    }
}
