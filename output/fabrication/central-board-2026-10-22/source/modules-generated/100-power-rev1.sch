EESchema Schematic File Version 4
LIBS:power
LIBS:device
LIBS:Connector_Generic
EELAYER 29 0
EELAYER END
$Descr A3 16535 11693
encoding utf-8
Sheet 1 1
Title "100 Power Input and 5V Distribution - external 5V in, TPS259470 eFuse"
Date "2026-09-14"
Rev "A - HUMAN REVIEW DRAFT"
Comp "Differential Swerve"
Comment1 "Pin-explicit generic symbols; replace with real library parts before PCB layout"
Comment2 "Source of truth: docs/electrical/CENTRAL_BOARD_REQUIREMENTS.md"
$EndDescr
Text Notes 600 700 0    80   ~ 12
100 POWER (5V IN FROM EXTERNAL SD-25B-5 BUCK)
$Comp
L Connector_Generic:Conn_01x02 J101
U 1 1 9001
P 900 1100
F 0 "J101" H 800 1320 50  0000 C CNN
F 1 "XT30PW-M 5V INPUT" H 800 1230 50  0000 C CNN
F 2 "Connector_AMASS:AMASS_XT30PW-M_1x02_P5.00mm_Horizontal" H 900 1100 50  0001 C CNN
	1    900 1100
	-1 0 0 1
$EndComp
Wire Wire Line
	1100 1100 1400 1100
Text Label 1400 1100 0    40   ~ 0
+5V_RAW
Wire Wire Line
	1100 1200 1400 1200
Text Label 1400 1200 0    40   ~ 0
GND_CTRL
$Comp
L Device:Fuse F101
U 1 1 9002
P 1700 1100
F 0 "F101" H 1600 1320 50  0000 C CNN
F 1 "5A FUSE TBD" H 1600 1230 50  0000 C CNN
F 2 "" H 1700 1100 50  0001 C CNN
	1    1700 1100
	0 -1 -1 0
$EndComp
Wire Wire Line
	1600 1100 1350 1100
Text Label 1350 1100 0    40   ~ 0
+5V_RAW
Wire Wire Line
	1800 1100 2050 1100
Text Label 2050 1100 0    40   ~ 0
+5V_FUSED_IN
$Comp
L Device:D_TVS D101
U 1 1 9003
P 1700 1400
F 0 "D101" H 1600 1620 50  0000 C CNN
F 1 "SMBJ5.0A" H 1600 1530 50  0000 C CNN
F 2 "" H 1700 1400 50  0001 C CNN
	1    1700 1400
	0 -1 -1 0
$EndComp
Wire Wire Line
	1600 1400 1350 1400
Text Label 1350 1400 0    40   ~ 0
+5V_FUSED_IN
Wire Wire Line
	1800 1400 2050 1400
Text Label 2050 1400 0    40   ~ 0
GND_CTRL
$Comp
L Connector_Generic:Conn_01x10 U101
U 1 1 9004
P 2350 1000
F 0 "U101" H 2250 1220 50  0000 C CNN
F 1 "TPS259470LRPWR" H 2250 1130 50  0000 C CNN
F 2 "Package_DFN_QFN:WQFN-10-1EP_2x2mm_P0.5mm_EP0.75x1.6mm" H 2350 1000 50  0001 C CNN
	1    2350 1000
	-1 0 0 1
$EndComp
Wire Wire Line
	2550 1000 3100 1000
Text Label 3100 1000 0    40   ~ 0
EN_UVLO
Wire Wire Line
	2550 1100 3100 1100
Text Label 3100 1100 0    40   ~ 0
OVLO
Wire Wire Line
	2550 1200 3100 1200
Text Label 3100 1200 0    40   ~ 0
AUXOFF
Wire Wire Line
	2550 1300 3100 1300
Text Label 3100 1300 0    40   ~ 0
PWR_5V_FAULT_N
Wire Wire Line
	2550 1400 3100 1400
Text Label 3100 1400 0    40   ~ 0
+5V_FUSED_IN
Wire Wire Line
	2550 1500 3100 1500
Text Label 3100 1500 0    40   ~ 0
+5V_PROT
Wire Wire Line
	2550 1600 3100 1600
Text Label 3100 1600 0    40   ~ 0
DVDT
Wire Wire Line
	2550 1700 3100 1700
Text Label 3100 1700 0    40   ~ 0
GND_CTRL
Wire Wire Line
	2550 1800 3100 1800
Text Label 3100 1800 0    40   ~ 0
ILM
Wire Wire Line
	2550 1900 3100 1900
Text Label 3100 1900 0    40   ~ 0
ITIMER
$Comp
L Device:R R101
U 1 1 9005
P 3300 1050
F 0 "R101" H 3200 1270 50  0000 C CNN
F 1 "221k 1%" H 3200 1180 50  0000 C CNN
F 2 "" H 3300 1050 50  0001 C CNN
	1    3300 1050
	0 -1 -1 0
$EndComp
Wire Wire Line
	3200 1050 2950 1050
Text Label 2950 1050 0    40   ~ 0
+5V_FUSED_IN
Wire Wire Line
	3400 1050 3650 1050
Text Label 3650 1050 0    40   ~ 0
OVLO
$Comp
L Device:R R102
U 1 1 9006
P 3300 1250
F 0 "R102" H 3200 1470 50  0000 C CNN
F 1 "732k 1%" H 3200 1380 50  0000 C CNN
F 2 "" H 3300 1250 50  0001 C CNN
	1    3300 1250
	0 -1 -1 0
$EndComp
Wire Wire Line
	3200 1250 2950 1250
Text Label 2950 1250 0    40   ~ 0
OVLO
Wire Wire Line
	3400 1250 3650 1250
Text Label 3650 1250 0    40   ~ 0
EN_UVLO
$Comp
L Device:R R103
U 1 1 9007
P 3300 1450
F 0 "R103" H 3200 1670 50  0000 C CNN
F 1 "51.1k 1%" H 3200 1580 50  0000 C CNN
F 2 "" H 3300 1450 50  0001 C CNN
	1    3300 1450
	0 -1 -1 0
$EndComp
Wire Wire Line
	3200 1450 2950 1450
Text Label 2950 1450 0    40   ~ 0
EN_UVLO
Wire Wire Line
	3400 1450 3650 1450
Text Label 3650 1450 0    40   ~ 0
GND_CTRL
$Comp
L Device:R R104
U 1 1 9008
P 3300 1650
F 0 "R104" H 3200 1870 50  0000 C CNN
F 1 "750R (ILIM)" H 3200 1780 50  0000 C CNN
F 2 "" H 3300 1650 50  0001 C CNN
	1    3300 1650
	0 -1 -1 0
$EndComp
Wire Wire Line
	3200 1650 2950 1650
Text Label 2950 1650 0    40   ~ 0
ILM
Wire Wire Line
	3400 1650 3650 1650
Text Label 3650 1650 0    40   ~ 0
GND_CTRL
$Comp
L Device:C C101
U 1 1 9009
P 3300 1850
F 0 "C101" H 3200 2070 50  0000 C CNN
F 1 "DVDT TBD" H 3200 1980 50  0000 C CNN
F 2 "" H 3300 1850 50  0001 C CNN
	1    3300 1850
	0 -1 -1 0
$EndComp
Wire Wire Line
	3200 1850 2950 1850
Text Label 2950 1850 0    40   ~ 0
DVDT
Wire Wire Line
	3400 1850 3650 1850
Text Label 3650 1850 0    40   ~ 0
GND_CTRL
$Comp
L Device:C C102
U 1 1 900A
P 3300 2050
F 0 "C102" H 3200 2270 50  0000 C CNN
F 1 "ITIMER TBD" H 3200 2180 50  0000 C CNN
F 2 "" H 3300 2050 50  0001 C CNN
	1    3300 2050
	0 -1 -1 0
$EndComp
Wire Wire Line
	3200 2050 2950 2050
Text Label 2950 2050 0    40   ~ 0
ITIMER
Wire Wire Line
	3400 2050 3650 2050
Text Label 3650 2050 0    40   ~ 0
GND_CTRL
$Comp
L Device:R R105
U 1 1 900B
P 3300 2250
F 0 "R105" H 3200 2470 50  0000 C CNN
F 1 "10k" H 3200 2380 50  0000 C CNN
F 2 "" H 3300 2250 50  0001 C CNN
	1    3300 2250
	0 -1 -1 0
$EndComp
Wire Wire Line
	3200 2250 2950 2250
Text Label 2950 2250 0    40   ~ 0
PWR_5V_FAULT_N
Wire Wire Line
	3400 2250 3650 2250
Text Label 3650 2250 0    40   ~ 0
+3V3_TEENSY
Text Notes 600 3100 0    80   ~ 12
5V DISTRIBUTION
$Comp
L Connector_Generic:Conn_01x02 J111
U 1 1 900C
P 850 3550
F 0 "J111" H 750 3770 50  0000 C CNN
F 1 "UNIT1 5V OUT GH2" H 750 3680 50  0000 C CNN
F 2 "Connector_JST:JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal" H 850 3550 50  0001 C CNN
	1    850 3550
	-1 0 0 1
$EndComp
Wire Wire Line
	1050 3550 1350 3550
Text Label 1350 3550 0    40   ~ 0
+5V_UNIT1
Wire Wire Line
	1050 3650 1350 3650
Text Label 1350 3650 0    40   ~ 0
GND_CTRL
$Comp
L Device:Polyfuse F111
U 1 1 900D
P 1750 3550
F 0 "F111" H 1650 3770 50  0000 C CNN
F 1 "1206L050/15YR" H 1650 3680 50  0000 C CNN
F 2 "" H 1750 3550 50  0001 C CNN
	1    1750 3550
	0 -1 -1 0
$EndComp
Wire Wire Line
	1650 3550 1400 3550
Text Label 1400 3550 0    40   ~ 0
+5V_PROT
Wire Wire Line
	1850 3550 2100 3550
Text Label 2100 3550 0    40   ~ 0
+5V_UNIT1
$Comp
L Connector_Generic:Conn_01x02 J112
U 1 1 900E
P 850 3900
F 0 "J112" H 750 4120 50  0000 C CNN
F 1 "UNIT2 5V OUT GH2" H 750 4030 50  0000 C CNN
F 2 "Connector_JST:JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal" H 850 3900 50  0001 C CNN
	1    850 3900
	-1 0 0 1
$EndComp
Wire Wire Line
	1050 3900 1350 3900
Text Label 1350 3900 0    40   ~ 0
+5V_UNIT2
Wire Wire Line
	1050 4000 1350 4000
Text Label 1350 4000 0    40   ~ 0
GND_CTRL
$Comp
L Device:Polyfuse F112
U 1 1 900F
P 1750 3900
F 0 "F112" H 1650 4120 50  0000 C CNN
F 1 "1206L050/15YR" H 1650 4030 50  0000 C CNN
F 2 "" H 1750 3900 50  0001 C CNN
	1    1750 3900
	0 -1 -1 0
$EndComp
Wire Wire Line
	1650 3900 1400 3900
Text Label 1400 3900 0    40   ~ 0
+5V_PROT
Wire Wire Line
	1850 3900 2100 3900
Text Label 2100 3900 0    40   ~ 0
+5V_UNIT2
$Comp
L Connector_Generic:Conn_01x02 J113
U 1 1 9010
P 850 4250
F 0 "J113" H 750 4470 50  0000 C CNN
F 1 "UNIT3 5V OUT GH2" H 750 4380 50  0000 C CNN
F 2 "Connector_JST:JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal" H 850 4250 50  0001 C CNN
	1    850 4250
	-1 0 0 1
$EndComp
Wire Wire Line
	1050 4250 1350 4250
Text Label 1350 4250 0    40   ~ 0
+5V_UNIT3
Wire Wire Line
	1050 4350 1350 4350
Text Label 1350 4350 0    40   ~ 0
GND_CTRL
$Comp
L Device:Polyfuse F113
U 1 1 9011
P 1750 4250
F 0 "F113" H 1650 4470 50  0000 C CNN
F 1 "1206L050/15YR" H 1650 4380 50  0000 C CNN
F 2 "" H 1750 4250 50  0001 C CNN
	1    1750 4250
	0 -1 -1 0
$EndComp
Wire Wire Line
	1650 4250 1400 4250
Text Label 1400 4250 0    40   ~ 0
+5V_PROT
Wire Wire Line
	1850 4250 2100 4250
Text Label 2100 4250 0    40   ~ 0
+5V_UNIT3
$Comp
L Connector_Generic:Conn_01x02 J114
U 1 1 9012
P 850 4600
F 0 "J114" H 750 4820 50  0000 C CNN
F 1 "ODOM 5V OUT GH2" H 750 4730 50  0000 C CNN
F 2 "Connector_JST:JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal" H 850 4600 50  0001 C CNN
	1    850 4600
	-1 0 0 1
$EndComp
Wire Wire Line
	1050 4600 1350 4600
Text Label 1350 4600 0    40   ~ 0
+5V_ODOM
Wire Wire Line
	1050 4700 1350 4700
Text Label 1350 4700 0    40   ~ 0
GND_CTRL
$Comp
L Device:Polyfuse F114
U 1 1 9013
P 1750 4600
F 0 "F114" H 1650 4820 50  0000 C CNN
F 1 "1206L050/15YR" H 1650 4730 50  0000 C CNN
F 2 "" H 1750 4600 50  0001 C CNN
	1    1750 4600
	0 -1 -1 0
$EndComp
Wire Wire Line
	1650 4600 1400 4600
Text Label 1400 4600 0    40   ~ 0
+5V_PROT
Wire Wire Line
	1850 4600 2100 4600
Text Label 2100 4600 0    40   ~ 0
+5V_ODOM
$Comp
L Device:Polyfuse F115
U 1 1 9014
P 3100 3550
F 0 "F115" H 3000 3770 50  0000 C CNN
F 1 "1206L075/16YR" H 3000 3680 50  0000 C CNN
F 2 "" H 3100 3550 50  0001 C CNN
	1    3100 3550
	0 -1 -1 0
$EndComp
Wire Wire Line
	3000 3550 2750 3550
Text Label 2750 3550 0    40   ~ 0
+5V_PROT
Wire Wire Line
	3200 3550 3450 3550
Text Label 3450 3550 0    40   ~ 0
+5V_SYS
$Comp
L Device:Polyfuse F116
U 1 1 9015
P 3100 3900
F 0 "F116" H 3000 4120 50  0000 C CNN
F 1 "1206L050/15YR" H 3000 4030 50  0000 C CNN
F 2 "" H 3100 3900 50  0001 C CNN
	1    3100 3900
	0 -1 -1 0
$EndComp
Wire Wire Line
	3000 3900 2750 3900
Text Label 2750 3900 0    40   ~ 0
+5V_PROT
Wire Wire Line
	3200 3900 3450 3900
Text Label 3450 3900 0    40   ~ 0
+5V_EXP
$Comp
L Device:LED D111
U 1 1 9016
P 2600 3550
F 0 "D111" H 2500 3770 50  0000 C CNN
F 1 "LTST-C190KGKT" H 2500 3680 50  0000 C CNN
F 2 "LED_SMD:LED_0603_1608Metric" H 2600 3550 50  0001 C CNN
	1    2600 3550
	0 -1 -1 0
$EndComp
$Comp
L Device:R R111
U 1 1 9017
P 2900 3550
F 0 "R111" H 2800 3770 50  0000 C CNN
F 1 "1.5k" H 2800 3680 50  0000 C CNN
F 2 "" H 2900 3550 50  0001 C CNN
	1    2900 3550
	0 -1 -1 0
$EndComp
Wire Wire Line
	2800 3550 2550 3550
Text Label 2550 3550 0    40   ~ 0
D111_K
Wire Wire Line
	3000 3550 3250 3550
Text Label 3250 3550 0    40   ~ 0
GND_CTRL
Wire Wire Line
	1850 3550 2500 3550
Wire Wire Line
	2700 3550 2800 3550
Text Label 2800 3550 0    40   ~ 0
D111_K
Text Notes 5400 3100 0    70   ~ 12
150 TEENSY VIN
$Comp
L Device:D_Schottky D151
U 1 1 9018
P 5700 3550
F 0 "D151" H 5600 3770 50  0000 C CNN
F 1 "SCHOTTKY TBD" H 5600 3680 50  0000 C CNN
F 2 "" H 5700 3550 50  0001 C CNN
	1    5700 3550
	0 -1 -1 0
$EndComp
Wire Wire Line
	5100 3550 5600 3550
Text Label 5100 3550 0    40   ~ 0
+5V_SYS
Wire Wire Line
	5800 3550 6200 3550
Text Label 6200 3550 0    40   ~ 0
VIN_TEENSY
$Comp
L Device:D_Schottky D152
U 1 1 9019
P 5700 3800
F 0 "D152" H 5600 4020 50  0000 C CNN
F 1 "SCHOTTKY TBD" H 5600 3930 50  0000 C CNN
F 2 "" H 5700 3800 50  0001 C CNN
	1    5700 3800
	0 -1 -1 0
$EndComp
Wire Wire Line
	5100 3800 5600 3800
Text Label 5100 3800 0    40   ~ 0
TEENSY_VUSB_PAD
Wire Wire Line
	5800 3800 6200 3800
Wire Wire Line
	6200 3800 6200 3550
Text Notes 5450 4050 0    45   ~ 12
Cut Teensy VUSB-VIN jumper before assembly.
$EndSCHEMATC
