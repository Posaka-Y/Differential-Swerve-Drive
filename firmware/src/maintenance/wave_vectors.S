.syntax unified
.cpu cortex-m4
.thumb
.section .vectors,"a",%progbits
.word _estack
.word wave_main
#ifdef STM32G474xx
.word NMI_Handler
#else
.word wave_reset
#endif
/* SysTick is disabled, PRIMASK is set, no external interrupt is enabled. */
.rept 13
.word wave_reset
.endr
.section .note.GNU-stack,"",%progbits
