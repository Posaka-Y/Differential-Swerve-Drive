.syntax unified
.cpu cortex-m4
.thumb
.section .text.wave_enter,"ax",%progbits
.global wave_enter
.type wave_enter,%function
.thumb_func
/* No stack or application globals after crossing this boundary. r0 and r1
 * carry the session and node ID. The worker is a complete SRAM-linked ELF. */
wave_enter:
    cpsid i
    ldr r2, =0xe000e010
    movs r3, #0
    str r3, [r2]
    ldr r2, =0xe000ed04
    ldr r3, =0x02000000
    str r3, [r2]
    ldr r2, =wave_blob
    ldr r3, =wave_blob_end
    ldr r4, =0x20000000
    mov r5, r4
1:  ldr r6, [r2], #4
    str r6, [r5], #4
    cmp r2, r3
    blo 1b
    dsb
    ldr r2, =0xe000ed08
    str r4, [r2]
    dsb
    isb
    ldr r2, [r4]
    ldr r3, [r4, #4]
    msr msp, r2
    bx r3
.size wave_enter, .-wave_enter
.section .rodata.wave_blob,"a",%progbits
.balign 4
.global wave_blob
wave_blob:
.incbin WAVE_BINARY
.balign 4
.global wave_blob_end
wave_blob_end:
.section .note.GNU-stack,"",%progbits
