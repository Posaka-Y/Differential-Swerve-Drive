#ifndef ODOM_F405_H
#define ODOM_F405_H
#include <stdint.h>
extern volatile uint32_t odom_diag[48];
void odom_hw_init(void);
uint64_t odom_hw_time(void);
void odom_hw_counts(uint16_t counts[3]);
int odom_hw_rx(uint16_t *id,uint8_t d[8]);
int odom_hw_tx(uint16_t id,const uint8_t d[8]);
#ifdef DSD_ODOM_CAN_APP
/* Indices in odom_diag for the four Compact telemetry IDs only. */
enum { ODOM_TX_ALST=40, ODOM_TX_TERR, ODOM_TX_RETRY, ODOM_TX_DROP };
void odom_hw_tx_poll(uint64_t now_us);
#endif
uint64_t odom_hw_boot(void);
int odom_hw_imu_init(void);
int odom_hw_imu_read(int16_t values[7]);
#endif
