// TinyUSB device configuration for central_v3_g474 (USB CDC, host-bin/3).
// Same settings as the deployed Central V2 monitor (TinyUSB 86ad6e56).
#pragma once

#define CFG_TUSB_MCU OPT_MCU_STM32G4
#define CFG_TUSB_OS OPT_OS_NONE
#define CFG_TUD_ENABLED 1
#define CFG_TUD_MAX_SPEED OPT_MODE_FULL_SPEED
#define CFG_TUD_ENDPOINT0_SIZE 64
#define CFG_TUD_CDC 1
#define CFG_TUD_CDC_RX_BUFSIZE 512
#define CFG_TUD_CDC_TX_BUFSIZE 2048
#define CFG_TUD_CDC_EP_BUFSIZE 64
