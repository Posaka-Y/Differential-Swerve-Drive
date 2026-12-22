# 中央基板 コネクタ配線表（2026-10-22）

現行PCBのパッドネットに照合した番号表。表面から見た左右順ではなく、端子のピン番号で照合する。GH/XHの相手側ハウジングも端子番号で確認する。

- J101は5V専用。24Vを接続しない。1=GND、2=+5V。古いRev.1入力参考表の逆番号を使用しない。
- ロジック信号は3.3V。JP505でGPIO給電を5VにしてもTeensy信号端子は5V耐性にならない。
- UART TX/RXはMCU側。相手機器とはTX→RX、RX←TX。
- CAN1/2/3は各120Ω固定終端。配線の反対端も120Ω、途中ノードは無終端。
- Teensy本体のVUSB–VINリンクを切り、J102へVUSBをジャンパ線で接続する。

| コネクタ | ピン | 表示 | 実ネット |
|---|---:|---|---|
| J101 | 1 | GND | `GND_CTRL` |
| J101 | 2 | +5V | `/5V input {slash} eFuse {slash} USB diode OR (1)/+5V_RAW` |
| J403 | 1 | +24V | `/E-stop monitoring, central coil driver/+24V_CTRL_IN` |
| J403 | 2 | RETURN | `/E-stop monitoring, central coil driver/GND_24V_RETURN` |
| J402 | 1 | + | `/E-stop monitoring, central coil driver/ESTOP_LOOP_RETURN` |
| J402 | 2 | SWITCHED - | `/E-stop monitoring, central coil driver/COIL_NEG` |
| J401 | 1 | OUT | `/E-stop monitoring, central coil driver/ESTOP_LOOP_OUT` |
| J401 | 2 | RETURN | `/E-stop monitoring, central coil driver/ESTOP_LOOP_RETURN` |
| J401 | 3 | LED+24V | `/E-stop monitoring, central coil driver/ESTOP_LED_24V` |
| J401 | 4 | LED GND | `/E-stop monitoring, central coil driver/GND_CTRL_LED` |
| J201 | 1 | 5V | `/5V input {slash} eFuse {slash} USB diode OR (1)/+5V_UNIT1` |
| J201 | 2 | GND | `GND_CTRL` |
| J202 | 1 | 5V | `/5V input {slash} eFuse {slash} USB diode OR (1)/+5V_UNIT2` |
| J202 | 2 | GND | `GND_CTRL` |
| J203 | 1 | 5V | `/5V input {slash} eFuse {slash} USB diode OR (1)/+5V_UNIT3` |
| J203 | 2 | GND | `GND_CTRL` |
| J204 | 1 | 5V | `/5V input {slash} eFuse {slash} USB diode OR (1)/+5V_ODOM` |
| J204 | 2 | GND | `GND_CTRL` |
| J313 | 1 | H | `Net-(D312-IO_1)` |
| J313 | 2 | L | `Net-(D312-IO_2)` |
| J313 | 3 | GND | `GND_CTRL` |
| J311 | 1 | H | `Net-(D311-IO_1)` |
| J311 | 2 | L | `Net-(D311-IO_2)` |
| J311 | 3 | GND | `GND_CTRL` |
| J315 | 1 | H | `Net-(D313-IO_1)` |
| J315 | 2 | L | `Net-(D313-IO_2)` |
| J315 | 3 | GND | `GND_CTRL` |
| J501 | 1 | G | `GND_CTRL` |
| J501 | 2 | SDA | `/Matek battery monitor {slash} expansion I{slash}O (1)/I2C0_SDA_EXT` |
| J501 | 3 | SCL | `/Matek battery monitor {slash} expansion I{slash}O (1)/I2C0_SCL_EXT` |
| J501 | 4 | 5V | `/+5V_SYS` |
| J502 | 1 | 3V3 | `/+3V3_TEENSY` |
| J502 | 2 | G | `GND_CTRL` |
| J502 | 3 | SDA | `/Matek battery monitor {slash} expansion I{slash}O (1)/I2C0_SDA_EXT` |
| J502 | 4 | SCL | `/Matek battery monitor {slash} expansion I{slash}O (1)/I2C0_SCL_EXT` |
| J503 | 1 | 3V3 | `/+3V3_TEENSY` |
| J503 | 2 | G | `GND_CTRL` |
| J503 | 3 | SDA | `/Matek battery monitor {slash} expansion I{slash}O (1)/I2C1_SDA_EXT` |
| J503 | 4 | SCL | `/Matek battery monitor {slash} expansion I{slash}O (1)/I2C1_SCL_EXT` |
| J504 | 1 | G | `GND_CTRL` |
| J504 | 2 | TX | `/Matek battery monitor {slash} expansion I{slash}O (1)/UART7_TX_EXT` |
| J504 | 3 | RX | `/Matek battery monitor {slash} expansion I{slash}O (1)/UART7_RX_EXT` |
| J505 | 1 | G | `GND_CTRL` |
| J505 | 2 | TX | `/Matek battery monitor {slash} expansion I{slash}O (1)/UART8_TX_EXT` |
| J505 | 3 | RX | `/Matek battery monitor {slash} expansion I{slash}O (1)/UART8_RX_EXT` |
| J506 | 1 | 3V3 | `/+3V3_TEENSY` |
| J506 | 2 | G | `GND_CTRL` |
| J506 | 3 | SCK | `/Matek battery monitor {slash} expansion I{slash}O (1)/SPI_SCK_EXT` |
| J506 | 4 | MOSI | `/Matek battery monitor {slash} expansion I{slash}O (1)/SPI_MOSI_EXT` |
| J506 | 5 | MISO | `/Matek battery monitor {slash} expansion I{slash}O (1)/SPI_MISO_EXT` |
| J506 | 6 | CS0_N | `/Matek battery monitor {slash} expansion I{slash}O (1)/SPI_CS0_N_EXT` |
| J506 | 7 | CS1_N | `/Matek battery monitor {slash} expansion I{slash}O (1)/SPI_CS1_N_EXT` |
| J507 | 1 | VIO | `/Matek battery monitor {slash} expansion I{slash}O (1)/VCC_GPIO_EXT` |
| J507 | 2 | G | `GND_CTRL` |
| J507 | 3 | IO20 | `/Matek battery monitor {slash} expansion I{slash}O (1)/IO20_A6_EXT` |
| J507 | 4 | IO21 | `/Matek battery monitor {slash} expansion I{slash}O (1)/IO21_A7_EXT` |
| J508 | 1 | VIO | `/Matek battery monitor {slash} expansion I{slash}O (1)/VCC_GPIO_EXT` |
| J508 | 2 | G | `GND_CTRL` |
| J508 | 3 | IO24 | `/Matek battery monitor {slash} expansion I{slash}O (1)/IO24_A10_EXT` |
| J508 | 4 | IO25 | `/Matek battery monitor {slash} expansion I{slash}O (1)/IO25_A11_EXT` |
| J509 | 1 | VIO | `/Matek battery monitor {slash} expansion I{slash}O (1)/VCC_GPIO_EXT` |
| J509 | 2 | G | `GND_CTRL` |
| J509 | 3 | IO26 | `/Matek battery monitor {slash} expansion I{slash}O (1)/IO26_A12_EXT` |
| J509 | 4 | IO27 | `/Matek battery monitor {slash} expansion I{slash}O (1)/IO27_A13_EXT` |
| J510 | 1 | VIO | `/Matek battery monitor {slash} expansion I{slash}O (1)/VCC_GPIO_EXT` |
| J510 | 2 | G | `GND_CTRL` |
| J510 | 3 | IO40 | `/Matek battery monitor {slash} expansion I{slash}O (1)/IO40_A16_EXT` |
| J510 | 4 | IO41 | `/Matek battery monitor {slash} expansion I{slash}O (1)/IO41_A17_EXT` |
| JP505 | 1 | 3V3 | `/+3V3_TEENSY` |
| JP505 | 2 | VIO | `/Matek battery monitor {slash} expansion I{slash}O (1)/VCC_GPIO_EXT` |
| JP505 | 3 | 5V | `/+5V_EXP` |

J102は単一はんだ付け穴、信号はTEENSY_VUSB。JP501/502はI2C0、JP503/504はI2C1のSDA/SCLプルアップ（短絡で有効）。

QRはリポジトリのルートを指す: https://github.com/Posaka-Y/Differential-Swerve-Drive 。この配線表はローカル作業内容のため、リモートへの反映と閲覧権限は別途確認する。

発注前の残件は [中央基板 発注前レビュー](CENTRAL_PREORDER_REVIEW_2026-10-22.md) を参照。
