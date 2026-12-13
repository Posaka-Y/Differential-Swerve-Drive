/* F303K8. CCM is CPU-only. Keep the complete image and TIM3 DMA in system SRAM. */
ENTRY(wave_main)
MEMORY {
    CCM (rwx) : ORIGIN = 0x10000000, LENGTH = 4K
    RAM (rw)  : ORIGIN = 0x20000000, LENGTH = 12K
}
_estack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS {
    .vectors ORIGIN(CCM) : { KEEP(*(.vectors)) } > CCM
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > CCM
    .ARM.exidx : { *(.ARM.exidx*) } > CCM
    .data : { *(.data*) . = ALIGN(8); _code_end = .; } > CCM
    .bss (NOLOAD) : {
        . = ALIGN(8); _sbss = .; *(.bss*) *(COMMON) . = ALIGN(8); _ebss = .;
    } > RAM
    /DISCARD/ : { *(.note.GNU-stack) }
}
ASSERT(SIZEOF(.vectors)==64, "bad tape worker vectors")
ASSERT(_ebss + 1024 <= _estack, "Tape worker has less than 1 KiB stack")
